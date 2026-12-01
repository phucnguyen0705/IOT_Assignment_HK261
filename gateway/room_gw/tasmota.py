"""Chuyển đổi giữa bản tin MQTT của node phòng (Tasmota) và dữ liệu phẳng của Gateway."""
from __future__ import annotations

import math

# Khoá số trong tele/<node>/ROOM được chuyển nguyên lên CoreIOT và lưu SQLite
NON_NEGATIVE = ("people", "vacant_s", "auto_off_s", "ml", "ml_presence", "ml_off", "cam_online", "cam_motion")
ROOM_NUMERIC = ("people", "vacant_s", "light", "fan", "auto", "auto_off_s", "rssi_max", "chip_temp", "wifi_rssi",
                "ml", "ml_presence", "ml_off",       # ml_*: kết quả TinyML trên node (0..1)
                "cam_online", "cam_motion", "ble_rssi")   # camera điện thoại gửi thẳng tới node qua BLE (Room2)


def parse_topic(topic: str) -> tuple[str, str, str] | None:
    """'tele/room1/ROOM' -> ('tele', 'room1', 'ROOM'). Trả None nếu không đúng dạng."""
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] not in ("tele", "stat", "cmnd"):
        return None
    if not parts[1] or not parts[2] or any(c in parts[1] for c in "+#"):
        return None
    return parts[0], parts[1], parts[2]


def normalize_room(payload: dict) -> tuple[dict[str, float], str]:
    """Trả (giá trị số, chuỗi tên thành viên có mặt)."""
    values = {}
    for k in ROOM_NUMERIC:
        v = payload.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            continue                          # bỏ chuỗi, null, NaN, vô cực
        if k in NON_NEGATIVE and v < 0:
            continue                          # số người, số giây không thể âm
        values[k] = float(v)
    for k in ("light", "fan", "auto"):       # chấp nhận cả true/false
        if isinstance(payload.get(k), bool):
            values[k] = 1.0 if payload[k] else 0.0
    members = payload.get("members")
    return values, members if isinstance(members, str) else ""


def relay_index(name: str) -> int | None:
    """'POWER' -> 1, 'POWER2' -> 2, khác -> None."""
    if name == "POWER":
        return 1
    if name.startswith("POWER") and name[5:].isdigit() and int(name[5:]) >= 1:
        return int(name[5:])
    return None


def normalize_state(payload: dict) -> dict[str, int]:
    relays: dict[str, int] = {}
    for name, value in payload.items():
        idx = relay_index(name)
        if idx is not None and value in ("ON", "OFF"):
            relays[f"relay{idx}"] = 1 if value == "ON" else 0
    return relays


def relay_command(node: str, channel: int, on: bool) -> tuple[str, str]:
    return f"cmnd/{node}/POWER{channel}", "ON" if on else "OFF"


AUTO_OFF_RANGE = (30, 7200)                  # khoảng room.be chấp nhận


def parse_bool(v) -> bool | None:
    """True/False, 1/0, "true"/"false", "on"/"off" (không phân biệt hoa thường); khác -> None."""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    if isinstance(v, str):
        t = v.strip().lower()
        if t in ("true", "1", "on"):
            return True
        if t in ("false", "0", "off"):
            return False
    return None


def settings_commands(node: str, attrs: dict) -> list[tuple[str, str]]:
    """Shared attributes auto_mode, auto_off_s -> lệnh RoomAuto, RoomAutoOff của node."""
    cmds = []
    on = parse_bool(attrs.get("auto_mode"))
    if on is not None:
        cmds.append((f"cmnd/{node}/RoomAuto", "1" if on else "0"))
    v = attrs.get("auto_off_s")
    if not isinstance(v, bool):
        try:
            secs = int(float(v))
        except (TypeError, ValueError, OverflowError):     # chuỗi lạ, null, vô cực
            secs = None
        if secs is not None and AUTO_OFF_RANGE[0] <= secs <= AUTO_OFF_RANGE[1]:
            cmds.append((f"cmnd/{node}/RoomAutoOff", str(secs)))
    return cmds
