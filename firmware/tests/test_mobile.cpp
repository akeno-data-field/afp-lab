// Run against the real TinyGPSPlus source; only board/SD/display IO are mocked.
#include <AFPCardputer.h>
#include <SPI.h>

#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

uint32_t fakeMillis = 0;
std::map<int,int> fakePins;
SerialConsole Serial;
SPIClass SPI;
SDClass SD;
bool fakeWriteFailure=false, fakeFlushFailure=false, fakeMountFailure=false;
std::map<std::string, std::shared_ptr<FakeFileData> > fakeFiles;
std::set<std::string> fakeDirectories;
std::vector<DrawCall> fakeDraws;
bool fakeCanvasFailure=false;
FakeCardputer M5Cardputer;

using namespace afp;

std::string nmea(const std::string& fields) {
  unsigned char sum=0;
  for (char c:fields) sum ^= static_cast<unsigned char>(c);
  char checksum[8]; std::snprintf(checksum,sizeof(checksum),"*%02X\r\n",sum);
  return "$"+fields+checksum;
}
void feed(mobile::Gnss& gnss, HardwareSerial& serial, const std::string& body,
          uint32_t now) {
  fakeMillis=now; serial.feed(nmea(body)); gnss.poll(now);
}
std::vector<std::string> csvFields(const std::string& row) {
  std::vector<std::string> fields;
  std::string field;
  bool quoted=false;
  for(size_t i=0;i<row.size();++i) {
    const char c=row[i];
    if(c=='"') {
      if(quoted && i+1<row.size() && row[i+1]=='"') { field+='"';++i; }
      else quoted=!quoted;
    } else if(c==',' && !quoted) { fields.push_back(field);field.clear(); }
    else if(c=='\n' && !quoted) break;
    else field+=c;
  }
  assert(!quoted);
  fields.push_back(field);
  return fields;
}
std::string lastRow(const std::string& rows) {
  size_t end=rows.size();
  if(end && rows[end-1]=='\n') --end;
  const size_t start=rows.rfind('\n',end-1);
  return rows.substr(start==std::string::npos?0:start+1,end-(start==std::string::npos?0:start+1));
}

