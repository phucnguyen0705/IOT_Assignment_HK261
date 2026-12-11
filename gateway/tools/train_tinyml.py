from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import time

import numpy as np

HORIZON_MIN = 10
LOOKBACK_MIN = 120
FEATURES = ["vacant_min", "hour_sin", "hour_cos", "weekend", "entries_30", "occ_60"]
T0 = "2026-09-07"

PERIOD_S = 2.0
WINDOW = 15
HI_MOTION = 3.0
SINCE_CAP_S = 120.0
MOTION_CAP = 30.0
P_FEATURES = ["m_last", "mean_5", "mean_15", "max_15", "frac_15", "since_hi"]

def simulate_presence(days: int, seed: int) -> tuple[np.ndarray, int]:
    rng = random.Random(seed)
    t0 = int(time.mktime(time.strptime(T0, "%Y-%m-%d")))
    occ = np.zeros(days * 1440, dtype=np.int8)
    for day in range(days):
        base = day * 1440
        weekend = time.localtime(t0 + day * 86400 + 43200).tm_wday >= 5
        if not weekend:
            start = 7 * 60 + rng.randrange(0, 60)
            while start < 19 * 60:
                length = rng.choice([45, 90, 120, 150])
                if rng.random() < 0.8:
                    end = min(start + length, 21 * 60)
                    occ[base + start: base + end] = 1
                    m = start + rng.randrange(5, 20)
                    while m < end - 3:
                        if rng.random() < 0.06:
                            gap = rng.choice([1, 1, 2, 2, 3, 4, 6, 8])
                            occ[base + m: base + min(m + gap, end)] = 0
                            m += gap + rng.randrange(3, 15)
                        else:
                            m += 1
                start += length + rng.choice([5, 10, 15, 30, 60, 90])
        for _ in range(rng.randrange(0, 4 if not weekend else 2)):
            m = rng.randrange(6 * 60, 22 * 60)
            occ[base + m: base + m + rng.randrange(1, 6)] = 1
    return occ, t0

