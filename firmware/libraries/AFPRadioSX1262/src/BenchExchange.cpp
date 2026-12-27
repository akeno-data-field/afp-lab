#include "BenchExchange.h"
#include <string.h>
#include <math.h>

namespace afp { namespace sx1262 {
namespace {
const uint8_t kProbe[] = {0x41, 0x46, 0x50, 0x01};
const uint8_t kResponse[] = {0x41, 0x46, 0x50, 0x02};
NodeConfig configFor(uint16_t local, uint32_t seq) {
  NodeConfig c;
  c.address = local;
  c.initialSequence = seq;
  c.ackDelayMs = 100;
  c.queueLifetimeMs = 15000;
  c.ackTimeoutMs = 20000;
  return c;
}
bool match(const Packet& p, const uint8_t* expected) {
  return p.payloadLength == sizeof(kProbe) && memcmp(p.payload, expected, sizeof(kProbe)) == 0;
}
}
const char* exchangeStateName(ExchangeState s) {
  switch (s) {
    case ExchangeState::Idle: return "IDLE";
    case ExchangeState::Queued: return "QUEUED";
    case ExchangeState::Submitted: return "SUBMITTED";
    case ExchangeState::TxDone: return "TX DONE";
    case ExchangeState::Confirmed: return "ACK RECEIVED";
    case ExchangeState::Unconfirmed: return "UNCONFIRMED";
    case ExchangeState::Rejected: return "TX REJECTED";
  }
  return "UNKNOWN";
}
BenchExchange::BenchExchange(Adapter& radio, uint16_t local, uint16_t peer, uint32_t initial)
    : radio_(radio), local_(local), peer_(peer), node_(radio, configFor(local, initial)) {
  node_.setListener(this);
}
bool BenchExchange::active() const {
  return state_ == ExchangeState::Queued || state_ == ExchangeState::Submitted ||
         state_ == ExchangeState::TxDone;
}
void BenchExchange::fail(ExchangeState s) {
  if (!active()) return;
  state_ = s;
  if (s == ExchangeState::Rejected) ++stats_.rejected;
  else ++stats_.unconfirmed;
}
bool BenchExchange::request(uint64_t now) {
  if (active() || radio_.state() != State::Receiving ||
      local_ == peer_ || local_ == kBroadcast || peer_ == kBroadcast) return false;
  ++stats_.attempts;
  stats_.rttValid = false;
  stats_.metricsValid = false;
  state_ = ExchangeState::Queued;
  // Node emits Queued synchronously. Capture the expected sequence first.
  seq_ = node_.nextSequence();
  if (!node_.sendData(peer_, kProbe, sizeof(kProbe), now, seq_)) {
    fail(ExchangeState::Rejected);
    return false;
  }
  return true;
}
void BenchExchange::update(uint64_t now) { node_.update(now); }
void BenchExchange::receive(const uint8_t* bytes, size_t length, const Reception& rx, uint64_t now) {
  Packet p;
  if (!Codec::decode(bytes, length, p) || p.src != peer_ || p.dst != local_ ||
      p.ttl == 0 || (p.kind == kData ? !match(p,kProbe) : !match(p,kResponse))) {
    ++stats_.invalid; return;
  }
  // Only a matching app probe/response reaches AFPCore, so unsolicited survey
  // traffic cannot cause an automatic ACK. Metrics are recorded on onData/onAck.
  const auto beforeData = stats_.received;
  const auto beforeAck = stats_.confirmed;
  const bool valid = rx.metricsValid && isfinite(rx.rssiDbm) && isfinite(rx.snrDb) &&
                     rx.rssiDbm >= -32768.0f && rx.rssiDbm <= 32767.0f;
  node_.receive(bytes, length, valid,
    valid ? static_cast<int16_t>(rx.rssiDbm) : 0, now);
  if (stats_.received != beforeData || stats_.confirmed != beforeAck) {
    stats_.metricsValid = valid;
    stats_.rssiDbm = rx.rssiDbm; stats_.snrDb = rx.snrDb;
  }
}
void BenchExchange::onData(const Packet&, const RxMetadata&) { ++stats_.received; }
size_t BenchExchange::ackPayload(const Packet&, const RxMetadata&, uint8_t* out, size_t n) {
  if (n < sizeof(kResponse)) return 0;
  memcpy(out, kResponse, sizeof(kResponse));
  return sizeof(kResponse);
}
void BenchExchange::onAck(const Packet& p, const RxMetadata& m) {
  if ((state_ != ExchangeState::Submitted && state_ != ExchangeState::TxDone) ||
      p.seq != seq_ || p.src != peer_ || !match(p,kResponse) ||
      m.receivedMs < submittedAt_) return;
  state_ = ExchangeState::Confirmed;
  ++stats_.confirmed;
  stats_.rttMs = m.receivedMs - submittedAt_;
  stats_.rttValid = true;
}
void BenchExchange::onNodeEvent(const NodeEvent& e) {
  if (e.kind == kAck && e.type == NodeEventType::TxSubmitted) ++stats_.ackSubmitted;
  if (e.kind != kData || e.seq != seq_ || e.src != local_ || e.dst != peer_) return;
  switch (e.type) {
    case NodeEventType::TxSubmitted:
      state_ = ExchangeState::Submitted; submittedAt_ = e.atMs; break;
    case NodeEventType::TxError:
    case NodeEventType::QueueExpired:
    case NodeEventType::SendRejected: fail(ExchangeState::Rejected); break;
    case NodeEventType::AckExpired: fail(ExchangeState::Unconfirmed); break;
    default: break;
  }
}
void BenchExchange::radioEvent(Event e, const Packet& p, uint64_t now) {
  (void)now;
  if (e == Event::TxDone && p.kind == kAck && p.src == local_) ++stats_.ackDone;
  if (p.kind != kData || p.seq != seq_ || p.src != local_ || p.dst != peer_) return;
  if (e == Event::TxDone && state_ == ExchangeState::Submitted) state_ = ExchangeState::TxDone;
  if (e == Event::TxFault && active()) {
    node_.cancelQueuedData(peer_, seq_);
    fail(ExchangeState::Unconfirmed);
  }
}
}}
