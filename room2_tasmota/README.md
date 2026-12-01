# Room2 – ESP32-S3 thứ hai + camera điện thoại Android qua BLE

Room2 chỉ thêm **1 mạch ESP32-S3** và **1 điện thoại Android** (OPPO A6, Android 16) làm camera. Mạch Room2 nối
Wi-Fi tới **cùng Mosquitto và Gateway** với Room1, nên không cần thêm laptop hay token CoreIOT.

```
Điện thoại (app phone_cam_ble) ──BLE advertising, 2 s──► ESP32-S3 Room2 (room.be + TinyML)
                                                              │ MQTT tele/room2/ROOM
Webcam laptop ─► Gateway (PC) ─MQTT─► Room1 ──────────────────┴─► Gateway ─► CoreIOT (Room1, Room2, rule chain)
```

| | Room1 | Room2 |
|---|---|---|
| Firmware | `tasmota32s3-room` (không BLE) | **`tasmota32s3-room-ble`** (có BLE: `USE_MI_ESP32` + Berry `BLE`) |
| Đèn (Relay1, `Power1`) | GPIO48 | **GPIO45** |
| Quạt (Relay2, `Power2`) | NeoPixel GPIO45 (relay ảo GPIO5) | **GPIO48** |
| Camera | Webcam laptop → Gateway → MQTT `smartroom/room1/motion`, `/count` | **Điện thoại → BLE → mạch** (không qua Gateway) |
| Chương trình Berry | `room1_tasmota/room.be`, `autoexec.be`, `tinyml_model.be` | **Dùng chung đúng 3 tệp đó** |

`room.be` tự nhận ra mình là Room2: số phòng lấy từ chữ số cuối của `Topic` (`room2` → 2). Firmware có BLE thì bật
nhận camera BLE. GPIO45 đã là relay thì bỏ điều khiển NeoPixel.

**ESP-NOW hay BLE:** ESP-NOW là khung Wi-Fi riêng của Espressif. Android không có API gửi loại khung này, nên
điện thoại không thể nói ESP-NOW. BLE advertising thì Android hỗ trợ sẵn, ESP32-S3 quét được, không cần ghép đôi.

## Tóm tắt: các Run Task theo thứ tự (chọn `room2` khi được hỏi)

| Bước | Run Task | Kết quả đúng |
|---|---|---|
| 0 | **A0** (một lần), **A1**, **A2** | Thư viện đã cài, Mosquitto `0.0.0.0:1883`, Gateway chạy |
| 1 | **E1. Build firmware** → `room2` | `tasmota32s3-room-ble.bin` và `.factory.bin` trong `..\tasmota\build_output\firmware\` |
| 2 | **E2. Nạp firmware lần đầu qua USB** → `room2`, cổng COM | esptool in `Hash of data verified` |
| 3 | **B1. Cấu hình mạch** → `room2`, cổng COM, Wi-Fi | In ra IP của mạch, log có `MQT: Connected` |
| 4 | Sửa `gateway/config.json`, chạy lại **A2** | Log Gateway có `Room2 online` |
| 5 | **B2. Nạp tệp Berry** → `room2` | `Đã nạp /room.be ...`, mạch tự Restart |
| 6 | App điện thoại: **F1**, **F2** (một lần), mở app, *Phòng số* 2, **Bắt đầu** | Màn hình app có `BLE: đang phát` |
| 7 | **C1** (room2) + **C3** | `"RoomBle":1,"online":1`, `packets` tăng; `tele/room2/ROOM` có `"cam_source":"phone_ble"` |

## 1. Build firmware có BLE (task E1)
Task **E1** tự chép `room1_tasmota/platformio_override.ini` và `user_config_override.h` sang `..\tasmota`, rồi build
môi trường **`tasmota32s3-room-ble`**. Cờ `-DROOM_BLE` làm `user_config_override.h` bật `USE_MI_ESP32` và đặt tên
`Room2 v1.0.0`. Lần đầu mất 10–20 phút.
- `tasmota32s3-room-ble.factory.bin`: dùng để nạp lần đầu qua USB (task E2).
- `tasmota32s3-room-ble.bin`: dùng cho OTA; task tự chép tệp này vào `gateway/firmware/`.

Build bằng tay: trong VS Code mở thư mục `tasmota`, chọn `env:tasmota32s3-room-ble` trên thanh trạng thái, bấm Build.

## 2. Nạp firmware lần đầu qua USB (task E2)
Cắm mạch Room2 vào PC, xem số cổng trong **Device Manager → Ports (COM & LPT)**, đóng Serial Monitor, rồi chạy
task **E2**. Task chạy esptool với `--chip esp32s3 write_flash 0x0 tasmota32s3-room-ble.factory.bin`.
- Báo `Failed to connect`: giữ nút **BOOT**, bấm **RST**, thả BOOT, rồi chạy lại task.
- Sau khi nạp xong, bấm **RST** (hoặc rút cáp ra cắm lại) để mạch chạy firmware mới.

## 3. Cấu hình lần đầu (task B1)
Task **B1** → chọn `room2` → nhập cổng COM, tên và mật khẩu Wi-Fi (chỉ Wi-Fi 2,4 GHz, cùng mạng với PC). Script
`gateway/tools/setup_board.py` gửi một lệnh Backlog qua USB gồm Wi-Fi, giờ, GPIO, Topic, MQTT (IP PC tự dò; user và
mật khẩu lấy từ `gateway/config.json`) và `SetOption115 1`, rồi in IP của mạch. Đổi Wi-Fi khi mạch đang online: ở ô
cổng gõ `mqtt`.

Cách gõ tay trong Console: dùng các lệnh trong [setup_commands.txt](setup_commands.txt):
```
Backlog SSId1 <tên-wifi>; Password1 <mật-khẩu-wifi>
Backlog Timezone 7; NtpServer1 pool.ntp.org
Backlog Module 0; GPIO45 224; GPIO48 225; PowerOnState 0
Backlog DeviceName Room2; Topic room2; MqttHost <IP-PC>; MqttPort 1883; MqttUser gateway; MqttPassword <mật-khẩu-MQTT>; TelePeriod 60
SetOption115 1
```
- `GPIO45 224` = Relay1 = đèn, `GPIO48 225` = Relay2 = quạt.
- `SetOption115 1` bật BLE (MI32). Thiếu lệnh này thì mạch không quét BLE, `RoomBle` báo `packets 0`.

## 4. Gateway
`gateway/config.json`: `"devices": {"room1": "Room1", "room2": "Room2"}`. Mục `cameras` **chỉ có** `room1`.
Chạy lại task **A2**: log có `Room2 online`, và CoreIOT tự tạo thiết bị `Room2` (profile `room-node`).

## 5. Nạp chương trình Berry (task B2, dùng chung với Room1)
Task **B2** → `room2` nạp `tinyml_model.be`, `room.be`, `autoexec.be` qua MQTT, rồi Restart. Cách khác: mở
`http://<IP-mạch>` → Tools → Manage File System → Upload 3 tệp, rồi `Restart 1`.

