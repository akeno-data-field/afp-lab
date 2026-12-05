#include <AFPCore.h>
#include <AFPFieldSurvey.h>
#include <AFPRadioE220.h>

#include <assert.h>
#include <stdio.h>
#include <deque>
#include <vector>

using namespace afp;
using namespace afp::e220;
using namespace afp::survey;

// Synthetic UART/routing fixture, not a model of RF airtime, loss, or compliance.
// Physical module addresses deliberately differ from AFP application IDs.
static Profile moduleProfile(uint16_t address, bool fixed, bool rssi) {
  const uint8_t raw[] = {static_cast<uint8_t>(address >> 8),
                        static_cast<uint8_t>(address), 0x70, 0, 15,
                        static_cast<uint8_t>((fixed ? 0x40 : 0) |
                                             (rssi ? 0x80 : 0) | 3), 0, 0};
  Profile p;
  assert(p.setRegisters(raw));
  return p;
}

struct Transmission {
  unsigned sender;
  uint64_t atMs;
  std::vector<uint8_t> wire;
  Packet packet;
};

struct Delivery {
  unsigned recipient;
  uint64_t atMs;
  std::vector<uint8_t> bytes;
};

class FakeUart;
struct Network {
  uint64_t nowMs = 0;
  FakeUart* ports[2] = {nullptr, nullptr};
  std::vector<Transmission> transmissions;
  std::vector<Delivery> deliveries;
  bool dropPongs = false;
  bool duplicatePongs = false;
  void submit(unsigned sender, const uint8_t* bytes, size_t length);
  void schedule(unsigned recipient, const std::vector<uint8_t>& bytes,
                uint64_t atMs);
  void deliver();
};

class FakeUart : public ByteStream {
 public:
  Network& network;
  unsigned index;
  Profile profile;
  std::deque<uint8_t> incoming;
  size_t capacity = 128;
  FakeUart(Network& net, unsigned side, const Profile& p)
      : network(net), index(side), profile(p) {
    network.ports[index] = this;
  }
  int available() override { return static_cast<int>(incoming.size()); }
  int read() override {
    if (incoming.empty()) return -1;
    const uint8_t byte = incoming.front();
    incoming.pop_front();
    return byte;
  }
  size_t writable() override { return capacity; }
  size_t write(const uint8_t* bytes, size_t length) override {
    network.submit(index, bytes, length);
    return length;
  }
};

void Network::schedule(unsigned recipient, const std::vector<uint8_t>& bytes,
                       uint64_t atMs) {
  // Fragments cross the 13-byte header, application payload, and RSSI boundary.
  for (size_t i = 0; i < bytes.size(); i += 5) {
    const size_t end = i + 5 < bytes.size() ? i + 5 : bytes.size();
    Delivery chunk = {recipient, atMs + i * 2,
                      std::vector<uint8_t>(bytes.begin() + i, bytes.begin() + end)};
    deliveries.push_back(chunk);
  }
}

void Network::submit(unsigned sender, const uint8_t* bytes, size_t length) {
  const Profile& from = ports[sender]->profile;
  const unsigned recipient = 1 - sender;
  const Profile& to = ports[recipient]->profile;
  const size_t prefix = from.fixedTransmission() ? 3 : 0;
  assert(length >= prefix + kHeaderBytes);
  Transmission tx;
  tx.sender = sender;
  tx.atMs = nowMs;
  tx.wire.assign(bytes, bytes + length);
  assert(Codec::decode(bytes + prefix, length - prefix, tx.packet));
  transmissions.push_back(tx);
  if (prefix) {
    const uint16_t destination = static_cast<uint16_t>((bytes[0] << 8) | bytes[1]);
    if ((destination != kBroadcast && destination != to.address()) ||
        bytes[2] != to.channel()) return;
  } else if (from.channel() != to.channel() ||
             (from.address() != to.address() && from.address() != kBroadcast &&
              to.address() != kBroadcast)) {
    return; // Same transparent address, with the FFFF broadcast/monitor exception.
  }
  const bool pong = (tx.packet.payloadLength == kPongBytes &&
      ((tx.packet.kind == kData && tx.packet.payload[2] == kPong) ||
       (tx.packet.kind == kAck && tx.packet.payload[2] == kAckSurvey))) ||
      (tx.packet.payloadLength == kStatusAckBytes && tx.packet.kind == kAck && tx.packet.payload[2] == kAckStatus);
  if (pong && dropPongs) return;
  std::vector<uint8_t> output(bytes + prefix, bytes + length);
  if (to.packetRssiEnabled()) output.push_back(recipient == 1 ? 166 : 179);
  schedule(recipient, output, nowMs + 30);
  if (pong && duplicatePongs) schedule(recipient, output, nowMs + 350);
}

