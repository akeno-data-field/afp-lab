#pragma once
#include <stdint.h>
#include <stddef.h>
namespace afp { namespace multi {
enum class Mode : uint8_t { LoRa=0, Normal=1, LR=2 };
inline const char* name(Mode m) { return m==Mode::LoRa?"lora":m==Mode::Normal?"esp_now":"esp_now_lr"; }
inline const char* label(Mode m) { return m==Mode::LoRa?"LoRa":m==Mode::Normal?"NOW":"LR"; }
inline uint8_t index(Mode m) { return static_cast<uint8_t>(m); }
// Pure scheduling state: only one exchange may be started, rotation occurs on completion.
class Cycle {
 public:
  void start(uint8_t selection, uint8_t compareMask=7) { mask_=selection==3?uint8_t(compareMask&7):selection<3?uint8_t(1u<<selection):0; current_=0; id_=1; used_=false; while(current_<3 && !(mask_&(1u<<current_))) ++current_; }
  // End an incomplete comparison cycle when selection changes. Do not skip an
  // empty cycle or reuse an ID containing observations from another selection.
  void change(uint8_t selection,uint8_t compareMask=7) {
    const uint32_t next=id_+(used_?1:0);
    start(selection,compareMask);id_=next;
  }
  bool includes(unsigned i) const { return i<3 && (mask_&(1u<<i)); }
  unsigned current() const { return current_; }
  uint32_t id() const { return id_; }
  void advance() { if(current_>=3)return; used_=true; unsigned i=current_+1; while(i<3&&!includes(i))++i; if(i==3){++id_;used_=false;i=0;while(i<3&&!includes(i))++i;} current_=i; }
 private:
  uint8_t mask_=0; unsigned current_=3; uint32_t id_=0; bool used_=false;
};
// The 3-byte envelope identifies the requested mode, not observed RF PHY.
static constexpr size_t kEnvelopeBytes=3;
inline bool header(uint8_t* p, Mode m) { if(!p || (m!=Mode::Normal && m!=Mode::LR))return false; p[0]=0xA7;p[1]=1;p[2]=index(m);return true; }
inline bool parseHeader(const uint8_t* p,size_t n,Mode& m) { if(!p||n<3||p[0]!=0xA7||p[1]!=1||(p[2]!=1&&p[2]!=2))return false; m=static_cast<Mode>(p[2]);return true; }
} }
