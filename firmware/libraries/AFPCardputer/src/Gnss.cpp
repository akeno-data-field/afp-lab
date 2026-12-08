#include "AFPCardputer.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

namespace afp {
namespace mobile {
namespace {

int hexValue(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  return -1;
}

bool number(const char* text, double& value) {
  if (!text || !text[0]) return false;
  char* end = 0;
  value = strtod(text, &end);
  return end != text && *end == '\0' && isfinite(value);
}

bool coordinatePresent(const char* value, const char* direction,
                       bool latitude) {
  double n;
  if (!number(value, n) || n < 0) return false;
  const double degree = floor(n / 100.0);
  const double minute = n - degree * 100.0;
  if (minute < 0 || minute >= 60 || degree > (latitude ? 90 : 180)) return false;
  if (degree == (latitude ? 90 : 180) && minute != 0) return false;
  if (!direction || direction[1]) return false;
  return latitude ? (direction[0] == 'N' || direction[0] == 'S')
                  : (direction[0] == 'E' || direction[0] == 'W');
}

bool digits(const char* p, size_t n) {
  if (!p || strlen(p) < n) return false;
  for (size_t i = 0; i < n; ++i)
    if (p[i] < '0' || p[i] > '9') return false;
  return true;
}

unsigned twoDigits(const char* p) { return 10U * (p[0] - '0') + p[1] - '0'; }

bool rmcUtc(const char* time, const char* date, char* out, size_t capacity) {
  if (!digits(time, 6) || !digits(date, 6) || strlen(date) != 6) return false;
  const unsigned hour = twoDigits(time), minute = twoDigits(time + 2);
  const unsigned second = twoDigits(time + 4), day = twoDigits(date);
  const unsigned month = twoDigits(date + 2), year = 2000U + twoDigits(date + 4);
  const unsigned days[] = {0,31,28,31,30,31,30,31,31,30,31,30,31};
  if (hour > 23 || minute > 59 || second > 60 || month < 1 || month > 12)
    return false;
  unsigned monthDays = days[month];
  if (month == 2 && (year % 4 == 0) && (year % 100 != 0 || year % 400 == 0))
    ++monthDays;
  if (day < 1 || day > monthDays) return false;
  unsigned millis = 0;
  const size_t n = strlen(time);
  if (n > 6) {
    if (time[6] != '.' || n == 7) return false;
    for (size_t i = 7; i < n; ++i)
      if (time[i] < '0' || time[i] > '9') return false;
    for (size_t i = 0; i < 3; ++i)
      millis = millis * 10 + (7 + i < n ? time[7 + i] - '0' : 0);
  }
  const int count = snprintf(out, capacity, "%04u-%02u-%02uT%02u:%02u:%02u.%03uZ",
                             year, month, day, hour, minute, second, millis);
  return count > 0 && static_cast<size_t>(count) < capacity;
}

uint32_t boundedAge(uint64_t now, uint64_t at) {
  if (now < at || now - at > UINT32_MAX) return UINT32_MAX;
  return static_cast<uint32_t>(now - at);
}
} // namespace

Gnss::Gnss(HardwareSerial& serial)
    : serial_(serial), sentenceLength_(0), collecting_(false), rmcAtMs_(0),
      ggaAtMs_(0), haveRmc_(false), haveGga_(false) {
  sentence_[0] = '\0';
}

void Gnss::begin(uint32_t baud) {
  // GNSS UART and E220 UART are separate. No commands change receiver mode.
  // Reconfiguration never clears the UTC anchor or invents a fix.
  collecting_ = false; sentenceLength_ = 0;
  if (uartStarted_) { for (size_t i=0; i<2048 && serial_.available()>0; ++i) serial_.read(); }
  else serial_.setRxBufferSize(2048);
  uartStarted_ = true;
  serial_.begin(baud, SERIAL_8N1, kGnssRx, kGnssTx);
}

void Gnss::poll(uint64_t nowMs) {
  // Keep other services runnable even when a noisy serial device never idles.
  for (size_t count = 0; count < 1024 && serial_.available() > 0; ++count) {
    const int b = serial_.read();
    if (b < 0) break;
    const char c = static_cast<char>(b);
    gps_.encode(c);
    if (c == '$') {
      sentenceLength_ = 0;
      collecting_ = true;
    }
    if (!collecting_) continue;
    if (c == '\n') {
      sentence_[sentenceLength_] = '\0';
      parseSentence(nowMs);
      collecting_ = false;
    } else if (c != '\r') {
      if (sentenceLength_ + 1 < sizeof(sentence_))
        sentence_[sentenceLength_++] = c;
      else
        collecting_ = false;  // Drop oversize noise; wait for the next '$'.
    }
  }
}

void Gnss::parseSentence(uint64_t nowMs) {
  if (sentenceLength_ < 10 || sentence_[0] != '$') return;
  char* star = strchr(sentence_, '*');
  if (!star || strlen(star) != 3) return;
  const int h = hexValue(star[1]), l = hexValue(star[2]);
  if (h < 0 || l < 0) return;
  uint8_t check = 0;
  for (const char* p = sentence_ + 1; p < star; ++p) check ^= *p;
  if (check != static_cast<uint8_t>((h << 4) | l)) return;
  // TinyGPSPlus 1.0.3 recognizes GP/GN RMC/GGA only. Normalize the talker
  // *after* verifying the original checksum for other standard GNSS talkers.
  // Field bytes stay unchanged. This prevents a valid GL/GB/BD sentence from
  // accidentally being associated with the previous GP/GN location.
  const bool standardTalker = sentence_[1] == 'G' && strchr("PNABL", sentence_[2]);
  const bool beiDouTalker = sentence_[1] == 'B' && sentence_[2] == 'D';
  if (!standardTalker && !beiDouTalker) return;
  if (sentence_[1] != 'G' || (sentence_[2] != 'P' && sentence_[2] != 'N')) {
    sentence_[1] = 'G'; sentence_[2] = 'N';
    check = 0;
    for (const char* p = sentence_ + 1; p < star; ++p) check ^= *p;
    static const char hex[] = "0123456789ABCDEF";
    star[1] = hex[check >> 4]; star[2] = hex[check & 15];
    for (size_t i = 0; i < sentenceLength_; ++i) gps_.encode(sentence_[i]);
    gps_.encode('\r'); gps_.encode('\n');
  }
  *star = '\0';
  char* fields[20];
  size_t count = 1;
  fields[0] = sentence_ + 1;
  for (char* p = fields[0]; *p && count < 20; ++p) {
    if (*p == ',') {
      *p = '\0';
      fields[count++] = p + 1;
    }
  }
  // Ignore unsupported vendor sentences rather than reuse cached coordinates.
  if (strlen(fields[0]) != 5 || fields[0][0] != 'G' ||
      !strchr("PNABL", fields[0][1])) return;
  const char* type = fields[0] + 2;
  if (!strcmp(type, "RMC") && count > 9) {
    ++nmeaCount_;
    haveRmc_ = true;
    rmcAtMs_ = nowMs;
    fix_.locationValid = fields[2][0] == 'A' && fields[2][1] == '\0' &&
        coordinatePresent(fields[3], fields[4], true) &&
        coordinatePresent(fields[5], fields[6], false) && gps_.location.isValid();
    if (fix_.locationValid) {
      fix_.latitude = gps_.location.lat();
      fix_.longitude = gps_.location.lng();
    }
    fix_.utc[0] = '\0';
    fix_.utcValid = rmcUtc(fields[1], fields[9], fix_.utc, sizeof(fix_.utc));
    if (fix_.utcValid) clock_.sync(fix_.utc, nowMs, fix_.locationValid);
    double knots;
    fix_.speedValid = fix_.locationValid && number(fields[7], knots) && knots >= 0 &&
                      gps_.speed.isValid();
    if (fix_.speedValid) fix_.speedKmh = static_cast<float>(gps_.speed.kmph());
    if (!fix_.locationValid) fix_.altitudeValid = false;
  } else if (!strcmp(type, "GGA") && count > 10) {
    ++nmeaCount_;
    haveGga_ = true;
    ggaAtMs_ = nowMs;
    double quality, altitude, satellites;
    const bool valid = number(fields[6], quality) && quality > 0;
    // An explicit loss of fix invalidates old position immediately. A valid
    // RMC will restore its coordinate/time pair; no synthetic coordinates.
    if (!valid) {
      fix_.locationValid = false;
      fix_.speedValid = false;
    }
    fix_.altitudeValid = valid && number(fields[9], altitude) &&
                        !strcmp(fields[10], "M") && gps_.altitude.isValid();
    if (fix_.altitudeValid) fix_.altitudeM = static_cast<float>(gps_.altitude.meters());
    fix_.satellitesValid = number(fields[7], satellites) && satellites >= 0 &&
                          satellites <= 65535 && floor(satellites) == satellites;
    if (fix_.satellitesValid) fix_.satellites = static_cast<uint16_t>(satellites);
  }
}

survey::GnssFix Gnss::snapshot(uint64_t nowMs, uint32_t maxAgeMs) {
  survey::GnssFix out = fix_;
  out.capturedMs = nowMs;
  out.ageMs = haveRmc_ ? boundedAge(nowMs, rmcAtMs_) : UINT32_MAX;
  if (!haveRmc_ || out.ageMs > maxAgeMs) {
    out.locationValid = out.speedValid = false;
  }
  if (!haveGga_ || boundedAge(nowMs, ggaAtMs_) > maxAgeMs) {
    out.altitudeValid = out.satellitesValid = false;
  }
  if (!out.locationValid) out.altitudeValid = out.speedValid = false;
  out.utcValid = clock_.read(nowMs, out.utc, sizeof(out.utc), out.utcSyncAgeMs);
  out.utcSource = !out.utcValid ? survey::UtcSource::Unknown :
      (out.utcSyncAgeMs <= maxAgeMs ? survey::UtcSource::GnssAnchored : survey::UtcSource::Holdover);
  return out;
}

} // namespace mobile
} // namespace afp
