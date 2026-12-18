#include <M5Cardputer.h>
#include <SPI.h>
#include <SD.h>
#include <esp_timer.h>
#include <WiFi.h>
#include <WebServer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>

// AFP Sub-zero bench logger v0.1.7: power and KMeter-ISO.
constexpr uint8_t INA=0x41;
uint8_t hubAddress=0;
int detectedHubCount=0;
bool i2cReady=false;
constexpr uint32_t I2C_HZ=100000, SAMPLE_MS=100;
constexpr uint16_t INA_CONFIG=0x4327; // 4 averages, 1.1 ms bus/shunt, continuous
const double SHUNT[4]={0.08,0.08,0.08,0.005};
struct Channel {
  bool found=false, valid=false, prevValid=false;
  uint64_t t=0, prevT=0;
  double v=0,i=0,p=0,prevP=0,wh=0;
  uint32_t errors=0;
  int16_t rawShunt=0;
  uint16_t rawBus=0;
};
Channel ch[4];
constexpr uint8_t KMETER=0x66;
constexpr uint32_t TEMP_MS=1000;
struct TempChannel {
  bool found=false, valid=false;
  uint8_t fault=0;
  int32_t rawProbe=0, rawInternal=0;
  uint32_t errors=0;
  uint64_t t=0;
  const char *status="NOT_FOUND";
};
TempChannel tc[2];
uint64_t nextTemp=0;
M5Canvas frame;
bool frameOK=false;
File powerFile, eventFile, tempFile;
bool hubOK=false, sdOK=false, recording=false, storageError=false;
uint64_t nextSample=0, lastDraw=0, lastFlush=0, lastSerial=0, sessionStart=0;
char folder[24]="";
uint64_t nowMs(){return uint64_t(esp_timer_get_time()/1000);}

