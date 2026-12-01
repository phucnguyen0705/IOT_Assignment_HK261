// Script Transformation sau rule_overflow_filter.js -> "Change originator" (Related, Pair) -> "RPC Call Request".
// Lệnh bật đèn được gửi tới phòng kia, không phải phòng vừa gửi telemetry.
metadata.overflowFrom = metadata.deviceName;
return {
    msg: { method: "setLight", params: { on: true } },
    metadata: metadata,
    msgType: msgType
};
