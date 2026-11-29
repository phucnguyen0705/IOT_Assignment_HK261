"""Lưu trữ SQLite: lịch sử telemetry, hàng đợi gửi bù (outbox) và nhật ký sự kiện."""
from __future__ import annotations

import os
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (ts INTEGER, device TEXT, key TEXT, value REAL);
CREATE INDEX IF NOT EXISTS idx_tel ON telemetry (device, key, ts);
CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS events (ts INTEGER, device TEXT, type TEXT, detail TEXT);
"""


def now_ms() -> int:
    return int(time.time() * 1000)


class Store:
    def __init__(self, path: str, retention_days: int = 14):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.executescript(SCHEMA)
        cols = {r[1] for r in self._db.execute("PRAGMA table_info(events)")}
        if "image" not in cols:                        # CSDL tạo trước khi có Trung tâm sự kiện
            self._db.execute("ALTER TABLE events ADD COLUMN image TEXT")
        self._db.execute("CREATE INDEX IF NOT EXISTS idx_evt ON events (ts)")
        self._db.commit()
        self._lock = threading.Lock()
        self._retention_ms = retention_days * 86_400_000

    def close(self) -> None:
        """Đóng CSDL; giữ khoá để không đóng giữa chừng một truy vấn của luồng khác."""
        with self._lock:
            self._db.close()

    # ---- telemetry
    def add_telemetry(self, device: str, ts: int, values: dict) -> None:
        rows = [(ts, device, k, float(v)) for k, v in values.items()]
        with self._lock:
            self._db.executemany("INSERT INTO telemetry VALUES (?,?,?,?)", rows)
            self._db.commit()

    def history(self, device: str, key: str, since_ms: int) -> list[tuple[int, float]]:
        with self._lock:
            cur = self._db.execute(
                "SELECT ts, value FROM telemetry WHERE device=? AND key=? AND ts>=? ORDER BY ts",
                (device, key, since_ms))
            return cur.fetchall()

    def window(self, device: str, since_ms: int) -> dict[str, list[tuple[int, float]]]:
        """Mọi khoá của một thiết bị kể từ since_ms, gom theo khoá."""
        out: dict[str, list[tuple[int, float]]] = {}
        with self._lock:
            cur = self._db.execute(
                "SELECT key, ts, value FROM telemetry WHERE device=? AND ts>=? ORDER BY ts",
                (device, since_ms))
            for key, ts, value in cur:
                out.setdefault(key, []).append((ts, value))
        return out

    def purge(self, outbox_max: int = 100_000) -> None:
        """Xoá telemetry cũ hơn thời hạn lưu; outbox giữ tối đa outbox_max bản tin mới nhất (mất mạng rất lâu)."""
        with self._lock:
            self._db.execute("DELETE FROM telemetry WHERE ts<?", (now_ms() - self._retention_ms,))
            self._db.execute("DELETE FROM outbox WHERE id <= (SELECT MAX(id) FROM outbox) - ?", (outbox_max,))
            old = now_ms() - self._retention_ms
            images = [r[0] for r in self._db.execute(
                "SELECT image FROM events WHERE ts<? AND image IS NOT NULL", (old,))]
            self._db.execute("DELETE FROM events WHERE ts<?", (old,))
            self._db.commit()
        for path in images:                            # ảnh của sự kiện đã hết hạn lưu
            try:
                os.remove(path)
            except OSError:
                pass

    # ---- outbox
    def push_outbox(self, topic: str, payload: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO outbox (topic, payload) VALUES (?,?)", (topic, payload))
            self._db.commit()

    def peek_outbox(self, limit: int) -> list[tuple[int, str, str]]:
        with self._lock:
            return self._db.execute(
                "SELECT id, topic, payload FROM outbox ORDER BY id LIMIT ?", (limit,)).fetchall()

    def delete_outbox(self, ids: list[int]) -> None:
        with self._lock:
            self._db.executemany("DELETE FROM outbox WHERE id=?", [(i,) for i in ids])
            self._db.commit()

    def outbox_size(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    # ---- events
    def add_event(self, device: str, type_: str, detail: str = "", image: str | None = None) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO events (ts, device, type, detail, image) VALUES (?,?,?,?,?)",
                                   (now_ms(), device, type_, detail, image))
            self._db.commit()
            return cur.lastrowid

    def events(self, limit: int = 50, device: str | None = None, type_: str | None = None,
               since_ms: int | None = None, until_ms: int | None = None, text: str | None = None) -> list[dict]:
        """Sự kiện mới nhất trước; các bộ lọc bỏ trống thì không áp dụng."""
        where, args = [], []
        for cond, val in (("device=?", device), ("type=?", type_), ("ts>=?", since_ms), ("ts<?", until_ms)):
            if val not in (None, ""):
                where.append(cond)
                args.append(val)
        if text:
            where.append("detail LIKE ?")
            args.append(f"%{text}%")
        sql = "SELECT rowid, ts, device, type, detail, image FROM events"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY ts DESC, rowid DESC LIMIT ?"
        with self._lock:
            rows = self._db.execute(sql, (*args, limit)).fetchall()
        return [dict(id=r[0], ts=r[1], device=r[2], type=r[3], detail=r[4], image=bool(r[5])) for r in rows]

    def event_image(self, event_id: int) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT image FROM events WHERE rowid=?", (event_id,)).fetchone()
        return row[0] if row else None

    def event_stats(self, since_ms: int = 0) -> dict:
        """Số sự kiện theo loại và theo thiết bị kể từ since_ms."""
        with self._lock:
            by_type = self._db.execute("SELECT type, COUNT(*) FROM events WHERE ts>=? GROUP BY type ORDER BY 2 DESC",
                                       (since_ms,)).fetchall()
            by_dev = self._db.execute("SELECT device, COUNT(*) FROM events WHERE ts>=? GROUP BY device ORDER BY 2 DESC",
                                      (since_ms,)).fetchall()
        return {"by_type": dict(by_type), "by_device": dict(by_dev)}
