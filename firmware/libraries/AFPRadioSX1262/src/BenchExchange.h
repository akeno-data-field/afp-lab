#pragma once
#include "AFPRadioSX1262.h"

namespace afp { namespace sx1262 {

// Direct diagnostic only; not the eventual messaging payload format.
enum class ExchangeState : uint8_t { Idle, Queued, Submitted, TxDone, Confirmed, Unconfirmed, Rejected };
const char* exchangeStateName(ExchangeState s);
struct ExchangeStats {
  uint32_t attempts = 0, confirmed = 0, received = 0, unconfirmed = 0, rejected = 0;
  uint32_t ackSubmitted = 0, ackDone = 0, invalid = 0;
  bool rttValid = false, metricsValid = false;
  uint64_t rttMs = 0;
  float rssiDbm = 0, snrDb = 0;
};
class BenchExchange : public NodeListener {
 public:
  BenchExchange(Adapter& radio, uint16_t local, uint16_t peer, uint32_t initialSequence);
  bool request(uint64_t nowMs);
  void update(uint64_t nowMs);
  void receive(const uint8_t* bytes, size_t length, const Reception& rx, uint64_t nowMs);
  void radioEvent(Event event, const Packet& packet, uint64_t nowMs);
  void onData(const Packet& packet, const RxMetadata& metadata) override;
  size_t ackPayload(const Packet&, const RxMetadata&, uint8_t*, size_t) override;
  void onAck(const Packet& packet, const RxMetadata& metadata) override;
  void onNodeEvent(const NodeEvent& event) override;
  ExchangeState state() const { return state_; }
  const ExchangeStats& stats() const { return stats_; }
  uint16_t local() const { return local_; }
  uint16_t peer() const { return peer_; }
  uint32_t sequence() const { return seq_; }
 private:
  Adapter& radio_;
  const uint16_t local_, peer_;
  Node node_;
  ExchangeState state_ = ExchangeState::Idle;
  ExchangeStats stats_;
  uint32_t seq_ = 0;
  uint64_t submittedAt_ = 0;
  bool active() const;
  void fail(ExchangeState s);
};
}}  // namespace afp::sx1262
