// Chép vào tasmota/user_config_override.h của mã nguồn Tasmota rồi build:
//   tasmota32s3-room      Room1 (không BLE)
//   tasmota32s3-room-ble  Room2 (có BLE: nhận camera điện thoại – app phone_cam_ble – qua BLE advertising)
#ifndef _USER_CONFIG_OVERRIDE_H_
#define _USER_CONFIG_OVERRIDE_H_

#undef  FRIENDLY_NAME
#ifdef ROOM_BLE
  #define FRIENDLY_NAME "Room2 v1.0.0"   // đổi số phiên bản mỗi lần build để thử OTA
  #define USE_MI_ESP32                   // BLE bridge + module Berry BLE (BLE.adv_cb)
  #undef  USE_BLE_ESP32                  // không dùng cùng driver BLE cũ
#else
  #define FRIENDLY_NAME "Room1 v1.0.2"
#endif

#endif  // _USER_CONFIG_OVERRIDE_H_
