#include <BenchPolicy.h>
#include <BenchExchange.h>
#include <cassert>
#include <cstring>
#include <iostream>
#include <vector>
#include <limits>

using namespace afp;
using namespace afp::sx1262;

static_assert(kTrialPowerDbm==5,"reviewed nominal TX setting");
static_assert(kTrialTxMHz==922.8f && kTrialTxBandwidth==125.0f && kTrialSenseBandwidth==250.0f,"fixed channel and bandwidths");
static_assert(kBenchGapMs==6000 && kBenchAirtimeUs==200000 && kBenchFrameBytes==32,"unchanged RF guard");
static_assert(kBenchSenseUs==10000 && kBenchMaxSampleGapUs==2000 && kBenchSenseDbm==-85.0f,"unchanged sensing guard");
static_assert(kFieldMaxAttempts==600 && kFieldWindowMs==3600000,"unchanged rolling budget");

struct Probe : BenchProbe {
  uint32_t us = 60000;
  SenseObservation measurement;
  unsigned calls = 0;
  Probe() {
    measurement.state = SenseState::Clear; measurement.peakDbm = -100;
    measurement.durationUs = 10000; measurement.maxGapUs = 1000; measurement.samples = 11;
  }
  uint32_t estimatedAirtimeUs(size_t) override { return us; }
  SenseObservation sense() override { ++calls; return measurement; }
};
struct Fake : Phy {
  bool rx = false, tx = false, stopped = false, failStart = false;
  unsigned pendingChecks = 0, busyAtCheck = 0;
  unsigned starts = 0;
  PollResult done = PollResult::None;
  std::vector<uint8_t> in, out;
  bool startReceive() override { rx = true; tx = false; return true; }
  bool receivePending() override { return ++pendingChecks == busyAtCheck || !in.empty(); }
  PollResult read(uint8_t* b,size_t cap,Reception& r) override {
    assert(in.size() <= cap); r.length = in.size(); memcpy(b,in.data(),r.length); in.clear();
    r.metricsValid = true; r.rssiDbm = -64.5f; r.snrDb = 7.25f; return PollResult::Ready;
  }
  bool startTransmit(const uint8_t* b,size_t n) override {
    ++starts; if (failStart) return false; rx=false; tx=true; out.assign(b,b+n); done=PollResult::None; return true;
  }
  PollResult txResult() override { return done; }
  bool finishTransmit() override { tx=false; return true; }
  void stop() override { stopped=true; rx=tx=false; }
  int lastError() const override { return -1; }
};
void rx(const uint8_t* b,size_t n,const Reception& m,uint64_t now,void* ctx) {
  static_cast<BenchExchange*>(ctx)->receive(b,n,m,now);
}
void ev(Event e,const Packet& p,int,uint64_t now,void* ctx) {
  static_cast<BenchExchange*>(ctx)->radioEvent(e,p,now);
}
void complete(Fake& f,Fake& t,Adapter& a,Adapter& b,BenchExchange& x,BenchExchange& y,uint64_t now) {
  assert(f.tx && t.rx);
  f.done=PollResult::Ready;
  t.in=f.out;
  a.poll(now,rx,ev,&x); b.poll(now,rx,ev,&y);
  assert(a.state()==State::Receiving && b.state()==State::Receiving);
}
int main() {
  {
    Probe p;
    BenchPolicy locked(p);
    assert(locked.begin(100) && !locked.begin(101));
    assert(locked.authorize(17,6099)==RadioSendResult::Error);
    assert(locked.decision()==BenchDecision::Warmup && p.calls==0);
    assert(locked.authorize(17,6100)==RadioSendResult::Error);
    assert(locked.decision()==BenchDecision::CandidateClear && p.calls==1);
    assert(locked.reservedAttempts()==0);
    std::cout<<"PASS physical-mode policy always denies, even candidate-clear\n";
  }
  {
    Probe p; BenchPolicy x(p,BenchMode::Simulation);
    assert(x.begin(0));
    assert(x.authorize(17,5999)==RadioSendResult::Busy);
    assert(x.authorize(12,6000)==RadioSendResult::Error);
    assert(x.authorize(33,6000)==RadioSendResult::Error);
    p.us=0; assert(x.authorize(17,6000)==RadioSendResult::Error);
    p.us=200001; assert(x.authorize(17,6000)==RadioSendResult::Error);
    p.us=200000;
    p.measurement.state=SenseState::Busy; assert(x.authorize(17,6000)==RadioSendResult::Busy);
    p.measurement.state=SenseState::Clear; p.measurement.peakDbm=-85;
    assert(x.authorize(17,6000)==RadioSendResult::Busy);
    p.measurement.peakDbm=-100; p.measurement.durationUs=9999;
    assert(x.authorize(17,6000)==RadioSendResult::Error);
    p.measurement.durationUs=10000; p.measurement.maxGapUs=2001;
    assert(x.authorize(17,6000)==RadioSendResult::Error);
    p.measurement.maxGapUs=1000; p.measurement.peakDbm=std::numeric_limits<float>::quiet_NaN();
    assert(x.authorize(17,6000)==RadioSendResult::Error);
    p.measurement.peakDbm=-100; assert(x.authorize(17,6000)==RadioSendResult::Accepted);
    assert(x.reservedAttempts()==1);
    assert(x.authorize(17,6100)==RadioSendResult::Busy);
    assert(x.decision()==BenchDecision::InFlight);
    x.attemptEnded(AttemptOutcome::Completed, 6200);
    assert(!x.inFlight() && x.completedAttempts()==1);
    assert(x.authorize(17,12199)==RadioSendResult::Busy);
    assert(x.authorize(17,12200)==RadioSendResult::Accepted);
    assert(x.authorize(17,12199)==RadioSendResult::Error);
    assert(x.decision()==BenchDecision::ClockFault);
    assert(x.authorize(17,18000)==RadioSendResult::Error);
    std::cout<<"PASS warmup, size, airtime, busy, sense validity, reservation, pacing and clock fault\n";
  }
  {
    Probe p; BenchPolicy g(p); Fake f; Adapter a(f,&g,250);
    assert(a.begin() && g.begin(0));
    BenchExchange x(a,101,102,123);
    assert(x.request(6000)); x.update(6000);
    assert(x.state()==ExchangeState::Rejected && x.stats().rejected==1 && f.starts==0);
    // Accepted peer DATA generates automatic AFP ACK. Same policy must deny.
    Packet incoming; incoming.src=102; incoming.dst=101; incoming.seq=999;
    const uint8_t data[]={0x41,0x46,0x50,1};
    memcpy(incoming.payload,data,sizeof(data));incoming.payloadLength=sizeof(data);
    uint8_t buf[kMaxFrameBytes]; size_t n=0; assert(Codec::encode(incoming,buf,sizeof(buf),n));
    f.in.assign(buf,buf+n); a.poll(6100,rx,ev,&x); x.update(6200);
    assert(x.stats().received==1 && f.starts==0 && a.stats().txDenied==2);
    std::cout<<"PASS DATA and automatically generated ACK both remain locked\n";
  }
  {
    Probe pa,pb; BenchPolicy ga(pa,BenchMode::Simulation),gb(pb,BenchMode::Simulation);
    Fake fa,fb; Adapter a(fa,&ga,250),b(fb,&gb,250);
    assert(a.begin()&&b.begin()&&ga.begin(0)&&gb.begin(0));
    BenchExchange x(a,101,102,12),y(b,102,101,42);
    assert(x.request(6000)); assert(!x.request(6001)); x.update(6000);
    assert(x.state()==ExchangeState::Submitted);
    complete(fa,fb,a,b,x,y,6060);
    assert(x.state()==ExchangeState::TxDone && y.stats().received==1);
    y.update(6160); assert(y.stats().ackSubmitted==1);
    complete(fb,fa,b,a,y,x,6220);
    assert(x.state()==ExchangeState::Confirmed && x.stats().confirmed==1);
    assert(x.stats().rttValid && x.stats().rttMs==220 && x.stats().metricsValid);
    assert(y.stats().ackDone==1);
    // Reverse direction must respect previous ACK admission rest period.
    assert(y.request(7000));y.update(7000); assert(y.state()==ExchangeState::Queued);
    y.update(12220);complete(fb,fa,b,a,y,x,12280);
    x.update(12380);complete(fa,fb,a,b,x,y,12440);
    assert(y.state()==ExchangeState::Confirmed && y.stats().rttMs==220);
    // Next probe with no peer receives no ACK; TX_DONE is not delivery.
    assert(x.request(19000));x.update(19000);fa.done=PollResult::Ready;
    a.poll(19060,rx,ev,&x); assert(x.state()==ExchangeState::TxDone);
    x.update(39000); assert(x.state()==ExchangeState::Unconfirmed);
    assert(x.stats().confirmed==1 && x.stats().unconfirmed==1 && !x.stats().rttValid);
    std::cout<<"PASS bidirectional diagnostic DATA/ACK, ACK pacing, RTT and no-peer timeout\n";
  }
  {
    Probe p; BenchPolicy g(p,BenchMode::Simulation); Fake f; Adapter a(f,&g,250);
    assert(a.begin()&&g.begin(0));BenchExchange x(a,101,102,0);
    assert(x.request(6000));x.update(6000);
    a.poll(6250,rx,ev,&x);
    assert(x.state()==ExchangeState::Unconfirmed && f.stopped);
    assert(!x.request(13000));
    assert(g.faultedAttempts()==1 && !g.inFlight());
    std::cout<<"PASS fault latches and clears matching pending diagnostic\n";
  }

  {
    // Saturate one simulated hour, charging the full candidate burst.
    Probe p; BenchPolicy g(p,BenchMode::Simulation); assert(g.begin(0));
    for (uint64_t t=6000; t < 3600000; t+=6200) {
      assert(g.authorize(17,t)==RadioSendResult::Accepted);
      g.attemptEnded(AttemptOutcome::Completed,t+200);
    }
    assert(g.reservedAttempts()==580 && g.reservedAirtimeUs()==116000000);
    assert(g.completedAttempts()==g.reservedAttempts());
    assert(g.authorize(17,3602000)==RadioSendResult::Accepted);
    g.attemptEnded(AttemptOutcome::Cancelled,3602000);
    assert(g.cancelledAttempts()==1 && g.reservedAirtimeUs()==116200000);
    assert(g.authorize(17,3607999)==RadioSendResult::Busy);
    std::cout<<"PASS saturated hour and cancelled attempts charged at worst case\n";
  }
  {
    Probe p; BenchPolicy g(p,BenchMode::Simulation); Fake f; Adapter a(f,&g,250);
    assert(a.begin()&&g.begin(0)); BenchExchange x(a,101,102,0);
    f.busyAtCheck=2;
    assert(x.request(6000)); x.update(6000);
    assert(f.starts==0 && g.cancelledAttempts()==1 && !g.inFlight());
    x.update(11999); assert(f.starts==0);
    f.failStart=true; x.update(12000);
    assert(f.starts==1 && f.stopped && g.faultedAttempts()==1 && !g.inFlight());
    assert(g.reservedAirtimeUs()==400000);
    std::cout<<"PASS RX race cancellation and failed PHY start never refund admission\n";
  }
  {
    Probe p; BenchPolicy g(p,BenchMode::Simulation); Fake f; Adapter a(f,&g,250);
    assert(a.begin()&&g.begin(0)); BenchExchange x(a,101,102,0);
    assert(x.request(6000)); x.update(6000); f.done=PollResult::Ready;
    a.poll(6250,rx,ev,&x);
    assert(f.stopped && a.stats().txDone==0 && g.faultedAttempts()==1);
    assert(x.state()==ExchangeState::Unconfirmed);
    std::cout<<"PASS late TX_DONE cannot override watchdog\n";
  }

  {
    Probe p; BenchPolicy g(p,BenchMode::Trial);
    assert(g.begin(0));
    assert(g.authorize(17,6000)==RadioSendResult::Error && p.calls==0);
    assert(g.decision()==BenchDecision::NotArmed && g.armTrial(6000));
    for (uint64_t t=6000; t<6000+kTrialMaxAttempts*6200; t+=6200) {
      assert(g.authorize(17,t)==RadioSendResult::Accepted);
      g.attemptEnded(AttemptOutcome::Completed,t+200);
    }
    assert(g.reservedAttempts()==kTrialMaxAttempts);
    assert(!g.armTrial(140000) && !g.trialArmed(140000));
    assert(g.authorize(17,140000)==RadioSendResult::Error);
    assert(g.decision()==BenchDecision::TrialLimit);
    std::cout<<"PASS OTA trial disarmed on boot and capped at 20 attempts per boot\n";
  }
  {
    Probe p; BenchPolicy g(p,BenchMode::Trial); assert(g.begin(0));
    assert(g.armTrial(0));
    assert(g.authorize(17,5999)==RadioSendResult::Busy);
    g.disarmTrial();
    assert(g.authorize(17,6000)==RadioSendResult::Error);
    assert(g.armTrial(6000));
    p.measurement.state=SenseState::Busy;
    assert(g.authorize(17,6000)==RadioSendResult::Busy);
    p.measurement.state=SenseState::Invalid;
    assert(g.authorize(17,6000)==RadioSendResult::Error);
    p.measurement.state=SenseState::Clear;
    assert(g.authorize(17,306000)==RadioSendResult::Error);
    assert(g.reservedAttempts()==0);
    std::cout<<"PASS OTA trial warmup, disarm, busy, invalid and expiry\n";
  }
  {
    Probe pa,pb; BenchPolicy ga(pa,BenchMode::Trial),gb(pb,BenchMode::Trial);
    Fake fa,fb; Adapter a(fa,&ga,250),b(fb,&gb,250);
    assert(a.begin()&&b.begin()&&ga.begin(0)&&gb.begin(0));
    BenchExchange x(a,101,102,12),y(b,102,101,42);
    assert(ga.armTrial(6000)&&gb.armTrial(6000));
    assert(x.request(6000));x.update(6000);complete(fa,fb,a,b,x,y,6060);
    y.update(6160);complete(fb,fa,b,a,y,x,6220);
    assert(x.state()==ExchangeState::Confirmed && x.stats().rttMs==220);
    assert(y.stats().ackDone==1 && ga.reservedAttempts()==1 && gb.reservedAttempts()==1);
    // Disarmed peer cannot automatically transmit an ACK.
    gb.disarmTrial();
    assert(x.request(13000));x.update(13000);complete(fa,fb,a,b,x,y,13060);
    y.update(13160);assert(fb.starts==1);
    x.update(33000);assert(x.state()==ExchangeState::Unconfirmed);
    std::cout<<"PASS OTA mode DATA/ACK and disarmed peer withholding ACK\n";
  }
  {
    Probe p;BenchPolicy g(p,BenchMode::FieldTrial);
    assert(g.begin(0)&&!g.trialArmed(0)&&g.armTrial(0));
    // Saturate 600 cancelled zero-duration reservations (worst case charge).
    for(uint64_t t=6000;t<=3600000;t+=6000) {
      assert(g.authorize(17,t)==RadioSendResult::Accepted);
      g.attemptEnded(AttemptOutcome::Cancelled,t);
    }
    assert(g.trialArmed(3600000)&&g.reservedAttempts()==600&&g.hourAttempts(3600000)==600);
    assert(g.authorize(17,3600001)==RadioSendResult::Busy&&g.decision()==BenchDecision::HourLimit);
    assert(g.trialArmed(3600001));
    assert(g.authorize(17,3606000)==RadioSendResult::Accepted);
    g.attemptEnded(AttemptOutcome::Completed,3606200);
    g.disarmTrial();assert(!g.trialArmed(3612200));
    assert(g.armTrial(3612200)&&g.hourAttempts(3612200)==599);
    assert(g.authorize(17,3612200)==RadioSendResult::Accepted);
    g.attemptEnded(AttemptOutcome::Fault,3612400);
    assert(!g.trialArmed(3618400)&&!g.armTrial(3618400));
    std::cout<<"PASS field arm persists beyond 5min/20 attempts, rolling hour, manual disarm and fault latch\n";
  }

}
