// Chép vào tasmota/user_config_override.h của mã nguồn Tasmota rồi build môi trường tasmota32s3-room.
// Smart Room: nhận biết người bằng TinyML + camera, không dùng BLE.
#ifndef _USER_CONFIG_OVERRIDE_H_
#define _USER_CONFIG_OVERRIDE_H_

#undef  FRIENDLY_NAME
#define FRIENDLY_NAME "Room1 v1.0.2"   // đổi số phiên bản mỗi lần build để thử OTA

#endif  // _USER_CONFIG_OVERRIDE_H_
