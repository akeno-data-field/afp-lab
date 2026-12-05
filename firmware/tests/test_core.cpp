#include <AFPCore.h>
#include <AFPFieldSurvey.h>

#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>

using namespace afp;
using namespace afp::survey;

struct WireFrame {
  std::vector<uint8_t> bytes;
  uint16_t destination;
  uint64_t atMs;
};

struct FakeRadio : Radio {
  RadioSendResult result;
  size_t limit;
  uint64_t lastSentMs;
  uint32_t gapMs;
  bool sentBefore;
  std::vector<WireFrame> frames;
  FakeRadio() : result(RadioSendResult::Accepted), limit(29), lastSentMs(0),
                gapMs(0), sentBefore(false) {}
  RadioSendResult trySend(const uint8_t* bytes, size_t length, uint16_t dst,
                          uint64_t nowMs) override {
    if (length > limit) return RadioSendResult::Error;
    if (sentBefore && nowMs - lastSentMs < gapMs) return RadioSendResult::Busy;
    if (result != RadioSendResult::Accepted) return result;
    WireFrame frame = {std::vector<uint8_t>(bytes, bytes + length), dst, nowMs};
    frames.push_back(frame);
    lastSentMs = nowMs;
    sentBefore = true;
    return result;
  }
  size_t maxFrameBytes() const override { return limit; }
};

struct NodeSink : NodeListener {
  std::vector<Packet> delivered;
  std::vector<NodeEvent> events;
  void onData(const Packet& packet, const RxMetadata&) override {
    delivered.push_back(packet);
  }
  void onNodeEvent(const NodeEvent& event) override { events.push_back(event); }
};

struct SurveySink : SurveyListener {
  std::vector<Sample> samples;
  std::vector<LinkState> links;
  std::vector<NodeEvent> events;
  void onSample(const Sample& sample) override { samples.push_back(sample); }
  void onLinkChanged(LinkState, LinkState current, uint64_t) override {
    links.push_back(current);
  }
  void onNodeEvent(const NodeEvent& event) override { events.push_back(event); }
};

static NodeConfig nodeConfig(uint16_t id, uint32_t seed = 100) {
  NodeConfig config;
  config.address = id;
  config.initialSequence = seed;
  return config;
}

static std::vector<uint8_t> encode(const Packet& p) {
  uint8_t bytes[kMaxFrameBytes];
  size_t length = 0;
  assert(Codec::encode(p, bytes, sizeof(bytes), length));
  return std::vector<uint8_t>(bytes, bytes + length);
}

static void deliver(Node& node, const Packet& p, uint64_t atMs,
                     bool rssiValid = true, int16_t rssi = -88) {
  const std::vector<uint8_t> bytes = encode(p);
  node.receive(bytes.data(), bytes.size(), rssiValid, rssi, atMs);
}

static Packet decoded(const WireFrame& frame) {
  Packet packet;
  assert(Codec::decode(frame.bytes.data(), frame.bytes.size(), packet));
  return packet;
}

static void write32(uint8_t* p, uint32_t v) {
  p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v;
}

static Packet pong(uint16_t src, uint32_t headerSeq, uint32_t session,
                   uint32_t requestSeq, bool rssiValid = true) {
  Packet p;
  p.src = src; p.dst = 2; p.seq = headerSeq;
  p.payloadLength = kPongBytes;
  p.payload[0] = kAppId; p.payload[1] = kAppVersion; p.payload[2] = kPong;
  write32(p.payload + 3, session); write32(p.payload + 7, requestSeq);
  p.payload[11] = rssiValid ? 1 : 0;
  p.payload[12] = 0xff; p.payload[13] = 0xa6;  // -90 dBm
  return p;
}

static GnssFix freshFix(uint64_t atMs) {
  GnssFix fix;
  fix.locationValid = fix.utcValid = fix.altitudeValid = true;
  fix.speedValid = fix.satellitesValid = true;
  fix.latitude = 0.125; fix.longitude = -0.25;  // Synthetic, not a private location.
  fix.altitudeM = 100; fix.speedKmh = 20; fix.satellites = 12;
  fix.capturedMs = atMs; fix.ageMs = 50;
  strcpy(fix.utc, "2026-01-01T00:00:00Z");
  return fix;
}

