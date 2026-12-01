# Room1 – Tasmota + Berry + TinyML (ESP32-S3 YoloUNO)

> Các tệp Berry ở đây **dùng chung cho Room1 và Room2**. Room2 (ESP32-S3 thứ hai, camera điện thoại qua BLE,
> đèn GPIO45, quạt GPIO48, firmware `tasmota32s3-room-ble`): xem [room2_tasmota/README.md](../room2_tasmota/README.md).

Room1 là mạch YoloUNO chạy **Tasmota tự build (tasmota32s3 + Berry)**. Phần logic nằm trong các tệp Berry tải lên bộ nhớ của mạch,
nên đổi chức năng **không cần build lại firmware**.

| Tệp | Tải lên mạch? | Vai trò |
|---|---|---|
| `room.be` | có | Chương trình chính (chung Room1/Room2): đèn/quạt (Relay1/Relay2), LED NeoPixel (tự bỏ khi GPIO45 là relay), camera BLE (Room2), nhận biết người (TinyML + camera), TinyML tắt sớm, trang `/room`, gửi `tele/room1/ROOM`, dự phòng khi mất MQTT |
| `autoexec.be` | có | Tasmota tự chạy khi khởi động: nạp `tinyml_model.be` (nếu có) rồi `room.be` |
| `tinyml_model.be` | có | Trọng số 2 mô hình TinyML (sinh bởi `gateway/tools/train_tinyml.py`, không sửa tay) |
| `user_config_override.h` | không – chép vào mã nguồn Tasmota | Tên thiết bị / phiên bản firmware khi build |
| `platformio_override.ini` | không – chép vào mã nguồn Tasmota | Môi trường build `tasmota32s3-room` (Room1) và `tasmota32s3-room-ble` (Room2) |
| `setup_commands.txt` | không | Các lệnh Console cấu hình lần đầu |

## 1. Build và nạp firmware
Chỉ làm một lần, hoặc khi cần bản firmware mới để thử OTA.

**Cách nhanh, bằng Run Task (chọn `room1`):**
1. **E1. Build firmware + chép vào Gateway**: tự chép `platformio_override.ini`, `user_config_override.h` sang
   `..\tasmota`, build `tasmota32s3-room`, chép `.bin` vào `gateway\firmware\`.
2. **E2. Nạp firmware lần đầu qua USB**: nhập cổng COM; esptool ghi `tasmota32s3-room.factory.bin`. Báo
   `Failed to connect` thì giữ BOOT, bấm RST, thả BOOT rồi chạy lại.
3. Sang mục 2 (task **B1**).

**Cách làm bằng tay (PlatformIO IDE):**

1. Tải mã nguồn Tasmota (nhánh `development`), giải nén, mở thư mục trong VS Code có cài **PlatformIO IDE**.
2. Chép vào mã nguồn Tasmota:
   - `user_config_override.h` → `tasmota/user_config_override.h`
   - `platformio_override.ini` → thư mục gốc (cạnh `platformio.ini`)
3. Thanh trạng thái dưới cùng: chọn môi trường **`env:tasmota32s3-room`**.
4. Cắm mạch qua cổng USB, bấm **Upload** (→). Lần đầu dùng **Upload** với tệp `.factory.bin` hoặc nạp bằng
   `Project Tasks → tasmota32s3-room → Platform → Upload`.
5. Bấm **Serial Monitor** (🔌), 115200. Không thấy gì thì bấm nút RST trên mạch hoặc gõ `Status 0`.

Lỗi `Permission denied ... tasmota.ino.cpp`: đóng tab tệp đó, xoá `tasmota\tasmota.ino.cpp`, tắt tiến trình build
cũ trong Task Manager, thêm thư mục Tasmota vào danh sách loại trừ của Windows Security, build lại.

## 2. Cấu hình lần đầu (Serial Monitor hoặc Tools → Console trên web của mạch)
**Cách nhanh (khuyên dùng):** VS Code → Run Task **B1. Cấu hình mạch: Wi-Fi, MQTT, GPIO** → chọn `room1` → nhập cổng
COM (Device Manager → Ports), tên và mật khẩu Wi-Fi. Script `gateway/tools/setup_board.py` gửi một lệnh Backlog
qua USB gồm Wi-Fi, giờ, GPIO, Topic, MQTT (IP PC tự dò; user/mật khẩu lấy từ `gateway/config.json`), rồi in IP
của mạch. Đổi Wi-Fi khi mạch đang online: ở ô cổng gõ `mqtt`. (Đóng Serial Monitor trước khi chạy.)

Cách gõ tay:
Gõ từng lệnh, chờ mạch khởi động lại nếu có.

```
Backlog SSId1 <tên-wifi>; Password1 <mật-khẩu-wifi>
```
Ghi lại IP trong dòng `HTP: Web server active ... with IP address 192.168.x.x`. Wi-Fi phải là **2,4 GHz**, cùng mạng với PC.

```
Backlog Timezone 7; NtpServer1 pool.ntp.org
Backlog Module 0; GPIO48 224; GPIO5 225; PowerOnState 0
Backlog DeviceName Room1; Topic room1; MqttHost <IP-PC>; MqttPort 1883; MqttUser gateway; MqttPassword <mật-khẩu-MQTT>; TelePeriod 60
```
- `GPIO48 224`: Relay1 (đèn) = LED thường trên GPIO48. `GPIO5 225`: Relay2 (quạt), hiển thị bằng NeoPixel GPIO45.
- **Không** gán chân NeoPixel (GPIO45 trên YoloUNO) trong Module: `room.be` tự điều khiển (`CFG["rgb_pin"] = 45`).
  Nếu trước đó đã gán: `Backlog GPIO45 0; Restart 1`.
- `<IP-PC>`: lệnh `ipconfig` trên PC, dòng IPv4 của card Wi-Fi.
- Giờ thực (NTP) cần cho mô hình TinyML OFF.


## 3. Tải chương trình Berry lên mạch
Nhanh: task **B2** (chọn `room1`) nạp cả 3 tệp qua MQTT rồi Restart. Sau khi sửa `room.be`: task **B3**.

Cách bằng trình duyệt:
1. Mở `http://<IP-mạch>` → **Tools → Manage File System**.
2. **Choose File → Upload** lần lượt: `tinyml_model.be`, `room.be`, `autoexec.be`.
   (Sửa nhanh tại chỗ: bấm biểu tượng 📝 cạnh tên tệp, sửa, **Save**. Không bấm 🔥 – đó là xoá.)
