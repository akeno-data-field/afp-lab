#include "AFPRadioE220.h"

#include <string.h>

namespace afp {
namespace e220 {

Profile::Profile() : known(false), raw{} {}

bool Profile::setRegisters(const uint8_t* registers) {
  known = false;
  if (!registers) return false;
  if (registers != raw) memcpy(raw, registers, sizeof(raw));
  const uint8_t bandwidthCode = airRateCode() & 3U;
  const uint8_t sf = spreadingFactor();
  const uint8_t maximumSf[] = {9, 10, 11};
  const uint8_t maximumChannel[] = {37, 36, 30};
  if (bandwidthCode > 2 || sf > maximumSf[bandwidthCode] ||
      channel() > maximumChannel[bandwidthCode]) return false;
  known = true;
  return true;
}

uint16_t Profile::address() const {
  return static_cast<uint16_t>((static_cast<uint16_t>(raw[0]) << 8) | raw[1]);
}
uint32_t Profile::baud() const {
  static const uint32_t speeds[] = {1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200};
  return speeds[(raw[2] >> 5) & 7];
}
uint8_t Profile::channel() const { return raw[4]; }
uint8_t Profile::airRateCode() const { return raw[2] & 31; }
uint8_t Profile::spreadingFactor() const { return 5 + (airRateCode() >> 2); }
uint16_t Profile::bandwidthKhz() const {
  static const uint16_t widths[] = {125, 250, 500, 0};
  return widths[airRateCode() & 3];
}
uint32_t Profile::frequencyKhz() const {
  if (!known) return 0;
  return 920600UL + 100UL * (airRateCode() & 3) + 200UL * channel();
}
size_t Profile::configuredSubpacketBytes() const {
  static const size_t lengths[] = {200, 128, 64, 32};
  return lengths[(raw[3] >> 6) & 3];
}
bool Profile::restricted32ByteChannel() const {
  static const uint8_t thresholds[] = {15, 14, 13, 0};
  return channel() >= thresholds[airRateCode() & 3];
}
size_t Profile::effectiveSubpacketBytes() const {
  return restricted32ByteChannel() ? 32 : configuredSubpacketBytes();
}
bool Profile::packetRssiEnabled() const { return (raw[5] & 0x80) != 0; }
bool Profile::fixedTransmission() const { return (raw[5] & 0x40) != 0; }
int8_t Profile::transmitPowerDbm() const {
  static const int8_t power[] = {13, 12, 7, 0};
  return power[raw[3] & 3];
}
bool Profile::matchesReadable(const Profile& other) const {
  return known && other.known && memcmp(raw, other.raw, 6) == 0;
}

ParserStats::ParserStats()
    : frames(0), discardedBytes(0), invalidHeaders(0), partialTimeouts(0) {}
FrameParser::FrameParser(bool rssiEnabled, uint32_t timeoutMs)
    : bytes_{}, used_(0), frameBytes_(0), rssiEnabled_(rssiEnabled),
      timeoutMs_(timeoutMs), lastByteMs_(0), stats_() {}
void FrameParser::configure(bool rssiEnabled, uint32_t timeoutMs) {
  rssiEnabled_ = rssiEnabled;
  timeoutMs_ = timeoutMs;
  reset();
}
void FrameParser::reset() { used_ = 0; frameBytes_ = 0; }
void FrameParser::discardLeading() {
  if (used_) {
    --used_;
    memmove(bytes_, bytes_ + 1, used_);
    ++stats_.discardedBytes;
  }
  frameBytes_ = 0;
}
void FrameParser::expire(uint64_t nowMs) {
  if (used_ && nowMs - lastByteMs_ >= timeoutMs_) {
    ++stats_.partialTimeouts;
    stats_.discardedBytes += static_cast<uint32_t>(used_);
    reset();
  }
}
void FrameParser::feed(uint8_t byte, uint64_t nowMs,
                        FrameCallback callback, void* context) {
  expire(nowMs);
  lastByteMs_ = nowMs;
  if (used_ == sizeof(bytes_)) discardLeading();
  bytes_[used_++] = byte;

  // Resynchronize on structurally valid AFP headers, not on arbitrary UART
  // read boundaries. There is no extra radio sync word or invented checksum.
  while (used_) {
    if (bytes_[0] != afp::kWireVersion) { discardLeading(); continue; }
    if (used_ < 2) return;
    if (bytes_[1] != afp::kData && bytes_[1] != afp::kAck) {
      ++stats_.invalidHeaders;
      discardLeading();
      continue;
    }
    if (used_ < afp::kHeaderBytes) return;
    const size_t payload = (static_cast<size_t>(bytes_[11]) << 8) | bytes_[12];
    if (payload > kSurveyFrameLimit - afp::kHeaderBytes) {
      ++stats_.invalidHeaders;
      discardLeading();
      continue;
    }
    frameBytes_ = afp::kHeaderBytes + payload;
    const size_t wanted = frameBytes_ + (rssiEnabled_ ? 1 : 0);
    if (used_ < wanted) return;
    const int16_t rssi = rssiEnabled_
        ? static_cast<int16_t>(static_cast<int16_t>(bytes_[frameBytes_]) - 256)
        : 0;
    ++stats_.frames;
    if (callback) callback(bytes_, frameBytes_, rssiEnabled_, rssi, nowMs, context);
    // Feed is byte-wise, so the completed frame always consumes the buffer.
    reset();
    return;
  }
}

AdapterStats::AdapterStats() : txSubmitted(0), txBusy(0), txErrors(0) {}
Adapter::Adapter(ByteStream& serial, const Profile& profile,
                   uint32_t txGapMs, uint32_t turnaroundMs)
    : serial_(serial), profile_(profile), parser_(profile.packetRssiEnabled()),
      txGapMs_(txGapMs), turnaroundMs_(turnaroundMs), nextTxMs_(0),
      lastRxMs_(0), receivedAny_(false), stats_() {}
void Adapter::setProfile(const Profile& profile) {
  profile_ = profile;
  parser_.configure(profile.packetRssiEnabled());
  receivedAny_ = false;
  nextTxMs_ = 0;
}
size_t Adapter::maxFrameBytes() const {
  return profile_.known ? kSurveyFrameLimit : 0;
}
void Adapter::poll(uint64_t nowMs, FrameCallback callback, void* context) {
  // Without a readback profile the RSSI framing is unknown. Leave pending bytes
  // visible for diagnostics rather than silently consuming an unknown stream.
  if (!profile_.known) return;
  // Bound UART service so a noisy radio cannot starve keyboard/GNSS/SD work.
  size_t remaining = 256;
  while (remaining-- && serial_.available() > 0) {
    const int byte = serial_.read();
    if (byte < 0) break;
    receivedAny_ = true;
    lastRxMs_ = nowMs;
    parser_.feed(static_cast<uint8_t>(byte), nowMs, callback, context);
  }
  parser_.expire(nowMs);
}
RadioSendResult Adapter::trySend(const uint8_t* bytes, size_t length,
                                 uint16_t linkDestination, uint64_t nowMs) {
  if (!profile_.known || !bytes || length < afp::kHeaderBytes || length > maxFrameBytes()) {
    ++stats_.txErrors;
    return RadioSendResult::Error;
  }
  const size_t declared = (static_cast<size_t>(bytes[11]) << 8) | bytes[12];
  if (bytes[0] != afp::kWireVersion ||
      (bytes[1] != afp::kData && bytes[1] != afp::kAck) ||
      declared + afp::kHeaderBytes != length) {
    ++stats_.txErrors;
    return RadioSendResult::Error;
  }
  if (nowMs < nextTxMs_ || serial_.available() > 0 || parser_.buffered() != 0 ||
      (receivedAny_ && nowMs - lastRxMs_ < turnaroundMs_)) {
    ++stats_.txBusy;
    return RadioSendResult::Busy;
  }
  const size_t prefix = profile_.fixedTransmission() ? 3 : 0;
  const size_t writeLength = prefix + length;
  if (serial_.writable() < writeLength) {
    ++stats_.txBusy;
    return RadioSendResult::Busy;
  }
  uint8_t wire[kSurveyFrameLimit + 3];
  if (prefix) {
    wire[0] = static_cast<uint8_t>(linkDestination >> 8);
    wire[1] = static_cast<uint8_t>(linkDestination);
    wire[2] = profile_.channel();
  }
  memcpy(wire + prefix, bytes, length);
  const size_t written = serial_.write(wire, writeLength);
  // Include UART serialization before the configured radio guard. This remains
  // a conservative scheduling assumption: AUX/RF-completion is not available.
  const uint64_t uartMs = (writeLength * 10000ULL + profile_.baud() - 1) / profile_.baud();
  nextTxMs_ = nowMs + uartMs + txGapMs_;
  if (written != writeLength) {
    ++stats_.txErrors;
    return RadioSendResult::Error;
  }
  ++stats_.txSubmitted;
  return RadioSendResult::Accepted;
}

ConfigReader::ConfigReader(ByteStream& serial, uint32_t timeoutMs)
    : serial_(serial), timeoutMs_(timeoutMs), startedMs_(0), reply_{},
      received_(0), status_(ReadStatus::Idle) {}
bool ConfigReader::start(uint64_t nowMs, bool configModeManuallyConfirmed) {
  if (!configModeManuallyConfirmed || status_ == ReadStatus::Waiting) return false;
  // Pending UART bytes may be a wrong mode or stale response. Report explicitly
  // instead of blindly draining data or accepting it as the new readback.
  if (serial_.available() > 0) {
    status_ = ReadStatus::InvalidReply;
    return false;
  }
  const uint8_t request[] = {0xc1, 0x00, 0x08};
  if (serial_.writable() < sizeof(request)) {
    status_ = ReadStatus::WriteError;
    return false;
  }
  received_ = 0;
  memset(reply_, 0, sizeof(reply_));
  startedMs_ = nowMs;
  if (serial_.write(request, sizeof(request)) != sizeof(request)) {
    status_ = ReadStatus::WriteError;
    return false;
  }
  status_ = ReadStatus::Waiting;
  return true;
}
void ConfigReader::poll(uint64_t nowMs) {
  if (status_ != ReadStatus::Waiting) return;
  if (nowMs - startedMs_ >= timeoutMs_) {
    status_ = ReadStatus::Timeout;
    return;
  }
  const uint8_t prefix[] = {0xc1, 0x00, 0x08};
  while (received_ < sizeof(reply_) && serial_.available() > 0) {
    const int value = serial_.read();
    if (value < 0) break;
    reply_[received_] = static_cast<uint8_t>(value);
    if (received_ < sizeof(prefix) && reply_[received_] != prefix[received_]) {
      status_ = ReadStatus::InvalidReply;
      return;
    }
    ++received_;
  }
  if (received_ == sizeof(reply_)) {
    Profile candidate;
    status_ = serial_.available() == 0 && candidate.setRegisters(reply_ + 3)
        ? ReadStatus::Complete : ReadStatus::InvalidReply;
  }
}
bool ConfigReader::getProfile(Profile& out) const {
  return status_ == ReadStatus::Complete && out.setRegisters(registers());
}
const char* readStatusName(ReadStatus status) {
  switch (status) {
    case ReadStatus::Idle: return "IDLE";
    case ReadStatus::Waiting: return "WAITING";
    case ReadStatus::Complete: return "COMPLETE";
    case ReadStatus::Timeout: return "TIMEOUT";
    case ReadStatus::InvalidReply: return "INVALID_REPLY";
    case ReadStatus::WriteError: return "WRITE_ERROR";
  }
  return "UNKNOWN";
}

}  // namespace e220
}  // namespace afp
