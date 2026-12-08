#include "AFPFieldSurvey.h"

#include <string.h>

namespace afp {
namespace survey {
namespace {
void write32(uint8_t* p, uint32_t v) {
  p[0] = static_cast<uint8_t>(v >> 24); p[1] = static_cast<uint8_t>(v >> 16);
  p[2] = static_cast<uint8_t>(v >> 8); p[3] = static_cast<uint8_t>(v);
}
uint32_t read32(const uint8_t* p) {
  return (static_cast<uint32_t>(p[0]) << 24) |
         (static_cast<uint32_t>(p[1]) << 16) |
         (static_cast<uint32_t>(p[2]) << 8) | p[3];
}
void addResult(Statistics& stats, Result result) {
  ++stats.attempts;
  switch (result) {
    case Result::Success: ++stats.successes; break;
    case Result::Timeout: ++stats.timeouts; break;
    case Result::TxRejected: ++stats.txRejected; break;
    case Result::TxError: ++stats.txErrors; break;
  }
}
bool appPacket(const Packet& p, uint8_t type, size_t expectedSize, uint8_t kind = kData) {
  return p.kind == kind && p.payloadLength == expectedSize &&
         p.payload[0] == kAppId && p.payload[1] == kAppVersion &&
         p.payload[2] == type;
}
void responsePayload(const Packet& p, const RxMetadata& meta, uint8_t type, uint8_t* out) {
  out[0] = kAppId; out[1] = kAppVersion; out[2] = type;
  memcpy(out + 3, p.payload + 3, 8);
  out[11] = meta.rssiValid ? 1 : 0;
  const uint16_t rssi = static_cast<uint16_t>(meta.rssiValid ? meta.rssiDbm : 0);
  out[12] = static_cast<uint8_t>(rssi >> 8);
  out[13] = static_cast<uint8_t>(rssi);
}
}  // namespace

GnssFix::GnssFix()
    : locationValid(false), utcValid(false), altitudeValid(false),
      speedValid(false), satellitesValid(false), latitude(0), longitude(0),
      altitudeM(0), speedKmh(0), satellites(0), ageMs(UINT32_MAX), capturedMs(0) {
  memset(utc, 0, sizeof(utc));
  utcSource = UtcSource::Unknown; utcSyncAgeMs = UINT32_MAX;
}

Sample::Sample()
    : sessionId(0), nodeId(0), peerId(0), seq(0), startedMs(0), completedMs(0),
      uplinkRssiValid(false), downlinkRssiValid(false), rttValid(false),
      uplinkRssiDbm(0), downlinkRssiDbm(0), rttMs(0), fixedStatusValid(false), fixedBootId(0), fixedUptimeS(0),
      fixedKeepAlive(false), pingAcked(false),
      txSubmitted(false), result(Result::TxError) {}

Statistics::Statistics()
    : attempts(0), successes(0), timeouts(0), txRejected(0), txErrors(0) {}

bool Statistics::successPercent(float& percent) const {
  const uint32_t n = completedRadioAttempts();
  if (!n) { percent = 0; return false; }
  percent = 100.0f * static_cast<float>(successes) / static_cast<float>(n);
  return true;
}

SurveyConfig::SurveyConfig()
    : peerId(1), intervalMs(10000), responseTimeoutMs(15000), maxFixAgeMs(5000), compactAck(false), requestStatus(false) {}

GnssFix agedFix(const GnssFix& fix, uint64_t nowMs, uint32_t maxAgeMs) {
  GnssFix out = fix;
  const uint64_t elapsed = nowMs >= fix.capturedMs ? nowMs - fix.capturedMs : 0;
  const uint64_t age = static_cast<uint64_t>(fix.ageMs) + elapsed;
  out.ageMs = age >= UINT32_MAX ? UINT32_MAX : static_cast<uint32_t>(age);
  out.capturedMs = nowMs;
  out.utc[sizeof(out.utc) - 1] = '\0';
  if (out.ageMs > maxAgeMs) {
    out.locationValid = out.altitudeValid = false;
    if (out.utcSource == UtcSource::Unknown) out.utcValid = false;
    out.speedValid = out.satellitesValid = false;
  }
  // A fresh UTC observation may remain valid without a position fix.
  if (elapsed > maxAgeMs) out.utcValid = false; // Do not reuse an old snapshot.
  if (!out.utcValid) {
    out.utc[0] = '\0'; out.utcSource = UtcSource::Unknown; out.utcSyncAgeMs = UINT32_MAX;
  }
  return out;
}

SurveyEngine::SurveyEngine(Node& node, const SurveyConfig& config,
                           SurveyListener& listener)
    : node_(node), config_(config), listener_(listener), running_(false),
      pending_(false), sessionId_(0), sessionStartedMs_(0), nextDueMs_(0),
      linkState_(LinkState::Unknown), historyCount_(0), historyNext_(0) {
  if (!config_.intervalMs) config_.intervalMs = 10000;
  if (!config_.responseTimeoutMs) config_.responseTimeoutMs = 15000;
  node_.setListener(this);
}

bool SurveyEngine::start(uint64_t nowMs, uint32_t sessionId) {
  if (running_ || pending_ || !sessionId) return false;
  sessionId_ = sessionId;
  sessionStartedMs_ = nextDueMs_ = nowMs;
  stats_ = Statistics();
  historyCount_ = historyNext_ = 0;
  linkState_ = LinkState::Unknown;
  running_ = true;
  return true;
}

void SurveyEngine::requestStop() { running_ = false; }

void SurveyEngine::beginMeasurement(uint64_t nowMs, const GnssFix& fix) {
  active_ = Sample();
  active_.sessionId = sessionId_;
  active_.nodeId = node_.address();
  active_.peerId = config_.peerId;
  active_.startedMs = nowMs;
  active_.fix = agedFix(fix, nowMs, config_.maxFixAgeMs);
  active_.seq = node_.nextSequence();
  uint8_t payload[kPingBytes] = {kAppId, kAppVersion, config_.compactAck ? (config_.requestStatus ? kPingStatus : kPingCompact) : kPing};
  write32(payload + 3, sessionId_);
  write32(payload + 7, active_.seq);
  pending_ = true;
  nextDueMs_ = nowMs + config_.intervalMs;
  if (!node_.sendData(config_.peerId, payload, sizeof(payload), nowMs, active_.seq))
    complete(Result::TxRejected, nowMs);
}

void SurveyEngine::update(uint64_t nowMs, const GnssFix& fix, bool allowNew) {
  if (pending_ && nowMs - active_.startedMs >= config_.responseTimeoutMs)
    complete(active_.txSubmitted ? Result::Timeout : Result::TxError, nowMs);
  if (allowNew && running_ && !pending_ && nowMs >= nextDueMs_) beginMeasurement(nowMs, fix);
}

void SurveyEngine::abortLocal(uint64_t nowMs) {
  if (pending_) complete(Result::TxError, nowMs);
}

void SurveyEngine::complete(Result result, uint64_t nowMs) {
  if (!pending_) return;
  active_.result = result;
  active_.completedMs = nowMs;
  pending_ = false;
  // Do not send an expired PING after the sample has been finalized.
  if (result != Result::Success) node_.cancelQueuedData(config_.peerId, active_.seq);
  if (nowMs >= nextDueMs_) {
    // Skip missed slots; never produce a burst to catch up after a late poll.
    nextDueMs_ += ((nowMs - nextDueMs_) / config_.intervalMs + 1) * config_.intervalMs;
  }
  addResult(stats_, result);
  history_[historyNext_] = active_;
  historyNext_ = (historyNext_ + 1) % kHistoryCapacity;
  if (historyCount_ < kHistoryCapacity) ++historyCount_;
  LinkState next = linkState_;
  if (result == Result::Success) next = LinkState::Up;
  else if (result == Result::Timeout) next = LinkState::Down;
  listener_.onSample(active_);
  if (next != linkState_) {
    const LinkState previous = linkState_;
    linkState_ = next;
    listener_.onLinkChanged(previous, next, nowMs);
  }
}

void SurveyEngine::onData(const Packet& p, const RxMetadata& meta) {
  if (!config_.compactAck && appPacket(p, kPong, kPongBytes)) acceptResponse(p, meta);
}

void SurveyEngine::onAck(const Packet& p, const RxMetadata& meta) {
  if (config_.compactAck && p.seq == active_.seq &&
      (config_.requestStatus ? appPacket(p, kAckStatus, kStatusAckBytes, kAck) :
                               appPacket(p, kAckSurvey, kPongBytes, kAck))) acceptResponse(p, meta);
}

void SurveyEngine::acceptResponse(const Packet& p, const RxMetadata& meta) {
  if (!pending_ || !active_.txSubmitted || p.src != config_.peerId ||
      read32(p.payload + 3) != sessionId_)
    return;
  const bool status = p.payloadLength == kStatusAckBytes && p.payload[2] == kAckStatus;
  if (status ? (p.payload[7] > 3 || p.seq != active_.seq) :
      (p.payload[11] > 1 || read32(p.payload + 7) != active_.seq)) return;
  if (meta.receivedMs - active_.startedMs >= config_.responseTimeoutMs) {
    complete(Result::Timeout, meta.receivedMs);
    return;
  }
  const uint16_t rawRssi = static_cast<uint16_t>(
      (static_cast<uint16_t>(p.payload[12]) << 8) | p.payload[13]);
  const int32_t signedRssi = rawRssi >= 0x8000 ? static_cast<int32_t>(rawRssi) - 65536 : rawRssi;
  active_.uplinkRssiValid = status ? (p.payload[7] & 1) != 0 : p.payload[11] != 0;
  active_.uplinkRssiDbm = status ? static_cast<int16_t>(static_cast<int>(p.payload[8]) - 256) : static_cast<int16_t>(signedRssi);
  active_.downlinkRssiValid = meta.rssiValid;
  active_.downlinkRssiDbm = meta.rssiDbm;
  active_.rttMs = static_cast<uint32_t>(meta.receivedMs - active_.startedMs);
  active_.rttValid = true;
  if (status) {
    active_.fixedBootId = read32(p.payload + 9);
    active_.fixedUptimeS = (static_cast<uint32_t>(p.payload[13]) << 16) |
                           (static_cast<uint32_t>(p.payload[14]) << 8) | p.payload[15];
    active_.fixedKeepAlive = (p.payload[7] & 2) != 0;
    active_.fixedStatusValid = active_.fixedBootId != 0;
  }
  complete(Result::Success, meta.receivedMs);
}

void SurveyEngine::onNodeEvent(const NodeEvent& event) {
  listener_.onNodeEvent(event);
  if (!pending_ || event.seq != active_.seq) return;
  if (event.type == NodeEventType::AckReceived && event.src == config_.peerId &&
      event.dst == node_.address()) active_.pingAcked = true;
  if (event.kind != kData || event.src != node_.address() || event.dst != config_.peerId)
    return;
  if (event.type == NodeEventType::TxSubmitted) active_.txSubmitted = true;
  else if (event.type == NodeEventType::TxError || event.type == NodeEventType::QueueExpired)
    complete(Result::TxError, event.atMs);
}

const Sample* SurveyEngine::latest() const {
  return historyCount_ ? &history_[(historyNext_ + kHistoryCapacity - 1) % kHistoryCapacity] : 0;
}

const Sample* SurveyEngine::history(size_t index) const {
  if (index >= historyCount_) return 0;
  return &history_[(historyNext_ + kHistoryCapacity - historyCount_ + index) % kHistoryCapacity];
}

Statistics SurveyEngine::recentStatistics(uint64_t nowMs, uint32_t windowMs) const {
  Statistics stats;
  for (size_t i = 0; i < historyCount_; ++i) {
    const Sample* sample = history(i);
    if (sample->startedMs <= nowMs && nowMs - sample->startedMs <= windowMs)
      addResult(stats, sample->result);
  }
  return stats;
}

Responder::Responder(Node& node, uint16_t peerId, NodeListener* diagnostics)
    : node_(node), peerId_(peerId), diagnostics_(diagnostics), bootId_(0), keepAlive_(false) {
  node_.setListener(this);
}

size_t Responder::ackPayload(const Packet& p, const RxMetadata& meta, uint8_t* out, size_t cap) {
  if (p.src != peerId_) return 0;
  if (appPacket(p, kPingCompact, kPingBytes) && cap >= kPongBytes &&
      read32(p.payload + 7) == p.seq) {
    responsePayload(p, meta, kAckSurvey, out);
    return kPongBytes;
  }
  if (!appPacket(p, kPingStatus, kPingBytes) || cap < kStatusAckBytes ||
      read32(p.payload + 7) != p.seq) return 0;
  // New layout fits 29 AFP bytes plus 3-byte fixed-address prefix.
  out[0] = kAppId; out[1] = kAppVersion; out[2] = kAckStatus;
  memcpy(out + 3, p.payload + 3, 4); // session ID; sequence lives in AFP header
  const bool validRssi = meta.rssiValid && meta.rssiDbm >= -256 && meta.rssiDbm <= -1;
  out[7] = (validRssi ? 1 : 0) | (keepAlive_ ? 2 : 0);
  out[8] = validRssi ? static_cast<uint8_t>(meta.rssiDbm + 256) : 0;
  write32(out + 9, bootId_);
  const uint64_t seconds = meta.receivedMs / 1000ULL;
  const uint32_t uptime = seconds > 0xffffffULL ? 0xffffffU : static_cast<uint32_t>(seconds);
  out[13] = static_cast<uint8_t>(uptime >> 16);
  out[14] = static_cast<uint8_t>(uptime >> 8); out[15] = static_cast<uint8_t>(uptime);
  return kStatusAckBytes;
}

void Responder::onData(const Packet& p, const RxMetadata& meta) {
  if (diagnostics_) diagnostics_->onData(p, meta);
  if (p.src != peerId_ || !appPacket(p, kPing, kPingBytes) ||
      read32(p.payload + 7) != p.seq) return;
  uint8_t pong[kPongBytes];
  responsePayload(p, meta, kPong, pong);
  uint32_t seq = 0;
  node_.sendData(p.src, pong, sizeof(pong), meta.receivedMs, seq);
}

void Responder::onNodeEvent(const NodeEvent& event) {
  if (diagnostics_) diagnostics_->onNodeEvent(event);
}

const char* utcSourceName(UtcSource source) {
  switch (source) {
    case UtcSource::GnssAnchored: return "gnss_anchored";
    case UtcSource::Holdover: return "holdover";
    default: return "unknown";
  }
}

const char* resultName(Result result) {
  switch (result) {
    case Result::Success: return "SUCCESS";
    case Result::Timeout: return "TIMEOUT";
    case Result::TxRejected: return "TX_REJECTED";
    case Result::TxError: return "TX_ERROR";
  }
  return "UNKNOWN";
}

const char* linkStateName(LinkState state) {
  switch (state) {
    case LinkState::Unknown: return "UNKNOWN";
    case LinkState::Up: return "UP";
    case LinkState::Down: return "DOWN";
  }
  return "UNKNOWN";
}

}  // namespace survey
}  // namespace afp