void Network::deliver() {
  for (size_t i = 0; i < deliveries.size();) {
    const Delivery& delivery = deliveries[i];
    if (delivery.atMs > nowMs) { ++i; continue; }
    auto& incoming = ports[delivery.recipient]->incoming;
    incoming.insert(incoming.end(), delivery.bytes.begin(), delivery.bytes.end());
    deliveries.erase(deliveries.begin() + i);
  }
}

struct Observations : SurveyListener {
  std::vector<Sample> samples;
  std::vector<NodeEvent> events;
  void onSample(const Sample& sample) override { samples.push_back(sample); }
  void onNodeEvent(const NodeEvent& event) override { events.push_back(event); }
};

static NodeConfig hostConfig(uint16_t address, uint32_t sequence) {
  NodeConfig c;
  c.address = address;
  c.initialSequence = sequence;
  return c;
}

static void received(const uint8_t* bytes, size_t length, bool valid,
                     int16_t rssi, uint64_t nowMs, void* context) {
  static_cast<Node*>(context)->receive(bytes, length, valid, rssi, nowMs);
}

static SurveyConfig surveyConfig(bool compact, bool status) {
  SurveyConfig config; config.compactAck = compact; config.requestStatus = status; return config;
}

struct Experiment {
  Network network;
  FakeUart mobileUart, fixedUart;
  Adapter mobileRadio, fixedRadio;
  Node mobile, fixed;
  Observations observed;
  SurveyEngine survey;
  Responder responder;
  Experiment(bool fixedMode = true, bool mobileRssi = true,
             bool fixedRssi = true, bool addressesMatch = true, bool compact = false, bool status = false)
      : mobileUart(network, 0, moduleProfile(0x7a2b, fixedMode, mobileRssi)),
        fixedUart(network, 1, moduleProfile(
            !fixedMode && addressesMatch ? 0x7a2b : 0x4321, fixedMode, fixedRssi)),
        mobileRadio(mobileUart, mobileUart.profile),
        fixedRadio(fixedUart, fixedUart.profile),
        mobile(mobileRadio, hostConfig(2, 100)),
        fixed(fixedRadio, hostConfig(1, 200)),
        survey(mobile, surveyConfig(compact,status), observed), responder(fixed, 2) {}

  void tick(uint64_t nowMs) {
    network.nowMs = nowMs;
    network.deliver();
    mobileRadio.poll(nowMs, received, &mobile);
    fixedRadio.poll(nowMs, received, &fixed);
    GnssFix fix;
    fix.locationValid = true; fix.ageMs = 10; fix.capturedMs = nowMs;
    fix.latitude = 0.125; fix.longitude = -0.25; // Synthetic coordinates.
    survey.update(nowMs, fix);
    mobile.update(nowMs);
    fixed.update(nowMs);
  }
  void run(uint64_t fromMs, uint64_t throughMs) {
    for (uint64_t nowMs = fromMs; nowMs <= throughMs; nowMs += 5) tick(nowMs);
  }
};

static void testFourPacketExchange() {
  Experiment e;
  assert(e.survey.start(0, 0x11223344));
  e.run(0, 1000);
  assert(e.observed.samples.empty());
  e.survey.requestStop();
  assert(!e.survey.stopped());
  bool observedQueuedFinalAck = false;
  for (uint64_t now = 1005; now <= 7000; now += 5) {
    e.tick(now);
    if (e.survey.stopped() && e.mobile.queued()) observedQueuedFinalAck = true;
  }
  assert(observedQueuedFinalAck); // Sketch must drain queued ACK before SD close.
  assert(e.survey.stopped() && e.mobile.queued() == 0);
  assert(e.mobile.pendingAcks() == 0 && e.fixed.pendingAcks() == 0);
  assert(e.observed.samples.size() == 1);
  const Sample& sample = e.observed.samples[0];
  assert(sample.result == Result::Success && sample.pingAcked && sample.txSubmitted);
  assert(sample.rttValid && sample.rttMs >= 5000 && sample.rttMs < 15000);
  assert(sample.uplinkRssiValid && sample.uplinkRssiDbm == -90);
  assert(sample.downlinkRssiValid && sample.downlinkRssiDbm == -77);
  assert(sample.fix.locationValid && sample.fix.capturedMs == sample.startedMs);
  const auto& tx = e.network.transmissions;
  assert(tx.size() == 4);
  assert(tx[0].sender == 0 && tx[0].packet.kind == kData);
  assert(tx[1].sender == 1 && tx[1].packet.kind == kAck);
  assert(tx[2].sender == 1 && tx[2].packet.kind == kData);
  assert(tx[3].sender == 0 && tx[3].packet.kind == kAck);
  assert(tx[0].packet.seq == tx[1].packet.seq);
  assert(tx[2].packet.seq == tx[3].packet.seq);
  for (const auto& packet : tx) {
    assert(packet.wire[0] == 255 && packet.wire[1] == 255 && packet.wire[2] == 15);
    assert(packet.packet.dst == (packet.sender == 0 ? 1 : 2));
  }
  const uint64_t fixedAckUartMs = (tx[1].wire.size() * 10000ULL + 9599) / 9600;
  assert(tx[2].atMs - tx[1].atMs >= 5000 + fixedAckUartMs);
}

