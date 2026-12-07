#include "../examples/AtomEspNowSurvey/SurveyWire.h"
#include <cassert>
#include <cstring>
using namespace esp_survey;
int main() {
    uint8_t buf[kSize]; Frame probe{kProbe,kLR,0x12345678,2,0,kUnknownRssi},got{};
    encode(probe,buf); assert(buf[8]==0x78 && buf[11]==0x12);assert(decode(buf,kSize,got));
    assert(got.session==probe.session && got.seq==2 && got.mode==kLR && got.uplink==kUnknownRssi);
    assert(!decode(buf,kSize-1,got)); buf[6]=1;assert(!decode(buf,kSize,got));buf[6]=0;
    Frame reply{kReply,kLR,probe.session,probe.seq,123,-103};encode(reply,buf);
    assert(decode(buf,kSize,got));assert(got.uplink==-103);assert(matches(got,probe));
    got.session++;assert(!matches(got,probe));got.session--;got.mode=kNormal;assert(!matches(got,probe));
    reply.fixedBoot=0;encode(reply,buf);assert(!decode(buf,kSize,got));
    reply.fixedBoot=123;reply.uplink=10;encode(reply,buf);assert(!decode(buf,kSize,got));
    probe.seq=0;encode(probe,buf);assert(!decode(buf,kSize,got));
}
