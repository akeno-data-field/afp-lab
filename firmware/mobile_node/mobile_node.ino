#include <AFPBoard.h>
#include <E220Maintenance.h>
#include <AFPCardputer.h>
#include <AFPRadioEspNow.h>
#include <GnssAuto.h>
#include <string.h>
using namespace afp;
using namespace afp::multi;
HardwareSerial RadioSerial(1),GnssSerial(2);
board::E220Maintenance maintenance(RadioSerial);
bool maintenanceMode=false;
uint8_t e220Version=0;
e220::HardwareSerialStream radioStream(RadioSerial);
e220::Profile radioProfile;
e220::Adapter lora(radioStream,e220::Profile(),board::kTxGapMs,board::kRxTurnaroundMs);
EspNow wifiRadio;
Port normal(wifiRadio,Mode::Normal),lr(wifiRadio,Mode::LR);
mobile::Gnss gnss(GnssSerial);
mobile::SessionLogger logger;
mobile::CardputerUi ui;
Node* nodes[3]={};
survey::SurveyEngine* engines[3]={};
survey::GnssFix latestFix;
Cycle cycle;
CommandLine commands;
uint8_t selection=0,view=0;
int requestedSelection=-1;
uint32_t gnssPolicy=0;
GnssAuto gpsAuto;
bool gpsWasPresent=false;
bool loraReplySeen=false;
bool loraReady=false,sessionOpen=false,stopping=false;
uint64_t readyAtMs=0,nextTrackMs=0,txGuardUntilMs=0,nextBatteryMs=0;
int batteryPercent=-1,batteryMv=-1;
const char* message="1 LoRa 2 NOW 3 LR 4 CMP";
static const uint32_t kEspIntervalMs=10000,kEspTimeoutMs=1500;
static const char* labels[]={"AFP LoRa","AFP NOW","AFP LR"};
static const char* compareLabels[]={"CMP:LoRa","CMP:NOW","CMP:LR"};
bool available(unsigned i){return i==0?loraReady:wifiRadio.ready();}
bool modeReady(unsigned mode){return mode==3?wifiRadio.ready():mode<3&&available(mode);}
bool selectionReady(){return modeReady(selection);}
const char* selectionName(unsigned mode){return mode==3?(loraReady?"compare_all":"compare_espnow"):name(static_cast<Mode>(mode));}
uint8_t compareMask(){return loraReady?7:6;}
bool anyPending(){for(auto* e:engines)if(e&&e->pending())return true;return false;}
bool anyQueued(){for(unsigned i=0;i<3;++i)if(nodes[i]&&nodes[i]->queued())return true;return false;}
void stopAll(){requestedSelection=-1;for(auto* e:engines)e->requestStop();stopping=true;}
class Observer:public survey::SurveyListener {
 public:
  explicit Observer(Mode m):mode(m){}
  void onSample(const survey::Sample& sample) override {
    mobile::RadioObservation rf;
    rf.mode=name(mode);rf.cycleId=cycle.id();
    if(mode==Mode::LoRa&&sample.result==survey::Result::Success)loraReplySeen=true;
    if(mode==Mode::LoRa){rf.frequencyMhz=radioProfile.frequencyKhz()/1000.0;rf.channel=radioProfile.channel();const int power=board::jpPowerDbm(e220Version,radioProfile.raw[3]);rf.txCapDbm=power;rf.txCapKnown=radioProfile.known&&power>=0;rf.txSettingSource=rf.txCapKnown?"e220_versioned_readback":"e220_power_unknown";rf.phy="e220_saved_profile";}
    else {rf.frequencyMhz=2412;rf.channel=EspNow::kChannel;rf.phy=mode==Mode::LR?"lr_250kbps":"11b_1mbps";rf.txCapKnown=wifiRadio.capKnown();rf.txCapDbm=wifiRadio.capQdbm()/4.0;rf.txSettingSource="esp32_configured_cap";rf.macStatus=wifiRadio.macStatus(mode,sample.seq);rf.callbackFault=wifiRadio.fault();}
    if(sessionOpen)logger.logSample(sample,batteryMv,batteryPercent,rf);
    Serial.printf("%llu,%s,%lu,%s\n",(unsigned long long)sample.startedMs,name(mode),(unsigned long)sample.seq,survey::resultName(sample.result));
    if(sessionOpen&&cycle.current()==index(mode))cycle.advance();
  }
  void onLinkChanged(survey::LinkState before,survey::LinkState after,uint64_t now) override {
    if(selection!=3||view==index(mode))ui.notifyLinkChange(before,after,now);
    if(sessionOpen){char detail[48];snprintf(detail,sizeof detail,"%s:%s",name(mode),survey::linkStateName(after));logger.logEvent("link_state",now,latestFix,detail);}
  }
  void onNodeEvent(const NodeEvent& e) override {
    if(mode==Mode::LoRa&&e.type==NodeEventType::TxSubmitted&&radioProfile.known)txGuardUntilMs=e.atMs+board::kTxGapMs+(32ULL*10000ULL+radioProfile.baud()-1)/radioProfile.baud();
    if(!sessionOpen)return;
    char detail[128];snprintf(detail,sizeof detail,"radio=%s;kind=%u;src=%u;dst=%u;seq=%lu",name(mode),e.kind,e.src,e.dst,(unsigned long)e.seq);logger.logEvent(nodeEventName(e.type),e.atMs,latestFix,detail);
  }
 private: Mode mode;
};
Observer o0(Mode::LoRa),o1(Mode::Normal),o2(Mode::LR);
void received(const uint8_t* p,size_t n,bool valid,int16_t rssi,uint64_t at,void*){if(nodes[0])nodes[0]->receive(p,n,valid,rssi,at);}
void report(){
  board::reportPowerProfile(Serial,radioProfile,e220Version);
  Serial.printf("E220 profile=%d enabled=%d candidate=%d reply_seen_since_boot=%d (physical presence not detected)\n",int(radioProfile.known),int(loadLoraEnabled()),int(loraReady),int(loraReplySeen));
  Serial.printf("GNSS EXT G15/G13 policy=%s baud=%lu NMEA=%s fix=%d (Cap/external unknown)\n",gnssPolicy?"manual":"auto",(unsigned long)gpsAuto.baud(),gpsAuto.present(board::nowMs())?"detected":"not detected",int(latestFix.locationValid));
  wifiRadio.report(Serial);Serial.println("P <peer MAC>; G AUTO / G 9600 / G 115200; L AUTO / L OFF; E CONFIG; ?: status (settings reboot)");
}
void startSession(uint64_t now){
  if(sessionOpen||now<readyAtMs)return;
  if(!selectionReady()){message=selection==0?"E220 CONFIG / L AUTO (?)":"CHECK RF / PEER (?)";return;}
  if(!logger.sdReady()&&!logger.beginSd()){message=logger.error();return;}
  mobile::SessionInfo info;info.sessionId=board::randomId();info.nodeId=board::kMobileId;info.peerId=board::kFixedId;
  info.intervalMs=board::kIntervalMs;info.responseTimeoutMs=loraReady?board::kResponseTimeoutMs:kEspTimeoutMs;info.maxFixAgeMs=board::kMaxFixAgeMs;
  if(loraReady){info.radioUartBaud=radioProfile.baud();info.radioTxGuardMs=board::kTxGapMs;info.radioSettingsVerified=true;info.radioRssiEnabled=radioProfile.packetRssiEnabled();info.radioFixedMode=radioProfile.fixedTransmission();info.radioChannel=radioProfile.channel();memcpy(info.radioRegisters,radioProfile.raw,sizeof(info.radioRegisters));}
  info.firmwareRevision=board::kFirmwareVersion;info.compactAck=true;info.requestStatus=true;
  info.multiRadio=true;info.radioSelection="dynamic";info.e220Version=e220Version;info.gnssBaud=gpsAuto.baud();info.gnssAuto=gnssPolicy==0;info.gnssDetected=gpsAuto.present(now);info.espReady=wifiRadio.ready();info.espCapKnown=wifiRadio.capKnown();info.espCapQdbm=wifiRadio.capQdbm();
  if(!logger.beginSession(info,now)){message=logger.error();return;}
  cycle.start(selection,compareMask());view=uint8_t(cycle.current());requestedSelection=-1;
  for(unsigned i=0;i<3;++i)if(available(i)&&!engines[i]->start(now,info.sessionId)){stopAll();logger.close(now);stopping=false;message="SURVEY BUSY";return;}
  sessionOpen=true;stopping=false;nextTrackMs=now;message=nullptr;logger.logEvent("session_start",now,latestFix,selectionName(selection));
}
void setup(){
  auto cfg=M5.config();M5Cardputer.begin(cfg,true);Serial.begin(115200);ui.begin();maintenanceMode=board::maintenanceActive();
  if(maintenanceMode){M5Cardputer.Display.fillScreen(0);M5Cardputer.Display.setTextSize(1);M5Cardputer.Display.drawString("E220 MAINT - USB Serial",4,10);maintenance.begin();return;}
  gnssPolicy=loadGnssBaud();gpsAuto.begin(gnssPolicy,board::nowMs(),gnss.nmeaCount());gnss.begin(gpsAuto.baud());logger.beginSd();
  const bool savedProfile=board::loadProfile(radioProfile);e220Version=board::loadPowerVersion(radioProfile);loraReady=savedProfile&&loadLoraEnabled();if(loraReady){RadioSerial.setRxBufferSize(512);RadioSerial.begin(radioProfile.baud(),SERIAL_8N1,board::kRadioRx,board::kRadioTx);lora.setProfile(radioProfile);board::printProfile(Serial,radioProfile);}wifiRadio.begin();
  if(!loraReady&&wifiRadio.ready())selection=view=1;
  auto lc=board::surveyConfig();lc.compactAck=true;lc.requestStatus=true;auto ec=lc;ec.intervalMs=kEspIntervalMs;ec.responseTimeoutMs=kEspTimeoutMs;
  auto nc=board::nodeConfig(board::kMobileId);
  static Node n0(lora,nc);nc.ackDelayMs=0;nc.initialSequence=board::randomId();static Node n1(normal,nc);nc.initialSequence=board::randomId();static Node n2(lr,nc);
  static survey::SurveyEngine e0(n0,lc,o0),e1(n1,ec,o1),e2(n2,ec,o2);
  nodes[0]=&n0;nodes[1]=&n1;nodes[2]=&n2;engines[0]=&e0;engines[1]=&e1;engines[2]=&e2;
  readyAtMs=board::nowMs()+1000;report();
}
void loop(){
  if(maintenanceMode){M5Cardputer.update();maintenance.poll();commands.poll([&](const char* s){if(!strcmp(s,"E EXIT OFF")&&!saveLoraEnabled(false)){Serial.println("LORA NVS ERROR");return;}maintenance.command(s);});delay(1);return;}
  uint64_t now=board::nowMs();gnss.poll(now);latestFix=gnss.snapshot(now,board::kMaxFixAgeMs);
  bool switched=gpsAuto.update(now,gnss.nmeaCount());
  if(switched)gnss.begin(gpsAuto.baud());
  bool gpsPresent=gpsAuto.present(now);
  if(gpsPresent!=gpsWasPresent||switched){
    char detail[80];snprintf(detail,sizeof detail,"baud=%lu;nmea=%s;policy=%s",(unsigned long)gpsAuto.baud(),gpsPresent?"detected":"not_detected",gnssPolicy?"manual":"auto");
    Serial.println(detail);if(sessionOpen)logger.logEvent("gnss_uart",now,latestFix,detail);
    gpsWasPresent=gpsPresent;
  }
  if(now>=nextBatteryMs){batteryPercent=M5Cardputer.Power.getBatteryLevel();batteryMv=M5Cardputer.Power.getBatteryVoltage();nextBatteryMs=now+1000;}
  commands.poll([&](const char* s){if(!strcmp(s,"?"))report();else if(!strcmp(s,"E CONFIG")){if(sessionOpen||anyPending()||now<txGuardUntilMs)Serial.println("STOP AND SAVE SESSION BEFORE E CONFIG");else board::enterMaintenance();}else if(!sessionOpen){bool ok=false;if(!strncmp(s,"P ",2))ok=wifiRadio.savePeer(s+2);else if(!strcmp(s,"G AUTO"))ok=saveGnssBaud(0);else if(!strcmp(s,"L AUTO"))ok=saveLoraEnabled(true);else if(!strcmp(s,"L OFF"))ok=saveLoraEnabled(false);else if(!strcmp(s,"G 9600"))ok=saveGnssBaud(9600);else if(!strcmp(s,"G 115200"))ok=saveGnssBaud(115200);else return;if(ok){Serial.println("SAVED / REBOOT");Serial.flush();ESP.restart();}else Serial.println("CONFIG ERROR");}});
  if(now>=readyAtMs){if(loraReady)lora.poll(now,received);wifiRadio.poll(now,nodes[1],nodes[2]);}
  now=board::nowMs(); // callback timestamps can be newer than the loop-entry time
  const mobile::UiActions actions=ui.poll(now,sessionOpen,anyPending());
  if(actions.selectMode>=0&&!stopping){
    const unsigned target=unsigned(actions.selectMode);
    if(!sessionOpen){selection=uint8_t(target);view=selection==3?(loraReady?0:1):selection;message="1 LoRa 2 NOW 3 LR 4 CMP";}
    else if(target==selection){requestedSelection=-1;message=nullptr;}
    else if(modeReady(target)){requestedSelection=int(target);message="SWITCH AFTER CURRENT PROBE";}
    else {requestedSelection=-1;message="RF UNAVAILABLE";}
  }
  if(selection==3&&actions.nextRadioView){view=(view+1)%3;if(view==0&&!loraReady)view=1;}
  if(actions.start)startSession(now);
  if(actions.stop&&sessionOpen&&!stopping){stopAll();message="FINISHING / SAVING";logger.logEvent("stop_requested",now,latestFix);}
  if(actions.marker&&sessionOpen&&logger.logEvent("marker",now,latestFix))ui.notifyMarker(now);
  if(sessionOpen&&now>=nextTrackMs){logger.logTrack(latestFix,now,batteryMv,batteryPercent);nextTrackMs=now+1000;}
  if(sessionOpen&&(cycle.includes(1)||cycle.includes(2))&&wifiRadio.fault()){if(!stopping){stopAll();message="ESP CALLBACK FAULT / STOP";logger.logEvent("radio_fault",now,latestFix,"esp_now_callback_timeout");}engines[1]->abortLocal(now);engines[2]->abortLocal(now);}
  if(sessionOpen&&!logger.healthy()&&!stopping){stopAll();message=logger.error();}
  // Complete/time out old attempts before starting the next mode. Only one
  // engine is allowed to start a request. Per-mode interval is still enforced.
  for(unsigned i=0;i<3;++i)engines[i]->update(now,latestFix,false);
  if(sessionOpen&&!stopping&&!anyPending()&&!anyQueued()&&!wifiRadio.txBusy()){
    if(requestedSelection>=0){
      const unsigned target=unsigned(requestedSelection);requestedSelection=-1;
      if(modeReady(target)){
        const unsigned old=selection;selection=uint8_t(target);cycle.change(selection,compareMask());view=uint8_t(cycle.current());
        char detail[100];snprintf(detail,sizeof detail,"from=%s;to=%s;cycle=%lu",selectionName(old),selectionName(selection),(unsigned long)cycle.id());
        logger.logEvent("radio_switch",now,latestFix,detail);Serial.println(detail);message=nullptr;
      }else message="RF UNAVAILABLE";
    }
    const unsigned i=cycle.current();if(i<3&&logger.healthy()&&(i!=0||now>=txGuardUntilMs))engines[i]->update(now,latestFix,true);
  }
  if(now>=readyAtMs){if(loraReady)nodes[0]->update(now);if(wifiRadio.ready()||wifiRadio.fault()){nodes[1]->update(now);nodes[2]->update(now);}}
  if(sessionOpen){logger.flush(now);if(!logger.healthy()&&!stopping){stopAll();message=logger.error();}
    if(stopping&&!anyPending()&&!anyQueued()&&!wifiRadio.txBusy()&&now>=txGuardUntilMs){bool healthy=logger.healthy();bool end=healthy&&logger.logEvent("session_end",now,latestFix);bool saved=logger.close(now,end);sessionOpen=false;stopping=false;message=healthy&&saved?"SAVED  1/2/3/4 ENTER":logger.error();}}
  mobile::UiState state;state.running=sessionOpen;state.stopping=stopping;state.radioReady=selectionReady();state.sdReady=logger.sdReady();state.recording=logger.recording();state.batteryMv=batteryMv;state.batteryPercent=batteryPercent;state.intervalMs=view==0?board::kIntervalMs:kEspIntervalMs;state.responseTimeoutMs=view==0?board::kResponseTimeoutMs:kEspTimeoutMs;state.message=message;state.modeLabel=selection==3?compareLabels[view]:labels[view];
  ui.render(*engines[view],latestFix,state,now);delay(1);
}
