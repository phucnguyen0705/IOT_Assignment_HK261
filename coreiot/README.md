# Cấu hình CoreIOT (bản 1 mạch: Room1)

Làm lần lượt từ bước 0 đến bước 7 trên https://app.coreiot.io. Chỉ có **2 thiết bị**:

| Thiết bị | Device profile | Ai tạo |
|---|---|---|
| `Smart_Room_Gateway` | `room-gateway` | Bạn tạo tay, bật **Is gateway**; token dán vào `gateway/config.json` |
| `Room1` | `room-node` | **Gateway tự tạo** khi mạch online, không tạo tay |

## Bước 0. Dọn bản cũ (khi làm lại)
1. Tắt Gateway trên PC (Ctrl+C).
2. **Entities → Devices**: xoá các thiết bị cũ (`Room1`, `Smart_Room_Gateway` và thiết bị khác còn sót).
   Xoá `Room1` cũ đồng thời xoá shared attributes `fw_url`/`fw_version` cũ. Nếu `fw_url` còn trỏ IP cũ, Gateway
   sẽ OTA liên tục và mạch kẹt ở firmware safeboot.
3. **Advanced features → OTA updates**: xoá gói OTA cũ. **Dashboards**: xoá dashboard `Smart Room` cũ.

## Bước 1. Device profile
**Profiles → Device profiles → +**, tạo:
- `room-gateway`
- `room-node`: **tạo trước khi chạy Gateway**, để Room1 được tự gán đúng profile.

## Bước 2. Thiết bị Gateway
1. **Entities → Devices → +**, đặt tên `Smart_Room_Gateway`, chọn profile `room-gateway`, **bật "Is gateway"**.
2. Mở thiết bị → **Copy access token**.
3. Dán token vào `gateway/config.json`. Các mục khác chỉ khai báo Room1:
   ```json
   "local_mqtt": {"host": "127.0.0.1", "port": 1883, "username": "gateway", "password": "<mật-khẩu-MQTT>"},
   "coreiot": {"host": "app.coreiot.io", "port": 1883, "access_token": "<token vừa copy>"},
   "devices": {"room1": "Room1"},
   "cameras": {"room1": {"device": 0, "period_s": 2, "send_motion": true}},
   ```

## Bước 3. Rule chain "Smart Room" (T12)
**Rule chains → +**, tạo `Smart Room`:

```
Input ─► Device Profile ─(Success)─► Message Type Switch ─(Post telemetry)─► Save Timeseries
          │
          ├─► Script Filter rule_autooff_filter.js ─(True)─► Script rule_autooff_rpc.js ─► RPC Call Request
          └─► Script Filter rule_lighton_filter.js ─(True)─► Script rule_lighton_rpc.js ─► RPC Call Request
```

- Dán nội dung 4 file `.js` trong thư mục này vào các node tương ứng.
- Node **Device Profile** là bắt buộc: không có node này thì Alarm rules (bước 4) không chạy.
- Lưu xong → **Profiles → room-node → Default rule chain** = `Smart Room`.

Hoạt động:
- **Tự tắt**: chế độ tự động bật, `people = 0`, `vacant_s >= auto_off_s`, đèn hoặc quạt còn bật → RPC `allOff`.
- **Tự bật đèn**: phòng vừa từ trống sang có người (`entered = 1`), đèn đang tắt → RPC `setLight {"on": true}`.
  Người dùng tắt đèn khi đang có người thì đèn không bị bật lại.

## Bước 4. Cảnh báo (T13)
**Profiles → room-node → Alarm rules**:

| Alarm type | Điều kiện | Mức |
|---|---|---|
| Room AI event | `ai_alert` (Numeric) = 1; loại sự kiện ở `ai_event` | Major |
| Camera offline | `cam_online` = 0 | Warning |
| Overcrowded | `people` > 40 | Warning |

**Notification center → Rules → +**: trigger *Alarm* (3 alarm type trên), người nhận, kênh Web / Mobile app / Email.

## Bước 5. Chạy Gateway và kiểm tra Room1
```powershell
cd gateway
py -3.13 -m room_gw --config config.json
```
- Log phải có `Đã kết nối broker local`, `Room1 online`, `Đã kết nối CoreIOT`.
- **Devices** tự xuất hiện `Room1` (profile `room-node`), tab **Latest telemetry** có `people`, `light`,
  `presence_src`, `cam_motion`...
- Tuỳ chọn: Room1 → **Attributes → Shared attributes** thêm `auto_off_s` (mặc định 600, từ 30 đến 7200 giây) và
  `auto_mode` (true/false). Gateway chuyển xuống mạch bằng lệnh `RoomAutoOff` và `RoomAuto`.
- Tuỳ chọn: **Server attributes** thêm `inactivityTimeout = 120000` để CoreIOT báo khi Room1 mất kết nối.

## Bước 6. Dashboard (T11)
**Dashboards → + → Import dashboard** → `smart_room_dashboard.json`.

Nội dung: thẻ Room1 (số người, đèn, quạt, tự động, sự kiện AI), 6 nút RPC, biểu đồ số người, bảng cảnh báo.
Dashboard tìm thiết bị theo tên `Room1`. Đổi tên thiết bị thì sinh lại:
```bash
python tools/make_dashboard.py --rooms <TênMới>
```

## Bước 7. OTA Room1 qua Gateway (T14, chỉ làm khi muốn thử)
1. Build Tasmota (`tasmota32s3-room`), chép `build_output/firmware/tasmota32s3-room.bin` (**không** phải
   `.factory.bin`) vào `gateway/firmware/`. Mở thử `http://<IP-PC>:8080/firmware/tasmota32s3-room.bin`.
2. **OTA updates → +**: Title `room1-tasmota`, Version `1.0.1`, profile `room-node`, Type Firmware,
   chọn **Use external URL** và dán URL trên.
3. **Room1 → Firmware** → chọn gói. Gateway gửi `OtaUrl` + `Upgrade 1` cho mạch.
4. Theo dõi telemetry `fw_state`: DOWNLOADING → UPDATING → VERIFYING → UPDATED (hoặc FAILED + `fw_error`).

> **Đổi mạng Wi-Fi hoặc IP PC thì phải sửa URL OTA.** URL trỏ IP cũ làm mạch tải thất bại và kẹt ở safeboot
> (log có `release-safeboot`, `OTA: Connection timeout`). Cách thoát: sửa hoặc xoá gói OTA, rồi gõ trên mạch
> `OtaUrl http://<IP-PC-mới>:8080/firmware/tasmota32s3-room.bin` và `Upgrade 1`.

Không dùng gói OTA: gửi RPC tới Room1 `upgradeFirmware {"url": "http://<IP-PC>:8080/firmware/tasmota32s3-room.bin", "version": "1.0.1"}`.

## Telemetry và RPC

| Thiết bị | Telemetry |
|---|---|
| Room1 | `people`, `vacant_s`, `light`, `fan`, `auto`, `auto_off_s`, `presence_src`, `ml`, `ml_presence`, `ml_off`, `entered`, `anomaly_score`, `ai_alert`, `ai_event`, `cam_online`, `cam_motion`, `cam_source`, `wifi_rssi`, `members`, `rssi_max` |
| Smart_Room_Gateway | `devices_online`, `outbox_size`, `uptime_s` |

| Thiết bị | RPC |
|---|---|
| Room1 | `setLight {"on"}`, `setFan {"on"}`, `setRelay {"ch","on"}`, `allOff`, `setAuto <bool>`, `getState`, `upgradeFirmware {"url","version"}` |
| Smart_Room_Gateway | `listDevices`, `syncAttributes` |

