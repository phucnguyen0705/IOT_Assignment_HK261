# Room2 – ESP32-S3 thứ hai + camera điện thoại Android qua BLE

Room2 chỉ thêm **1 mạch ESP32-S3** và **1 điện thoại Android**  làm camera. Mạch Room2 nối
Wi-Fi tới **cùng Mosquitto và Gateway** với Room1, 

```
Điện thoại (app phone_cam_ble) ──BLE advertising, 2 s──► ESP32-S3 Room2 (room.be + TinyML)
                                                              │ MQTT tele/room2/ROOM
Webcam laptop ─► Gateway (PC) ─MQTT─► Room1 ──────────────────┴─► Gateway ─► CoreIOT (Room1, Room2, rule chain)
```

| | Room1 | Room2 |
|---|---|---|
| Firmware | `tasmota32s3-room` (không BLE) | **`tasmota32s3-room-ble`** (có BLE: `USE_MI_ESP32` + Berry `BLE`) |
| Đèn (Relay1, `Power1`) | GPIO48 | GPIO48 (giống Room1) |
| Quạt (Relay2, `Power2`) | NeoPixel GPIO45 (relay ảo GPIO5) | NeoPixel GPIO45 (relay ảo GPIO5, giống Room1) |
| Camera | Webcam laptop → Gateway → MQTT `smartroom/room1/motion`, `/count` | **Điện thoại → BLE → mạch** (không qua Gateway) |
| Chương trình Berry | `room1_tasmota/room.be`, `autoexec.be`, `tinyml_model.be` | **Dùng chung đúng 3 tệp đó** |

`room.be` tự nhận ra mình là Room2: số phòng lấy từ chữ số cuối của `Topic` (`room2` → 2). Firmware có BLE thì bật
nhận camera BLE.

**ESP-NOW hay BLE:** ESP-NOW là khung Wi-Fi riêng của Espressif. Android không có API gửi loại khung này, nên
điện thoại không thể nói ESP-NOW. BLE advertising thì Android hỗ trợ sẵn, ESP32-S3 quét được, không cần ghép đôi.


**Nhanh nhất:** Run Task **0.2 CỤM 2** (chọn `room2`) chạy liền 2.1 → 2.2 → 2.3 → 2.4 → chờ → 2.5 (mục 1 đến 4
bên dưới). Đóng Serial Monitor trước; bước nào lỗi thì cụm dừng, xem bảng lỗi cuối tệp rồi chạy lại riêng task đó.
Nạp `.factory.bin` (2.2) xoá cấu hình và tệp Berry: nếu trang web của mạch chỉ còn Uptime, BLE, Heap mà không có ô
của phòng thì chạy lại 2.4 → 2.5.

## 1. Build firmware có BLE 
Task **2.1** tự chép `room1_tasmota/platformio_override.ini` và `user_config_override.h` sang `..\tasmota`, rồi build
môi trường **`tasmota32s3-room-ble`**. Cờ `-DROOM_BLE` làm `user_config_override.h` bật `USE_MI_ESP32` và đặt tên
`Room2 v1.0.0`. Lần đầu mất 10–20 phút.
- `tasmota32s3-room-ble.factory.bin`: dùng để nạp lần đầu qua USB bằng 2.2.

Build bằng tay: trong VS Code mở thư mục `tasmota`, chọn `env:tasmota32s3-room-ble` trên thanh trạng thái, bấm Build.

## 2. Nạp firmware lần đầu qua USB
Cắm mạch Room2 vào PC, xem số cổng trong **Device Manager → Ports (COM & LPT)**, đóng Serial Monitor, rồi chạy
task **2.2**. Task chạy esptool với `--chip esp32s3 write-flash 0x0 tasmota32s3-room-ble.factory.bin`.
- Báo `Failed to connect`: giữ nút **BOOT**, bấm **RST**, thả BOOT, rồi chạy lại task.
- Sau khi nạp xong, bấm **RST** (hoặc rút cáp ra cắm lại) để mạch chạy firmware mới.

## 3. Cấu hình lần đầu
Task **2.4** → chọn `room2` → nhập cổng COM, tên và mật khẩu Wi-Fi (chỉ Wi-Fi 2,4 GHz, cùng mạng với PC). Script
`gateway/tools/setup_board.py` gửi một lệnh Backlog qua USB gồm Wi-Fi, giờ, GPIO, Topic, MQTT (IP PC tự dò; user và
mật khẩu lấy từ `gateway/config.json`) và `SetOption115 1`, rồi in IP của mạch. Đổi Wi-Fi khi mạch đang online: ở ô
cổng gõ `mqtt`.

