"""Tìm cổng COM của mạch ESP32-S3 theo phòng, dựa vào MAC (số serial USB của ESP32-S3 chính là MAC).

MAC từng phòng lấy từ mục "boards" trong config.json, ví dụ:
    "boards": {"room1": "10:20:BA:06:56:F4", "room2": "10:20:BA:06:56:2C"}

    python tools/find_port.py              # liệt kê các mạch ESP32 đang cắm và phòng tương ứng
    python tools/find_port.py room2        # in ra đúng một cổng (ví dụ COM21), dùng trong Run Task

Phòng chưa khai báo MAC: nếu chỉ có đúng một mạch ESP32 chưa thuộc phòng nào thì dùng mạch đó (mạch mới).
Không bao giờ trả về cổng của mạch đã gán cho phòng khác.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from serial.tools import list_ports

ESPRESSIF_VID = 0x303A
CONFIG = Path(__file__).resolve().parent.parent / "config.json"


def boards() -> dict[str, str]:
    try:
        b = json.loads(CONFIG.read_text(encoding="utf-8")).get("boards", {})
    except FileNotFoundError:
        b = {}
    return {room: mac.upper() for room, mac in b.items()}


def esp_ports() -> list[tuple[str, str]]:
    return sorted((p.device, (p.serial_number or "").upper())
                  for p in list_ports.comports() if p.vid == ESPRESSIF_VID)


def main() -> None:
    known = boards()
    ports = esp_ports()
    owner = {mac: room for room, mac in known.items()}
    if len(sys.argv) < 2:
        if not ports:
            print("Không thấy mạch ESP32 nào cắm USB")
        for dev, mac in ports:
            print(f"{dev:6} {mac:18} {owner.get(mac, '(chưa gán phòng)')}")
        return

    room = sys.argv[1]
    if room in known:
        hit = [dev for dev, mac in ports if mac == known[room]]
        if not hit:
            sys.exit(f"Không thấy mạch {room} (MAC {known[room]}) trên USB. Cắm cáp vào cổng USB của chip (không phải cổng UART), "
                     f"hoặc sửa \"boards\" trong config.json")
    else:
        hit = [dev for dev, mac in ports if mac not in owner]
        if len(hit) != 1:
            sys.exit(f"{room} chưa có MAC trong \"boards\" của config.json và có {len(hit)} mạch chưa gán phòng; "
                     f"chạy 'py -3.13 tools/find_port.py' để xem rồi thêm MAC vào config.json")
        print(f"(mạch mới, MAC {dict(ports)[hit[0]]}: thêm vào \"boards\" trong config.json)", file=sys.stderr)
    print(hit[0])


if __name__ == "__main__":
    main()