static void testContinuousAndDuplicatePongs() {
  Experiment e;
  e.network.duplicatePongs = true;
  assert(e.survey.start(0, 10));
  e.run(0, 45000);
  e.survey.requestStop();
  e.run(45005, 65000);
  const Statistics& stats = e.survey.statistics();
  assert(e.survey.stopped() && e.mobile.queued() == 0);
  assert(stats.successes >= 4 && stats.timeouts == 0 && stats.txErrors == 0);
  assert(e.network.transmissions.size() == stats.successes * 4);
  assert(e.observed.samples.size() == stats.successes);
  size_t duplicates = 0;
  for (const auto& event : e.observed.events)
    if (event.type == NodeEventType::Duplicate) ++duplicates;
  assert(duplicates == stats.successes);
}

static void testLossAndLocalBackpressure() {
  Experiment loss;
  loss.network.dropPongs = true;
  assert(loss.survey.start(0, 11));
  loss.run(0, 500);
  loss.survey.requestStop();
  loss.run(505, 15000);
  assert(loss.survey.stopped() && loss.observed.samples.size() == 1);
  const Sample& timeout = loss.observed.samples[0];
  assert(timeout.result == Result::Timeout && timeout.txSubmitted && timeout.pingAcked);
  assert(!timeout.rttValid && !timeout.uplinkRssiValid && !timeout.downlinkRssiValid);
  assert(loss.survey.statistics().completedRadioAttempts() == 1);
  assert(loss.survey.linkState() == LinkState::Down);

  Experiment blocked;
  blocked.mobileUart.capacity = 0;
  assert(blocked.survey.start(0, 12));
  blocked.tick(0); blocked.survey.requestStop();
  blocked.run(5, 15000);
  assert(blocked.survey.stopped() && blocked.mobile.queued() == 0);
  assert(blocked.mobile.pendingAcks() == 0 && blocked.network.transmissions.empty());
  assert(blocked.observed.samples.size() == 1);
  assert(blocked.observed.samples[0].result == Result::TxError);
  assert(!blocked.observed.samples[0].txSubmitted);
  assert(blocked.survey.statistics().completedRadioAttempts() == 0);
  assert(blocked.survey.linkState() == LinkState::Unknown);
}

static void testTransparentAndIndependentRssi() {
  Experiment e(false, false, true);
  assert(e.survey.start(0, 13));
  e.tick(0); e.survey.requestStop(); e.run(5, 7000);
  assert(e.observed.samples.size() == 1);
  assert(e.observed.samples[0].result == Result::Success);
  assert(e.observed.samples[0].uplinkRssiValid && !e.observed.samples[0].downlinkRssiValid);
  assert(e.network.transmissions[0].wire.size() == kHeaderBytes + kPingBytes);

  Experiment mismatched(false, true, true, false);
  assert(mismatched.survey.start(0, 14));
  mismatched.tick(0); mismatched.survey.requestStop(); mismatched.run(5, 15000);
  assert(mismatched.observed.samples.size() == 1);
  assert(mismatched.observed.samples[0].result == Result::Timeout);
  assert(mismatched.network.transmissions.size() == 1);
}

static void testPartialReceiveRecoveryBeforeNextSurvey() {
  Experiment e;
  // A truncated candidate header suppresses TX until its bounded idle timeout.
  e.mobileUart.incoming.push_back(1); e.mobileUart.incoming.push_back(1);
  assert(e.survey.start(0, 15));
  e.run(0, 995);
  assert(e.network.transmissions.empty());
  assert(e.mobileRadio.parserStats().partialTimeouts == 0);
  e.tick(1000);
  assert(e.mobileRadio.parserStats().partialTimeouts == 1);
  assert(e.network.transmissions.size() == 1);
  e.survey.requestStop(); e.run(1005, 8000);
  assert(e.observed.samples.size() == 1);
  assert(e.observed.samples[0].result == Result::Success);
  assert(e.observed.samples[0].rttMs >= 6000); // Includes queued wait by definition.
  assert(e.mobileRadio.parserStats().frames == 2); // ACK and PONG after resync.
}

