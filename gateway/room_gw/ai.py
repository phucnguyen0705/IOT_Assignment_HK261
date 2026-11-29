"""Phát hiện bất thường về sử dụng phòng trên Gateway (T09).

Đầu vào: cửa sổ dữ liệu một phòng (people, light, fan, vacant_s) và thời điểm đánh giá.
Đầu ra: điểm bất thường 0..1 và loại sự kiện:
  AFTER_HOURS   có người ngoài giờ mở cửa
  ENERGY_WASTE  đèn bật suốt cửa sổ trong khi phòng trống lâu
  OVERCROWDED   số người vượt sức chứa
  UNTRACKED_PRESENCE  camera thấy chuyển động mạnh trong khi node vẫn báo phòng trống
  ANOMALY       Isolation Forest đánh giá bất thường nhưng không khớp luật nào
"""
from __future__ import annotations

import logging
import math
import os
import time

log = logging.getLogger(__name__)

FEATURES = ["people_mean", "people_max", "light_duty", "fan_duty", "vacant_max_min",
            "hour_sin", "hour_cos", "weekend"]
MIN_SAMPLES = 5
DEFAULT_RULES = {"open_hour": 7, "close_hour": 21, "capacity": 40, "waste_min": 10, "motion_threshold": 8.0}


def _vals(series):
    return [v for _, v in series]


def extract_features(window: dict, now_ms: int) -> dict[str, float] | None:
    people = _vals(window.get("people", []))
    if len(people) < MIN_SAMPLES:
        return None
    light, fan = _vals(window.get("light", [])), _vals(window.get("fan", []))
    vacant = _vals(window.get("vacant_s", []))
    motion = _vals(window.get("cam_motion", []))
    t = time.localtime(now_ms / 1000)
    hour = t.tm_hour + t.tm_min / 60
    return {
        "people_mean": sum(people) / len(people),
        "people_max": max(people),
        "light_duty": sum(light) / len(light) if light else 0.0,
        "fan_duty": sum(fan) / len(fan) if fan else 0.0,
        "vacant_max_min": max(vacant) / 60 if vacant else 0.0,
        "hour_sin": math.sin(2 * math.pi * hour / 24),
        "hour_cos": math.cos(2 * math.pi * hour / 24),
        "weekend": 1.0 if t.tm_wday >= 5 else 0.0,
        "hour": hour,                       # ba khoá cuối chỉ dùng cho luật, không đưa vào mô hình
        "people_last": people[-1],
        "cam_motion_max": max(motion) if motion else 0.0,
    }


def rule_label(f: dict[str, float], rules: dict) -> str | None:
    if f["people_max"] > rules["capacity"]:
        return "OVERCROWDED"
    open_now = rules["open_hour"] <= f["hour"] < rules["close_hour"] and not f["weekend"]
    if f["people_last"] > 0 and not open_now:          # đang có người tại thời điểm đánh giá
        return "AFTER_HOURS"
    if f["people_max"] == 0 and f["cam_motion_max"] > rules["motion_threshold"]:
        return "UNTRACKED_PRESENCE"
    if f["light_duty"] >= 0.9 and f["people_max"] == 0 and f["vacant_max_min"] >= rules["waste_min"]:
        return "ENERGY_WASTE"
    return None


def to_vector(f: dict[str, float]) -> list[float]:
    return [f[name] for name in FEATURES]


class Detector:
    def __init__(self, model_path: str | None = None, rules: dict | None = None):
        self.rules = dict(DEFAULT_RULES)
        for k, v in (rules or {}).items():                 # config.json có thể ghi số dưới dạng chuỗi
            if k in DEFAULT_RULES:
                try:
                    self.rules[k] = float(v)
                except (TypeError, ValueError):
                    log.warning("Bỏ qua luật AI %s=%r (không phải số), dùng mặc định %s", k, v, DEFAULT_RULES[k])
        self.model = None
        if model_path and os.path.exists(model_path):
            import joblib
            self.model = joblib.load(model_path)

    def evaluate(self, f: dict[str, float]) -> tuple[float, str | None]:
        """Trả (anomaly_score, ai_event); ai_event = None khi bình thường."""
        label = rule_label(f, self.rules)
        if self.model is None:
            return (1.0 if label else 0.0), label
        margin = float(self.model.decision_function([to_vector(f)])[0])   # < 0: bất thường
        score = 1.0 / (1.0 + math.exp(10.0 * margin))
        if label:
            return score, label
        return score, ("ANOMALY" if margin < 0 else None)
