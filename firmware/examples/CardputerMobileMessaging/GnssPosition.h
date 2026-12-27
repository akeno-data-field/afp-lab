#pragma once
#include <AFPMobileMessaging.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace mobile_gnss {
using namespace afp::mobilemsg;

// Real fix timestamps, never the survey UTC holdover clock. Only the
// checksum-verified RMC coordinate/date/time pair can renew a position.
// GGA supplies optional altitude for the same epoch and reports lost fix.
inline unsigned monthDays(unsigned y,unsigned m) {
  const unsigned days[]={0,31,28,31,30,31,30,31,31,30,31,30,31};
  return days[m]+(m==2&&y%4==0&& (y%100!=0||y%400==0));
}
inline bool digits(const char* p,size_t n) {
  if(strlen(p)<n) return false;
  for(size_t i=0;i<n;++i) if(p[i]<'0'||p[i]>'9') return false;
  return true;
}
inline unsigned two(const char* p) { return unsigned(p[0]-'0')*10+unsigned(p[1]-'0'); }
inline bool timeOfDay(const char* t,uint32_t& sec) {
  if(!digits(t,6)) return false;
  const unsigned h=two(t),m=two(t+2),s=two(t+4);
  if(h>23||m>59||s>59) return false; // no ambiguous leap-second encoding
  if(t[6]&&(t[6]!='.'||!t[7]||!digits(t+7,strlen(t+7)))) return false;
  sec=(h*60+m)*60+s; return true;
}
inline bool utcEpoch(const char* date,uint32_t tod,uint32_t& epoch) {
  if(strlen(date)!=6||!digits(date,6)||tod>=86400) return false;
  const unsigned y=2000+two(date+4),m=two(date+2),d=two(date);
  if(m<1||m>12||d<1||d>monthDays(y,m)) return false;
  uint64_t days=10957; // 1970-01-01 to 2000-01-01
  for(unsigned i=2000;i<y;++i) days+=365+(i%4==0);
  for(unsigned i=1;i<m;++i) days+=monthDays(y,i);
  const uint64_t v=(days+d-1)*86400+tod;
  if(v>UINT32_MAX) return false;
  epoch=uint32_t(v); return true;
}
inline bool utcDate(uint32_t epoch,unsigned& y,unsigned& m,unsigned& d) {
  uint32_t days=epoch/86400;
  if(days<10957) return false;
  days-=10957; y=2000; m=1;
  while(y<=2099&&days>=365U+(y%4==0)) {days-=365U+(y%4==0);++y;}
  if(y>2099) return false;
  while(days>=monthDays(y,m)) {days-=monthDays(y,m);++m;}
  d=days+1; return true;
}
inline void timeLabel(const Position& p,char* out,size_t n) {
  if(!p.valid||!p.timestampValid) {snprintf(out,n,"--");return;}
  if(p.simulated) {snprintf(out,n,"t=%lus",(unsigned long)p.timestampSec);return;}
  const unsigned s=p.timestampSec%86400;
  snprintf(out,n,"%02u:%02u:%02uZ",s/3600,s/60%60,s%60);
}
inline void dateLabel(const Position& p,char* out,size_t n) {
  unsigned y,m,d;
  if(p.simulated||!p.valid||!p.timestampValid||!utcDate(p.timestampSec,y,m,d)) snprintf(out,n,"--");
  else snprintf(out,n,"%04u-%02u-%02u",y,m,d);
}
inline const char* sourceLabel(const Position& p) {return p.simulated?"SIM":"GPS";}

// Source selection and disclosure permission are independent.
inline void switchSource(Session& session,bool& simulated,bool& sharing) {
  sharing=false;
  session.setPositionSharing(false);
  simulated=!simulated;
}

