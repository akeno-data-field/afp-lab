#pragma once
#include <stdint.h>
#include <stddef.h>

// Independent experiment, not an AFP packet. Fixed length, explicit byte order.
namespace esp_survey {
constexpr size_t kSize = 20;
constexpr uint8_t kProbe = 1, kReply = 2, kNormal = 0, kLR = 1;
constexpr int8_t kUnknownRssi = 127;
struct Frame {
    uint8_t kind, mode;
    uint32_t session, seq, fixedBoot;
    int8_t uplink;
};
inline void put32(uint8_t* p, uint32_t v) {
    for (int i=0; i<4; ++i) p[i] = static_cast<uint8_t>(v >> (8*i));
}
inline uint32_t get32(const uint8_t* p) {
    uint32_t v=0; for (int i=0; i<4; ++i) v |= uint32_t(p[i]) << (8*i); return v;
}
inline void encode(const Frame& f, uint8_t* p) {
    p[0]='A'; p[1]='E'; p[2]=1; p[3]=f.kind; p[4]=f.mode;
    p[5]=static_cast<uint8_t>(f.uplink); p[6]=p[7]=0;
    put32(p+8,f.session); put32(p+12,f.seq); put32(p+16,f.fixedBoot);
}
inline bool decode(const uint8_t* p, size_t n, Frame& f) {
    if (n!=kSize || p[0]!='A' || p[1]!='E' || p[2]!=1 || p[6] || p[7] ||
        (p[3]!=kProbe && p[3]!=kReply) || p[4]>kLR) return false;
    f={p[3],p[4],get32(p+8),get32(p+12),get32(p+16),static_cast<int8_t>(p[5])};
    if (!f.session || !f.seq) return false;
    if (f.kind==kProbe) return !f.fixedBoot && f.uplink==kUnknownRssi;
    return f.fixedBoot && (f.uplink<=0 || f.uplink==kUnknownRssi);
}
inline bool matches(const Frame& f, const Frame& probe) {
    return f.kind==kReply && f.mode==probe.mode && f.session==probe.session && f.seq==probe.seq;
}
}
