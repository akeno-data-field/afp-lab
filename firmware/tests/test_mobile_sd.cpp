#include "../examples/CardputerMobileMessaging/SdMobileLog.h"
#include <cassert>
#include <iostream>
SPIClass SPI;FakeSD SD;
int main() {
  using namespace mobile_log;
  SdSink a;
  assert(a.begin(0x12345678,1));
  std::string dir=a.path();
  assert(dir=="/messaging/12345678-00");
  assert(SD.files[dir+"/session.json"].find("M01-006-Rev5")!=std::string::npos);
  assert(SD.files[dir+"/session.json"].find("\"power_dbm\":5,")!=std::string::npos);
  for(unsigned i=0;i<4;++i) assert(SD.files[dir+"/"+filename(Stream(i))]==header(Stream(i)));
  Queue q;assert(q.push(Stream::Events,"1,BOOT\n")&&q.drain(a,false));
  assert(SD.files[dir+"/events.csv"].find("1,BOOT\n")!=std::string::npos);
  SdSink b;assert(b.begin(0x12345678,1)&&std::string(b.path())=="/messaging/12345678-01");
  assert(SD.files[dir+"/events.csv"].find("1,BOOT\n")!=std::string::npos);
  assert(b.finish()&&!b.finish());
  assert(SD.files[std::string(b.path())+"/complete.json"]=="{\"clean_close\":true}\n");
  SD.fail=true;assert(q.push(Stream::Events,"2,FAULT\n")&&!q.drain(a,false)&&!q.healthy());
  SD.present=false;SdSink c;assert(!c.begin(0,0));
  std::cout<<"PASS mock SD session files, header/metadata, unique boot folders, missing card and write failures\n";
}
