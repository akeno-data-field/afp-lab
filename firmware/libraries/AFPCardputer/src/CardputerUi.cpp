#include "AFPCardputer.h"

#include <stdio.h>
#include <string.h>

namespace afp {
namespace mobile {
namespace {
const uint16_t bg = 0x0842, textColor = 0xe73c, muted = 0x94b2, grid = 0x2947;
const uint16_t up = 0x4ee9, down = 0x3d9f, red = 0xfbae, amber = 0xfd43;
const uint32_t windowMs = 300000;

bool contains(const Keyboard_Class::KeysState& keys, char lower, char upper) {
  for (char c : keys.word) if (c == lower || c == upper) return true;
  return false;
}

int graphY(int16_t rssi) {
  const int value = rssi > -50 ? -50 : (rssi < -130 ? -130 : rssi);
  return 32 + (-50 - value) * 62 / 80;
}

void numberOrDash(char* buffer, size_t size, bool valid, int32_t value) {
  if (valid) snprintf(buffer, size, "%ld", static_cast<long>(value));
  else snprintf(buffer, size, "--");
}

void percentage(char* buffer, size_t size, const survey::Statistics& stats) {
  float percent;
  if (stats.successPercent(percent)) snprintf(buffer, size, "%.1f%%", percent);
  else snprintf(buffer, size, "--");
}
} // namespace

UiState::UiState()
    : running(false), stopping(false), radioReady(false), sdReady(false),
      recording(false), batteryMv(-1), batteryPercent(-1), intervalMs(10000),
      responseTimeoutMs(15000), message(0) {}

CardputerUi::CardputerUi()
    : canvas_(&M5Cardputer.Display), canvasReady_(false), graphView_(true),
      soundEnabled_(true), backlightEnabled_(true), oldTab_(false),
      oldEnter_(false), oldSpace_(false), oldM_(false), oldS_(false),
      oldDelete_(false), lastRenderMs_(0), stopConfirmUntilMs_(0),
      secondToneAtMs_(0), secondToneHz_(0) {}

void CardputerUi::begin() {
  M5Cardputer.Display.setRotation(0); // Adv + M5GFX 0.3.x, field-confirmed orientation.
  M5Cardputer.Display.setBrightness(120);
  canvas_.setColorDepth(16);
  canvasReady_ = canvas_.createSprite(240, 135) != 0;
  if (canvasReady_) {
    canvas_.setTextFont(1);
    canvas_.setTextSize(1);
    canvas_.setTextWrap(false);
  } else {
    M5Cardputer.Display.fillScreen(bg);
    M5Cardputer.Display.setTextSize(1);
    M5Cardputer.Display.setTextColor(red, bg);
    M5Cardputer.Display.drawString("Display buffer failed", 5, 10);
  }
  M5Cardputer.Speaker.setVolume(40);
}

UiActions CardputerUi::poll(uint64_t nowMs, bool measuring, bool pending) {
  M5Cardputer.update();
  const auto& keys = M5Cardputer.Keyboard.keysState();
  const bool m = contains(keys, 'm', 'M'), s = contains(keys, 's', 'S');
  UiActions actions;
  char modeKey = 0;
  for (char c:keys.word) if(c >= '1' && c <= '4') { modeKey=c; break; }
  const bool v=contains(keys,'v','V');
  if(!measuring && !pending && modeKey && modeKey!=oldModeKey_) { actions.selectMode=modeKey-'1'; lastRenderMs_=0; }
  if(v && !oldV_) { actions.nextRadioView=true; lastRenderMs_=0; }
  oldModeKey_=modeKey; oldV_=v;
  if (keys.tab && !oldTab_) { graphView_ = !graphView_; lastRenderMs_ = 0; }
  if (keys.space && !oldSpace_) {
    backlightEnabled_ = !backlightEnabled_;
    M5Cardputer.Display.setBrightness(backlightEnabled_ ? 120 : 0);
    lastRenderMs_ = 0;
  }
  if (s && !oldS_) {
    soundEnabled_ = !soundEnabled_;
    if (!soundEnabled_) { M5Cardputer.Speaker.stop(); secondToneAtMs_ = 0; }
  }
  if (m && !oldM_) actions.marker = measuring || pending;
  if (keys.del && !oldDelete_) stopConfirmUntilMs_ = 0;
  if (keys.enter && !oldEnter_) {
    if (!measuring && !pending) {
      actions.start = true;
      stopConfirmUntilMs_ = 0;
    } else if (measuring) {
      if (stopConfirmUntilMs_ && nowMs < stopConfirmUntilMs_) {
        actions.stop = true;
        stopConfirmUntilMs_ = 0;
      } else stopConfirmUntilMs_ = nowMs + 4000;
    }
  }
  if (stopConfirmUntilMs_ && nowMs >= stopConfirmUntilMs_) stopConfirmUntilMs_ = 0;
  oldTab_ = keys.tab; oldEnter_ = keys.enter; oldSpace_ = keys.space;
  oldM_ = m; oldS_ = s; oldDelete_ = keys.del;
  if (secondToneAtMs_ && nowMs >= secondToneAtMs_) {
    if (soundEnabled_) M5Cardputer.Speaker.tone(secondToneHz_, 80, 0, true);
    secondToneAtMs_ = 0;
  }
  return actions;
}

void CardputerUi::tonePair(float firstHz, float secondHz, uint64_t nowMs) {
  if (!soundEnabled_) return;
  // Speaker runs asynchronously. The second tone is scheduled, not delayed.
  M5Cardputer.Speaker.tone(firstHz, 70, 0, true);
  secondToneHz_ = secondHz;
  secondToneAtMs_ = nowMs + 100;
}

void CardputerUi::notifyLinkChange(survey::LinkState before, survey::LinkState after,
                                  uint64_t nowMs) {
  if (before == survey::LinkState::Up && after == survey::LinkState::Down)
    tonePair(1000, 500, nowMs);
  else if (before == survey::LinkState::Down && after == survey::LinkState::Up)
    tonePair(500, 1000, nowMs);
}

void CardputerUi::notifyMarker(uint64_t) {
  if (!soundEnabled_) return;
  secondToneAtMs_ = 0;
  M5Cardputer.Speaker.tone(1400, 45, 0, true);
}

void CardputerUi::header(const survey::GnssFix& fix, const UiState& state) {
  canvas_.setTextSize(1);
  canvas_.setTextColor(textColor, bg);
  canvas_.drawString(state.modeLabel ? state.modeLabel : "AFP SURVEY", 4, 4);
  canvas_.setTextColor(fix.locationValid ? up : amber, bg);
  canvas_.drawString(fix.locationValid ? (fix.utcSource == survey::UtcSource::Holdover ? "GPS~" : "GPS") :
      (fix.utcSource == survey::UtcSource::Holdover ? "UTC~" : (fix.utcValid ? "UTC" : "GPS?")), 81, 4);
  canvas_.setTextColor(state.recording ? up : (state.sdReady ? muted : red), bg);
  canvas_.drawString(state.recording ? "REC" : (state.sdReady ? "SD" : "SD!"), 113, 4);
  canvas_.setTextColor(state.radioReady ? up : red, bg);
  canvas_.drawString(state.radioReady ? "RF" : "RF!", 141, 4);
  canvas_.setTextColor(soundEnabled_ ? muted : amber, bg);
  canvas_.drawString(soundEnabled_ ? "S" : "-", 168, 4);
  char battery[12];
  if (state.batteryPercent >= 0 && state.batteryPercent <= 100)
    snprintf(battery, sizeof(battery), "~%d%%", state.batteryPercent);
  else snprintf(battery, sizeof(battery), "--%%");
  canvas_.setTextColor(muted, bg);
  canvas_.drawRightString(battery, 235, 4);
  canvas_.drawFastHLine(0, 16, 240, grid);
}

void CardputerUi::graph(const survey::SurveyEngine& engine, const UiState& state,
                        uint64_t nowMs) {
  canvas_.setTextColor(muted, bg); canvas_.drawString("RSSI", 3, 21);
  canvas_.drawFastHLine(94, 24, 10, up);
  canvas_.setTextColor(up, bg); canvas_.drawString("UP", 108, 21);
  canvas_.drawFastHLine(138, 24, 10, down);
  canvas_.setTextColor(down, bg); canvas_.drawString("DOWN", 152, 21);
  canvas_.setTextColor(muted, bg);
  for (int rssi = -60; rssi >= -120; rssi -= 20) {
    const int y = graphY(rssi);
    char label[8]; snprintf(label, sizeof(label), "%d", rssi);
    canvas_.drawRightString(label, 27, y - 3);
    for (int x = 30; x < 235; x += 5) canvas_.drawFastHLine(x, y, 2, grid);
  }
  bool previousUp = false, previousDown = false;
  int previousX = 0, previousUpY = 0, previousDownY = 0;
  uint64_t previousMs = 0;
  for (size_t i = 0; i < engine.historyCount(); ++i) {
    const survey::Sample* sample = engine.history(i);
    if (!sample || sample->startedMs > nowMs || nowMs - sample->startedMs > windowMs) continue;
    const uint32_t age = static_cast<uint32_t>(nowMs - sample->startedMs);
    const int x = 234 - static_cast<int>(static_cast<uint64_t>(age) * 204 / windowMs);
    const bool success = sample->result == survey::Result::Success;
    const bool timeout = sample->result == survey::Result::Timeout;
    const uint16_t resultColor = success ? up : (timeout ? red : amber);
    canvas_.fillRect(x - 1, 100, 3, 6, resultColor);
    if (timeout) canvas_.drawFastVLine(x, 32, 62, 0x5004);
    const bool connected = previousMs && sample->startedMs >= previousMs &&
        sample->startedMs - previousMs <= static_cast<uint64_t>(state.intervalMs) * 2;
    if (success && sample->uplinkRssiValid) {
      const int y = graphY(sample->uplinkRssiDbm);
      if (previousUp && connected) canvas_.drawLine(previousX, previousUpY, x, y, up);
      canvas_.fillRect(x - 1, y - 1, 2, 2, up);
      previousUpY = y;
    }
    if (success && sample->downlinkRssiValid) {
      const int y = graphY(sample->downlinkRssiDbm);
      if (previousDown && connected) canvas_.drawLine(previousX, previousDownY, x, y, down);
      canvas_.fillRect(x - 1, y - 1, 2, 2, down);
      previousDownY = y;
    }
    previousUp = success && sample->uplinkRssiValid;
    previousDown = success && sample->downlinkRssiValid;
    previousX = x; previousMs = sample->startedMs;
  }
  canvas_.setTextColor(muted, bg);
  canvas_.drawString("-5m", 30, 110);
  canvas_.drawRightString("NOW", 235, 110);
  char percent[16];
  percentage(percent, sizeof(percent), engine.recentStatistics(nowMs, windowMs));
  char label[24]; snprintf(label, sizeof(label), "5m: %s", percent);
  canvas_.setTextColor(textColor, bg); canvas_.drawString(label, 95, 110);
}

void CardputerUi::status(const survey::SurveyEngine& engine,
                         const survey::GnssFix& fix, const UiState& state,
                         uint64_t nowMs) {
  const survey::Sample* sample = engine.latest();
  const bool fresh = sample && nowMs >= sample->completedMs &&
      nowMs - sample->completedMs <= static_cast<uint64_t>(state.intervalMs) + state.responseTimeoutMs;
  const bool success = fresh && sample->result == survey::Result::Success;
  canvas_.setTextColor(up, bg); canvas_.drawString("UP RSSI dBm", 5, 22);
  canvas_.setTextColor(down, bg); canvas_.drawString("DOWN RSSI dBm", 126, 22);
  char value[48];
  numberOrDash(value, sizeof(value), success && sample->uplinkRssiValid,
               sample ? sample->uplinkRssiDbm : 0);
  canvas_.setTextSize(3); canvas_.setTextColor(up, bg); canvas_.drawString(value, 5, 35);
  numberOrDash(value, sizeof(value), success && sample->downlinkRssiValid,
               sample ? sample->downlinkRssiDbm : 0);
  canvas_.setTextColor(down, bg); canvas_.drawString(value, 126, 35);
  canvas_.setTextSize(1);
  canvas_.drawFastHLine(5, 62, 230, grid);
  canvas_.setTextColor(muted, bg); canvas_.drawString("SUCCESS TOTAL", 5, 67);
  canvas_.drawString("RTT ms", 126, 67);
  percentage(value, sizeof(value), engine.statistics());
  canvas_.setTextSize(2); canvas_.setTextColor(textColor, bg); canvas_.drawString(value, 5, 79);
  numberOrDash(value, sizeof(value), success && sample->rttValid,
               sample ? static_cast<int32_t>(sample->rttMs) : 0);
  canvas_.drawString(value, 126, 79);
  canvas_.setTextSize(1); canvas_.setTextColor(muted, bg);
  const auto& stats = engine.statistics();
  snprintf(value, sizeof(value), "OK:%lu/%lu", static_cast<unsigned long>(stats.successes),
           static_cast<unsigned long>(stats.completedRadioAttempts()));
  canvas_.drawString(value, 5, 102);
  char sat[10];
  if (fix.satellitesValid) snprintf(sat,sizeof(sat),"S:%u",static_cast<unsigned>(fix.satellites));
  else snprintf(sat,sizeof(sat),"S:--");
  if (fix.altitudeValid) snprintf(value, sizeof(value), "%s ALT:%.0fm", sat, fix.altitudeM);
  else snprintf(value, sizeof(value), "%s ALT:--", sat);
  canvas_.drawRightString(value, 235, 102);
  if (state.batteryMv > 0) snprintf(value,sizeof(value),"BAT:%dmV",state.batteryMv);
  else snprintf(value,sizeof(value),"BAT:--");
  canvas_.drawString(value, 5, 112);
  if (success && sample->fixedStatusValid) {
    snprintf(value,sizeof(value),"FIX:%lus%s",static_cast<unsigned long>(sample->fixedUptimeS),sample->fixedKeepAlive?" K":"");
    canvas_.drawRightString(value,235,112);
  } else if (engine.pending()) { canvas_.setTextColor(amber, bg); canvas_.drawRightString("WAIT", 235, 112); }
  else canvas_.drawRightString("FIX:--",235,112);
}

void CardputerUi::render(const survey::SurveyEngine& engine,
                         const survey::GnssFix& fix, const UiState& state,
                         uint64_t nowMs, bool force) {
  if (!canvasReady_ || !backlightEnabled_) return;
  if (!force && lastRenderMs_ && nowMs - lastRenderMs_ < 200) return;
  lastRenderMs_ = nowMs;
  canvas_.fillScreen(bg);
  header(fix, state);
  if (graphView_) graph(engine, state, nowMs); else status(engine, fix, state, nowMs);
  canvas_.setTextSize(1);
  canvas_.drawFastHLine(0, 121, 240, grid);
  const char* footer = 0;
  uint16_t color = muted;
  if (stopConfirmUntilMs_) { footer = "ENTER stop / DEL cancel"; color = amber; }
  else if (state.message && state.message[0]) {
    footer = state.message;
    color = state.sdReady && state.radioReady ? textColor : red;
  } else if (state.stopping) { footer = "STOPPING - saving result"; color = amber; }
  else if (!state.running) { footer = "ENTER start   TAB view"; }
  else {
    const survey::LinkState link = engine.linkState();
    footer = link == survey::LinkState::Up ? "LINK OK       TAB view" :
        (link == survey::LinkState::Down ? "NO REPLY      TAB view" : "WAIT LINK     TAB view");
    color = link == survey::LinkState::Up ? up : amber;
  }
  // Limit to screen width; the complete diagnostic remains in Serial/events.
  char clipped[40]; snprintf(clipped, sizeof(clipped), "%.38s", footer);
  canvas_.setTextColor(color, bg); canvas_.drawString(clipped, 4, 126);
  canvas_.pushSprite(0, 0);
}

} // namespace mobile
} // namespace afp
