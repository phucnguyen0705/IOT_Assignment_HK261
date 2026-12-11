from __future__ import annotations

import math

NON_NEGATIVE = ("people", "vacant_s", "auto_off_s", "ml", "ml_presence", "ml_off", "cam_online", "cam_motion")
ROOM_NUMERIC = ("people", "vacant_s", "light", "fan", "auto", "auto_off_s", "rssi_max", "chip_temp", "wifi_rssi",
                "ml", "ml_presence", "ml_off",
                "cam_online", "cam_motion", "ble_rssi")

def parse_topic(topic: str) -> tuple[str, str, str] | None:
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] not in ("tele", "stat", "cmnd"):
        return None
    if not parts[1] or not parts[2] or any(c in parts[1] for c in "+#"):
        return None
    return parts[0], parts[1], parts[2]

def normalize_room(payload: dict) -> tuple[dict[str, float], str]:
    values = {}
    for k in ROOM_NUMERIC:
        v = payload.get(k)
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v):
            continue
        if k in NON_NEGATIVE and v < 0:
            continue
        values[k] = float(v)
    for k in ("light", "fan", "auto"):
        if isinstance(payload.get(k), bool):
            values[k] = 1.0 if payload[k] else 0.0
    members = payload.get("members")
    return values, members if isinstance(members, str) else ""

def relay_index(name: str) -> int | None:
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

AUTO_OFF_RANGE = (30, 7200)

def parse_bool(v) -> bool | None:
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
    cmds = []
    on = parse_bool(attrs.get("auto_mode"))
    if on is not None:
        cmds.append((f"cmnd/{node}/RoomAuto", "1" if on else "0"))
    v = attrs.get("auto_off_s")
    if not isinstance(v, bool):
        try:
            secs = int(float(v))
        except (TypeError, ValueError, OverflowError):
            secs = None
        if secs is not None and AUTO_OFF_RANGE[0] <= secs <= AUTO_OFF_RANGE[1]:
            cmds.append((f"cmnd/{node}/RoomAutoOff", str(secs)))
    return cmds
