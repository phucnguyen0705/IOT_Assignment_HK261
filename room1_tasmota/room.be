#- Smart room node – Tasmota (ESP32-S3 / YoloUNO)
   Điều khiển đèn/quạt (Relay1/Relay2), LED NeoPixel báo trạng thái, trang web /room, gửi tele/<topic>/ROOM cho Gateway,
   tự tắt thiết bị khi phòng trống nếu mất kết nối MQTT.
   Nhận biết người bằng TinyML trên mạch: Gateway gửi mức chuyển động camera (smartroom/<topic>/motion, 2 s/mẫu);
   mô hình PRESENCE trong tinyml_model.be quyết định có người / không có người. Không có dữ liệu camera -> coi là trống.
   Khi có người: people = số khuôn mặt Gateway đếm được (smartroom/<topic>/count), tối thiểu 1.
   TinyML OFF: khi phòng vừa trống và đèn/quạt còn bật, mỗi phút mô hình OFF dự đoán phòng có tiếp tục trống không;
   đủ chắc chắn thì tắt ngay, không chờ hết auto_off_s (RuleChain trên CoreIOT vẫn tắt khi đủ auto_off_s).
   Camera điện thoại qua BLE (Room2): app phone_cam_ble trên Android tự tính mức chuyển động + đếm người rồi phát
   BLE advertising; firmware có BLE (env tasmota32s3-room-ble) thì mạch nhận thẳng, không cần Gateway gửi motion/count.
   Dùng chung tệp này cho Room1 và Room2; số phòng lấy từ chữ số cuối của Topic (room2 -> 2).
   Chân (Room1 và Room2 giống nhau): đèn GPIO48 (Relay1), quạt = NeoPixel GPIO45 (Relay2 ảo GPIO5) –
   nếu GPIO45 bị gán làm relay thì room.be tự bỏ NeoPixel.
-#

import string
import json
import math
import mqtt
import webserver
import global
import gpio

var CFG = {
  "pub_period_s": 10,       # chu kỳ gửi tele/<topic>/ROOM
  "light": 0, "fan": 1,     # chỉ số relay Tasmota: Power1 = đèn, Power2 = quạt
  "rgb_pin": 45,            # GPIO của LED NeoPixel trên mạch YoloUNO (-1: không dùng). NeoPixel = quạt (Relay2): bật = xanh dương
  "fallback_after_s": 60,   # mất MQTT quá thời gian này thì node tự tắt thiết bị khi phòng trống
  "tinyml": true,           # dùng mô hình trong tinyml_model.be nếu có (lệnh RoomML 0|1)
  "motion_timeout_s": 10,   # không nhận mẫu chuyển động quá thời gian này -> coi là phòng trống
  "max_hold_s": 30,         # không có chuyển động mạnh (>= hi_motion) quá bấy nhiêu giây -> coi là trống, dù TinyML còn giữ
  "ml_min_vacant_s": 60,    # TinyML OFF chỉ xét khi phòng đã trống ít nhất bấy nhiêu giây
  "ble_cam": true           # nhận camera điện thoại qua BLE nếu firmware có BLE (lệnh RoomBle)
}

# Gói BLE của app phone_cam_ble (Manufacturer Specific Data, company ID 0xFFFF), sau company ID:
#   'S' 'R' | ver=1 | phòng | seq | motion×100 (uint16 LE) | số người | cờ (bit0 = camera chạy)
var BLE_MAGIC = bytes("535201")
var BLE_LEN = 12            # độ dài trường AD = 1 (type 0xFF) + 2 (company) + 9 (dữ liệu)

# Suy luận MLP n-h-1 (ReLU, sigmoid) – giống hệt predict() trong gateway/tools/train_tinyml.py
def tinyml_predict(m, x)
  var mean = m["mean"]
  var std = m["std"]
  var w1 = m["w1"]
  var b1 = m["b1"]
  var w2 = m["w2"]
  var n = size(x)
  var z = []
  for i : 0 .. n - 1 z.push((real(x[i]) - mean[i]) / std[i]) end
  var out = real(m["b2"])
  for j : 0 .. size(b1) - 1
    var h = real(b1[j])
    var row = w1[j]
    for i : 0 .. n - 1 h += row[i] * z[i] end
    if h > 0 out += w2[j] * h end
  end
  return 1.0 / (1.0 + math.exp(-out))
