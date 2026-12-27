#include <AFPMobileMessaging.h>
#include "../examples/CardputerMobileMessaging/GnssPosition.h"
#include <AFPRadioSX1262.h>
#include <BenchPolicy.h>
#include <cassert>
#include <cmath>
#include <cstring>
#include <iostream>
#include <vector>
using namespace afp;
using namespace afp::sx1262;
using namespace afp::mobilemsg;

struct Probe : BenchProbe {
  uint32_t estimatedAirtimeUs(size_t) override { return 60000; }
  SenseObservation sense() override {
    SenseObservation s; s.state=SenseState::Clear; s.peakDbm=-100;
    s.durationUs=10000; s.maxGapUs=1000; s.samples=11; return s;
  }
};
struct Fake : Phy {
  bool rx=false, tx=false, done=false;
  unsigned starts=0;
  size_t lastSize=0;
  std::vector<uint8_t> in,out;
  bool startReceive() override { rx=true;tx=false;return true; }
  bool receivePending() override { return !in.empty(); }
  PollResult read(uint8_t* b,size_t cap,Reception& r) override {
    assert(in.size()<=cap);r.length=in.size();memcpy(b,in.data(),in.size());in.clear();
    r.metricsValid=true;r.rssiDbm=-80;r.snrDb=5;return PollResult::Ready;
  }
  bool startTransmit(const uint8_t* b,size_t n) override {
    assert(n<=32);++starts;lastSize=n;rx=false;tx=true;done=false;out.assign(b,b+n);return true;
  }
  PollResult txResult() override { return done?PollResult::Ready:PollResult::None; }
  bool finishTransmit() override { tx=false;return true; }
  void stop() override { rx=tx=false; }
  int lastError() const override { return 0; }
};
struct Endpoint {
  Probe p; Fake f; BenchPolicy g; Adapter a; Session s;
  Endpoint(uint16_t id,uint16_t peer,uint32_t seed):
    g(p,BenchMode::Trial),a(f,&g,250),s(a,id,peer,seed) {
    assert(a.begin()&&g.begin(0)&&g.armTrial(0));
  }
  static void frame(const uint8_t* b,size_t n,const Reception& r,uint64_t t,void* ctx) {
    Endpoint& e=*static_cast<Endpoint*>(ctx);
    e.s.receive(b,n,r.metricsValid,r.rssiDbm,r.snrDb,t,e.g.trialArmed(t));
  }
  static void event(Event e,const Packet& p,int,uint64_t,void* ctx) {
    Session& s=static_cast<Endpoint*>(ctx)->s;
    if(e==Event::TxDone)s.txDone(p);
    if(e==Event::TxFault)s.txFault(p);
    if(e==Event::PhyFault)s.disarm();
  }
  void poll(uint64_t t) { a.poll(t,frame,event,this); }
};
struct Pair {
  Endpoint a{101,102,0xFFFFFFFEu},b{102,101,42};
  uint64_t t=6000; bool connected=true; unsigned dropA=0,dropB=0;
  void step() {
    const bool at=a.f.tx,bt=b.f.tx;
    if(at) { a.f.done=true;if(connected&&!bt&&b.f.rx&&a.f.starts!=dropA)b.f.in=a.f.out; }
    if(bt) { b.f.done=true;if(connected&&!at&&a.f.rx&&b.f.starts!=dropB)a.f.in=b.f.out; }
    a.poll(t);b.poll(t);a.s.update(t);b.s.update(t);t+=100;
  }
  void settle(Session& s) {
    for(int i=0;i<1000 && s.active();++i)step();
    assert(!s.active());
  }
};
void type(Composer& c,const char* s) { while(*s)assert(c.key(*s++)); }
int main() {
  {
    SimPositionProvider a(101),b(102);
    Position p=a.sample(10000),q=b.sample(10000);
    Relative r=relativePosition(p,q);
    assert(r.valid&&r.bearingValid&&r.altitudeValid&&r.altitudeDiffM==20);
    assert(r.distanceM>210&&r.distanceM<216&&r.bearingDeg>58&&r.bearingDeg<60);
    assert(!relativePosition(p,p).bearingValid);
    q.simulated=false;assert(!relativePosition(p,q).valid);
    p.latE7=-123456789;p.lonE7=-1781234567;p.altitudeM=-20;p.ageSec=29;
    uint8_t buf[18];size_t n;assert(encodePosition(p,buf,n)&&n==18);
    Position out;assert(decodePosition(buf,n,out)&&out.latE7==p.latE7&&out.lonE7==p.lonE7&&out.altitudeM==-20);
    ReceivedPosition rec;rec.received=true;rec.fix=out;rec.arrivalMs=100;
    assert(rec.state(1099)==FixState::Fresh&&rec.state(1100)==FixState::Stale);
    buf[1]|=0x80;assert(!decodePosition(buf,n,out));
    p.latE7=900000001;assert(!encodePosition(p,buf,n));
    a.setScenario(Scenario::Moving,1000);
    assert(a.sample(5000).latE7!=a.sample(6000).latE7);
    a.setScenario(Scenario::Frozen,6000);
    assert(a.sample(6000).latE7==a.sample(36000).latE7&&fixState(a.sample(36000))==FixState::Stale);
    a.setScenario(Scenario::NoFix,36000);p=a.sample(36000);
    assert(!p.valid&&encodePosition(p,buf,n)&&decodePosition(buf,n,out)&&!out.valid&&out.simulated);
    std::cout<<"PASS SIM position codec, signed coordinates, no-fix/stale/moving, distance/bearing\n";
  }
  {
    Composer c;assert(c.toggle());type(c,"konnichiha");assert(c.flush()&&strcmp(c.text(),"こんにちは")==0);
    c.clear();type(c,"konn");assert(c.flush()&&strcmp(c.text(),"こん")==0);
    c.clear();type(c,"mannaka");assert(c.flush()&&strcmp(c.text(),"まんなか")==0);
    c.clear();type(c,"gakkou");assert(c.flush()&&strcmp(c.text(),"がっこう")==0);
    c.erase();assert(strcmp(c.text(),"がっこ")==0);
    c.clear();type(c,"ky");assert(!c.flush());c.erase();c.erase();
    assert(c.setPreset(0)&&c.preset()==0&&strcmp(c.text(),"了解しました")==0);
    c.clear();for(int i=0;i<16;++i)assert(c.key('a'));assert(c.size()==48&&!c.key('a'));
    assert(validText(c.text(),48)&&!validText("\xC0\x80",2)&&!validText("\xF0\x9F\x98\x80",4));
    assert(!validText("\n",1));
    std::cout<<"PASS Japanese romaji, small kana, presets, UTF-8 backspace/limit/validation\n";
  }
  {
    Pair p;SimPositionProvider pa(101),pb(102);
    assert(!p.a.s.sendPosition(pa.sample(p.t),p.t));p.a.s.setPositionSharing(true);
    assert(p.a.s.sendPosition(pa.sample(p.t),p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&p.a.f.lastSize==31&&p.b.s.remote().fix.latE7==350000000);
    assert(p.b.s.remote().state(p.t)==FixState::Fresh);
    p.b.s.setPositionSharing(true);assert(p.b.s.sendPosition(pb.sample(p.t),p.t));p.settle(p.b.s);
    assert(p.b.s.delivery()==Delivery::Delivered&&p.a.s.remote().fix.latE7==350010000);
    assert(p.a.s.stats().linkValid);
    assert(p.a.s.sendPosition(pa.sample(p.t),p.t));p.a.s.setPositionSharing(false);
    assert(p.a.s.delivery()==Delivery::Rejected&&!p.a.s.active());
    const unsigned n=p.a.f.starts;for(int i=0;i<100;++i)p.step();assert(p.a.f.starts==n);
    assert(p.a.s.stats().messagesDelivered==0&&p.a.s.stats().messagesFailed==0&&p.b.s.stats().receivedMessages==0);
    std::cout<<"PASS addressed SIM position both directions, ACK, share-off cancels queued position\n";
  }
  {
    Pair p;SimPositionProvider sim(101);
    bool mode=true,sharing=true;
    p.a.s.setPositionSharing(true);
    assert(p.a.s.sendPosition(sim.sample(p.t),p.t));
    mobile_gnss::switchSource(p.a.s,mode,sharing);
    assert(!mode&&!sharing&&!p.a.s.positionSharing()&&!p.a.s.active());
    Position a=sim.sample(p.t),b=SimPositionProvider(102).sample(p.t);
    a.simulated=b.simulated=false;a.timestampSec=b.timestampSec=1798243200;
    assert(!p.a.s.sendPosition(a,p.t));
    p.a.s.setPositionSharing(true);sharing=true;
    assert(p.a.s.sendPosition(a,p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&p.b.s.remote().fix.timestampSec==a.timestampSec&&!p.b.s.remote().fix.simulated);
    p.b.s.setPositionSharing(true);assert(p.b.s.sendPosition(b,p.t));p.settle(p.b.s);
    assert(p.b.s.delivery()==Delivery::Delivered&&!p.a.s.remote().fix.simulated&&p.a.s.remote().fix.latE7==b.latE7);
    mobile_gnss::switchSource(p.a.s,mode,sharing);
    assert(mode&&!sharing&&!p.a.s.positionSharing());
    assert(!relativePosition(sim.sample(p.t),p.a.s.remote().fix).valid);
    std::cout<<"PASS GPS/SIM change cancels consent and queued position, real position DATA/ACK both directions\n";
  }
  {
    Pair p;std::vector<NodeEvent> events;
    p.a.s.setEventObserver([](const NodeEvent& e,void* ctx){static_cast<std::vector<NodeEvent>*>(ctx)->push_back(e);},&events);
    assert(p.a.s.sendPreset(0,p.t));p.settle(p.a.s);
    assert(!events.empty()&&events.back().type==NodeEventType::AckReceived);
    assert(events.back().seq==p.a.s.outgoingSequence());
    assert(p.a.s.delivery()==Delivery::Delivered&&p.a.f.lastSize==15&&p.b.s.messageCount()==1);
    assert(strcmp(p.b.s.message(0)->text,presetText(0))==0);
    assert(p.a.s.stats().messagesDelivered==1&&p.b.s.stats().receivedMessages==1);
    const char* text="こんにちは、げんきですか？";
    assert(strlen(text)>26&&p.b.s.sendText(text,p.t));p.settle(p.b.s);
    assert(p.b.s.delivery()==Delivery::Delivered&&p.b.s.acknowledged()==3);
    assert(strcmp(p.a.s.message(0)->text,text)==0);
    const char* max="012345678901234567890123456789012345678901234567";
    assert(strlen(max)==48&&p.a.s.sendText(max,p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&p.a.s.acknowledged()==4);
    assert(strcmp(p.b.s.message(0)->text,max)==0&&p.a.g.reservedAttempts()==8&&p.b.g.reservedAttempts()==8);
    assert(p.a.s.stats().messagesDelivered==2&&p.a.s.stats().receivedMessages==1&&p.b.s.stats().messagesDelivered==1&&p.b.s.stats().receivedMessages==2);
    std::cout<<"PASS compact Japanese preset, fragmented UTF-8 and 48-byte text, real core/adapter/pacing\n";
  }
  {
    Pair p;p.dropA=2;
    assert(p.a.s.sendText("012345678901234567890123456789",p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Unconfirmed&&p.a.s.acknowledged()==1&&p.b.s.messageCount()==0);
    assert(p.a.s.message(0)->delivery==Delivery::Unconfirmed);
    p.connected=false;
    assert(p.a.s.sendPreset(1,p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Unconfirmed&&p.a.s.acknowledged()==0);
    // After unconfirmed delivery, a fresh message is independent of position.
    p.connected=true;assert(p.a.s.sendText("next",p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&strcmp(p.b.s.message(0)->text,"next")==0);
    assert(p.a.s.stats().messagesFailed==2&&p.a.s.stats().messagesDelivered==1&&p.b.s.stats().receivedMessages==1);
    std::cout<<"PASS partial/missing peer: never show partial message or false delivery\n";
  }
  {
    Pair p;p.dropB=1;
    assert(p.a.s.sendPreset(0,p.t));const auto id=p.a.s.outgoingId(),first=p.a.s.outgoingSequence();p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Unconfirmed&&p.b.s.messageCount()==1);
    assert(p.a.s.retryMessage(0,p.t)&&p.a.s.outgoingId()==id&&p.a.s.outgoingSequence()!=first);
    p.settle(p.a.s);assert(p.a.s.delivery()==Delivery::Delivered&&p.b.s.messageCount()==1&&p.a.s.messageCount()==1);
    assert(!p.a.s.retryMessage(0,p.t));
    p.dropB=p.b.f.starts+2;
    assert(p.a.s.sendText("01234567890123456789",p.t));const auto tid=p.a.s.outgoingId();p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Unconfirmed&&p.b.s.messageCount()==2);
    assert(p.a.s.retryMessage(0,p.t)&&p.a.s.outgoingId()==tid);p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&p.b.s.messageCount()==2);
    p.a.s.setPositionSharing(true);SimPositionProvider pos(101);
    assert(p.a.s.sendPosition(pos.sample(p.t),p.t));assert(p.a.s.sendText("priority",p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Delivered&&p.b.s.stats().receivedPositions==0);
    std::cout<<"PASS retry logical identity, lost final ACK, duplicate suppression, message preempts position\n";
  }
  {
    Pair p;p.b.g.disarmTrial();
    assert(p.a.s.sendPreset(1,p.t));p.settle(p.a.s);
    assert(p.a.s.delivery()==Delivery::Unconfirmed&&p.b.f.starts==0&&p.b.s.messageCount()==0);
    Packet invalid;invalid.src=103;invalid.dst=102;invalid.seq=4;
    invalid.payload[0]=kPresetTag;invalid.payload[1]=0;invalid.payloadLength=2;
    uint8_t wire[kMaxFrameBytes];size_t n;assert(Codec::encode(invalid,wire,sizeof(wire),n));
    p.b.s.receive(wire,n,true,-80,5,p.t,true);
    invalid.src=101;invalid.payload[1]=99;assert(Codec::encode(invalid,wire,sizeof(wire),n));
    p.b.s.receive(wire,n,true,-80,5,p.t,true);
    assert(p.b.s.stats().rejectedFrames==3&&p.b.s.messageCount()==0);
    std::cout<<"PASS disarmed peer, foreign and malformed traffic rejected\n";
  }
}
