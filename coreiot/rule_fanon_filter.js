if (msg.people == null || msg.fan == null || msg.entered == null) {
    return false;
}
return msg.auto == 1 && msg.entered == 1 && msg.fan == 0;
