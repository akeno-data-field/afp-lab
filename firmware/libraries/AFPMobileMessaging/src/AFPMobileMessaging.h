#pragma once
#include <AFPCore.h>
#include <stdint.h>
#include <stddef.h>

namespace afp { namespace mobilemsg {
constexpr size_t kTextBytes = 48;
constexpr size_t kChunkBytes = 13;
constexpr size_t kHistory = 6;
constexpr size_t kPresetCount = 6;
constexpr size_t kAppPayloadBytes = 19;
constexpr uint64_t kStaleMs = 30000;
constexpr uint64_t kAssemblyTimeoutMs = 45000;
constexpr uint8_t kPositionTag = 0xD1, kPresetTag = 0xD2, kTextTag = 0xD3, kAckTag = 0xD4;
static_assert(kHeaderBytes+kAppPayloadBytes == 32, "bench frame size");
const char* presetText(size_t index);
bool validText(const char* s, size_t len);
size_t utf8Span(const char* s); // valid input only
enum class FixState : uint8_t { Unavailable, Fresh, Stale };
struct Position {
  bool valid = false, simulated = true, altitudeValid = false, timestampValid = false;
  int32_t latE7 = 0, lonE7 = 0;
  int16_t altitudeM = 0;
  uint32_t timestampSec = 0; // simulation clock or UTC epoch; distinguished by simulated
  uint16_t ageSec = 0;       // source age, not synchronized clock
};
class PositionProvider {
 public:
  virtual ~PositionProvider() {}
  virtual Position sample(uint64_t nowMs) const = 0;
};
enum class Scenario : uint8_t { Static, Moving, NoFix, Frozen };
const char* scenarioName(Scenario s);
class SimPositionProvider : public PositionProvider {
 public:
  explicit SimPositionProvider(uint16_t node) : node_(node) {}
  void setScenario(Scenario scenario, uint64_t nowMs);
  Scenario scenario() const { return scenario_; }
  Position sample(uint64_t nowMs) const override;
 private:
  uint16_t node_;
  Scenario scenario_ = Scenario::Static;
  uint64_t changedMs_ = 0;
  Position frozen_;
  Position normal(uint64_t nowMs) const;
};
struct ReceivedPosition {
  Position fix;
  uint64_t arrivalMs = 0;
  bool received = false;
  uint64_t ageMs(uint64_t nowMs) const;
  FixState state(uint64_t nowMs) const;
};
struct Relative {
  bool valid = false, bearingValid = false, altitudeValid = false;
  double distanceM = 0, bearingDeg = 0;
  int32_t altitudeDiffM = 0;
};
Relative relativePosition(const Position& own, const Position& peer);
FixState fixState(const Position& p);
bool encodePosition(const Position& p, uint8_t* out, size_t& n);
bool decodePosition(const uint8_t* data, size_t n, Position& p);

enum class Delivery : uint8_t { Idle, Queued, Submitted, TxDone, Delivered, Unconfirmed, Rejected };
const char* deliveryName(Delivery d);
struct Message {
  bool incoming = false;
  Delivery delivery = Delivery::Idle;
  uint32_t id = 0;
  char text[kTextBytes+1] = {};
  uint8_t tag=0,preset=0,acknowledged=0,fragments=0;
};
struct SessionStats {
  uint32_t receivedMessages = 0, receivedPositions = 0, rejectedFrames = 0;
  uint32_t delivered = 0, unconfirmed = 0, rejected = 0;
  uint32_t messagesDelivered=0,messagesFailed=0;
  bool linkValid = false, rttValid = false;
  float rssi = 0, snr = 0;
  uint64_t rttMs = 0;
};
class Session : public NodeListener {
 public:
  Session(Radio& radio, uint16_t local, uint16_t peer, uint32_t seed);
  bool sendPosition(const Position& p, uint64_t now);
  bool sendPreset(size_t index, uint64_t now);
  bool sendText(const char* text, uint64_t now);
  bool retryMessage(size_t offset,uint64_t now);
  bool messageActive() const {return active()&&type_!=kPositionTag;}
  uint64_t waitDeadline() const {return state_==Delivery::Queued?queuedAt_+15000:submittedAt_+20000;}
  void update(uint64_t now);
  void receive(const uint8_t* bytes, size_t length, bool metricsValid, float rssi, float snr,
               uint64_t now, bool allowData);
  void txDone(const Packet& p);
  void txFault(const Packet& p);
  void disarm();
  void setPositionSharing(bool enabled);
  bool positionSharing() const { return sharing_; }
  bool canArm() const { return !active() && node_.queued()==0; }
  using EventObserver = void (*)(const NodeEvent&, void*);
  void setEventObserver(EventObserver observer,void* context) { observer_=observer;context_=context; }
  uint32_t outgoingId() const { return id_; }
  uint32_t outgoingSequence() const { return seq_; }
  bool active() const;
  Delivery delivery() const { return state_; }
  uint8_t outgoingType() const { return type_; }
  uint8_t acknowledged() const { return acked_; }
  uint8_t fragments() const { return total_; }
  uint16_t local() const { return local_; }
  uint16_t peer() const { return peer_; }
  const ReceivedPosition& remote() const { return remote_; }
  const SessionStats& stats() const { return stats_; }
  size_t messageCount() const { return historyCount_; }
  const Message* message(size_t newestOffset) const;
 private:
  EventObserver observer_=nullptr;
  void* context_=nullptr;
  Radio& radio_;
  const uint16_t local_, peer_;
  Node node_;
  Delivery state_ = Delivery::Idle;
  uint8_t type_ = 0, total_ = 0, acked_ = 0;
  uint32_t id_ = 0, seq_ = 0;
  uint64_t queuedAt_=0;
  uint64_t submittedAt_ = 0, startedAt_ = 0;
  bool advance_ = false, anySubmitted_ = false, sharing_ = false;
  uint8_t outPayload_[kAppPayloadBytes] = {};
  size_t outSize_ = 0, textLen_ = 0;
  char outgoing_[kTextBytes+1] = {};
  ReceivedPosition remote_;
  SessionStats stats_;
  Message history_[kHistory];
  size_t historyNext_ = 0, historyCount_ = 0;
  char partial_[kTextBytes+1] = {};
  size_t partialLen_ = 0;
  uint32_t partialId_ = 0,partialSeq_=0;
  uint32_t receivedIds_[64]={}; uint8_t receivedTags_[64]={}; size_t receivedNext_=0;
  bool remember(uint32_t id,uint8_t tag);
  uint8_t partialNext_ = 0, partialTotal_ = 0;
  uint64_t partialAt_ = 0;
  bool partialActive_ = false;
  bool begin(uint8_t type, uint8_t count, uint64_t now);
  bool queueNext(uint64_t now);
  void finish(Delivery state);
  void updateMessageState();
  void cancelOutgoing();
  void pushMessage(bool incoming, uint32_t id, const char* text, Delivery status,uint8_t tag=0,uint8_t preset=0);
  bool validData(const Packet& p, uint64_t now) const;
  void onData(const Packet&, const RxMetadata&) override;
  size_t ackPayload(const Packet&, const RxMetadata&, uint8_t*, size_t) override;
  void onAck(const Packet&, const RxMetadata&) override;
  void onNodeEvent(const NodeEvent&) override;
};
class Composer {
 public:
  bool japanese() const { return japanese_; }
  bool toggle();
  bool key(char c);
  bool flush();
  bool insertLiteral(const char* s);
  bool replaceLast(const char* s);
  void erase();
  void clear();
  bool setPreset(size_t index);
  int preset() const { return preset_; }
  const char* text() const { return text_; }
  const char* pending() const { return pending_; }
  size_t size() const { return len_; }
 private:
  bool japanese_ = false, doubleN_ = false;
  char text_[kTextBytes+1] = {};
  char pending_[5] = {};
  size_t len_ = 0;
  int preset_ = -1;
  bool append(const char* s);
  bool process(char c);
};
}}
