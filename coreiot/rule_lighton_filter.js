// Script Filter "Có người vừa vào phòng?": chế độ tự động, phòng chuyển từ trống sang có người, đèn đang tắt.
// entered do Gateway tính (1 ở bản tin đầu tiên people > 0 sau khi people = 0). Chỉ bật đèn lúc người vào,
// nên người dùng chủ động tắt đèn khi đang có người thì RuleChain không bật lại.
if (msg.people == null || msg.light == null || msg.entered == null) {
    return false;
}
return msg.auto == 1 && msg.entered == 1 && msg.light == 0;
