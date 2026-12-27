// M01 006 Rev.4: real GNSS and explicit SIM practice, real SX1262 AFP.
#include <M5Cardputer.h>
#include <AFPCore.h>
#include <AFPRadioSX1262.h>
#include <CapLoRa1262.h>
#include <BenchPolicy.h>
#include <AFPMobileMessaging.h>
#include <esp_timer.h>
#include <esp_system.h>
#include <new>
#include <math.h>
#include <string.h>
#include "DisplayRefresh.h"
#include "MobileScreen.h"
#include "GnssPosition.h"
#include "SdMobileLog.h"
#include "MobileNotice.h"

using namespace afp;
using namespace afp::sx1262;
using namespace afp::mobilemsg;
using mobile_ux::View;
using mobile_ux::MessagePage;
CapPhy phy;
BenchPolicy policy(phy,BenchMode::FieldTrial);
Adapter radio(phy,&policy,250);
Session* session=nullptr;
SimPositionProvider* provider=nullptr;
mobile_gnss::GnssPositionProvider gnss;
HardwareSerial GnssSerial(2);
bool simMode=false; // real GNSS by default; sharing remains OFF
uint32_t gnssBaud=115200;
uint64_t gnssProbeAt=0;
Position ownPosition(uint64_t t) { return simMode&&provider?provider->sample(t):gnss.sample(t); }
void beginGnss(uint64_t now) {
  gnss.resetInput();
  GnssSerial.begin(gnssBaud,SERIAL_8N1,15,13);
  gnssProbeAt=now;
}
void pollGnss(uint64_t now) {
  for (size_t i=0;i<512&&GnssSerial.available()>0;++i) {
    const int c=GnssSerial.read();if(c<0)break;
    gnss.feed(char(c),now);
  }
  // Cap normally uses 115200. Probe 9600 if no recognized NMEA;
  // no commands to the receiver and no switching once NMEA is detected.
  if(!gnss.received()&&now-gnssProbeAt>=5000) {
    GnssSerial.end();gnssBaud=gnssBaud==115200?9600:115200;beginGnss(now);
  }
}
Composer composer;
View view=View::Position;
bool ready=false, sharing=false, dirty=true, priorArmed=false;
bool positionDetail=false, settingsDetail=false;
mobile_ux::MessageUi messageUi;
mobile_notice::Notices notifications;
bool prevKeys[128]={}, prevTab=false,prevEnter=false,prevDel=false;
M5Canvas canvas(&M5Cardputer.Display);
mobile_ux::Screen<M5Canvas> screen(canvas);
mobile_display::RefreshGate refresh;
mobile_display::RowDiff rowDiff;
bool canvasReady=false;
mobile_log::Queue logs;
mobile_log::SdSink sd;
bool sdReady=false,sdFaultReported=false,statusPending=false,logFinishing=false,logFinished=false;
mobile_radar::Trail ownTrail,peerTrail;
mobile_radar::AutoPosition autoPosition;
mobile_radar::RangeController radarRange;

uint64_t nextTrack=0,nextRadar=0;
Delivery lastDelivery=Delivery::Idle;
uint8_t lastAck=0,lastTag=0;
BenchDecision lastDecision=BenchDecision::NotRun;
uint32_t lastReserved=0,lastGnssBaud=0;
bool lastGnssInput=false;FixState lastGnssFix=FixState::Unavailable;
uint64_t nextHourCheck=0;uint32_t lastHourCount=0;
bool lastRadioFault=false;
const char* notice="";
uint64_t noticeUntil=0;
uint64_t nowMs() { return uint64_t(esp_timer_get_time())/1000ULL; }

