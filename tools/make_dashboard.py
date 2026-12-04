"""Sinh coreiot/smart_room_dashboard_2rooms.json (định dạng dashboard ThingsBoard/CoreIOT).

Cấu hình widget lấy từ defaultConfig của widget hệ thống ThingsBoard (tools/tb_widget_types), chỉ thay
datasource, thiết bị đích và nội dung. Thiết bị được chọn qua entity alias theo tên.
    python tools/make_dashboard.py                       # Room1
    python tools/make_dashboard.py --rooms <Tên>         # đổi tên thiết bị
"""
import argparse
import json
import os
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))

ROOM_CSS = """
.rm { height: 100%; box-sizing: border-box; padding: 14px 16px; font-family: Roboto, sans-serif; color: #1c2830; }
.rm h2 { margin: 0 0 6px; font-size: 18px; font-weight: 600; }
.rm .num { font-size: 56px; font-weight: 600; line-height: 1; }
.rm .row { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
.rm .chips { display: flex; gap: 8px; margin-top: 12px; flex-wrap: wrap; }
.rm .chip { padding: 4px 10px; border-radius: 12px; background: #eceff1; color: #607d8b; font-size: 13px; }
.rm .chip.v1 { background: #1565c0; color: #fff; }
.rm .muted { color: #607079; font-size: 13px; }
.rm .ai { margin-top: 8px; color: #c62828; font-weight: 600; font-size: 13px; }
"""

ROOM_HTML = """<div class="rm">
  <h2>${entityName}</h2>
  <div class="row"><span class="num">${people:0}</span>
    <span class="muted">người<br>trống ${vacant_s:0} s / tự tắt ${auto_off_s:0} s</span></div>
  <div class="chips">
    <span class="chip v${light:0}">Đèn</span><span class="chip v${fan:0}">Quạt</span>
    <span class="chip v${auto:0}">Tự động</span>
  </div>
  <div class="muted" style="margin-top:8px">Nhận biết: ${presence_src}</div>
  <div class="ai">${ai_event}</div>
</div>"""

ROOM_BUTTONS = [  # (nhãn, method, params, màu)
    ("Đèn bật", "setLight", '{"on":true}', "#1565c0"), ("Đèn tắt", "setLight", '{"on":false}', "#78909c"),
    ("Quạt bật", "setFan", '{"on":true}', "#1565c0"), ("Quạt tắt", "setFan", '{"on":false}', "#78909c"),
    ("Tự động bật", "setAuto", "true", "#2e7d32"), ("Tự động tắt", "setAuto", "false", "#78909c"),
]


def widget_default(name):
    with open(os.path.join(HERE, "tb_widget_types", name + ".json"), encoding="utf-8") as f:
        w = json.load(f)
    d = w["descriptor"]
    return "system." + w["fqn"], d["type"], json.loads(d["defaultConfig"])


def data_key(name, label=None, color="#1565c0"):
    return {"name": name, "type": "timeseries", "label": label or name, "color": color,
            "settings": {}, "_hash": _hash(name, label, color)}


def _hash(*parts):
    """Giá trị _hash ổn định để sinh lại dashboard cho cùng nội dung."""
    return int(uuid.uuid5(uuid.NAMESPACE_URL, "/".join(map(str, parts))).int % 10**9) / 10**9


def _id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "smart-room/" + "/".join(map(str, parts))))


