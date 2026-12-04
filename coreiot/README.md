# Cấu hình CoreIOT
\ Hệ thống có 2 phòng dùng chung một Gateway:

| Thiết bị | Device profile | Ai tạo |
|---|---|---|
| `Smart_Room_Gateway` | `room-gateway` | Bạn tạo tay, bật **Is gateway**; token dán vào `gateway/config.json` |
| `Room1`, `Room2` | `room-node` | **Gateway tự tạo** khi mạch online, không tạo tay |

```
Webcam ─► Gateway (PC) ─MQTT─► Room1 ─┐
Điện thoại ─BLE─► Room2 ──────MQTT────┴─► Gateway ─► CoreIOT: Room1, Room2 ─► rule chain "Smart Room" ─► RPC từng phòng
```

- Room1: camera là webcam laptop, ảnh đi qua Gateway.
- Room2: camera là điện thoại Android (app `phone_cam_ble`) gửi thẳng tới mạch qua BLE; mạch Room2 nối Wi-Fi tới
  cùng Mosquitto/Gateway với Room1. Cách dựng mạch: [room2_tasmota/README.md](../room2_tasmota/README.md).

## Bước 0. Dọn bản cũ 
1. Tắt Gateway trên PC (Ctrl+C).
2. **Entities → Devices**: xoá các thiết bị cũ (`Room1`, `Room2`, `Smart_Room_Gateway` và thiết bị khác còn sót).
   Xoá thiết bị cũ đồng thời xoá shared attributes `fw_url`/`fw_version` cũ. Nếu `fw_url` còn trỏ IP cũ, Gateway
   sẽ OTA liên tục và mạch kẹt ở firmware safeboot.
3. **Advanced features → OTA updates**: xoá gói OTA cũ. **Dashboards**: xoá dashboard `Smart Room` cũ.

## Bước 1. Device profile
**Profiles → Device profiles → +**, tạo:
- `room-gateway`
- `room-node`: **tạo trước khi chạy Gateway**, để Room1, Room2 được tự gán đúng profile.

## Bước 2. Thiết bị Gateway
1. **Entities → Devices → +**, đặt tên `Smart_Room_Gateway`, chọn profile `room-gateway`, **bật "Is gateway"**.
2. Mở thiết bị → **Copy access token**.
3. Dán token vào `gateway/config.json`; khai báo cả 2 phòng, `cameras` **chỉ** có `room1` (Room2 không qua Gateway):
   ```json
   "local_mqtt": {"host": "127.0.0.1", "port": 1883, "username": "gateway", "password": "<mật-khẩu-MQTT>"},
   "coreiot": {"host": "app.coreiot.io", "port": 1883, "access_token": "<token vừa copy>"},
   "devices": {"room1": "Room1", "room2": "Room2"},
   "cameras": {"room1": {"device": 0, "period_s": 2, "send_motion": true}},
   ```
   Một token gateway dùng cho cả 2 phòng.

## Bước 3. Rule chain "Smart Room"
**Rule chains → +**, tạo `Smart Room`:

```
Input ─► Device Profile ─(Success)─► Message Type Switch ─(Post telemetry)─► Save Timeseries
                                              │
                                              └─(RPC Request to Device)─► RPC Call Request   ← bắt buộc cho nút trên dashboard
          │
          ├─► Script Filter rule_autooff_filter.js ─(True)─► Script rule_autooff_rpc.js ─► RPC Call Request
          ├─► Script Filter rule_lighton_filter.js ─(True)─► Script rule_lighton_rpc.js ─► RPC Call Request
          └─► Script Filter rule_fanon_filter.js   ─(True)─► Script rule_fanon_rpc.js   ─► RPC Call Request
```

- Dán nội dung 6 file `.js` trong thư mục này vào các node tương ứng.
- Node **Device Profile** là bắt buộc: không có node này thì Alarm rules (bước 4) không chạy.
- Lưu xong → **Profiles → room-node → Default rule chain** = `Smart Room`.

3 nhánh áp cho cả hai phòng (cùng profile `room-node`), mỗi nhánh gửi RPC về đúng phòng vừa gửi telemetry:

| Nhánh | Script | Kích hoạt | Hành động |
|---|---|---|---|
| Tự tắt | `rule_autooff_*` | tự động bật, `people = 0`, `vacant_s >= auto_off_s`, đèn hoặc quạt còn bật | `allOff` |
| Tự bật đèn | `rule_lighton_*` | `entered = 1` (phòng vừa từ trống sang có người), đèn đang tắt | `setLight {"on": true}` |
| Tự bật quạt | `rule_fanon_*` | `entered = 1`, quạt đang tắt | `setFan {"on": true}` |

Người dùng tắt đèn khi đang có người thì đèn không bị bật lại.