Log khởi động đúng (task C1 hoặc Serial Monitor):
```
ROOM: GPIO45 là relay, bỏ LED NeoPixel
ROOM: TinyML 2026xxxx đã nạp
ROOM: chờ camera điện thoại qua BLE (phòng 2)
MQT: tele/room2/ROOM = {"people":0,...,"presence_src":"none"}
```

## 6. Điện thoại
Build và cài app: task **F1**, **F2** (chi tiết ở [phone_cam_ble/README.md](../phone_cam_ble/README.md)). Mở app,
*Phòng số* = `2`, **Bắt đầu**, đặt điện thoại gần mạch. Chạy task **C3**, xem kết quả ở **C1**:
```
{"RoomBle":1,"room":2,"online":1,"packets":57,"rssi":-58,"motion":1.23}
```
Telemetry Room2 có thêm: `cam_online` (1/0), `cam_motion`, `cam_source` (`phone_ble`/`offline`), `ble_rssi`,
`presence_src = tinyml`, `ml_presence`.

## 7. CoreIOT
Quan hệ `Pair`, nhánh rule chain liên phòng, dashboard 2 phòng: [coreiot/README.md](../coreiot/README.md), mục
*Bản 2 phòng*.

## 8. Lệnh, telemetry
Giống Room1 ([room1_tasmota/README.md](../room1_tasmota/README.md) mục 5, 6), thêm lệnh `RoomBle` (trạng thái nhận
camera BLE). `RoomMotion <số>` (task C2) vẫn dùng được để thử TinyML khi chưa có điện thoại.

## 9. OTA Room2
- **Minh chứng T14:** sau task E1, vào CoreIOT → **Room2** → Shared attributes, thêm `fw_title`, rồi `fw_url` =
  `http://<IP-PC>:8080/firmware/tasmota32s3-room-ble.bin`, **cuối cùng** `fw_version`.
- **Nhanh, không qua CoreIOT:** task **E3** → `room2`.

**Không** nạp nhầm `tasmota32s3-room.bin` (không BLE) cho Room2. Task E1, E2, E3 đã tự chọn đúng tệp theo phòng.

## 10. Sự cố
| Hiện tượng | Cách sửa |
|---|---|
| E2 `Failed to connect` | Đóng Serial Monitor; giữ BOOT, bấm RST, thả BOOT; thử cáp USB khác (cáp phải truyền dữ liệu) |
| B1 không thấy IP | Sai mật khẩu Wi-Fi, hoặc Wi-Fi 5 GHz; bấm RST rồi xem Serial Monitor |
| Log `firmware không có BLE` | Đang chạy firmware Room1: chạy lại E1 và E2 với `room2` |
| `RoomBle` `packets 0` | Chưa `SetOption115 1`; app chưa Bắt đầu; *Phòng số* trên app khác 2; Topic mạch không phải `room2` |
| `online` lúc 1 lúc 0 | Điện thoại xa hoặc cách tường (RSSI < −85): đặt gần mạch hơn; ColorOS đưa app xuống nền: giữ app trên màn hình |
| Đèn/quạt không đổi | Kiểm tra `Backlog GPIO45 224; GPIO48 225` (`Status 0` → `GPIO`); thử tay `Power1`/`Power2` |
| Wi-Fi chập chờn khi bật BLE | ESP32-S3 dùng chung ăng-ten cho Wi-Fi và BLE: bình thường, MQTT tự kết nối lại; tránh đặt mạch xa router |
