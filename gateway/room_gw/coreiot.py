"""Kết nối tới CoreIOT bằng Gateway MQTT API (T08, T15).

Topic dùng:
  v1/gateway/connect | disconnect      khai báo thiết bị con online/offline
  v1/gateway/telemetry                 telemetry của thiết bị con
  v1/gateway/attributes                shared attributes của thiết bị con (nhận)
  v1/gateway/attributes/request|response  đọc shared attributes khi khởi động
  v1/gateway/rpc                       lệnh RPC tới thiết bị con và phản hồi
  v1/devices/me/telemetry              telemetry của chính Gateway
  v1/devices/me/rpc/request/+          RPC tới chính Gateway
"""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable

import paho.mqtt.client as mqtt

from .store import Store, now_ms

log = logging.getLogger("coreiot")

SHARED_KEYS = ["auto_mode", "auto_off_s", "fw_title", "fw_version", "fw_url"]


def _params(d: dict):
    """params của RPC; giữ nguyên false/0 (setAuto false), chỉ thay null/thiếu bằng {}."""
    p = d.get("params")
    return {} if p is None else p


class CoreIot:
    def __init__(self, cfg: dict, store: Store):
        self.store = store
        self.connected = threading.Event()
        self.children: dict[str, str] = {}       # thiết bị con đang online -> device type
        self._req_id = 0
        self._lock = threading.Lock()                 # bảo vệ children và _req_id (nhiều luồng cùng dùng)
        self._flushing = threading.Lock()             # chỉ một luồng gửi bù outbox tại một thời điểm
        # Callback do Gateway gán
        self.on_child_rpc: Callable[[str, int, str, dict], None] = lambda *a: None
        self.on_child_attrs: Callable[[str, dict], None] = lambda *a: None
        self.on_own_rpc: Callable[[str, str, dict], None] = lambda *a: None

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=cfg.get("client_id", "smart-room-gw"))
        self.client.username_pw_set(cfg["access_token"])
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 30)
        self.client.suppress_exceptions = True        # lỗi trong callback không được làm dừng luồng mạng của paho
        self._host, self._port = cfg["host"], int(cfg.get("port", 1883))

    def start(self) -> None:
        self.client.connect_async(self._host, self._port, keepalive=60)
        self.client.loop_start()

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    # ------------------------------------------------------------ gửi
    def _publish(self, topic: str, payload: dict, buffer: bool = False) -> None:
        """buffer=True: khi mất kết nối thì lưu vào outbox để gửi bù."""
        text = json.dumps(payload, separators=(",", ":"))
        if self.connected.is_set():
            info = self.client.publish(topic, text, qos=1)
            if info.rc == mqtt.MQTT_ERR_SUCCESS:
                return
        if buffer:
            self.store.push_outbox(topic, text)

    def connect_device(self, name: str, dev_type: str) -> None:
        with self._lock:
            self.children[name] = dev_type
        self._publish("v1/gateway/connect", {"device": name, "type": dev_type})
        self.request_shared(name)

    def disconnect_device(self, name: str) -> None:
        with self._lock:
            self.children.pop(name, None)
        self._publish("v1/gateway/disconnect", {"device": name})

    def send_telemetry(self, name: str, values: dict, ts: int | None = None) -> None:
        self._publish("v1/gateway/telemetry", {name: [{"ts": ts or now_ms(), "values": values}]}, buffer=True)

    def send_attributes(self, name: str, values: dict) -> None:
        """Client attributes của thiết bị con (ví dụ current_fw_version sau OTA)."""
        self._publish("v1/gateway/attributes", {name: values})

    def send_own_telemetry(self, values: dict) -> None:
        self._publish("v1/devices/me/telemetry", values)

    def reply_rpc(self, name: str, req_id: int, data: dict) -> None:
        self._publish("v1/gateway/rpc", {"device": name, "id": req_id, "data": data})

    def reply_own_rpc(self, req_id: str, data: dict) -> None:
        self._publish(f"v1/devices/me/rpc/response/{req_id}", data)

    def child_list(self) -> list[tuple[str, str]]:
        with self._lock:
            return list(self.children.items())

    def request_shared(self, name: str) -> None:
        with self._lock:
            self._req_id += 1
            rid = self._req_id
        self._publish("v1/gateway/attributes/request",
                      {"id": rid, "device": name, "client": False, "keys": SHARED_KEYS})

    # ------------------------------------------------------------ nhận
    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("CoreIOT từ chối kết nối: %s", reason_code)
            return
        log.info("Đã kết nối CoreIOT")
        for topic in ("v1/gateway/rpc", "v1/gateway/attributes", "v1/gateway/attributes/response",
                      "v1/devices/me/rpc/request/+"):
            client.subscribe(topic, qos=1)
        self.connected.set()
        for name, dev_type in self.child_list():              # khai báo lại sau khi kết nối lại
            self._publish("v1/gateway/connect", {"device": name, "type": dev_type})
            self.request_shared(name)
        threading.Thread(target=self._flush_outbox, daemon=True).start()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.connected.clear()
        log.warning("Mất kết nối CoreIOT (%s), dữ liệu được lưu vào outbox", reason_code)

    def _flush_outbox(self, batch: int = 50) -> None:
        if not self._flushing.acquire(blocking=False):    # đã có luồng khác đang gửi bù
            return
        try:
            total = 0
            while self.connected.is_set():
                rows = self.store.peek_outbox(batch)
                if not rows:
                    break
                sent = []
                for rid, topic, payload in rows:
                    info = self.client.publish(topic, payload, qos=1)
                    if info.rc != mqtt.MQTT_ERR_SUCCESS:
                        break
                    try:
                        info.wait_for_publish(timeout=5)
                    except (RuntimeError, ValueError):     # mất kết nối giữa chừng
                        break
                    if not info.is_published():
                        break
                    sent.append(rid)
                self.store.delete_outbox(sent)
                total += len(sent)
                if len(sent) < len(rows):
                    break                                  # lần kết nối sau gửi tiếp
            if total:
                log.info("Đã gửi bù %d bản tin, còn %d trong outbox", total, self.store.outbox_size())
        except Exception:
            log.exception("Lỗi khi gửi bù outbox")
        finally:
            self._flushing.release()

    def _on_message(self, client, userdata, msg):
        try:
            self._dispatch(msg.topic, msg.payload)
        except Exception:                                  # bản tin lỗi không được làm dừng Gateway
            log.exception("Lỗi xử lý bản tin CoreIOT trên %s", msg.topic)

    def _dispatch(self, topic: str, raw: bytes) -> None:
        try:
            data = json.loads(raw)
        except ValueError:
            log.warning("Bỏ qua payload không phải JSON trên %s", topic)
            return
        if not isinstance(data, dict):
            log.warning("Bỏ qua payload không phải đối tượng JSON trên %s", topic)
            return
        if topic == "v1/gateway/rpc":
            body = data.get("data")
            if isinstance(body, dict) and isinstance(body.get("method"), str):   # bỏ qua phản hồi/bản tin thiếu method
                self.on_child_rpc(data.get("device"), body.get("id"), body.get("method"), _params(body))
        elif topic == "v1/gateway/attributes":
            attrs = data.get("data")
            if isinstance(attrs, dict):
                self.on_child_attrs(data.get("device"), attrs)
        elif topic == "v1/gateway/attributes/response":
            values = data.get("values")
            key = data.get("key", "value")
            if values is None and "value" in data and isinstance(key, str):   # trả lời cho yêu cầu một khoá
                values = {key: data["value"]}
            if isinstance(values, dict):
                self.on_child_attrs(data.get("device"), values)
        elif topic.startswith("v1/devices/me/rpc/request/"):
            self.on_own_rpc(topic.rsplit("/", 1)[1], data.get("method"), _params(data))