## Bước 4. Cảnh báo
**Profiles → room-node → Alarm rules**. Mỗi phòng có alarm riêng (cột Originator cho biết phòng nào):

| Alarm type | Create | Condition type | Clear | Mức |
|---|---|---|---|---|
| `ROOM_AI_EVENT` | `ai_alert` (Time series, Numeric) = 1 | Simple | `ai_alert` = 0 | Major |
| `ROOM_OVERFLOW` | `people` (Time series, Numeric) >= 2 | Duration 30 s | `people` < 2 | Warning |
| `CAMERA_2_OFFLINE` | `cam_online` (Time series, Numeric) = 0 **và** `phone_cam` (Attribute, Boolean) = true | Duration 30 s | `cam_online` = 1 | Warning |
| `ROOM_OFFLINE` | `active` (Attribute, Boolean) = false | Simple | `active` = true | Critical |

- `ROOM_AI_EVENT`: Gateway gửi `ai_alert = 1` kèm `ai_event` (OVERCROWDED, AFTER_HOURS, UNTRACKED_PRESENCE,
  ENERGY_WASTE, ANOMALY). Ở **Additional info** ghi `Sự kiện: ${ai_event}, điểm: ${anomaly_score}`.
- `CAMERA_2_OFFLINE`: Room2 báo `cam_online = 0` khi 10 s không nhận gói BLE. Điều kiện `phone_cam` (bước 5) để
  alarm chỉ áp cho Room2, không báo khi webcam Room1 mất tín hiệu.
- `ROOM_OFFLINE`: cần `inactivityTimeout` (bước 5).
- Clear condition để Simple cho cả 4 alarm.

**Notification center**:
1. **Recipients → +**: `Smart Room admins`, Platform users, Tenant administrators.
2. **Templates → +** (4 template, Type *Alarm*, kênh Web / Mobile app; Email nếu có mail server), ví dụ
   Subject `${alarmOriginatorName}: ${alarmType}`, Message `${alarmOriginatorName} - ${alarmType} (${action})`.
3. **Rules → +** (4 rule): Trigger *Alarm*, template tương ứng, First recipients `Smart Room admins`,
   Alarm types đúng 1 tên alarm, Notify on *Created* và *Cleared*.

## Bước 5. Chạy Gateway và kiểm tra 2 phòng
```powershell
cd gateway
py -3.13 -m room_gw --config config.json
```
- Log phải có `Đã kết nối broker local`, `Room1 online`, `Room2 online`, `Đã kết nối CoreIOT`.
- **Devices** tự xuất hiện `Room1`, `Room2` (profile `room-node`), tab **Latest telemetry** có `people`, `light`,
  `presence_src`, `cam_motion`...; Room2 có thêm `cam_online`, `cam_source = phone_ble`, `ble_rssi`.
- **Server attributes** (bắt buộc cho alarm):
  - Room1, Room2: `inactivityTimeout` = 120000 (Integer).
  - Room2: `phone_cam` = true (Boolean).
- Tuỳ chọn: **Shared attributes** từng phòng thêm `auto_off_s` (mặc định 600, từ 30 đến 7200 giây) và
  `auto_mode` (true/false). Gateway chuyển xuống mạch bằng lệnh `RoomAutoOff` và `RoomAuto`.

## Bước 6. Dashboard
**Dashboards → + → Import dashboard** → `smart_room_dashboard_2rooms.json`.

Nội dung: thẻ Room1, Room2 (số người, đèn, quạt, tự động, sự kiện AI), 6 nút RPC mỗi phòng, biểu đồ số người,
bảng cảnh báo. Dashboard tìm thiết bị theo tên `Room1`, `Room2`. Đổi tên thiết bị thì sinh lại:
```bash
python tools/make_dashboard.py --rooms <Tên1> <Tên2>
```

## Bước 7. OTA Room1 qua Gateway (chỉ làm khi muốn thử)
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
| Room1, Room2 | `people`, `vacant_s`, `light`, `fan`, `auto`, `auto_off_s`, `presence_src`, `ml`, `ml_presence`, `ml_off`, `entered`, `anomaly_score`, `ai_alert`, `ai_event`, `cam_online`, `cam_motion`, `cam_source`, `wifi_rssi`, `members`, `rssi_max`; Room2 thêm `ble_rssi` |
| Smart_Room_Gateway | `devices_online`, `outbox_size`, `uptime_s` |

| Thiết bị | RPC |
|---|---|
| Room1, Room2 | `setLight {"on"}`, `setFan {"on"}`, `setRelay {"ch","on"}`, `allOff`, `setAuto <bool>`, `getState`, `upgradeFirmware {"url","version"}` |
| Smart_Room_Gateway | `listDevices`, `syncAttributes` |
