#include <AFPBoard.h>
#include <AFPCardputer.h>

HardwareSerial RadioSerial(1);
HardwareSerial GnssSerial(2);
afp::e220::HardwareSerialStream radioStream(RadioSerial);
afp::e220::Profile radioProfile;
afp::e220::Adapter radio(radioStream, afp::e220::Profile(),
                        afp::board::kTxGapMs, afp::board::kRxTurnaroundMs);
afp::mobile::Gnss gnss(GnssSerial);
afp::mobile::SessionLogger logger;
afp::mobile::CardputerUi ui;
afp::Node* node = nullptr;
afp::survey::SurveyEngine* survey = nullptr;
afp::survey::GnssFix latestFix;
bool radioReady = false, sessionOpen = false, stopping = false;
uint64_t readyAtMs = 0, nextTrackMs = 0;
uint64_t txGuardUntilMs = 0;
uint64_t nextBatteryMs = 0;
int batteryPercent = -1, batteryMv = -1;
const char* message = "ENTER: START";

class Observer : public afp::survey::SurveyListener {
 public:
  void onSample(const afp::survey::Sample& sample) override {
    if (sessionOpen) logger.logSample(sample, batteryMv, batteryPercent);
    Serial.printf("%llu,%lu,%s\n",
      static_cast<unsigned long long>(sample.startedMs),
      static_cast<unsigned long>(sample.seq), afp::survey::resultName(sample.result));
  }
  void onLinkChanged(afp::survey::LinkState before,
                     afp::survey::LinkState after, uint64_t now) override {
    ui.notifyLinkChange(before, after, now);
    if (sessionOpen) logger.logEvent("link_state", now, latestFix,
                                     afp::survey::linkStateName(after));
  }
  void onNodeEvent(const afp::NodeEvent& event) override {
    if (event.type == afp::NodeEventType::TxSubmitted && radioProfile.known) {
      txGuardUntilMs = event.atMs + afp::board::kTxGapMs +
          (32ULL * 10000ULL + radioProfile.baud() - 1) / radioProfile.baud();
    }
    if (!sessionOpen) return;
    char detail[112];
    snprintf(detail, sizeof(detail), "kind=%u;src=%u;dst=%u;seq=%lu",
             event.kind, event.src, event.dst, static_cast<unsigned long>(event.seq));
    logger.logEvent(afp::nodeEventName(event.type), event.atMs, latestFix, detail);
  }
} observer;

void received(const uint8_t* bytes, size_t length, bool valid,
              int16_t rssi, uint64_t at, void*) {
  if (node) node->receive(bytes, length, valid, rssi, at);
}

void startSession(uint64_t now) {
  if (sessionOpen || !survey || now < readyAtMs) return;
  if (!radioReady) { message = "E220 CONFIG REQUIRED"; return; }
  if (!logger.sdReady() && !logger.beginSd()) { message = logger.error(); return; }
  afp::mobile::SessionInfo info;
  info.sessionId = afp::board::randomId();
  info.nodeId = afp::board::kMobileId;
  info.peerId = afp::board::kFixedId;
  info.intervalMs = afp::board::kIntervalMs;
  info.responseTimeoutMs = afp::board::kResponseTimeoutMs;
  info.maxFixAgeMs = afp::board::kMaxFixAgeMs;
  info.radioUartBaud = radioProfile.baud();
  info.radioTxGuardMs = afp::board::kTxGapMs;
  info.radioSettingsVerified = true; // local readback copy, not a live comparison
  info.radioRssiEnabled = radioProfile.packetRssiEnabled();
  info.radioFixedMode = radioProfile.fixedTransmission();
  info.radioChannel = radioProfile.channel();
  memcpy(info.radioRegisters, radioProfile.raw, sizeof(info.radioRegisters));
  info.firmwareRevision = afp::board::kFirmwareVersion;
  info.compactAck = afp::board::kCompactSurvey;
  info.requestStatus = afp::board::kCompactSurvey && afp::board::kMobileRequestStatus;
  if (!logger.beginSession(info, now)) { message = logger.error(); return; }
  if (!survey->start(now, info.sessionId)) {
    logger.close(now); message = "SURVEY BUSY"; return;
  }
  sessionOpen = true;
  stopping = false;
  nextTrackMs = now;
  message = radioProfile.packetRssiEnabled() ? nullptr : "RUNNING / RSSI OFF";
  logger.logEvent("session_start", now, latestFix);
}