static void testCodec() {
  Packet p;
  p.kind = kData; p.src = 0x1234; p.dst = 0xabcd;
  p.seq = 0x01020304; p.ttl = 1; p.payloadLength = 3;
  p.payload[0] = 0x00; p.payload[1] = 0xff; p.payload[2] = 0x7f;
  const uint8_t expected[] = {1,1,0x12,0x34,0xab,0xcd,1,2,3,4,1,0,3,0,0xff,0x7f};
  const std::vector<uint8_t> bytes = encode(p);
  assert(bytes.size() == sizeof(expected));
  assert(!memcmp(bytes.data(), expected, sizeof(expected)));
  Packet read;
  assert(Codec::decode(bytes.data(), bytes.size(), read));
  assert(read.src == p.src && read.dst == p.dst && read.seq == p.seq);
  assert(read.payloadLength == 3 && !memcmp(p.payload, read.payload, 3));
  for (size_t n = 0; n < bytes.size(); ++n)
    assert(!Codec::decode(bytes.data(), n, read));
  std::vector<uint8_t> bad = bytes;
  bad[0] = 2; assert(!Codec::decode(bad.data(), bad.size(), read));
  bad = bytes; bad[1] = 3; assert(!Codec::decode(bad.data(), bad.size(), read));
  bad = bytes; bad[11] = 0xff; bad[12] = 0xff;
  assert(!Codec::decode(bad.data(), bad.size(), read));
  bad = bytes; bad.push_back(0); assert(!Codec::decode(bad.data(), bad.size(), read));
  size_t size = 123;
  uint8_t tooSmall[12];
  assert(!Codec::encode(p, tooSmall, sizeof(tooSmall), size) && size == 0);
  p.payloadLength = kMaxPayloadBytes;
  for (size_t i = 0; i < kMaxPayloadBytes; ++i) p.payload[i] = static_cast<uint8_t>(i);
  assert(encode(p).size() == kMaxFrameBytes);
  p.payloadLength = kMaxPayloadBytes + 1;
  uint8_t output[kMaxFrameBytes];
  assert(!Codec::encode(p, output, sizeof(output), size));
  // Malformed UART bytes must not cause bounds violations under sanitizers.
  uint32_t random = 17;
  for (size_t trial = 0; trial < 2000; ++trial) {
    uint8_t fuzz[201];
    for (size_t i = 0; i < sizeof(fuzz); ++i) {
      random = random * 1664525U + 1013904223U;
      fuzz[i] = static_cast<uint8_t>(random >> 24);
    }
    Codec::decode(fuzz, trial % sizeof(fuzz), read);
  }
}

static void testNodeBoundsAndIdentity() {
  FakeRadio radio;
  NodeConfig config = nodeConfig(1);
  config.queueLifetimeMs = 1000; config.dedupLifetimeMs = 500;
  Node node(radio, config);
  NodeSink sink; node.setListener(&sink);
  uint32_t seq;
  const uint8_t payload[] = {0,1};
  for (size_t i = 0; i < Node::kQueueCapacity - 2; ++i)
    assert(node.sendData(2, payload, sizeof(payload), 0, seq));
  assert(!node.sendData(2, payload, sizeof(payload), 0, seq));
  assert(node.queued() == Node::kQueueCapacity - 2);
  assert(!node.sendData(0xffff, payload, sizeof(payload), 0, seq));
  radio.result = RadioSendResult::Busy;
  node.update(999); assert(node.queued() == 6);
  node.update(1000); assert(node.queued() == 0 && node.pendingAcks() == 0);
  Packet incoming;
  incoming.src = 2; incoming.dst = 1; incoming.seq = 987;
  deliver(node, incoming, 1100); deliver(node, incoming, 1101);
  assert(sink.delivered.size() == 1 && node.queued() == 1);
  incoming.dst = 3; deliver(node, incoming, 1102);
  assert(sink.delivered.size() == 1);
  incoming.dst = 1; incoming.ttl = 0; deliver(node, incoming, 1103);
  assert(sink.delivered.size() == 1);
  incoming.ttl = 1; deliver(node, incoming, 1700);
  assert(sink.delivered.size() == 2);  // Bounded duplicate window is explicit.
}