// Only the measurement loop touches sensors and SD. HTTP runs in its own task.
#ifndef AFP_SUBZERO_AP_PASSWORD
#define AFP_SUBZERO_AP_PASSWORD "AFP-SZ-2026"
#endif
struct Snapshot {
  Channel power[4]; TempChannel temp[2];
  uint64_t uptime=0, sequence=0, session=0;
  bool hub=false, sd=false, rec=false, storage=false;
  char path[24]="";
};
Snapshot getSnapshot();
String statusJson(const Snapshot &s);
String measurementsJson(const Snapshot &s);
Snapshot latest;
portMUX_TYPE snapshotMux=portMUX_INITIALIZER_UNLOCKED;
void publishSnapshot(){
  Snapshot next;
  for(int k=0;k<4;k++)next.power[k]=ch[k];
  for(int k=0;k<2;k++)next.temp[k]=tc[k];
  next.uptime=nowMs();next.session=sessionStart;
  next.hub=hubOK;next.sd=sdOK;next.rec=recording;next.storage=storageError;
  snprintf(next.path,sizeof(next.path),"%s",folder);
  portENTER_CRITICAL(&snapshotMux);
  next.sequence=latest.sequence+1;latest=next;
  portEXIT_CRITICAL(&snapshotMux);
}
Snapshot getSnapshot(){
  Snapshot copy;
  portENTER_CRITICAL(&snapshotMux);copy=latest;portEXIT_CRITICAL(&snapshotMux);
  return copy;
}
const char *jb(bool b){return b?"true":"false";}
String numberOrNull(bool valid,double value,int digits){return valid?String(value,digits):String("null");}
String statusJson(const Snapshot &s){
  char b[384];
  snprintf(b,sizeof(b),"{\"sequence\":%llu,\"uptime_ms\":%llu,\"snapshot_age_ms\":%llu,\"hub_ok\":%s,\"sd_ok\":%s,\"recording\":%s,\"storage_error\":%s,\"folder\":\"%s\",\"session_start_ms\":%llu}",
    (unsigned long long)s.sequence,(unsigned long long)s.uptime,(unsigned long long)(nowMs()-s.uptime),jb(s.hub),jb(s.sd),jb(s.rec),jb(s.storage),s.path,(unsigned long long)s.session);
  return String(b);
}
String measurementsJson(const Snapshot &s){
  String out=statusJson(s);out.remove(out.length()-1);out+=",\"power\":[";
  char b[256];
  for(int k=0;k<4;k++){
    const auto &c=s.power[k];if(k)out+=',';
    bool valid=c.found&&c.valid;
    snprintf(b,sizeof(b),"{\"channel\":%d,\"found\":%s,\"valid\":%s,\"sample_ms\":%llu,\"errors\":%lu,\"voltage_v\":",k,jb(c.found),jb(valid),(unsigned long long)c.t,(unsigned long)c.errors);
    out+=b;out+=numberOrNull(valid,c.v,5);out+=",\"current_a\":";out+=numberOrNull(valid,c.i,7);out+=",\"power_w\":";out+=numberOrNull(valid,c.p,7);out+='}';
  }
  out+="],\"temperature\":[";
  for(int k=0;k<2;k++){
    const auto &c=s.temp[k];if(k)out+=',';bool valid=c.found&&c.valid;
    snprintf(b,sizeof(b),"{\"channel\":%d,\"found\":%s,\"valid\":%s,\"sample_ms\":%llu,\"errors\":%lu,\"fault\":%u,\"status\":\"%s\",\"probe_c\":",k+4,jb(c.found),jb(valid),(unsigned long long)c.t,(unsigned long)c.errors,c.fault,c.status);
    out+=b;out+=numberOrNull(valid,c.rawProbe/100.0,2);out+=",\"internal_c\":";out+=numberOrNull(valid,c.rawInternal/100.0,2);out+='}';
  }
  out+="]}";return out;
}
// SD operations are executed only by loop(), never by the HTTP task.
enum ControlOp { START_LOG, STOP_LOG, MARK_LOG, READ_LOG };
void handleControl(WebServer &server, ControlOp op);
struct ControlRequest { uint32_t id; ControlOp op; char path[32]; uint32_t offset; };
struct ControlReply { uint32_t id; bool ok; uint32_t size; uint16_t count; uint8_t data[4096]; };
QueueHandle_t controlRequests=nullptr, controlReplies=nullptr;
void handleControl(WebServer &server, ControlOp op){
  static uint32_t id=0;
  ControlRequest req{++id,op}; static ControlReply reply;
  if(xQueueSend(controlRequests,&req,0)!=pdTRUE){server.send(503,"application/json","{\"error\":\"busy\"}");return;}
  uint64_t deadline=nowMs()+5000;
  while(nowMs()<deadline){
    if(xQueueReceive(controlReplies,&reply,pdMS_TO_TICKS(50))==pdTRUE && reply.id==req.id){
      server.send(reply.ok?200:409,"application/json",statusJson(getSnapshot()));return;
    }
  }
  server.send(504,"application/json","{\"error\":\"outcome_unknown_check_status\"}");
}
// Bounded SD reads, serviced by the measurement loop only while LIVE.
void handleRead(WebServer &server){
  bool binary=server.uri()=="/api/session/binary";
  String session=server.arg("session"), name=server.arg("file"), offset=server.arg("offset");
  bool valid=session.length()==6 && session.startsWith("SZ");
  for(int i=2;i<6 && valid;i++) valid=isDigit(session[i]);
  valid=valid && (name=="power.csv" || name=="temperature.csv" || name=="events.csv");
  valid=valid && offset.length()>0 && offset.length()<=9;
  for(unsigned i=0;i<offset.length() && valid;i++) valid=isDigit(offset[i]);
  if(!valid){server.send(400,"text/plain","invalid arguments");return;}
  static uint32_t id=0x80000000; static ControlReply reply;
  ControlRequest req{++id,READ_LOG};
  snprintf(req.path,sizeof(req.path),"/%s/%s",session.c_str(),name.c_str());
  req.offset=strtoul(offset.c_str(),nullptr,10);
  if(xQueueSend(controlRequests,&req,0)!=pdTRUE){server.send(503,"text/plain","busy");return;}
  uint64_t deadline=nowMs()+5000;
  while(nowMs()<deadline){
    if(xQueueReceive(controlReplies,&reply,pdMS_TO_TICKS(50))==pdTRUE && reply.id==req.id){
      if(!reply.ok){server.send(409,"text/plain","read unavailable");return;}
      if(binary){
        uint32_t total=reply.size, pos=req.offset;
        server.setContentLength(total-pos);
        server.send(200,"application/octet-stream","");
        while(pos<total){
          if(!reply.ok || reply.size!=total || !reply.count || reply.count>total-pos){server.client().stop();return;}
          server.sendContent((const char*)reply.data,reply.count);
          pos+=reply.count;
          if(pos==total)return;
          if(!server.client().connected()){return;}
          req.id=++id;req.offset=pos;
          if(xQueueSend(controlRequests,&req,0)!=pdTRUE){server.client().stop();return;}
          uint64_t until=nowMs()+5000;bool received=false;
          while(nowMs()<until){if(xQueueReceive(controlReplies,&reply,pdMS_TO_TICKS(50))==pdTRUE && reply.id==req.id){received=true;break;}}
          if(!received){server.client().stop();return;}
        }
        return;
      }
      String body; body.reserve(8500);
      body="{\"size\":"+String(reply.size)+",\"offset\":"+String(req.offset)+",\"hex\":\"";
      const char *hex="0123456789abcdef";
      for(unsigned i=0;i<reply.count;i++){body+=hex[reply.data[i]>>4];body+=hex[reply.data[i]&15];}
      body+="\"}";server.send(200,"application/json",body);return;
    }
  }
  server.send(504,"text/plain","read timeout");
}
void apiTask(void *){
  WiFi.mode(WIFI_AP);
  if(!WiFi.softAP("AFP-SUBZERO",AFP_SUBZERO_AP_PASSWORD,1,false,1)){
    WiFi.mode(WIFI_OFF);vTaskDelete(nullptr);return;
  }
  WebServer server(80);
  server.on("/api/info",HTTP_GET,[&](){server.send(200,"application/json","{\"version\":\"0.1.7\",\"api_version\":1,\"power_period_ms\":100,\"temperature_period_ms\":1000}");});
  server.on("/api/status",HTTP_GET,[&](){server.send(200,"application/json",statusJson(getSnapshot()));});
  server.on("/api/measurements",HTTP_GET,[&](){server.send(200,"application/json",measurementsJson(getSnapshot()));});
  server.on("/api/recording/start",HTTP_POST,[&](){handleControl(server,START_LOG);});
  server.on("/api/recording/stop",HTTP_POST,[&](){handleControl(server,STOP_LOG);});
  server.on("/api/marker",HTTP_POST,[&](){handleControl(server,MARK_LOG);});
  server.on("/api/session/read",HTTP_GET,[&](){handleRead(server);});
  server.on("/api/session/binary",HTTP_GET,[&](){handleRead(server);});
  server.onNotFound([&](){server.send(404,"application/json","{\"error\":\"not_found\"}");});
  server.begin();
  for(;;){server.handleClient();vTaskDelay(pdMS_TO_TICKS(10));}
}

