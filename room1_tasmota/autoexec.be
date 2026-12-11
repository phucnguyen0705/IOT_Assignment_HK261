try
  load("tinyml_model.be")
except .. as e, m
  print("ROOM: không nạp được tinyml_model.be (" + str(e) + ") – chạy không có TinyML")
end
load("room.be")
