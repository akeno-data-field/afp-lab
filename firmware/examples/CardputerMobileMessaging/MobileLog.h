#pragma once
#include <AFPMobileMessaging.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

// Bounded, content-free event buffering. No SD IO in a radio callback.
namespace mobile_log {
enum class Stream : uint8_t { Events, Radio, Track, Peer };
inline const char* filename(Stream s) {
  static const char* names[]={"events.csv","radio.csv","track.csv","peer_track.csv"};
  return names[unsigned(s)];
}
inline const char* header(Stream s) {
  switch(s) {
    case Stream::Events: return "ms,event,local,view,page,armed,share,sim,delivery,tag,id,seq,ack,fragments,draft_bytes,pending_len,a,b,rtt_ms,view_name,page_name,delivery_name,utc_fix_s,utc_fix_age_s,wait_reason,wait_ms\n";
    case Stream::Radio: return "ms,event,src,dst,seq,kind,tag,bytes,rssi_dbm,snr_db,decision,error,reserved,airtime_us\n";
    case Stream::Track: case Stream::Peer:
      return "ms,source,valid,stale,age_s,utc_or_sim_s,lat_e7,lon_e7,alt_m,satellites\n";
  }
  return "";
}
struct Sink {
  virtual ~Sink() {}
  virtual bool append(Stream,const char*,size_t)=0;
};
class Queue {
 public:
  static constexpr size_t capacity=48, rowBytes=320;
  bool healthy() const {return good_;}
  size_t pending() const {return count_;}
  uint32_t lost() const {return lost_;}
  void fail() {good_=false;}
  bool push(Stream s,const char* fmt,...) {
    if(!good_||count_==capacity) {good_=false;++lost_;return false;}
    Row& row=rows_[(head_+count_)%capacity];
    va_list args;va_start(args,fmt);
    const int n=vsnprintf(row.data,sizeof(row.data),fmt,args);va_end(args);
    if(n<=0||size_t(n)>=sizeof(row.data)||row.data[n-1]!='\n') {good_=false;++lost_;return false;}
    row.s=s;row.len=uint16_t(n);++count_;return true;
  }
  // Called only outside TX and outside callbacks. Keep draining a full queue
  // after overflow, if storage still works, to preserve pre-fault evidence.
  bool drain(Sink& sink,bool transmitting) {
    if(transmitting||!count_||writeFailed_) return false;
    const Row& row=rows_[head_];
    if(!sink.append(row.s,row.data,row.len)) {good_=false;writeFailed_=true;return false;}
    head_=(head_+1)%capacity;--count_;return true;
  }
 private:
  struct Row {Stream s;uint16_t len;char data[rowBytes];};
  Row rows_[capacity];size_t head_=0,count_=0;bool good_=true,writeFailed_=false;
  uint32_t lost_=0;
};
inline void position(Queue& q,Stream stream,uint64_t now,const afp::mobilemsg::Position& p,
                     uint64_t age,bool satellitesValid=false,unsigned satellites=0) {
  char utc[16]="",lat[16]="",lon[16]="",alt[12]="",sat[12]="";
  if(p.valid) {
    if(p.timestampValid) snprintf(utc,sizeof utc,"%lu",(unsigned long)p.timestampSec);
    snprintf(lat,sizeof lat,"%ld",(long)p.latE7);
    snprintf(lon,sizeof lon,"%ld",(long)p.lonE7);
    if(p.altitudeValid) snprintf(alt,sizeof alt,"%d",int(p.altitudeM));
  }
  if(satellitesValid) snprintf(sat,sizeof sat,"%u",satellites);
  q.push(stream,"%llu,%s,%u,%u,%llu,%s,%s,%s,%s,%s\n",(unsigned long long)now,
    p.simulated?"SIM":"GPS",unsigned(p.valid),unsigned(p.valid&&age>=30),
    (unsigned long long)age,utc,lat,lon,alt,sat);
}
}
