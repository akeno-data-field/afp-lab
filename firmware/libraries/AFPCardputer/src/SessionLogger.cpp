#include "AFPCardputer.h"

#include <SPI.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

namespace afp {
namespace mobile {
namespace {
static const uint32_t kFlushIntervalMs = 1000;

// One bounded row, shared by the four low-rate streams. No unbounded String
// concatenation; truncation is an explicit logging failure.
class Row {
 public:
  Row() : used_(0), first_(true), good_(true) { data_[0] = '\0'; }
  void empty() { comma(); }
  void text(const char* text) {
    comma(); append("\"");
    if (text) for (const char* p = text; *p; ++p) {
      if (*p == '"') append("\"\"");
      else if (*p == '\r' || *p == '\n') append(" ");
      else append("%c", *p);
    }
    append("\"");
  }
  void integer(uint64_t n) { comma(); append("%llu", static_cast<unsigned long long>(n)); }
  void signedInteger(int32_t n) { comma(); append("%ld", static_cast<long>(n)); }
  void number(double n, unsigned decimals) {
    if (!isfinite(n)) { empty(); return; }
    comma(); append("%.*f", static_cast<int>(decimals), n);
  }
  void flag(bool b) { integer(b ? 1 : 0); }
  const char* finish() { append("\n"); return good_ ? data_ : 0; }
 private:
  char data_[640];
  size_t used_;
  bool first_, good_;
  void comma() { if (!first_) append(","); first_ = false; }
  void append(const char* format, ...) {
    if (!good_) return;
    va_list args;
    va_start(args, format);
    const int n = vsnprintf(data_ + used_, sizeof(data_) - used_, format, args);
    va_end(args);
    if (n < 0 || static_cast<size_t>(n) >= sizeof(data_) - used_) good_ = false;
    else used_ += static_cast<size_t>(n);
  }
};

void utc(Row& row, const survey::GnssFix& fix) {
  if (fix.utcValid && fix.utc[0]) row.text(fix.utc); else row.empty();
}
void clockFields(Row& row, const survey::GnssFix& fix) {
  row.text(survey::utcSourceName(fix.utcSource));
  if (fix.utcValid && fix.utcSyncAgeMs != UINT32_MAX) row.integer(fix.utcSyncAgeMs); else row.empty();
}
void batteryFields(Row& row, int mv, int pct) {
  if (mv > 0) row.integer(mv); else row.empty();
  if (pct >= 0 && pct <= 100) row.integer(pct); else row.empty();
}
void location(Row& row, const survey::GnssFix& fix) {
  if (fix.locationValid) {
    row.number(fix.latitude, 7); row.number(fix.longitude, 7);
  } else { row.empty(); row.empty(); }
  if (fix.altitudeValid) row.number(fix.altitudeM, 2); else row.empty();
  if (fix.speedValid) row.number(fix.speedKmh, 2); else row.empty();
  if (fix.satellitesValid) row.integer(fix.satellites); else row.empty();
  row.flag(fix.locationValid);
  if (fix.ageMs == UINT32_MAX) row.empty(); else row.integer(fix.ageMs);
}

// Firmware revision is a compile-time identifier. Escape it even when a user
// supplies another string so that session.json remains a valid JSON document.
bool jsonString(const char* value, char* out, size_t size) {
  size_t used = 0;
  if (!value) value = "unknown";
  for (const unsigned char* p = reinterpret_cast<const unsigned char*>(value); *p; ++p) {
    if (*p < 32 || *p == '"' || *p == '\\') {
      if (used + 6 >= size) return false;
      const int n = snprintf(out + used, size - used, "\\u%04x", *p);
      if (n != 6) return false;
      used += 6;
    } else {
      if (used + 1 >= size) return false;
      out[used++] = *p;
    }
  }
  out[used] = '\0';
  return true;
}
} // namespace

SessionInfo::SessionInfo()
    : sessionId(0), nodeId(2), peerId(1), intervalMs(10000),
      responseTimeoutMs(15000), maxFixAgeMs(2500), radioUartBaud(9600),
      radioTxGuardMs(0), radioSettingsVerified(false), radioRssiEnabled(false),
      radioFixedMode(false), compactAck(false), requestStatus(false), radioChannel(0), firmwareRevision("unknown") {
  memset(radioRegisters, 0, sizeof(radioRegisters));
}

SessionLogger::SessionLogger()
    : mounted_(false), active_(false), healthy_(false), startedMs_(0),
      lastFlushMs_(0), samplesWritten_(0) {
  directory_[0] = error_[0] = '\0';
}

bool SessionLogger::beginSd() {
  if (active_) return healthy_;
  // Retain legacy SPI CS deselection; no Cap radio is required or initialized.
  pinMode(kSx1262Cs, OUTPUT);
  digitalWrite(kSx1262Cs, HIGH);
  pinMode(kSdCs, OUTPUT);
  digitalWrite(kSdCs, HIGH);
  if (mounted_) SD.end();
  SPI.begin(kSdSck, kSdMiso, kSdMosi, kSdCs);
  mounted_ = SD.begin(kSdCs, SPI, 4000000) && SD.cardType() != CARD_NONE;
  healthy_ = mounted_;
  if (!mounted_) return fail("SD mount failed");
  error_[0] = '\0';
  return true;
}

bool SessionLogger::beginSession(const SessionInfo& info, uint64_t nowMs) {
  if (active_) return false;
  if (!mounted_ && !beginSd()) return false;
  healthy_ = true;
  error_[0] = '\0';
  if (!SD.exists("/survey") && !SD.mkdir("/survey")) return fail("SD mkdir failed");
  bool unused = false;
  for (unsigned collision = 0; collision < 1000; ++collision) {
    snprintf(directory_, sizeof(directory_), "/survey/%08lx-%03u",
             static_cast<unsigned long>(info.sessionId), collision);
    if (!SD.exists(directory_)) { unused = true; break; }
  }
  if (!unused) return fail("No unused session directory");
  if (!SD.mkdir(directory_)) return fail("Session mkdir failed");
  char path[100];
  snprintf(path, sizeof(path), "%s/survey.csv", directory_);
  survey_ = SD.open(path, FILE_WRITE);
  snprintf(path, sizeof(path), "%s/track.csv", directory_);
  track_ = SD.open(path, FILE_WRITE);
  snprintf(path, sizeof(path), "%s/events.csv", directory_);
  events_ = SD.open(path, FILE_WRITE);
  if (!survey_ || !track_ || !events_) return fail("CSV open failed");
  startedMs_ = lastFlushMs_ = nowMs;
  samplesWritten_ = 0;
  multiRadio_ = info.multiRadio;
  active_ = true;
  if (!write(survey_, "utc,elapsed_ms,node_id,peer_id,seq,lat,lon,alt_m,speed_kmh,satellites,gnss_valid,fix_age_ms,uplink_rssi_dbm,downlink_rssi_dbm,rtt_ms,result,session_id,completed_elapsed_ms,tx_submitted,ping_acked,utc_valid,alt_valid,speed_valid,utc_source,utc_sync_age_ms,mobile_battery_mv_at_completion,mobile_battery_pct_at_completion,fixed_boot_id,fixed_uptime_s,fixed_keepalive,fixed_battery_mv") ||
      !write(survey_, multiRadio_ ? ",radio_mode,comparison_cycle_id,frequency_mhz,channel,requested_phy_rate,tx_setting_dbm,tx_setting_source,mac_status,callback_fault\n" : "\n") ||
      !write(track_, "utc,elapsed_ms,lat,lon,alt_m,speed_kmh,satellites,gnss_valid,fix_age_ms,utc_valid,alt_valid,speed_valid,utc_source,utc_sync_age_ms,mobile_battery_mv,mobile_battery_pct\n") ||
      !write(events_, "utc,elapsed_ms,event,lat,lon,gnss_valid,fix_age_ms,detail,utc_source,utc_sync_age_ms\n")) return false;

  char revision[192];
  if (!jsonString(info.firmwareRevision, revision, sizeof(revision)))
    return fail("Firmware revision too long");
  char metadata[3400];
  char extra[1080] = {};
  if (multiRadio_) {
    char selection[64], cap[20] = "null";
    if (!jsonString(info.radioSelection, selection, sizeof(selection))) return fail("Invalid radio selection");
    if (info.espCapKnown) snprintf(cap,sizeof(cap),"%d",int(info.espCapQdbm));
    const int count = snprintf(extra,sizeof(extra),
      "  \"radio_selection\": \"%s\",\n"
      "  \"e220_version_register\": %u,\n"
      "  \"gnss_uart_baud\": %lu,\n"
      "  \"gnss_uart_policy\": \"%s\",\n"
      "  \"gnss_baud_confirmed_at_start\": %s,\n"
      "  \"esp_now\": {\"ready\": %s, \"channel\": 1, \"frequency_mhz\": 2412, \"tx_cap_qdbm\": %s, \"normal_requested_bps\": 1000000, \"lr_requested_bps\": 250000, \"phy_verified\": false},\n"
      "  \"per_mode_timing_ms\": {\"lora\": [10000,15000], \"esp_now\": [10000,1500], \"esp_now_lr\": [10000,1500]},\n"
      "  \"comparison_policy\": \"sequential; one pending attempt; mode order is the selected subset of LoRa/NOW/LR; switches end partial cycles; no catch-up\",\n",
      selection, static_cast<unsigned>(info.e220Version), static_cast<unsigned long>(info.gnssBaud), info.gnssAuto?"auto":"manual", info.gnssDetected?"true":"false", info.espReady?"true":"false",cap);
    if (count < 0 || static_cast<size_t>(count) >= sizeof(extra)) return fail("Metadata buffer overflow");
  }
  // Never disclose the module key; the hardware readback cannot reveal it.
  const int n = snprintf(metadata, sizeof(metadata),
      "{\n  \"schema\": \"%s\",\n"
      "  \"firmware_revision\": \"%s\",\n  \"session_id\": %lu,\n"
      "  \"node_id\": %u, \"peer_id\": %u,\n"
      "  \"board\": \"M5Stack Cardputer-Adv\",\n"
      "  \"gnss\": \"%s\",\n"
      "%s"
      "  \"boot_monotonic_start_ms\": %llu,\n"
      "  \"measurement_interval_ms\": %lu, \"response_timeout_ms\": %lu,\n"
      "  \"gnss_track_interval_ms\": 1000, \"max_fix_age_ms\": %lu,\n"
      "  \"utc_semantics\": \"GNSS-anchored monotonic estimate at observation; utc_source and utc_sync_age_ms distinguish holdover; blank before anchor\",\n"
      "  \"altitude_reference\": \"NMEA GGA mean sea level, metres\",\n"
      "  \"survey_mode\": \"%s\",\n"
      "  \"rtt_semantics\": \"local monotonic host request to validated response; includes queue and processing\",\n"
      "  \"success_denominator\": \"SUCCESS + TIMEOUT; excludes local TX_REJECTED and TX_ERROR\",\n"
      "  \"rf_completion_observable\": false,\n"
      "  \"radio\": {\"model\": \"M5Stack E220-920 JP\",\n"
      "    \"profile_source\": \"esp32_nvs_readback\",\n"
      "    \"saved_readback_present\": %s, \"uart_baud\": %lu,\n"
      "    \"live_radio_configuration_verified\": false,\n"
      "    \"tx_guard_ms\": %lu, \"channel\": %u,\n"
      "    \"rssi_enabled\": %s, \"fixed_mode\": %s,\n"
      "    \"registers_00_to_05_hex\": \"%02X%02X%02X%02X%02X%02X\",\n"
      "    \"key_registers_06_07\": \"not logged; not readable\"},\n"
      "  \"storage\": {\"flush_interval_ms\": %lu, \"power_loss_durability_guaranteed\": false}\n}\n",
      multiRadio_ ? "afp-field-survey-3" : "afp-field-survey-2",
      revision, static_cast<unsigned long>(info.sessionId), info.nodeId, info.peerId,
      multiRadio_ ? "NMEA UART (Cap or external; physical source unknown)" : "Cap LoRa-1262 ATGM336H", extra,
      static_cast<unsigned long long>(nowMs), static_cast<unsigned long>(info.intervalMs),
      static_cast<unsigned long>(info.responseTimeoutMs), static_cast<unsigned long>(info.maxFixAgeMs),
      info.compactAck ? (info.requestStatus ? "compact_status" : "compact_ack") : "legacy_pong",
      info.radioSettingsVerified ? "true" : "false", static_cast<unsigned long>(info.radioUartBaud),
      static_cast<unsigned long>(info.radioTxGuardMs), info.radioChannel,
      info.radioRssiEnabled ? "true" : "false", info.radioFixedMode ? "true" : "false",
      info.radioRegisters[0], info.radioRegisters[1], info.radioRegisters[2],
      info.radioRegisters[3], info.radioRegisters[4], info.radioRegisters[5],
      static_cast<unsigned long>(kFlushIntervalMs));
  if (n < 0 || static_cast<size_t>(n) >= sizeof(metadata)) return fail("Metadata buffer overflow");
  snprintf(path, sizeof(path), "%s/session.json", directory_);
  File meta = SD.open(path, FILE_WRITE);
  if (!meta) return fail("Metadata open failed");
  const bool metadataWritten = write(meta, metadata);
  meta.flush();
  const bool metadataError = meta.getWriteError() != 0;
  meta.close();
  if (!metadataWritten) return false;
  if (metadataError) return fail("Metadata flush failed");
  return flush(nowMs, true);
}

bool SessionLogger::write(File& file, const char* text) {
  if (!healthy_) return false;
  if (!text) return fail("CSV row buffer overflow");
  if (!file) return fail("File not open");
  const size_t length = strlen(text);
  if (file.write(reinterpret_cast<const uint8_t*>(text), length) != length ||
      file.getWriteError()) return fail("SD write failed");
  return true;
}

bool SessionLogger::logSample(const survey::Sample& sample, int batteryMv, int batteryPercent, const RadioObservation& radio) {
  if (!recording()) return false;
  Row row;
  utc(row, sample.fix);
  row.integer(sample.startedMs >= startedMs_ ? sample.startedMs - startedMs_ : 0);
  row.integer(sample.nodeId); row.integer(sample.peerId); row.integer(sample.seq);
  location(row, sample.fix);
  if (sample.uplinkRssiValid) row.signedInteger(sample.uplinkRssiDbm); else row.empty();
  if (sample.downlinkRssiValid) row.signedInteger(sample.downlinkRssiDbm); else row.empty();
  if (sample.rttValid) row.integer(sample.rttMs); else row.empty();
  row.text(survey::resultName(sample.result)); row.integer(sample.sessionId);
  row.integer(sample.completedMs >= startedMs_ ? sample.completedMs - startedMs_ : 0);
  row.flag(sample.txSubmitted); row.flag(sample.pingAcked);
  row.flag(sample.fix.utcValid); row.flag(sample.fix.altitudeValid); row.flag(sample.fix.speedValid);
  clockFields(row, sample.fix);
  batteryFields(row, batteryMv, batteryPercent);
  if (sample.fixedStatusValid) {
    row.integer(sample.fixedBootId); row.integer(sample.fixedUptimeS); row.flag(sample.fixedKeepAlive);
    row.empty(); // TailBat voltage is not observable in this hardware.
  } else { row.empty(); row.empty(); row.empty(); row.empty(); }
  if (multiRadio_) {
    row.text(radio.mode); row.integer(radio.cycleId);
    if (radio.frequencyMhz > 0) row.number(radio.frequencyMhz,3); else row.empty();
    row.integer(radio.channel); row.text(radio.phy);
    if (radio.txCapKnown) row.number(radio.txCapDbm,2); else row.empty();
    row.text(radio.txSettingSource);
    if (radio.macStatus >= 0) row.integer(radio.macStatus); else row.empty();
    row.flag(radio.callbackFault);
  }
  if (!write(survey_, row.finish())) return false;
  ++samplesWritten_;
  return true;
}

bool SessionLogger::logTrack(const survey::GnssFix& fix, uint64_t nowMs, int batteryMv, int batteryPercent) {
  if (!recording()) return false;
  Row row;
  utc(row, fix); row.integer(nowMs >= startedMs_ ? nowMs - startedMs_ : 0);
  location(row, fix);
  row.flag(fix.utcValid); row.flag(fix.altitudeValid); row.flag(fix.speedValid);
  clockFields(row, fix); batteryFields(row, batteryMv, batteryPercent);
  return write(track_, row.finish());
}

bool SessionLogger::logEvent(const char* event, uint64_t nowMs,
                            const survey::GnssFix& fix, const char* detail) {
  if (!recording()) return false;
  Row row;
  utc(row, fix); row.integer(nowMs >= startedMs_ ? nowMs - startedMs_ : 0); row.text(event);
  if (fix.locationValid) { row.number(fix.latitude, 7); row.number(fix.longitude, 7); }
  else { row.empty(); row.empty(); }
  row.flag(fix.locationValid);
  if (fix.ageMs == UINT32_MAX) row.empty(); else row.integer(fix.ageMs);
  row.text(detail); clockFields(row, fix);
  return write(events_, row.finish());
}

bool SessionLogger::flush(uint64_t nowMs, bool force) {
  if (!recording()) return false;
  if (!force && nowMs - lastFlushMs_ < kFlushIntervalMs) return true;
  survey_.flush(); track_.flush(); events_.flush();
  lastFlushMs_ = nowMs;
  if (survey_.getWriteError() || track_.getWriteError() || events_.getWriteError())
    return fail("SD flush failed");
  return true;
}

void SessionLogger::closeFiles() {
  if (survey_) survey_.close();
  if (track_) track_.close();
  if (events_) events_.close();
  active_ = false;
}

bool SessionLogger::close(uint64_t nowMs, bool normalEnd) {
  const bool wasActive = active_;
  bool ok = healthy_;
  if (active_ && healthy_) ok = flush(nowMs, true);
  closeFiles();
  if (ok && wasActive && normalEnd) {
    // Marker is written only after normal stop and CSV flush/close. A missing
    // or incomplete marker means completion was not confirmed, not why.
    char path[100]; snprintf(path, sizeof(path), "%s/completion.json", directory_);
    File marker = SD.open(path, FILE_WRITE);
    if (!marker) return fail("Completion marker open failed");
    char content[160]; snprintf(content,sizeof(content),
      "{\"status\":\"complete\",\"samples\":%lu,\"elapsed_ms\":%llu}\n",
      static_cast<unsigned long>(samplesWritten_),
      static_cast<unsigned long long>(nowMs >= startedMs_ ? nowMs - startedMs_ : 0));
    const bool written = write(marker,content); marker.flush();
    const bool error = marker.getWriteError() != 0; marker.close();
    if (!written || error) return fail("Completion marker write failed");
  }
  return ok;
}

bool SessionLogger::fail(const char* reason) {
  snprintf(error_, sizeof(error_), "%s", reason ? reason : "Storage error");
  // Best effort diagnostic only: media failure can make even this unwritable.
  // Serial and the visible SD ERR remain the authoritative error notification.
  if (active_ && events_) {
    Row row;
    row.empty(); row.empty(); row.text("storage_error");
    row.empty(); row.empty(); row.flag(false); row.empty(); row.text(error_);
    row.text("unknown"); row.empty();
    const char* diagnostic = row.finish();
    if (diagnostic) events_.write(reinterpret_cast<const uint8_t*>(diagnostic), strlen(diagnostic));
    events_.flush();
  }
  Serial.print("AFP storage error: "); Serial.println(error_);
  healthy_ = false;
  closeFiles();
  mounted_ = false;
  return false;
}

} // namespace mobile
} // namespace afp