bool hubSelectAddress(uint8_t address,uint8_t mask){
  auto &bus=M5.Ex_I2C;
  bool a=bus.start(address,false,I2C_HZ);
  bool b=a && bus.write(mask);
  bool c=bus.stop();
  return a && b && c;
}
bool hubSelect(uint8_t mask){return hubAddress!=0 && hubSelectAddress(hubAddress,mask);}
bool read16(uint8_t reg,uint16_t &v){
  uint8_t b[2];
  if(!M5.Ex_I2C.readRegister(INA,reg,b,2,I2C_HZ)) return false;
  v=(uint16_t(b[0])<<8)|b[1]; return true;
}
bool write16(uint8_t reg,uint16_t v){
  uint8_t b[2]={uint8_t(v>>8),uint8_t(v)};
  return M5.Ex_I2C.writeRegister(INA,reg,b,2,I2C_HZ);
}
// KMeter-ISO (U133-V11): signed little-endian int32, 0.01 C units.
// Not the original non-ISO KMeter four-byte streaming protocol.
int32_t decodeLE(const uint8_t *b){
  uint32_t u=uint32_t(b[0])|(uint32_t(b[1])<<8)|(uint32_t(b[2])<<16)|(uint32_t(b[3])<<24);
  return int32_t(int64_t(u)-(u&0x80000000u?4294967296LL:0LL));
}
bool kmRead(uint8_t reg,uint8_t *b,size_t n){
  return M5.Ex_I2C.readRegister(KMETER,reg,b,n,I2C_HZ);
}
void stopLog(){
  recording=false;
  if(powerFile){powerFile.flush();powerFile.close();}
  if(eventFile){eventFile.flush();eventFile.close();}
  if(tempFile){tempFile.flush();tempFile.close();}
}
void event(const char *name){
  Serial.printf("EVENT,%llu,%s\n",(unsigned long long)nowMs(),name);
  if(recording){
    if(!eventFile.printf("%llu,%s\n",(unsigned long long)(nowMs()-sessionStart),name)){
      storageError=true;stopLog();
    }
  }
}
void scan(){
  Serial.println("=== I2C SCAN START ===");
  hubOK=false;hubAddress=0;detectedHubCount=0;
  for(auto &c:ch){c.found=false;c.valid=false;c.prevValid=false;}
  for(auto &c:tc){c.found=false;c.valid=false;c.status="NOT_FOUND";}
  i2cReady=M5.Ex_I2C.begin();
  Serial.printf("External I2C begin: %s; SDA=%d SCL=%d\n",i2cReady?"OK":"FAIL",M5.Ex_I2C.getSDA(),M5.Ex_I2C.getSCL());
  if(i2cReady){
    // PaHub v2.1 allows DIP-selected addresses 0x70..0x77.
    // This bench bus is intended for one PaHub only. Disable all channels.
    for(uint8_t a=0x70;a<=0x77;a++){
      if(hubSelectAddress(a,0)){
        Serial.printf("PaHub candidate: 0x%02X\n",a);
        hubAddress=a;detectedHubCount++;
      }
    }
    hubOK=detectedHubCount==1;
    if(!hubOK){
      hubAddress=0;
      Serial.printf("PaHub: %s (%d candidates)\n",detectedHubCount?"MULTIPLE":"NOT FOUND",detectedHubCount);
      // Direct connection of a single INA226 (no PaHub) is a diagnostic only.
      uint16_t man=0,die=0;
      bool m=read16(0xFE,man),d=read16(0xFF,die);
      Serial.printf("Direct INA226 0x41: %s (ID %04X/%04X)\n",m&&d&&man==0x5449&&(die&0xFFF0)==0x2260?"OK":"NOT FOUND",man,die);
      Serial.println("Direct mode is diagnostic only; no current conversion or logging.");
    }else{
      Serial.printf("PaHub: OK at 0x%02X\n",hubAddress);
      for(int k=0;k<6;k++){
        bool selected=hubSelect(1<<k);
        if(selected)delay(5);
        uint16_t man=0,die=0;
        bool m=selected&&read16(0xFE,man);
        bool d=selected&&read16(0xFF,die);
        bool inaOK=m&&d&&man==0x5449&&(die&0xFFF0)==0x2260;
        Serial.printf("CH%d select=%s INA 0x41 ID=%04X/%04X: %s\n",k,selected?"OK":"FAIL",man,die,inaOK?"OK":m||d?"ID/READ ERROR":"NO INA");
        if(k>=4){
          uint8_t fault=0;
          bool kmOK=selected&&kmRead(0x20,&fault,1);
          tc[k-4].found=kmOK;tc[k-4].fault=fault;
          Serial.printf("CH%d KMeter-ISO 0x66: %s fault=0x%02X\n",k,kmOK?"FOUND":"NO RESPONSE",fault);
        }
        if(k<4 && inaOK){
          ch[k].found=write16(0,INA_CONFIG);
          Serial.printf("CH%d DUT%d expected %s: %s (confirm physical model)\n",k,k+1,k==3?"10A":"1A",ch[k].found?"OK":"CONFIG ERROR");
        }else if(k>=4 && inaOK){
          Serial.println("INA detected on a reserved KMeter channel; move to CH0-3 as appropriate.");
        }
      }
      hubSelect(0);
      Serial.println("NOTE: INA IDs do not identify 1A vs 10A. Use CH3 for 10A.");
    }
  }
  Serial.println("=== I2C SCAN END ===");
  event("SCAN");
}
void startLog(){
  if(!sdOK || recording)return;
  bool created=false;
  for(int n=1;n<=9999;n++){
    snprintf(folder,sizeof(folder),"/SZ%04d",n);
    if(!SD.exists(folder)){created=SD.mkdir(folder);break;}
  }
  if(!created){storageError=true;return;}
  String base(folder);
  powerFile=SD.open((base+"/power.csv").c_str(),FILE_WRITE);
  eventFile=SD.open((base+"/events.csv").c_str(),FILE_WRITE);
  tempFile=SD.open((base+"/temperature.csv").c_str(),FILE_WRITE);
  if(!powerFile || !eventFile || !tempFile){storageError=true;stopLog();return;}
  if(!powerFile.println("elapsed_ms,channel,device_id,bus_V,current_A,power_W,energy_Wh,raw_bus,raw_shunt,valid,status") || !eventFile.println("elapsed_ms,event") || !tempFile.println("elapsed_ms,channel,device_id,probe_C,internal_C,fault,raw_probe,raw_internal,valid,status")){
    storageError=true;stopLog();return;
  }
  for(auto &c:ch){c.wh=0;c.prevValid=false;}
  sessionStart=nowMs();lastFlush=sessionStart;storageError=false;recording=true;
  event("START");Serial.printf("SD session %s\n",folder);
}
void finishLog(){if(recording){event("STOP");stopLog();}}
void serviceControl(){
  ControlRequest req;
  if(!controlRequests || xQueueReceive(controlRequests,&req,0)!=pdTRUE)return;
  static ControlReply reply;
  reply.id=req.id; reply.ok=false; reply.size=0; reply.count=0;
  if(req.op==READ_LOG){
    if(!recording && sdOK){
      File f=SD.open(req.path,FILE_READ);
      if(f && !f.isDirectory() && f.size()<=999999999 && req.offset<=f.size()){
        reply.size=f.size();
        size_t want=min(size_t(sizeof(reply.data)),size_t(reply.size-req.offset));
        if(f.seek(req.offset)){
          reply.count=f.read(reply.data,want);
          reply.ok=reply.count==want;
        }
      }
      if(f)f.close();
    }
    xQueueOverwrite(controlReplies,&reply);return;
  }
  bool ok=false;
  if(req.op==START_LOG){startLog();ok=recording&&!storageError;}
  else if(req.op==STOP_LOG){finishLog();ok=!recording&&!storageError;}
  else if(recording){event("MARK");ok=recording&&!storageError;}
  publishSnapshot();
  reply.ok=ok;xQueueOverwrite(controlReplies,&reply);
}
void sample(int k){
  Channel &c=ch[k];
  if(!c.found)return;
  uint16_t rawS=0,rawV=0;
  bool ok=hubSelect(1<<k) && read16(1,rawS) && read16(2,rawV);
  c.t=nowMs();
  const char *status="OK";
  if(ok && (rawV>24000 || rawS==0x7FFF || rawS==0x8000)){ok=false;status="RANGE";}
  else if(!ok)status="I2C_ERROR";
  c.valid=ok;
  if(ok){
    c.rawShunt=int16_t(rawS);c.rawBus=rawV;
    c.v=rawV*0.00125;
    c.i=c.rawShunt*0.0000025/SHUNT[k];
    c.p=c.v*c.i;
    if(recording && c.prevValid && c.t-c.prevT<=3*SAMPLE_MS){
      c.wh+=(c.p+c.prevP)*0.5*double(c.t-c.prevT)/3600000.0;
    }
    c.prevValid=true;c.prevT=c.t;c.prevP=c.p;
  }else{c.prevValid=false;c.errors++;}
  if(recording){
    size_t n;
    if(ok)n=powerFile.printf("%llu,%d,%d,%.5f,%.7f,%.7f,%.9f,%u,%d,1,OK\n",(unsigned long long)(c.t-sessionStart),k,k+1,c.v,c.i,c.p,c.wh,c.rawBus,c.rawShunt);
    else n=powerFile.printf("%llu,%d,%d,,,,%.9f,,,0,%s\n",(unsigned long long)(c.t-sessionStart),k,k+1,c.wh,status);
    if(!n){storageError=true;stopLog();}
  }
}
void sampleTemp(int k){
  TempChannel &c=tc[k];
  if(!c.found)return;
  uint8_t f=0,b[4],a[4];
  bool statusOK=hubSelect(1<<(k+4)) && kmRead(0x20,&f,1);
  bool valuesOK=false;
  c.fault=f;c.valid=false;
  c.status="I2C_ERROR";
  if(statusOK){
    if(f!=0)c.status="SENSOR_FAULT";
    else {
      valuesOK=kmRead(0x00,b,4)&&kmRead(0x10,a,4);
      if(valuesOK){
        c.rawProbe=decodeLE(b);c.rawInternal=decodeLE(a);
        c.valid=c.rawProbe>=-20000 && c.rawProbe<=135000 && c.rawInternal>=-4000 && c.rawInternal<=12500;
        c.status=c.valid?"OK":"RANGE";
      }
    }
  }
  c.t=nowMs();
  if(!c.valid)c.errors++;
  if(recording){
    size_t n;
    if(c.valid)n=tempFile.printf("%llu,%d,%d,%.2f,%.2f,%u,%ld,%ld,1,OK\n",(unsigned long long)(c.t-sessionStart),k+4,k==0?1:4,c.rawProbe/100.0,c.rawInternal/100.0,c.fault,(long)c.rawProbe,(long)c.rawInternal);
    else if(statusOK)n=tempFile.printf("%llu,%d,%d,,,%u,,,0,%s\n",(unsigned long long)(c.t-sessionStart),k+4,k==0?1:4,c.fault,c.status);
    else n=tempFile.printf("%llu,%d,%d,,,,,,0,%s\n",(unsigned long long)(c.t-sessionStart),k+4,k==0?1:4,c.status);
    if(!n){storageError=true;stopLog();}
  }
}
void render(){
  if(!frameOK)return;
  auto &d=frame;
  d.fillSprite(BLACK);d.setTextSize(1);d.setTextColor(WHITE,BLACK);
  d.setCursor(3,2);d.printf("AFP SUBZERO v0.1.7 %s",recording?"REC":"LIVE");
  d.setCursor(3,14);d.printf("Hub:%s SD:%s %s",hubOK?"OK":"ERR",storageError?"ERR":sdOK?"OK":"NONE",recording?folder:"");
  d.setCursor(3,26);d.print("CH     V       mA       mW");
  for(int k=0;k<4;k++){
    Channel &c=ch[k];d.setCursor(3,38+12*k);
    if(!c.found){d.setTextColor(0x7BEF,BLACK);d.printf("%d      -- not found --",k);}
    else if(!c.valid){d.setTextColor(RED,BLACK);d.printf("%d      READ ERR %lu",k,(unsigned long)c.errors);}
    else{d.setTextColor(GREEN,BLACK);d.printf("%d   %5.2f  %7.1f  %7.1f",k,c.v,c.i*1000,c.p*1000);}
  }
  for(int k=0;k<2;k++){
    auto &c=tc[k];d.setCursor(3,88+12*k);
    if(!c.found){d.setTextColor(0x7BEF,BLACK);d.printf("T%d   -- not found --",k+4);}
    else if(!c.valid){d.setTextColor(RED,BLACK);d.printf("T%d %s %02X",k+4,c.status,c.fault);}
    else{d.setTextColor(CYAN,BLACK);d.printf("T%d %6.2fC  int %6.2fC",k+4,c.rawProbe/100.0,c.rawInternal/100.0);}
  }
  d.setTextColor(WHITE,BLACK);d.setCursor(3,124);d.print(recording?"S:Stop R:Scan M:Mark":"S:Start R:Scan");
  frame.pushSprite(&M5Cardputer.Display,0,0);
}
void setup(){
  auto cfg=M5.config();M5Cardputer.begin(cfg,true);
  Serial.begin(115200);WiFi.mode(WIFI_OFF);
  // M5Cardputer initializes the native landscape orientation. Preserve it.
  auto &lcd=M5Cardputer.Display;
  if(lcd.width()<lcd.height()) lcd.setRotation((lcd.getRotation()+1)&3);
  frame.setColorDepth(8);
  frameOK=frame.createSprite(lcd.width(),lcd.height())!=nullptr;
  Serial.printf("Display %dx%d; canvas: %s\n",lcd.width(),lcd.height(),frameOK?"OK":"FAIL");
  if(!frameOK){
    lcd.fillScreen(BLACK);lcd.setTextColor(WHITE,BLACK);lcd.setTextSize(1);
    lcd.setCursor(3,3);lcd.println("Display buffer unavailable");
    lcd.println("Use serial monitor");
  }
  SPI.begin(40,39,14,12);
  sdOK=SD.begin(12,SPI,10000000);
  Serial.println("Commands: r/R scan, s/S record, m/M mark (keyboard or serial)");
  scan();nextSample=nowMs();nextTemp=nextSample;render();
  publishSnapshot();
  controlRequests=xQueueCreate(1,sizeof(ControlRequest));
  controlReplies=xQueueCreate(1,sizeof(ControlReply));
  if(!controlRequests || !controlReplies){Serial.println("Control queue allocation failed");return;}
  if(xTaskCreate(apiTask,"subzero_api",8192,nullptr,1,nullptr)!=pdPASS)Serial.println("API task creation failed");
}
void loop(){
  serviceControl();
  M5Cardputer.update();
  if(M5Cardputer.Keyboard.isChange() && M5Cardputer.Keyboard.isPressed()){
    auto &kb=M5Cardputer.Keyboard;
    if(kb.isKeyPressed('s')){if(recording)finishLog();else startLog();}
    if(kb.isKeyPressed('r') || kb.isKeyPressed('R')){Serial.println("KEY R");scan();nextSample=nowMs();nextTemp=nextSample;}
    if(kb.isKeyPressed('m'))event("MARK");
  }
  while(Serial.available()){
    int c=Serial.read();
    if(c=='r'||c=='R'){Serial.println("SERIAL R");scan();nextSample=nowMs();nextTemp=nextSample;}
    else if(c=='s'||c=='S'){if(recording)finishLog();else startLog();}
    else if(c=='m'||c=='M')event("MARK");
  }
  uint64_t t=nowMs();
  if(t>=nextSample){
    if(t-nextSample>=SAMPLE_MS)event("SAMPLE_LATE");
    nextSample=t+SAMPLE_MS;
    for(int k=0;k<4;k++)sample(k);
  }
  t=nowMs();
  if(t>=nextTemp){nextTemp=t+TEMP_MS;for(int k=0;k<2;k++)sampleTemp(k);}
  t=nowMs();
  if(recording && t-lastFlush>=2000){powerFile.flush();eventFile.flush();tempFile.flush();lastFlush=t;}
  if(t-lastDraw>=500){render();lastDraw=t;}
  if(t-lastSerial>=1000){
    for(int k=0;k<4;k++)if(ch[k].found){auto &c=ch[k];if(c.valid)Serial.printf("CH%d V=%.3f I=%.2fmA P=%.2fmW E=%.6fWh\n",k,c.v,c.i*1000,c.p*1000,c.wh);else Serial.printf("CH%d READ ERROR\n",k);}
    for(int k=0;k<2;k++)if(tc[k].found){auto &c=tc[k];
      if(c.valid)Serial.printf("T%d probe=%.2fC internal=%.2fC raw=%ld/%ld\n",k+4,c.rawProbe/100.0,c.rawInternal/100.0,(long)c.rawProbe,(long)c.rawInternal);
      else Serial.printf("T%d %s fault=0x%02X\n",k+4,c.status,c.fault);
    }
    lastSerial=t;
  }
  static uint64_t lastPublish=0;
  if(nowMs()-lastPublish>=SAMPLE_MS){publishSnapshot();lastPublish=nowMs();}
  delay(1);
}