static void testAckMatchingAndExpiry() {
  FakeRadio radio;
  NodeConfig config = nodeConfig(2);
  config.ackTimeoutMs = 1000;
  Node node(radio, config); NodeSink sink; node.setListener(&sink);
  uint32_t seq;
  assert(node.sendData(1, 0, 0, 0, seq)); node.update(0);
  assert(radio.frames.back().destination == kBroadcast);
  assert(decoded(radio.frames.back()).dst == 1);
  assert(node.pendingAcks() == 1);
  Packet ack; ack.kind = kAck; ack.dst = 2; ack.src = 3; ack.seq = seq;
  deliver(node, ack, 1); assert(node.pendingAcks() == 1);
  ack.src = 1; ack.seq = seq + 1;
  deliver(node, ack, 2); assert(node.pendingAcks() == 1);
  ack.seq = seq; deliver(node, ack, 3); assert(node.pendingAcks() == 0);
  assert(node.sendData(1, 0, 0, 10, seq)); node.update(10);
  node.update(1010); assert(node.pendingAcks() == 0);
}

static void drain(FakeRadio& radio, size_t& offset, Node& receiver,
                   uint64_t nowMs, bool drop = false) {
  while (offset < radio.frames.size()) {
    const WireFrame& frame = radio.frames[offset++];
    if (!drop) receiver.receive(frame.bytes.data(), frame.bytes.size(), true, -88, nowMs);
  }
}

static void testFourPacketIntegrationAndPacing() {
  FakeRadio mobileRadio, fixedRadio;
  mobileRadio.gapMs = fixedRadio.gapMs = 5000;
  Node mobile(mobileRadio, nodeConfig(2, 500));
  Node fixed(fixedRadio, nodeConfig(1, 1000));
  SurveyConfig config; SurveySink sink;
  SurveyEngine engine(mobile, config, sink);
  Responder responder(fixed, 2);
  assert(engine.start(0, 0x11223344));
  size_t mobileOffset = 0, fixedOffset = 0;
  for (uint64_t now = 0; now <= 130000; now += 10) {
    engine.update(now, freshFix(now));
    mobile.update(now); drain(mobileRadio, mobileOffset, fixed, now + 1);
    fixed.update(now); drain(fixedRadio, fixedOffset, mobile, now + 1);
    if (now == 110000) engine.requestStop();
  }
  assert(engine.stopped());
  assert(sink.samples.size() >= 9 && sink.samples.size() <= 12);
  assert(engine.statistics().timeouts == 0 && engine.statistics().txErrors == 0);
  assert(engine.statistics().successes == sink.samples.size());
  assert(mobileRadio.frames.size() == sink.samples.size() * 2);
  assert(fixedRadio.frames.size() == sink.samples.size() * 2);
  for (size_t i = 0; i < fixedRadio.frames.size(); i += 2) {
    assert(fixedRadio.frames[i].destination == kBroadcast);
    assert(fixedRadio.frames[i + 1].destination == kBroadcast);
    assert(decoded(fixedRadio.frames[i]).kind == kAck);
    assert(decoded(fixedRadio.frames[i + 1]).kind == kData);
    assert(fixedRadio.frames[i + 1].atMs - fixedRadio.frames[i].atMs >= 5000);
  }
  for (size_t i = 0; i < sink.samples.size(); ++i) {
    const Sample& sample = sink.samples[i];
    assert(sample.result == Result::Success && sample.rttMs >= 5000);
    assert(sample.pingAcked && sample.uplinkRssiValid && sample.downlinkRssiValid);
    assert(sample.uplinkRssiDbm == -88 && sample.downlinkRssiDbm == -88);
    assert(sample.fix.locationValid && sample.fix.utcValid);
  }
}

