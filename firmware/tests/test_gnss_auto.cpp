#include "../libraries/AFPRadioEspNow/src/GnssAuto.h"
#include <cassert>
#include <stdint.h>
int main(){
  using afp::multi::GnssAuto;
  GnssAuto g;g.begin(0,100,0);assert(g.baud()==115200&&!g.present(100));
  assert(!g.update(5099,0));assert(g.update(5100,0)&&g.baud()==9600);
  assert(!g.update(5200,1)&&g.present(5200));
  // NMEA without a fix is enough; repeating counter is not evidence.
  assert(!g.update(9000,2)&&g.present(9000));assert(!g.update(13999,2));
  assert(g.update(14000,2)&&g.baud()==115200&&!g.present(14000));
  assert(g.update(19000,2)&&g.baud()==9600);assert(!g.present(19000));
  // Manual mode never rotates. Freshness expires independently.
  g.begin(9600,20000,7);assert(!g.update(26000,7)&&g.baud()==9600&&!g.present(26000));
  assert(!g.update(27000,8)&&g.present(27000));assert(!g.update(32000,8)&&!g.present(32000));
  g.begin(0,0,UINT32_MAX);assert(!g.update(1,0)&&g.present(1));
}