3. Console: `Restart 1`.

Log khởi động đúng:
```
BRY: Successfully loaded 'autoexec.be'
ROOM: TinyML 20261127-s1 đã nạp
MQT: Connected
MQT: tele/room1/ROOM = {"people":0,"vacant_s":...,"ml":1,"presence_src":"none",...}
```
Khi Gateway gửi dữ liệu camera (`"send_motion": true` trong `gateway/config.json`), `presence_src` chuyển thành
`tinyml` và có thêm `ml_presence`.

## 4. Cấu hình trong `room.be` (khối `CFG` đầu tệp)
| Khoá | Mặc định | Ý nghĩa |
|---|---|---|
| `rgb_pin` | 45 | GPIO NeoPixel trên mạch (−1: không dùng) |
| `light`, `fan` | 0, 1 | Relay của đèn (Power1), quạt (Power2) |
| `tinyml` | true | Dùng mô hình trong `tinyml_model.be` nếu có |
| `motion_timeout_s` | 10 | Không nhận mẫu camera quá thời gian này → coi phòng trống (`presence_src` = `none`) |
| `ml_min_vacant_s` | 60 | TinyML OFF chỉ xét khi phòng đã trống ít nhất bấy nhiêu giây |
| `fallback_after_s` | 60 | Mất MQTT quá thời gian này → mạch tự tắt khi phòng trống đủ `auto_off_s` |
| `pub_period_s` | 10 | Chu kỳ gửi `tele/room1/ROOM` |
| `ble_cam` | true | Nhận camera điện thoại qua BLE nếu firmware có BLE (Room2) |

