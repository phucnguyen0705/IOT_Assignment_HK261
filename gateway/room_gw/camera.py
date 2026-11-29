"""Camera của phòng: lấy ảnh định kỳ và tính mức chuyển động.

Hai nguồn ảnh, dùng theo thứ tự ưu tiên:
  1. Điện thoại (nguồn chính) – ứng dụng IP Webcam, HTTP GET <url> (…/shot.jpg).
  2. Webcam laptop (dự phòng, tuỳ chọn) – webcam gắn trên laptop/PC Windows chạy Gateway, đọc bằng OpenCV.
Điện thoại mất kết nối thì chuyển sang webcam; mỗi `phone_retry_s` giây thử lại điện thoại và quay về khi có lại.

Mức chuyển động = trung bình độ lệch tuyệt đối giữa hai ảnh liên tiếp của cùng nguồn, ảnh xám 64x48 (0..255).

Nhận biết người bằng camera (presence = true): mức chuyển động >= motion_threshold được coi là có người.
people = 1 trong hold_s giây sau lần chuyển động gần nhất; vacant_s = số giây kể từ lần chuyển động gần nhất,
nên RuleChain tắt đèn khi không có chuyển động trong auto_off_s giây.

Đếm người (count_people = true): PeopleCounter (YOLOX tìm người + YuNet tìm khuôn mặt) -> cam_people,
gửi xuống node
(smartroom/<node>/count) để room.be báo đúng số người khi TinyML xác định phòng có người.
"""
from __future__ import annotations

import io
import logging
import os
import time
import urllib.request

import numpy as np

try:
    from PIL import Image
except ImportError:          # thiếu Pillow: vẫn lấy ảnh, không tính chuyển động
    Image = None

try:
    import cv2
except ImportError:          # chỉ cần khi dùng webcam laptop
    cv2 = None

log = logging.getLogger("camera")
FRAME_SIZE = (64, 48)
FACE_MODEL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models",
                          "face_detection_yunet_2023mar.onnx")   # mô hình YuNet (opencv_zoo)
PERSON_MODEL = os.path.join(os.path.dirname(FACE_MODEL), "object_detection_yolox_2022nov.onnx")   # YOLOX (opencv_zoo)
COUNT_WINDOW = 3            # số người = max của 3 ảnh gần nhất (mặt quay đi trong một ảnh vẫn được đếm)


class PhoneSource:
    """Điện thoại chạy IP Webcam."""
    name = "phone"

    def __init__(self, url: str, timeout_s: float, retry_s: float):
        self.url = url
        self.timeout_s = timeout_s
        self.retry_s = retry_s
        self._retry_at = 0.0

    def grab(self, has_fallback: bool) -> bytes | None:
        # Đang dùng nguồn dự phòng: không chờ timeout của điện thoại ở mỗi lần lấy ảnh
        if has_fallback and time.monotonic() < self._retry_at:
            return None
        try:
            with urllib.request.urlopen(self.url, timeout=self.timeout_s) as r:
                return r.read()
        except (OSError, ValueError) as e:
            log.debug("Điện thoại %s không phản hồi: %s", self.url, e)
            self._retry_at = time.monotonic() + self.retry_s
            return None

    def close(self) -> None:
        pass


class WebcamSource:
    """Webcam laptop (Windows: backend DirectShow mặc định, có thể chọn Media Foundation)."""
    name = "laptop"

    def __init__(self, index: int, backend: str = "dshow"):
        self.index = index
        self.backend = backend
        self._cap = None
        self._warned = False

    def _open(self) -> bool:
        if cv2 is None:
            if not self._warned:
                log.error("Chưa cài OpenCV, không đọc được webcam laptop: py -m pip install opencv-python")
                self._warned = True
            return False
        api = cv2.CAP_ANY
        if os.name == "nt":
            api = {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF}.get(self.backend, cv2.CAP_ANY)
        cap = cv2.VideoCapture(self.index, api)
        if not cap.isOpened():
            cap.release()
            if not self._warned:
                log.error("Không mở được webcam số %d (đang bị ứng dụng khác dùng, bị tắt quyền "
                          "hoặc khoá bằng phím/nắp che)", self.index)
                self._warned = True
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        for _ in range(5):                   # bỏ vài khung đầu: webcam đang tự cân bằng sáng
            cap.read()
        self._cap = cap
        self._warned = False
        log.info("Đã mở webcam laptop số %d", self.index)
        return True

    def grab(self, has_fallback: bool = False) -> bytes | None:
        if self._cap is None and not self._open():
            return None
        self._cap.grab()                     # bỏ khung cũ trong bộ đệm
        ok, frame = self._cap.read()
        if not ok or frame is None:
            self.close()
            return None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


