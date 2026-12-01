# script.md – Task, module, mô tả, kết quả đạt được và rules

Dự án **Smart Room (TinyML, 2 phòng)**. Tệp này liệt kê các **module** của hệ thống, các **task** đã và đang làm,
**kết quả** đạt được, và các **rules** (quy tắc) mà mã nguồn, cấu hình và người làm phải tuân theo.

Trạng thái: ✅ đã chạy trên hệ thống thật · ⚠️ có mã nguồn, cần build/cấu hình/chạy thử · ⏳ chưa làm.

---

## 1. Module

| # | Module | Vị trí | Chạy trên | Mô tả | Mã đánh giá |
|---|---|---|---|---|---|
| M1 | Room node (Berry) | `room1_tasmota/room.be` | ESP32-S3 Room1 và Room2 | Điều khiển đèn/quạt (Power1/Power2), nhận mẫu chuyển động (MQTT hoặc BLE), chạy TinyML PRESENCE và OFF, tính `people`/`vacant_s`, gửi `tele/roomN/ROOM` mỗi 10 s, trang web `/room`, tự tắt khi mất MQTT, các lệnh `RoomAuto`, `RoomAutoOff`, `RoomML`, `RoomMotion`, `RoomBle` | T03, T04, T07 |
| M2 | Mô hình TinyML | `room1_tasmota/tinyml_model.be` | ESP32-S3 (cả 2) | Trọng số 2 mô hình MLP 6-8-1 (65 tham số mỗi mô hình), do M7 sinh ra | T04 |
| M3 | Khởi động | `room1_tasmota/autoexec.be` | ESP32-S3 (cả 2) | Nạp `tinyml_model.be` (nếu có) rồi đến `room.be` | – |
| M4 | Firmware Tasmota | `room1_tasmota/platformio_override.ini`, `user_config_override.h` | PC (PlatformIO) | Env `tasmota32s3-room` (Room1, không BLE) và `tasmota32s3-room-ble` (Room2, `-DROOM_BLE` → `USE_MI_ESP32`) | T03, T14 |
| M5 | Cấu hình Room2 | `room2_tasmota/` | ESP32-S3 Room2 | Lệnh Console: đèn GPIO45 (Relay1), quạt GPIO48 (Relay2), `Topic room2`, `SetOption115 1` (bật BLE) | T03 |
| M6 | App camera điện thoại | `phone_cam_ble/` | OPPO A6, Android 16 | CameraX lấy ảnh 2 s/lần. `MotionMeter`: ảnh xám 64×48, trung bình độ lệch giữa 2 ảnh. ML Kit đếm khuôn mặt (max 3 mẫu). `BleBeacon`: phát gói Manufacturer Data 0xFFFF gồm `SR 01, phòng, seq, motion×100, người, cờ` | T03, N05 |
| M7 | Huấn luyện TinyML | `gateway/tools/train_tinyml.py` | PC | Lấy dữ liệu mô phỏng hoặc CSV thật → huấn luyện MLP → xuất Berry, JSON, TFLite int8, báo cáo | T05 |
| M8 | IoT Gateway | `gateway/room_gw/gateway.py`, `tasmota.py` | PC | MQTT local ↔ CoreIOT, phân phối RPC (`setLight`, `setFan`, `setRelay`, `allOff`, `setAuto`, `getState`, `upgradeFirmware`), tính `entered`, outbox SQLite, chuyển tiếp các trường `cam_*` của Room2 | T08 |
| M9 | Kết nối CoreIOT | `gateway/room_gw/coreiot.py` | PC | Gateway MQTT API `v1/gateway/*`: connect/telemetry/attributes/rpc cho Room1 và Room2 | T15 |
| M10 | Camera Room1 | `gateway/room_gw/camera.py` | PC | Webcam laptop hoặc IP Webcam → `cam_motion`, YOLOX + YuNet đếm người → `smartroom/room1/motion`, `/count` | T04 |
| M11 | AI Gateway | `gateway/room_gw/ai.py`, `tools/train_model.py` | PC | Luật AFTER_HOURS, ENERGY_WASTE, OVERCROWDED, UNTRACKED_PRESENCE + Isolation Forest, áp dụng cho từng phòng | T09 |
| M12 | Web UI + sự kiện | `gateway/room_gw/web.py`, `templates/` | PC :8080 | Trạng thái 2 phòng, nút điều khiển, biểu đồ, `/events` (sự kiện AI kèm ảnh, CSV), `/firmware/*.bin` | T10, N06, T14 |
| M13 | OTA | `gateway/room_gw/ota.py` | PC | Shared attributes `fw_title`/`fw_url`/`fw_version` → `OtaUrl` + `Upgrade 1`, báo `fw_state` | T14 |
| M14 | RuleChain | `coreiot/rule_*.js` | CoreIOT | 4 nhánh: tự tắt, tự bật đèn, tự bật quạt, phòng tràn (liên phòng qua quan hệ `Pair`) | T12 |
| M15 | Dashboard, alarm | `coreiot/*.json`, `tools/make_dashboard.py` | CoreIOT | Dashboard 1 phòng và 2 phòng, alarm `ai_alert`, `cam_online`, `people` | T11, T13 |

