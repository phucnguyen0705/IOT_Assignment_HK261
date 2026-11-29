"""Giả lập một node phòng (Tasmota) trên broker local để chạy thử Gateway khi chưa có phần cứng.

Phát LWT, tele/<topic>/ROOM, tele/<topic>/STATE; nhận cmnd/<topic>/POWERn, RoomAuto, RoomAutoOff.
    python tools/fake_room.py --host 127.0.0.1 --topic room1 --period 5
"""
import argparse
import json
import random
import time

import paho.mqtt.client as mqtt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--topic", default="room1")
    ap.add_argument("--period", type=float, default=5)
    a = ap.parse_args()

    st = {"people": 3, "vacant_s": 0, "light": 1, "fan": 0, "auto": 1, "auto_off_s": 600}
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fake-{a.topic}")
    if a.user:
        c.username_pw_set(a.user, a.password)
    c.will_set(f"tele/{a.topic}/LWT", "Offline", retain=True)

    def on_connect(client, userdata, flags, rc, props):
        client.publish(f"tele/{a.topic}/LWT", "Online", retain=True)
        client.subscribe(f"cmnd/{a.topic}/#")

    def on_message(client, userdata, msg):
        cmd, val = msg.topic.rsplit("/", 1)[1].upper(), msg.payload.decode().upper()
        if cmd in ("POWER", "POWER1", "POWER2"):
            key = "fan" if cmd == "POWER2" else "light"
            st[key] = (1 - st[key]) if val in ("TOGGLE", "2") else (1 if val in ("ON", "1") else 0)
            client.publish(f"stat/{a.topic}/{'POWER2' if key == 'fan' else 'POWER1'}", "ON" if st[key] else "OFF")
        elif cmd == "ROOMAUTO":
            st["auto"] = 1 if val in ("ON", "1") else 0
        elif cmd == "ROOMAUTOOFF" and val.isdigit():
            st["auto_off_s"] = int(val)

    c.on_connect, c.on_message = on_connect, on_message
    c.connect(a.host, a.port)
    c.loop_start()
    while True:
        st["people"] = max(0, st["people"] + random.choice([-1, 0, 0, 1]))
        st["vacant_s"] = 0 if st["people"] else st["vacant_s"] + int(a.period)
        c.publish(f"tele/{a.topic}/ROOM", json.dumps({**st, "members": "", "rssi_max": -60,
                                                       "chip_temp": 42.0, "wifi_rssi": -55}))
        c.publish(f"tele/{a.topic}/STATE", json.dumps({"POWER1": "ON" if st["light"] else "OFF",
                                                       "POWER2": "ON" if st["fan"] else "OFF"}))
        time.sleep(a.period)


if __name__ == "__main__":
    main()
