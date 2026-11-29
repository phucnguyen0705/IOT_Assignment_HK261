// RuleChain "Smart Room" – Script Filter "Phòng trống quá lâu?" (TBEL hoặc JS).
// msg là telemetry ROOM của thiết bị con (people, vacant_s, light, fan, auto, auto_off_s).
// True khi chế độ tự động bật, phòng trống >= auto_off_s và đèn hoặc quạt còn bật.
if (msg.people == null || msg.vacant_s == null) {
    return false;
}
return msg.auto == 1 && msg.people == 0 && msg.vacant_s >= msg.auto_off_s && (msg.light == 1 || msg.fan == 1);
