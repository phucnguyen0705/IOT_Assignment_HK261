"""Lõi IoT Gateway: nối broker MQTT local (node phòng) với CoreIOT, chạy AI và phục vụ Web UI."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import paho.mqtt.client as mqtt

from . import tasmota
from .ai import Detector, extract_features
from .camera import Camera
from .coreiot import CoreIot
from .ota import TasmotaOta
from .store import Store, now_ms

log = logging.getLogger("gateway")


@dataclass
class Device:
    node: str                      # topic Tasmota
    name: str                      # tên thiết bị trên CoreIOT
    online: bool = False
    last_seen: int = 0
    values: dict = field(default_factory=dict)
    relays: dict = field(default_factory=dict)
    attrs: dict = field(default_factory=dict)
    members: str = ""
    last_ai_event: str | None = None
    ble_cam: str | None = None     # phone_ble / offline: camera điện thoại gửi thẳng tới node qua BLE


class Gateway:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.store = Store(cfg.get("db_path", "data/gateway.db"))
        self.core = CoreIot(cfg["coreiot"], self.store)
        self.detector = Detector(cfg.get("model_path"), cfg.get("ai", {}).get("rules"))
        self.dev_type = cfg.get("device_type", "room-node")
        self.rpc_timeout = float(cfg.get("rpc_timeout_s", 3))
        self.names = cfg.get("devices", {})            # topic Tasmota -> tên CoreIOT
        self.devices: dict[str, Device] = {}
        self._lock = threading.Lock()                       # bảo vệ self.devices
        self._waiters: dict[tuple[str, int], tuple[threading.Event, int]] = {}
        self._waiters_lock = threading.Lock()
        self._relay_locks: dict[tuple[str, int], threading.Lock] = {}   # mỗi relay xử lý một lệnh tại một thời điểm
        self._pool = ThreadPoolExecutor(max_workers=4)
        self._stop = threading.Event()
        self._started = time.time()
        cams = cfg.get("cameras", {})
        for node in cams:
            if self.names and node not in self.names:
                log.warning("Bỏ qua camera %s: phòng không có trong \"devices\" của config", node)
        self.cameras = {node: Camera(node, **c) for node, c in cams.items()      # chỉ phòng khai báo trong "devices"
                        if not self.names or node in self.names}

        self.core.on_child_rpc = lambda *a: self._pool.submit(self._safe, self._child_rpc, *a)
        self.core.on_child_attrs = self._child_attrs
        self.core.on_own_rpc = lambda *a: self._pool.submit(self._safe, self._own_rpc, *a)

        lc = cfg["local_mqtt"]
        self.local = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=lc.get("client_id", "smart-room-gw-local"))
        if lc.get("username"):
            self.local.username_pw_set(lc["username"], lc.get("password"))
        self.local.on_connect = self._local_connect
        self.local.on_disconnect = self._local_disconnect
        self.local.on_message = self._local_message
        db_dir = os.path.dirname(os.path.abspath(cfg.get("db_path", "data/gateway.db")))
        self.snapshot_dir = cfg.get("snapshot_dir", os.path.join(db_dir, "snapshots"))   # ảnh lúc có sự kiện AI
        self.ota = TasmotaOta(cfg.get("ota_state_path", os.path.join(db_dir, "ota_state.json")),
                              publish=lambda t, p: self.local.publish(t, p, qos=1),
                              telemetry=lambda name, v: self.core.send_telemetry(name, v),
                              attributes=lambda name, v: self.core.send_attributes(name, v))
        self.local.reconnect_delay_set(1, 15)
        self.local.suppress_exceptions = True
        self._local_addr = (lc["host"], int(lc.get("port", 1883)))

    # ================================================================ vòng đời
    def start(self) -> None:
        self.core.start()
        self.local.connect_async(*self._local_addr, keepalive=30)
        self.local.loop_start()
        threading.Thread(target=self._periodic, daemon=True).start()
        for cam in self.cameras.values():
            threading.Thread(target=self._camera_loop, args=(cam,), daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.local.loop_stop()
        self.local.disconnect()
        self.core.stop()
        self._pool.shutdown(wait=False)
        self.store.close()

    # ================================================================ MQTT local
    def _local_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("Broker local từ chối kết nối: %s", reason_code)
            return
        for topic in ("tele/+/ROOM", "tele/+/STATE", "tele/+/LWT", "stat/+/+"):
            client.subscribe(topic, qos=1)
        log.info("Đã kết nối broker local")

    def _local_disconnect(self, client, userdata, flags, reason_code, properties):
        # paho tự kết nối lại; trạng thái online của node được cập nhật lại qua LWT (retain) khi có kết nối
        log.warning("Mất kết nối broker local (%s), đang kết nối lại", reason_code)

    @staticmethod
    def _safe(fn, *args) -> None:
        """Chạy fn trong ThreadPoolExecutor; lỗi được ghi log thay vì mất trong Future."""
        try:
            fn(*args)
        except Exception:
            log.exception("Lỗi khi xử lý %s%s", fn.__name__, args[:3])

    def _device(self, node: str) -> Device:
        with self._lock:
            dev = self.devices.get(node)
            if dev is None:
                dev = self.devices[node] = Device(node=node, name=self.names.get(node, node))
            return dev

    def _local_message(self, client, userdata, msg):
        try:
            self._handle_local(msg.topic, msg.payload)
        except Exception:                                  # bản tin lỗi không được làm dừng Gateway
            log.exception("Lỗi xử lý bản tin local trên %s", msg.topic)

    def _handle_local(self, topic: str, raw: bytes) -> None:
        parsed = tasmota.parse_topic(topic)
        if parsed is None:
            return
        prefix, node, suffix = parsed
        if prefix == "cmnd":                               # lệnh do Gateway gửi, không phải dữ liệu của node
            return
        dev = self._device(node)
        text = raw.decode(errors="replace")

        if prefix == "tele" and suffix == "LWT":
            self._set_online(dev, text == "Online")
            return
        self._set_online(dev, True)
        dev.last_seen = now_ms()

        if prefix == "tele" and suffix in ("ROOM", "STATE"):
            try:
                payload = json.loads(text)
            except ValueError:
                log.warning("Bỏ qua payload không phải JSON trên %s", topic)
                return
            if not isinstance(payload, dict):
                return
            if suffix == "ROOM":
                values, dev.members = tasmota.normalize_room(payload)
                cam = self.cameras.get(node)
                if cam is not None and cam.presence:      # cách B: Gateway tự nhận biết người bằng camera
                    values.update(cam.presence_values())
                    dev.members = ""
                # entered = 1 ở bản tin đầu tiên phòng chuyển từ trống sang có người: RuleChain chỉ tự bật đèn lúc này,
                # nên người dùng tắt đèn khi đang có người thì đèn không bị bật lại ở bản tin sau
                if "people" in values:
                    values["entered"] = 1.0 if values["people"] > 0 and dev.values.get("people", 0) == 0 else 0.0
                extra = {"members": dev.members}
                if isinstance(payload.get("presence_src"), str):     # tinyml / none: nguồn nhận biết người của node
                    extra["presence_src"] = payload["presence_src"][:16]
                if isinstance(payload.get("cam_source"), str) and node not in self.cameras:   # camera BLE của node
                    extra["cam_source"] = payload["cam_source"][:16]
                    dev.ble_cam = extra["cam_source"]
                self._record(dev, values, extra)
            else:
                self._record(dev, tasmota.normalize_state(payload))
        elif prefix == "stat" and suffix in ("RESULT", "STATUS2"):
            try:
                payload = json.loads(text)
            except ValueError:
                return
            if not isinstance(payload, dict):
                return
            if suffix == "STATUS2":
                self.ota.on_status2(node, payload)
            elif "Upgrade" in payload:
                self.ota.on_result(node, payload)
        elif prefix == "stat":
            idx = tasmota.relay_index(suffix)
            if idx is not None and text in ("ON", "OFF"):
                self._record(dev, {f"relay{idx}": 1 if text == "ON" else 0})
                self._resolve_waiter(node, idx, 1 if text == "ON" else 0)

    def _set_online(self, dev: Device, online: bool) -> None:
        if dev.online == online:
            return
        dev.online = online
        if online:
            self.core.connect_device(dev.name, self.dev_type)
            self.send_settings(dev.node, dev.attrs)
            self.ota.on_online(dev.node)
        else:
            self.core.disconnect_device(dev.name)
        self.store.add_event(dev.name, "ONLINE" if online else "OFFLINE")
        log.info("%s %s", dev.name, "online" if online else "offline")

    def _record(self, dev: Device, values: dict, extra: dict | None = None) -> None:
        """values: số (lưu SQLite + gửi CoreIOT); extra: chuỗi (chỉ gửi CoreIOT)."""
        if not values:
            return
        ts = now_ms()
        for k, v in values.items():
            (dev.relays if k.startswith("relay") else dev.values)[k] = v
        self.store.add_telemetry(dev.name, ts, values)
        self.core.send_telemetry(dev.name, {**values, **(extra or {})}, ts)

    # ================================================================ điều khiển relay
    def set_relay(self, node: str, channel: int, on: bool) -> bool:
        """Gửi cmnd/<node>/POWERn và chờ stat/<node>/POWERn xác nhận; thử lại 1 lần.

        Các lệnh tới cùng một relay được xử lý lần lượt (RuleChain, dashboard và Web UI có thể gửi cùng lúc).
        """
        key = (node, channel)
        with self._waiters_lock:
            relay_lock = self._relay_locks.setdefault(key, threading.Lock())
        want = 1 if on else 0
        topic, payload = tasmota.relay_command(node, channel, on)
        with relay_lock:
            try:
                for _ in range(2):
                    ev = threading.Event()
                    with self._waiters_lock:
                        self._waiters[key] = (ev, want)
                    self.local.publish(topic, payload, qos=1)
                    if ev.wait(self.rpc_timeout):
                        return True
                return False
            finally:
                with self._waiters_lock:
                    self._waiters.pop(key, None)

    def _resolve_waiter(self, node: str, channel: int, state: int) -> None:
        with self._waiters_lock:
            waiter = self._waiters.get((node, channel))
            if waiter and waiter[1] == state:
                waiter[0].set()

    def _is_online(self, node: str) -> bool:
        with self._lock:
            dev = self.devices.get(node)
            return dev is not None and dev.online

    def node_of(self, name: str) -> str | None:
        with self._lock:
            return next((d.node for d in self.devices.values() if d.name == name), None)

    # ================================================================ RPC & thuộc tính từ CoreIOT
    def _child_rpc(self, name: str, req_id: int, method: str, params: dict) -> None:
        node = self.node_of(name)
        if node is None:
            self.core.reply_rpc(name, req_id, {"success": False, "error": "unknown device"})
            return
        on = tasmota.parse_bool(params.get("on") if isinstance(params, dict) else params)
        if method in ("setRelay", "setLight", "setFan", "allOff", "upgradeFirmware") and not self._is_online(node):
            self.core.reply_rpc(name, req_id, {"success": False, "error": "device offline"})
            return
        if method in ("setRelay", "setLight", "setFan"):
            try:
                ch = {"setLight": 1, "setFan": 2}.get(method) or params.get("ch", 1)
                if isinstance(ch, str) and ch.strip().isdigit():
                    ch = int(ch)
                if isinstance(ch, bool) or ch not in (1, 2) or on is None:
                    raise ValueError(ch)
                ch = int(ch)                               # 2.0 -> 2 (topic POWER2)
            except (AttributeError, TypeError, ValueError):
                err = 'params must be {"ch": 1|2, "on": true|false}'
                self.core.reply_rpc(name, req_id, {"success": False, "error": err})
                return
            ok = self.set_relay(node, ch, bool(on))
            self.store.add_event(name, "RPC", f"{method} ch{ch}={'ON' if on else 'OFF'} -> {'ok' if ok else 'timeout'}")
            self.core.reply_rpc(name, req_id, {"success": ok})
        elif method == "allOff":                        # RuleChain tự tắt khi phòng trống
            ok = all([self.set_relay(node, 1, False), self.set_relay(node, 2, False)])
            self.store.add_event(name, "RPC", f"allOff -> {'ok' if ok else 'timeout'}")
            self.core.reply_rpc(name, req_id, {"success": ok})
        elif method == "setAuto":
            if on is None:
                self.core.reply_rpc(name, req_id, {"success": False, "error": "params must be true|false"})
                return
            self.send_settings(node, {"auto_mode": on})
            self.core.reply_rpc(name, req_id, {"success": True})
        elif method == "upgradeFirmware":                 # OTA Tasmota khi không dùng gói OTA của CoreIOT
            p = params if isinstance(params, dict) else {}
            ok, why = self.ota.start(node, name, p.get("url"), p.get("version"), p.get("title"))
            self.core.reply_rpc(name, req_id, {"success": ok, **({} if ok else {"error": why})})
        elif method == "getState":
            with self._lock:
                dev = self.devices[node]
                state = {**dev.values, **dev.relays, "members": dev.members}
            self.core.reply_rpc(name, req_id, {"success": True, **state})
        else:
            self.core.reply_rpc(name, req_id, {"success": False, "error": f"unsupported method {method}"})

    def _own_rpc(self, req_id: str, method: str, params: dict) -> None:
        if method == "listDevices":
            with self._lock:
                data = {d.name: {"online": d.online, "last_seen": d.last_seen} for d in self.devices.values()}
            self.core.reply_own_rpc(req_id, data)
        elif method == "syncAttributes":
            for name, _ in self.core.child_list():
                self.core.request_shared(name)
            self.core.reply_own_rpc(req_id, {"success": True})
        else:
            self.core.reply_own_rpc(req_id, {"success": False, "error": f"unsupported method {method}"})

    def _child_attrs(self, name: str, attrs: dict) -> None:
        node = self.node_of(name)
        if node is None:
            return
        dev = self.devices[node]
        dev.attrs.update(attrs)
        self.send_settings(node, dev.attrs)
        self.ota.on_attributes(node, name, dev.attrs)
        self.store.add_event(name, "ATTRIBUTES", json.dumps(attrs, ensure_ascii=False))

    def send_settings(self, node: str, attrs: dict) -> None:
        """Chép auto_mode, auto_off_s (shared attributes) xuống node bằng RoomAuto, RoomAutoOff."""
        for topic, payload in tasmota.settings_commands(node, attrs):
            self.local.publish(topic, payload, qos=1)

    # ================================================================ tác vụ định kỳ
    def _periodic(self) -> None:
        ai_cfg = self.cfg.get("ai", {})
        period = float(ai_cfg.get("period_s", 60))
        window_ms = int(ai_cfg.get("window_min", 15)) * 60_000
        next_purge = time.time() + 3600
        while not self._stop.wait(period):
            try:                                           # một chu kỳ lỗi không được dừng các chu kỳ sau
                self.run_ai(window_ms)
                self.ota.check_timeouts()
                with self._lock:
                    online = sum(d.online for d in self.devices.values())
                self.core.send_own_telemetry({
                    "devices_online": online,
                    "outbox_size": self.store.outbox_size(),
                    "uptime_s": int(time.time() - self._started),
                })
                if time.time() > next_purge:
                    self.store.purge()
                    next_purge = time.time() + 3600
            except Exception:
                log.exception("Lỗi trong tác vụ định kỳ")

    def _camera_loop(self, cam: Camera) -> None:
        """Lấy ảnh camera định kỳ; gửi cam_online, cam_motion, cam_source như telemetry của phòng."""
        while not self._stop.is_set():
            try:
                was_source = cam.source
                values = cam.poll()
                if cam.send_motion and "cam_motion" in values:   # TinyML trên node tự quyết định có người
                    self.local.publish(f"smartroom/{cam.node}/motion", f"{values['cam_motion']:.2f}", qos=0)
                if cam.send_motion and "cam_people" in values:   # số khuôn mặt: node dùng làm số người khi có người
                    self.local.publish(f"smartroom/{cam.node}/count", str(int(values["cam_people"])), qos=0)
                dev = self._device(cam.node)
                if cam.source != was_source:
                    self.store.add_event(dev.name, "CAMERA", cam.source or "offline")
                if dev.online:             # chỉ gửi khi phòng đã được khai báo trên CoreIOT
                    extra = {"cam_source": cam.source or "offline"}
                    if cam.presence:
                        values.update(cam.presence_values())
                        values["entered"] = 1.0 if values["people"] > 0 and dev.values.get("people", 0) == 0 else 0.0
                        # RuleChain lọc trên từng bản tin: gửi kèm trạng thái hiện tại của phòng (không lưu lại SQLite)
                        extra.update({k: dev.values[k] for k in ("auto", "auto_off_s", "light", "fan")
                                      if k in dev.values})
                    self._record(dev, values, extra)
            except Exception:
                log.exception("Lỗi camera %s", cam.node)
            self._stop.wait(cam.period_s)
        cam.close()                        # đóng webcam trong chính luồng đang dùng nó

    def run_ai(self, window_ms: int) -> None:
        with self._lock:
            devices = list(self.devices.values())
        for dev in devices:
            if not dev.online:
                continue
            now = now_ms()
            features = extract_features(self.store.window(dev.name, now - window_ms), now)
            if features is None:
                continue
            score, event = self.detector.evaluate(features)
            self.core.send_telemetry(dev.name, {"anomaly_score": round(score, 3), "ai_event": event or "",
                                                "ai_alert": 1 if event else 0})
            if event and event != dev.last_ai_event:
                self._record_ai_event(dev, event, score, features)
            elif dev.last_ai_event and not event:
                self.store.add_event(dev.name, "AI_CLEARED", dev.last_ai_event)
            dev.last_ai_event = event

    def _record_ai_event(self, dev: Device, event: str, score: float, features: dict) -> None:
        """Ghi sự kiện AI kèm bối cảnh và ảnh camera lúc phát hiện (Trung tâm sự kiện, N06)."""
        detail = (f"{event} · {int(features.get('people_last', 0))} người (tối đa {int(features.get('people_max', 0))})"
                  f" · đèn {round(features.get('light_duty', 0) * 100)}% · điểm {score:.2f}")
        image = None
        cam = self.cameras.get(dev.node)
        if cam is not None and cam.latest:
            try:
                os.makedirs(self.snapshot_dir, exist_ok=True)
                image = os.path.join(self.snapshot_dir, f"{now_ms()}_{dev.node}.jpg")
                with open(image, "wb") as f:
                    f.write(cam.latest)
            except OSError:
                log.exception("Không lưu được ảnh sự kiện")
                image = None
        self.store.add_event(dev.name, "AI", detail, image)

    # ================================================================ cho Web UI
    def snapshot(self) -> list[dict]:
        with self._lock:
            return [{"node": d.node, "name": d.name, "online": d.online, "last_seen": d.last_seen,
                     "values": dict(d.values), "relays": dict(d.relays), "attrs": dict(d.attrs), "members": d.members,
                     "ai_event": d.last_ai_event, "camera": self._camera_state(d.node)} for d in self.devices.values()]

    def _camera_state(self, node: str) -> str | None:
        """None: phòng không cấu hình camera; phone / laptop / offline: nguồn đang dùng."""
        cam = self.cameras.get(node)
        if cam is None:                    # phòng nhận camera điện thoại qua BLE (Room2): node tự báo nguồn
            dev = self.devices.get(node)
            return dev.ble_cam if dev is not None else None
        return cam.source or "offline"

    def status(self) -> dict:
        return {"coreiot_connected": self.core.connected.is_set(), "outbox_size": self.store.outbox_size()}
