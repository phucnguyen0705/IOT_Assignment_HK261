"""Giao diện giám sát – điều khiển trên Gateway (T10). Dữ liệu đọc từ SQLite nên dùng được khi mất Internet."""
from __future__ import annotations

import os

from flask import Flask, Response, abort, jsonify, render_template, request, send_from_directory

from . import tasmota
from .store import now_ms


def _int_arg(name: str, default: int, lo: int, hi: int) -> int:
    """Tham số truy vấn số nguyên; sai định dạng dùng giá trị mặc định, ngoài khoảng thì kẹp lại."""
    try:
        v = int(request.args.get(name, default))
    except ValueError:
        v = default
    return max(lo, min(hi, v))


def _json_body() -> dict:
    body = request.get_json(force=True, silent=True)
    return body if isinstance(body, dict) else {}


def create_app(gw) -> Flask:
    app = Flask(__name__)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/devices")
    def devices():
        return jsonify(devices=gw.snapshot(), **gw.status())

    @app.get("/api/history")
    def history():
        device = request.args.get("device", "")
        key = request.args.get("key", "humidity")
        minutes = _int_arg("minutes", 60, 1, 7 * 24 * 60)
        rows = gw.store.history(device, key, now_ms() - minutes * 60_000)
        return jsonify(points=rows)

    @app.get("/api/camera/<node>")
    def camera(node):
        cam = gw.cameras.get(node)
        if cam is None or cam.latest is None:
            return jsonify(error="no image"), 404
        return Response(cam.latest, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})

    firmware_dir = os.path.abspath(gw.cfg.get("firmware_dir", "firmware")) if hasattr(gw, "cfg") else None

    @app.get("/firmware/<path:name>")
    def firmware(name):
        """File firmware cho OTA Tasmota trong LAN (URL gói OTA trên CoreIOT trỏ tới đây)."""
        if not firmware_dir or not name.endswith(".bin"):
            abort(404)
        return send_from_directory(firmware_dir, name, mimetype="application/octet-stream")

    # ---------------------------------------------------------------- Trung tâm sự kiện (N06)
    def _event_filters() -> dict:
        minutes = _int_arg("minutes", 0, 0, 366 * 24 * 60)     # 0 = mọi thời điểm
        return {"device": request.args.get("device") or None, "type_": request.args.get("type") or None,
                "text": (request.args.get("q") or "").strip()[:100] or None,
                "since_ms": now_ms() - minutes * 60_000 if minutes else None}

    @app.get("/events")
    def events_page():
        return render_template("events.html")

    @app.get("/api/events")
    def events():
        return jsonify(events=gw.store.events(_int_arg("limit", 50, 1, 500), **_event_filters()))

    @app.get("/api/events/stats")
    def events_stats():
        minutes = _int_arg("minutes", 0, 0, 366 * 24 * 60)
        return jsonify(gw.store.event_stats(now_ms() - minutes * 60_000 if minutes else 0))

    @app.get("/api/events.csv")
    def events_csv():
        import csv
        import io
        import time as _t
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["time", "device", "type", "detail", "has_image"])
        for e in gw.store.events(10_000, **_event_filters()):
            w.writerow([_t.strftime("%Y-%m-%d %H:%M:%S", _t.localtime(e["ts"] / 1000)), e["device"], e["type"],
                        e["detail"], int(e["image"])])
        return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",           # BOM: Excel đọc đúng tiếng Việt
                        headers={"Content-Disposition": "attachment; filename=smart_room_events.csv"})

    @app.get("/api/events/<int:event_id>/image")
    def event_image(event_id):
        path = gw.store.event_image(event_id)
        root = os.path.realpath(getattr(gw, "snapshot_dir", "") or "")
        if not path or not root or not os.path.realpath(path).startswith(root + os.sep) or not os.path.isfile(path):
            abort(404)
        return send_from_directory(root, os.path.relpath(os.path.realpath(path), root), mimetype="image/jpeg")

    @app.post("/api/relay")
    def relay():
        body = _json_body()
        node, ch, on = body.get("node"), body.get("ch", 1), tasmota.parse_bool(body.get("on"))
        if not isinstance(node, str) or node not in gw.devices:
            return jsonify(success=False, error="unknown node"), 404
        if isinstance(ch, bool) or ch not in (1, 2) or on is None:
            return jsonify(success=False, error="body must be {node, ch: 1|2, on: true|false}"), 400
        ch = int(ch)
        ok = gw.set_relay(node, ch, on)
        gw.store.add_event(gw.devices[node].name, "LOCAL_UI", f"relay{ch}={'ON' if on else 'OFF'}")
        return jsonify(success=ok), (200 if ok else 504)

    @app.post("/api/auto")
    def auto():
        body = _json_body()
        node, on = body.get("node"), tasmota.parse_bool(body.get("on"))
        if not isinstance(node, str) or node not in gw.devices:
            return jsonify(success=False, error="unknown node"), 404
        if on is None:
            return jsonify(success=False, error="body must be {node, on: true|false}"), 400
        gw.send_settings(node, {"auto_mode": on})
        gw.store.add_event(gw.devices[node].name, "LOCAL_UI", f"auto={'ON' if on else 'OFF'}")
        return jsonify(success=True)

    return app
