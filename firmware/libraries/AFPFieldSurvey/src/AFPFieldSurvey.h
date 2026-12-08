#pragma once

#include <AFPCore.h>

namespace afp {
namespace survey {

static const uint8_t kAppId = 1;
static const uint8_t kAppVersion = 1;
static const uint8_t kPing = 1;
static const uint8_t kPong = 2;
// Distinct request/response types prevent an old empty ACK from being
// mistaken for a successful compact survey.
static const uint8_t kPingCompact = 3;
static const uint8_t kAckSurvey = 4;
// Opt-in request: old mobile clients still receive the exact v0.2 ACK.
static const uint8_t kPingStatus = 5;
static const uint8_t kAckStatus = 6;
static const size_t kStatusAckBytes = 16;
enum class UtcSource : uint8_t { Unknown, GnssAnchored, Holdover };
const char* utcSourceName(UtcSource source);
static const size_t kPingBytes = 11;
static const size_t kPongBytes = 14;

// Each field has its own validity. UTC is the GNSS fix's UTC timestamp, not
// synthesized from host uptime. CapturedMs allows the consumer to age the fix.
struct GnssFix {
  bool locationValid, utcValid, altitudeValid, speedValid, satellitesValid;
  double latitude, longitude;
  float altitudeM, speedKmh;
  uint16_t satellites;
  uint32_t ageMs;
  uint64_t capturedMs;
  char utc[25];
  UtcSource utcSource;
  uint32_t utcSyncAgeMs;
  GnssFix();
};

enum class Result : uint8_t { Success, Timeout, TxRejected, TxError };
enum class LinkState : uint8_t { Unknown, Up, Down };

struct Sample {
  uint32_t sessionId;
  uint16_t nodeId, peerId;
  uint32_t seq;
  uint64_t startedMs, completedMs;
  GnssFix fix;
  bool uplinkRssiValid, downlinkRssiValid, rttValid;
  int16_t uplinkRssiDbm, downlinkRssiDbm;
  uint32_t rttMs;
  bool fixedStatusValid;
  uint32_t fixedBootId, fixedUptimeS;
  bool fixedKeepAlive;
  // TailBat has no battery voltage sensor; CSV leaves fixed_battery_mv blank.
  bool pingAcked;
  bool txSubmitted;
  Result result;
  Sample();
};

struct Statistics {
  uint32_t attempts, successes, timeouts, txRejected, txErrors;
  Statistics();
  uint32_t completedRadioAttempts() const { return successes + timeouts; }
  // Returns false when no completed host-submitted measurement exists.
  bool successPercent(float& percent) const;
};

struct SurveyConfig {
  uint16_t peerId;
  uint32_t intervalMs;
  uint32_t responseTimeoutMs;
  uint32_t maxFixAgeMs;
  bool compactAck;  // Default false for existing host tests/clients.
  bool requestStatus; // Opt-in; requires v0.3 responder.
  SurveyConfig();
};

class SurveyListener {
 public:
  virtual ~SurveyListener() {}
  virtual void onSample(const Sample& sample) = 0;
  virtual void onLinkChanged(LinkState, LinkState, uint64_t) {}
  virtual void onNodeEvent(const NodeEvent&) {}
};

class SurveyEngine : public NodeListener {
 public:
  static const size_t kHistoryCapacity = 64;
  SurveyEngine(Node& node, const SurveyConfig& config, SurveyListener& listener);
  // Session IDs should be random per recording. Start resets only survey stats.
  bool start(uint64_t nowMs, uint32_t sessionId);
  // Stops new requests; existing request finishes normally (response/timeout).
  void requestStop();
  void update(uint64_t nowMs, const GnssFix& latestFix, bool allowNew = true);
  // Local adapter fault: unknown RF outcome, excluded from delivery denominator.
  void abortLocal(uint64_t nowMs);
  bool running() const { return running_; }
  bool pending() const { return pending_; }
  bool stopped() const { return !running_ && !pending_; }
  uint64_t startedMs() const { return sessionStartedMs_; }
  uint32_t sessionId() const { return sessionId_; }
  const Statistics& statistics() const { return stats_; }
  LinkState linkState() const { return linkState_; }
  const Sample* latest() const;
  size_t historyCount() const { return historyCount_; }
  // Oldest = index 0. History is display-only; listener receives every sample.
  const Sample* history(size_t index) const;
  Statistics recentStatistics(uint64_t nowMs, uint32_t windowMs = 300000) const;
  void onData(const Packet& packet, const RxMetadata& metadata) override;
  void onAck(const Packet& packet, const RxMetadata& metadata) override;
  void onNodeEvent(const NodeEvent& event) override;

 private:
  Node& node_;
  SurveyConfig config_;
  SurveyListener& listener_;
  bool running_, pending_;
  uint32_t sessionId_;
  uint64_t sessionStartedMs_, nextDueMs_;
  Sample active_;
  Statistics stats_;
  LinkState linkState_;
  Sample history_[kHistoryCapacity];
  size_t historyCount_, historyNext_;
  void beginMeasurement(uint64_t nowMs, const GnssFix& fix);
  void complete(Result result, uint64_t nowMs);
  void acceptResponse(const Packet& packet, const RxMetadata& metadata);
};

class Responder : public NodeListener {
 public:
  Responder(Node& node, uint16_t peerId, NodeListener* diagnostics = 0);
  size_t ackPayload(const Packet&, const RxMetadata&, uint8_t*, size_t) override;
  void setStatus(uint32_t bootId, bool keepAlive) {
    bootId_ = bootId; keepAlive_ = keepAlive;
  }
  void onData(const Packet& packet, const RxMetadata& metadata) override;
  void onNodeEvent(const NodeEvent& event) override;
 private:
  Node& node_;
  uint16_t peerId_;
  NodeListener* diagnostics_;
  uint32_t bootId_;
  bool keepAlive_;
};

const char* resultName(Result result);
const char* linkStateName(LinkState state);
GnssFix agedFix(const GnssFix& fix, uint64_t nowMs, uint32_t maxAgeMs);

}  // namespace survey
}  // namespace afp
