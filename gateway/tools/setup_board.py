"""Cấu hình mạch Tasmota (Room1 / Room2) bằng một lệnh: Wi-Fi, giờ, GPIO đèn/quạt, MQTT, BLE.

Gửi một lệnh Backlog qua cổng USB (Serial, dùng cho mạch mới nạp hoặc mất Wi-Fi) hoặc qua MQTT (mạch đang online,
ví dụ khi đổi Wi-Fi). Tài khoản MQTT lấy từ local_mqtt trong config.json (không in ra màn hình); IP PC tự dò.

    python tools/setup_board.py --room room1 --port auto --ssid MyWifi --wifi-pass ****
    python tools/setup_board.py --room room2 --port mqtt --ssid WifiMoi --wifi-pass ****   # mạch đang online

Chân theo phòng (đã chốt):
    room1, room2: đèn GPIO48 (Relay1), quạt = NeoPixel GPIO45 do room.be điều khiển, Relay2 ảo GPIO5
    room2 thêm: bật BLE (SetOption115 1) cho camera điện thoại
"""
from __future__ import annotations

import argparse
import json
import re
import socket
import sys
import time

GPIO = {
    "room1": "Module 0; GPIO48 224; GPIO5 225; GPIO45 0",
    "room2": "Module 0; GPIO48 224; GPIO5 225; GPIO45 0",
}
EXTRA = {"room2": "SetOption115 1"}            # BLE cho camera điện thoại (firmware tasmota32s3-room-ble)


def pc_ip() -> str:
    """IP của card mạng đang ra Internet (không gửi gói nào, chỉ hỏi bảng định tuyến)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]


def check(name: str, value: str) -> None:
    if not value or ";" in value or "\n" in value:
        sys.exit(f"{name} không được trống và không được chứa dấu ';' (Backlog dùng ';' để tách lệnh)")


def build_backlog(a, lc: dict, host: str) -> str:
    n = a.room[-1]
    cmds = [
        "Timezone 7", "NtpServer1 pool.ntp.org",
        GPIO[a.room], "PowerOnState 0",
        f"DeviceName Room{n}", f"FriendlyName1 Room{n}", f"Topic {a.room}",
        f"MqttHost {host}", f"MqttPort {int(lc.get('port', 1883))}",
        f"MqttUser {lc.get('username', 'gateway')}", f"MqttPassword {lc.get('password', '')}",
        "TelePeriod 60",
    ]
    if a.room in EXTRA:
        cmds.append(EXTRA[a.room])
    if a.ssid:                                   # đặt cuối: đổi Wi-Fi làm mạch khởi động lại
        cmds += [f"SSId1 {a.ssid}", f"Password1 {a.wifi_pass}"]
    else:
        cmds.append("Restart 1")
    return "Backlog " + "; ".join(cmds)


def via_serial(port: str, backlog: str, wait_s: float) -> None:
    try:
        import serial
    except ImportError:
        sys.exit("Thiếu pyserial: py -3.13 -m pip install pyserial")
    try:
        ser = serial.Serial(port, 115200, timeout=0.5)
    except serial.SerialException as e:
        sys.exit(f"Không mở được {port}: {e}\n(Đóng Serial Monitor hoặc cửa sổ khác đang giữ cổng)")
    with ser:
        ser.write(b"\r\n")
        time.sleep(0.5)
        ser.reset_input_buffer()
        ser.write(backlog.encode() + b"\r\n")
        print(f"Đã gửi cấu hình qua {port}, chờ mạch khởi động lại và nối Wi-Fi (tối đa {int(wait_s)} s)...")
        end = time.time() + wait_s
        ip = None
        while time.time() < end:
            line = ser.readline().decode(errors="replace").strip()
            if not line:
                continue
            if "Password" not in line:           # không in lại mật khẩu
                print("  " + line)
            m = re.search(r"IP address (\d+\.\d+\.\d+\.\d+)", line)
            if m:
                ip = m.group(1)
            if "MQT: Connected" in line or ("MQT: Connect failed" in line and ip):
                break
        if ip:
            print(f"\nIP của mạch: {ip}  →  mở http://{ip} để tải tệp .be (hoặc dùng task Nạp tệp Berry)")
        else:
            print("\nChưa thấy IP: kiểm tra tên/mật khẩu Wi-Fi (chỉ 2,4 GHz), bấm RST rồi xem Serial Monitor")


def via_mqtt(room: str, lc: dict, backlog: str) -> None:
    import paho.mqtt.client as mqtt
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="smart-room-setup")
    if lc.get("username"):
        c.username_pw_set(lc["username"], lc.get("password"))
    c.connect(lc["host"], int(lc.get("port", 1883)))
    c.loop_start()
    c.publish(f"cmnd/{room}/Backlog", backlog[len("Backlog "):], qos=1).wait_for_publish(5)
    c.loop_stop()
    c.disconnect()
    print(f"Đã gửi cấu hình tới {room} qua MQTT. Mạch khởi động lại; Wi-Fi mới thì PC phải ở cùng mạng.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Cấu hình Wi-Fi, MQTT, GPIO cho mạch Tasmota Room1/Room2")
    ap.add_argument("--room", choices=sorted(GPIO), required=True)
    ap.add_argument("--port", required=True, help="Cổng COM (ví dụ COM5), 'auto' (dò theo MAC trong config.json) hoặc 'mqtt' nếu mạch đang online")
    ap.add_argument("--ssid", default="", help="Tên Wi-Fi 2,4 GHz (bỏ trống: giữ Wi-Fi hiện tại)")
    ap.add_argument("--wifi-pass", default="")
    ap.add_argument("--mqtt-host", default="", help="IP PC chạy Mosquitto (mặc định: tự dò)")
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--wait", type=float, default=60)
    a = ap.parse_args()

    if a.ssid:
        check("Tên Wi-Fi", a.ssid)
        check("Mật khẩu Wi-Fi", a.wifi_pass)
    with open(a.config, encoding="utf-8-sig") as f:
        lc = json.load(f)["local_mqtt"]
    host = a.mqtt_host or pc_ip()
    print(f"{a.room}: MqttHost {host}, {GPIO[a.room]}" + (f"; {EXTRA[a.room]}" if a.room in EXTRA else "")
          + (f"; Wi-Fi '{a.ssid}'" if a.ssid else "; giữ Wi-Fi cũ"))
    backlog = build_backlog(a, lc, host)
    if a.port.lower() == "mqtt":
        via_mqtt(a.room, lc, backlog)
    else:
        port = a.port
        if port.lower() == "auto":
            import subprocess
            r = subprocess.run([sys.executable, str(__import__("pathlib").Path(__file__).with_name("find_port.py")), a.room],
                               capture_output=True, text=True)
            if r.returncode:
                sys.exit(r.stderr.strip())
            port = r.stdout.strip()
            print(f"{a.room}: dùng cổng {port}")
        via_serial(port, backlog, a.wait)
    return 0


if __name__ == "__main__":
    sys.exit(main())