void testGnss() {
  HardwareSerial serial;
  mobile::Gnss gnss(serial);
  gnss.begin();
  assert(serial.baud==115200 && serial.rx==15 && serial.tx==13 && serial.bufferSize==2048);
  auto fix=gnss.snapshot(0);
  assert(!fix.locationValid && !fix.utcValid && !fix.altitudeValid);
  // Coordinates are synthetic zero and ten/twenty degrees, not field data.
  const auto sentence=nmea("GNRMC,120000.000,A,0000.0000,N,00000.0000,E,1.00,0.00,051226,,,A");
  fakeMillis=1000; serial.feed(sentence.substr(0,14)); gnss.poll(1000);
  assert(!gnss.snapshot(1000).locationValid);
  serial.feed(sentence.substr(14)); gnss.poll(1000);
  fix=gnss.snapshot(1000);
  assert(fix.locationValid && fix.utcValid && fix.speedValid);
  assert(std::strcmp(fix.utc,"2026-12-05T12:00:00.000Z")==0);
  assert(fix.latitude==0 && fix.longitude==0 && std::fabs(fix.speedKmh-1.852)<0.001);
  assert(!fix.altitudeValid && !fix.satellitesValid);
  feed(gnss,serial,"GNGGA,120000.000,0000.0000,N,00000.0000,E,1,08,1.0,12.5,M,0.0,M,,",1010);
  fix=gnss.snapshot(1010);
  assert(fix.altitudeValid && fix.altitudeM==12.5f && fix.satellites==8);
  feed(gnss,serial,"GNRMC,120001.000,V,,,,,,,051226,,,N",2000);
  fix=gnss.snapshot(2000);
  assert(!fix.locationValid && !fix.altitudeValid && !fix.speedValid);
  assert(fix.utcValid); // Time may still be known when position is unknown.
  // GL talker not natively recognized by pinned TinyGPSPlus 1.0.3.
  feed(gnss,serial,"GLRMC,120002.000,A,1000.0000,N,02000.0000,E,2.0,0,051226,,,A",3000);
  fix=gnss.snapshot(3000);
  assert(fix.locationValid && fix.latitude==10 && fix.longitude==20);
  feed(gnss,serial,"BDGGA,120002.000,1000.0000,N,02000.0000,E,1,09,1.0,,M,0.0,M,,",3010);
  fix=gnss.snapshot(3010);
  assert(!fix.altitudeValid && fix.satellites==9); // Empty altitude never reuses 12.5.
  feed(gnss,serial,"GNRMC,120003.000,A,1000.0000,N,02000.0000,E,,0,051226,,,A",4000);
  assert(!gnss.snapshot(4000).speedValid); // Empty speed never reuses old speed.
  auto bad=nmea("GNRMC,120004.000,A,2000.0000,N,03000.0000,E,4,0,051226,,,A");
  bad[bad.size()-4]='X'; serial.feed(bad); gnss.poll(5000);
  assert(gnss.snapshot(5000).latitude==10);
  fix=gnss.snapshot(7000,2500);
  assert(!fix.locationValid && fix.utcValid && !fix.altitudeValid && !fix.satellitesValid);
  assert(fix.utcSource==survey::UtcSource::Holdover);
  assert(std::strcmp(fix.utc,"2026-12-05T12:00:06.000Z")==0);
  feed(gnss,serial,"GNRMC,120005.000,A,1000.0000,N,02000.0000,E,2,0,321226,,,A",8000);
  assert(gnss.snapshot(8000).utcSource==survey::UtcSource::Holdover); // Invalid date cannot replace anchor.
  feed(gnss,serial,"GNGGA,120005.000,1000.0000,N,02000.0000,E,0,00,1.0,12.5,M,0.0,M,,",8010);
  assert(!gnss.snapshot(8010).locationValid);
  // New RMC does not make a stale GGA altitude/satellite count fresh.
  feed(gnss,serial,"GNRMC,120010.000,A,1000.0000,N,02000.0000,E,2,0,051226,,,A",13000);
  fix=gnss.snapshot(13000,2500);
  assert(fix.locationValid && fix.utcValid && !fix.altitudeValid && !fix.satellitesValid);
  // New GGA cannot make stale RMC coordinates/time current.
  feed(gnss,serial,"GNGGA,120015.000,1000.0000,N,02000.0000,E,1,08,1.0,12.5,M,0.0,M,,",18000);
  fix=gnss.snapshot(18000,2500);
  assert(!fix.locationValid && fix.utcValid && !fix.altitudeValid);
  assert(fix.utcSource==survey::UtcSource::Holdover);
  assert(fix.satellitesValid && fix.satellites==8);
  serial.feed("$"+std::string(3000,'x')); gnss.poll(9000);
  assert(serial.available()>0); // Poll workload is bounded.
}

void resetStorage() {
  fakeFiles.clear(); fakeDirectories.clear();
  fakeWriteFailure=fakeFlushFailure=fakeMountFailure=false;
}

