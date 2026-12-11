# Smart Room – tự bật, tắt đèn quạt theo người trong phòng
Hai phòng, mỗi phòng một mạch **ESP32-S3** chạy Tasmota điều khiển đèn, quạt; **một IoT
Gateway** trên PC (Python) nối cả hai mạch với **CoreIOT**. Room1 dùng webcam laptop (qua Gateway), Room2 dùng
**camera điện thoại Android gửi thẳng tới mạch qua BLE**. **TinyML chạy ngay trên mạch** quyết định *có người /
không có người* và *có nên tắt đèn ngay không*. Có dashboard, RuleChain, cảnh báo, OTA và
trung tâm sự kiện.



## Mục lục
1. [Kiến trúc](#1-kiến-trúc)
2. [Thư mục](#2-thư-mục)
3. [Hai cách nhận biết người](#3-hai-cách-nhận-biết-người)
4. [Yếu tố công nghệ](#4-yếu-tố-công-nghệ)
5. [Cài đặt và chạy](#5-cài-đặt-và-chạy)
6. [TinyML: dữ liệu, huấn luyện, xuất mô hình](#6-tinyml-dữ-liệu-huấn-luyện-xuất-mô-hình)
7. [Camera](#7-camera)
8. [Giả lập](#8-giả-lập-không-cần-mạch-camera)
9. [Xử lý sự cố thường gặp](#9-xử-lý-sự-cố-thường-gặp)
10. [Chịu lỗi và lưu ý](#10-chịu-lỗi-và-lưu-ý)

## 1. Kiến trúc

```mermaid
flowchart LR
  W[Webcam laptop] -- ảnh 2 s --> GW
  R1[Room1 – YoloUNO + Tasmota<br>room.be + TinyML<br>đèn GPIO48 · quạt NeoPixel GPIO45] -- MQTT local<br>tele/room1/ROOM --> GW
  GW -- smartroom/room1/motion, count --> R1
  P[Điện thoại Android<br>app phone_cam_ble<br>chuyển động + đếm người] -- BLE advertising 2 s --> R2
  R2[Room2 – ESP32-S3 + Tasmota BLE<br>room.be + TinyML<br>đèn GPIO48 · quạt NeoPixel GPIO45] -- MQTT local<br>tele/room2/ROOM --> GW
  GW[IoT Gateway – PC<br>Mosquitto · Python · SQLite<br>AI · Web UI :8080 · /events] -- Gateway MQTT API --> C[(CoreIOT<br>Dashboard · RuleChain<br>Alarm · OTA)]
  C -- RPC setLight / setFan / allOff<br>cho Room1 hoặc Room2 --> GW
```

Luồng chính:
1. Room1: Gateway đọc webcam mỗi 2 s, tính mức chuyển động `cam_motion` và gửi xuống mạch.
   Room2: app trên điện thoại tự tính `cam_motion` (cùng công thức) và đếm khuôn mặt, phát qua BLE; mạch Room2 nhận thẳng.
2. Mỗi mạch chạy mô hình TinyML **PRESENCE** trên ESP32-S3 → `people`, gửi `tele/roomN/ROOM`.
3. Gateway chuyển lên CoreIOT; RuleChain bật đèn khi phòng vừa có người, tắt khi trống đủ `auto_off_s`.
4. Khi phòng vừa trống, mỗi phút mạch chạy mô hình TinyML **OFF**: nếu đủ chắc chắn phòng còn trống thì tắt
   đèn/quạt ngay, không chờ hết `auto_off_s`.
5. AI trên Gateway phát hiện bất thường (lãng phí điện, ngoài giờ, quá tải, Isolation Forest), ghi sự kiện kèm ảnh.

## 2. Thư mục

| Thư mục | Nội dung |
|---|---|
| `room1_tasmota/` | Firmware Room1 + các tệp Berry **dùng chung 2 phòng** (`room.be`, `autoexec.be`, `tinyml_model.be`), cấu hình build Tasmota. **[room1_tasmota/README.md](room1_tasmota/README.md)** |
| `room2_tasmota/` | Room2: lệnh cấu hình (đèn GPIO48, quạt NeoPixel GPIO45 như Room1, BLE), firmware `tasmota32s3-room-ble`. **[room2_tasmota/README.md](room2_tasmota/README.md)** |
| `phone_cam_ble/` | App Android (Kotlin, CameraX, ML Kit): camera Room2, gửi qua BLE. **[phone_cam_ble/README.md](phone_cam_ble/README.md)** |
| `gateway/` | IoT Gateway (Python): `room_gw/` mã chính, `tools/` công cụ (huấn luyện TinyML, AI, giả lập) |
| `coreiot/` | Hướng dẫn CoreIOT, script RuleChain (3 nhánh), 4 alarm + notification, dashboard 2 phòng ([coreiot/README.md](coreiot/README.md)) |
| `report/` | Tự đánh giá, kịch bản demo, mô tả đề tài, script task/module/rules |
| `docs/` | Mô hình TinyML (`tinyml_model.json`, `*.tflite`), báo cáo đánh giá, ảnh, hướng dẫn camera |

## 3. Hai cách nhận biết người

Chọn bằng `config.json` của Gateway (mục `cameras`) và tệp tải lên Room1. Cả hai cùng tồn tại trong mã nguồn.

| Cách | Bật bằng | Ai quyết định | Ưu / nhược |
|---|---|---|---|
| **A. TinyML trên mạch** (khuyến nghị) | `"send_motion": true` (không đặt `presence`) + tải `tinyml_model.be` lên Room1 | Room1 (ESP32-S3) | Bỏ qua nhiễu đơn lẻ, giữ trạng thái khi người ngồi yên; quyết định tắt sớm theo ngữ cảnh. F1 0,94 so với 0,73 của luật ngưỡng (mục 6) |
| B. Ngưỡng chuyển động trên Gateway | `"presence": true` | Gateway | Đơn giản, dễ chỉnh; dễ báo trống khi người ngồi yên |

Room2 luôn dùng cách A (dữ liệu điện thoại tới thẳng mạch qua BLE, Gateway không thấy ảnh).

Mạch: có mẫu chuyển động trong 10 s gần nhất và có mô hình → TinyML; ngược lại coi phòng trống. Trường
`presence_src` trong telemetry cho biết đang dùng cách nào (`tinyml` / `none`).

## 4. Yếu tố công nghệ

| Mã | Hiện thực | Điểm |
|---|---|---|
| T03 | Cảm biến BLE: điện thoại phát gói BLE (chuyển động, số người) → Room2 quét bằng Tasmota MI32 + Berry `BLE.adv_cb` | 1,5 |
| T04 | TinyML chạy trên ESP32-S3 (Room1, Room2): mô hình PRESENCE và OFF, suy luận trong Berry (`room.be`) | 1,0 |
| T05 | `gateway/tools/train_tinyml.py`: thu thập (mô phỏng hoặc CSV thật), huấn luyện MLP, xuất Berry / C / JSON / TFLite int8 | 1,0 |
| T07 | Trang `/room` trên Room1 (Berry): số người, xác suất TinyML, nút bật/tắt | 1,0 |
| T08 | Gateway: gom dữ liệu, gửi CoreIOT, phân phối RPC, outbox gửi bù khi mất mạng | 1,0 |
| T09 | AI trên Gateway: AFTER_HOURS, ENERGY_WASTE, OVERCROWDED, UNTRACKED_PRESENCE, ANOMALY (Isolation Forest) | 1,0 |
| T10 | Web UI local trên Gateway (cổng 8080) | 1,0 |
| T11 | Dashboard CoreIOT | 1,0 |
| T12 | RuleChain: tự bật đèn/quạt khi có người, tự tắt khi trống quá `auto_off_s`, áp cho cả 2 phòng | 1,0 |
| T13 | Alarm + notification | 0,5 |
| T14 | OTA Room1 qua Gateway (shared attribute `fw_url`, `fw_version`) | 2,0 |
| T15 | Gateway CoreIOT đồng bộ 2 thiết bị con, attributes, RPC | 2,0 |
| N06 | Trung tâm sự kiện `/events`: ghi sự kiện AI kèm ảnh, lọc, biểu đồ, cảnh báo trực tiếp, CSV | +1 nâng cao |

| N05 | App mobile `phone_cam_ble` (xử lý ảnh trên điện thoại, gửi BLE) | đăng ký thêm |

Tổng đăng ký công nghệ 14 → tính tối đa 8.

## 5. Cài đặt và chạy
Mọi bước nạp, cấu hình, vận hành đều có sẵn trong **VS Code → Run Task** (`.vscode/tasks.json`). Chỉ phần chuẩn bị
ở 5.0–5.3 phải làm tay một lần.

**Cần có:** Windows 10/11, VS Code + extension PlatformIO IDE, Git, Python 3.13 (`py -3.13`), Mosquitto 2.x, 2 mạch
ESP32-S3 (cáp USB **truyền dữ liệu**), Wi-Fi **2,4 GHz** chung cho PC và mạch, điện thoại Android ≥ 8 có BLE (Room2),
tài khoản CoreIOT (`app.coreiot.io`).

### 5.0. Lấy mã nguồn (dự án + Tasmota)
Hai thư mục phải nằm **cạnh nhau** – task 2.1 tìm Tasmota ở `..\tasmota`:
```
Downloads\
├─ smart-room_tinyml\   ← mở thư mục này bằng VS Code (Run Task)
└─ tasmota\             ← mã nguồn Tasmota, task 2.1 build ở đây
```
```powershell
cd $HOME\Downloads
git clone https://github.com/phucnguyen0705/IOT_Assignment_HK261.git smart-room_tinyml
git clone -b tasmota https://github.com/phucnguyen0705/BTL_IOT_HK261.git tasmota      # Tasmota nhóm đã dùng
# hoặc bản gốc: git clone -b development https://github.com/arendst/Tasmota.git tasmota
```
Không cần sửa gì trong `tasmota\`: task 2.1 tự chép `room1_tasmota\platformio_override.ini` (2 môi trường
`tasmota32s3-room`, `tasmota32s3-room-ble`) và `user_config_override.h` sang rồi build. Lần build đầu PlatformIO tải
toolchain ESP32, mất 10–20 phút. Kiểm tra: `..\tasmota\platformio.ini` phải tồn tại; thiếu thì 2.1 báo
`không thấy mã nguồn Tasmota`.

### 5.1. Mosquitto (một lần, PowerShell **Run as administrator**)
```powershell
cd "C:\Program Files\mosquitto"
.\mosquitto_passwd -c -b passwd gateway <mật-khẩu-MQTT>
Add-Content mosquitto.conf "`nlistener 1883 0.0.0.0`nallow_anonymous false`npassword_file C:\Program Files\mosquitto\passwd"
netsh advfirewall firewall add rule name="MQTT 1883" dir=in action=allow protocol=TCP localport=1883
netsh advfirewall firewall add rule name="Gateway 8080" dir=in action=allow protocol=TCP localport=8080
net start mosquitto
```
Kiểm tra bằng task **1.2** (hoặc `netstat -an | findstr LISTENING | findstr 1883` phải thấy `0.0.0.0:1883`). Dịch vụ
không lên: chạy thẳng `.\mosquitto -c mosquitto.conf -v` để xem lỗi.

### 5.2. CoreIOT (một lần)
Làm trên `app.coreiot.io` **theo đúng thứ tự**. Chi tiết từng ô: [coreiot/README.md](coreiot/README.md).

| Thiết bị | Device profile | Ai tạo |
|---|---|---|
| `Smart_Room_Gateway` | `room-gateway` | Tạo tay, bật **Is gateway**, lấy token cho `config.json` |
| `Room1`, `Room2` | `room-node` | **Gateway tự tạo** khi mạch online – không tạo tay |

**Bước 0 – Dọn bản cũ (nếu từng làm):** tắt Gateway; **Entities → Devices** xoá `Room1`, `Room2`,
`Smart_Room_Gateway` cũ (xoá luôn `fw_url` cũ, tránh mạch OTA lặp và kẹt safeboot); xoá gói OTA và dashboard cũ.

**Bước 1 – Device profile:** **Profiles → Device profiles → +** tạo `room-gateway` và `room-node`. Phải có
`room-node` **trước** khi chạy Gateway để Room1, Room2 tự nhận đúng profile.

**Bước 2 – Thiết bị Gateway:** **Entities → Devices → +** → tên `Smart_Room_Gateway`, profile `room-gateway`, bật
**Is gateway** → mở thiết bị → **Copy access token** → dán vào `coreiot.access_token` (mục 5.3). Một token dùng chung
cho cả 2 phòng.

**Bước 3 – Rule chain `Smart Room`:** **Rule chains → +** tạo `Smart Room`, nối các node:
```
Input ─► Device Profile ─(Success)─► Message Type Switch ─(Post telemetry)──────► Save Timeseries
                                             └─(RPC Request to Device)─► RPC Call Request   ← nút dashboard
Device Profile ─► Script Filter rule_autooff_filter.js ─(True)─► Script rule_autooff_rpc.js ─► RPC Call Request
               ─► Script Filter rule_lighton_filter.js ─(True)─► Script rule_lighton_rpc.js ─► RPC Call Request
               ─► Script Filter rule_fanon_filter.js   ─(True)─► Script rule_fanon_rpc.js   ─► RPC Call Request
```
- Dán nội dung 6 tệp `coreiot/rule_*.js` vào đúng node cùng tên.
- Node **Device Profile** bắt buộc đứng đầu: thiếu nó thì Alarm rules (bước 4) không chạy.
- Lưu → **Profiles → `room-node` → Default rule chain** = `Smart Room`.

| Nhánh | Kích hoạt | RPC gửi về đúng phòng |
|---|---|---|
| Tự tắt | tự động bật, `people = 0`, `vacant_s >= auto_off_s`, đèn hoặc quạt còn bật | `allOff` |
| Tự bật đèn | `entered = 1`, đèn đang tắt | `setLight {"on": true}` |
| Tự bật quạt | `entered = 1`, quạt đang tắt | `setFan {"on": true}` |

**Bước 4 – Alarm rules:** **Profiles → `room-node` → Alarm rules → +** (Clear condition để Simple):

| Alarm type | Create | Kiểu | Clear | Mức |
|---|---|---|---|---|
| `ROOM_AI_EVENT` | `ai_alert` (Time series, Numeric) = 1 | Simple | `ai_alert` = 0 | Major |
| `ROOM_OVERFLOW` | `people` (Time series, Numeric) > 1 | Duration 30 s | `people` <= 1 | Warning |
| `CAMERA_2_OFFLINE` | `cam_online` = 0 **và** `phone_cam` (Attribute, Boolean) = true | Duration 30 s | `cam_online` = 1 | Warning |
| `ROOM_OFFLINE` | `active` (Attribute, Boolean) = false | Simple | `active` = true | Critical |

`ROOM_AI_EVENT` → *Additional info*: `Sự kiện: ${ai_event}, điểm: ${anomaly_score}`.

**Bước 5 – Notification center:**
1. **Recipients → +**: `Smart Room admins`, loại Platform users → Tenant administrators.
2. **Templates → +** (4 template, Type *Alarm*, kênh Web, Mobile app; Email nếu có mail server): Subject
   `${alarmOriginatorName}: ${alarmType}`, Message `${alarmOriginatorName} - ${alarmType} (${action})`.
3. **Rules → +** (4 rule): Trigger *Alarm*, template tương ứng, recipients `Smart Room admins`, Alarm types đúng một
   tên alarm, Notify on *Created* và *Cleared*.

**Bước 6 – Chạy Gateway, đặt attributes** (sau 5.3 và khi mạch đã nạp xong – cụm **0.3**):
- **Devices** tự có `Room1`, `Room2`, tab *Latest telemetry* có `people`, `light`, `presence_src`, `cam_motion`;
  Room2 thêm `cam_online`, `cam_source = phone_ble`, `ble_rssi`.
- *Server attributes* (bắt buộc cho alarm): Room1, Room2 `inactivityTimeout` = 120000 (Integer); Room2 `phone_cam` =
  true (Boolean).
- Tuỳ chọn *Shared attributes*: `auto_off_s` (30–7200 s, mặc định 30), `auto_mode` (true/false) – Gateway chuyển
  xuống mạch.

**Bước 7 – Dashboard:** **Dashboards → + → Import dashboard** → `coreiot/smart_room_dashboard_2rooms.json` (tìm
thiết bị theo tên `Room1`, `Room2`; đổi tên thì sinh lại bằng `py -3.13 tools\make_dashboard.py --rooms <Tên1> <Tên2>`).

**Kiểm tra:** bấm nút đèn Room1 trên dashboard → đèn mạch đổi; đứng trước camera → `people` = 1, đèn tự bật; rời
phòng quá `auto_off_s` → tự tắt; tắt app điện thoại 30 s → alarm `CAMERA_2_OFFLINE` và thông báo Web.

OTA (tuỳ chọn): coreiot/README Bước 7, hoặc task **6.4**.

### 5.3. `gateway/config.json` (một lần)
`cd gateway` → `copy config.example.json config.json`, rồi sửa (khóa bắt đầu bằng `_` là ghi chú):

| Khóa | Điền gì | Ghi chú |
|---|---|---|
| `local_mqtt.password` | Mật khẩu MQTT ở 5.1 (thay `change-me`) | Task 2.4 dùng luôn tài khoản này cho mạch |
| `coreiot.access_token` | Token của `Smart_Room_Gateway` (thay `GATEWAY_ACCESS_TOKEN`) | Để nguyên thì Gateway báo lỗi và dừng |
| `boards` | MAC USB từng mạch, ví dụ `{"room1": "AA:BB:CC:DD:EE:01", "room2": "AA:BB:CC:DD:EE:02"}` | Xem bằng task **1.3**. Để `{}` thì chỉ cắm một mạch mỗi lần; task 2.2–2.4 tự nhận mạch chưa gán phòng |
| `devices` | `{"room1": "Room1", "room2": "Room2"}` | Topic Tasmota → tên thiết bị trên CoreIOT |
| `cameras` | Chỉ `room1` (`device: 0` = webcam đầu tiên của PC) | Room2 không khai: điện thoại gửi thẳng tới mạch qua BLE (mục 7) |

`config.json` chứa mật khẩu, token: không đưa lên GitHub (`.gitignore` đã loại).

**Khai đúng MAC mạch (`boards`)** – để task 2.2–2.4 tự chọn đúng cổng COM, không nạp nhầm Room1 sang Room2:
1. Cắm **một** mạch vào cổng USB của chip ESP32-S3 (mạch có 2 cổng thì dùng cổng ghi *USB*, không phải *UART/COM*:
   cổng UART đi qua chip chuyển đổi nên không đọc được MAC).
2. Chạy task **1.3** (hoặc `py -3.13 tools\find_port.py` trong `gateway`). Ví dụ:
   ```
   COM13  10:20:BA:06:56:F4  room1
   COM23  A4:CB:8F:F1:16:E8  (chưa gán phòng)
   ```
3. Dòng `(chưa gán phòng)` là mạch mới: chép MAC vào `boards` đúng phòng, lưu `config.json`, chạy lại 1.3 – cột cuối
   phải hiện `room2`. Cắm thêm mạch kia và làm tương tự.
4. Kiểm tra nhanh: `py -3.13 tools\find_port.py room2` in ra đúng `COMxx` của mạch Room2.
5. Thay mạch / mượn mạch khác: MAC đổi → task 2.2 báo `Không thấy mạch room2 (MAC ...)` → lặp lại bước 2–3.

### 5.4. Chạy bằng Run Task
Ctrl+Shift+P → *Tasks: Run Task* → chọn task. Số của task là thứ tự làm; task có "(chọn phòng)" hỏi `room1` / `room2`;
cổng COM nhập `auto` để tự dò theo `boards`.

**Cụm task (nhóm 0)** chạy nối tiếp cả một nhóm; phòng, cổng COM, Wi-Fi chỉ hỏi một lần; bước nào lỗi thì cụm dừng ở
đó – xem lỗi, sửa, rồi chạy lại riêng task đó hoặc cả cụm.

| Cụm | Chạy | Khi nào |
|---|---|---|
| **0.1** CỤM 1: PC | 1.1 → 1.2 → 1.3 | Lần đầu trên máy; xem MAC ở 1.3 rồi khai vào `boards` |
| **0.2** CỤM 2: Mạch (chọn phòng) | 2.1 → 2.2 → 2.3 → 2.4 → chờ 25 s → 2.5 | Lần đầu cho mỗi mạch, hoặc sau khi sửa firmware. Đóng Serial Monitor trước; 2.1 lần đầu mất 10–20 phút |
| **0.3** CỤM 3: Gateway | 3.1 → 3.2 → 4.1 room1 + 4.1 room2 | Mỗi lần làm việc. 3.2 chạy khi log Gateway báo `Đã kết nối broker local`; Gateway và 2 cửa sổ MQTT chạy tiếp (dừng bằng nút thùng rác của terminal) |
| **0.5** CỤM 5: App điện thoại | 5.2 → 5.3 → 5.4 | Sau khi sửa app (5.1 cài công cụ chạy riêng một lần) |
| **0.6** CỤM 6: TinyML (chọn phòng) | 6.2 → 6.3 | Huấn luyện lại mô hình; chạy cho cả room1 và room2 |

**Thứ tự:**
- **Lần đầu:** **0.1** → khai MAC vào `boards` → **0.2** (room1) → **0.2** (room2) → **0.3** → 5.1 → **0.5** →
  trong app *Phòng số* = 2, **Bắt đầu** → 5.5.
- **Mỗi lần làm việc:** 1.2 → **0.3** → 5.4 (mở app, **Bắt đầu**).
- **Mạch mất giao diện phòng** (trang web chỉ còn Uptime, Heap…; thường do vừa nạp `.factory.bin`, cấu hình và tệp
  Berry bị xoá): 2.4 → 2.5 cho phòng đó, không cần build lại.

Từng task lẻ:

| Nhóm | Task | Khi nào |
|---|---|---|
| 1. PC | **1.1** cài thư viện Python · **1.2** Wi-Fi + kiểm tra Mosquitto · **1.3** cổng COM + MAC | 1.1 một lần; 1.2 mỗi lần làm việc |
| 2. Mạch | **2.1** build firmware · **2.2** nạp Tasmota qua USB · **2.3** kiểm tra Tasmota đã chạy · **2.4** Wi-Fi, MQTT, GPIO · **2.5** nạp 3 tệp Berry | Lần đầu cho mỗi mạch; 2.4 khi đổi Wi-Fi |
| 3. Gateway | **3.1** chạy Gateway · **3.2** mở Web UI | Mỗi lần làm việc (cụm 0.3) |
| 4. Kiểm tra | **4.1** xem MQTT của mạch · **4.2** thử TinyML (`RoomML`, `RoomMotion 15`) | Theo dõi, quay minh chứng |
| 5. Điện thoại | **5.1** JDK 17, Android SDK, scrcpy · **5.2** build APK · **5.3** cài qua USB · **5.4** cấp quyền + mở app · **5.5** kiểm tra BLE · **5.6** chiếu màn hình · **5.7** log lỗi app | 5.1 một lần; 5.4, 5.5 mỗi lần demo |
| 6. Cập nhật | **6.1** nạp lại `room.be` · **6.2** huấn luyện TinyML · **6.3** nạp `tinyml_model.be` · **6.4** OTA | Khi sửa Berry, huấn luyện lại, cập nhật firmware |

> **Bước 2.3 không được bỏ.** Nạp xong phải thấy Tasmota trả lời (Version, IP). Chỉ có log bootloader
> `ESP-ROM ... entry 0x...` rồi im lặng = mạch **chưa có Tasmota**: chạy lại 2.2.

> Task 1.2 chỉ khởi động lại Mosquitto khi dịch vụ chưa chạy hoặc chưa nghe trên `0.0.0.0:1883`; khi cần, Windows hiện
> hộp thoại UAC – bấm **Yes**. Để trống tên Wi-Fi thì giữ mạng hiện tại.

### 5.5. Room1
Cụm **0.2** (chọn `room1`); xong xem **4.1**: `tele/room1/ROOM` mỗi 10 s. Chi tiết, cách build tay bằng PlatformIO:
**[room1_tasmota/README.md](room1_tasmota/README.md)**.

### 5.6. Room2 (ESP32-S3 + điện thoại)
1. Cụm **0.2** (chọn `room2`): firmware `tasmota32s3-room-ble`, 2.4 thêm `SetOption115 1` (BLE). Chi tiết:
   **[room2_tasmota/README.md](room2_tasmota/README.md)**.
2. Cụm **0.3**: log Gateway có `Room2 online`.
3. App: **5.1** (một lần) → cụm **0.5** → trong app *Phòng số* = 2, **Bắt đầu**. Quay video: **5.6**. Chi tiết:
   **[phone_cam_ble/README.md](phone_cam_ble/README.md)**.
4. Kiểm tra: task **5.5**, kết quả ở cửa sổ MQTT room2: `"online":1`, `packets` tăng.

### 5.7. Chạy tay (không dùng VS Code)
```powershell
cd gateway
py -3.13 -m pip install -r requirements.txt esptool opencv-python
py -3.13 tools\find_port.py                                   # cổng COM + MAC
py -3.13 tools\setup_board.py --room room1 --port COM13 --ssid <Wi-Fi> --wifi-pass <mật khẩu>
py -3.13 tools\upload_be.py ..\room1_tasmota\room.be --node room1 --restart
py -3.13 -m room_gw --config config.json                      # luôn chạy từ thư mục gateway
```
Kết quả đúng: `Đã kết nối broker local`, `Room1 online`, `Room2 online`, `Đã kết nối CoreIOT`. Web UI
`http://localhost:8080`, trung tâm sự kiện `http://localhost:8080/events`.

Linux: `sudo apt install mosquitto`, `sudo mosquitto_passwd -c /etc/mosquitto/passwd gateway`,
`sudo cp gateway/mosquitto.conf /etc/mosquitto/conf.d/smart-room.conf && sudo systemctl restart mosquitto`,
rồi `pip install -r requirements.txt` và `python -m room_gw --config config.json`.

## 6. TinyML: dữ liệu, huấn luyện, xuất mô hình

### 6.1. Hai mô hình
| | PRESENCE | OFF |
|---|---|---|
| Câu hỏi | Phòng có người không? | Phòng vừa trống: tắt đèn ngay hay chờ? |
| Chạy | Mỗi mẫu camera (2 s) | Mỗi phút khi phòng trống ≥ 60 s và đèn/quạt còn bật |
| Đặc trưng (6) | mẫu cuối, TB 5 mẫu, TB 15 mẫu, max 15 mẫu, tỉ lệ mẫu ≥ 3, phút từ lần cử động cuối | phút đã trống, giờ (sin, cos), cuối tuần, số lần vào phòng 30 phút, tỉ lệ có người 60 phút |
| Mô hình | MLP 6-8-1, 65 tham số | MLP 6-8-1, 65 tham số |
| Quyết định | có người khi p ≥ 0,60; trống khi p < 0,40 | tắt khi p ≥ 0,75 (chọn theo chi phí trên tập kiểm định) |

### 6.2. Kết quả trên dữ liệu mô phỏng (tập kiểm thử riêng, `docs/tinyml_report.json`)
| PRESENCE | TinyML | Luật ngưỡng 4, giữ 10 s |
|---|---|---|
| F1 | **0,939** | 0,730 |
| Phút báo nhầm "trống" khi có người | **44** | 272 |
| Số lần đổi trạng thái (chập chờn) | **659** | 2 008 |
| AUC | 0,990 | – |

| OFF (14 ngày, 1 lần tắt nhầm = 10 phút đèn sáng phí) | Chi phí |
|---|---|
| Luôn chờ 10 phút (`auto_off_s` = 600) | 1 003 |
| Luôn chờ 5 phút (tốt nhất trong các mức cố định) | 924 |
| **TinyML OFF** | **909** |


### 6.3. Huấn luyện lại và xuất
```powershell
cd gateway
py -3.13 tools\train_tinyml.py --simulate --out-dir ..            # dữ liệu mô phỏng
py -3.13 tools\train_tinyml.py --simulate --tflite --out-dir ..   # thêm TFLite int8 (cần: pip install tensorflow)
```
Dữ liệu thật:
- OFF: `--csv data\room1.csv` (cột `ts`, `people`; xuất bằng `tools\export_csv.py`), cần nhiều ngày.
- PRESENCE: `--motion-csv data\motion.csv` (cột `cam_motion`, `present` 0/1 do bạn ghi nhãn; mỗi dòng một mẫu 2 s).

Tệp sinh ra:

| Tệp | Dùng cho |
|---|---|
| `room1_tasmota/tinyml_model.be` | Room1 **và** Room2 (Tasmota/Berry) – tải lên cả hai mạch, khởi động lại |
| `docs/tinyml_*.tflite` | TFLite int8 cho TensorFlow Lite Micro (khớp quyết định float ≥ 97 %) |
| `docs/tinyml_model.json` | Trọng số, ngưỡng, tên đặc trưng |
| `docs/tinyml_report.json` | Chỉ số đánh giá |

Nhanh: cụm **0.6** (= 6.2 huấn luyện mô phỏng → 6.3 nạp `tinyml_model.be` qua MQTT, tự Restart), chạy cho room1 rồi room2.
Cách tay: tải `tinyml_model.be` lên mạch (Tools → Manage File System) rồi gõ `Restart 1`.

### 6.4. Bật / tắt TinyML trên Room1
`RoomML 0` tắt (không nhận biết người, không tắt sớm), `RoomML 1` bật. Thử tay: `RoomMotion 15` (giả một mẫu chuyển động).
Telemetry thêm: `ml` (có mô hình), `ml_presence` (xác suất có người), `ml_off` (xác suất nên tắt), `presence_src`.

## 7. Camera
Room2: điện thoại qua BLE, không cấu hình ở Gateway (xem [phone_cam_ble/README.md](phone_cam_ble/README.md)).
Room1 (và phòng bất kỳ đi qua Gateway):

| Nguồn | Cấu hình `cameras.room1` |
|---|---|
| Webcam laptop | `{"device": 0, "period_s": 2, "send_motion": true}` (cài `opencv-python`; tìm số webcam: `py tools\list_webcams.py`) |
| Điện thoại (app IP Webcam) | `{"url": "http://<ip-điện-thoại>:8080/shot.jpg", "period_s": 2, "send_motion": true}` |
| Cả hai (điện thoại chính, webcam dự phòng) | thêm cả `url` và `device` |

Đếm nhiều người: `"count_people": true`. Gateway chạy **YOLOX** (tìm người, kể cả quay lưng, ở xa) và **YuNet**
(tìm khuôn mặt, kể cả người chỉ lộ mặt) của opencv_zoo trong `gateway/models/`, khoảng 0,7 s/ảnh trên CPU; số người =
người YOLOX thấy + khuôn mặt nằm ngoài các khung người, lấy max của 3 ảnh gần nhất, gửi xuống Room1
(`smartroom/room1/count`). Room1: TinyML quyết định có/không người, số đếm cho biết bao nhiêu. `"show_window": true`
mở cửa sổ xem khung nhận diện.

Tuỳ chọn khác: `"presence": true` (cách B), `motion_threshold` (mặc định 4), `hold_s` (10), `"backend": "msmf"` nếu webcam không mở.
Gateway gửi `cam_online`, `cam_motion`, `cam_source` lên CoreIOT; ảnh lúc có sự kiện AI hiện ở `/events`.
Không có camera: `py tools\fake_phone_cam.py` giả lập.

## 8. Giả lập 
```powershell
cd gateway
py -3.13 tools\fake_room.py           # giả lập Room1 gửi telemetry qua MQTT
py -3.13 tools\fake_phone_cam.py      # giả lập camera điện thoại (HTTP, cho Room1)
```

## 9. Xử lý sự cố thường gặp
| Hiện tượng | Nguyên nhân / cách sửa |
|---|---|
| Mạch báo `MQT: Connect failed ... rc -2` | PC không nghe cổng 1883: Mosquitto chưa chạy hoặc `mosquitto.conf` thiếu `listener 1883 0.0.0.0`; tường lửa; mạch và PC khác mạng (3 số đầu IP phải giống) |
| `rc 5` | Sai user/mật khẩu MQTT |
| `No module named 'paho'` | Chạy bằng Python khác bản đã cài thư viện: dùng `py -3.13 -m room_gw ...` |
| PowerShell: `mosquitto is not recognized` | Gõ `.\mosquitto` |
| `/firmware/...bin` báo 404 | Thư mục `gateway\firmware` chưa có, hoặc Gateway không chạy từ thư mục `gateway` |
| Đổi Wi-Fi / IP PC | Task **2.4** cho từng mạch (nhập cổng COM, hoặc `mqtt` nếu mạch đang online) |
| Task 2.2: `Không thấy mạch roomX (MAC ...)` | Chạy **1.3**: cắm cáp vào cổng USB của chip (không phải cổng UART); đổi mạch thì sửa MAC trong `boards`; hoặc nhập thẳng `COMx` |
| Task 2.2: `Failed to connect` | Đóng Serial Monitor; giữ BOOT, bấm RST, thả BOOT rồi chạy lại; thử cáp USB khác |
| Trang web mạch chỉ còn Uptime, Heap, không có ô phòng | Chưa có cấu hình / tệp Berry (vừa nạp `.factory.bin`): task 2.4 → 2.5 |
| Task 1.2: `Khong restart duoc dich vu` | Bấm **Yes** ở hộp thoại UAC; bấm No thì dịch vụ không được khởi động lại |
| Cụm 0.3 dừng ở 3.1, không mở Web UI | Gateway chưa kết nối được Mosquitto: chạy 1.2, xem log 3.1 |
| Room2 `RoomBle` `packets 0` | Chưa `SetOption115 1`, firmware không phải `tasmota32s3-room-ble`, app chưa Bắt đầu hoặc *Phòng số* ≠ 2 |
| TinyML không chạy | Log khởi động phải có `ROOM: TinyML ... đã nạp`; kiểm tra đã tải `tinyml_model.be`, `config.json` có `send_motion` |

## 10. Chịu lỗi và lưu ý
- Gateway: callback bọc try/except, tự kết nối lại 1–15 s, outbox SQLite gửi bù, mỗi relay xử lý lệnh lần lượt.
- Room2: 10 s không nhận gói BLE → `cam_online = 0` (sau 30 s: alarm `CAMERA_2_OFFLINE`), coi phòng trống.
- Room1/Room2: mất MQTT ≥ 60 s thì tự tắt khi trống đủ `auto_off_s`; mất camera 10 s thì coi phòng trống; không có
  `tinyml_model.be` thì chạy như bản cũ.
- Không đưa `config.json`, `config.h`, token, mật khẩu Wi-Fi lên GitHub (`.gitignore` đã loại).
