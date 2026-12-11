from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

def find_port(room: str) -> str:
    r = subprocess.run([sys.executable, str(Path(__file__).with_name("find_port.py")), room],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr.strip())
    return r.stdout.strip()

def main() -> int:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    room = sys.argv[1]
    port = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].lower() != "auto" else find_port(room)
    import serial
    try:
        s = serial.Serial(port, 115200, timeout=0.5)
    except serial.SerialException as e:
        sys.exit(f"Không mở được {port}: {e}\n(Đóng Serial Monitor hoặc cửa sổ khác đang giữ cổng)")
    print(f"{room}: cổng {port}, khởi động lại mạch và đọc log 15 s...")
    with s:
        s.dtr = False
        s.rts = True
        time.sleep(0.2)
        s.rts = False
        log = []
        end = time.time() + 15
        while time.time() < end:
            line = s.readline().decode(errors="replace").rstrip()
            if line:
                log.append(line)
                print("  " + line)
        s.write(b"\r\nStatus 0\r\n")
        time.sleep(2)
        reply = s.read(30000).decode(errors="replace")
    text = "\n".join(log) + reply
    status = [ln for ln in reply.splitlines() if "STATUS" in ln]
    if not status:
        print("\nKHÔNG thấy Tasmota trả lời.")
        if "entry 0x" in text and "Tasmota" not in text:
            print("Chỉ có bootloader chạy: mạch chưa có Tasmota hoặc firmware hỏng. Chạy lại task 2.2 (nạp firmware).")
        else:
            print("Kiểm tra cáp USB (cắm vào cổng USB của chip), đóng Serial Monitor, bấm RST rồi chạy lại.")
        return 1
    print("\nTasmota đang chạy:")
    for ln in status:
        j = ln[ln.find("{"):]
        try:
            d = json.loads(j)
        except ValueError:
            continue
        for key, fields in (("StatusFWR", ["Version"]), ("StatusNET", ["IPAddress"]),
                            ("StatusMQT", ["MqttHost", "MqttCount"]), ("Status", ["Topic"])):
            if key in d:
                print("  " + ", ".join(f"{f}={d[key].get(f)}" for f in fields))
    return 0

if __name__ == "__main__":
    sys.exit(main())