def load_csv(path: str) -> tuple[np.ndarray, int]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                ts, people = float(r["ts"]), float(r["people"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(ts) and math.isfinite(people):
                rows.append((ts / 1000 if ts > 1e11 else ts, people))
    if not rows:
        raise SystemExit(f"{path}: không có dòng hợp lệ (cần cột ts, people)")
    rows.sort()
    t0 = int(rows[0][0] // 60 * 60)
    n = int((rows[-1][0] - t0) // 60) + 1
    occ = np.zeros(n, dtype=np.int8)
    for ts, people in rows:
        if people > 0:
            occ[int((ts - t0) // 60)] = 1
    return occ, t0

def features_at(occ: np.ndarray, i: int, t0: int, vacant_min: float) -> list[float]:
    lt = time.localtime(t0 + i * 60)
    hour = lt.tm_hour + lt.tm_min / 60
    win = occ[max(0, i - 30): i + 1]
    entries = int(np.sum((win[1:] == 1) & (win[:-1] == 0)))
    hist = occ[max(0, i - 60): i]
    return [min(vacant_min, 60.0), math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24),
            1.0 if lt.tm_wday >= 5 else 0.0, float(entries), float(hist.mean()) if len(hist) else 0.0]

def build_dataset(occ: np.ndarray, t0: int):
    X, y, vac = [], [], []
    last_occ = -10**9
    for i in range(len(occ) - HORIZON_MIN):
        if occ[i]:
            last_occ = i
            continue
        v = i - last_occ
        if v > LOOKBACK_MIN:
            continue
        X.append(features_at(occ, i, t0, float(v)))
        y.append(1 if not occ[i + 1: i + 1 + HORIZON_MIN].any() else 0)
        vac.append(v)
    return np.array(X, dtype=np.float64), np.array(y, dtype=np.int8), np.array(vac)

def simulate_motion(hours: float, seed: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    n = int(hours * 3600 / PERIOD_S)
    m = np.zeros(n)
    y = np.zeros(n, dtype=np.int8)
    i, present = 0, bool(rng.random() < 0.5)
    while i < n:
        if present:
            length = max(int(rng.uniform(2, 60) * 60 / PERIOD_S), 30)
            seg = np.zeros(length)
            k, active = 0, True
            while k < length:
                run = int(rng.uniform(5, 60) / PERIOD_S) if active else int(rng.uniform(20, 300) / PERIOD_S)
                run = max(1, min(run, length - k))
                if active:
                    level, spread = rng.uniform(4, 28), rng.uniform(0.02, 0.6)
                    seg[k:k + run] = rng.lognormal(math.log(level), spread, run)
                else:
                    seg[k:k + run] = np.abs(rng.normal(rng.uniform(0.6, 1.6), 0.5, run))
                    fid = rng.random(run) < rng.uniform(0.06, 0.2)
                    seg[k:k + run][fid] = rng.uniform(HI_MOTION, 9, int(fid.sum()))
                k += run
                active = not active
            ent = min(length, int(15 / PERIOD_S))
            seg[:ent] = rng.uniform(6, 25, ent)
            seg[-ent:] = rng.uniform(6, 25, ent)
            label = 1
        else:
            length = max(int((rng.uniform(0.5, 5) if rng.random() < 0.4 else rng.uniform(5, 90)) * 60 / PERIOD_S), 15)
            base = rng.uniform(0.3, 1.2) if rng.random() < 0.8 else rng.uniform(1.2, 2.4)
            seg = np.abs(rng.normal(base, 0.35 * base + 0.1, length))
            spikes = rng.random(length) < 0.004
            seg[spikes] = rng.uniform(6, 40, int(spikes.sum()))
            label = 0
        length = min(len(seg), n - i)
        m[i:i + length] = seg[:length]
        y[i:i + length] = label
        i += length
        present = not present
    return np.round(m, 2), y

def load_motion_csv(path: str) -> tuple[np.ndarray, np.ndarray]:
    m, y = [], []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            try:
                v, p = float(r["cam_motion"]), float(r["present"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(v) and v >= 0 and p in (0.0, 1.0):
                m.append(v)
                y.append(int(p))
    if len(m) < 500 or len(set(y)) < 2:
        raise SystemExit(f"{path}: cần ≥ 500 mẫu hợp lệ có cả hai nhãn (cột cam_motion, present)")
    return np.array(m), np.array(y, dtype=np.int8)

def presence_features(m: np.ndarray) -> np.ndarray:
    m = np.minimum(np.asarray(m, dtype=np.float64), MOTION_CAP)
    n = len(m)
    X = np.zeros((n, len(P_FEATURES)))
    last_hi = None
    for i in range(n):
        if m[i] >= HI_MOTION:
            last_hi = i
        w15 = m[max(0, i - WINDOW + 1): i + 1]
        w5 = m[max(0, i - 4): i + 1]
        since = SINCE_CAP_S if last_hi is None else min((i - last_hi) * PERIOD_S, SINCE_CAP_S)
        X[i] = [m[i], w5.mean(), w15.mean(), w15.max(), float((w15 >= HI_MOTION).mean()), since / 60.0]
    return X

def baseline_presence(m: np.ndarray, threshold: float = 4.0, hold_s: float = 10.0) -> np.ndarray:
    out = np.zeros(len(m), dtype=np.int8)
    last = None
    for i, v in enumerate(m):
        if v >= threshold:
            last = i
        out[i] = 1 if last is not None and (i - last) * PERIOD_S <= hold_s else 0
    return out

def hysteresis(p: np.ndarray, on: float, off: float) -> np.ndarray:
    out = np.zeros(len(p), dtype=np.int8)
    state = 0
    for i, v in enumerate(p):
        if v >= on:
            state = 1
        elif v < off:
            state = 0
        out[i] = state
    return out

def cls_metrics(pred: np.ndarray, y: np.ndarray, period_s: float = PERIOD_S) -> dict:
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    return {"accuracy": round(float((pred == y).mean()), 4), "precision": round(prec, 4), "recall": round(rec, 4),
            "f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "false_absent_min": round(fn * period_s / 60, 1), "false_present_min": round(fp * period_s / 60, 1),
            "state_changes": int(np.abs(np.diff(pred.astype(int))).sum())}

def train(X: np.ndarray, y: np.ndarray, seed: int, hidden: int = 8):
    from sklearn.neural_network import MLPClassifier
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std < 1e-6] = 1.0
    clf = MLPClassifier(hidden_layer_sizes=(hidden,), activation="relu", alpha=1e-3, max_iter=600,
                        random_state=seed, early_stopping=True, n_iter_no_change=20)
    clf.fit((X - mean) / std, y)
    return {"mean": mean, "std": std, "w1": clf.coefs_[0].T, "b1": clf.intercepts_[0],
            "w2": clf.coefs_[1][:, 0], "b2": float(clf.intercepts_[1][0])}

def predict(model: dict, X: np.ndarray) -> np.ndarray:
    z = (np.atleast_2d(X) - model["mean"]) / model["std"]
    h = np.maximum(0.0, z @ model["w1"].T + model["b1"])
    return 1.0 / (1.0 + np.exp(-(h @ model["w2"] + model["b2"])))

def auc_score(y: np.ndarray, p: np.ndarray) -> float | None:
    try:
        from sklearn.metrics import roc_auc_score
        return round(float(roc_auc_score(y, p)), 4)
    except ValueError:
        return None

def simulate_policy(occ: np.ndarray, t0: int, decide, fallback_min: int = 10) -> dict:
    light, last_occ, waste, offs, wrong = False, -10**9, 0, 0, 0
    for i in range(len(occ) - HORIZON_MIN):
        if occ[i]:
            light, last_occ = True, i
            continue
        if not light:
            continue
        v = i - last_occ
        if v >= fallback_min or decide(occ, i, t0, v):
            light = False
            offs += 1
            if occ[i + 1: i + 1 + HORIZON_MIN].any():
                wrong += 1
        else:
            waste += 1
    return {"waste_min": waste, "offs": offs, "wrong_offs": wrong,
            "wrong_rate": round(wrong / offs, 4) if offs else 0.0}

def policy_cost(r: dict, wrong_cost_min: float) -> float:
    return r["waste_min"] + wrong_cost_min * r["wrong_offs"]

def ml_decide(model: dict, threshold: float, min_vacant: int = 1):
    def decide(o, i, t, v):
        return v >= min_vacant and predict(model, np.array(features_at(o, i, t, float(v))))[0] >= threshold
    return decide

def pick_threshold(model: dict, occ: np.ndarray, t0: int, wrong_cost_min: float = 10.0) -> float:
    best = None
    for thr in np.arange(0.5, 0.96, 0.05):
        c = policy_cost(simulate_policy(occ, t0, ml_decide(model, float(thr))), wrong_cost_min)
        if best is None or c < best[0]:
            best = (c, round(float(thr), 2))
    return best[1]

def evaluate_off(model: dict, occ: np.ndarray, t0: int, threshold: float, wrong_cost: float) -> dict:
    X, y, _ = build_dataset(occ, t0)
    p = predict(model, X)
    r = cls_metrics((p >= threshold).astype(int), y, 60.0)
    for k in ("false_absent_min", "false_present_min", "state_changes"):
        r.pop(k)
    policy = {f"fixed_{k}min": simulate_policy(occ, t0, lambda o, i, t, v, k=k: v >= k, 10) for k in (1, 3, 5, 7, 10)}
    policy["tinyml"] = simulate_policy(occ, t0, ml_decide(model, threshold))
    cost = {k: policy_cost(v, wrong_cost) for k, v in policy.items()}
    best_fixed = min((k for k in policy if k.startswith("fixed")), key=lambda k: cost[k])
    return {"samples": int(len(y)), "positive_rate": round(float(y.mean()), 4), **r, "auc": auc_score(y, p),
            "threshold": threshold, "policy": policy, "cost": cost, "best_fixed": best_fixed,
            "wrong_cost_min": wrong_cost}

def _fmt(v: float) -> str:
    return f"{float(v):.6g}"

def _berry_map(name: str, model: dict, threshold: float, feats: list[str], extra: dict) -> str:
    rows = ",\n    ".join("[" + ", ".join(_fmt(w) for w in row) + "]" for row in model["w1"])
    ext = "".join(f'  "{k}": {_fmt(v)},\n' for k, v in extra.items())
    return f"""# {name}: MLP {len(feats)}-{len(model['b1'])}-1 (ReLU, sigmoid). Đặc trưng: {", ".join(feats)}
{name} = {{
  "threshold": {_fmt(threshold)},
{ext}  "mean": [{", ".join(_fmt(v) for v in model['mean'])}],
  "std": [{", ".join(_fmt(v) for v in model['std'])}],
  "w1": [
    {rows}
  ],
  "b1": [{", ".join(_fmt(v) for v in model['b1'])}],
  "w2": [{", ".join(_fmt(v) for v in model['w2'])}],
  "b2": {_fmt(model['b2'])}
}}
"""

def export_berry(models: dict, path: str, meta: dict) -> None:
    text = ("# TinyML Room1 – sinh tự động bởi gateway/tools/train_tinyml.py, không sửa tay.\n"
            f"# {json.dumps(meta, ensure_ascii=False)}\n"
            f'TINYML_VERSION = "{meta["version"]}"\n')
    if "presence" in models:
        m, thr = models["presence"]
        text += _berry_map("TINYML_PRES", m, thr, P_FEATURES,
                           {"off": round(thr - 0.2, 2), "hi_motion": HI_MOTION, "period_s": PERIOD_S,
                            "window": WINDOW, "since_cap_s": SINCE_CAP_S, "motion_cap": MOTION_CAP})
    if "off" in models:
        m, thr = models["off"]
        text += _berry_map("TINYML_OFF", m, thr, FEATURES, {"horizon_min": HORIZON_MIN})
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def export_json(models: dict, path: str, meta: dict) -> None:
    out = {"meta": meta}
    for name, (m, thr) in models.items():
        out[name] = {"features": P_FEATURES if name == "presence" else FEATURES, "threshold": thr,
                     **{k: np.asarray(v).tolist() for k, v in m.items()}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

def export_tflite(models: dict, data: dict, out_dir: str) -> list[str]:
    import tensorflow as tf
    written = []
    for name, (m, _) in models.items():
        n_in, n_h = len(m["mean"]), len(m["b1"])
        w1 = (m["w1"] / m["std"]).T
        b1 = m["b1"] - (m["w1"] * (m["mean"] / m["std"])).sum(axis=1)
        inp = tf.keras.Input(shape=(n_in,), dtype=tf.float32)
        hid = tf.keras.layers.Dense(n_h, activation="relu")
        out = tf.keras.layers.Dense(1, activation="sigmoid")
        km = tf.keras.Model(inp, out(hid(inp)))
        hid.set_weights([w1.astype(np.float32), b1.astype(np.float32)])
        out.set_weights([m["w2"].reshape(n_h, 1).astype(np.float32), np.array([m["b2"]], np.float32)])
        idx = np.random.default_rng(0).choice(len(data[name]), min(3000, len(data[name])), replace=False)
        rep = data[name][idx].astype(np.float32)
        conv = tf.lite.TFLiteConverter.from_keras_model(km)
        conv.optimizations = [tf.lite.Optimize.DEFAULT]
        conv.representative_dataset = lambda rep=rep: ([r[None, :]] for r in rep)
        conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
        blob = conv.convert()
        p = os.path.join(out_dir, "docs", f"tinyml_{name}.tflite")
        with open(p, "wb") as f:
            f.write(blob)
        written.append(p)
    return written

def run_presence(a):
    if a.motion_csv:
        m, y = load_motion_csv(a.motion_csv)
        c1, c2 = int(len(m) * 0.6), int(len(m) * 0.8)
        parts = [(m[:c1], y[:c1]), (m[c1:c2], y[c1:c2]), (m[c2:], y[c2:])]
    else:
        parts = [simulate_motion(a.hours, a.seed), simulate_motion(a.hours / 3, a.seed + 500),
                 simulate_motion(a.hours / 3, a.seed + 1000)]
    (mt, yt), (mv, yv), (ms, ys) = parts
    Xt = presence_features(mt)
    model = train(Xt, yt, a.seed, a.hidden)
    pv = predict(model, presence_features(mv))
    thr = max((round(float(t), 2) for t in np.arange(0.4, 0.81, 0.05)),
              key=lambda t: cls_metrics(hysteresis(pv, t, t - 0.2), yv)["f1"])
    ps = predict(model, presence_features(ms))
    report = {"samples": int(len(ys)), "auc": auc_score(ys, ps), "threshold_on": thr,
              "threshold_off": round(thr - 0.2, 2),
              "tinyml": cls_metrics(hysteresis(ps, thr, thr - 0.2), ys),
              "rule_threshold_4_hold_10s": cls_metrics(baseline_presence(ms), ys)}
    return model, thr, report, Xt

def run_off(a):
    if a.csv:
        full, t0 = load_csv(a.csv)
        c1, c2 = int(len(full) * 0.6), int(len(full) * 0.8)
        occ, val_occ, test_occ = full[:c1], full[c1:c2], full[c2:]
        val_t0, test_t0 = t0 + c1 * 60, t0 + c2 * 60
    else:
        occ, t0 = simulate_presence(a.days, a.seed)
        val_occ, val_t0 = simulate_presence(max(7, a.days // 3), a.seed + 500)
        test_occ, test_t0 = simulate_presence(max(7, a.days // 3), a.seed + 1000)
    X, y, _ = build_dataset(occ, t0)
    if len(y) < 200 or y.min() == y.max():
        raise SystemExit("Dữ liệu OFF quá ít hoặc chỉ có một nhãn; cần nhiều ngày dữ liệu hơn")
    model = train(X, y, a.seed, a.hidden)
    thr = pick_threshold(model, val_occ, val_t0, a.wrong_cost)
    return model, thr, evaluate_off(model, test_occ, test_t0, thr, a.wrong_cost), X

def main(argv=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--simulate", action="store_true", help="dùng dữ liệu mô phỏng cho phần không có CSV")
    ap.add_argument("--csv", help="CSV xuất từ Gateway (ts, people) cho mô hình OFF")
    ap.add_argument("--motion-csv", help="CSV (cam_motion, present) cho mô hình PRESENCE")
    ap.add_argument("--task", choices=("all", "presence", "off"), default="all")
    ap.add_argument("--days", type=int, default=42, help="OFF: số ngày mô phỏng để huấn luyện")
    ap.add_argument("--hours", type=float, default=72, help="PRESENCE: số giờ mô phỏng để huấn luyện")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--hidden", type=int, default=8)
    ap.add_argument("--wrong-cost", type=float, default=10.0,
                    help="OFF: một lần tắt nhầm được tính bằng bao nhiêu phút đèn sáng phòng trống khi chọn ngưỡng")
    ap.add_argument("--tflite", action="store_true", help="xuất thêm TFLite int8 (cần TensorFlow)")
    ap.add_argument("--out-dir", default="..", help="thư mục gốc dự án (ghi room1_tasmota/, docs/)")
    a = ap.parse_args(argv)
    if a.task in ("all", "presence") and not (a.simulate or a.motion_csv):
        ap.error("mô hình PRESENCE cần --motion-csv hoặc --simulate")
    if a.task in ("all", "off") and not (a.simulate or a.csv):
        ap.error("mô hình OFF cần --csv hoặc --simulate")

    models, data, report = {}, {}, {}
    if a.task in ("all", "presence"):
        m, thr, r, X = run_presence(a)
        models["presence"], data["presence"], report["presence"] = (m, thr), X, r
    if a.task in ("all", "off"):
        m, thr, r, X = run_off(a)
        models["off"], data["off"], report["off"] = (m, thr), X, r
    meta = {"version": time.strftime("%Y%m%d") + f"-s{a.seed}",
            "params": {k: int(v[0]["w1"].size + v[0]["b1"].size + v[0]["w2"].size + 1) for k, v in models.items()},
            "source": {"presence": a.motion_csv or "simulate", "off": a.csv or "simulate"}}
    report["meta"] = meta

    out = os.path.abspath(a.out_dir)
    for sub in ("room1_tasmota", "docs"):
        os.makedirs(os.path.join(out, sub), exist_ok=True)
    export_berry(models, os.path.join(out, "room1_tasmota", "tinyml_model.be"), meta)
    export_json(models, os.path.join(out, "docs", "tinyml_model.json"), meta)
    if a.tflite:
        report["tflite"] = [os.path.relpath(p, out) for p in export_tflite(models, data, out)]
    with open(os.path.join(out, "docs", "tinyml_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report

if __name__ == "__main__":
    main()