class PeopleCounter:
    """Đếm nhiều người trong một ảnh, kết hợp hai mô hình của opencv_zoo (chạy bằng cv2.dnn trên CPU):
      - YOLOX (COCO, lớp 'person'): thấy cả người quay lưng, cúi xuống bàn, đứng xa;
      - YuNet (khuôn mặt): thấy người chỉ lộ mặt trong khung (ngồi sát webcam, thân bị bàn che).
    Số người = số người YOLOX thấy + số khuôn mặt nằm ngoài mọi khung người (không đếm trùng)."""

    SIZE = 640                                   # YOLOX nhận ảnh 640x640 (letterbox, đệm 114)
    STRIDES = (8, 16, 32)

    def __init__(self, person_conf: float = 0.45, face_conf: float = 0.8):
        self.person_conf = person_conf
        self.face_conf = face_conf
        self.body = self.face = None
        if os.path.exists(PERSON_MODEL):
            self.body = cv2.dnn.readNet(PERSON_MODEL)
            grids, strides = [], []
            for s in self.STRIDES:
                n = self.SIZE // s
                xv, yv = np.meshgrid(np.arange(n), np.arange(n))
                grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
                strides.append(np.full((n * n, 1), s))
            self._grid, self._stride = np.concatenate(grids), np.concatenate(strides)
        else:
            log.warning("Thiếu %s – chỉ đếm theo khuôn mặt", PERSON_MODEL)
        if os.path.exists(FACE_MODEL):
            self.face = cv2.FaceDetectorYN.create(FACE_MODEL, "", (320, 320), face_conf, 0.3, 50)
        else:
            log.warning("Thiếu %s – không đếm theo khuôn mặt", FACE_MODEL)

    @property
    def ready(self) -> bool:
        return self.body is not None or self.face is not None

    def persons(self, frame: np.ndarray) -> list[tuple[int, int, int, int]]:
        if self.body is None:
            return []
        h0, w0 = frame.shape[:2]
        r = min(self.SIZE / h0, self.SIZE / w0)
        pad = np.full((self.SIZE, self.SIZE, 3), 114.0, np.float32)
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pad[:int(h0 * r), :int(w0 * r)] = cv2.resize(rgb, (int(w0 * r), int(h0 * r))).astype(np.float32)
        self.body.setInput(np.transpose(pad, (2, 0, 1))[None])
        det = self.body.forward(self.body.getUnconnectedOutLayersNames())[0][0]
        xy = (det[:, :2] + self._grid) * self._stride
        wh = np.exp(det[:, 2:4]) * self._stride
        score = det[:, 4] * det[:, 5]                   # độ tin cậy có vật x xác suất lớp 0 ('person')
        boxes = np.concatenate([xy - wh / 2, wh], 1) / r
        keep = cv2.dnn.NMSBoxes(boxes.tolist(), score.tolist(), self.person_conf, 0.45)
        return [tuple(int(v) for v in boxes[i]) for i in np.array(keep).flatten()]

    def faces(self, frame: np.ndarray) -> list[tuple[int, int, int, int]]:
        if self.face is None:
            return []
        h0, w0 = frame.shape[:2]
        self.face.setInputSize((w0, h0))
        _, found = self.face.detect(frame)
        return [tuple(int(v) for v in f[:4]) for f in (found if found is not None else [])]

    def detect(self, frame: np.ndarray) -> tuple[list, list]:
        """(khung người, khuôn mặt KHÔNG thuộc người nào) – tổng hai danh sách là số người."""
        bodies = self.persons(frame)
        extra = []
        for (x, y, w, h) in self.faces(frame):
            cx, cy = x + w / 2, y + h / 2
            if not any(bx <= cx <= bx + bw and by <= cy <= by + bh for bx, by, bw, bh in bodies):
                extra.append((x, y, w, h))
        return bodies, extra


