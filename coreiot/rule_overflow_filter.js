// RuleChain "Smart Room" – Script Filter "Phòng này đông, bật phòng kia?" (luật liên phòng, cần 2 mạch).
// msg là telemetry ROOM của Room1 hoặc Room2. True khi phòng gửi bản tin đang ở chế độ tự động và có từ
// OVERFLOW_PEOPLE người trở lên. Nhánh sau sẽ đổi originator sang phòng kia (quan hệ "Pair") và bật đèn ở đó.
var OVERFLOW_PEOPLE = 2;   // demo: 2 người; thực tế đặt bằng sức chứa của phòng
if (msg.people == null) {
    return false;
}
return msg.auto == 1 && msg.people >= OVERFLOW_PEOPLE;