Cách gõ tay trong Console:
```
Backlog SSId1 <tên-wifi>; Password1 <mật-khẩu-wifi>
Backlog Timezone 7; NtpServer1 pool.ntp.org
Backlog Module 0; GPIO48 224; GPIO5 225; GPIO45 0; PowerOnState 0
Backlog DeviceName Room2; Topic room2; MqttHost <IP-PC>; MqttPort 1883; MqttUser gateway; MqttPassword <mật-khẩu-MQTT>; TelePeriod 60
SetOption115 1
```
- `GPIO48 224` = Relay1 = đèn (LED thường). `GPIO5 225` = Relay2 = quạt, hiển thị bằng NeoPixel GPIO45.
- **Không** gán GPIO45 trong Module (`GPIO45 0`): `room.be` tự điều khiển NeoPixel.
- `SetOption115 1` bật BLE (MI32). Thiếu lệnh này thì mạch không quét BLE, `RoomBle` báo `packets 0`.

## 4. Gateway
`gateway/config.json`: `"devices": {"room1": "Room1", "room2": "Room2"}`. Mục `cameras` **chỉ có** `room1`.
Chạy lại task **3.1**: log có `Room2 online`, và CoreIOT tự tạo thiết bị `Room2` (profile `room-node`).

## 5. Nạp chương trình Berry, dùng chung với Room1
Task **2.5** → `room2` nạp `tinyml_model.be`, `room.be`, `autoexec.be` qua MQTT, rồi Restart. Cách khác: mở
`http://<IP-mạch>` → Tools → Manage File System → Upload 3 tệp, rồi `Restart 1`.

Log khởi động đúng, xem ở 4.1 hoặc Serial Monitor:
```
ROOM: TinyML 2026xxxx đã nạp
ROOM: chờ camera điện thoại qua BLE (phòng 2)
MQT: tele/room2/ROOM = {"people":0,...,"presence_src":"none"}
```

## 6. Điện thoại
Build và cài app: task **5.1** (một lần), rồi cụm **0.5** (= 5.2 build → 5.3 cài → 5.4 mở app; chi tiết ở [phone_cam_ble/README.md](../phone_cam_ble/README.md)). Trong app,
*Phòng số* = `2`, **Bắt đầu**, đặt điện thoại gần mạch. Chạy task **5.5**, xem kết quả ở **4.1** (room2, hoặc cửa sổ MQTT room2 của cụm 0.3):
```
{"RoomBle":1,"room":2,"online":1,"packets":57,"rssi":-58,"motion":1.23}
```
Telemetry Room2 có thêm: `cam_online` (1/0), `cam_motion`, `cam_source` (`phone_ble`/`offline`), `ble_rssi`,
`presence_src = tinyml`, `ml_presence`.

## 7. CoreIOT
Thiết lập cả 2 phòng, alarm và dashboard: [coreiot/README.md](../coreiot/README.md). Room2 cần thêm server
attribute `phone_cam` = true (bước 5) cho alarm `CAMERA_2_OFFLINE`.

## 8. Lệnh, telemetry
Giống Room1 ([room1_tasmota/README.md](../room1_tasmota/README.md) mục 5, 6), thêm lệnh `RoomBle` (trạng thái nhận
camera BLE). `RoomMotion <số>` vẫn dùng được (thử nhanh bằng 4.2) để thử TinyML khi chưa có điện thoại.

## 9. Sự cố
| Hiện tượng | Cách sửa |
|---|---|
| 2.2 `Failed to connect` | Đóng Serial Monitor; giữ BOOT, bấm RST, thả BOOT; thử cáp USB khác (cáp phải truyền dữ liệu) |
| 2.4 không thấy IP | Sai mật khẩu Wi-Fi, hoặc Wi-Fi 5 GHz; bấm RST rồi xem Serial Monitor |
| Log `firmware không có BLE` | Đang chạy firmware Room1: chạy lại 2.1 và 2.2 với `room2` |
| 2.3 chỉ thấy `ESP-ROM ... entry 0x...` | Mạch chưa có Tasmota (hoặc firmware hỏng): chạy lại 2.2, rồi 2.3 |
| `RoomBle` `packets 0` | Chưa `SetOption115 1`; app chưa Bắt đầu; *Phòng số* trên app khác 2; Topic mạch không phải `room2` |
| `online` lúc 1 lúc 0 | Điện thoại xa hoặc cách tường (RSSI < −85): đặt gần mạch hơn; ColorOS đưa app xuống nền: giữ app trên màn hình |
| Đèn/quạt không đổi | Kiểm tra `Backlog GPIO48 224; GPIO5 225; GPIO45 0` (`Status 0` → `GPIO`); thử tay `Power1`/`Power2` |
| Wi-Fi chập chờn khi bật BLE | ESP32-S3 dùng chung ăng-ten cho Wi-Fi và BLE: bình thường, MQTT tự kết nối lại; tránh đặt mạch xa router |
