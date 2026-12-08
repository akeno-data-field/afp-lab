#include "../libraries/AFPBoard/src/E220PowerPolicy.h"
#include <cassert>
int main(){using namespace afp::board;uint8_t n=0;
  assert(jpPower13(0x12,0x20,n)&&n==0x21);
  assert(jpPower13(0x15,0x21,n)&&n==0x21);
  assert(jpPower13(0x15,0xe2,n)&&n==0xe1);
  assert(!jpPower13(0x15,0x24,n));assert(!jpPower13(0x99,0x20,n));assert(!jpPower13(0,0x20,n));
  assert(jpPowerDbm(0x12,0x20)==-1);assert(jpPowerDbm(0x15,0x21)==13);assert(jpPowerDbm(0x15,0x22)==7);assert(jpPowerDbm(0x15,0x23)==0);assert(jpPowerDbm(0,0x21)==-1);
}
