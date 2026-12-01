# agent.md – Hướng dẫn cho AI agent làm việc trên dự án Smart Room (TinyML)

Đọc tệp này trước khi sửa mã. Nó mô tả cấu trúc, quy ước và các ràng buộc **không được vi phạm**.

## 1. Hệ thống

| Thành phần | Thư mục | Chạy ở đâu | Ngôn ngữ |
|---|---|---|---|
| Room1 | `room1_tasmota/` | YoloUNO ESP32-S3, firmware Tasmota tự build (`tasmota32s3-room`, không BLE) | Berry (`room.be`, `autoexec.be`, `tinyml_model.be`) – dùng chung 2 phòng |
| Room2 | `room2_tasmota/` | ESP32-S3 thứ hai, firmware `tasmota32s3-room-ble` (MI32 BLE) | Cùng 3 tệp Berry của Room1 |
| Camera Room2 | `phone_cam_ble/` | Điện thoại OPPO A6 Android 16 | Kotlin (CameraX, ML Kit, BLE AdvertisingSet) |
| IoT Gateway | `gateway/room_gw/` | PC Windows, Python 3.13 | Python (paho-mqtt, Flask, SQLite, OpenCV 5, scikit-learn) |
| Công cụ | `gateway/tools/`, `tools/` | PC | Python |
| CoreIOT | `coreiot/` | app.coreiot.io (ThingsBoard) | JS rule script, dashboard JSON |
| Mã nguồn Tasmota | `../tasmota/` (ngoài repo) | PlatformIO | C++ |

Luồng dữ liệu:
```
Webcam ─► Gateway: cam_motion (2 s) ─► smartroom/room1/motion ─► Room1 TinyML PRESENCE ─► có/không người
          Gateway: YOLOX + YuNet đếm người ─► smartroom/room1/count ─► Room1: people = số đếm khi có người
Room1 ─► tele/room1/ROOM (10 s) ─► Gateway ─► v1/gateway/telemetry ─► CoreIOT (RuleChain, alarm, dashboard)
CoreIOT RPC (setLight, setFan, allOff, setAuto, upgradeFirmware) ─► Gateway ─► cmnd/room1/Power1|Power2|...
CoreIOT shared attributes (auto_off_s, auto_mode, fw_title, fw_url, fw_version) ─► Gateway ─► Room1
```

## 2. Ràng buộc bắt buộc

1. **Không đọc, tìm kiếm, in hay trích nội dung `gateway/config.json`** (chứa mật khẩu MQTT và token CoreIOT).
   Chỉ đọc `gateway/config.example.json`. Cần sửa config thật thì đưa người dùng lệnh tự chạy, lệnh không in nội dung.
2. Không đưa token, mật khẩu, SSID/mật khẩu Wi-Fi, IP thật vào tệp được commit. `.gitignore` đã loại
   `gateway/config.json`, `gateway/data/`, `.vscode/`, `.agents/`, `report/`, `*.bin`.
3. Chân GPIO trên Room1 (người dùng đã chốt, không tự đổi):
   - **GPIO48** = Relay1 = **đèn** (LED thường), cấu hình Tasmota `GPIO48 224`.
   - **GPIO45** = **NeoPixel = quạt**, do `room.be` điều khiển (`CFG["rgb_pin"] = 45`), **không** gán trong Module.
   - GPIO5 = Relay2 (quạt, relay ảo để có lệnh `Power2`).
   Room2: **GPIO45** = Relay1 = **đèn** (`GPIO45 224`), **GPIO48** = Relay2 = **quạt** (`GPIO48 225`);
   `room.be` tự bỏ NeoPixel khi GPIO45 là relay.
4. BLE chỉ dùng cho Room2 (điện thoại → mạch, BLE advertising, gói `SR 01`, company 0xFFFF). Không dùng ESP-NOW
   (Android không hỗ trợ). Room1 giữ firmware không BLE. Một Gateway duy nhất cho cả 2 phòng.
