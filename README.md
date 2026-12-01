# Smart Room – tự bật, tắt đèn quạt theo người trong phòng

Bài tập lớn IoT (HCMUT). Hai phòng, mỗi phòng một mạch **ESP32-S3** chạy Tasmota điều khiển đèn, quạt; **một IoT
Gateway** trên PC (Python) nối cả hai mạch với **CoreIOT**. Room1 dùng webcam laptop (qua Gateway), Room2 dùng
**camera điện thoại Android gửi thẳng tới mạch qua BLE**. **TinyML chạy ngay trên mạch** quyết định *có người /
không có người* và *có nên tắt đèn ngay không*. Có dashboard, RuleChain (kể cả luật liên phòng), cảnh báo, OTA và
trung tâm sự kiện.

Tài liệu tổng hợp: [report/MoTa_DeTai.md](report/MoTa_DeTai.md) (mô tả đề tài, mục đích từng chức năng, kết quả),
[report/script.md](report/script.md) (task, module, rules), [report/TuDanhGia.md](report/TuDanhGia.md) (tự đánh giá).

![Web UI Gateway](docs/gateway_ui.png)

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
  R2[Room2 – ESP32-S3 + Tasmota BLE<br>room.be + TinyML<br>đèn GPIO45 · quạt GPIO48] -- MQTT local<br>tele/room2/ROOM --> GW
  GW[IoT Gateway – PC<br>Mosquitto · Python · SQLite<br>AI · Web UI :8080 · /events] -- Gateway MQTT API --> C[(CoreIOT<br>Dashboard · RuleChain<br>Alarm · OTA)]
  C -- RPC setLight / setFan / allOff<br>cho Room1 hoặc Room2 --> GW
```

Luồng chính:
1. Room1: Gateway đọc webcam mỗi 2 s, tính mức chuyển động `cam_motion` và gửi xuống mạch.
   Room2: app trên điện thoại tự tính `cam_motion` (cùng công thức) và đếm khuôn mặt, phát qua BLE; mạch Room2 nhận thẳng.
2. Mỗi mạch chạy mô hình TinyML **PRESENCE** trên ESP32-S3 → `people`, gửi `tele/roomN/ROOM`.
3. Gateway chuyển lên CoreIOT; RuleChain bật đèn khi phòng vừa có người, tắt khi trống đủ `auto_off_s`.
   Luật liên phòng: phòng nào có ≥ 2 người thì bật đèn phòng kia (quan hệ `Pair`).
4. Khi phòng vừa trống, mỗi phút mạch chạy mô hình TinyML **OFF**: nếu đủ chắc chắn phòng còn trống thì tắt
   đèn/quạt ngay, không chờ hết `auto_off_s`.
5. AI trên Gateway phát hiện bất thường (lãng phí điện, ngoài giờ, quá tải, Isolation Forest), ghi sự kiện kèm ảnh.

## 2. Thư mục

| Thư mục | Nội dung |
|---|---|
| `room1_tasmota/` | Firmware Room1 + các tệp Berry **dùng chung 2 phòng** (`room.be`, `autoexec.be`, `tinyml_model.be`), cấu hình build Tasmota. **[room1_tasmota/README.md](room1_tasmota/README.md)** |
| `room2_tasmota/` | Room2: lệnh cấu hình (đèn GPIO45, quạt GPIO48, BLE), firmware `tasmota32s3-room-ble`. **[room2_tasmota/README.md](room2_tasmota/README.md)** |
| `phone_cam_ble/` | App Android (Kotlin, CameraX, ML Kit): camera Room2, gửi qua BLE. **[phone_cam_ble/README.md](phone_cam_ble/README.md)** |
| `gateway/` | IoT Gateway (Python): `room_gw/` mã chính, `tools/` công cụ (huấn luyện TinyML, AI, giả lập) |
| `coreiot/` | Hướng dẫn CoreIOT, script RuleChain (4 nhánh, gồm liên phòng), dashboard 1 và 2 phòng ([coreiot/README.md](coreiot/README.md)) |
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
| T12 | RuleChain: tự bật đèn/quạt khi có người, tự tắt khi trống quá `auto_off_s`, luật liên phòng (Room1 ↔ Room2) | 1,0 |
| T13 | Alarm + notification | 0,5 |
| T14 | OTA Room1/Room2 qua Gateway (shared attribute `fw_url`, `fw_version`) | 2,0 |
| T15 | Gateway CoreIOT đồng bộ 2 thiết bị con, attributes, RPC | 2,0 |
| N06 | Trung tâm sự kiện `/events`: ghi sự kiện AI kèm ảnh, lọc, biểu đồ, cảnh báo trực tiếp, CSV | +1 nâng cao |

| N05 | App mobile `phone_cam_ble` (xử lý ảnh trên điện thoại, gửi BLE) | đăng ký thêm |

Tổng đăng ký công nghệ 14 → tính tối đa 8. Không dùng ESP-NOW (T06): Android không gửi được ESP-NOW.

## 5. Cài đặt và chạy

Thứ tự: **Mosquitto → Gateway → Room1 → Room2 + điện thoại → CoreIOT**. Lệnh dưới đây cho Windows (PowerShell); Linux ở cuối 5.2.

### 5.1. Mosquitto (broker MQTT trên PC)
1. Cài Mosquitto 2.x từ mosquitto.org.
2. PowerShell **Run as administrator**:
   ```powershell
   cd "C:\Program Files\mosquitto"
   .\mosquitto_passwd -c -b passwd gateway <mật-khẩu-MQTT>
   Add-Content mosquitto.conf "`nlistener 1883 0.0.0.0`nallow_anonymous false`npassword_file C:\Program Files\mosquitto\passwd"
   netsh advfirewall firewall add rule name="MQTT 1883" dir=in action=allow protocol=TCP localport=1883
   netsh advfirewall firewall add rule name="Gateway 8080" dir=in action=allow protocol=TCP localport=8080
   ```
3. Chạy: `net start mosquitto`. Kiểm tra `netstat -an | findstr LISTENING | findstr 1883` phải thấy `0.0.0.0:1883`.
   Nếu dịch vụ không lên: chạy thẳng `.\mosquitto -c mosquitto.conf -v` (giữ cửa sổ mở) để xem lỗi.

### 5.2. Gateway
```powershell
cd gateway
py -3.13 -m pip install -r requirements.txt opencv-python
copy config.example.json config.json
```
Sửa `config.json`:
- `local_mqtt.password`: mật khẩu MQTT ở 5.1.
- `coreiot.access_token`: token của thiết bị `Smart_Room_Gateway` trên CoreIOT.
- `devices`: `{"room1": "Room1", "room2": "Room2"}`.
- `cameras` cho TinyML (cách A) – **chỉ room1**, Room2 không qua Gateway:
  ```json
  "cameras": {"room1": {"device": 0, "period_s": 2, "send_motion": true, "count_people": true}},
  ```
Chạy (luôn chạy **từ thư mục `gateway`**):
```powershell
py -3.13 -m room_gw --config config.json
```
Kết quả đúng: `Đã kết nối broker local`, `Room1 online`, `Đã kết nối CoreIOT`. Web UI: `http://localhost:8080`,
trung tâm sự kiện: `http://localhost:8080/events`.

