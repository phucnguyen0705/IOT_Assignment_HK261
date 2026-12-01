# prompt.md – Prompt mẫu để làm việc với AI trên dự án này

Dán khối **Bối cảnh** vào đầu cuộc trò chuyện mới với AI, rồi chọn một prompt ở mục **Nhiệm vụ** bên dưới.
Thay các phần `<...>` trước khi gửi.

## Bối cảnh (luôn dán)

```text
Tôi đang làm Bài tập lớn IoT (HCMUT, HK261): hệ thống Smart Room tự bật/tắt đèn, quạt theo người trong phòng.
- Room1: mạch YoloUNO ESP32-S3 chạy Tasmota tự build (không BLE) + Berry (room.be). Đèn = LED thường GPIO48
  (Relay1), quạt = NeoPixel GPIO45 (Relay2 ảo trên GPIO5). TinyML (MLP 6-8-1) chạy trên mạch:
  PRESENCE (có người hay không, từ mức chuyển động camera) và OFF (tắt sớm khi phòng vừa trống).
- IoT Gateway Python trên PC: Mosquitto local, đọc webcam mỗi 2 s, gửi cam_motion xuống mạch, đếm người bằng
  YOLOX + YuNet (OpenCV 5) và gửi số người xuống mạch; AI trên Gateway (luật + Isolation Forest) phát hiện
  AFTER_HOURS, ENERGY_WASTE, OVERCROWDED, UNTRACKED_PRESENCE, ANOMALY; Web UI :8080 và trung tâm sự kiện /events.
- CoreIOT (ThingsBoard): Gateway API, thiết bị Smart_Room_Gateway (Is gateway) + Room1 (profile room-node),
  RuleChain 3 nhánh (tự bật đèn, tự bật quạt, tự tắt khi trống quá auto_off_s), alarm + notification,
  dashboard, OTA qua shared attributes fw_title/fw_url/fw_version (đã chạy thành công).
- Room2: ESP32-S3 thứ hai (Tasmota có BLE), đèn GPIO45 (Relay1), quạt GPIO48 (Relay2). Camera là điện thoại
  OPPO A6 Android 16 chạy app phone_cam_ble: tính chuyển động + đếm khuôn mặt trên máy, phát BLE advertising;
  mạch nhận bằng Berry BLE.adv_cb và chạy TinyML. Cùng một Gateway; rule chain có nhánh liên phòng (Pair).
- Yếu tố công nghệ đăng ký: T03, T04, T05, T07, T08, T09, T10, T11, T12, T13, T14, T15; nâng cao N05, N06.
Mã nguồn: https://github.com/phucnguyen0705/IOT_Assignment_HK261
Quy tắc: không yêu cầu/không in mật khẩu, token; không đọc gateway/config.json; trả lời bằng tiếng Việt.
```

## Nhiệm vụ

### 1. Viết một mục của báo cáo
```text
Viết mục <3.5.2 Huấn luyện và đánh giá mô hình> của báo cáo theo mẫu của trường, giọng văn học thuật, có bảng
và chỗ chèn hình (ghi "Hình x.y. ..."). Dùng số liệu: <dán docs/tinyml_report.json hoặc số liệu đo>.
Độ dài khoảng <1–2> trang. Ghi rõ mã yếu tố công nghệ liên quan.
```

### 2. Bảng tính năng F01… (Mục 1.4) và ánh xạ công nghệ (Mục 2.4)
```text
Từ bối cảnh trên, lập Bảng 1.1 (Mã F01.., mô tả cụ thể kiểm chứng được, thiết bị thực hiện, mức ưu tiên) và
Bảng 2.1 ánh xạ mỗi F0x với mã T/N tương ứng. Mỗi yếu tố đăng ký phải phục vụ ít nhất một tính năng.
```

### 3. Kịch bản đo đạc (Chương 4)
```text
Đề xuất kịch bản đo cho: độ trễ dashboard → mạch, mạch → dashboard, thời gian OTA, thời gian phản hồi
cảnh báo, độ chính xác đếm người. Mỗi chỉ số: cách đo, số lần lặp, công cụ, bảng ghi kết quả.
```

### 4. Sửa lỗi
```text
Gateway/mạch đang bị: <mô tả>. Log: <dán log task A2 hoặc C1, đã xoá mật khẩu/token>.
Tìm nguyên nhân và cách sửa; nếu cần sửa mã thì chỉ ra tệp và đoạn cần đổi.
```

### 5. Thêm tính năng
```text
Đọc report/agent.md (quy ước dự án) rồi thêm tính năng: <mô tả>. Giữ nguyên sơ đồ chân GPIO của Room1/Room2, không dùng ESP-NOW.
Cập nhật README và dashboard nếu có telemetry mới.
```

### 6. Chuẩn bị video demo
```text
Dựa trên report/KichBan_Demo.md, viết lời thuyết minh ngắn cho từng đoạn video (≤ 2 câu/đoạn), ghi mã
yếu tố công nghệ và thời lượng gợi ý, tổng video ≤ <8> phút.
```