class GnssPositionProvider : public PositionProvider {
 public:
  Position sample(uint64_t now) const override {
    Position p=fix_;
    p.simulated=false;
    if(!p.valid) return p;
    if(now<fixAt_) {p=Position();p.simulated=false;return p;}
    const uint64_t age=(now-fixAt_)/1000;
    p.ageSec=uint16_t(age>65535?65535:age);
    return p;
  }
  uint32_t received() const {return received_;}
  bool satellites(uint64_t now,unsigned& count) const {
    if(!satValid_||now<satAt_||now-satAt_>3000) return false;
    count=satellites_;return true;
  }
  void resetInput() {length_=0;collecting_=false;}
  // Feed bytes from the UART; bounded sentence storage and no allocation.
  void feed(char c,uint64_t now) {
    if(c=='$') {length_=0;collecting_=true;}
    if(!collecting_) return;
    if(c=='\n') {line_[length_]=0;collecting_=false;parse(now);return;}
    if(c=='\r') return;
    if(c<32||c>126||length_+1>=sizeof(line_)) {collecting_=false;return;}
    line_[length_++]=c;
  }
 private:
  Position fix_;
  uint64_t fixAt_=0,ggaAt_=0;
  uint32_t lastEpoch_=0,ggaTod_=0,received_=0;
  bool collecting_=false,ggaValid_=false,satValid_=false;
  unsigned satellites_=0;uint64_t satAt_=0;
  size_t length_=0;
  char line_[128]={};
  int32_t ggaLat_=0,ggaLon_=0;
  int16_t ggaAlt_=0;
  static int hex(char c) {
    if(c>='0'&&c<='9') return c-'0';
    if(c>='A'&&c<='F') return c-'A'+10;
    if(c>='a'&&c<='f') return c-'a'+10;
    return -1;
  }
  static bool number(const char* p) {
    if(*p=='-'||*p=='+') ++p; // validate decimal syntax before strtod
    if(!*p) return false;
    const char* q=p;
    while(*q>='0'&&*q<='9') ++q;
    if(q==p) return false;
    if(*q=='.') {++q;if(!*q||!digits(q,strlen(q))) return false;}
    else if(*q) return false;
    return true; // conversion is done in decimal() with original sign
  }
  static bool decimal(const char* p,double& v) {
    if(!number(p)) return false;
    char* end=nullptr;v=strtod(p,&end);
    return *end==0&&isfinite(v);
  }
  static bool coordinate(const char* p,const char* h,bool lat,int32_t& out) {
    const unsigned width=lat?4:5;
    if(!digits(p,width)||(p[width]&&p[width]!='.')||strlen(h)!=1) return false;
    if(lat?(h[0]!='N'&&h[0]!='S'):(h[0]!='E'&&h[0]!='W')) return false;
    double v;
    if(!decimal(p,v)) return false;
    const double deg=floor(v/100),min=v-deg*100;
    if(min<0||min>=60||deg>(lat?90:180)||(deg==(lat?90:180)&&min!=0)) return false;
    out=int32_t(lround((deg+min/60)*1e7))*(h[0]=='S'||h[0]=='W'?-1:1);
    return true;
  }
  bool sameEpoch(uint64_t now) const {
    return ggaValid_&&fix_.valid&&ggaTod_==fix_.timestampSec%86400&&now>=ggaAt_&&now-ggaAt_<=2000&&
      now>=fixAt_&&now-fixAt_<=2000&&
      llabs(int64_t(ggaLat_)-fix_.latE7)<=100&&llabs(int64_t(ggaLon_)-fix_.lonE7)<=100;
  }
  void unavailable() {fix_=Position();fix_.simulated=false;ggaValid_=false;}
  void parse(uint64_t now) {
    if(length_<10) return;
    char* star=strchr(line_,'*');
    if(!star||strlen(star)!=3) return;
    const int h=hex(star[1]),l=hex(star[2]);
    if(h<0||l<0) return;
    uint8_t sum=0;for(const char* p=line_+1;p<star;++p) sum^=uint8_t(*p);
    if(sum!=uint8_t(h*16+l)) return;
    *star=0;
    char* fields[24]={line_+1};size_t n=1;
    for(char* p=line_+1;*p;++p) if(*p==',') {
      if(n==24) return;
      *p=0;fields[n++]=p+1;
    }
    if(strlen(fields[0])!=5) return;
    if(!((fields[0][0]=='G'&&strchr("PNABL",fields[0][1]))||
         (fields[0][0]=='B'&&fields[0][1]=='D'))) return;
    const char* type=fields[0]+2;
    if(!strcmp(type,"RMC")&&n>=10) {
      ++received_;
      if(!strcmp(fields[2],"V")) {unavailable();return;}
      uint32_t tod=0,epoch=0;int32_t lat=0,lon=0;
      if(strcmp(fields[2],"A")||!timeOfDay(fields[1],tod)||!utcEpoch(fields[9],tod,epoch)||
          !coordinate(fields[3],fields[4],true,lat)||!coordinate(fields[5],fields[6],false,lon)) return;
      // Repeated or backwards UTC cannot make an unchanged/frozen fix fresh.
      if(lastEpoch_&&epoch<=lastEpoch_) return;
      lastEpoch_=epoch; fixAt_=now;fix_=Position();fix_.simulated=false;
      fix_.valid=true;fix_.timestampValid=true;fix_.timestampSec=epoch;
      fix_.latE7=lat;fix_.lonE7=lon;
      if(sameEpoch(now)) {fix_.altitudeValid=true;fix_.altitudeM=ggaAlt_;}
    } else if(!strcmp(type,"GGA")&&n>=11) {
      ++received_;
      double quality,alt,sats;
      satValid_=decimal(fields[7],sats)&&sats>=0&&sats<=255&&floor(sats)==sats;
      if(satValid_) {satellites_=unsigned(sats);satAt_=now;}
      if(!decimal(fields[6],quality)||quality<0||quality>8||floor(quality)!=quality) return;
      if(quality==0) {unavailable();return;}
      ggaValid_=timeOfDay(fields[1],ggaTod_)&&coordinate(fields[2],fields[3],true,ggaLat_)&&
        coordinate(fields[4],fields[5],false,ggaLon_)&&decimal(fields[9],alt)&&
        !strcmp(fields[10],"M")&&alt>=INT16_MIN&&alt<=INT16_MAX;
      ggaAt_=now;
      if(ggaValid_) ggaAlt_=int16_t(lround(alt));
      if(sameEpoch(now)) {fix_.altitudeValid=true;fix_.altitudeM=ggaAlt_;}
    }
  }
};
}