void setup() {
  auto cfg = M5.config();
  M5Cardputer.begin(cfg, true);
  Serial.begin(115200);
  ui.begin();
  gnss.begin();
  logger.beginSd();
  radioReady = afp::board::loadProfile(radioProfile);
  if (radioReady) {
    RadioSerial.setRxBufferSize(512);
    RadioSerial.begin(radioProfile.baud(), SERIAL_8N1,
                      afp::board::kRadioRx, afp::board::kRadioTx);
    radio.setProfile(radioProfile);
    afp::board::printProfile(Serial, radioProfile);
  }
  static afp::Node mobile(radio, afp::board::nodeConfig(afp::board::kMobileId));
  auto surveyConfig = afp::board::surveyConfig();
  surveyConfig.requestStatus = afp::board::kMobileRequestStatus && surveyConfig.compactAck;
  static afp::survey::SurveyEngine engine(mobile, surveyConfig, observer);
  node = &mobile; survey = &engine;
  readyAtMs = afp::board::nowMs() + 1000;
  message = !radioReady ? "E220 CONFIG REQUIRED" :
            !logger.sdReady() ? logger.error() : "ENTER: START";
}

void loop() {
  const uint64_t now = afp::board::nowMs();
  gnss.poll(now);
  latestFix = gnss.snapshot(now, afp::board::kMaxFixAgeMs);
  if (now >= nextBatteryMs) {
    batteryPercent = M5Cardputer.Power.getBatteryLevel();
    batteryMv = M5Cardputer.Power.getBatteryVoltage();
    nextBatteryMs = now + 1000;
  }
  if (radioReady && now >= readyAtMs) radio.poll(now, received);
  const afp::mobile::UiActions actions = ui.poll(now, sessionOpen, survey->pending());
  if (actions.start) startSession(now);
  if (actions.stop && sessionOpen && !stopping) {
    survey->requestStop(); stopping = true; message = "FINISHING / SAVING";
    logger.logEvent("stop_requested", now, latestFix);
  }
  if (actions.marker && sessionOpen) {
    if (logger.logEvent("marker", now, latestFix)) ui.notifyMarker(now);
  }
  if (sessionOpen && now >= nextTrackMs) {
    logger.logTrack(latestFix, now, batteryMv, batteryPercent);
    nextTrackMs = now + 1000;  // Skip missed ticks; never burst stale positions.
  }
  survey->update(now, latestFix);
  if (radioReady && now >= readyAtMs) node->update(now);
  if (sessionOpen) {
    logger.flush(now);
    if (!logger.healthy()) {
      survey->requestStop(); stopping = true; message = logger.error();
    }
    // Finish the outstanding observation and allow its queued final ACK to
    // leave in legacy mode; compact responses do not require a final ACK.
    if (survey->stopped() && node->queued() == 0 && now >= txGuardUntilMs) {
      const bool wasHealthy = logger.healthy();
      const bool endLogged = wasHealthy && logger.logEvent("session_end", now, latestFix);
      const bool saved = logger.close(now, endLogged);
      sessionOpen = false; stopping = false;
      message = wasHealthy && saved ? "SAVED / ENTER: NEW" : logger.error();
    }
  }
  afp::mobile::UiState state;
  state.running = sessionOpen;
  state.stopping = stopping;
  state.radioReady = radioReady;
  state.sdReady = logger.sdReady();
  state.recording = logger.recording();
  state.batteryMv = batteryMv;
  state.batteryPercent = batteryPercent;
  state.intervalMs = afp::board::kIntervalMs;
  state.responseTimeoutMs = afp::board::kResponseTimeoutMs;
  state.message = message;
  ui.render(*survey, latestFix, state, now);
  delay(1);
}