5. Tiến trình chạy lâu (Gateway, build firmware, theo dõi MQTT) để người dùng chạy trong VS Code
   (`.vscode/tasks.json`), không chạy ẩn trừ khi được yêu cầu. Không chạy 2 Gateway cùng lúc (trùng token CoreIOT).
6. Thao tác ra bên ngoài (push GitHub, sửa CoreIOT, OTA, xoá tệp) phải được người dùng đồng ý.

## 3. Lệnh thường dùng (chạy trong `gateway/`)

| Việc | Lệnh |
|---|---|
| Chạy Gateway | `py -3.13 -m room_gw --config config.json` (Web UI `http://localhost:8080`, sự kiện `/events`) |
| Huấn luyện + xuất TinyML | `py -3.13 tools/train_tinyml.py --simulate --out-dir ..` |
| Nạp tệp `.be` vào mạch qua MQTT | `py -3.13 tools/upload_be.py ../room1_tasmota/<tệp>.be --restart` |
| Huấn luyện AI Gateway | `py -3.13 tools/simulate_data.py ... ; py -3.13 tools/train_model.py --train data/normal.csv -o models/iforest.joblib` |
| Sinh dashboard | `python tools/make_dashboard.py` (ở thư mục gốc) |
| Kiểm tra mã | `py -3.13 -m ruff check room_gw tools ../tools` |
| Build firmware | `pio run -e tasmota32s3-room` trong `../tasmota` → chép `build_output/firmware/tasmota32s3-room.bin` vào `gateway/firmware/` |

Đặt `PYTHONUTF8=1` khi chạy trong terminal Windows (log tiếng Việt).

## 4. Quy ước mã

- Python: ruff (`gateway/ruff.toml`, dòng ≤ 120), type hint, chú thích tiếng Việt ngắn.
- Berry trên Tasmota chạy **strict mode**: biểu thức đứng riêng (không có tác dụng phụ) là lỗi cú pháp.
- `room.be` phải chạy được cả khi thiếu `tinyml_model.be` (khi đó bỏ qua TinyML).
- Thay đổi telemetry mới: cập nhật `gateway/room_gw/tasmota.py` (`ROOM_NUMERIC`), `room1_tasmota/README.md`,
  `coreiot/README.md`, và dashboard nếu cần hiển thị.
- Sau khi sửa `room.be`/`tinyml_model.be` phải nạp lại vào mạch (`upload_be.py` hoặc Tools → Manage File System).

## 5. OTA (đã kiểm chứng)

Shared attributes trên CoreIOT (Room1), thêm theo thứ tự: `fw_title`, `fw_url`
(`http://<IP-PC>:8080/firmware/tasmota32s3-room.bin`), **cuối cùng** `fw_version`. Gateway (`ota.py`) gửi
`OtaUrl` + `Upgrade 1`, báo `fw_state` DOWNLOADING → UPDATING → VERIFYING → UPDATED, so sánh BuildDateTime trước/sau.
Gán gói qua *OTA updates → Assigned firmware* chỉ cho `fw_state = INITIATED`, không đẩy `fw_url` xuống Gateway.
URL trỏ IP cũ làm mạch kẹt firmware safeboot: xoá `fw_*`, gửi `OtaUrl <URL đúng>` + `Upgrade 1`.

## 6. Sự cố đã gặp

| Hiện tượng | Nguyên nhân |
|---|---|
| Gateway `Not authorized` | `local_mqtt.password` trong config.json sai |
| Mosquitto service không lên | Tệp `passwd` thiếu quyền đọc cho SYSTEM |
| Mạch `AP timeout` | Mạng 5 GHz – ESP32-S3 chỉ bắt 2,4 GHz |
| Build `tasmota.ino.cpp: No such file` | PlatformIO trong VS Code / Defender đụng tệp tạm – xoá tệp, build lại |
| Upload `.be` qua HTTP (`/ufsu`) trả về rỗng | Dùng `tools/upload_be.py` (qua MQTT) |
