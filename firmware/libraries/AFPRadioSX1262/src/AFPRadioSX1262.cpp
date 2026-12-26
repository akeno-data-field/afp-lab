#include "AFPRadioSX1262.h"

namespace afp {
namespace sx1262 {

Adapter::Adapter(Phy& phy, TxPolicy* policy, uint32_t txWatchdogMs)
    : phy_(phy), policy_(policy), watchdogMs_(txWatchdogMs) {}

void Adapter::fault() {
  phy_.stop();
  state_ = State::Fault;
  ++stats_.phyFault;
}

bool Adapter::begin() {
  if (state_ != State::Idle) return false;
  if (!watchdogMs_ || !phy_.startReceive()) {
    fault();
    return false;
  }
  state_ = State::Receiving;
  return true;
}

RadioSendResult Adapter::trySend(const uint8_t* bytes, size_t length,
                                 uint16_t linkDestination, uint64_t nowMs) {
  // LoRa PHY has no E220 physical address prefix; AFP header owns addressing.
  if (!policy_) {
    ++stats_.txDenied;
    return RadioSendResult::Error;
  }
  Packet p;
  if (state_ == State::Idle || state_ == State::Fault ||
      linkDestination != kBroadcast || !Codec::decode(bytes, length, p))
    return RadioSendResult::Error;
  if (state_ == State::Transmitting || phy_.receivePending())
    return RadioSendResult::Busy;
  const auto permission = policy_->authorize(length, nowMs);
  if (!phy_.healthy()) {
    if (permission == RadioSendResult::Accepted) policy_->attemptEnded(AttemptOutcome::Fault, nowMs);
    fault();
    return RadioSendResult::Error;
  }
  if (permission != RadioSendResult::Accepted) {
    if (permission == RadioSendResult::Error) ++stats_.txDenied;
    return permission;
  }
  if (phy_.receivePending()) {
    policy_->attemptEnded(AttemptOutcome::Cancelled, nowMs);
    return RadioSendResult::Busy;
  }
  if (!phy_.startTransmit(bytes, length)) {
    ++stats_.txFault;
    fault();
    policy_->attemptEnded(AttemptOutcome::Fault, nowMs);
    return RadioSendResult::Error;
  }
  txPacket_ = p;
  txStartMs_ = nowMs;
  state_ = State::Transmitting;
  ++stats_.submitted;
  return RadioSendResult::Accepted;
}

void Adapter::poll(uint64_t nowMs, FrameCallback frame, EventCallback event,
                   void* context) {
  if (state_ == State::Transmitting) {
    const bool overdue = nowMs < txStartMs_ || nowMs - txStartMs_ >= watchdogMs_;
    const auto result = overdue ? PollResult::Error : phy_.txResult();
    if (result == PollResult::None) return;
    if (result != PollResult::Ready) {
      ++stats_.txFault;
      const int error = overdue ? -30008 : phy_.lastError();
      fault();
      policy_->attemptEnded(AttemptOutcome::Fault, nowMs);
      if (event) event(Event::TxFault, txPacket_, error, nowMs, context);
      return;
    }
    ++stats_.txDone;
    if (!phy_.finishTransmit() || !phy_.startReceive()) {
      const int error = phy_.lastError();
      fault();
      policy_->attemptEnded(AttemptOutcome::Fault, nowMs);
      if (event) {
        event(Event::TxDone, txPacket_, 0, nowMs, context);
        event(Event::PhyFault, txPacket_, error, nowMs, context);
      }
      return;
    }
    state_ = State::Receiving;
    policy_->attemptEnded(AttemptOutcome::Completed, nowMs);
    if (event) event(Event::TxDone, txPacket_, 0, nowMs, context);
    return;
  }
  if (state_ == State::Receiving && !phy_.healthy()) {
    const int error = phy_.lastError();
    fault();
    if (event) event(Event::PhyFault, Packet(), error, nowMs, context);
    return;
  }
  if (state_ != State::Receiving || !phy_.receivePending()) return;
  uint8_t bytes[kMaxFrameBytes];
  Reception rx;
  const auto result = phy_.read(bytes, sizeof(bytes), rx);
  if (result == PollResult::None) return;
  const int error = phy_.lastError();
  Packet packet;
  const bool valid = result == PollResult::Ready &&
      rx.length <= sizeof(bytes) && Codec::decode(bytes, rx.length, packet);
  if (valid) ++stats_.rxFrames;
  else ++stats_.rxDiscarded;
  if (result == PollResult::Error || !phy_.startReceive()) {
    const int rxError = result == PollResult::Error ? error : phy_.lastError();
    fault();
    if (event) event(Event::PhyFault, packet, rxError, nowMs, context);
    return;
  }
  if (valid) {
    if (frame) frame(bytes, rx.length, rx, nowMs, context);
  } else if (event) event(Event::RxDiscarded, packet, error, nowMs, context);
}

}  // namespace sx1262
}  // namespace afp