static void testCompactExchange() {
  Experiment e(true, true, true, true, true);
  e.network.duplicatePongs = true;
  assert(e.survey.start(0, 123));
  e.run(0, 590000); e.survey.requestStop(); e.run(590005, 610000);
  assert(e.survey.stopped());
  assert(e.observed.samples.size() == 60); // 60 scheduled attempts, no skipped slots.
  assert(e.network.transmissions.size() == 120);
  assert(e.mobile.queued() == 0 && e.fixed.queued() == 0);
  assert(e.mobile.pendingAcks() == 0 && e.fixed.pendingAcks() == 0);
  for (size_t i = 0; i < 60; ++i) {
    const Sample& sample = e.observed.samples[i];
    assert(sample.result == Result::Success && sample.pingAcked && sample.txSubmitted);
    assert(sample.rttValid && sample.rttMs < 1000);
    assert(sample.uplinkRssiValid && sample.uplinkRssiDbm == -90);
    assert(sample.downlinkRssiValid && sample.downlinkRssiDbm == -77);
    const auto& ping = e.network.transmissions[2*i];
    const auto& ack = e.network.transmissions[2*i+1];
    assert(ping.packet.kind == kData && ping.packet.payload[2] == kPingCompact);
    assert(ack.packet.kind == kAck && ack.packet.payload[2] == kAckSurvey);
    assert(ack.packet.seq == ping.packet.seq && ack.wire.size() <= 32);
    assert(ping.atMs == i * 10000ULL);
  }
}

static void testCompactTimeoutAndRecovery() {
  Experiment e(true, false, true, true, true);
  e.network.dropPongs = true;
  assert(e.survey.start(0, 567)); e.run(0, 15000);
  assert(e.observed.samples.size() == 1);
  const Sample& timeout = e.observed.samples[0];
  assert(timeout.result == Result::Timeout && !timeout.pingAcked && timeout.txSubmitted);
  assert(!timeout.rttValid && !timeout.uplinkRssiValid && !timeout.downlinkRssiValid);
  e.network.dropPongs = false;
  e.run(15005, 21000); e.survey.requestStop(); e.run(21005, 22000);
  assert(e.observed.samples.size() == 2 && e.survey.stopped());
  const Sample& good = e.observed.samples[1];
  assert(good.result == Result::Success && good.pingAcked && good.uplinkRssiValid);
  assert(!good.downlinkRssiValid && e.survey.linkState() == LinkState::Up);
}

static void testStatusExchange() {
  Experiment e(true,true,true,true,true,true);
  e.responder.setStatus(12345,true);
  assert(e.survey.start(0,789));
  e.run(0,9000);
  assert(e.observed.samples.size()==1);
  const auto& first=e.observed.samples[0];
  assert(first.result==Result::Success && first.fixedStatusValid);
  assert(first.fixedBootId==12345 && first.fixedKeepAlive && first.uplinkRssiDbm==-90 && first.downlinkRssiDbm==-77);
  assert(e.network.transmissions.size()==2);
  assert(e.network.transmissions[0].packet.payload[2]==kPingStatus);
  assert(e.network.transmissions[1].packet.payloadLength==kStatusAckBytes);
  e.responder.setStatus(54321,false);
  e.run(9005,19000);
  assert(e.observed.samples.size()==2);
  const auto& second=e.observed.samples[1];
  assert(second.result==Result::Success && second.fixedBootId==54321);
  assert(second.fixedUptimeS>=10 && !second.fixedKeepAlive);
  e.network.dropPongs=true;
  e.run(19005,35000);
  assert(e.observed.samples.size()==3 && !e.observed.samples[2].fixedStatusValid);
  assert(e.observed.samples[2].result==Result::Timeout);
}
int main() {
  testFourPacketExchange();
  testContinuousAndDuplicatePongs();
  testLossAndLocalBackpressure();
  testTransparentAndIndependentRssi();
  testPartialReceiveRecoveryBeforeNextSurvey();
  testCompactExchange();
  testCompactTimeoutAndRecovery();
  testStatusExchange();
  puts("E220 integration: 8 suites passed (4/2-packet UART, pacing, loss/stop, modes/RSSI, resync, recovery).");
  return 0;
}
