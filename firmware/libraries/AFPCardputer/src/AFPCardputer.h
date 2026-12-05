#pragma once

#include <AFPFieldSurvey.h>
#include <Arduino.h>
#include <HardwareSerial.h>
#include <M5Cardputer.h>
#include <SD.h>
#include <TinyGPS++.h>
#include "UtcClock.h"

namespace afp {
namespace mobile {

// Cardputer-Adv + Cap LoRa-1262. The unused SX1262 shares the SD SPI bus.
static const int kGnssRx = 15;
static const int kGnssTx = 13;
static const uint32_t kGnssBaud = 115200;
static const int kSdCs = 12;
static const int kSdSck = 40;
static const int kSdMiso = 39;
static const int kSdMosi = 14;
static const int kSx1262Cs = 5;

class Gnss {
 public:
  explicit Gnss(HardwareSerial& serial);
  void begin();
  // Bounded UART work. Call often even while not recording or with screen off.
  void poll(uint64_t nowMs);
  survey::GnssFix snapshot(uint64_t nowMs, uint32_t maxAgeMs = 2500);
  uint32_t checksumFailures() const { return gps_.failedChecksum(); }
 private:
  HardwareSerial& serial_;
  TinyGPSPlus gps_;
  char sentence_[160];
  size_t sentenceLength_;
  bool collecting_;
  survey::GnssFix fix_;
  UtcClock clock_;
  uint64_t rmcAtMs_, ggaAtMs_;
  bool haveRmc_, haveGga_;
  void parseSentence(uint64_t nowMs);
};

struct SessionInfo {
  uint32_t sessionId;
  uint16_t nodeId, peerId;
  uint32_t intervalMs, responseTimeoutMs, maxFixAgeMs;
  uint32_t radioUartBaud, radioTxGuardMs;
  bool radioSettingsVerified, radioRssiEnabled, radioFixedMode;
  bool compactAck, requestStatus;
  uint8_t radioChannel, radioRegisters[8];
  const char* firmwareRevision;
  SessionInfo();
};

class SessionLogger {
 public:
  SessionLogger();
  bool beginSd();
  bool beginSession(const SessionInfo& info, uint64_t nowMs);
  bool logSample(const survey::Sample& sample, int batteryMv = -1, int batteryPercent = -1);
  bool logTrack(const survey::GnssFix& fix, uint64_t nowMs, int batteryMv = -1, int batteryPercent = -1);
  bool logEvent(const char* event, uint64_t nowMs,
                const survey::GnssFix& fix, const char* detail = "");
  // Flush periodically; filesystem/card internal caching can still lose data.
  bool flush(uint64_t nowMs, bool force = false);
  bool close(uint64_t nowMs, bool normalEnd = false);
  bool sdReady() const { return mounted_; }
  bool recording() const { return active_ && healthy_; }
  bool healthy() const { return healthy_; }
  const char* error() const { return error_; }
  const char* directory() const { return directory_; }
  uint32_t samplesWritten() const { return samplesWritten_; }
 private:
  File survey_, track_, events_;
  bool mounted_, active_, healthy_;
  uint64_t startedMs_, lastFlushMs_;
  uint32_t samplesWritten_;
  char directory_[64], error_[64];
  bool write(File& file, const char* text);
  bool fail(const char* reason);
  void closeFiles();
};

struct UiActions {
  bool start, stop, marker;
  UiActions() : start(false), stop(false), marker(false) {}
};

struct UiState {
  bool running, stopping, radioReady, sdReady, recording;
  int batteryMv;
  int batteryPercent;  // -1 means unavailable; percentage is board estimate.
  uint32_t intervalMs, responseTimeoutMs;
  const char* message; // Short ASCII status/error; lifetime covers render().
  UiState();
};

class CardputerUi {
 public:
  CardputerUi();
  // Call after M5Cardputer.begin(...). This does not enable Wi-Fi or SX1262.
  void begin();
  // Handles TAB, S, SPACE internally; ENTER requires a second press to stop.
  // Calls M5Cardputer.update(). No held-key auto-repeat.
  UiActions poll(uint64_t nowMs, bool measuring, bool pending);
  void render(const survey::SurveyEngine& survey,
              const survey::GnssFix& fix, const UiState& state,
              uint64_t nowMs, bool force = false);
  void notifyLinkChange(survey::LinkState before, survey::LinkState after,
                        uint64_t nowMs);
  void notifyMarker(uint64_t nowMs);
  bool soundEnabled() const { return soundEnabled_; }
  bool backlightEnabled() const { return backlightEnabled_; }
  bool graphView() const { return graphView_; }
 private:
  M5Canvas canvas_;
  bool canvasReady_, graphView_, soundEnabled_, backlightEnabled_;
  bool oldTab_, oldEnter_, oldSpace_, oldM_, oldS_, oldDelete_;
  uint64_t lastRenderMs_, stopConfirmUntilMs_, secondToneAtMs_;
  float secondToneHz_;
  void tonePair(float firstHz, float secondHz, uint64_t nowMs);
  void header(const survey::GnssFix& fix, const UiState& state);
  void graph(const survey::SurveyEngine& survey, const UiState& state,
             uint64_t nowMs);
  void status(const survey::SurveyEngine& survey,
              const survey::GnssFix& fix, const UiState& state,
              uint64_t nowMs);
};

} // namespace mobile
} // namespace afp
