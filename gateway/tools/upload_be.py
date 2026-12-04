"""Nạp tệp (tinyml_model.be, room.be, ...) vào bộ nhớ của mạch Tasmota qua MQTT, không cần trình duyệt.

Tệp được chia đoạn, mã hoá hex, ghi bằng lệnh Berry `Br` (cmnd/<node>/Br); cuối cùng đọc lại kích thước để kiểm tra.
    python tools/upload_be.py ../room1_tasmota/tinyml_model.be            # MQTT lấy từ config.json
    python tools/upload_be.py ../room1_tasmota/room.be --restart          # nạp rồi khởi động lại mạch
"""
import argparse
import json
import os
import queue
import sys
import time

import paho.mqtt.client as mqtt

CHUNK = 300                       # byte/đoạn: 600 ký tự hex, dưới giới hạn gói MQTT 1200 byte của Tasmota


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--node", default="room1", help="Topic Tasmota của mạch")
    ap.add_argument("--config", default="config.json", help="lấy host/user/password MQTT từ local_mqtt")
    ap.add_argument("--restart", action="store_true", help="Restart 1 sau khi nạp")
    ap.add_argument("--timeout", type=float, default=10)
    a = ap.parse_args()

    with open(a.config, encoding="utf-8-sig") as f:
        lc = json.load(f)["local_mqtt"]
    data = open(a.file, "rb").read()
    name = "/" + os.path.basename(a.file)
    tmp = name + ".tmp"

    replies: queue.Queue = queue.Queue()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="smart-room-upload")
    if lc.get("username"):
        c.username_pw_set(lc["username"], lc.get("password"))
    c.on_message = lambda cl, u, m: replies.put(m.payload.decode(errors="replace"))
    c.connect(lc["host"], int(lc.get("port", 1883)))
    c.subscribe(f"stat/{a.node}/RESULT")
    c.loop_start()
    time.sleep(1)                  # chờ SUBSCRIBE xong rồi mới gửi lệnh, tránh mất phản hồi đầu tiên

    def br(code: str) -> str:
        while not replies.empty():
            replies.get_nowait()
        c.publish(f"cmnd/{a.node}/Br", code, qos=1)
        try:
            while True:
                r = replies.get(timeout=a.timeout)
                if '"Br"' in r:
                    return json.loads(r)["Br"]
        except queue.Empty:
            sys.exit(f"Mạch {a.node} không trả lời lệnh Br (mạch offline hoặc đang ở safeboot?)")

    br(f'f=open("{tmp}","w") f.close()')
    n = (len(data) + CHUNK - 1) // CHUNK
    for i in range(n):
        part = data[i * CHUNK:(i + 1) * CHUNK].hex()
        br(f'f=open("{tmp}","a") f.write(bytes("{part}").asstring()) f.close()')
        print(f"\r  {name}: {min((i + 1) * CHUNK, len(data))}/{len(data)} byte", end="", flush=True)
    print()
    size = br(f'(def () var f=open("{tmp}") var s=f.size() f.close() return s end)()')
    if str(size) != str(len(data)):
        sys.exit(f"Sai kích thước trên mạch ({size} ≠ {len(data)}), giữ nguyên tệp cũ")
    br(f'import path path.remove("{name}") path.rename("{tmp}","{name}")')
    print(f"Đã nạp {name} ({len(data)} byte) vào {a.node}")
    if a.restart:
        c.publish(f"cmnd/{a.node}/Restart", "1", qos=1)
        print("Đã gửi Restart 1 – mạch khởi động lại khoảng 15 s")
    c.loop_stop()
    c.disconnect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