end

class Room
  var people, vacant_s, auto_mode, auto_off_s
  var mqtt_down_s, last_pub_ms, dirty, topic
  var led, led_color        # LED NeoPixel đóng vai quạt
  # TinyML
  var ml_enabled, mbuf, last_hi_ms, last_motion_ms, ml_p, ml_present, ml_off, ml_last_off
  var cam_count, cam_count_ms     # số khuôn mặt Gateway đếm được (smartroom/<topic>/count)
  var occ_min, cur_min_occ, min_start_ms, entries, prev_people
  # Camera điện thoại qua BLE
  var room_no, ble_ok, ble_buf, ble_cbp, ble_seq, ble_ms, ble_rssi, ble_motion, ble_pkts

  def init()
    self.people = 0
    self.vacant_s = 0
    self.auto_mode = true
    self.auto_off_s = 30
    self.mqtt_down_s = 0
    self.last_pub_ms = 0
    self.dirty = true
    self.ml_enabled = CFG["tinyml"]
    self.mbuf = []
    self.last_hi_ms = nil
    self.last_motion_ms = nil
    self.ml_p = nil
    self.ml_present = false
    self.ml_off = nil
    self.ml_last_off = nil
    self.occ_min = []
    self.cur_min_occ = false
    self.min_start_ms = tasmota.millis()
    self.entries = []
    self.prev_people = 0
    self.cam_count = 0
    self.cam_count_ms = nil
    self.topic = tasmota.cmd("Topic", true).find("Topic", "room")
    tasmota.add_cmd("RoomAuto", / cmd, idx, payload -> self.cmd_auto(payload))
    tasmota.add_cmd("RoomAutoOff", / cmd, idx, payload -> self.cmd_auto_off(payload))
    tasmota.add_cmd("RoomML", / cmd, idx, payload -> self.cmd_ml(payload))
    tasmota.add_cmd("RoomMotion", / cmd, idx, payload -> self.cmd_motion(payload))
    tasmota.add_cmd("RoomBle", / cmd, idx, payload -> self.cmd_ble(payload))
    mqtt.subscribe("smartroom/" + self.topic + "/motion", / topic, idx, data -> self.on_motion(data))
    mqtt.subscribe("smartroom/" + self.topic + "/count", / topic, idx, data -> self.on_count(data))
    tasmota.add_driver(self)
    self.led_color = -1
    for i : 0 .. 1        # GPIO45 bị gán làm relay: khi đó không điều khiển NeoPixel trên chân này
      if CFG["rgb_pin"] >= 0 && gpio.pin_used(gpio.REL1, i) && gpio.pin(gpio.REL1, i) == CFG["rgb_pin"]
        print(string.format("ROOM: GPIO%d là relay, bỏ LED NeoPixel", CFG["rgb_pin"]))
        CFG["rgb_pin"] = -1
      end
    end
    if CFG["rgb_pin"] >= 0
      self.led = Leds(1, CFG["rgb_pin"])
      tasmota.add_rule("Power1#State", / -> self.show_led())     # đổi màu ngay khi relay đổi trạng thái
      tasmota.add_rule("Power2#State", / -> self.show_led())
      self.show_led()
    end
    if self.model_pres() != nil || self.model_off() != nil
      print("ROOM: TinyML " + str(global.TINYML_VERSION) + " đã nạp")
    end
    self.ble_ok = false
    self.ble_pkts = 0
    tasmota.set_timer(8000, / -> self.ble_init())   # BLE (MI32) khởi động sau Berry: lúc boot import BLE chưa dùng được
  end

  def model_pres() return self.ml_enabled ? global.TINYML_PRES : nil end
  def model_off() return self.ml_enabled ? global.TINYML_OFF : nil end

  def show_led()
    if self.led == nil return end
    var color = self.power(CFG["fan"]) ? 0x003060 : 0      # NeoPixel tượng trưng cho quạt
    if color == self.led_color return end
    self.led_color = color
    self.led.set_pixel_color(0, color)
    self.led.show()
  end

  # ============================================================ TinyML PRESENCE
  # Đang có dữ liệu camera (mẫu mới trong motion_timeout_s) và có mô hình -> nhận biết người bằng TinyML
  def motion_active()
    return self.model_pres() != nil && self.last_motion_ms != nil &&
           tasmota.millis() - self.last_motion_ms <= CFG["motion_timeout_s"] * 1000
  end

  def on_motion(data)
    var m = self.model_pres()
    if m == nil return end
    var t = string.tr(str(data), " \r\n", "")
    if size(t) == 0 || size(t) > 12 return end
    for i : 0 .. size(t) - 1                             # chỉ nhận số không âm (bỏ chuỗi lỗi, số âm, nan, inf)
      if string.find("0123456789.", t[i]) < 0 return end
    end
    var v = real(t)
    if v > m["motion_cap"] v = real(m["motion_cap"]) end
    var now = tasmota.millis()
    self.last_motion_ms = now
    if v >= m["hi_motion"] self.last_hi_ms = now end
    self.mbuf.push(v)
    while size(self.mbuf) > m["window"] self.mbuf.remove(0) end
    self.ml_p = tinyml_predict(m, self.motion_features(now))
    var was = self.ml_present
    if self.ml_p >= m["threshold"] self.ml_present = true
    elif self.ml_p < m["off"] self.ml_present = false
    end
    if self.ml_present && (self.last_hi_ms == nil || now - self.last_hi_ms > CFG["max_hold_s"] * 1000)
      self.ml_present = false
    end
    if was != self.ml_present self.dirty = true end
    self.recount()
  end

  # m_last, mean_5, mean_15, max_15, frac_15, since_hi (phút) – cùng thứ tự với presence_features() khi huấn luyện
  def motion_features(now)
    var m = self.model_pres()
    var b = self.mbuf
    var n = size(b)
    var s15 = 0.0
    var mx = 0.0
    var hi = 0
    for v : b
      s15 += v
      if v > mx mx = v end
      if v >= m["hi_motion"] hi += 1 end
    end
    var s5 = 0.0
    var k = n < 5 ? n : 5
    for i : n - k .. n - 1 s5 += b[i] end
    var since = real(m["since_cap_s"])
    if self.last_hi_ms != nil
      since = (now - self.last_hi_ms) / 1000.0
      if since > m["since_cap_s"] since = real(m["since_cap_s"]) end
    end
    return [b[n - 1], s5 / k, s15 / n, mx, real(hi) / n, since / 60.0]
  end

  # Số khuôn mặt từ Gateway: chỉ dùng để biết CÓ BAO NHIÊU người; có hay không có người vẫn do TinyML quyết định
  def on_count(data)
    var v = int(str(data))
    if v < 0 || v > 99 return end
    self.cam_count = v
    self.cam_count_ms = tasmota.millis()
    self.recount()
  end

  def recount()
    var n = self.motion_active() && self.ml_present ? 1 : 0
    var fresh = self.cam_count_ms != nil && tasmota.millis() - self.cam_count_ms <= CFG["motion_timeout_s"] * 1000
    if n > 0 && fresh && self.cam_count > n n = self.cam_count end
    if n != self.people
      self.people = n
      self.dirty = true
    end
  end

  # ============================================================ camera điện thoại qua BLE
  def ble_init(tries)
    if tries == nil tries = 0 end
    var last = self.topic[size(self.topic) - 1]
    self.room_no = string.find("0123456789", last) >= 0 ? int(last) : 0
    self.ble_ok = false
    self.ble_pkts = 0
    if !CFG["ble_cam"] return end
    var has_ble = false
    try
      import BLE
      has_ble = true
      self.ble_buf = bytes(-80)                        # 9 byte đầu + tối đa 62 byte quảng bá
      if self.ble_cbp == nil self.ble_cbp = tasmota.gen_cb(/ svc, manu -> self.on_ble(manu)) end
      BLE.adv_cb(self.ble_cbp, self.ble_buf)
      self.ble_ok = true
      print(string.format("ROOM: chờ camera điện thoại qua BLE (phòng %d)", self.room_no))
    except .. as e, m
      if !has_ble
        print("ROOM: firmware không có BLE – camera nhận qua MQTT từ Gateway")
      elif tries < 12                                  # BLE (MI32) khởi động sau Berry vài giây: thử lại
        print("ROOM: BLE chưa sẵn sàng (" + str(m) + "), thử lại sau 5 s")
        tasmota.set_timer(5000, / -> self.ble_init(tries + 1))
      else
        print("ROOM: không bật được BLE: " + str(m))
      end
    end
  end

  # manu: vị trí byte đầu company ID trong ble_buf (0 = gói không có Manufacturer Data)
  def on_ble(manu)
    var b = self.ble_buf
    if manu < 11 || b[manu - 2] != BLE_LEN || b.get(manu, 2) != 0xFFFF return end
    if b[manu + 2 .. manu + 4] != BLE_MAGIC || b[manu + 5] != self.room_no return end
    var seq = b[manu + 6]
    if seq == self.ble_seq return end                  # Android phát lại cùng gói ~10 lần/giây
    self.ble_seq = seq
    self.ble_pkts += 1
    self.ble_ms = tasmota.millis()
    self.ble_rssi = b[7] > 127 ? b[7] - 256 : b[7]
    if (b[manu + 10] & 1) == 0 return end              # app đang chạy nhưng camera chưa mở
    self.ble_motion = b.get(manu + 7, 2) / 100.0
    self.on_motion(string.format("%.2f", self.ble_motion))
    self.on_count(str(b[manu + 9]))
    self.dirty = true
  end

  def ble_online()
    return self.ble_ms != nil && tasmota.millis() - self.ble_ms <= CFG["motion_timeout_s"] * 1000
  end

  def cmd_ble(payload)
    tasmota.resp_cmnd(json.dump({"RoomBle": self.ble_ok ? 1 : 0, "room": self.room_no, "online": self.ble_online() ? 1 : 0,
      "packets": self.ble_pkts, "rssi": self.ble_rssi, "motion": self.ble_motion}))
  end

  # ============================================================ TinyML OFF
  # Lịch sử theo phút: phút có người (occ_min, 60 phút), các lần phòng chuyển trống -> có người (entries, 30 phút)
  def track_minutes(now)
    if self.people > 0 && self.prev_people == 0 self.entries.push(now) end
    self.prev_people = self.people
    while size(self.entries) > 0 && now - self.entries[0] > 30 * 60000 self.entries.remove(0) end
    if self.people > 0 self.cur_min_occ = true end
    if now - self.min_start_ms >= 60000
      self.occ_min.push(self.cur_min_occ ? 1 : 0)
      while size(self.occ_min) > 60 self.occ_min.remove(0) end
      self.cur_min_occ = self.people > 0
      self.min_start_ms = now
      self.evaluate_off(now)
    end
  end

  # vacant_min, hour_sin, hour_cos, weekend, entries_30, occ_60 – cùng thứ tự với features_at() khi huấn luyện.
  # nil khi chưa có giờ thực (NTP). time_dump: weekday 0 = Chủ nhật … 6 = thứ Bảy.
  def off_features()
    var rtc = tasmota.rtc()
    var local = rtc != nil ? rtc.find("local", 0) : 0
    if local < 1700000000 return nil end
    var t = tasmota.time_dump(local)
    var hour = t["hour"] + t["min"] / 60.0
    var occ = 0.0
    for v : self.occ_min occ += v end
    if size(self.occ_min) > 0 occ = occ / size(self.occ_min) end
    var vac = self.vacant_s / 60.0
    if vac > 60 vac = 60.0 end
    return [vac, math.sin(2 * math.pi * hour / 24), math.cos(2 * math.pi * hour / 24),
            (t["weekday"] == 0 || t["weekday"] == 6) ? 1.0 : 0.0, real(size(self.entries)), occ]
  end

  def evaluate_off(now)
    var m = self.model_off()
    var before = self.ml_off
    self.ml_off = nil
    if m == nil || self.people > 0 || self.vacant_s < CFG["ml_min_vacant_s"] ||
       !(self.power(CFG["light"]) || self.power(CFG["fan"]))
      if before != nil self.dirty = true end
      return
    end
    var x = self.off_features()
    if x == nil return end
    self.ml_off = tinyml_predict(m, x)
    self.dirty = true
    if self.auto_mode && self.ml_off >= m["threshold"]
      self.set_power(CFG["light"], false)
      self.set_power(CFG["fan"], false)
      self.ml_last_off = now
      print(string.format("ROOM: TinyML tắt đèn/quạt (p=%.2f, trống %d s)", self.ml_off, self.vacant_s))
    end
  end

  # ============================================================ relay
  def power(idx)
    var p = tasmota.get_power()
    return idx < size(p) ? p[idx] : false
  end

  def set_power(idx, on)
    if self.power(idx) != on tasmota.set_power(idx, on) end
    self.dirty = true
  end

  # ============================================================ lệnh Tasmota (Gateway gửi cmnd/<topic>/RoomAuto, RoomAutoOff)
  def cmd_auto(payload)
    if payload != "" self.auto_mode = (payload == "1" || string.toupper(payload) == "ON") end
    self.dirty = true
    tasmota.resp_cmnd(json.dump({"RoomAuto": self.auto_mode ? 1 : 0}))
  end

  def cmd_auto_off(payload)
    var v = int(payload)
    if payload != "" && v >= 30 && v <= 7200 self.auto_off_s = v end
    self.dirty = true
    tasmota.resp_cmnd(json.dump({"RoomAutoOff": self.auto_off_s}))
  end

  def cmd_ml(payload)
    if payload != "" self.ml_enabled = (payload == "1" || string.toupper(payload) == "ON") end
    if !self.ml_enabled
      self.ml_p = nil
      self.ml_off = nil
      self.ml_present = false
      self.last_motion_ms = nil
      self.mbuf = []
    end
    self.recount()
    self.dirty = true
    tasmota.resp_cmnd(json.dump({"RoomML": self.ml_enabled ? 1 : 0, "model": str(global.TINYML_VERSION),
      "presence": global.TINYML_PRES != nil, "off": global.TINYML_OFF != nil}))
  end

  # Thử tay trong Console: RoomMotion 12.5 (giống một mẫu camera)
  def cmd_motion(payload)
    self.on_motion(payload)
    tasmota.resp_cmnd(json.dump({"RoomMotion": self.round2(self.ml_p), "people": self.people}))
  end

  # ============================================================ chu kỳ
  def every_second()
    var now = tasmota.millis()
    self.show_led()
    self.recount()
    self.vacant_s = self.people > 0 ? 0 : self.vacant_s + 1
    self.mqtt_down_s = mqtt.connected() ? 0 : self.mqtt_down_s + 1
    self.track_minutes(now)

    # Dự phòng: mất kết nối Gateway quá lâu -> node tự tắt đèn, quạt khi phòng trống đủ lâu
    if self.auto_mode && self.mqtt_down_s >= CFG["fallback_after_s"] && self.vacant_s >= self.auto_off_s
      if self.power(CFG["light"]) || self.power(CFG["fan"])
        self.set_power(CFG["light"], false)
        self.set_power(CFG["fan"], false)
        print("ROOM: fallback auto-off")
      end
    end

    if self.dirty || now - self.last_pub_ms >= CFG["pub_period_s"] * 1000
      self.publish()
    end
  end

  def round2(v) return v == nil ? nil : math.round(v * 100) / 100.0 end

  def snapshot()
    var raw = tasmota.read_sensors()
    var sensors = raw != nil ? json.load(raw) : nil
    var esp = isinstance(sensors, map) ? sensors.find("ESP32") : nil
    var chip = isinstance(esp, map) ? esp.find("Temperature") : nil
    var wifi = tasmota.wifi()
    var active = self.motion_active()
    var s = {
      "people": self.people, "vacant_s": self.vacant_s,
      "light": self.power(CFG["light"]) ? 1 : 0, "fan": self.power(CFG["fan"]) ? 1 : 0,
      "auto": self.auto_mode ? 1 : 0, "auto_off_s": self.auto_off_s,
      "chip_temp": chip, "wifi_rssi": wifi != nil ? wifi.find("rssi") : nil,
      "ml": (self.model_pres() != nil || self.model_off() != nil) ? 1 : 0,
      "presence_src": active ? "tinyml" : "none"
    }
    if active s["ml_presence"] = self.round2(self.ml_p) end
    if self.ml_off != nil s["ml_off"] = self.round2(self.ml_off) end
    if self.ble_ms != nil                              # chỉ phòng dùng camera BLE mới gửi các trường cam_*
      var on = self.ble_online()
      s["cam_online"] = on ? 1 : 0
      s["cam_source"] = on ? "phone_ble" : "offline"
      s["ble_rssi"] = self.ble_rssi
      if on && self.ble_motion != nil s["cam_motion"] = self.ble_motion end
    end
    return s
  end

  def publish()
    self.dirty = false
    self.last_pub_ms = tasmota.millis()
    if mqtt.connected()
      mqtt.publish("tele/" + self.topic + "/ROOM", json.dump(self.snapshot()))
    end
  end

  # ============================================================ web (T07)
  def web_add_main_button()
    webserver.content_send("<p><form action='/room' method='get'><button>Smart room</button></form></p>")
  end

  def web_add_handler()
    webserver.on("/room", / -> self.page_room(), webserver.HTTP_GET)
  end

  def page_room()
    if !webserver.check_privileged_access() return nil end
    if webserver.has_arg("light") self.set_power(CFG["light"], webserver.arg("light") == "1") end
    if webserver.has_arg("fan") self.set_power(CFG["fan"], webserver.arg("fan") == "1") end
    if webserver.has_arg("auto") self.auto_mode = webserver.arg("auto") == "1" self.dirty = true end
    var s = self.snapshot()
    webserver.content_start("Smart room")
    webserver.content_send_style()
    webserver.content_send("<meta http-equiv='refresh' content='5;url=/room'>")
    webserver.content_send(string.format("<h2 style='text-align:center'>%d người</h2><p style='text-align:center'>Trống %d s · tự tắt sau %d s</p>",
      s["people"], s["vacant_s"], s["auto_off_s"]))
    if s.contains("ml_presence")
      webserver.content_send(string.format("<p style='text-align:center'>TinyML: xác suất có người %d%%</p>", int(s["ml_presence"] * 100)))
    end
    if s.contains("ml_off")
      webserver.content_send(string.format("<p style='text-align:center'>TinyML: nên tắt đèn %d%%</p>", int(s["ml_off"] * 100)))
    end
    if !s.contains("ml_presence") webserver.content_send("<p style='text-align:center'>Chưa có dữ liệu camera</p>") end
    if s.contains("cam_source")
      webserver.content_send(string.format("<p style='text-align:center'>Camera điện thoại (BLE): %s, RSSI %s dBm</p>",
        s["cam_online"] ? "đang nhận" : "mất tín hiệu", str(s["ble_rssi"])))
    end
    webserver.content_send("<p></p>")
    for item : [["light", "Đèn", s["light"]], ["fan", "Quạt", s["fan"]], ["auto", "Tự động", s["auto"]]]
      webserver.content_send(string.format("<form action='/room' method='get'><button name='%s' value='%d' style='background:%s'>%s: %s</button></form><p></p>",
        item[0], 1 - item[2], item[2] ? "#038192" : "#888", item[1], item[2] ? "BẬT" : "TẮT"))
    end
    webserver.content_button(webserver.BUTTON_MAIN)
    webserver.content_stop()
  end

  def web_sensor()
    tasmota.web_send(string.format("{s}Số người{m}%d{e}{s}Phòng trống{m}%d s{e}", self.people, self.vacant_s))
  end
end

room = Room()
