"""Chạy Gateway: python -m room_gw --config config.json"""
import argparse
import json
import logging
import sys

from .gateway import Gateway
from .web import create_app

PLACEHOLDERS = ("GATEWAY_ACCESS_TOKEN", "change-me")


def load_config(path: str) -> dict:
    """Đọc và kiểm tra config.json; lỗi được báo bằng một dòng dễ hiểu thay vì traceback."""
    try:
        with open(path, encoding="utf-8-sig") as f:       # utf-8-sig: chấp nhận BOM do Notepad ghi
            cfg = json.load(f)
    except FileNotFoundError as e:
        raise SystemExit(f"Không tìm thấy {path}. Sao chép config.example.json thành config.json "
                         "rồi điền thông tin.") from e
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} sai cú pháp JSON ở dòng {e.lineno}, cột {e.colno}: {e.msg} "
                         "(thường do thiếu/thừa dấu phẩy hoặc ngoặc).") from e
    if not isinstance(cfg, dict):
        raise SystemExit(f"{path} phải là một đối tượng JSON {{...}}.")
    for section, keys in (("local_mqtt", ("host",)), ("coreiot", ("host", "access_token"))):
        if not isinstance(cfg.get(section), dict):
            raise SystemExit(f"{path} thiếu mục \"{section}\".")
        for k in keys:
            if not cfg[section].get(k):
                raise SystemExit(f"{path}: thiếu \"{section}.{k}\".")
    token = cfg["coreiot"]["access_token"]
    if token in PLACEHOLDERS:
        raise SystemExit(f"{path}: coreiot.access_token vẫn là \"{token}\". Dán access token của thiết bị "
                         "Smart_Room_Gateway trên CoreIOT.")
    for node, cam in (cfg.get("cameras") or {}).items():
        if not isinstance(cam, dict) or not (cam.get("url") or cam.get("device") is not None):
            raise SystemExit(f"{path}: camera \"{node}\" cần \"url\" (điện thoại) hoặc \"device\" (webcam laptop).")
    return cfg


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart room IoT Gateway")
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    cfg = load_config(args.config)

    logging.basicConfig(level=cfg.get("log_level", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    gw = Gateway(cfg)
    gw.start()
    web = cfg.get("web", {})
    try:
        create_app(gw).run(host=web.get("host", "0.0.0.0"), port=int(web.get("port", 8080)), threaded=True)
    finally:
        gw.stop()


if __name__ == "__main__":
    sys.exit(main())