## 5. Lệnh Console
| Lệnh | Tác dụng |
|---|---|
| `Power1 ON/OFF`, `Power2 ON/OFF` | Đèn, quạt |
| `RoomAuto 0\|1` | Tắt/bật chế độ tự động (RuleChain, TinyML OFF, dự phòng) |
| `RoomAutoOff <30..7200>` | Số giây phòng trống trước khi RuleChain tắt (mặc định 600; mất khi khởi động lại – đặt bền bằng shared attribute `auto_off_s` trên CoreIOT) |
| `RoomML 0\|1` | Tắt/bật TinyML; trả về phiên bản mô hình đang nạp |
| `RoomMotion <số>` | Thử tay: đưa một mẫu chuyển động vào mô hình PRESENCE, trả xác suất |
| `RoomBle` | Room2: trạng thái nhận camera điện thoại qua BLE (`online`, `packets`, `rssi`, `motion`); Room1 trả `"RoomBle":0` |
| `Status 0`, `Status 2`, `Status 5` | Thông tin chung, phiên bản firmware, mạng |

## 6. Telemetry `tele/room1/ROOM`
| Khoá | Ý nghĩa |
|---|---|
| `people`, `vacant_s` | Số người: TinyML quyết định có/không, số khuôn mặt camera đếm được cho biết bao nhiêu; số giây phòng trống |
| `light`, `fan`, `auto`, `auto_off_s` | Trạng thái và cấu hình |
| `presence_src` | `tinyml` (có dữ liệu camera) hoặc `none` |
| `ml`, `ml_presence`, `ml_off` | Có mô hình; xác suất có người; xác suất nên tắt (chỉ khi đang xét) |
| `chip_temp`, `wifi_rssi` | Nhiệt độ chip, sóng Wi-Fi |
| `cam_online`, `cam_motion`, `cam_source`, `ble_rssi` | Chỉ Room2: camera điện thoại qua BLE (`phone_ble`/`offline`), sóng BLE |

LED NeoPixel đóng vai **quạt** (Relay2): quạt bật = **xanh dương**, quạt tắt = LED tắt. Đèn (Relay1) = LED thường trên GPIO48.
Log `ROOM: TinyML tắt đèn/quạt (p=0.93, trống 120 s)` khi mô hình OFF tắt sớm.

## 7. Cập nhật mô hình TinyML
```powershell
cd gateway
py -3.13 tools\train_tinyml.py --simulate --out-dir ..
```
Tải `room1_tasmota/tinyml_model.be` mới lên mạch, `Restart 1`. Chi tiết dữ liệu, đặc trưng, kết quả:
[README chính, mục 6](../README.md#6-tinyml-dữ-liệu-huấn-luyện-xuất-mô-hình).

## 8. OTA (cập nhật firmware từ xa)
Nhanh: task **E1** rồi **E3** (chọn `room1`). Để có minh chứng T14 qua CoreIOT:
1. Build bản mới bằng task **E1** (tệp `tasmota32s3-room.bin`, không phải `.factory.bin`, được chép vào `gateway\firmware\`).
2. Kiểm tra `http://<IP-PC>:8080/firmware/tasmota32s3-room.bin` trả về tệp.
3. CoreIOT → Room1 → Attributes → **Shared attributes**: thêm `fw_title`, `fw_url`
   (`http://<IP-PC>:8080/firmware/tasmota32s3-room.bin`), cuối cùng `fw_version` (ví dụ `1.0.2`).
4. Theo dõi telemetry `fw_state`: DOWNLOADING → UPDATING → VERIFYING → **UPDATED**.

Các tệp Berry nằm trên hệ thống tệp của mạch nên **giữ nguyên** sau OTA.

## 9. Sự cố thường gặp
| Hiện tượng | Cách sửa |
|---|---|
| Serial Monitor trống | Bấm RST hoặc gõ `Status 0`; đóng cửa sổ khác đang giữ cổng COM |
| `MQT: Connect failed ... rc -2` | Sai `MqttHost`, Mosquitto chưa chạy/chưa nghe `0.0.0.0:1883`, tường lửa, khác mạng Wi-Fi |
| `rc 5` | Sai `MqttUser` / `MqttPassword` |
| Đổi Wi-Fi | `Backlog SSId1 ...; Password1 ...` rồi `MqttHost <IP PC mới>` |
| LED không sáng | `GPIO45 0; Restart 1`; kiểm tra `br CFG["rgb_pin"]` = 45 |
| Không có dòng `ROOM: TinyML ... đã nạp` | Chưa tải `tinyml_model.be` hoặc `autoexec.be` cũ – tải lại cả hai |
| `presence_src` vẫn `none` | Gateway chưa đặt `"send_motion": true` hoặc camera không chạy (`cam_online` = 0) |
| Đèn tự bật mỗi lần cấp điện | `PowerOnState 0` |
