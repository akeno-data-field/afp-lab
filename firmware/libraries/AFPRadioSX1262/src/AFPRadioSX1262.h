#pragma once
#include <AFPCore.h>

namespace afp {
namespace sx1262 {

enum class State : uint8_t { Idle, Receiving, Transmitting, Fault };
enum class PollResult : uint8_t { None, Ready, Discarded, Error };

struct Reception {
  size_t length = 0;
  float rssiDbm = 0;
  float snrDb = 0;
  bool metricsValid = false;
};

// Board-specific driver. Returned Ready on TX means a hardware TX_DONE,
// not a remote receipt. All calls are from the main loop, not an ISR.
class Phy {
 public:
  virtual ~Phy() {}
  virtual bool startReceive() = 0;
  virtual bool receivePending() = 0;
  virtual PollResult read(uint8_t* out, size_t capacity, Reception& rx) = 0;
  virtual bool startTransmit(const uint8_t* bytes, size_t length) = 0;
  virtual PollResult txResult() = 0;
  virtual bool finishTransmit() = 0;
  virtual void stop() = 0;
  virtual int lastError() const = 0;
  virtual bool healthy() const { return true; }
};

// No production policy is supplied in Implementation 001. A future reviewed
// board-specific policy must enforce the exact permitted profile, carrier
// sensing, airtime, duty limits and turnaround for every DATA and ACK.
// Accepted here means permission to attempt TX, NOT RF compliance by itself.
enum class AttemptOutcome : uint8_t { Cancelled, Completed, Fault };
class TxPolicy {
 public:
  virtual ~TxPolicy() {}
  virtual RadioSendResult authorize(size_t frameBytes, uint64_t nowMs) = 0;
  // Exactly once per admitted attempt, including cancellation before PHY TX.
  virtual void attemptEnded(AttemptOutcome, uint64_t) {}
};

enum class Event : uint8_t { TxDone, TxFault, RxDiscarded, PhyFault };
typedef void (*FrameCallback)(const uint8_t*, size_t, const Reception&, uint64_t, void*);
typedef void (*EventCallback)(Event, const Packet&, int, uint64_t, void*);

struct Stats {
  uint32_t submitted = 0, txDone = 0, txFault = 0, txDenied = 0;
  uint32_t rxFrames = 0, rxDiscarded = 0, phyFault = 0;
};

class Adapter : public afp::Radio {
 public:
  explicit Adapter(Phy& phy, TxPolicy* policy = nullptr,
                   uint32_t txWatchdogMs = 10000);
  bool begin();
  void poll(uint64_t nowMs, FrameCallback frame, EventCallback event = nullptr,
            void* context = nullptr);
  RadioSendResult trySend(const uint8_t* bytes, size_t length,
                          uint16_t linkDestination, uint64_t nowMs) override;
  size_t maxFrameBytes() const override { return kMaxFrameBytes; }
  State state() const { return state_; }
  const Stats& stats() const { return stats_; }
  bool txPolicyPresent() const { return policy_ != nullptr; }
 private:
  Phy& phy_;
  TxPolicy* const policy_;
  const uint32_t watchdogMs_;
  State state_ = State::Idle;
  Stats stats_;
  uint64_t txStartMs_ = 0;
  Packet txPacket_;
  void fault();
};

}  // namespace sx1262
}  // namespace afp
