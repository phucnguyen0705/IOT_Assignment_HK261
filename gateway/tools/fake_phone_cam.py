"""Giả lập ứng dụng IP Webcam để thử Gateway khi chưa có điện thoại.

Phục vụ http://<host>:<port>/shot.jpg: ảnh 320x240 có một khối sáng di chuyển (tạo chuyển động).
    python tools/fake_phone_cam.py --port 8090
rồi đặt "cameras": {"room1": {"url": "http://127.0.0.1:8090/shot.jpg"}} trong config.json.
"""
import argparse
import io
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw


def frame() -> bytes:
    x = int(time.time() * 40) % 280
    img = Image.new("RGB", (320, 240), (40, 44, 52))
    ImageDraw.Draw(img).rectangle([x, 80, x + 40, 160], fill=(230, 230, 230))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] != "/shot.jpg":
            self.send_error(404)
            return
        data = frame()
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8090)
    a = ap.parse_args()
    print(f"Camera giả lập: http://{a.host}:{a.port}/shot.jpg")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()