Linux: `sudo apt install mosquitto`, `sudo mosquitto_passwd -c /etc/mosquitto/passwd gateway`,
`sudo cp gateway/mosquitto.conf /etc/mosquitto/conf.d/smart-room.conf && sudo systemctl restart mosquitto`,
rồi `pip install -r requirements.txt` và `python -m room_gw --config config.json`.

### 5.3. Room1 (Tasmota)
Run Task (chọn `room1`): **E1** (build) → **E2** (nạp qua USB) → **B1** (Wi-Fi, MQTT, GPIO) → **B2** (nạp 3 tệp
Berry) → **C1** (xem MQTT). Bảng đầy đủ các task ở mục 5.5.

Build, nạp, cấu hình Wi-Fi / MQTT / LED và tải `room.be`, `autoexec.be`, `tinyml_model.be`:
**[room1_tasmota/README.md](room1_tasmota/README.md)**.

### 5.4. Room2 (ESP32-S3 + điện thoại)
1. Run Task (chọn `room2`): **E1** → **E2** → **B1** (đèn GPIO45, quạt GPIO48, `SetOption115 1`). Thêm `"room2": "Room2"`
   vào `devices` trong `config.json`, chạy lại **A2**, rồi **B2**. Chi tiết: **[room2_tasmota/README.md](room2_tasmota/README.md)**.
2. App điện thoại: **F1** (build APK) → **F2** (cài qua USB) → mở app, *Phòng số* = 2, **Bắt đầu**.
   Chi tiết, cài JDK 17 và Android SDK: **[phone_cam_ble/README.md](phone_cam_ble/README.md)**.
3. Kiểm tra: Gateway log `Room2 online`; task **C3**, kết quả ở **C1** (room2): `"online":1`, `packets` tăng.

### 5.5. Run Task trong VS Code (`.vscode/tasks.json`)
Ctrl+Shift+P → *Tasks: Run Task*. Task có "(chọn phòng)" sẽ hỏi `room1` / `room2`.

