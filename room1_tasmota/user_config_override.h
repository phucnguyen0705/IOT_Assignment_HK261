

#ifndef _USER_CONFIG_OVERRIDE_H_
#define _USER_CONFIG_OVERRIDE_H_

#undef  FRIENDLY_NAME
#ifdef ROOM_BLE
  #define FRIENDLY_NAME "Room2 v1.0.0"
  #define USE_MI_ESP32
  #undef  USE_BLE_ESP32
#else
  #define FRIENDLY_NAME "Room1 v1.0.3"
#endif

#endif
