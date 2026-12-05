// AFP Survey Lite v0.1.1: standalone ATOM Lite field recorder.
// Requires AFPBoard, AFPCore, AFPFieldSurvey, AFPRadioE220 from Field Survey v0.1.
// Target: M5Stack-ATOM (ESP32), Espressif Arduino ESP32 3.x.
#include <AFPBoard.h>
#include <LittleFS.h>
#include <esp32-hal-rgb-led.h>
#include <stdio.h>
#include <string.h>

static const int kButtonPin = 39;
static const int kLedPin = 27;
static const size_t kMaxRecords = 256;
// Separate files keep the verified four-packet records intact and avoid
// pooling incomparable modes. Recompile with kCompactSurvey=false to append
// to the legacy log. L always exports the original file read-only.
static const char* const kLogPath = afp::board::kCompactSurvey ? "/survey-lite-compact.csv" : "/survey-lite.csv";
static const char kHeader[] =
    "session_id,elapsed_ms,uptime_ms,node_id,peer_id,seq,result,uplink_rssi_dbm,downlink_rssi_dbm,rtt_ms,ping_acked,tx_submitted,e220_reg03_hex,frequency_khz,sf,bw_khz\n";

HardwareSerial RadioSerial(1);
afp::e220::HardwareSerialStream stream(RadioSerial);
afp::e220::Profile profile;
afp::e220::Adapter radio(stream, afp::e220::Profile(),
                        afp::board::kTxGapMs, afp::board::kRxTurnaroundMs);
afp::Node* node = nullptr;
afp::survey::SurveyEngine* engine = nullptr;
bool radioReady = false, mounted = false, logHealthy = false;
bool sessionOpen = false, stopping = false;
size_t recordCount = 0;
uint64_t readyAtMs = 0, sessionStartMs = 0, txGuardUntilMs = 0;
bool rawPressed = false, stablePressed = false;
uint64_t changedAtMs = 0;

void showLed() {
  // Write only on changes, not on every loop. Low brightness saves battery.
  static uint32_t previous = UINT32_MAX;
  uint32_t rgb;
  if (!radioReady || !mounted || !logHealthy) rgb = 0x200000;
  else if (sessionOpen && stopping) rgb = 0x201000;
  else if (sessionOpen) rgb = 0x002000;
  else if (recordCount >= kMaxRecords) rgb = 0x180020;
  else rgb = 0x000020;
  if (rgb != previous) {
    rgbLedWrite(kLedPin, (rgb >> 16) & 255, (rgb >> 8) & 255, rgb & 255);
    previous = rgb;
  }
}

// Never auto-format or overwrite existing data. Reject malformed/truncated logs
// instead of appending a record to a partially written last line.
bool inspectLog() {
  recordCount = 0;
  if (!mounted) return false;
  if (!LittleFS.exists(kLogPath)) return true;
  File f = LittleFS.open(kLogPath, "r");
  if (!f) return false;
  for (size_t i = 0; i < sizeof(kHeader) - 1; ++i) {
    if (f.read() != static_cast<unsigned char>(kHeader[i])) {
      f.close(); return false;
    }
  }
  size_t chars = 0, commas = 0;
  while (f.available()) {
    const int ch = f.read();
    if (ch < 0) { f.close(); return false; }
    if (ch == '\n') {
      if (!chars || commas != 15) { f.close(); return false; }
      ++recordCount;
      chars = commas = 0;
      if (recordCount > kMaxRecords) { f.close(); return false; }
    } else {
      ++chars;
      if (ch == ',') ++commas;
      if (chars >= 255) { f.close(); return false; }
    }
  }
  f.close();
  return chars == 0;
}

bool appendBytes(const char* data, size_t length) {
  if (!mounted || !logHealthy) return false;
  File f = LittleFS.open(kLogPath, "a");
  if (!f) return false;
  const size_t before = f.size();
  const size_t wrote = f.write(reinterpret_cast<const uint8_t*>(data), length);
  f.flush();
  f.close();
  if (wrote != length) return false;
  // Verify the observable file length after close. This is not a guarantee
  // against arbitrary loss of power during a write.
  File check = LittleFS.open(kLogPath, "r");
  if (!check) return false;
  const bool ok = check.size() == before + length;
  check.close();
  return ok;
}

bool ensureLog() {
  if (LittleFS.exists(kLogPath)) return true;
  return appendBytes(kHeader, sizeof(kHeader) - 1);
}

