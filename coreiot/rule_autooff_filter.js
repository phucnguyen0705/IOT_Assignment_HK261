if (msg.people == null || msg.vacant_s == null) {
    return false;
}
return msg.auto == 1 && msg.people == 0 && msg.vacant_s >= msg.auto_off_s && (msg.light == 1 || msg.fan == 1);
