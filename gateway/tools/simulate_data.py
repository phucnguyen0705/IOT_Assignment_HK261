"""Sinh dữ liệu mô phỏng một phòng học (mẫu 60 s) để kiểm thử pipeline AI.

Định dạng CSV (giống tools/export_csv.py):
    ts,people,light,fan,vacant_s,label
label = NORMAL | AFTER_HOURS | ENERGY_WASTE | OVERCROWDED

    python tools/simulate_data.py --days 14 --faults 0  --seed 1 -o data/normal.csv
    python tools/simulate_data.py --days 7  --faults 12 --seed 2 -o data/test.csv
"""
import argparse
import csv
import random
import time

STEP_S = 60
OPEN_H, CLOSE_H = 7, 21
AUTO_OFF_S = 600
FAULTS = ["AFTER_HOURS", "ENERGY_WASTE", "OVERCROWDED"]


def day_sessions(rng):
    """Các buổi học trong ngày: (phút bắt đầu, phút kết thúc, số người trung bình)."""
    sessions, start = [], OPEN_H * 60 + rng.randrange(0, 60)
    while start < (CLOSE_H - 2) * 60:
        length = rng.choice([90, 120, 150])
        if rng.random() < 0.75:
            sessions.append((start, min(start + length, CLOSE_H * 60), rng.randint(8, 30)))
        start += length + rng.choice([10, 15, 30, 60])
    return sessions


def simulate(days: int, n_faults: int, seed: int):
    rng = random.Random(seed)
    t0 = int(time.mktime(time.strptime("2026-09-07", "%Y-%m-%d")))   # thứ Hai 00:00 theo giờ máy
    n = days * 1440
    faults = {}
    attempts = 0
    while len(faults) < n_faults:
        attempts += 1
        if attempts > 10_000:                            # các sự cố phải cách nhau > 4 giờ: không đủ ngày để xếp
            raise ValueError(f"Không xếp được {n_faults} sự cố trong {days} ngày; tăng --days hoặc giảm --faults")
        kind = rng.choice(FAULTS)
        day = rng.randrange(days)
        weekday = time.localtime(t0 + day * 86400).tm_wday
        if kind == "AFTER_HOURS":
            start = day * 1440 + rng.choice([22, 23, 1, 4]) * 60
        elif weekday < 5:
            start = day * 1440 + rng.randrange(OPEN_H + 1, CLOSE_H - 2) * 60
        else:
            continue
        if start < n - 120 and all(abs(start - s) > 240 for s in faults):
            faults[start] = (kind, rng.randrange(30, 61))

    sessions = {}
    light = fan = vacant = 0
    label, left = "NORMAL", 0
    for i in range(n):
        day, minute = divmod(i, 1440)
        if day not in sessions:
            weekday = time.localtime(t0 + day * 86400).tm_wday
            sessions[day] = day_sessions(rng) if weekday < 5 else []
        if i in faults:
            label, left = faults[i]

        base = next((p for s, e, p in sessions[day] if s <= minute < e), 0)
        people = max(0, base + rng.randint(-2, 2)) if base else 0
        if base == 0 and OPEN_H * 60 <= minute < CLOSE_H * 60 and sessions[day] and rng.random() < 0.03:
            people = 1                                   # người qua lại giữa các buổi học
        if label == "AFTER_HOURS":
            people = rng.randint(1, 3)
        elif label == "OVERCROWDED":
            people = rng.randint(45, 60)
        elif label == "ENERGY_WASTE":
            people = 0

        vacant = 0 if people else vacant + STEP_S
        # điều khiển như RuleChain: bật đèn khi có người, tắt sau AUTO_OFF_S phòng trống
        if people:
            light = 1
            fan = 1 if people > 10 else fan
        elif vacant >= AUTO_OFF_S:
            light = fan = 0
        if label == "ENERGY_WASTE":                     # chế độ tự động bị tắt: đèn sáng trong phòng trống
            light = 1

        yield {"ts": (t0 + i * STEP_S) * 1000, "people": people, "light": light, "fan": fan,
               "vacant_s": vacant, "label": label}
        if left:
            left -= 1
            if left == 0:
                label = "NORMAL"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--faults", type=int, default=0)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    try:
        rows = list(simulate(a.days, a.faults, a.seed))
    except ValueError as e:
        raise SystemExit(str(e)) from e
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["ts", "people", "light", "fan", "vacant_s", "label"])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
