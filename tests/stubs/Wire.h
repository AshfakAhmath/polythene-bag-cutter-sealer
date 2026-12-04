#ifndef BENCH_FAKE_WIRE_H
#define BENCH_FAKE_WIRE_H
#include <stdint.h>
static bool fakeLCDPresent=false;
struct FakeWire {
  uint8_t address=0;
  void begin(){}
  void setWireTimeout(uint32_t,bool){}
  void clearWireTimeoutFlag(){}
  bool getWireTimeoutFlag(){return false;}
  void beginTransmission(uint8_t a){address=a;}
  uint8_t endTransmission(){return fakeLCDPresent && address==0x27?0:2;}
};
static FakeWire Wire;
#endif