void testLogger() {
  resetStorage();
  mobile::SessionLogger log;
  assert(log.beginSd());
  assert(fakePins[5]==HIGH && SPI.sck==40 && SPI.miso==39 && SPI.mosi==14 && SPI.cs==12);
  mobile::SessionInfo info;
  info.sessionId=0x1234; info.radioSettingsVerified=true;
  info.firmwareRevision="test\"build";
  assert(log.beginSession(info,1000));
  const std::string directory=log.directory();
  assert(log.recording() && directory=="/survey/00001234-000");
  assert(!log.beginSession(info,1001)); // Never replace an active stream.
  auto& meta=fakeFiles[directory+"/session.json"]->data;
  assert(meta.find("test\\u0022build")!=std::string::npos);
  assert(meta.find("\"live_radio_configuration_verified\": false")!=std::string::npos);
  survey::Sample sample;
  sample.sessionId=info.sessionId; sample.nodeId=2; sample.peerId=1;
  sample.seq=10; sample.startedMs=1000; sample.completedMs=9000;
  sample.result=survey::Result::Timeout; sample.txSubmitted=true;
  assert(log.logSample(sample));
  auto fields=csvFields(lastRow(fakeFiles[directory+"/survey.csv"]->data));
  assert(fields.size()==31 && fields[0].empty());
  for(size_t i=5;i<=9;++i) assert(fields[i].empty());
  assert(fields[10]=="0" && fields[11].empty());
  assert(fields[12].empty() && fields[13].empty() && fields[14].empty());
  assert(fields[15]=="TIMEOUT" && fields[18]=="1");
  sample.fix.locationValid=true; sample.fix.latitude=sample.fix.longitude=0;
  sample.fix.utcValid=true; std::strcpy(sample.fix.utc,"2026-12-05T12:00:00.000Z");
  sample.fix.ageMs=0; sample.fix.utcSource=survey::UtcSource::Holdover; sample.fix.utcSyncAgeMs=5000;
  sample.result=survey::Result::Success;
  sample.uplinkRssiValid=true; sample.uplinkRssiDbm=-86;
  sample.downlinkRssiValid=false; sample.rttValid=true; sample.rttMs=1200;
  sample.fixedStatusValid=true; sample.fixedBootId=123; sample.fixedUptimeS=77; sample.fixedKeepAlive=true;
  assert(log.logSample(sample, 3820, 70));
  fields=csvFields(lastRow(fakeFiles[directory+"/survey.csv"]->data));
  assert(fields[5]=="0.0000000" && fields[6]=="0.0000000");
  assert(fields[12]=="-86" && fields[13].empty() && fields[14]=="1200");
  assert(fields[23]=="holdover" && fields[24]=="5000");
  assert(fields[25]=="3820" && fields[26]=="70" && fields[27]=="123" && fields[28]=="77" && fields[29]=="1" && fields[30].empty());
  assert(log.logTrack(sample.fix,9500));
  assert(csvFields(lastRow(fakeFiles[directory+"/track.csv"]->data)).size()==16);
  assert(log.logEvent("marker",9500,sample.fix,"hill, \"test\""));
  fields=csvFields(lastRow(fakeFiles[directory+"/events.csv"]->data));
  assert(fields.size()==10 && fields[7]=="hill, \"test\"");
  const int flushes=fakeFiles[directory+"/survey.csv"]->flushes;
  assert(log.flush(1500) && fakeFiles[directory+"/survey.csv"]->flushes==flushes);
  assert(log.flush(2000) && fakeFiles[directory+"/survey.csv"]->flushes==flushes+1);
  assert(log.close(9600,true) && !log.recording());
  assert(fakeFiles[directory+"/completion.json"]->data.find("complete")!=std::string::npos);
  assert(log.beginSession(info,10000));
  assert(std::string(log.directory())=="/survey/00001234-001");
  fakeWriteFailure=true;
  assert(!log.logSample(sample));
  assert(!log.recording() && !log.healthy() && !log.sdReady());
  assert(std::strcmp(log.error(),"SD write failed")==0);
  assert(!fakeFiles.count("/survey/00001234-001/completion.json"));
  assert(Serial.output.find("AFP storage error")!=std::string::npos);
  fakeWriteFailure=false;
  assert(log.beginSession(info,11000));
  fakeFlushFailure=true;
  assert(!log.flush(12000)); assert(!log.recording());
  fakeFlushFailure=false; fakeMountFailure=true;
  assert(!log.beginSd() && !log.sdReady());
}

class TestRadio : public Radio {
 public:
  RadioSendResult trySend(const uint8_t*,size_t,uint16_t,uint64_t) override {
    return RadioSendResult::Accepted;
  }
  size_t maxFrameBytes() const override { return 29; }
};
class TestListener : public survey::SurveyListener {
 public:
  void onSample(const survey::Sample&) override {}
};

void releaseKeys(mobile::CardputerUi& ui,uint64_t now) {
  M5Cardputer.Keyboard.keys=Keyboard_Class::KeysState();
  ui.poll(now,true,false);
}