class Camera:
    def __init__(self, node: str, url: str | None = None, device: int | None = None,
                 period_s: float = 5, timeout_s: float = 5, phone_retry_s: float = 30, backend: str = "dshow",
                 presence: bool = False, motion_threshold: float = 4.0, hold_s: float = 10, send_motion: bool = False,
                 count_people: bool = False, show_window: bool = False):
        self.node = node
        self.send_motion = bool(send_motion)      # gửi từng mẫu cam_motion xuống node (TinyML, smartroom/<node>/motion)
        self.presence = bool(presence)
        self.count_people = bool(count_people or show_window)
        self.show_window = bool(show_window)
        self._faces: PeopleCounter | None = None    # bộ đếm người, nạp khi dùng lần đầu
        self._counts: list[int] = []
        self.motion_threshold = float(motion_threshold)
        self.hold_s = float(hold_s)
        if self.motion_threshold <= 0 or self.hold_s <= 0:
            raise ValueError(f"camera {node}: motion_threshold và hold_s phải > 0")
        self.last_motion: float | None = None    # time.monotonic() của lần chuyển động gần nhất
        self._started = time.monotonic()
        self.period_s = float(period_s)
        self.sources = []
        if url:
            self.sources.append(PhoneSource(url, float(timeout_s), float(phone_retry_s)))
        if device is not None:
            self.sources.append(WebcamSource(int(device), backend))
        if not self.sources:
            raise ValueError(f"camera {node}: cần 'url' (điện thoại) và/hoặc 'device' (webcam laptop)")
        self.source: str | None = None        # nguồn đang dùng: phone / laptop / None (mất kết nối)
        self.latest: bytes | None = None
        self._prev: np.ndarray | None = None

    @property
    def online(self) -> bool:
        return self.source is not None

    def poll(self) -> dict[str, float]:
        """Lấy một ảnh từ nguồn ưu tiên còn hoạt động; trả {"cam_online", "cam_motion"?}."""
        for i, src in enumerate(self.sources):
            data = src.grab(has_fallback=i + 1 < len(self.sources))
            if not data:
                continue
            if src.name != self.source:
                log.info("Camera %s dùng nguồn %s", self.node, src.name)
                self._prev = None            # đổi nguồn: không so ảnh của hai camera khác nhau
            self.source = src.name
            self.latest = data
            values = {"cam_online": 1.0}
            motion = self._motion(data)
            if motion is not None:
                values["cam_motion"] = round(motion, 2)
                if motion >= self.motion_threshold:
                    self.last_motion = time.monotonic()
            if self.count_people and cv2 is not None:
                people_cnt, annotated = self._detect_and_annotate(data, values.get("cam_motion", 0.0))
                values["cam_people"] = float(people_cnt)
                if annotated is not None:
                    self.latest = annotated
            return values
        if self.source is not None:
            log.warning("Camera %s mất kết nối mọi nguồn", self.node)
        self.source = None
        self._prev = None
        return {"cam_online": 0.0}

    def presence_values(self, now: float | None = None) -> dict[str, float]:
        """people (0/1) và vacant_s suy ra từ chuyển động; mất camera thì coi như không có chuyển động mới."""
        now = time.monotonic() if now is None else now
        ref = self.last_motion if self.last_motion is not None else self._started
        idle = max(0.0, now - ref)
        if self.last_motion is not None and idle <= self.hold_s:
            return {"people": 1.0, "vacant_s": 0.0}
        return {"people": 0.0, "vacant_s": float(int(idle))}

    def close(self) -> None:
        for src in self.sources:
            src.close()
        if self.show_window and cv2 is not None:
            cv2.destroyAllWindows()

    def _detect_and_annotate(self, data: bytes, motion: float) -> tuple[int, bytes | None]:
        """Đếm số người trong ảnh (PeopleCounter: cơ thể YOLOX + khuôn mặt YuNet), lấy giá trị lớn nhất của
        COUNT_WINDOW ảnh gần nhất để không chập chờn; vẽ khung, bảng thông tin."""
        arr = np.frombuffer(data, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return 0, None
        if self._faces is None:
            self._faces = PeopleCounter()
        if not self._faces.ready:
            self.count_people = False
            return 0, None
        bodies, faces = self._faces.detect(frame)
        self._counts.append(len(bodies) + len(faces))
        del self._counts[:-COUNT_WINDOW]
        people_cnt = max(self._counts)
        for (x, y, w, h) in bodies:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 160, 255), 2)
        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 220, 0), 2)
        # Bảng thông tin góc trên bên trái
        cv2.rectangle(frame, (10, 10), (260, 88), (20, 20, 20), -1)
        cv2.rectangle(frame, (10, 10), (260, 88), (0, 220, 0), 1)
        cv2.putText(frame, f"People: {people_cnt}", (20, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0, 255, 0), 2)
        cv2.putText(frame, f"Motion: {motion:.2f} | {self.source or ''}", (20, 68),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, (220, 220, 220), 1)
        if self.show_window:
            cv2.imshow(f"Smart Room Camera - {self.node}", frame)
            cv2.waitKey(1)
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return people_cnt, (buf.tobytes() if ok else None)

    def _motion(self, data: bytes) -> float | None:
        if Image is None:
            return None
        try:
            frame = Image.open(io.BytesIO(data)).convert("L").resize(FRAME_SIZE)
        except OSError:                          # dữ liệu không phải ảnh hợp lệ
            return None
        cur = np.asarray(frame, dtype=np.float32)
        prev, self._prev = self._prev, cur
        return 0.0 if prev is None else float(np.abs(cur - prev).mean())
