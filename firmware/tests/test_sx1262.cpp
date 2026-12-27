#include <AFPRadioSX1262.h>
#include <cassert>
#include <cstring>
#include <iostream>
#include <vector>

using namespace afp;
using namespace afp::sx1262;

struct FakePhy : Phy {
  bool rx = false, tx = false, stopped = false;
  bool failRx = false, failTx = false, failFinish = false;
  bool crcError = false, fatalRead = false;
  unsigned starts = 0;
  PollResult done = PollResult::None;
  std::vector<uint8_t> incoming, outgoing;
  bool startReceive() override { rx = !failRx; tx = false; return rx; }
  bool receivePending() override { return !incoming.empty(); }
  PollResult read(uint8_t* out, size_t capacity, Reception& r) override {
    const size_t n = incoming.size();
    const bool valid = n <= capacity && !crcError;
    if (valid) {
      memcpy(out, incoming.data(), n);
      r.length = n; r.metricsValid = true; r.rssiDbm = -74.5f; r.snrDb = 8.25f;
    }
    incoming.clear();
    if (fatalRead) return PollResult::Error;
    return valid ? PollResult::Ready : PollResult::Discarded;
  }
  bool startTransmit(const uint8_t* d, size_t n) override {
    ++starts;
    if (failTx) return false;
    rx = false; tx = true; done = PollResult::None;
    outgoing.assign(d, d+n);
    return true;
  }
  PollResult txResult() override { return done; }
  bool finishTransmit() override { tx = false; return !failFinish; }
  void stop() override { stopped = true; rx = tx = false; }
  int lastError() const override { return -7; }
};
struct FakePolicy : TxPolicy {
  RadioSendResult result = RadioSendResult::Accepted;
  unsigned calls = 0;
  RadioSendResult authorize(size_t, uint64_t) override { ++calls; return result; }
};
struct Listener : NodeListener {
  unsigned data = 0, ack = 0, done = 0, failed = 0, discarded = 0;
  std::vector<NodeEventType> events;
  void onData(const Packet&, const RxMetadata&) override { ++data; }
  void onAck(const Packet&, const RxMetadata&) override { ++ack; }
  void onNodeEvent(const NodeEvent& e) override { events.push_back(e.type); }
};
struct Context { Node* node; Listener* listener; };
void frame(const uint8_t* data, size_t n, const Reception& m, uint64_t now, void* ctx) {
  assert(m.metricsValid && m.rssiDbm == -74.5f && m.snrDb == 8.25f);
  static_cast<Context*>(ctx)->node->receive(data, n, true, -75, now);
}
void event(Event e, const Packet&, int, uint64_t, void* ctx) {
  Listener& l = *static_cast<Context*>(ctx)->listener;
  if (e == Event::TxDone) ++l.done;
  if (e == Event::TxFault || e == Event::PhyFault) ++l.failed;
  if (e == Event::RxDiscarded) ++l.discarded;
}
std::vector<uint8_t> wire(uint16_t src=101, uint16_t dst=102) {
  Packet p; p.src=src; p.dst=dst; p.seq=9;
  p.payloadLength=3; memcpy(p.payload,"AFP",3);
  uint8_t bytes[kMaxFrameBytes]; size_t n=0;
  assert(Codec::encode(p,bytes,sizeof(bytes),n));
  return std::vector<uint8_t>(bytes,bytes+n);
}
RadioSendResult send(Adapter& a, uint64_t now=0) {
  const auto b=wire();
  return a.trySend(b.data(),b.size(),kBroadcast,now);
}
void complete(FakePhy& from, FakePhy& to, Adapter& a, Context& ac,
              Adapter& b, Context& bc, uint64_t now) {
  assert(from.tx && to.rx);
  to.incoming=from.outgoing;
  from.done=PollResult::Ready;
  a.poll(now,frame,event,&ac);
  b.poll(now,frame,event,&bc);
  assert(a.state()==State::Receiving && b.state()==State::Receiving);
}
int main() {
  {
    FakePhy p; Adapter a(p);
    assert(a.begin() && a.state()==State::Receiving);
    assert(send(a)==RadioSendResult::Error && p.starts==0);
    assert(a.stats().txDenied==1 && a.stats().submitted==0);
    // A valid received DATA that triggers AFPCore ACK still cannot transmit.
    NodeConfig c; c.address=102; c.ackDelayMs=0;
    Node n(a,c); Listener l; n.setListener(&l); Context x{&n,&l};
    p.incoming=wire(); a.poll(1,frame,event,&x); n.update(1);
    assert(l.data==1 && p.starts==0 && a.stats().txDenied==2);
    std::cout<<"PASS default denies all TX including automatic AFP ACK\n";
  }
  {
    FakePhy pa,pb; FakePolicy ga,gb; Adapter a(pa,&ga), b(pb,&gb);
    assert(a.begin() && b.begin());
    NodeConfig ca,cb; ca.address=101; cb.address=102;
    ca.ackDelayMs=cb.ackDelayMs=5;
    Node na(a,ca), nb(b,cb); Listener la,lb;
    na.setListener(&la); nb.setListener(&lb);
    Context xa{&na,&la}, xb{&nb,&lb};
    uint32_t seq=0; const uint8_t payload[]={0xe3,0x81,0x82};
    assert(na.sendData(102,payload,sizeof(payload),0,seq)); na.update(0);
    assert(a.stats().submitted==1 && a.stats().txDone==0 && la.ack==0);
    assert(send(a,1)==RadioSendResult::Busy);
    complete(pa,pb,a,xa,b,xb,2);
    assert(lb.data==1 && la.done==1 && la.ack==0);
    nb.update(6); assert(pb.starts==0); nb.update(7); assert(pb.starts==1);
    complete(pb,pa,b,xb,a,xa,8); assert(la.ack==1);
    assert(nb.sendData(101,payload,sizeof(payload),9,seq)); nb.update(9);
    complete(pb,pa,b,xb,a,xa,10); na.update(15);
    complete(pa,pb,a,xa,b,xb,16); assert(lb.ack==1 && la.data==1);
    assert(pa.starts==2 && pb.starts==2);
    std::cout<<"PASS bidirectional AFP DATA/ACK with real AFPCore and fake PHY\n";
    // Foreign frames are visible at adapter but not delivered to application.
    pa.incoming=wire(103,104); a.poll(17,frame,event,&xa); assert(la.data==1);
    pa.incoming=wire(); assert(send(a,18)==RadioSendResult::Busy);
    pa.crcError=true; a.poll(18,frame,event,&xa); assert(la.discarded==1);
    pa.crcError=false; pa.incoming.assign(kMaxFrameBytes+1,0);
    a.poll(19,frame,event,&xa); assert(la.discarded==2);
    pa.incoming={1,2,3}; a.poll(20,frame,event,&xa); assert(la.discarded==3);
    auto malformed=wire(); malformed[0]=0;
    assert(a.trySend(malformed.data(),malformed.size(),kBroadcast,21)==RadioSendResult::Error);
    auto good=wire();
    assert(a.trySend(good.data(),good.size(),102,21)==RadioSendResult::Error);
    ga.result=RadioSendResult::Busy; assert(send(a,21)==RadioSendResult::Busy);
    ga.result=RadioSendResult::Error; assert(send(a,22)==RadioSendResult::Error);
    assert(pa.starts==2);
    std::cout<<"PASS malformed/CRC/oversize/foreign/physical destination/policy gates\n";
  }
  {
    FakePhy p; FakePolicy g; Adapter a(p,&g); assert(a.begin());
    NodeConfig c; c.address=101; c.ackTimeoutMs=20;
    Node n(a,c); Listener l; n.setListener(&l); Context x{&n,&l};
    uint32_t seq=0; uint8_t text=42;
    assert(n.sendData(102,&text,1,0,seq)); n.update(0);
    p.done=PollResult::Ready; a.poll(1,frame,event,&x);
    n.update(20);
    assert(l.done==1 && l.ack==0 && n.pendingAcks()==0);
    assert(l.events.back()==NodeEventType::AckExpired);
    std::cout<<"PASS TX_DONE without AFP ACK is unconfirmed, not delivery\n";
  }
  {
    FakePolicy g; FakePhy p; Adapter a(p,&g,10); assert(a.begin());
    assert(send(a,100)==RadioSendResult::Accepted);
    a.poll(109,nullptr); assert(a.state()==State::Transmitting);
    a.poll(110,nullptr); assert(a.state()==State::Fault && p.stopped);
    assert(a.stats().txFault==1 && a.stats().txDone==0);
    assert(send(a,111)==RadioSendResult::Error && p.starts==1);
    assert(!a.begin());
    std::cout<<"PASS TX watchdog latches fault and prevents further TX\n";
  }
  {
    FakePolicy g;
    FakePhy p; p.failRx=true; Adapter a(p,&g); assert(!a.begin() && p.stopped);
    FakePhy p2; Adapter b(p2,&g); assert(b.begin()); p2.failTx=true;
    assert(send(b)==RadioSendResult::Error && b.state()==State::Fault && p2.stopped);
    FakePhy p3; Adapter c(p3,&g); assert(c.begin()); assert(send(c)==RadioSendResult::Accepted);
    p3.done=PollResult::Ready; p3.failFinish=true; c.poll(1,nullptr);
    assert(c.stats().txDone==1 && c.state()==State::Fault && p3.stopped);
    FakePhy p4; Adapter d(p4,&g); assert(d.begin()); p4.incoming=wire(); p4.fatalRead=true;
    d.poll(1,nullptr); assert(d.state()==State::Fault && p4.stopped);
    FakePhy p5; Adapter e(p5,&g); assert(e.begin()); p5.incoming=wire(); p5.failRx=true;
    e.poll(1,nullptr); assert(e.state()==State::Fault && p5.stopped);
    std::cout<<"PASS initialization/start/finish/read/RX rearm failures latch fault\n";
  }
}
