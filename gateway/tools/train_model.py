"""Huấn luyện Isolation Forest từ CSV dữ liệu bình thường; tuỳ chọn đánh giá trên CSV có nhãn.

    python tools/train_model.py --train data/normal.csv --test data/test.csv -o models/iforest.joblib

Cửa sổ 15 phút, trượt 5 phút. Nhãn của cửa sổ = nhãn của mẫu cuối (sự cố đang diễn ra tại thời điểm đánh giá).
Dữ liệu thật: python tools/export_csv.py --db data/gateway.db --device Room1 -o data/room1.csv
"""
import argparse
import csv
import os
import sys
from collections import Counter

import joblib
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from room_gw.ai import Detector, extract_features, to_vector  # noqa: E402

KEYS = ["people", "light", "fan", "vacant_s"]


def load(path):
    with open(path, newline="") as f:
        return [{**r, "ts": int(r["ts"])} for r in csv.DictReader(f)]


def windows(rows, window_min=15, step_min=5):
    if not rows:
        return
    win, step = window_min * 60_000, step_min * 60_000
    t, end, lo, hi = rows[0]["ts"] + win, rows[-1]["ts"], 0, 0
    while t <= end:
        while rows[lo]["ts"] < t - win:
            lo += 1
        while hi < len(rows) and rows[hi]["ts"] < t:
            hi += 1
        chunk = rows[lo:hi]
        data = {k: [(r["ts"], float(r[k])) for r in chunk] for k in KEYS}
        truth = chunk[-1].get("label", "NORMAL") if chunk else "NORMAL"   # sự cố đang diễn ra tại thời điểm t
        yield data, t, truth
        t += step


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", required=True)
    ap.add_argument("--test")
    ap.add_argument("-o", "--out", default="models/iforest.joblib")
    ap.add_argument("--contamination", type=float, default=0.005)
    a = ap.parse_args()

    feats = (extract_features(d, t) for d, t, _ in windows(load(a.train)))
    X = [to_vector(f) for f in feats if f]
    model = make_pipeline(StandardScaler(),
                          IsolationForest(n_estimators=200, contamination=a.contamination, random_state=0))
    model.fit(X)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    joblib.dump(model, a.out)
    print(f"Đã huấn luyện trên {len(X)} cửa sổ, lưu {a.out} ({os.path.getsize(a.out) / 1024:.0f} KB)")

    if a.test:
        det = Detector(a.out)
        tp = fp = fn = tn = wrong = 0
        total, hit = Counter(), Counter()
        for data, t, truth in windows(load(a.test)):
            f = extract_features(data, t)
            if f is None:
                continue
            _, event = det.evaluate(f)
            if truth == "NORMAL":
                fp += event is not None
                tn += event is None
                continue
            total[truth] += 1
            hit[truth] += event is not None
            wrong += event is not None and event != truth
            tp += event is not None
            fn += event is None
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        print(f"Cửa sổ: TP={tp} FP={fp} FN={fn} TN={tn}  precision={prec:.3f} recall={rec:.3f}")
        for k in sorted(total):
            print(f"  {k}: phát hiện {hit[k]}/{total[k]} cửa sổ")
        print(f"  phát hiện nhưng gán sai loại: {wrong}")


if __name__ == "__main__":
    main()