---

## 2. Task

### 2.1. Room1 và nền tảng (đã có)

| # | Task | Module | Mô tả | Kết quả đạt được | TT |
|---|---|---|---|---|---|
| 1 | Build firmware Room1 | M4 | Tasmota `tasmota32s3-room` có Berry | Mạch chạy, đổi chức năng chỉ cần tải tệp `.be`, không phải build lại | ✅ |
| 2 | Điều khiển đèn/quạt | M1 | Relay1 GPIO48, NeoPixel GPIO45 đóng vai quạt | Bật/tắt qua Console, web `/room`, dashboard, rule chain | ✅ |
| 3 | TinyML PRESENCE | M1, M2, M7 | MLP 6 đặc trưng chuyển động → có người hay không | F1 0,939 (luật ngưỡng: 0,730), AUC 0,990, báo nhầm "trống" 44 phút (luật ngưỡng: 272) | ✅ |
| 4 | TinyML OFF | M1, M2, M7 | Phòng vừa trống: tắt ngay hay chờ | Chi phí 909 (chờ cố định 5 phút: 924; 10 phút: 1003) | ✅ |
| 5 | Gateway + CoreIOT | M8, M9 | Gateway API, tự tạo thiết bị con, RPC, attributes | Room1 tự xuất hiện, RPC hai chiều, `auto_off_s` đồng bộ xuống mạch | ✅ |
| 6 | Camera + đếm người Room1 | M10 | Webcam → motion; YOLOX + YuNet đếm người | ~0,7 s/ảnh trên CPU, `people` đúng số người khi TinyML báo có người | ✅ |
| 7 | AI Gateway | M11 | Luật + Isolation Forest | precision 0,833, recall 0,935 | ✅ |
| 8 | Web UI, trung tâm sự kiện | M12 | :8080, `/events` | Sự kiện có ảnh, lọc, xuất CSV | ✅ |
| 9 | RuleChain 3 nhánh | M14 | Tự bật đèn/quạt, tự tắt | Đèn/quạt tự bật khi có người vào, tự tắt sau `auto_off_s` | ✅ |
| 10 | OTA Room1 | M13 | Qua shared attributes | Ngày 29/11: `fw_state` UPDATED, phiên bản 1.0.2 | ✅ |
| 11 | Dashboard, alarm | M15 | Import, cấu hình thông báo | Đã có tệp, còn phải import và chụp màn hình | ⚠️ |

### 2.2. Room2 + camera điện thoại qua BLE (mới)

| # | Task | Module | Mô tả | Kết quả đạt được | TT |
|---|---|---|---|---|---|
| 12 | Chọn giao thức điện thoại → mạch | – | So sánh ESP-NOW và BLE | Chọn **BLE advertising**: Android không gửi được ESP-NOW; BLE không cần ghép đôi, nhiều mạch nghe được cùng lúc | ✅ |
| 13 | App camera Android | M6 | CameraX + `MotionMeter` + ML Kit + `BleBeacon` (AdvertisingSet, legacy, ~100 ms) | Đã build bằng dòng lệnh (JDK 17 + Android SDK, task F1) và cài lên OPPO A6 qua adb (task F2). Cần chạy cùng mạch Room2 | ✅ cài / ⚠️ chạy cùng mạch |
| 14 | Firmware Room2 có BLE | M4 | Env `tasmota32s3-room-ble`, `USE_MI_ESP32` | Có cấu hình build. Build bằng task E1, nạp lần đầu bằng task E2 (esptool), OTA bằng task E3 (chọn room2) | ⚠️ |
| 15 | Nhận BLE trong Berry | M1 | `BLE.adv_cb`: lọc company 0xFFFF, magic `SR 01`, số phòng, bỏ gói trùng `seq`, đưa vào `on_motion`/`on_count` | Room2 chạy cùng TinyML với Room1 mà không cần huấn luyện lại (công thức chuyển động giống nhau) | ⚠️ |
| 16 | Chân GPIO Room2 | M1, M5 | Đèn GPIO45 (Relay1), quạt GPIO48 (Relay2) | `room.be` tự bỏ NeoPixel khi GPIO45 là relay, nên dùng chung một tệp cho 2 mạch | ⚠️ |
| 17 | Telemetry camera Room2 | M1, M8 | Mạch gửi `cam_online`, `cam_motion`, `cam_source = phone_ble`, `ble_rssi`; Gateway chuyển tiếp | Alarm Camera offline và Web UI dùng chung cho Room2 | ⚠️ |
| 18 | Một Gateway cho 2 phòng | M8, M9 | `devices: {room1, room2}`, `cameras` chỉ có room1 | Không cần laptop thứ hai, không cần token thứ hai | ⚠️ |
| 19 | Rule chain liên phòng | M14 | `rule_overflow_*` + Change originator (`Pair`) | Phòng có ≥ 2 người thì bật đèn phòng kia | ⚠️ |
| 20 | Dashboard 2 phòng | M15 | `smart_room_dashboard_2rooms.json` | Đã sinh tệp, còn phải import | ⚠️ |
| 21 | Tài liệu | – | README chính, Room1, Room2, CoreIOT, app; tự đánh giá; kịch bản demo | Đã cập nhật | ✅ |
| 22 | Quay minh chứng Room2 | – | Đoạn 14–18 trong `KichBan_Demo.md` | – | ⏳ |

