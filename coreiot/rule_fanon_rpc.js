// Script Transformation sau rule_fanon_filter.js -> node "RPC Call Request".
// Người vừa vào phòng (chế độ tự động) thì bật cả quạt. NeoPixel trên mạch: đèn + quạt = trắng.
return {
    msg: { method: "setFan", params: { on: true } },
    metadata: metadata,
    msgType: msgType
};
