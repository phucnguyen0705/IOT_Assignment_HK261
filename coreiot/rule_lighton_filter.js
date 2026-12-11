if (msg.people == null || msg.light == null || msg.entered == null) {
    return false;
}
return msg.auto == 1 && msg.entered == 1 && msg.light == 0;
