#pragma once

#include <AFPCore.h>
#include <stddef.h>
#include <stdint.h>

#ifdef ARDUINO
#include <Arduino.h>
#endif

namespace afp {
namespace e220 {

// 29 AFP bytes + the three-byte fixed-address prefix fit the most restrictive
// 32-byte subpacket profile. No fragmentation is supported in this experiment.
static const size_t kSurveyFrameLimit = 29;
static const size_t kRegisterCount = 8;

// UART only. This interface neither claims radio readiness nor RF completion.
class ByteStream {
 public:
  virtual ~ByteStream() {}
  virtual int available() = 0;
  virtual int read() = 0;
  virtual size_t writable() = 0;
  virtual size_t write(const uint8_t* bytes, size_t length) = 0;
};

#ifdef ARDUINO
class HardwareSerialStream : public ByteStream {
 public:
  explicit HardwareSerialStream(HardwareSerial& serial) : serial_(serial) {}
  int available() override { return serial_.available(); }
  int read() override { return serial_.read(); }
  size_t writable() override {
    const int n = serial_.availableForWrite();
    return n > 0 ? static_cast<size_t>(n) : 0;
  }
  size_t write(const uint8_t* bytes, size_t length) override {
    return serial_.write(bytes, length);
  }
 private:
  HardwareSerial& serial_;
};
#endif

// Raw readback from the JP module. Decoding is structural validation, not a
// certificate of radio compliance. Key registers read zero even for a set key.
struct Profile {
  bool known;
  uint8_t raw[kRegisterCount];
  Profile();
  bool setRegisters(const uint8_t* registers);
  uint16_t address() const;
  uint32_t baud() const;
  uint8_t channel() const;
  uint8_t airRateCode() const;
  uint8_t spreadingFactor() const;
  uint16_t bandwidthKhz() const;
  uint32_t frequencyKhz() const;
  size_t configuredSubpacketBytes() const;
  size_t effectiveSubpacketBytes() const;
  bool restricted32ByteChannel() const;
  bool packetRssiEnabled() const;
  bool fixedTransmission() const;
  int8_t transmitPowerDbm() const;
  // Compare readable configuration only, not write-only encryption registers.
  bool matchesReadable(const Profile& other) const;
};

typedef void (*FrameCallback)(const uint8_t* bytes, size_t length,
                              bool rssiValid, int16_t rssiDbm,
                              uint64_t nowMs, void* context);

struct ParserStats {
  uint32_t frames;
  uint32_t discardedBytes;
  uint32_t invalidHeaders;
  uint32_t partialTimeouts;
  ParserStats();
};

// The module emits one payload followed by one RSSI byte when REG3 bit7 is on.
// Exact AFP lengths handle fragmented UART reads and adjacent complete packets.
// This requires one AFP frame per subpacket, and a verified RSSI setting.
class FrameParser {
 public:
  explicit FrameParser(bool rssiEnabled = false, uint32_t timeoutMs = 1000);
  void configure(bool rssiEnabled, uint32_t timeoutMs = 1000);
  void feed(uint8_t byte, uint64_t nowMs, FrameCallback callback, void* context);
  void expire(uint64_t nowMs);
  void reset();
  size_t buffered() const { return used_; }
  const ParserStats& stats() const { return stats_; }
 private:
  uint8_t bytes_[kSurveyFrameLimit + 1];
  size_t used_;
  size_t frameBytes_;
  bool rssiEnabled_;
  uint32_t timeoutMs_;
  uint64_t lastByteMs_;
  ParserStats stats_;
  void discardLeading();
};

struct AdapterStats {
  uint32_t txSubmitted;
  uint32_t txBusy;
  uint32_t txErrors;
  AdapterStats();
};

class Adapter : public afp::Radio {
 public:
  Adapter(ByteStream& serial, const Profile& profile = Profile(),
          uint32_t txGapMs = 5000, uint32_t turnaroundMs = 100);
  // Call only while no session is active. Never writes module registers.
  void setProfile(const Profile& profile);
  const Profile& profile() const { return profile_; }
  void poll(uint64_t nowMs, FrameCallback callback, void* context = nullptr);
  RadioSendResult trySend(const uint8_t* bytes, size_t length,
                          uint16_t linkDestination, uint64_t nowMs) override;
  size_t maxFrameBytes() const override;
  uint32_t txGapMs() const { return txGapMs_; }
  const AdapterStats& stats() const { return stats_; }
  const ParserStats& parserStats() const { return parser_.stats(); }
 private:
  ByteStream& serial_;
  Profile profile_;
  FrameParser parser_;
  uint32_t txGapMs_, turnaroundMs_;
  uint64_t nextTxMs_, lastRxMs_;
  bool receivedAny_;
  AdapterStats stats_;
};

enum class ReadStatus : uint8_t { Idle, Waiting, Complete, Timeout, InvalidReply, WriteError };

// Diagnostic use only: manually select CONFIG mode (M0=M1=1), UART9600 8N1.
// start() emits C1 00 08 only; no persistent or temporary register writes exist.
class ConfigReader {
 public:
  explicit ConfigReader(ByteStream& serial, uint32_t timeoutMs = 1500);
  bool start(uint64_t nowMs, bool configModeManuallyConfirmed);
  void poll(uint64_t nowMs);
  ReadStatus status() const { return status_; }
  const uint8_t* registers() const { return reply_ + 3; }
  size_t bytesReceived() const { return received_; }
  bool getProfile(Profile& out) const;
 private:
  ByteStream& serial_;
  uint32_t timeoutMs_;
  uint64_t startedMs_;
  uint8_t reply_[3 + kRegisterCount];
  size_t received_;
  ReadStatus status_;
};

const char* readStatusName(ReadStatus status);

}  // namespace e220
}  // namespace afp
