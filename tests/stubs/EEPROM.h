#ifndef BENCH_FAKE_EEPROM_H
#define BENCH_FAKE_EEPROM_H
#include <stdint.h>
#include <string.h>
#include <stdexcept>
struct FakeEEPROM {
  uint8_t bytes[1024];int allowedWrites=-1,totalWrites=0;
  FakeEEPROM(){memset(bytes,0xff,sizeof(bytes));}
  uint8_t read(int a){return bytes[a];}
  void update(int a,uint8_t v){
    if(bytes[a]==v)return;
    if(allowedWrites==0)throw std::runtime_error("Power lost");
    if(allowedWrites>0)--allowedWrites;
    bytes[a]=v;++totalWrites;
  }
};
static FakeEEPROM EEPROM;
#endif
