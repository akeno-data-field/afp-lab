#include <AFPBoard.h>
#include <E220Maintenance.h>
#include <AFPRadioEspNow.h>
#include <esp32-hal-rgb-led.h>
#include <esp_system.h>
#include <string.h>
using namespace afp;
using namespace afp::multi;
HardwareSerial RadioSerial(1);
board::E220Maintenance maintenance(RadioSerial);
bool maintenanceMode=false;
uint8_t e220Version=0;
e220::HardwareSerialStream radioStream(RadioSerial);
e220::Adapter lora(radioStream,e220::Profile(),board::kTxGapMs,board::kRxTurnaroundMs);
EspNow wifiRadio;
Port normal(wifiRadio,Mode::Normal),lr(wifiRadio,Mode::LR);
Node* nodes[3]={};
survey::Responder* responders[3]={};
e220::Profile savedRadio;
bool loraReady=false,keepAlive=false,ledOn=false;
uint64_t readyAtMs=0,keepStartMs=0,nextHeartbeatMs=0;
uint32_t bootId=0;
CommandLine commands;
static const int kLedPin=27;
static const uint32_t kKeepPeriodMs=10000,kKeepOnMs=2000;
class Diagnostics:public NodeListener {
 public:
  explicit Diagnostics(Mode m):mode(m){}
  void onData(const Packet&,const RxMetadata&) override {}
  void onNodeEvent(const NodeEvent& e) override {
    Serial.printf("%llu,%s,%s,%u,%u,%u,%lu\n",(unsigned long long)e.atMs,name(mode),nodeEventName(e.type),e.kind,e.src,e.dst,(unsigned long)e.seq);
  }
 private: Mode mode;
};
Diagnostics diag0(Mode::LoRa),diag1(Mode::Normal),diag2(Mode::LR);
void reportRadio(){
  if(!savedRadio.known){Serial.println("RADIO METADATA unavailable");return;}
  Serial.printf("{\"schema\":\"afp-fixed-radio-v1\",\"node_id\":%u,\"boot_id\":%lu,\"radio\":{\"model\":\"M5Stack E220-920 JP\",\"profile_source\":\"esp32_nvs_readback\",\"live_radio_configuration_verified\":false,\"registers_00_to_05_hex\":\"%02X%02X%02X%02X%02X%02X\",\"e220_version_register\":%u}}\n",unsigned(board::kFixedId),(unsigned long)bootId,unsigned(savedRadio.raw[0]),unsigned(savedRadio.raw[1]),unsigned(savedRadio.raw[2]),unsigned(savedRadio.raw[3]),unsigned(savedRadio.raw[4]),unsigned(savedRadio.raw[5]),unsigned(e220Version));
}
void reportPower(){Serial.printf("POWER boot_id=%lu uptime_s=%llu keepalive=%s battery_mv=unknown\n",(unsigned long)bootId,(unsigned long long)(board::nowMs()/1000ULL),keepAlive?"on":"off");}
void report(){reportPower();board::reportPowerProfile(Serial,savedRadio,e220Version);Serial.printf("E220 profile=%d candidate=%d (not presence)\n",int(savedRadio.known),int(loraReady));wifiRadio.report(Serial);Serial.println("P <peer MAC>: save/reboot; K/O: LED load on/off; L AUTO/OFF: E220; J: E220 JSON; E CONFIG: maintenance; ?: status");}
void setKeepAlive(bool enabled,uint64_t now){
  if(enabled!=keepAlive){Preferences p;if(!p.begin("afp-power",false)){Serial.println("POWER NVS open failed");return;}bool saved=p.putBool("keepalive",enabled)==1;p.end();if(!saved){Serial.println("POWER NVS write failed");return;}keepAlive=enabled;keepStartMs=now;}
  for(auto* r:responders)if(r)r->setStatus(bootId,keepAlive);reportPower();
}
void powerUpdate(uint64_t now){
  commands.poll([&](const char* s){if(!strcmp(s,"K"))setKeepAlive(true,now);else if(!strcmp(s,"O"))setKeepAlive(false,now);else if(!strcmp(s,"E CONFIG")){board::enterMaintenance();}else if(!strcmp(s,"J")){reportRadio();board::reportPowerProfile(Serial,savedRadio,e220Version);}else if(!strcmp(s,"?"))report();else if(!strcmp(s,"L AUTO")||!strcmp(s,"L OFF")){if(saveLoraEnabled(!strcmp(s,"L AUTO"))){Serial.println("SAVED / REBOOT");Serial.flush();ESP.restart();}else Serial.println("NVS ERROR");}else if(!strncmp(s,"P ",2)){if(wifiRadio.savePeer(s+2)){Serial.println("PEER SAVED / REBOOT");Serial.flush();ESP.restart();}else Serial.println("PEER INVALID / NVS ERROR");}});
  const bool on=keepAlive&&(now-keepStartMs)%kKeepPeriodMs<kKeepOnMs;
  if(on!=ledOn){rgbLedWrite(kLedPin,on?255:0,on?255:0,on?255:0);ledOn=on;}
  if(now>=nextHeartbeatMs){reportPower();nextHeartbeatMs=now+30000;}
}
void received(const uint8_t* p,size_t n,bool valid,int16_t rssi,uint64_t at,void*){if(nodes[0])nodes[0]->receive(p,n,valid,rssi,at);}
void setup(){
  Serial.begin(115200);bootId=board::randomId();rgbLedWrite(kLedPin,0,0,0);
  maintenanceMode=board::maintenanceActive();if(maintenanceMode){maintenance.begin();return;}
  Preferences power;if(power.begin("afp-power",true)){keepAlive=power.getBool("keepalive",false);power.end();}keepStartMs=board::nowMs();
  Serial.printf("BOOT reset_reason=%d\n",int(esp_reset_reason()));
  if(board::loadProfile(savedRadio)&&loadLoraEnabled()){board::printProfile(Serial,savedRadio);e220Version=board::loadPowerVersion(savedRadio);RadioSerial.setRxBufferSize(512);RadioSerial.begin(savedRadio.baud(),SERIAL_8N1,board::kRadioRx,board::kRadioTx);lora.setProfile(savedRadio);loraReady=true;reportRadio();}else Serial.println("E220 not enabled/configured; ESP-NOW independent");
  wifiRadio.begin();
  auto nc=board::nodeConfig(board::kFixedId);static Node n0(lora,nc);nc.ackDelayMs=0;nc.initialSequence=board::randomId();static Node n1(normal,nc);nc.initialSequence=board::randomId();static Node n2(lr,nc);
  static survey::Responder r0(n0,board::kMobileId,&diag0),r1(n1,board::kMobileId,&diag1),r2(n2,board::kMobileId,&diag2);
  nodes[0]=&n0;nodes[1]=&n1;nodes[2]=&n2;responders[0]=&r0;responders[1]=&r1;responders[2]=&r2;
  for(auto* r:responders)r->setStatus(bootId,keepAlive);
  readyAtMs=board::nowMs()+1000;report();Serial.println("TFN-01 READY: v0.4.2 multi-radio; ms,radio,event,kind,source,destination,seq");
}
void loop(){
  if(maintenanceMode){maintenance.poll();commands.poll([&](const char* s){if(!strcmp(s,"E EXIT OFF")&&!saveLoraEnabled(false)){Serial.println("LORA NVS ERROR");return;}maintenance.command(s);});delay(1);return;}
  const uint64_t now=board::nowMs();powerUpdate(now);if(now>=readyAtMs){if(loraReady){lora.poll(now,received);nodes[0]->update(now);}wifiRadio.poll(now,nodes[1],nodes[2]);if(wifiRadio.ready()){nodes[1]->update(now);nodes[2]->update(now);}}delay(1);}
