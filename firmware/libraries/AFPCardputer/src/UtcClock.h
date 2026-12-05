#pragma once
#include <stdint.h>
#include <stdio.h>
#include <string.h>
namespace afp { namespace mobile {
// UTC within 2000-2099; no system clock or timezone dependence.
class UtcClock {
 public:
  UtcClock() : known_(false), anchorMs_(0), epochMs_(0) {}
  bool sync(const char* utc, uint64_t now, bool trustedFix = false) {
    if (!utc || strlen(utc) != 24 || utc[4]!='-' || utc[7]!='-' ||
        utc[10]!='T' || utc[13]!=':' || utc[16]!=':' || utc[19]!='.' || utc[23]!='Z') return false;
    for (unsigned i=0;i<24;++i) if (i!=4 && i!=7 && i!=10 && i!=13 && i!=16 && i!=19 && i!=23 &&
        (utc[i]<'0' || utc[i]>'9')) return false;
    unsigned year=100U*two(utc)+two(utc+2), month=two(utc+5), day=two(utc+8);
    unsigned hour=two(utc+11), minute=two(utc+14), second=two(utc+17);
    unsigned ms=100U*(utc[20]-'0')+two(utc+21);
    if (year<2000 || year>2099 || month<1 || month>12 || day<1 || day>monthDays(year,month) ||
        hour>23 || minute>59 || second>59) return false;
    uint64_t days=0;
    for (unsigned y=2000;y<year;++y) days+=365+(y%4==0);
    for (unsigned m=1;m<month;++m) days+=monthDays(year,m);
    days+=day-1;
    uint64_t value=(((days*24+hour)*60+minute)*60+second)*1000+ms;
    // A repeated frozen RMC time is not a fresh anchor. Avoid backwards steps.
    if (known_ && now<anchorMs_) return false;
    if (known_ && value==epochMs_) return false;
    // Only a valid location/time pair can correct a major time discontinuity.
    // UTC may step on resynchronization; elapsed_ms stays monotonic.
    if (known_) {
      const uint64_t estimate=epochMs_+(now-anchorMs_);
      const uint64_t error=value>estimate?value-estimate:estimate-value;
      if ((!trustedFix && (error>10000 || value<epochMs_)) ||
          (trustedFix && value<epochMs_ && error<=10000)) return false;
    }
    known_=true; anchorMs_=now; epochMs_=value; return true;
  }
  bool read(uint64_t now, char* out, size_t capacity, uint32_t& age) const {
    age=UINT32_MAX; if (!out || !capacity) return false; out[0]=0;
    if (!known_ || now<anchorMs_) return false;
    const uint64_t delta=now-anchorMs_;
    // Holdover is limited to 24 h per anchor; no invented dates after resets.
    if (delta>86400000ULL) return false;
    uint64_t value=epochMs_+delta;
    unsigned ms=value%1000; value/=1000;
    unsigned sec=value%60; value/=60; unsigned min=value%60; value/=60;
    unsigned hour=value%24; uint64_t days=value/24; unsigned year=2000, month=1;
    while (year<=2099 && days>=365U+(year%4==0)) {days-=365U+(year%4==0); ++year;}
    if (year>2099) return false;
    while (days>=monthDays(year,month)) {days-=monthDays(year,month); ++month;}
    int n=snprintf(out,capacity,"%04u-%02u-%02uT%02u:%02u:%02u.%03uZ",year,month,
                   static_cast<unsigned>(days+1),hour,min,sec,ms);
    if (n<0 || static_cast<size_t>(n)>=capacity) {out[0]=0;return false;}
    age=static_cast<uint32_t>(delta); return true;
  }
 private:
  bool known_; uint64_t anchorMs_, epochMs_;
  static unsigned two(const char* p) {return 10U*(p[0]-'0')+p[1]-'0';}
  static unsigned monthDays(unsigned y,unsigned m) {
    static const unsigned days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
    return days[m]+(m==2 && y%4==0);
  }
};
}} // namespace afp::mobile