def build(rooms, device_type):
    aliases = {name: _id("alias", name) for name in rooms}
    all_rooms = _id("alias", "all", device_type)
    widgets, layout = {}, {}

    def add(name, cfg_fn, row, col, sx, sy):
        fqn, wtype, cfg = widget_default(name)
        cfg_fn(cfg)
        wid = _id("widget", name, row, col)
        widgets[wid] = {"typeFullFqn": fqn, "type": wtype, "sizeX": sx, "sizeY": sy, "config": cfg,
                        "row": row, "col": col, "id": wid}
        layout[wid] = {"sizeX": sx, "sizeY": sy, "row": row, "col": col}

    def html_card(alias, keys, html, title):
        def fn(cfg):
            cfg["datasources"] = [{"type": "entity", "entityAliasId": alias, "dataKeys": [data_key(k) for k in keys]}]
            cfg["settings"] = {"cardCss": ROOM_CSS, "cardHtml": html}
            cfg["title"], cfg["showTitle"], cfg["padding"] = title, False, "0px"
        return fn

    def rpc_button(alias, text, method, params, color):
        def fn(cfg):
            cfg["targetDeviceAliasIds"] = [alias]
            cfg["targetDeviceAliases"] = [alias]
            cfg["targetDevice"] = {"type": "entity", "entityAliasId": alias}
            cfg["title"] = text
            cfg["settings"].update({"buttonText": text, "methodName": method, "methodParams": params,
                                    "oneWayElseTwoWay": False, "requestTimeout": 6000,
                                    "styleButton": {"isRaised": True, "isPrimary": False,
                                                    "bgColor": color, "textColor": "#ffffff"}})
        return fn

    room_keys = ["people", "vacant_s", "auto_off_s", "light", "fan", "auto", "presence_src", "ai_event"]
    w = 24 // len(rooms)                           # 1 phòng: thẻ rộng cả màn hình
    for i, room in enumerate(rooms):
        col = i * w
        add("html_value_card", html_card(aliases[room], room_keys, ROOM_HTML, room), 0, col, w, 5)
        for j, (text, method, params, color) in enumerate(ROOM_BUTTONS):
            add("rpc_button", rpc_button(aliases[room], text, method, params, color),
                5 + (j // 2) * 2, col + (j % 2) * (w // 2), w // 2, 2)

    palette = ["#1565c0", "#2e7d32", "#ef6c00", "#6a1b9a"]

    def chart(cfg):
        cfg["datasources"] = [{"type": "entity", "entityAliasId": aliases[r],
                               "dataKeys": [data_key("people", f"{r} – số người", palette[i % len(palette)])]}
                              for i, r in enumerate(rooms)]
        cfg["title"], cfg["showTitle"], cfg["useDashboardTimewindow"] = "Số người theo thời gian", True, True
    add("time_series_chart", chart, 11, 0, 24, 6)

    def alarms(cfg):
        cfg["alarmSource"] = {"type": "entity", "entityAliasId": all_rooms,
                              "dataKeys": cfg.get("alarmSource", {}).get("dataKeys", [])}
        cfg["title"], cfg["showTitle"] = "Cảnh báo", True
    add("alarms_table", alarms, 17, 0, 24, 6)

    alias_cfg = {all_rooms: {"id": all_rooms, "alias": "All rooms", "filter": {
        "type": "deviceType", "resolveMultiple": True, "deviceType": device_type, "deviceTypes": [device_type],
        "deviceNameFilter": ""}}}
    for name, aid in aliases.items():
        alias_cfg[aid] = {"id": aid, "alias": name, "filter": {
            "type": "entityName", "resolveMultiple": False, "entityType": "DEVICE", "entityNameFilter": name}}

    return {
        "title": "Smart Room",
        "name": "Smart Room",
        "configuration": {
            "description": "Giám sát số người và tự tắt thiết bị khi phòng trống",
            "widgets": widgets,
            "states": {"default": {"name": "Smart Room", "root": True, "layouts": {"main": {
                "widgets": layout,
                "gridSettings": {"backgroundColor": "#eeeeee", "columns": 24, "margin": 10, "outerMargin": True,
                                 "backgroundSizeMode": "100%"}}}}},
            "entityAliases": alias_cfg,
            "filters": {},
            "timewindow": {"selectedTab": 0, "realtime": {"realtimeType": 0, "timewindowMs": 3600000,
                                                          "interval": 5000, "quickInterval": "CURRENT_DAY"},
                           "aggregation": {"type": "NONE", "limit": 25000}},
            "settings": {"stateControllerId": "entity", "showTitle": True, "showDashboardsSelect": False,
                         "showEntitiesSelect": False, "showDashboardTimewindow": True, "showDashboardExport": True,
                         "toolbarAlwaysOpen": True},
        },
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--rooms", nargs="+", default=["Room1", "Room2"])
    ap.add_argument("--device-type", default="room-node")
    ap.add_argument("-o", "--out", default=os.path.join(HERE, "..", "coreiot", "smart_room_dashboard_2rooms.json"))
    a = ap.parse_args()
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(build(a.rooms, a.device_type), f, ensure_ascii=False, indent=2)
    print("Đã ghi", os.path.normpath(a.out))
