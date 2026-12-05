#pragma once

#include <stddef.h>
#include <stdint.h>

// Portable host logic. No Arduino, radio-module internals or RF timing oracle.
namespace afp {

static const uint8_t kWireVersion = 1;
static const uint8_t kData = 1;
static const uint8_t kAck = 2;
static const uint16_t kBroadcast = 0xffff;
static const size_t kHeaderBytes = 13;
static const size_t kMaxFrameBytes = 200;
static const size_t kMaxPayloadBytes = kMaxFrameBytes - kHeaderBytes;

struct Packet {
  uint8_t kind;
  uint16_t src;
  uint16_t dst;
  uint32_t seq;
  uint8_t ttl;
  uint16_t payloadLength;
  uint8_t payload[kMaxPayloadBytes];
  Packet();
};

class Codec {
 public:
  static bool encode(const Packet& packet, uint8_t* out, size_t capacity,
                     size_t& length);
  static bool decode(const uint8_t* bytes, size_t length, Packet& out);
};

enum class RadioSendResult : uint8_t { Accepted, Busy, Error };

class Radio {
 public:
  virtual ~Radio() {}
  // Accepted describes host/UART admission, never RF completion or delivery.
  virtual RadioSendResult trySend(const uint8_t* bytes, size_t length,
                                  uint16_t linkDestination,
                                  uint64_t nowMs) = 0;
  virtual size_t maxFrameBytes() const = 0;
};

struct RxMetadata {
  bool rssiValid;
  int16_t rssiDbm;
  uint64_t receivedMs;
};

enum class NodeEventType : uint8_t {
  Queued, SendRejected, TxSubmitted, TxError, QueueExpired, AckReceived, AckExpired,
  Duplicate, InvalidFrame, ForeignFrame, AckQueueFull
};

struct NodeEvent {
  NodeEventType type;
  uint8_t kind;
  uint16_t src;
  uint16_t dst;
  uint32_t seq;
  uint64_t atMs;
};

class NodeListener {
 public:
  virtual ~NodeListener() {}
  virtual void onData(const Packet& packet, const RxMetadata& metadata) = 0;
  // Optional application-provided ACK payload, bounded by the radio limit.
  // Default is the original empty ACK. No application work is required.
  virtual size_t ackPayload(const Packet&, const RxMetadata&, uint8_t*, size_t) { return 0; }
  // Called only for a matching, outstanding, submitted DATA packet.
  virtual void onAck(const Packet&, const RxMetadata&) {}
  virtual void onNodeEvent(const NodeEvent&) {}
};

struct NodeConfig {
  uint16_t address;
  // E220 link address is independent of the final AFP destination. Broadcast
  // matches the Python baseline and does not require module addresses 1/2.
  uint16_t linkDestination;
  uint32_t initialSequence;  // Randomized once per boot by the board sketch.
  uint32_t ackDelayMs;
  uint32_t queueLifetimeMs;
  uint32_t ackTimeoutMs;
  uint32_t dedupLifetimeMs;
  NodeConfig();
};

class Node {
 public:
  static const size_t kQueueCapacity = 8;
  static const size_t kPendingCapacity = 8;
  static const size_t kSeenCapacity = 64;

  Node(Radio& radio, const NodeConfig& config);
  void setListener(NodeListener* listener) { listener_ = listener; }
  uint16_t address() const { return config_.address; }
  uint32_t nextSequence() const { return sequence_ + 1U; }
  bool sendData(uint16_t destination, const uint8_t* payload, size_t length,
                uint64_t nowMs, uint32_t& sequence);
  void receive(const uint8_t* bytes, size_t length, bool rssiValid,
               int16_t rssiDbm, uint64_t nowMs);
  // At most one radio admission per call; Busy retains the FIFO head.
  void update(uint64_t nowMs);
  // Removes a measurement that timed out while queued. No over-air cancel.
  bool cancelQueuedData(uint16_t peer, uint32_t sequence);
  size_t queued() const { return queueCount_; }
  size_t pendingAcks() const;

 private:
  struct Queued {
    Packet packet;
    uint64_t readyMs;
    uint64_t expiresMs;
  };
  struct Seen {
    uint8_t kind;
    uint16_t src, dst;
    uint32_t seq;
    uint64_t expiresMs;
    bool used;
  };
  struct Pending {
    uint16_t peer;
    uint32_t seq;
    uint64_t expiresMs;
    bool used;
  };
  Radio& radio_;
  NodeConfig config_;
  NodeListener* listener_;
  uint32_t sequence_;
  Queued queue_[kQueueCapacity];
  size_t queueCount_;
  Seen seen_[kSeenCapacity];
  size_t seenNext_;
  Pending pending_[kPendingCapacity];
  bool enqueue(const Packet& packet, uint64_t readyMs, uint64_t nowMs);
  void removeQueued(size_t index);
  bool seen(const Packet& packet, uint64_t nowMs);
  void remember(const Packet& packet, uint64_t nowMs);
  void notify(NodeEventType type, const Packet& packet, uint64_t nowMs);
  void clearPending(uint16_t peer, uint32_t sequence);
};

const char* nodeEventName(NodeEventType type);

}  // namespace afp
