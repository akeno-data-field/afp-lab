#include "UtcClock.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>
using afp::mobile::UtcClock;
int main() {
  UtcClock c; char out[25]; uint32_t age;
  assert(!c.read(0,out,sizeof(out),age));
  assert(!c.sync("2026-02-29T12:00:00.000Z",0));
  assert(c.sync("2028-02-29T23:59:59.500Z",1000));
  assert(c.read(1750,out,sizeof(out),age) && age==750 && !strcmp(out,"2028-03-01T00:00:00.250Z"));
  assert(!c.sync("2028-02-29T23:59:59.500Z",1800));
  assert(!c.sync("2029-02-28T00:00:00.000Z",1900));
  assert(c.sync("2028-03-01T00:00:00.500Z",2000));
  assert(c.read(7000,out,sizeof(out),age) && age==5000 && !strcmp(out,"2028-03-01T00:00:05.500Z"));
  assert(!c.read(86402001ULL,out,sizeof(out),age));
  UtcClock corrected; assert(corrected.sync("2080-01-01T00:00:00.000Z",0));
  assert(corrected.sync("2026-12-05T12:00:00.000Z",1000,true));
  assert(corrected.read(2000,out,sizeof(out),age) && !strcmp(out,"2026-12-05T12:00:01.000Z"));
  UtcClock d; assert(d.sync("2026-12-31T23:59:59.999Z",0));
  assert(d.read(1,out,sizeof(out),age) && !strcmp(out,"2027-01-01T00:00:00.000Z"));
  puts("UTC anchor/holdover: invalid dates, missing anchor, leap year, rollover, stale repeated time, jump rejection, expiry passed");
}
