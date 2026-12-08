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

// Cardputer-Adv NMEA GPS (Cap LoRa GNSS OR external EXT G15/RX, G13/TX).
// GPIO5 high is retained only as a legacy SPI chip-select safety precaution.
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
  void begin(uint32_t baud = kGnssBaud);
  // Bounded UART work. Call often even while not recording or with screen off.
  void poll(uint64_t nowMs);
  survey::GnssFix snapshot(uint64_t nowMs, uint32_t maxAgeMs = 2500);
  uint32_t checksumFailures() const { return gps_.failedChecksum(); }
  uint32_t nmeaCount() const { return nmeaCount_; }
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
  uint32_t nmeaCount_ = 0;
  bool uartStarted_ = false;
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
  bool multiRadio = false;
  const char* radioSelection = "lora";
  uint32_t gnssBaud = 115200;
  bool gnssAuto = false, gnssDetected = false;
  uint8_t e220Version = 0; // 0 = unknown; from saved CONFIG readback
  bool espReady = false, espCapKnown = false;
  int8_t espCapQdbm = 0;
  SessionInfo();
};

struct RadioObservation {
  const char* mode = "lora";
  const char* phy = "e220_saved_profile";
  const char* txSettingSource = "unknown";
  uint32_t cycleId = 0;
  double frequencyMhz = 0, txCapDbm = 0;
  uint8_t channel = 0;
  bool txCapKnown = false, callbackFault = false;
  int macStatus = -1;
};

class SessionLogger {
 public:
  SessionLogger();
  bool beginSd();
  bool beginSession(const SessionInfo& info, uint64_t nowMs);
  bool logSample(const survey::Sample& sample, int batteryMv = -1, int batteryPercent = -1,
                 const RadioObservation& radio = RadioObservation());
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
  bool multiRadio_ = false;
  char directory_[64], error_[64];
  bool write(File& file, const char* text);
  bool fail(const char* reason);
  void closeFiles();
};

struct UiActions {
  bool start, stop, marker;
  int selectMode = -1;
  bool nextRadioView = false;
  UiActions() : start(false), stop(false), marker(false) {}
};

struct UiState {
  bool running, stopping, radioReady, sdReady, recording;
  int batteryMv;
  int batteryPercent;  // -1 means unavailable; percentage is board estimate.
  uint32_t intervalMs, responseTimeoutMs;
  const char* message; // Short ASCII status/error; lifetime covers render().
  const char* modeLabel = nullptr;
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
  char oldModeKey_ = 0;
  bool oldV_ = false;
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