void testUi() {
  mobile::CardputerUi ui; ui.begin();
  assert(ui.graphView() && ui.backlightEnabled() && ui.soundEnabled());
  M5Cardputer.Keyboard.keys.tab=true; ui.poll(1,false,false);
  assert(!ui.graphView()); ui.poll(2,false,false); assert(!ui.graphView());
  releaseKeys(ui,3);
  M5Cardputer.Keyboard.keys.enter=true;
  assert(ui.poll(4,false,false).start);
  assert(!ui.poll(5,false,false).start); // A held Enter cannot start twice.
  releaseKeys(ui,6);
  M5Cardputer.Keyboard.keys.enter=true; assert(!ui.poll(7,true,false).stop);
  releaseKeys(ui,8);
  M5Cardputer.Keyboard.keys.enter=true; assert(ui.poll(9,true,false).stop);
  releaseKeys(ui,10);
  M5Cardputer.Keyboard.keys.space=true; ui.poll(11,true,false);
  assert(!ui.backlightEnabled() && M5Cardputer.Display.brightness==0);
  releaseKeys(ui,12);
  M5Cardputer.Keyboard.keys.space=true; ui.poll(13,true,false);
  assert(ui.backlightEnabled());
  releaseKeys(ui,14);
  M5Cardputer.Keyboard.keys.word={'m'}; assert(ui.poll(15,true,false).marker);
  assert(!ui.poll(16,true,false).marker);
  releaseKeys(ui,17);
  M5Cardputer.Speaker.tones.clear();
  ui.notifyLinkChange(survey::LinkState::Unknown,survey::LinkState::Up,20);
  assert(M5Cardputer.Speaker.tones.empty());
  ui.notifyLinkChange(survey::LinkState::Up,survey::LinkState::Down,21);
  assert(M5Cardputer.Speaker.tones.size()==1 && M5Cardputer.Speaker.tones[0]==1000);
  ui.poll(120,true,false); assert(M5Cardputer.Speaker.tones.size()==1);
  ui.poll(121,true,false); assert(M5Cardputer.Speaker.tones.size()==2);
  M5Cardputer.Keyboard.keys.word={'s'}; ui.poll(122,true,false); assert(!ui.soundEnabled());
  ui.notifyMarker(123); assert(M5Cardputer.Speaker.tones.size()==2);
  releaseKeys(ui,124);
  TestRadio radio; NodeConfig nodeConfig; nodeConfig.address=2;
  Node node(radio,nodeConfig); survey::SurveyConfig config; TestListener listener;
  survey::SurveyEngine engine(node,config,listener);
  mobile::UiState state; state.sdReady=state.radioReady=true;
  survey::GnssFix fix;
  ui.render(engine,fix,state,200,true);
  size_t unknownLarge=0;
  for(const auto& draw:fakeDraws) if(draw.size>=2 && draw.text=="--") ++unknownLarge;
  assert(unknownLarge==4); // Both RSSIs, success, RTT unknown until measured.
  state.sdReady=false; state.message="SD write failed";
  ui.render(engine,fix,state,400,true);
  bool errorVisible=false;
  for(const auto& draw:fakeDraws) if(draw.text=="SD write failed") errorVisible=true;
  assert(errorVisible);
  // Font 0 is 6x8 at size 1: every displayed glyph fits the native panel.
  for(const auto& draw:fakeDraws) {
    assert(draw.x>=0 && draw.y>=0);
    assert(draw.x+static_cast<int>(draw.text.size())*6*draw.size<=240);
    assert(draw.y+8*draw.size<=135);
  }
  M5Cardputer.Keyboard.keys.tab=true; ui.poll(500,false,false);
  ui.render(engine,fix,state,500,true);
  assert(ui.graphView());
  for(const auto& draw:fakeDraws) {
    assert(draw.x>=0 && draw.y>=0);
    assert(draw.x+static_cast<int>(draw.text.size())*6*draw.size<=240);
    assert(draw.y+8*draw.size<=135);
  }
}

int main() {
  testGnss(); testLogger(); testUi();
  std::cout<<"Mobile service tests passed (real TinyGPSPlus, mocked board IO).\n";
}