---

## 3. Rules

### 3.1. Bảo mật và cấu hình
1. **Không đọc, in hay commit** `gateway/config.json`, `config.h`, token CoreIOT, mật khẩu MQTT/Wi-Fi. Chỉ đọc
   `gateway/config.example.json`.
2. `.gitignore` loại `gateway/config.json`, `gateway/data/`, `.vscode/`, `.agents/`, `report/`, `*.bin`.
3. Commit không thêm dòng đồng tác giả AI.
4. Thao tác ra bên ngoài (push, sửa CoreIOT, OTA, xoá tệp) phải được người dùng đồng ý.

### 3.2. Phần cứng
5. Room1: đèn **GPIO48** (Relay1, `GPIO48 224`), quạt = **NeoPixel GPIO45** do `room.be` điều khiển (không gán trong
   Module), Relay2 ảo GPIO5.
6. Room2: đèn **GPIO45** (Relay1, `GPIO45 224`), quạt **GPIO48** (Relay2, `GPIO48 225`).
7. Room1 dùng firmware không BLE (`tasmota32s3-room`), Room2 dùng `tasmota32s3-room-ble` và `SetOption115 1`.
   Không nạp nhầm firmware giữa 2 mạch (kể cả qua OTA).
8. Wi-Fi 2,4 GHz, cùng mạng với PC chạy Mosquitto/Gateway.

### 3.3. Giao thức
9. Topic Tasmota: `room1`, `room2`. Chữ số cuối của topic là số phòng, phải khớp với *Phòng số* trên app.
10. Gói BLE: Manufacturer Data company `0xFFFF`, 9 byte `'S' 'R' 01 | phòng | seq | motion×100 (uint16 LE) | người | cờ`.
    Đổi định dạng thì phải sửa **cả** `BleBeacon.kt` và `room.be` (`BLE_MAGIC`, `BLE_LEN`, `on_ble`).
11. Mạch không lọc theo địa chỉ MAC (Android đổi MAC ngẫu nhiên), chỉ lọc theo magic, số phòng, seq.
12. Mức chuyển động trên điện thoại phải giữ **đúng công thức** của `camera.py` (ảnh xám 64×48, 2 s/mẫu); nếu đổi thì phải
    huấn luyện lại TinyML.
13. Telemetry mới: cập nhật `tasmota.py` (`ROOM_NUMERIC`), README Room1/Room2, README CoreIOT, dashboard nếu cần.
14. Mỗi Gateway có một token riêng; không chạy 2 Gateway cùng một token. Bản hiện tại chỉ có **một** Gateway.

### 3.4. Mã nguồn
15. Python: ruff (`gateway/ruff.toml`, dòng ≤ 120), có type hint, chú thích tiếng Việt ngắn.
16. Berry chạy strict mode. `room.be` phải chạy được khi thiếu `tinyml_model.be` và khi firmware không có BLE.
17. `room.be`, `tinyml_model.be`, `autoexec.be` **dùng chung** cho 2 mạch. Không tách bản riêng cho Room2; khác biệt
    giữa 2 mạch đặt ở cấu hình Tasmota (GPIO, Topic, SetOption).
18. Không sửa tay `tinyml_model.be`; sinh lại bằng `train_tinyml.py`, rồi nạp lên **cả hai** mạch.

### 3.5. Vận hành
19. Thứ tự khởi động: Mosquitto → Gateway → Room1 → Room2 + điện thoại → kiểm tra CoreIOT.
20. Tiến trình chạy lâu (Gateway, build, theo dõi MQTT) chạy trong VS Code Tasks để người dùng thấy log.
    Task có "(chọn phòng)" hỏi room1/room2; B1 cấu hình Wi-Fi/MQTT/GPIO bằng một lệnh Backlog (`tools/setup_board.py`).
21. App điện thoại phải ở màn hình chính, cắm sạc, tắt tối ưu pin (ColorOS chặn camera của app chạy nền).
