"""Xuất dữ liệu của một phòng từ SQLite của Gateway ra CSV để huấn luyện mô hình.

    python tools/export_csv.py --db data/gateway.db --device Room1 --step 60 -o data/room1.csv

Mỗi dòng là một mốc thời gian (bước --step giây) với giá trị mới nhất của từng khoá; cột label = NORMAL.
"""
import argparse
import csv
import sqlite3

KEYS = ["people", "light", "fan", "vacant_s"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--device", required=True)
    ap.add_argument("--step", type=int, default=60)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()

    db = sqlite3.connect(a.db)
    rows = db.execute("SELECT ts, key, value FROM telemetry WHERE device=? AND key IN (?,?,?,?) ORDER BY ts",
                      (a.device, *KEYS)).fetchall()
    if not rows:
        raise SystemExit("Không có dữ liệu cho thiết bị này")
    step = a.step * 1000
    latest, out, next_ts = {}, [], rows[0][0] - rows[0][0] % step + step
    for ts, key, value in rows:
        while ts >= next_ts:
            if len(latest) == len(KEYS):
                out.append({"ts": next_ts, **latest, "label": "NORMAL"})
            next_ts += step
        latest[key] = value
    if len(latest) == len(KEYS):                        # mốc cuối: giá trị mới nhất sau mẫu cuối cùng
        out.append({"ts": next_ts, **latest, "label": "NORMAL"})
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["ts", *KEYS, "label"])
        w.writeheader()
        w.writerows(out)
    print(f"Đã ghi {len(out)} dòng vào {a.out}")


if __name__ == "__main__":
    main()
