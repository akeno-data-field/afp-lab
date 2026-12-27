#include "../examples/CardputerMobileMessaging/GnssPosition.h"
#include <cassert>
#include <iostream>
#include <string>
using namespace mobile_gnss;
using namespace afp::mobilemsg;

static std::string sentence(const std::string& b) {
  unsigned sum=0;for(char c:b)sum^=uint8_t(c);
  char tail[8];snprintf(tail,sizeof(tail),"*%02X\r\n",sum);
  return "$"+b+tail;
}
static void feed(GnssPositionProvider& g,const std::string& s,uint64_t t) {
  for(char c:s)g.feed(c,t);
}
static void nmea(GnssPositionProvider& g,const std::string& b,uint64_t t) {feed(g,sentence(b),t);}
int main() {
  uint32_t t=0;
  assert(utcEpoch("010100",0,t)&&t==946684800);
  assert(utcEpoch("290224",86399,t)&&t==1709251199);
  assert(!utcEpoch("290223",0,t)&&!utcEpoch("311226",86400,t));
  unsigned y,m,d;
  assert(utcDate(1709251199,y,m,d)&&y==2024&&m==2&&d==29);
  assert(utcDate(1709251200,y,m,d)&&y==2024&&m==3&&d==1);
  assert(!utcDate(0,y,m,d)&&!utcDate(UINT32_MAX,y,m,d));
  assert(!timeOfDay("246000",t)&&!timeOfDay("120000.",t)&&!timeOfDay("120000.4x",t));
  GnssPositionProvider g;
  assert(!g.sample(0).valid&&!g.sample(0).simulated&&g.received()==0);
  const auto rmc=sentence("GNRMC,235959.00,A,3500.0000,S,13800.0000,W,0,0,290224,,,A");
  feed(g,rmc.substr(0,14),100);
  assert(!g.sample(100).valid);
  feed(g,rmc.substr(14),100);
  auto p=g.sample(100);
  assert(p.valid&&!p.simulated&&p.timestampValid&&p.timestampSec==1709251199);
  assert(p.latE7==-350000000&&p.lonE7==-1380000000&&!p.altitudeValid);
  nmea(g,"GNGGA,235959.00,3500.0000,S,13800.0000,W,1,09,1.0,12.5,M,0,M,,",120);
  unsigned sats=0;assert(g.satellites(120,sats)&&sats==9&&!g.satellites(3121,sats));
  assert(g.sample(120).altitudeValid&&g.sample(120).altitudeM==13);
  char stamp[32];timeLabel(p,stamp,sizeof(stamp));assert(std::string(stamp)=="23:59:59Z");
  dateLabel(p,stamp,sizeof(stamp));assert(std::string(stamp)=="2024-02-29");
  // GGA before next RMC, across midnight, same epoch only.
  nmea(g,"BDGGA,000000.00,3500.0000,S,13800.0000,W,1,09,1.0,-5.6,M,0,M,,",1100);
  nmea(g,"GLRMC,000000.00,A,3500.0000,S,13800.0000,W,0,0,010324,,,A",1110);
  p=g.sample(1110);assert(p.timestampSec==1709251200&&p.altitudeValid&&p.altitudeM==-6);
  nmea(g,"GPRMC,000001.00,A,3500.0000,S,13800.0000,W,0,0,010324,,,A",2100);
  assert(!g.sample(2100).altitudeValid);
  nmea(g,"GNGGA,000001.00,3500.0200,S,13800.0000,W,1,09,1.0,99,M,0,M,,",2110);
  assert(!g.sample(2110).altitudeValid); // different point
  auto bad=sentence("GNRMC,000002.00,A,3500.0000,N,13800.0000,E,0,0,010324,,,A");
  bad[bad.size()-4]='X';feed(g,bad,3100);
  nmea(g,"GNRMC,000002.00,A,3560.0000,N,13800.0000,E,0,0,010324,,,A",3200);
  nmea(g,"GNRMC,000002.00,A,3500.0000,N,13800.0000,E,0,0,310224,,,A",3300);
  assert(g.sample(3300).latE7==-350000000&&g.sample(3300).timestampSec==1709251201);
  // Repeated timestamp never renews age. Silence keeps last fix as stale.
  nmea(g,"GPRMC,000001.00,A,3500.0000,S,13800.0000,W,0,0,010324,,,A",32000);
  assert(fixState(g.sample(32099))==FixState::Fresh);
  p=g.sample(32100);
  assert(fixState(p)==FixState::Stale&&p.ageSec==30);
  assert(g.sample(999999999).ageSec==65535);
  uint8_t bytes[kAppPayloadBytes];size_t len=0;Position decoded;
  assert(encodePosition(p,bytes,len)&&len==18&&decodePosition(bytes,len,decoded));
  assert(decoded.valid&&!decoded.simulated&&decoded.timestampSec==p.timestampSec&&decoded.ageSec==30);
  assert(!relativePosition(SimPositionProvider(101).sample(0),decoded).valid);
  assert(relativePosition(p,decoded).valid);
  nmea(g,"GNRMC,000032.00,V,,,,,,,010324,,,N",33100);
  p=g.sample(33100);assert(!p.valid&&!p.simulated&&!p.timestampValid&&!p.altitudeValid&&p.latE7==0);
  assert(encodePosition(p,bytes,len)&&decodePosition(bytes,len,decoded)&&!decoded.valid&&!decoded.simulated);
  nmea(g,"GNRMC,000033.00,A,3500.0000,N,13800.0000,E,0,0,010324,,,A",34100);
  assert(g.sample(34100).valid);
  nmea(g,"GNGGA,000033.00,,,,,0,00,9.9,,M,,M,,",34110);
  assert(!g.sample(34110).valid);
  // Oversized/noisy and truncated sentences don't produce a fix.
  feed(g,"$"+std::string(300,'x')+"\n",35000);
  g.resetInput();feed(g,"GNRMC,000034.00,A,3500.0000,N,13800.0000,E,0,0,010324,,,A\n",36000);
  assert(!g.sample(36000).valid);
  nmea(g,"GNRMC,000035.00,A,3500.0000,N,13800.0000,E,0,0,010324,,,A",36100);
  assert(g.sample(36100).valid&&g.sample(36100).latE7==350000000);
  std::cout<<"PASS real GNSS RMC/GGA, CRC, bounds, UTC rollover/leap day, matching altitude, lost/frozen/stale fix, real wire and mixed-source gate\n";
}
