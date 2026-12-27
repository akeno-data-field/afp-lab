#include "AFPMobileMessaging.h"
#include <string.h>
#include <math.h>
#include <stdio.h>

namespace afp { namespace mobilemsg {
namespace {
const char* const presets[kPresetCount] = {
  "了解しました", "今向かっています", "ここで待っています",
  "無事です", "休憩します", "帰ります"
};
void put32(uint8_t* p, uint32_t v) { for (size_t i=0;i<4;++i) p[i]=uint8_t(v>>(8*i)); }
uint32_t get32(const uint8_t* p) { return uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24); }
void put16(uint8_t* p, uint16_t v) { p[0]=uint8_t(v); p[1]=uint8_t(v>>8); }
uint16_t get16(const uint8_t* p) { return uint16_t(p[0])|(uint16_t(p[1])<<8); }
int32_t signed32(uint32_t n) { return n<=INT32_MAX ? int32_t(n) : int32_t(int64_t(n)-4294967296LL); }
int16_t signed16(uint16_t n) { return n<=INT16_MAX ? int16_t(n) : int16_t(int32_t(n)-65536); }
bool bounds(const Position& p) { return p.latE7>=-900000000 && p.latE7<=900000000 && p.lonE7>=-1800000000 && p.lonE7<=1800000000; }
uint64_t elapsed(uint64_t now, uint64_t from) { return now>=from ? now-from : 0; }
NodeConfig configFor(uint16_t local,uint32_t seed) {
  NodeConfig c; c.address=local; c.initialSequence=seed; c.ackDelayMs=100;
  c.queueLifetimeMs=15000; c.ackTimeoutMs=20000; return c;
}
}
const char* presetText(size_t i) { return i<kPresetCount ? presets[i] : nullptr; }
size_t utf8Span(const char* s) {
  const uint8_t c=uint8_t(*s);
  if (!c) return 0;
  return c<0x80 ? 1 : c<0xE0 ? 2 : c<0xF0 ? 3 : 4;
}
bool validText(const char* s,size_t n) {
  if (!s || !n || n>kTextBytes) return false;
  for (size_t i=0;i<n;) {
    uint8_t c=uint8_t(s[i]);
    if (c>=0x20 && c<=0x7E) { ++i; continue; }
    // Permit Japanese BMP, including kana and kanji; no control characters,
    // overlong sequences, surrogates or unsupported 4-byte code points.
    if (c<0xC2 || c>=0xF0) return false;
    size_t k=c<0xE0?2:3;
    if (i+k>n) return false;
    uint32_t cp=c&(k==2?0x1F:0x0F);
    for (size_t j=1;j<k;++j) {
      uint8_t v=uint8_t(s[i+j]); if ((v&0xC0)!=0x80) return false;
      cp=(cp<<6)|(v&0x3F);
    }
    if ((k==2 && cp<0x80)||(k==3 && cp<0x800)||
        (cp>=0xD800 && cp<=0xDFFF)||cp<0xA0||cp==0xFFFE||cp==0xFFFF) return false;
    // Supported design repertoire: Japanese punctuation, kana, CJK and
    // full-width forms. Avoid arbitrary invisible/unsupported glyphs.
    if (!((cp>=0x3000 && cp<=0x30FF)||(cp>=0x3400 && cp<=0x9FFF)||
          (cp>=0xFF01 && cp<=0xFFEF))) return false;
    i+=k;
  }
  return true;
}
const char* scenarioName(Scenario s) {
  switch(s) { case Scenario::Static:return "STATIC"; case Scenario::Moving:return "MOVE";
    case Scenario::NoFix:return "NO FIX"; case Scenario::Frozen:return "FREEZE"; }
  return "?";
}
Position SimPositionProvider::normal(uint64_t now) const {
  Position p; p.valid=true; p.altitudeValid=true; p.timestampValid=true;
  // Synthetic coordinates; not a measurement or a user's location.
  p.latE7=350000000+(node_==102?10000:0);
  p.lonE7=1380000000+(node_==102?20000:0);
  p.altitudeM=node_==102?520:500;
  if (scenario_==Scenario::Moving) {
    const int32_t step=int32_t((elapsed(now,changedMs_)/1000)%61);
    p.latE7+=step*(node_==102?170:90);
    p.lonE7+=step*(node_==102?-110:130);
    p.altitudeM+=int16_t(step/5);
  }
  p.timestampSec=uint32_t(now/1000);
  return p;
}
void SimPositionProvider::setScenario(Scenario s,uint64_t now) {
  if (s==scenario_) return;
  if (s==Scenario::Frozen) { frozen_=sample(now); if (!frozen_.valid) frozen_=normal(now); }
  changedMs_=now; scenario_=s;
}
Position SimPositionProvider::sample(uint64_t now) const {
  if (scenario_==Scenario::NoFix) return Position();
  if (scenario_==Scenario::Frozen) {
    Position p=frozen_;
    const uint64_t age=uint64_t(p.ageSec)+elapsed(now,changedMs_)/1000;
    p.ageSec=uint16_t(age>65535?65535:age);
    return p;
  }
  return normal(now);
}
uint64_t ReceivedPosition::ageMs(uint64_t now) const {
  const uint64_t e=elapsed(now,arrivalMs), a=uint64_t(fix.ageSec)*1000;
  return e>UINT64_MAX-a?UINT64_MAX:e+a;
}
FixState ReceivedPosition::state(uint64_t now) const {
  if (!received||!fix.valid) return FixState::Unavailable;
  return ageMs(now)>=kStaleMs?FixState::Stale:FixState::Fresh;
}
FixState fixState(const Position& p) {
  if (!p.valid) return FixState::Unavailable;
  return uint64_t(p.ageSec)*1000>=kStaleMs?FixState::Stale:FixState::Fresh;
}
Relative relativePosition(const Position& own,const Position& peer) {
  Relative r;
  if (!own.valid||!peer.valid||!bounds(own)||!bounds(peer)||own.simulated!=peer.simulated) return r;
  constexpr double rad=3.14159265358979323846/180.0;
  const double a=own.latE7*1e-7*rad,b=peer.latE7*1e-7*rad;
  const double dl=(double(peer.lonE7)-own.lonE7)*1e-7*rad;
  const double dp=b-a;
  double h=sin(dp/2)*sin(dp/2)+cos(a)*cos(b)*sin(dl/2)*sin(dl/2);
  if (h<0) h=0;
  if (h>1) h=1;
  r.distanceM=6371008.8*2*asin(sqrt(h));
  const double y=sin(dl)*cos(b),x=cos(a)*sin(b)-sin(a)*cos(b)*cos(dl);
  r.bearingValid=r.distanceM>0.01 && fabs(x)+fabs(y)>1e-12;
  if (r.bearingValid) r.bearingDeg=fmod(atan2(y,x)/rad+360.0,360.0);
  r.valid=true; r.altitudeValid=own.altitudeValid&&peer.altitudeValid;
  if (r.altitudeValid) r.altitudeDiffM=int32_t(peer.altitudeM)-own.altitudeM;
  return r;
}
bool encodePosition(const Position& p,uint8_t* out,size_t& n) {
  n=0;
  if (!out || (p.valid && !bounds(p))) return false;
  memset(out,0,18);
  out[0]=kPositionTag;
  out[1]=uint8_t((p.valid?1:0)|(p.simulated?2:0)|(p.valid&&p.altitudeValid?4:0)|(p.valid&&p.timestampValid?8:0));
  if (p.valid) {
    put32(out+2,uint32_t(p.latE7)); put32(out+6,uint32_t(p.lonE7));
    if (p.altitudeValid) put16(out+10,uint16_t(p.altitudeM));
    if (p.timestampValid) put32(out+12,p.timestampSec);
    put16(out+16,p.ageSec);
  }
  n=18; return true;
}
bool decodePosition(const uint8_t* b,size_t n,Position& p) {
  if (!b||n!=18||b[0]!=kPositionTag||(b[1]&0xF0)) return false;
  Position q; q.valid=b[1]&1; q.simulated=b[1]&2; q.altitudeValid=b[1]&4; q.timestampValid=b[1]&8;
  q.latE7=signed32(get32(b+2)); q.lonE7=signed32(get32(b+6));
  q.altitudeM=signed16(get16(b+10)); q.timestampSec=get32(b+12); q.ageSec=get16(b+16);
  if (!bounds(q)||(!q.altitudeValid&&q.altitudeM)||(!q.timestampValid&&q.timestampSec)||
      (!q.valid&&(q.altitudeValid||q.timestampValid||q.latE7||q.lonE7||q.ageSec))) return false;
  p=q; return true;
}
const char* deliveryName(Delivery d) {
  switch(d) { case Delivery::Idle:return "IDLE";case Delivery::Queued:return "QUEUED";
    case Delivery::Submitted:return "SENDING";case Delivery::TxDone:return "WAIT ACK";
    case Delivery::Delivered:return "DELIVERED";case Delivery::Unconfirmed:return "UNCONFIRMED";
    case Delivery::Rejected:return "REJECTED"; }
  return "?";
}
Session::Session(Radio& radio,uint16_t local,uint16_t peer,uint32_t seed)
 : radio_(radio),local_(local),peer_(peer),node_(radio,configFor(local,seed)) { node_.setListener(this); }
bool Session::active() const { return state_==Delivery::Queued||state_==Delivery::Submitted||state_==Delivery::TxDone; }
bool Session::begin(uint8_t type,uint8_t count,uint64_t now) {
  if (active()||local_==peer_||local_==kBroadcast||peer_==kBroadcast||radio_.maxFrameBytes()<kHeaderBytes+kAppPayloadBytes) return false;
  state_=Delivery::Queued; type_=type; total_=count; acked_=0; id_=node_.nextSequence(); seq_=id_;
  advance_=false; anySubmitted_=false; startedAt_=now; stats_.rttValid=false;
  return true;
}
bool Session::sendPosition(const Position& p,uint64_t now) {
  uint8_t payload[18]; size_t n=0;
  if (!sharing_||!encodePosition(p,payload,n)||!begin(kPositionTag,1,now)) return false;
  memcpy(outPayload_,payload,n); outSize_=n;
  return queueNext(now);
}
bool Session::sendPreset(size_t index,uint64_t now) {
  const char* s=presetText(index);
  if (!s) return false;
  if(type_==kPositionTag) cancelOutgoing();
  if(!begin(kPresetTag,1,now)) return false;
  outPayload_[0]=kPresetTag; outPayload_[1]=uint8_t(index); outSize_=2;
  pushMessage(false,id_,s,Delivery::Queued,kPresetTag,uint8_t(index));
  return queueNext(now);
}
bool Session::sendText(const char* text,uint64_t now) {
  if (!text) return false;
  size_t n=0; while (n<=kTextBytes&&text[n]) ++n;
  if (!validText(text,n)) return false;
  if(type_==kPositionTag) cancelOutgoing();
  if (!begin(kTextTag,uint8_t((n+kChunkBytes-1)/kChunkBytes),now)) return false;
  memcpy(outgoing_,text,n+1); textLen_=n;
  pushMessage(false,id_,text,Delivery::Queued,kTextTag);
  return queueNext(now);
}
bool Session::retryMessage(size_t offset,uint64_t now) {
  const Message* selected=message(offset);
  if(!selected||selected->incoming||(selected->delivery!=Delivery::Rejected&&selected->delivery!=Delivery::Unconfirmed)||messageActive()) return false;
  const Message saved=*selected;
  if(saved.tag!=kPresetTag&&saved.tag!=kTextTag) return false;
  if(type_==kPositionTag) cancelOutgoing();
  const size_t n=strlen(saved.text);
  if(!begin(saved.tag,saved.tag==kPresetTag?1:uint8_t((n+kChunkBytes-1)/kChunkBytes),now)) return false;
  id_=saved.id;
  if(saved.tag==kPresetTag) {outPayload_[0]=kPresetTag;outPayload_[1]=saved.preset;put32(outPayload_+2,id_);outSize_=6;}
  else {memcpy(outgoing_,saved.text,n+1);textLen_=n;}
  updateMessageState();
  return queueNext(now);
}
bool Session::remember(uint32_t id,uint8_t tag) {
  for(size_t i=0;i<64;++i) if(receivedTags_[i]==tag&&receivedIds_[i]==id) return false;
  receivedIds_[receivedNext_]=id;receivedTags_[receivedNext_]=tag;receivedNext_=(receivedNext_+1)%64;return true;
}
bool Session::queueNext(uint64_t now) {
  if (type_==kTextTag) {
    const size_t pos=size_t(acked_)*kChunkBytes;
    const size_t n=textLen_-pos<kChunkBytes?textLen_-pos:kChunkBytes;
    outPayload_[0]=kTextTag; put32(outPayload_+1,id_);
    outPayload_[5]=uint8_t((total_<<4)|acked_);
    memcpy(outPayload_+6,outgoing_+pos,n); outSize_=6+n;
  }
  seq_=node_.nextSequence(); queuedAt_=now; state_=Delivery::Queued; advance_=false;
  if (!node_.sendData(peer_,outPayload_,outSize_,now,seq_)) {
    finish(anySubmitted_?Delivery::Unconfirmed:Delivery::Rejected); return false;
  }
  updateMessageState();return true;
}
void Session::update(uint64_t now) {
  if (partialActive_&&elapsed(now,partialAt_)>=kAssemblyTimeoutMs) partialActive_=false;
  if (advance_&&active()) queueNext(now);
  node_.update(now);
}
void Session::finish(Delivery d) {
  if (!active()) return;
  state_=d; advance_=false;
  if (d==Delivery::Delivered) ++stats_.delivered;
  else if (d==Delivery::Rejected) ++stats_.rejected;
  else ++stats_.unconfirmed;
  if(type_!=kPositionTag){if(d==Delivery::Delivered)++stats_.messagesDelivered;else ++stats_.messagesFailed;}
  updateMessageState();
}
void Session::updateMessageState(){
  if(type_==kPositionTag)return;
  for(size_t i=0;i<historyCount_;++i){
    auto& m=history_[(historyNext_+kHistory-1-i)%kHistory];
    if(!m.incoming&&m.id==id_){m.delivery=state_;m.acknowledged=acked_;m.fragments=total_;break;}
  }
}
void Session::cancelOutgoing() {
  if (active()) { node_.cancelQueuedData(peer_,seq_); finish(anySubmitted_?Delivery::Unconfirmed:Delivery::Rejected); }
}
void Session::setPositionSharing(bool enabled) {
  sharing_=enabled;
  if (!enabled && type_==kPositionTag) cancelOutgoing();
}
void Session::disarm() {
  cancelOutgoing();
  partialActive_=false;
  // Pending ACKs are rejected by the disarmed radio; canArm blocks rearming
  // until its FIFO drains or expires.
}
void Session::pushMessage(bool in,uint32_t id,const char* text,Delivery status,uint8_t tag,uint8_t preset) {
  auto& m=history_[historyNext_]; m.incoming=in; m.id=id; m.delivery=status;m.tag=tag;m.preset=preset;m.acknowledged=0;m.fragments=0;
  strncpy(m.text,text,kTextBytes); m.text[kTextBytes]=0;
  historyNext_=(historyNext_+1)%kHistory; if (historyCount_<kHistory) ++historyCount_;
}
const Message* Session::message(size_t offset) const {
  return offset<historyCount_?&history_[(historyNext_+kHistory-1-offset)%kHistory]:nullptr;
}
bool Session::validData(const Packet& p,uint64_t now) const {
  const auto* b=p.payload; const size_t n=p.payloadLength;
  if (!n||n>kAppPayloadBytes) return false;
  if (b[0]==kPositionTag) { Position pos; return decodePosition(b,n,pos); }
  if (b[0]==kPresetTag) return (n==2||n==6)&&presetText(b[1]);
  if (b[0]!=kTextTag||n<7) return false;
  const uint32_t id=get32(b+1); const uint8_t count=b[5]>>4,index=b[5]&15;
  const size_t k=n-6;
  if (!count||count>(kTextBytes+kChunkBytes-1)/kChunkBytes||index>=count||
      k>kChunkBytes||
      (index+1<count&&k!=kChunkBytes)||size_t(index)*kChunkBytes+k>kTextBytes) return false;
  if (index && (!partialActive_||elapsed(now,partialAt_)>=kAssemblyTimeoutMs||
                partialId_!=id||partialTotal_!=count||partialNext_!=index||p.seq!=partialSeq_+1)) return false;
  if (index+1==count) {
    char joined[kTextBytes+1]={}; const size_t offset=size_t(index)*kChunkBytes;
    if (offset) memcpy(joined,partial_,offset);
    memcpy(joined+offset,b+6,k);
    return validText(joined,offset+k);
  }
  return true;
}
void Session::receive(const uint8_t* b,size_t n,bool metrics,float rssi,float snr,uint64_t now,bool allowData) {
  Packet p;
  if (!Codec::decode(b,n,p)||p.src!=peer_||p.dst!=local_||p.ttl==0||
      (p.kind==kData?(!allowData||!validData(p,now)):
       (p.kind!=kAck||!active()||p.seq!=seq_||p.payloadLength!=2||p.payload[0]!=kAckTag||p.payload[1]!=type_))) {
    ++stats_.rejectedFrames; return;
  }
  const bool valid=metrics&&isfinite(rssi)&&isfinite(snr)&&rssi>=-32768&&rssi<=32767;
  stats_.linkValid=valid; stats_.rssi=rssi; stats_.snr=snr;
  node_.receive(b,n,valid,valid?int16_t(rssi):0,now);
}
size_t Session::ackPayload(const Packet& p,const RxMetadata&,uint8_t* out,size_t cap) {
  if (cap<2) return 0;
  out[0]=kAckTag; out[1]=p.payload[0]; return 2;
}
void Session::onData(const Packet& p,const RxMetadata& m) {
  const auto* b=p.payload;
  if (b[0]==kPositionTag) {
    Position pos; if (!decodePosition(b,p.payloadLength,pos)) return;
    remote_.fix=pos; remote_.arrivalMs=m.receivedMs; remote_.received=true; ++stats_.receivedPositions;
  } else if (b[0]==kPresetTag) {
    const uint32_t id=p.payloadLength==6?get32(b+2):p.seq;
    if(remember(id,kPresetTag)) {pushMessage(true,id,presetText(b[1]),Delivery::Delivered,kPresetTag,b[1]); ++stats_.receivedMessages;}
  } else {
    const uint8_t index=b[5]&15, count=b[5]>>4;
    if (!index) { partialActive_=true; partialId_=get32(b+1); partialTotal_=count; partialLen_=0; }
    const size_t n=p.payloadLength-6;
    memcpy(partial_+partialLen_,b+6,n); partialLen_+=n; partial_[partialLen_]=0;
    partialNext_=uint8_t(index+1); partialAt_=m.receivedMs;partialSeq_=p.seq;
    if (partialNext_==count) {
      if(remember(partialId_,kTextTag)){pushMessage(true,partialId_,partial_,Delivery::Delivered,kTextTag);++stats_.receivedMessages;}
      partialActive_=false;
    }
  }
}
void Session::onAck(const Packet& p,const RxMetadata& m) {
  if (!active()||p.seq!=seq_||m.receivedMs<submittedAt_) return;
  ++acked_;
  if (acked_==total_) { stats_.rttValid=true; stats_.rttMs=m.receivedMs-startedAt_; finish(Delivery::Delivered); }
  else { advance_=true; queuedAt_=m.receivedMs; state_=Delivery::Queued;updateMessageState(); }
}
void Session::onNodeEvent(const NodeEvent& e) {
  if(observer_) observer_(e,context_);
  if (!active()||e.kind!=kData||e.seq!=seq_||e.src!=local_||e.dst!=peer_) return;
  switch(e.type) {
    case NodeEventType::TxSubmitted: state_=Delivery::Submitted; anySubmitted_=true; submittedAt_=e.atMs;updateMessageState(); break;
    case NodeEventType::AckExpired: finish(Delivery::Unconfirmed); break;
    case NodeEventType::TxError: case NodeEventType::QueueExpired: case NodeEventType::SendRejected:
      finish(anySubmitted_?Delivery::Unconfirmed:Delivery::Rejected); break;
    default: break;
  }
}
void Session::txDone(const Packet& p) {
  if (p.kind==kData&&p.seq==seq_&&p.src==local_&&p.dst==peer_&&state_==Delivery::Submitted) {state_=Delivery::TxDone;updateMessageState();}
}
void Session::txFault(const Packet& p) {
  if (active()&&p.kind==kData&&p.seq==seq_&&p.src==local_&&p.dst==peer_) {
    node_.cancelQueuedData(peer_,seq_); finish(Delivery::Unconfirmed);
  }
}
}}
