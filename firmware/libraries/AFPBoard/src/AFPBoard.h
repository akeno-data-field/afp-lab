#pragma once

#include <Arduino.h>
#include <Preferences.h>
#include <esp_timer.h>
#include <esp_system.h>
#include <AFPRadioE220.h>
#include <AFPFieldSurvey.h>

namespace afp {
namespace board {

static const char kFirmwareVersion[] = "field-survey-0.4.1-experimental";
static const uint16_t kFixedId = 1;
static const uint16_t kMobileId = 2;
// Grove RX is the white wire; TX is yellow. No M0/M1/AUX on this connector.
#if defined(CONFIG_IDF_TARGET_ESP32S3)
static const int kRadioRx = 1, kRadioTx = 2;
#else
static const int kRadioRx = 32, kRadioTx = 26;
#endif
// The upgraded responder handles both modes. Set false for a controlled
// comparison or when using a v0.1 fixed station. No silent fallback.
static const bool kCompactSurvey = true;
// Cardputer only. Survey Lite remains v0.2-compatible.
static const bool kMobileRequestStatus = true;
static const uint32_t kIntervalMs = 10000;
static const uint32_t kResponseTimeoutMs = 15000;
static const uint32_t kMaxFixAgeMs = 2500;
// Conservative host pacing, not an RF-completion claim or a regulatory model.
static const uint32_t kTxGapMs = 5000;
static const uint32_t kRxTurnaroundMs = 100;

inline uint64_t nowMs() {
  return static_cast<uint64_t>(esp_timer_get_time()) / 1000ULL;
}

inline uint32_t randomId() {
  uint32_t value = esp_random();
  return value ? value : 1;
}

inline NodeConfig nodeConfig(uint16_t id) {
  NodeConfig c;
  c.address = id;
  c.initialSequence = randomId();
  c.ackDelayMs = 200;
  return c;
}

inline survey::SurveyConfig surveyConfig() {
  survey::SurveyConfig c;
  c.peerId = kFixedId;
  c.intervalMs = kIntervalMs;
  c.responseTimeoutMs = kResponseTimeoutMs;
  c.maxFixAgeMs = kMaxFixAgeMs;
  c.compactAck = kCompactSurvey;
  return c;
}

// This is a copy of observed settings, not a command to the radio. It survives
// ordinary firmware uploads, but not an "erase all flash" upload.
inline bool loadProfile(e220::Profile& profile) {
  Preferences prefs;
  if (!prefs.begin("afp-e220", true)) return false;
  uint8_t bytes[e220::kRegisterCount] = {};
  const bool ok = prefs.getUChar("schema", 0) == 1 &&
      prefs.getBytesLength("registers") == sizeof(bytes) &&
      prefs.getBytes("registers", bytes, sizeof(bytes)) == sizeof(bytes);
  prefs.end();
  return ok && profile.setRegisters(bytes);
}

inline bool saveProfile(const e220::Profile& profile) {
  if (!profile.known) return false;
  Preferences prefs;
  if (!prefs.begin("afp-e220", false)) return false;
  // Invalidate first: interrupted writes must not leave a trusted mixed record.
  bool ok = prefs.putUChar("schema", 0) == 1;
  ok = ok && prefs.putBytes("registers", profile.raw, e220::kRegisterCount) ==
      e220::kRegisterCount;
  if (ok) ok = prefs.putUChar("schema", 1) == 1;
  prefs.end();
  return ok;
}

inline void printProfile(Print& out, const e220::Profile& p) {
  out.println("E220 profile copied from local register readback (not a live read).");
  out.print("Readable registers: ");
  for (size_t i = 0; i < 6; ++i) {
    if (p.raw[i] < 16) out.print('0');
    out.print(p.raw[i], HEX); out.print(i == 5 ? '\n' : ' ');
  }
  out.print("UART baud: "); out.println(p.baud());
  out.print("Module address: "); out.println(p.address());
  out.print("Channel: "); out.println(p.channel());
  out.print("Frequency kHz: "); out.println(p.frequencyKhz());
  out.print("SF / BW kHz: "); out.print(p.spreadingFactor());
  out.print(" / "); out.println(p.bandwidthKhz());
  out.print("Mode: "); out.println(p.fixedTransmission() ? "fixed" : "transparent");
  out.print("Packet RSSI: "); out.println(p.packetRssiEnabled() ? "enabled" : "disabled");
  out.print("Effective subpacket bytes: "); out.println(p.effectiveSubpacketBytes());
  out.println("Module key is write-only and is not verified by readback.");
}

} // namespace board
} // namespace afp
