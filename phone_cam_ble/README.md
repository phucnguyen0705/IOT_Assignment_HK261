# phone_cam_ble – camera Room2 trên điện thoại Android, gửi qua BLE

Điện thoại (đã nhắm tới **OPPO A6, Android 16**; chạy được trên Android 8 trở lên) làm camera cho Room2.
Ảnh được xử lý ngay trên điện thoại, chỉ gửi 2 con số cho mạch ESP32-S3 Room2 bằng **BLE advertising**:

| Chức năng trên điện thoại | Cách làm | Mạch dùng vào việc gì |
|---|---|---|
| 1. Mức chuyển động `cam_motion` | Ảnh xám 64×48, trung bình \|ảnh này − ảnh trước\|, 2 s/lần (**cùng công thức** với `gateway/room_gw/camera.py`) | Đầu vào mô hình TinyML PRESENCE → có người / không |
| 2. Đếm người | ML Kit Face Detection (chạy offline trên máy), lấy max 3 mẫu gần nhất | `people` khi TinyML báo có người |

```
Điện thoại ──BLE adv (2 s)──► ESP32-S3 Room2 (room.be: TinyML) ──MQTT──► Gateway PC ──► CoreIOT
Webcam laptop ──► Gateway PC ──MQTT motion/count──► ESP32-S3 Room1
```


## Định dạng gói
Manufacturer Specific Data, company ID `0xFFFF` (dành cho thử nghiệm), 9 byte:

| Byte | 0–1 | 2 | 3 | 4 | 5–6 | 7 | 8 |
|---|---|---|---|---|---|---|---|
| Ý nghĩa | `'S' 'R'` | phiên bản = 1 | số phòng (2) | seq (tăng mỗi mẫu) | motion × 100, uint16 little-endian | số người | cờ: bit0 = camera đang chạy |

Mạch chỉ nhận gói đúng `SR 01`, đúng số phòng (chữ số cuối Topic: `room2` → 2), bỏ gói trùng `seq`
(điện thoại phát lại cùng gói ~10 lần/giây). Android đổi địa chỉ MAC ngẫu nhiên nên mạch **không** lọc theo MAC.

## Build và cài – trong VS Code, không cần Android Studio (đã chạy thành công)

### Cài công cụ (một lần)
Nhanh nhất: tải *Command line tools only* (Windows) ở https://developer.android.com/studio, giải nén thành
`C:\Android\cmdline-tools\latest\bin\...`, rồi Run Task **5.1. App điện thoại: cài công cụ**. Task cài JDK 17,
scrcpy (chiếu màn hình) bằng winget, đặt `ANDROID_HOME` và tải platform-tools, android-36, build-tools 36.
Gõ `y` khi hỏi license. Làm tay thì theo bảng dưới.

| Công cụ | Cách cài | Ghi chú |
|---|---|---|
| JDK 17 | `winget install Microsoft.OpenJDK.17` | Gradle 8.11 **không** chạy với Java 26 (lỗi `What went wrong: 26`); task 5.2 tự chọn JDK 17 |
| Android SDK | Tải *Command line tools only* (Windows) ở https://developer.android.com/studio, giải nén thành `C:\Android\cmdline-tools\latest\bin\...`, rồi chạy lệnh bên dưới | Gõ `y` khi hỏi license |
| scrcpy | `winget install Genymobile.scrcpy` | Chỉ cần khi quay video, dùng với 5.6 |
| Gradle | **Không cần cài**: dự án đã có `gradlew.bat` (Gradle 8.11.1) | – |

```powershell
setx ANDROID_HOME C:\Android
C:\Android\cmdline-tools\latest\bin\sdkmanager.bat "platform-tools" "platforms;android-36" "build-tools;36.0.0"
```

### Build và cài (mỗi lần sửa app)
Nhanh: Run Task **0.5 CỤM 5** chạy liền 5.2 → 5.3 → 5.4 (điện thoại đã bật Gỡ lỗi USB và cắm cáp, bước 2 bên dưới).
Từng bước:

1. Run Task **5.2. App điện thoại: build APK**. Lần đầu mất khoảng 7 phút, các lần sau nhanh hơn. Kết quả là tệp
   `app\build\outputs\apk\debug\app-debug.apk` (khoảng 42 MB, phần lớn là mô hình ML Kit).
2. Điện thoại: **Cài đặt → Giới thiệu về điện thoại → Phiên bản**, bấm 7 lần vào *Số phiên bản* để bật
   **Tùy chọn nhà phát triển**, rồi bật **Gỡ lỗi USB** (và *Cài đặt qua USB* nếu có). Cắm cáp, bấm **Cho phép**
   (nên tích *Luôn cho phép từ máy tính này*).
3. Run Task **5.3. App điện thoại: cài qua USB**. Lệnh `adb devices` phải thấy `device`; cài xong in ra `Success`.
   - `unauthorized`: mở khoá điện thoại, bấm Cho phép (chọn chế độ USB *Truyền tệp* nếu không thấy hộp thoại).
   - Không dùng cáp: chép `app-debug.apk` sang điện thoại rồi bấm vào tệp để cài.
4. Cài xong có thể **tắt Tùy chọn nhà phát triển**; app vẫn chạy. Bật lại khi cần cài bản mới qua cáp.
5. Run Task **5.4. App điện thoại: cấp quyền + mở app**: cấp sẵn quyền Camera và Thiết bị lân cận (phát BLE)
   rồi mở app, không phải bấm Cho phép trên điện thoại.
6. App tự tắt hoặc báo lỗi: chạy Run Task **5.7** (log), mở lại app, gửi đoạn log có `FATAL`.

## Dùng
1. Bật **Bluetooth** trên điện thoại (không cần ghép đôi với mạch).
2. Mở app **SmartRoom Cam BLE**, ô *Phòng số* = `2`, bấm **Bắt đầu**, cho phép **Camera** và **Thiết bị lân cận**.
3. Dựng điện thoại nhìn bao quát phòng, cắm sạc. **Giữ app ở màn hình chính** (app giữ màn hình sáng):
   ColorOS chặn camera của app chạy nền.
4. Màn hình hiện `chuyển động x.xx · n người · xử lý … ms` và `BLE: đang phát`.
5. Kiểm tra trên mạch Room2: Run Task **5.5**, xem kết quả ở **4.1** (room2). Đúng khi `"online":1`, `packets`
   tăng dần, `rssi` khoảng −40…−80. Có thể gõ `RoomBle` trong Console của mạch thay cho task.

ColorOS hay tự tắt app tiết kiệm pin: **Cài đặt → Pin → (app) → Cho phép hoạt động nền / Không tối ưu**.

## Xử lý sự cố
| Hiện tượng | Cách sửa |
|---|---|
| `BLE: hãy bật Bluetooth` | Bật Bluetooth; một số máy cần bật cả Vị trí cho BLE trên Android ≤ 11 |
| `BLE: không phát được, mã lỗi 1/2` | Quá nhiều app đang phát BLE (đồng hồ, tai nghe…): tắt bớt rồi Bắt đầu lại |
| Mạch `RoomBle` → `"RoomBle":0` | Firmware chưa có BLE: nạp `tasmota32s3-room-ble` (xem `room2_tasmota/README.md`) |
| `RoomBle` `online 0`, `packets 0` | Chưa gõ `SetOption115 1` trên mạch; sai số phòng (Topic mạch phải là `room2`), điện thoại xa quá (> 10 m qua tường), app đang ở nền |
| Luôn báo có người | Camera rung (dựng chắc), đèn nhấp nháy; xem `chuyển động` trên app khi phòng trống phải < 3 |