// Event arguments are bounded numeric codes, not typed text or preset bodies.
void logEvent(const char* name,unsigned a=0,unsigned b=0);
void logEvent(const char* name,unsigned a,unsigned b) {
  if(!sdReady||!logs.healthy()||logFinishing||logFinished) return;
  const auto t=nowMs();
  char rtt[24]="";if(session&&session->stats().rttValid) snprintf(rtt,sizeof rtt,"%llu",(unsigned long long)session->stats().rttMs);
  char utc[16]="",age[16]="";
  const auto fix=gnss.sample(t);
  if(fix.valid&&fix.timestampValid){snprintf(utc,sizeof utc,"%lu",(unsigned long)fix.timestampSec);snprintf(age,sizeof age,"%u",unsigned(fix.ageSec));}
  const auto wait=session?mobile_ux::waiting(*session,t,policy.nextAdmissionMs()):mobile_ux::Wait();
  logs.push(mobile_log::Stream::Events,"%llu,%s,%u,%u,%u,%u,%u,%u,%u,%u,%lu,%lu,%u,%u,%u,%u,%u,%u,%s,%s,%s,%s,%s,%s,%s,%llu\n",
    (unsigned long long)t,name,unsigned(session?session->local():0),unsigned(view),unsigned(messageUi.page()),
    unsigned(policy.trialArmed(t)),unsigned(sharing),unsigned(simMode),unsigned(session?session->delivery():Delivery::Idle),
    unsigned(session?session->outgoingType():0),(unsigned long)(session?session->outgoingId():0),
    (unsigned long)(session?session->outgoingSequence():0),unsigned(session?session->acknowledged():0),
    unsigned(session?session->fragments():0),unsigned(composer.size()),unsigned(strlen(composer.pending())),a,b,rtt,mobile_ux::viewName(view),mobile_ux::pageName(messageUi.page()),deliveryName(session?session->delivery():Delivery::Idle),utc,age,mobile_ux::waitName(wait.reason),(unsigned long long)wait.ms);
}
void logRadio(const char* name,uint64_t t,uint16_t src,uint16_t dst,uint32_t seq,uint8_t kind,
              uint8_t tag,size_t bytes,bool metrics,float rssi,float snr,int error) {
  if(!sdReady||!logs.healthy()||logFinished) return;
  if(logFinishing&&strcmp(name,"TX_DONE")&&strcmp(name,"TX_FAULT")&&strcmp(name,"PHY_FAULT"))return;
  char rs[20]="",ns[20]="";
  if(metrics&&isfinite(rssi)&&isfinite(snr)) {snprintf(rs,sizeof rs,"%.1f",rssi);snprintf(ns,sizeof ns,"%.2f",snr);}
  logs.push(mobile_log::Stream::Radio,"%llu,%s,%u,%u,%lu,%u,%u,%u,%s,%s,%s,%d,%lu,%lu\n",
    (unsigned long long)t,name,unsigned(src),unsigned(dst),(unsigned long)seq,unsigned(kind),unsigned(tag),
    unsigned(bytes),rs,ns,benchDecisionName(policy.decision()),error,(unsigned long)policy.reservedAttempts(),
    (unsigned long)policy.airtimeUs());
}
void nodeLog(const NodeEvent& e,void*) {
  logRadio(nodeEventName(e.type),e.atMs,e.src,e.dst,e.seq,e.kind,0,0,false,0,0,0);
}
void hint(const char* s) { notice=s; noticeUntil=nowMs()+3000; dirty=true; }
const char* fixLabel(FixState s) {
  return s==FixState::Fresh?"FIX":s==FixState::Stale?"STALE":"NO FIX";
}
void status() {
  Serial.printf("PROFILE nominal_power_dbm=%d (not measured)\n",int(kTrialPowerDbm));
  const auto t=nowMs();
  Serial.printf("MOBILE %s state=%u armed=%u share=%u decision=%s reserved=%lu tx=%lu done=%lu denied=%lu fault=%lu error=%d\n",
    simMode?"SIM":"GPS",unsigned(radio.state()),unsigned(policy.trialArmed(t)),unsigned(sharing),benchDecisionName(policy.decision()),
    (unsigned long)policy.reservedAttempts(),(unsigned long)radio.stats().submitted,
    (unsigned long)radio.stats().txDone,(unsigned long)radio.stats().txDenied,
    (unsigned long)radio.stats().phyFault,phy.lastError());
  Serial.printf("SD healthy=%u queued=%u lost=%lu\n",unsigned(sdReady&&logs.healthy()),unsigned(logs.pending()),(unsigned long)logs.lost());
  Serial.printf("SD finishing=%u closed=%u\n",unsigned(logFinishing),unsigned(logFinished));
  Serial.printf("UI canvas=%u renders=%lu pushes=%lu rows=%lu\n",unsigned(canvasReady),
    (unsigned long)rowDiff.renders(),(unsigned long)rowDiff.pushes(),(unsigned long)rowDiff.sentRows());
  if (!session||!provider) return;
  Serial.printf("UX view=%u page=%u unread=%u jp=%u\n",unsigned(view),unsigned(messageUi.page()),unsigned(messageUi.unread()),unsigned(composer.japanese()));
  const auto p=ownPosition(t);
  Serial.printf("GNSS baud=%lu nmea=%lu fix=%s age_s=%u utc_valid=%u\n",
    (unsigned long)gnssBaud,(unsigned long)gnss.received(),fixLabel(fixState(gnss.sample(t))),
    unsigned(gnss.sample(t).ageSec),unsigned(gnss.sample(t).timestampValid));
  const auto& r=session->remote(); const auto& st=session->stats();
  Serial.printf("APP local=%u peer=%u source=%s own=%s peer_source=%s peer_fix=%s peer_age_ms=%llu type=%u delivery=%s ack=%u/%u got_msg=%lu got_pos=%lu invalid=%lu\n",
    unsigned(session->local()),unsigned(session->peer()),simMode?scenarioName(provider->scenario()):"GPS",
    fixLabel(fixState(p)),r.received?mobile_gnss::sourceLabel(r.fix):"NONE",fixLabel(r.state(t)),(unsigned long long)(r.received?r.ageMs(t):0),
    unsigned(session->outgoingType()),deliveryName(session->delivery()),
    unsigned(session->acknowledged()),unsigned(session->fragments()),
    (unsigned long)st.receivedMessages,(unsigned long)st.receivedPositions,
    (unsigned long)st.rejectedFrames);
  const auto rel=relativePosition(p,r.fix);
  if (simMode&&r.received&&rel.valid) Serial.printf("REL SIM distance_m=%.1f bearing_valid=%u bearing_deg=%.1f altitude_valid=%u delta_m=%ld\n",
    rel.distanceM,unsigned(rel.bearingValid),rel.bearingDeg,unsigned(rel.altitudeValid),(long)rel.altitudeDiffM);
  if (st.linkValid) Serial.printf("LINK rssi_dbm=%.1f snr_db=%.2f\n",st.rssi,st.snr);
  if (st.rttValid) Serial.printf("DELIVERY elapsed_ms=%llu\n",(unsigned long long)st.rttMs);
}
mobile_display::ClockKey displayClock(uint64_t now) {
  mobile_display::ClockKey key;
  key.notice=now<noticeUntil;
  key.position=ready && radio.state()!=State::Fault && session && provider && view==View::Position;
  if (key.position) {
    const Position own=ownPosition(now);
    const auto& remote=session->remote();
    key.ownValid=own.valid;
    key.gnssInput=gnss.received()!=0&&!simMode;
    key.ownAltValid=own.altitudeValid;
    if(positionDetail) {key.ownTime=own.timestampSec;key.ownTimeValid=own.timestampValid;}
    key.lat=own.latE7; key.lon=own.lonE7; key.altitude=own.altitudeM;
    key.ownAge=own.ageSec; key.ownState=uint8_t(fixState(own));
    key.peerReceived=remote.received;
    key.peerAge=remote.received?remote.ageMs(now)/1000:0;
    key.peerState=uint8_t(remote.state(now));
  }
  if(view==View::Message&&session&&session->messageActive()){
    const auto w=mobile_ux::waiting(*session,now,policy.nextAdmissionMs());
    key.waitReason=uint8_t(w.reason);key.waitSeconds=(w.ms+999)/1000;
  }
  return key;
}
void draw(uint64_t now,const mobile_display::ClockKey& key) {
  mobile_ux::ScreenData data;
  data.now=now;
  data.view=view;
  data.ready=ready&&radio.state()!=State::Fault&&!policy.faulted();
  data.logHealthy=sdReady&&logs.healthy();data.logFinished=logFinished;data.logFinishing=logFinishing;
  data.ownTrail=&ownTrail;data.peerTrail=&peerTrail;data.radarRadius=radarRange.radius();
  data.identityReady=session&&provider;
  data.armed=data.ready&&data.logHealthy&&policy.trialArmed(now);
  data.sharing=sharing;
  data.simMode=simMode;data.gnssInput=gnss.received()!=0;
  data.detail=view==View::Position?positionDetail:settingsDetail;
  data.notice=now<noticeUntil?notice:"";
  if (data.identityReady) {
    data.local=session->local(); data.remoteId=session->peer();
    data.own=ownPosition(now); data.remote=session->remote();
    data.scenario=provider->scenario();
    data.delivery=session->delivery(); data.outgoingType=session->outgoingType();
    data.ack=session->acknowledged(); data.fragments=session->fragments();
    data.reserved=policy.hourAttempts(now); data.maxAttempts=kFieldMaxAttempts;
    data.busy=view==View::Message?session->messageActive():session->active();
    data.wait=mobile_ux::waiting(*session,now,policy.nextAdmissionMs());
    data.tx=radio.stats().txDone; data.rx=radio.stats().rxFrames; data.fault=radio.stats().phyFault;
    data.soundEnabled=notifications.enabled();data.kanaRow=messageUi.kana().row();data.kanaCol=messageUi.kana().col();
    data.japanese=composer.japanese(); data.draft=composer.text(); data.pending=composer.pending();
    data.draftBytes=composer.size();
    data.messagePage=messageUi.page(); data.selected=messageUi.selected();
    data.historyCount=session->messageCount(); messageUi.clampHistory(data.historyCount);
    data.history=messageUi.history(); data.message=session->message(data.history);
    if (data.ready&&view==View::Message) messageUi.shown(data.message);
    data.unread=messageUi.unread();
  }
  // Compose into RAM; preserve the Rev.1 changed-row LCD transfer.
  screen.draw(data);
  // Sprite push respects the LCD clip rectangle in M5GFX. Wait for any
  // DMA before the shared sprite can be modified again.
  auto& lcd=M5Cardputer.Display;
  rowDiff.publish(static_cast<const uint8_t*>(canvas.getBuffer()),[&lcd](int y,int h) {
    lcd.setClipRect(0,y,mobile_display::kWidth,h);
    canvas.pushSprite(0,0);
    lcd.waitDMA();
    lcd.clearClipRect();
  });
  dirty=false;
  refresh.rendered(now,key);
}
void toggleArm(bool arm) {
  logEvent("ARM_REQUEST",unsigned(arm));
  if (logFinishing||logFinished||!session||(arm&&(!ready||!sdReady||!logs.healthy()||radio.state()==State::Fault))) {
    logEvent("ARM_REJECT_NOT_READY");hint("SD / つうしん エラー");return;
  }
  const auto now=nowMs();
  if (!arm) {
    policy.disarmTrial();phy.disarmTrial();session->disarm();
    logEvent("DISARM_MANUAL");hint("つうしん OFF");
  } else if(policy.trialArmed(now)) {
    logEvent("ARM_ALREADY_ON");hint("つうしん ON");
  } else if(radio.state()!=State::Receiving||!session->canArm()) {
    logEvent("ARM_REJECT_BUSY");hint("おくりおわるまで まってね");
  } else if(!policy.armTrial(now)||!phy.armTrial(true)) {
    policy.disarmTrial();phy.disarmTrial();session->disarm();
    logEvent("ARM_REJECT_POLICY");hint("ON に できなかった");
  } else {logEvent("ARM_ON");hint("つうしん ON");}
  dirty=true;
}
void toggleSource() {
  // Consent is specific to the selected source. Never inherit permission
  // from SIM practice, and cancel queued position DATA on either transition.
  mobile_gnss::switchSource(*session,simMode,sharing);
  ownTrail.clear();peerTrail.clear();autoPosition.reset();
  const uint32_t previousRadius=radarRange.radius();radarRange.reset();
  logEvent("RADAR_SCALE_RESET",previousRadius,radarRange.radius());
  logEvent("SOURCE");
  hint(simMode?"SIM れんしゅう / ばしょOFF":"GPS / ばしょOFF");
  // Detailed status is available on demand via serial ?.
}
void nextScenario() {
  if(!simMode) {hint("せっていで G を おしてね");return;}
  auto s=provider->scenario(); provider->setScenario(Scenario((unsigned(s)+1)%4),nowMs());
  logEvent("SCENARIO",unsigned(provider->scenario()));dirty=true;
}
void sendCurrent() {
  using mobile_ux::SendIntent;
  const auto intent=mobile_ux::sendIntent(view,messageUi.page());
  if(logFinishing||logFinished)return;
  logEvent("SEND_REQUEST",unsigned(intent));
  if(!ready||radio.state()==State::Fault||!session||!sdReady||!logs.healthy()) {
    logEvent("SEND_REJECT_NOT_READY");hint("SD / つうしん エラー");return;
  }
  if(intent==SendIntent::None) {
    if(view==View::Message&&session->messageActive()){logEvent("SEND_WAIT");dirty=true;return;}
    logEvent("SEND_REJECT_PAGE");hint(view==View::Settings?"Tab で きりかえ":"1 えらぶ / 2 かな");return;
  }
  if(!policy.trialArmed(nowMs())) {logEvent("SEND_REJECT_UNARMED");hint("せっていで A を おしてね");return;}
  if(session->messageActive()||(intent==SendIntent::Position&&session->active())) {logEvent("SEND_WAIT");dirty=true;return;}
  bool ok=false;
  if(intent==SendIntent::Position) {
    if(!sharing) {logEvent("SEND_REJECT_SHARE_OFF");hint("S で ばしょ ON");return;}
    const auto t=nowMs();ok=session->sendPosition(ownPosition(t),t);if(ok)autoPosition.manual(t);
  } else {
    const bool preset=intent==SendIntent::Preset;
    if(preset) ok=session->sendPreset(messageUi.selected(),nowMs());
    else {
      if(!composer.flush()) {logEvent("SEND_REJECT_ROMAJI");hint("ローマじの とちゅう");return;}
      if(!composer.size()) {logEvent("SEND_REJECT_EMPTY");hint("もじを いれてね");return;}
      ok=session->sendText(composer.text(),nowMs());
    }
    logEvent(ok?"MESSAGE_QUEUED":"MESSAGE_REJECTED",unsigned(intent));
    if(ok) {
      if(!preset) composer.clear();
      messageUi.sent();
    }
  }
  logEvent(ok?"SEND_QUEUED":"SEND_REJECT_QUEUE",unsigned(intent));
  if(ok) hint("おくる じゅんび");else hint("おくれなかった");
  // Detailed status is available on demand via serial ?.
}
void handleKey(char c,bool fn) {
  if (!ready||radio.state()==State::Fault||logFinished||logFinishing) return;
  if (!session) {
    if (c=='1'||c=='2') {
      const uint16_t id=c=='1'?101:102;
      session=new(std::nothrow) Session(radio,id,id==101?102:101,esp_random());
      provider=new(std::nothrow) SimPositionProvider(id);
      if (!session||!provider) { delete session; delete provider; session=nullptr;provider=nullptr;hint("ALLOC ERROR"); }
      if(session) {
        session->setEventObserver(nodeLog,nullptr);logEvent("IDENTITY",id,id==101?102:101);
        logEvent("AUTO_DEFAULT_REQUEST");
        const bool started=mobile_ux::startDefaults(
          [](){toggleArm(true);return policy.trialArmed(nowMs());},
          [](bool enabled){sharing=enabled;session->setPositionSharing(enabled);});
        logEvent(started?"AUTO_DEFAULT_ON":"AUTO_DEFAULT_BLOCKED");
      }
      dirty=true;
    }
    return;
  }
  const char lower=c>='A'&&c<='Z'?c+('a'-'A'):c;
  if (fn&&lower=='a') { toggleArm(true); return; }
  if (fn&&lower=='x') { toggleArm(false); return; }
  if (view==View::Message) {
    if(!fn&&lower=='r'&&messageUi.page()==MessagePage::Inbox){
      if(!mobile_ux::retryable(session->message(messageUi.history())))return;
      const auto t=nowMs();
      if(!policy.trialArmed(t)||!sdReady||!logs.healthy()){hint("せっていで A を おしてね");return;}
      if(session->messageActive()){logEvent("RETRY_WAIT");dirty=true;return;}
      const bool ok=session->retryMessage(messageUi.history(),t);
      logEvent(ok?"RETRY_QUEUED":"RETRY_REJECTED");hint(ok?"もういちど おくる":"おくれなかった");return;
    }
    const auto oldPage=messageUi.page();
    const auto result=messageUi.key(c,fn,composer,session->messageCount());
    // Never write printable characters from a free-text editor to SD.
    logEvent(oldPage==MessagePage::Kana||oldPage==MessagePage::KanaPreview?"KEY_KANA":oldPage==MessagePage::Compose?"KEY_EDIT":"KEY_MESSAGE",unsigned(result),unsigned(fn));
    if(oldPage!=messageUi.page())logEvent("INPUT_PAGE",unsigned(messageUi.page()));
    if (result==mobile_ux::KeyResult::Invalid) hint(oldPage==MessagePage::Kana?"もじ / 48B を かくにん":"ローマじ / 48B を かくにん");
    if (result!=mobile_ux::KeyResult::Ignored) dirty=true;
    return;
  }
  if (fn) return;
  if(lower&&strchr("smdaxgjbf",lower)) logEvent("KEY_CONTROL",unsigned(uint8_t(lower)));
  else logEvent("KEY_IGNORED");
  if (lower=='s') {
    sharing=!sharing;
    session->setPositionSharing(sharing);
    logEvent("SHARING");dirty=true;
  } else if (lower=='m') nextScenario();
  else if (lower=='d') {
    if(view==View::Position) positionDetail=!positionDetail;
    else settingsDetail=!settingsDetail;
    dirty=true;
  } else if (view==View::Settings) {
    if(lower=='f'&&sdReady&&logs.healthy()){
      toggleArm(false);sharing=false;session->setPositionSharing(false);autoPosition.reset();
      notifications.setEnabled(false);M5Cardputer.Speaker.stop();
      logEvent("LOG_FINISH");logFinishing=true;dirty=true;
    }
    else if (lower=='a') toggleArm(true);
    else if (lower=='x') toggleArm(false);
    else if (lower=='g') toggleSource();
    else if(lower=='b'){notifications.setEnabled(!notifications.enabled());if(!notifications.enabled())M5Cardputer.Speaker.stop();logEvent("SOUND_MODE",unsigned(notifications.enabled()));dirty=true;}
    else if (lower=='j') { if (!composer.toggle()) hint("ローマじの とちゅう"); dirty=true; }
  }
}
void onFrame(const uint8_t* b,size_t n,const Reception& rx,uint64_t now,void*) {
  Packet packet{};
  if(Codec::decode(b,n,packet)) logRadio("RX_FRAME",now,packet.src,packet.dst,packet.seq,packet.kind,
      packet.payloadLength?(packet.kind==kAck&&packet.payloadLength>=2?packet.payload[1]:packet.payload[0]):0,n,rx.metricsValid,rx.rssiDbm,rx.snrDb,0);
  if (session&&!logFinishing&&!logFinished) {
    const auto before=session->stats().receivedMessages;
    const auto posBefore=session->stats().receivedPositions;
    const auto rejectBefore=session->stats().rejectedFrames;
    session->receive(b,n,rx.metricsValid,rx.rssiDbm,rx.snrDb,now,policy.trialArmed(now)&&sdReady&&logs.healthy());
    if(posBefore!=session->stats().receivedPositions&&sdReady&&logs.healthy()) {
      const auto& r=session->remote();peerTrail.add(r.fix,now);mobile_log::position(logs,mobile_log::Stream::Peer,now,r.fix,r.ageMs(now)/1000);
      logEvent("POSITION_RECEIVED",packet.seq);
    }
    if(rejectBefore!=session->stats().rejectedFrames) logEvent("RX_REJECTED",packet.seq);
    if (before!=session->stats().receivedMessages) {
      logEvent("MESSAGE_RECEIVED",packet.seq);
      if(const Message* m=session->message(0)) messageUi.received(m->id);
      hint("あたらしい メッセージ");
    }
  }
  dirty=true;
}
void onRadio(Event e,const Packet& p,int error,uint64_t now,void*) {
  const char* name=e==Event::TxDone?"TX_DONE":e==Event::TxFault?"TX_FAULT":e==Event::RxDiscarded?"RX_DISCARDED":"PHY_FAULT";
  logRadio(name,now,p.src,p.dst,p.seq,p.kind,p.payloadLength?(p.kind==kAck&&p.payloadLength>=2?p.payload[1]:p.payload[0]):0,
    p.payloadLength?size_t(p.payloadLength)+kHeaderBytes:0,false,0,0,error);
  if (session) {
    if (e==Event::TxDone) session->txDone(p);
    else if (e==Event::TxFault) session->txFault(p);
    else if (e==Event::PhyFault) session->disarm();
  }
  dirty=true;
}
void setup() {
  auto cfg=M5.config(); M5Cardputer.begin(cfg,true); Serial.begin(115200);
  M5Cardputer.Speaker.setVolume(96);
  M5Cardputer.Display.setRotation(0);
  canvas.setPsram(false);
  canvas.setColorDepth(16);
  canvasReady=canvas.createSprite(mobile_display::kWidth,mobile_display::kHeight)!=nullptr;
  if (!canvasReady) {
    // No invisible/unsafe operation if the one-time buffer allocation fails.
    Serial.println("UI CANVAS ALLOC FAILED; RADIO NOT STARTED");
    // Preserve boot failure evidence without initializing or arming the radio.
    pinMode(CapPhy::kNss,OUTPUT);digitalWrite(CapPhy::kNss,HIGH);
    pinMode(CapPhy::kReset,OUTPUT);digitalWrite(CapPhy::kReset,LOW);
    pinMode(CapPhy::kSdCs,OUTPUT);digitalWrite(CapPhy::kSdCs,HIGH);
    SPI.begin(CapPhy::kSck,CapPhy::kMiso,CapPhy::kMosi,CapPhy::kNss);
    sdReady=sd.begin(esp_random(),int(esp_reset_reason()));
    if(sdReady) {logEvent("BOOT_CANVAS_FAILED");logs.drain(sd,false);}
    else logs.fail();
    auto& lcd=M5Cardputer.Display;
    lcd.setFont(&lgfx::fonts::lgfxJapanGothicP_12);
    lcd.setTextSize(1); lcd.setTextWrap(false);
    lcd.fillScreen(mobile_ux::bg); lcd.setTextColor(mobile_ux::warn,mobile_ux::bg);
    lcd.drawString("UI CANVAS ALLOC FAILED",3,30);
    return;
  }
  canvas.setFont(&lgfx::fonts::lgfxJapanGothicP_12);
  canvas.setTextSize(1); canvas.setTextWrap(false);
  composer.toggle(); // boot defaults to romaji hiragana, not ASCII
  ready=phy.beginOtaTrial()&&radio.begin()&&policy.begin(nowMs());
  // PHY initializes the shared SPI bus first and keeps SD CS high.
  // SD initialization is before any arm, never during TX.
  sdReady=sd.begin(esp_random(),int(esp_reset_reason()));
  if(!sdReady) {logs.fail();Serial.println("SD INIT FAILED; TX LOCKED");}
  else {Serial.printf("SD LOG %s\n",sd.path());logEvent("BOOT",unsigned(ready));}
  GnssSerial.setRxBufferSize(2048);beginGnss(nowMs());
  Serial.printf("AFP M01 006 REV5 / nominal TX %d dBm / SELECT ID TO ENABLE RADIO & GPS SHARE / SD REQUIRED\n", int(kTrialPowerDbm));
  const auto now=nowMs(); draw(now,displayClock(now));status();
}
void loop() {
  M5Cardputer.update();
  const auto& keys=M5Cardputer.Keyboard.keysState();
  const bool pressed=M5Cardputer.Keyboard.isPressed();
  bool activeKeys[128]={};
  if (pressed) {
    if (keys.tab&&!prevTab) {
      view=View((unsigned(view)+1)%3);
      positionDetail=false;settingsDetail=false;dirty=true;logEvent("VIEW_TAB");
    }
    if(keys.enter&&!prevEnter) {
      logEvent("KEY_ENTER",unsigned(keys.tab)|(unsigned(keys.del)<<1)|(unsigned(keys.fn)<<2),unsigned(keys.word.size()));
      if(session&&mobile_ux::confirmKey(true,keys.tab,keys.del,keys.fn,!keys.word.empty())){
        if(view==View::Message&&messageUi.page()==MessagePage::Kana){
          if(!logFinishing&&!logFinished){
            const auto result=messageUi.kanaEnter(composer);
            logEvent("KANA_SELECT",unsigned(result));dirty=true;
            if(result==mobile_ux::KeyResult::Invalid)hint("もじ / 48B を かくにん");
            if(messageUi.page()!=MessagePage::Kana)logEvent("INPUT_PAGE",unsigned(messageUi.page()));
          }
        }else sendCurrent();
      }
      else {logEvent("ENTER_BLOCKED_CHORD_OR_ID");hint("Enter だけ おしてね");}
    }
    if (keys.del&&!prevDel&&!keys.tab&&!keys.enter&&view==View::Message&&messageUi.erase(composer)==mobile_ux::KeyResult::Changed) {dirty=true;logEvent("KEY_DELETE");}
    for (char c:keys.word) {
      const auto v=uint8_t(c);
      if (v>=128||activeKeys[v]) continue;
      activeKeys[v]=true;
      if (!prevKeys[v]&&!keys.tab&&!keys.enter&&!keys.del) handleKey(c,keys.fn);
    }
  }
  memcpy(prevKeys,activeKeys,sizeof(prevKeys));
  prevTab=pressed&&keys.tab;prevEnter=pressed&&keys.enter;prevDel=pressed&&keys.del;
  if (Serial.available()) {const char c=char(Serial.read());if(c=='?')statusPending=true;}
  const auto now=nowMs();
  if (ready) radio.poll(now,onFrame,onRadio);
  if(canvasReady) pollGnss(now);
  const FixState currentFix=fixState(gnss.sample(now));
  const bool gnssInput=gnss.received()!=0;
  if(lastGnssBaud!=gnssBaud||lastGnssInput!=gnssInput||lastGnssFix!=currentFix) {
    lastGnssBaud=gnssBaud;lastGnssInput=gnssInput;lastGnssFix=currentFix;
    logEvent("GNSS_STATE",gnssBaud,unsigned(currentFix)|(unsigned(gnssInput)<<8));
  }
  if(now>=nextHourCheck) {
    nextHourCheck=now+1000;const uint32_t n=policy.hourAttempts(now);
    if(n!=lastHourCount) {lastHourCount=n;if(view==View::Settings)dirty=true;}
  }
  if(canvasReady&&sdReady&&logs.healthy()&&!logFinishing&&!logFinished&&now>=nextTrack) {
    nextTrack=now+1000;unsigned satellites=0;
    const bool satValid=!simMode&&gnss.satellites(now,satellites);
    const Position p=ownPosition(now);
    const bool trailChanged=ownTrail.add(p,now);const bool peerChanged=peerTrail.prune(now);
    if(view==View::Position&&(trailChanged||peerChanged))dirty=true;
    mobile_log::position(logs,mobile_log::Stream::Track,now,p,p.ageSec,satValid,satellites);
  }
  if(session&&ready&&!logFinishing&&!logFinished&&now>=nextRadar){
    nextRadar=now+250;
    const uint32_t oldRadius=radarRange.radius();
    const auto change=radarRange.update(now,ownPosition(now),session->remote());
    if(change!=mobile_radar::ScaleChange::None){
      const char* name=change==mobile_radar::ScaleChange::Initial?"RADAR_SCALE_INIT":
        change==mobile_radar::ScaleChange::Expand?"RADAR_SCALE_EXPAND":"RADAR_SCALE_SHRINK";
      logEvent(name,oldRadius,radarRange.radius());if(view==View::Position)dirty=true;
    }
  }
  if (session) {
    const Delivery before=session->delivery();
    const auto ack=session->acknowledged();
    // Fail closed before the next DATA/ACK admission on log overflow/failure.
    if(!sdReady||!logs.healthy()||logFinishing||logFinished) {policy.disarmTrial();phy.disarmTrial();session->disarm();}
    const bool autoEnabled=sharing&&policy.trialArmed(now)&&sdReady&&logs.healthy()&&!logFinishing&&!logFinished;
    if(autoPosition.due(now,autoEnabled,session->local(),session->canArm()&&radio.state()==State::Receiving&&now>=policy.nextAdmissionMs())){
      const bool ok=session->sendPosition(ownPosition(now),now);logEvent(ok?"AUTO_POSITION_QUEUED":"AUTO_POSITION_REJECTED");dirty=true;
    }
    session->update(nowMs());
    if (before!=session->delivery()||ack!=session->acknowledged()) {dirty=true;}
  }
  if(session&&(lastDelivery!=session->delivery()||lastAck!=session->acknowledged()||lastTag!=session->outgoingType())) {
    lastDelivery=session->delivery();lastAck=session->acknowledged();lastTag=session->outgoingType();
    logEvent("DELIVERY_STATE",unsigned(lastDelivery),lastAck);dirty=true;
  }
  if(lastDecision!=policy.decision()||lastReserved!=policy.reservedAttempts()) {
    lastDecision=policy.decision();lastReserved=policy.reservedAttempts();
    logEvent("POLICY",unsigned(lastDecision),lastReserved);
    logRadio("POLICY",nowMs(),session?session->local():0,session?session->peer():0,
      session?session->outgoingSequence():0,0,0,0,false,0,0,phy.lastError());
  }
  const bool radioFault=radio.state()==State::Fault||policy.faulted();
  if(radioFault&&!lastRadioFault) {
    policy.disarmTrial();phy.disarmTrial();if(session)session->disarm();
    logEvent("DISARM_FAULT",unsigned(radio.state()),unsigned(phy.lastError()));dirty=true;
  }
  lastRadioFault=radioFault;
  const bool armed=policy.trialArmed(nowMs());
  if(armed!=priorArmed) {
    priorArmed=armed;dirty=true;
    if(!armed) {phy.disarmTrial();if(session)session->disarm();}
    logEvent("ARM_STATE",unsigned(armed));
  }
  if(session&&!logFinishing&&!logFinished){
    const auto& st=session->stats();
    notifications.observe(st.receivedMessages,st.messagesDelivered,st.messagesFailed,
      [](mobile_notice::Kind kind,bool queued){
        logEvent("NOTIFY_EVENT",unsigned(kind),unsigned(queued));
      });
    mobile_notice::Tone tone{};mobile_notice::Kind kind=mobile_notice::Kind::None;
    if(notifications.next(nowMs(),radio.state()!=State::Transmitting&&!phy.receivePending()&&!M5Cardputer.Speaker.isPlaying(),tone,kind)){
      const bool accepted=M5Cardputer.Speaker.tone(tone.hz,tone.ms);
      logEvent("NOTIFY_TONE",unsigned(kind),unsigned(accepted));
    }
  }
  // Never use shared SPI for SD while TX is active or a receive IRQ awaits handling.
  if(sdReady&&!logFinished&&radio.state()!=State::Transmitting&&!phy.receivePending()){
    logs.drain(sd,false);
    if(logFinishing){
      if(!logs.healthy()){logFinishing=false;dirty=true;}
      else if(!logs.pending()&&session&&session->canArm()){
        logFinished=sd.finish();logFinishing=false;if(!logFinished)logs.fail();dirty=true;
      }
    }
  }
  if(statusPending&&radio.state()!=State::Transmitting&&!phy.receivePending()) {statusPending=false;status();}
  if((!sdReady||!logs.healthy())&&!sdFaultReported) {
    sdFaultReported=true;policy.disarmTrial();phy.disarmTrial();if(session)session->disarm();
    Serial.printf("SD FAULT; TX LOCKED lost=%lu\n",(unsigned long)logs.lost());dirty=true;
  }
  // Keep radio polling brisk even when editing; don't redraw during TX.
  const auto t=nowMs();
  if (canvasReady) {
    const auto key=displayClock(t);
    if (refresh.due(t,dirty,radio.state()==State::Transmitting,key)) draw(t,key);
  }
  delay(2);
}