static void testCorrelationTimeoutAndRecovery() {
  FakeRadio radio; Node mobile(radio, nodeConfig(2)); SurveySink sink;
  SurveyConfig config; config.responseTimeoutMs = 500; config.intervalMs = 1000;
  SurveyEngine engine(mobile, config, sink);
  assert(engine.start(0, 1234)); assert(!engine.start(0, 1234));
  engine.update(0, freshFix(0)); mobile.update(0);
  const uint32_t first = decoded(radio.frames[0]).seq;
  deliver(mobile, pong(3, 1, 1234, first), 10);  // Wrong peer.
  deliver(mobile, pong(1, 2, 1235, first), 20); // Wrong session.
  deliver(mobile, pong(1, 3, 1234, first + 1), 30);
  Packet malformed = pong(1, 4, 1234, first); malformed.payload[11] = 2;
  deliver(mobile, malformed, 40);
  Packet ack; ack.kind = kAck; ack.src = 1; ack.dst = 2; ack.seq = first;
  deliver(mobile, ack, 50);  // ACK alone never yields success.
  assert(sink.samples.empty());
  engine.update(500, freshFix(500));
  assert(sink.samples.size() == 1 && sink.samples[0].result == Result::Timeout);
  assert(sink.samples[0].pingAcked && !sink.samples[0].rttValid);
  assert(!sink.samples[0].uplinkRssiValid && engine.linkState() == LinkState::Down);
  // Flush ACKs generated for received DATA packets before the next measurement.
  for (uint64_t now = 501; now < 510; ++now) mobile.update(now);
  engine.update(1000, freshFix(1000)); mobile.update(1000);
  const uint32_t second = decoded(radio.frames.back()).seq;
  deliver(mobile, pong(1, 5, 1234, first), 1010); // Late old PONG cannot match.
  assert(sink.samples.size() == 1);
  const Packet valid = pong(1, 6, 1234, second, false);
  deliver(mobile, valid, 1100, false);
  assert(sink.samples.size() == 2 && sink.samples.back().result == Result::Success);
  assert(!sink.samples.back().uplinkRssiValid && !sink.samples.back().downlinkRssiValid);
  deliver(mobile, valid, 1101);
  assert(sink.samples.size() == 2 && engine.linkState() == LinkState::Up);
  float percent; assert(engine.statistics().successPercent(percent) && percent == 50);
  engine.requestStop(); assert(engine.stopped());
  assert(engine.start(2000, 4321));
  engine.update(2000, freshFix(2000));
  // Drain old ACK before own new PING; sequence correlation stays independent.
  mobile.update(2000); mobile.update(2001);
  deliver(mobile, pong(1, 7, 1234, decoded(radio.frames.back()).seq), 2010);
  assert(engine.statistics().successes == 0);
}

static void testCompactCorrelationAndLegacyAck() {
  FakeRadio radio; Node mobile(radio, nodeConfig(2)); SurveySink sink;
  SurveyConfig cfg; cfg.compactAck = true; cfg.intervalMs = 1000;
  cfg.responseTimeoutMs = 500;
  SurveyEngine engine(mobile, cfg, sink);
  assert(engine.start(0, 4321)); engine.update(0, freshFix(0)); mobile.update(0);
  Packet request = decoded(radio.frames.back());
  assert(request.payload[2] == kPingCompact);
  Packet ack; ack.kind = kAck; ack.src = 1; ack.dst = 2; ack.seq = request.seq;
  deliver(mobile, ack, 10); // Legacy fixed responder cannot complete compact mode.
  assert(sink.samples.empty());
  engine.update(500, freshFix(500));
  assert(sink.samples.size() == 1 && sink.samples[0].pingAcked);
  assert(sink.samples[0].result == Result::Timeout);
  engine.update(1000, freshFix(1000)); mobile.update(1000);
  request = decoded(radio.frames.back());
  Packet reply = pong(1, request.seq, 4321, request.seq);
  reply.kind = kAck; reply.payload[2] = kAckSurvey;
  Packet wrong = reply; wrong.seq++;
  deliver(mobile, wrong, 1010); assert(sink.samples.size() == 1);
  // A legacy DATA PONG is not the compact response.
  deliver(mobile, pong(1, 9999, 4321, request.seq), 1020);
  assert(sink.samples.size() == 1);
  deliver(mobile, reply, 1100, true, -77);
  assert(sink.samples.size() == 2);
  assert(sink.samples.back().result == Result::Success);
  assert(sink.samples.back().pingAcked && sink.samples.back().rttMs == 100);
  assert(sink.samples.back().uplinkRssiDbm == -90 && sink.samples.back().downlinkRssiDbm == -77);
  deliver(mobile, reply, 1101); assert(sink.samples.size() == 2);
  engine.update(2000, freshFix(2000));
  // Prior injected DATA caused a standard ACK; drain it before the PING.
  mobile.update(2000); mobile.update(2001);
  request = decoded(radio.frames.back());
  assert(request.kind == kData);
  reply = pong(1, request.seq, 4322, request.seq); // wrong session, matching AFP ACK
  reply.kind = kAck; reply.payload[2] = kAckSurvey;
  deliver(mobile, reply, 2010); assert(sink.samples.size() == 2);
  engine.update(2500, freshFix(2500));
  assert(sink.samples.size() == 3 && sink.samples.back().result == Result::Timeout);
  assert(sink.samples.back().pingAcked);
  engine.requestStop(); assert(engine.stopped());
}

