#include "../libraries/AFPRadioEspNow/src/SurveyRadioMode.h"
#include <cassert>
#include <cstring>
int main(){
  using namespace afp::multi;
  Cycle c;c.start(3);for(unsigned cycle=1;cycle<=10;++cycle)for(unsigned mode=0;mode<3;++mode){assert(c.id()==cycle&&c.current()==mode);c.advance();}
  for(unsigned mode=0;mode<3;++mode){c.start(mode);assert(c.current()==mode&&c.id()==1);for(unsigned i=0;i<3;++i)assert(c.includes(i)==(i==mode));c.advance();assert(c.current()==mode&&c.id()==2);}
  c.start(3,6);assert(!c.includes(0)&&c.includes(1)&&c.includes(2));assert(c.current()==1);c.advance();assert(c.current()==2);c.advance();assert(c.current()==1&&c.id()==2);
  c.start(3);c.change(1);assert(c.current()==1&&c.id()==1);c.advance();c.change(3);assert(c.current()==0&&c.id()==2);c.advance();c.change(2);assert(c.current()==2&&c.id()==3);c.change(1);assert(c.id()==3&&c.current()==1);c.advance();assert(c.id()==4);
  c.start(4);assert(c.current()==3);c.advance();assert(c.current()==3);
  uint8_t b[3];Mode m=Mode::LoRa;assert(!header(b,Mode::LoRa));assert(header(b,Mode::Normal));assert(parseHeader(b,3,m)&&m==Mode::Normal);assert(header(b,Mode::LR));assert(parseHeader(b,3,m)&&m==Mode::LR);assert(!parseHeader(b,2,m));b[1]=2;assert(!parseHeader(b,3,m));b[1]=1;b[2]=0;assert(!parseHeader(b,3,m));
}
