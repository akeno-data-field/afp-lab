#include "AFPCore.h"

#include <string.h>

namespace afp {
namespace {
uint16_t read16(const uint8_t* p) {
  return static_cast<uint16_t>((static_cast<uint16_t>(p[0]) << 8) | p[1]);
}
uint32_t read32(const uint8_t* p) {
  return (static_cast<uint32_t>(p[0]) << 24) |
         (static_cast<uint32_t>(p[1]) << 16) |
         (static_cast<uint32_t>(p[2]) << 8) | p[3];
}
void write16(uint8_t* p, uint16_t v) {
  p[0] = static_cast<uint8_t>(v >> 8);
  p[1] = static_cast<uint8_t>(v);
}
void write32(uint8_t* p, uint32_t v) {
  p[0] = static_cast<uint8_t>(v >> 24);
  p[1] = static_cast<uint8_t>(v >> 16);
  p[2] = static_cast<uint8_t>(v >> 8);
  p[3] = static_cast<uint8_t>(v);
}
}  // namespace

Packet::Packet()
    : kind(kData), src(0), dst(0), seq(0), ttl(1), payloadLength(0) {
  memset(payload, 0, sizeof(payload));
}

bool Codec::encode(const Packet& p, uint8_t* out, size_t capacity,
                   size_t& length) {
  length = 0;
  if (!out || (p.kind != kData && p.kind != kAck) ||
      p.payloadLength > kMaxPayloadBytes ||
      capacity < kHeaderBytes + p.payloadLength) return false;
  out[0] = kWireVersion;
  out[1] = p.kind;
  write16(out + 2, p.src);
  write16(out + 4, p.dst);
  write32(out + 6, p.seq);
  out[10] = p.ttl;
  write16(out + 11, p.payloadLength);
  if (p.payloadLength) memcpy(out + kHeaderBytes, p.payload, p.payloadLength);
  length = kHeaderBytes + p.payloadLength;
  return true;
}

bool Codec::decode(const uint8_t* bytes, size_t length, Packet& out) {
  if (!bytes || length < kHeaderBytes || length > kMaxFrameBytes ||
      bytes[0] != kWireVersion || (bytes[1] != kData && bytes[1] != kAck))
    return false;
  const uint16_t n = read16(bytes + 11);
  if (n > kMaxPayloadBytes || length != kHeaderBytes + n) return false;
  out.kind = bytes[1];
  out.src = read16(bytes + 2);
  out.dst = read16(bytes + 4);
  out.seq = read32(bytes + 6);
  out.ttl = bytes[10];
  out.payloadLength = n;
  if (n) memcpy(out.payload, bytes + kHeaderBytes, n);
  return true;
}

NodeConfig::NodeConfig()
    : address(1), linkDestination(kBroadcast), initialSequence(0), ackDelayMs(200),
      queueLifetimeMs(20000), ackTimeoutMs(20000), dedupLifetimeMs(120000) {}

Node::Node(Radio& radio, const NodeConfig& config)
    : radio_(radio), config_(config), listener_(0),
      sequence_(config.initialSequence), queueCount_(0), seenNext_(0) {
  memset(seen_, 0, sizeof(seen_));
  memset(pending_, 0, sizeof(pending_));
}

void Node::notify(NodeEventType type, const Packet& p, uint64_t nowMs) {
  if (listener_) {
    const NodeEvent event = {type, p.kind, p.src, p.dst, p.seq, nowMs};
    listener_->onNodeEvent(event);
  }
}

bool Node::enqueue(const Packet& p, uint64_t readyMs, uint64_t nowMs) {
  if (queueCount_ >= kQueueCapacity) return false;
  queue_[queueCount_].packet = p;
  queue_[queueCount_].readyMs = readyMs;
  queue_[queueCount_].expiresMs = nowMs + config_.queueLifetimeMs;
  ++queueCount_;
  return true;
}

void Node::removeQueued(size_t index) {
  if (index >= queueCount_) return;
  for (size_t i = index + 1; i < queueCount_; ++i) queue_[i - 1] = queue_[i];
  --queueCount_;
}

bool Node::sendData(uint16_t dst, const uint8_t* payload, size_t length,
                    uint64_t nowMs, uint32_t& seq) {
  // Attempts consume a sequence even when rejected; a queued packet is unique.
  seq = ++sequence_;
  Packet p;
  p.src = config_.address;
  p.dst = dst;
  p.seq = seq;
  if (dst == kBroadcast || dst == config_.address || config_.address == kBroadcast ||
      length > kMaxPayloadBytes || (length && !payload) ||
      kHeaderBytes + length > radio_.maxFrameBytes() ||
      queueCount_ >= kQueueCapacity - 2) {  // Reserve space for ACKs.
    notify(NodeEventType::SendRejected, p, nowMs);
    return false;
  }
  size_t freePending = kPendingCapacity;
  for (size_t i = 0; i < kPendingCapacity; ++i) {
    if (!pending_[i].used) { freePending = i; break; }
  }
  if (freePending == kPendingCapacity) {
    notify(NodeEventType::SendRejected, p, nowMs);
    return false;
  }
  p.payloadLength = static_cast<uint16_t>(length);
  if (length) memcpy(p.payload, payload, length);
  if (!enqueue(p, nowMs, nowMs)) {
    notify(NodeEventType::SendRejected, p, nowMs);
    return false;
  }
  pending_[freePending].used = true;
  pending_[freePending].peer = dst;
  pending_[freePending].seq = seq;
  pending_[freePending].expiresMs = UINT64_MAX;  // Starts after UART admission.
  remember(p, nowMs);
  notify(NodeEventType::Queued, p, nowMs);
  return true;
}

bool Node::seen(const Packet& p, uint64_t nowMs) {
  for (size_t i = 0; i < kSeenCapacity; ++i) {
    Seen& s = seen_[i];
    if (s.used && nowMs >= s.expiresMs) s.used = false;
    if (s.used && s.kind == p.kind && s.src == p.src && s.dst == p.dst &&
        s.seq == p.seq) return true;
  }
  return false;
}

void Node::remember(const Packet& p, uint64_t nowMs) {
  Seen& s = seen_[seenNext_];
  s.kind = p.kind; s.src = p.src; s.dst = p.dst; s.seq = p.seq;
  s.expiresMs = nowMs + config_.dedupLifetimeMs;
  s.used = true;
  seenNext_ = (seenNext_ + 1) % kSeenCapacity;
}

void Node::clearPending(uint16_t peer, uint32_t seq) {
  for (size_t i = 0; i < kPendingCapacity; ++i) {
    if (pending_[i].used && pending_[i].peer == peer && pending_[i].seq == seq)
      pending_[i].used = false;
  }
}

void Node::receive(const uint8_t* bytes, size_t length, bool rssiValid,
                   int16_t rssiDbm, uint64_t nowMs) {
  Packet p;
  if (!Codec::decode(bytes, length, p)) {
    notify(NodeEventType::InvalidFrame, p, nowMs);
    return;
  }
  if (p.dst != config_.address || p.src == config_.address ||
      p.src == kBroadcast || p.ttl == 0) {
    notify(NodeEventType::ForeignFrame, p, nowMs);
    return;
  }
  if (seen(p, nowMs)) {
    notify(NodeEventType::Duplicate, p, nowMs);
    return;
  }
  const RxMetadata metadata = {rssiValid, rssiDbm, nowMs};
  if (p.kind == kData) {
    remember(p, nowMs);
    Packet ack;
    ack.kind = kAck; ack.src = config_.address; ack.dst = p.src; ack.seq = p.seq;
    // FIFO ACK first. An application can supply bounded metadata without
    // creating another DATA packet; the default ACK remains empty.
    if (listener_ && radio_.maxFrameBytes() >= kHeaderBytes) {
      size_t cap = radio_.maxFrameBytes() - kHeaderBytes;
      if (cap > kMaxPayloadBytes) cap = kMaxPayloadBytes;
      const size_t n = listener_->ackPayload(p, metadata, ack.payload, cap);
      if (n <= cap) ack.payloadLength = static_cast<uint16_t>(n);
    }
    if (!enqueue(ack, nowMs + config_.ackDelayMs, nowMs))
      notify(NodeEventType::AckQueueFull, ack, nowMs);
    if (listener_) {
      listener_->onData(p, metadata);
    }
  } else {
    for (size_t i = 0; i < kPendingCapacity; ++i) {
      Pending& pending = pending_[i];
      if (pending.used && pending.peer == p.src && pending.seq == p.seq &&
          pending.expiresMs != UINT64_MAX && nowMs < pending.expiresMs) {
        // An unsolicited ACK must not reserve a future sequence in dedup.
        remember(p, nowMs);
        pending.used = false;
        notify(NodeEventType::AckReceived, p, nowMs);
        if (listener_) listener_->onAck(p, metadata);
        break;
      }
    }
  }
}

void Node::update(uint64_t nowMs) {
  for (size_t i = 0; i < queueCount_;) {
    if (nowMs >= queue_[i].expiresMs) {
      const Packet expired = queue_[i].packet;
      removeQueued(i);
      if (expired.kind == kData) clearPending(expired.dst, expired.seq);
      notify(NodeEventType::QueueExpired, expired, nowMs);
    } else ++i;
  }
  for (size_t i = 0; i < kPendingCapacity; ++i) {
    Pending& pending = pending_[i];
    if (pending.used && nowMs >= pending.expiresMs) {
      Packet expired;
      expired.src = config_.address; expired.dst = pending.peer;
      expired.seq = pending.seq;
      pending.used = false;
      notify(NodeEventType::AckExpired, expired, nowMs);
    }
  }
  if (!queueCount_ || nowMs < queue_[0].readyMs) return;
  const Packet p = queue_[0].packet;
  uint8_t bytes[kMaxFrameBytes];
  size_t length = 0;
  RadioSendResult result = RadioSendResult::Error;
  if (Codec::encode(p, bytes, sizeof(bytes), length) &&
      length <= radio_.maxFrameBytes())
    result = radio_.trySend(bytes, length, config_.linkDestination, nowMs);
  if (result == RadioSendResult::Busy) return;
  removeQueued(0);
  if (result == RadioSendResult::Error) {
    if (p.kind == kData) clearPending(p.dst, p.seq);
    notify(NodeEventType::TxError, p, nowMs);
  } else {
    if (p.kind == kData) {
      for (size_t i = 0; i < kPendingCapacity; ++i) {
        if (pending_[i].used && pending_[i].peer == p.dst && pending_[i].seq == p.seq)
          pending_[i].expiresMs = nowMs + config_.ackTimeoutMs;
      }
    }
    notify(NodeEventType::TxSubmitted, p, nowMs);
  }
}

bool Node::cancelQueuedData(uint16_t peer, uint32_t seq) {
  bool removed = false;
  for (size_t i = 0; i < queueCount_;) {
    if (queue_[i].packet.kind == kData && queue_[i].packet.dst == peer &&
        queue_[i].packet.seq == seq) {
      removeQueued(i); removed = true;
    } else ++i;
  }
  clearPending(peer, seq);
  return removed;
}

size_t Node::pendingAcks() const {
  size_t count = 0;
  for (size_t i = 0; i < kPendingCapacity; ++i) if (pending_[i].used) ++count;
  return count;
}

const char* nodeEventName(NodeEventType type) {
  switch (type) {
    case NodeEventType::Queued: return "QUEUED";
    case NodeEventType::SendRejected: return "TX_REJECTED";
    case NodeEventType::TxSubmitted: return "TX_SUBMITTED";
    case NodeEventType::TxError: return "TX_ERROR";
    case NodeEventType::QueueExpired: return "QUEUE_EXPIRED";
    case NodeEventType::AckReceived: return "AFP_ACK";
    case NodeEventType::AckExpired: return "ACK_EXPIRED";
    case NodeEventType::Duplicate: return "DUPLICATE";
    case NodeEventType::InvalidFrame: return "INVALID_FRAME";
    case NodeEventType::ForeignFrame: return "FOREIGN_FRAME";
    case NodeEventType::AckQueueFull: return "ACK_QUEUE_FULL";
  }
  return "UNKNOWN";
}
}  // namespace afp