| Nhóm | Task | Dùng khi |
|---|---|---|
| A. PC | **A0** cài thư viện Python · **A1** kiểm tra Mosquitto · **A2** chạy Gateway · **A3** mở Web UI | A0 một lần; A1, A2 mỗi lần làm việc |
| B. Mạch | **B1** cấu hình Wi-Fi, MQTT, GPIO (USB hoặc `mqtt`) · **B2** nạp 3 tệp Berry · **B3** nạp lại `room.be` | Sau khi nạp firmware; đổi Wi-Fi; sửa code Berry |
| C. Kiểm tra | **C1** xem MQTT · **C2** thử TinyML (`RoomML`, `RoomMotion 15`) · **C3** Room2: `RoomBle` | Theo dõi, quay minh chứng |
| D. TinyML | **D1** huấn luyện, xuất mô hình · **D2** nạp `tinyml_model.be` | Huấn luyện lại; sau D1 chạy D2 cho cả 2 phòng |
| E. Firmware | **E1** build + chép vào Gateway · **E2** nạp lần đầu qua USB (esptool) · **E3** OTA qua Gateway | Room1 → `tasmota32s3-room`, Room2 → `tasmota32s3-room-ble` (task tự chọn) |
| F. Điện thoại | **F1** build APK · **F2** cài qua USB (adb) · **F3** xem log lỗi app | Lần đầu, hoặc khi sửa app |

Thứ tự lần đầu: A0 → A1 → A2 · (mỗi mạch) E1 → E2 → B1 → B2 → C1 · (điện thoại) F1 → F2 → C3.

### 5.6. CoreIOT
[coreiot/README.md](coreiot/README.md): thiết bị `Smart_Room_Gateway` (Is gateway), profile `room-node`, rule chain
(có node **Device Profile**), alarm, notification, dashboard, OTA. Bản 2 phòng: quan hệ `Pair`, nhánh "Phòng tràn",
dashboard `smart_room_dashboard_2rooms.json` (mục *Bản 2 phòng* trong README CoreIOT).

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
| Luôn chờ 10 phút (mặc định `auto_off_s` = 600) | 1 003 |
| Luôn chờ 5 phút (tốt nhất trong các mức cố định) | 924 |
| **TinyML OFF** | **909** |

Mô hình OFF chỉ hơn mức chờ cố định tốt nhất một chút trên dữ liệu mô phỏng; giá trị chính là tự thích nghi theo giờ
và thói quen thay vì phải chọn tay `auto_off_s`. Cần dữ liệu thật để đánh giá lại.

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

Sau khi huấn luyện lại: tải `tinyml_model.be` mới lên Room1 (Tools → Manage File System) và gõ `Restart 1`.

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

## 8. Giả lập (không cần mạch, camera)
```powershell
cd gateway
py -3.13 tools\fake_room.py           # giả lập Room1 gửi telemetry qua MQTT
py -3.13 tools\fake_phone_cam.py      # giả lập camera điện thoại (HTTP, cho Room1)
```
Room2 không có điện thoại: Console mạch `RoomMotion 15` (giả một mẫu chuyển động). Thử gói BLE bằng app nRF Connect
(Advertiser, Manufacturer data company `0xFFFF`, dữ liệu `53 52 01 02 <seq> <motion×100, 2 byte LE> <số người> 01`).

## 9. Xử lý sự cố thường gặp
| Hiện tượng | Nguyên nhân / cách sửa |
|---|---|
| Mạch báo `MQT: Connect failed ... rc -2` | PC không nghe cổng 1883: Mosquitto chưa chạy hoặc `mosquitto.conf` thiếu `listener 1883 0.0.0.0`; tường lửa; mạch và PC khác mạng (3 số đầu IP phải giống) |
| `rc 5` | Sai user/mật khẩu MQTT |
| `No module named 'paho'` | Chạy bằng Python khác bản đã cài thư viện: dùng `py -3.13 -m room_gw ...` |
| PowerShell: `mosquitto is not recognized` | Gõ `.\mosquitto` |
| `/firmware/...bin` báo 404 | Thư mục `gateway\firmware` chưa có, hoặc Gateway không chạy từ thư mục `gateway` |
| Đổi Wi-Fi | Room1: `Backlog SSId1 <tên>; Password1 <mật khẩu>`, rồi `MqttHost <IP PC mới>` |
| Room2 `RoomBle` `packets 0` | Chưa `SetOption115 1`, firmware không phải `tasmota32s3-room-ble`, app chưa Bắt đầu hoặc *Phòng số* ≠ 2 |
| TinyML không chạy | Log khởi động phải có `ROOM: TinyML ... đã nạp`; kiểm tra đã tải `tinyml_model.be`, `config.json` có `send_motion` |

## 10. Chịu lỗi và lưu ý
- Gateway: callback bọc try/except, tự kết nối lại 1–15 s, outbox SQLite gửi bù, mỗi relay xử lý lệnh lần lượt.
- Room2: 10 s không nhận gói BLE → `cam_online = 0` (alarm Camera offline), coi phòng trống.
- Room1/Room2: mất MQTT ≥ 60 s thì tự tắt khi trống đủ `auto_off_s`; mất camera 10 s thì coi phòng trống; không có
  `tinyml_model.be` thì chạy như bản cũ.
- Không đưa `config.json`, `config.h`, token, mật khẩu Wi-Fi lên GitHub (`.gitignore` đã loại).
