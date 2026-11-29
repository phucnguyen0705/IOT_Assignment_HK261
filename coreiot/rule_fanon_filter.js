// Script Filter "Có người vừa vào phòng, quạt đang tắt?" – nhánh quạt, độc lập với nhánh đèn.
// entered do Gateway tính (1 ở bản tin đầu tiên people > 0 sau khi people = 0). Chỉ bật quạt lúc người vào,
// nên người dùng chủ động tắt quạt khi đang có người thì RuleChain không bật lại.
if (msg.people == null || msg.fan == null || msg.entered == null) {
    return false;
}
return msg.auto == 1 && msg.entered == 1 && msg.fan == 0;
