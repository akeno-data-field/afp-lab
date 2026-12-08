#pragma once
#include <stdint.h>
namespace afp { namespace multi {
// Evidence is checksum-valid RMC/GGA, not a position fix, module identity,
// or mere UART activity. Count is monotonic modulo 2^32; no GPS commands sent.
class GnssAuto {
 public:
  static constexpr uint64_t kListenMs=5000;
  void begin(uint32_t policy,uint64_t now,uint32_t count){
    automatic_=policy==0;baud_=policy==9600?9600:115200;
    lastCount_=count;lastEvidence_=now;since_=now;seen_=false;
  }
  uint32_t baud() const{return baud_;}
  bool present(uint64_t now) const{return seen_&&now>=lastEvidence_&&now-lastEvidence_<kListenMs;}
  // Call after polling NMEA. True means the host should reopen its UART.
  bool update(uint64_t now,uint32_t count){
    if(count!=lastCount_){lastCount_=count;seen_=true;lastEvidence_=now;return false;}
    if(!automatic_||present(now)||now<since_||now-since_<kListenMs)return false;
    baud_=baud_==115200?9600:115200;since_=now;seen_=false;return true;
  }
 private:
  uint32_t baud_=115200,lastCount_=0;
  uint64_t lastEvidence_=0,since_=0;
  bool automatic_=true,seen_=false;
};
} }