void requestStop() {
  if (sessionOpen && !stopping) {
    engine->requestStop();
    stopping = true;
    Serial.println("STOPPING: finishing current measurement and queued ACK.");
  }
}

class Results : public afp::survey::SurveyListener {
 public:
  void onSample(const afp::survey::Sample& s) override {
    if (!sessionOpen || !logHealthy || recordCount >= kMaxRecords) return;
    char up[12] = {}, down[12] = {}, rtt[16] = {};
    if (s.uplinkRssiValid) snprintf(up, sizeof(up), "%d", static_cast<int>(s.uplinkRssiDbm));
    if (s.downlinkRssiValid) snprintf(down, sizeof(down), "%d", static_cast<int>(s.downlinkRssiDbm));
    if (s.rttValid) snprintf(rtt, sizeof(rtt), "%lu", static_cast<unsigned long>(s.rttMs));
    char row[256];
    const int n = snprintf(row, sizeof(row),
        "%lu,%llu,%llu,%u,%u,%lu,%s,%s,%s,%s,%u,%u,0x%02X,%lu,%u,%u\n",
        static_cast<unsigned long>(s.sessionId),
        static_cast<unsigned long long>(s.startedMs - sessionStartMs),
        static_cast<unsigned long long>(s.startedMs),
        static_cast<unsigned>(s.nodeId), static_cast<unsigned>(s.peerId),
        static_cast<unsigned long>(s.seq), afp::survey::resultName(s.result),
        up, down, rtt, static_cast<unsigned>(s.pingAcked),
        static_cast<unsigned>(s.txSubmitted), static_cast<unsigned>(profile.raw[3]),
        static_cast<unsigned long>(profile.frequencyKhz()),
        static_cast<unsigned>(profile.spreadingFactor()),
        static_cast<unsigned>(profile.bandwidthKhz()));
    if (n <= 0 || static_cast<size_t>(n) >= sizeof(row) ||
        !appendBytes(row, static_cast<size_t>(n))) {
      logHealthy = false;
      Serial.println("ERROR: record write failed; saved records retained.");
      requestStop();
      return;
    }
    ++recordCount;
    Serial.print(row);
    if (recordCount >= kMaxRecords) requestStop();
  }
  void onNodeEvent(const afp::NodeEvent& e) override {
    if (e.type == afp::NodeEventType::TxSubmitted && radioReady) {
      txGuardUntilMs = e.atMs + afp::board::kTxGapMs +
          (32ULL * 10000ULL + profile.baud() - 1) / profile.baud();
    }
  }
} results;

void received(const uint8_t* bytes, size_t length, bool valid,
              int16_t rssi, uint64_t at, void*) {
  if (node) node->receive(bytes, length, valid, rssi, at);
}

void startSession(uint64_t now) {
  if (sessionOpen || !engine || now < readyAtMs) return;
  if (!radioReady || !mounted || !logHealthy) {
    Serial.println("ERROR: radio/storage not ready; ? for help."); return;
  }
  if (recordCount >= kMaxRecords) {
    Serial.println("FULL: D to export, C to clear before another session."); return;
  }
  if (!ensureLog()) {
    logHealthy = false;
    Serial.println("ERROR: cannot create log."); return;
  }
  const uint32_t id = afp::board::randomId();
  if (!engine->start(now, id)) { Serial.println("BUSY"); return; }
  sessionStartMs = now;
  sessionOpen = true;
  stopping = false;
  Serial.printf("RECORDING session=%lu records=%u/%u\n", static_cast<unsigned long>(id),
                static_cast<unsigned>(recordCount), static_cast<unsigned>(kMaxRecords));
}

void printHelp() {
  Serial.println("Button or R: start; button or S: stop; D: dump CSV; C: clear CSV (stopped only).");
  Serial.printf("Mode: %s; D/C current file: %s; L exports legacy file.\n", afp::board::kCompactSurvey ? "COMPACT" : "LEGACY", kLogPath);
  Serial.println("F: initialize LittleFS only if mount failed (formats data filesystem; not NVS). ? : status.");
  Serial.printf("records=%u/%u, radio=%s, filesystem=%s, log=%s, state=%s\n",
      static_cast<unsigned>(recordCount), static_cast<unsigned>(kMaxRecords),
      radioReady ? "OK" : "ERROR", mounted ? "OK" : "NOT MOUNTED",
      logHealthy ? "OK" : "ERROR", sessionOpen ? (stopping ? "STOPPING" : "RECORDING") : "STOPPED");
}