static void testLocalFailuresStopAndStaleFix() {
  FakeRadio radio; radio.result = RadioSendResult::Busy;
  Node mobile(radio, nodeConfig(2)); SurveySink sink;
  SurveyConfig config; config.responseTimeoutMs = 500;
  SurveyEngine engine(mobile, config, sink);
  engine.start(6000, 77); engine.update(6000, freshFix(0)); mobile.update(6000);
  engine.requestStop(); assert(!engine.stopped());
  engine.update(6500, freshFix(0)); assert(engine.stopped());
  assert(sink.samples.size() == 1 && sink.samples[0].result == Result::TxError);
  assert(!sink.samples[0].fix.locationValid && !sink.samples[0].fix.utcValid);
  assert(mobile.queued() == 0 && mobile.pendingAcks() == 0);
  assert(engine.linkState() == LinkState::Unknown);
  float percent; assert(!engine.statistics().successPercent(percent));
  radio.result = RadioSendResult::Error;
  engine.start(7000, 88); engine.update(7000, freshFix(7000)); mobile.update(7000);
  assert(sink.samples.back().result == Result::TxError);
  engine.requestStop();
  radio.limit = 23;
  engine.start(8000, 99); engine.update(8000, freshFix(8000));
  assert(sink.samples.back().result == Result::TxRejected);
  assert(engine.statistics().completedRadioAttempts() == 0);
  GnssFix utcOnly = freshFix(100);
  utcOnly.locationValid = false;
  GnssFix aged = agedFix(utcOnly, 200, 5000);
  assert(!aged.locationValid && aged.utcValid && aged.ageMs == 150);
  aged = agedFix(utcOnly, UINT64_C(1) << 40, 5000);
  assert(!aged.utcValid && aged.ageMs == UINT32_MAX);
}