void dumpLog(const char* path) {
  if (sessionOpen) { Serial.println("Stop recording first."); return; }
  if (!mounted) { Serial.println("ERROR: filesystem not mounted."); return; }
  Serial.println("=== CSV BEGIN ===");
  File f = LittleFS.open(path, "r");
  if (f) {
    while (f.available()) { const int c = f.read(); if (c < 0) break; Serial.write(static_cast<uint8_t>(c)); }
    f.close();
  } else if (!LittleFS.exists(path)) Serial.print(kHeader);
  else Serial.println("ERROR: cannot open log.");
  Serial.println(); Serial.println("=== CSV END ===");
}

void serialCommand(int key, uint64_t now) {
  switch (key) {
    case 'R': case 'r': startSession(now); break;
    case 'S': case 's': requestStop(); break;
    case 'D': case 'd': dumpLog(kLogPath); break;
    case 'L': case 'l': dumpLog("/survey-lite.csv"); break;
    case 'C': // Deliberately uppercase only; no implicit deletion.
      if (sessionOpen || !mounted) { Serial.println("Clear refused: stop and mount first."); break; }
      if (LittleFS.exists(kLogPath) && !LittleFS.remove(kLogPath)) {
        Serial.println("ERROR: could not clear log."); logHealthy = false; break;
      }
      logHealthy = inspectLog();
      Serial.println(logHealthy ? "CLEARED" : "ERROR: cannot inspect log.");
      break;
    case 'F': // Deliberate explicit initialization, not an automatic mount fallback.
      if (sessionOpen || mounted) { Serial.println("Format refused: filesystem already mounted or recording."); break; }
      Serial.println("Initializing LittleFS data filesystem; existing filesystem contents may be erased.");
      mounted = LittleFS.begin(true);
      logHealthy = mounted && inspectLog();
      Serial.println(logHealthy ? "FILESYSTEM READY" : "ERROR: filesystem/log unavailable.");
      break;
    case '?': printHelp(); break;
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(kButtonPin, INPUT); // GPIO39 has no internal pull-up; ATOM board provides it.
  rawPressed = stablePressed = digitalRead(kButtonPin) == LOW;
  changedAtMs = afp::board::nowMs();
  mounted = LittleFS.begin(false);
  logHealthy = mounted && inspectLog();
  radioReady = afp::board::loadProfile(profile);
  if (radioReady) {
    afp::board::printProfile(Serial, profile);
    RadioSerial.setRxBufferSize(512);
    RadioSerial.begin(profile.baud(), SERIAL_8N1, afp::board::kRadioRx, afp::board::kRadioTx);
    radio.setProfile(profile);
    static afp::Node mobile(radio, afp::board::nodeConfig(afp::board::kMobileId));
    static afp::survey::SurveyEngine survey(mobile, afp::board::surveyConfig(), results);
    node = &mobile; engine = &survey;
  } else Serial.println("E220 CONFIG REQUIRED: run E220ReadConfig on this Atom first.");
  readyAtMs = afp::board::nowMs() + 1000;
  Serial.println("AFP Survey Lite v0.2.0 experimental - manual start; M0=M1=0.");
  if (!mounted) Serial.println("LittleFS mount failed; do NOT format if existing data is needed. F initializes the filesystem.");
  if (mounted && !logHealthy) Serial.println("Invalid/incomplete log: D exports existing data, C clears it.");
  printHelp();
  showLed();
}

void loop() {
  const uint64_t now = afp::board::nowMs();
  const bool pressed = digitalRead(kButtonPin) == LOW;
  if (pressed != rawPressed) { rawPressed = pressed; changedAtMs = now; }
  if (rawPressed != stablePressed && now - changedAtMs >= 50) {
    stablePressed = rawPressed;
    if (stablePressed) {
      if (sessionOpen) requestStop(); else startSession(now);
    }
  }
  if (Serial.available()) serialCommand(Serial.read(), now);
  if (radioReady && now >= readyAtMs) {
    radio.poll(now, received);
    engine->update(now, afp::survey::GnssFix());
    node->update(now);
    if (sessionOpen && engine->stopped() && node->queued() == 0 && now >= txGuardUntilMs) {
      sessionOpen = stopping = false;
      Serial.printf("%s records=%u/%u\n", !logHealthy ? "ERROR" : recordCount >= kMaxRecords ? "FULL / SAVED" : "SAVED",
                    static_cast<unsigned>(recordCount), static_cast<unsigned>(kMaxRecords));
    }
  }
  showLed();
  delay(1);
}