static void testDeadlineNoCatchupAndLongRun() {
  FakeRadio radio; Node mobile(radio, nodeConfig(2, UINT32_MAX - 2));
  SurveyConfig config; config.intervalMs = 100; config.responseTimeoutMs = 150;
  SurveySink sink; SurveyEngine engine(mobile, config, sink);
  const uint64_t epoch = (UINT64_C(1) << 32) + 1000;  // Past 32-bit millis wrap.
  engine.start(epoch, 1); engine.update(epoch, freshFix(epoch)); mobile.update(epoch);
  const uint32_t seq = decoded(radio.frames.back()).seq;
  deliver(mobile, pong(1, 500, 1, seq), epoch + 150);
  assert(sink.samples.back().result == Result::Timeout); // Deadline is exclusive.
  engine.update(epoch + 150, freshFix(epoch + 150));
  assert(!engine.pending());  // Missed 100 ms slot skipped, no catch-up burst.
  engine.update(epoch + 200, freshFix(epoch + 200));
  assert(engine.pending()); engine.requestStop();
  engine.update(epoch + 350, freshFix(epoch + 350));
  // New independent nodes, thousands of complete measurements with bounded state.
  FakeRadio mr, fr;
  Node m(mr, nodeConfig(2, UINT32_MAX - 2)), f(fr, nodeConfig(1));
  SurveySink longSink;
  Responder responder(f, 2);
  size_t mo = 0, fo = 0;
  // Keep normal ACK delay; use 1 s interval and 0.9 s timeout.
  SurveyConfig normal; normal.intervalMs = 1000; normal.responseTimeoutMs = 900;
  SurveyEngine longSurvey(m, normal, longSink); longSurvey.start(0, 3);
  for (uint64_t now = 0; now <= 2000000; now += 50) {
    longSurvey.update(now, freshFix(now));
    m.update(now); drain(mr, mo, f, now);
    f.update(now); drain(fr, fo, m, now);
    assert(m.queued() <= Node::kQueueCapacity && f.queued() <= Node::kQueueCapacity);
    assert(m.pendingAcks() <= Node::kPendingCapacity);
  }
  assert(longSurvey.statistics().successes == 2000);
  assert(longSurvey.historyCount() == SurveyEngine::kHistoryCapacity);
  assert(longSurvey.history(0)->startedMs < longSurvey.latest()->startedMs);
  assert(longSurvey.history(SurveyEngine::kHistoryCapacity) == 0);
  const Statistics recent = longSurvey.recentStatistics(2000000, 30000);
  assert(recent.successes == 30 && recent.timeouts == 0);
}

static std::vector<Packet> vectors() {
  std::vector<Packet> packets;
  Packet p;
  p.src = 0x1234; p.dst = 0xabcd; p.seq = 0x01020304; p.ttl = 4;
  const uint8_t data[] = {0, 255, 1, 128, 127};
  p.payloadLength = sizeof(data); memcpy(p.payload, data, sizeof(data));
  packets.push_back(p);
  p.kind = kAck; p.src = 1; p.dst = 2; p.seq = UINT32_MAX; p.ttl = 1; p.payloadLength = 0;
  packets.push_back(p);
  p.kind = kData; p.src = 2; p.dst = 1; p.seq = 0;
  p.payloadLength = kMaxPayloadBytes;
  for (size_t i = 0; i < kMaxPayloadBytes; ++i) p.payload[i] = static_cast<uint8_t>(i);
  packets.push_back(p);
  return packets;
}

int main(int argc, char** argv) {
  if (argc == 2 && !strcmp(argv[1], "--vectors")) {
    const std::vector<Packet> packets = vectors();
    for (size_t i = 0; i < packets.size(); ++i) {
      const std::vector<uint8_t> bytes = encode(packets[i]);
      for (size_t j = 0; j < bytes.size(); ++j) printf("%02x", bytes[j]);
      printf("\n");
    }
    return 0;
  }
  if (argc == 3 && !strcmp(argv[1], "--roundtrip")) {
    const std::string hex(argv[2]);
    if (hex.size() % 2 || hex.size() > kMaxFrameBytes * 2) return 2;
    std::vector<uint8_t> bytes;
    for (size_t i = 0; i < hex.size(); i += 2) {
      char pair[3] = {hex[i], hex[i + 1], 0}; char* end = 0;
      const unsigned long v = strtoul(pair, &end, 16);
      if (*end) return 2;
      bytes.push_back(static_cast<uint8_t>(v));
    }
    Packet p;
    if (!Codec::decode(bytes.data(), bytes.size(), p)) return 2;
    const std::vector<uint8_t> encoded = encode(p);
    for (size_t i = 0; i < encoded.size(); ++i) printf("%02x", encoded[i]);
    printf("\n"); return 0;
  }
  testCodec();
  testNodeBoundsAndIdentity();
  testAckMatchingAndExpiry();
  testFourPacketIntegrationAndPacing();
  testCorrelationTimeoutAndRecovery();
  testCompactCorrelationAndLegacyAck();
  testLocalFailuresStopAndStaleFix();
  testDeadlineNoCatchupAndLongRun();
  puts("core/survey: 8 suites passed (codec, bounded queues, ACKs, 4-packet pacing, compact correlation, errors, long-run)");
  return 0;
}
