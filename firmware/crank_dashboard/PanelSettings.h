#ifndef BENCH_PANEL_SETTINGS_H
#define BENCH_PANEL_SETTINGS_H
#include <EEPROM.h>
#include "MachineCore.h"

// Two records per bank: manual preset at 0/64, last confirmed panel values at
// 128/192. Invalidate destination, write data + CRC, commit last. Interrupted
// writes preserve the other valid record. Never written during motor motion.
class PanelSettings {
  static const uint8_t SIZE=31, COMMIT=0xa5;
  static uint16_t crc(const uint8_t* p,uint8_t n) {
    uint16_t c=0xffff;
    while(n--){c^=uint16_t(*p++)<<8;for(uint8_t b=0;b<8;b++)c=(c&0x8000)?uint16_t((c<<1)^0x1021):uint16_t(c<<1);}
    return c;
  }
  static uint32_t get(const uint8_t* p,uint8_t n) {
    uint32_t v=0;while(n)v=(v<<8)|p[--n];return v;
  }
  static void put(uint8_t* p,uint32_t v,uint8_t n){while(n--){*p++=uint8_t(v);v>>=8;}}
  static bool read(uint8_t slot,bench::Settings& s,uint32_t& seq) {
    uint8_t b[SIZE];for(uint8_t i=0;i<SIZE;i++)b[i]=EEPROM.read(slot*64+i);
    if(b[0]!=COMMIT || b[1]!=1 || get(b+29,2)!=crc(b+1,28) || b[24]>1)return false;
    s=defaults();seq=get(b+2,4);s.hold=get(b+6,4);s.delay=get(b+10,4);
    s.feed=get(b+14,4);s.timeout=get(b+18,4);s.target=get(b+22,2);
    s.feedEnabled=b[24];s.feedSpeed=b[25];s.crankSpeed=b[26];s.switchGuard=get(b+27,2);
    return s.valid() && s.delay<=30000 && s.feed>=100 && s.feed<=30000;
  }
  static bool same(const bench::Settings& a,const bench::Settings& b) {
    return a.hold==b.hold && a.delay==b.delay && a.feed==b.feed &&
      a.timeout==b.timeout && a.target==b.target && a.feedEnabled==b.feedEnabled &&
      a.feedSpeed==b.feedSpeed && a.crankSpeed==b.crankSpeed && a.switchGuard==b.switchGuard;
  }
  static bool loadBank(bench::Settings& s,uint8_t first) {
    bench::Settings a,b;uint32_t x=0,y=0;bool va=read(first,a,x),vb=read(first+1,b,y);
    s=va && (!vb || int32_t(x-y)>0)?a:(vb?b:defaults());return va||vb;
  }
  static bool saveBank(const bench::Settings& s,uint8_t first) {
    if(!s.valid() || s.delay>30000 || s.feed<100 || s.feed>30000)return false;
    bench::Settings a,b;uint32_t x=0,y=0;bool va=read(first,a,x),vb=read(first+1,b,y);
    bool newestA=va && (!vb || int32_t(x-y)>0);
    if((va||vb) && same(s,newestA?a:b))return true;
    uint8_t slot=first+(newestA?1:0);uint32_t seq=(newestA?x:(vb?y:0))+1;
    uint8_t data[SIZE]={0};data[1]=1;put(data+2,seq,4);put(data+6,s.hold,4);
    put(data+10,s.delay,4);put(data+14,s.feed,4);put(data+18,s.timeout,4);
    put(data+22,s.target,2);data[24]=s.feedEnabled;data[25]=s.feedSpeed;
    data[26]=s.crankSpeed;put(data+27,s.switchGuard,2);put(data+29,crc(data+1,28),2);
    EEPROM.update(slot*64,0);
    for(uint8_t i=1;i<SIZE;i++)EEPROM.update(slot*64+i,data[i]);
    EEPROM.update(slot*64,COMMIT);
    uint32_t verify=0;return read(slot,a,verify) && verify==seq;
  }
 public:
  static bench::Settings defaults() {
    bench::Settings s;s.hold=2000;s.delay=500;s.feed=1000;s.revolution=2400;
    s.timeout=30000;s.target=50;s.feedSpeed=100;s.crankSpeed=70;s.switchGuard=1000;
    // Final two-motor installation: match the operator's saved dashboard profile.
    // Boot/reset remain stopped; the feed setting takes effect only after START.
    s.feedEnabled=true;return s;
  }
  static bool load(bench::Settings& s) {
    return loadBank(s,0);
  }
  static bool save(const bench::Settings& s) {
    return saveBank(s,0);
  }
  static bool loadActive(bench::Settings& s){return loadBank(s,2);}
  static bool saveActive(const bench::Settings& s){return saveBank(s,2);}
  static bool upgradeLowerGuard(bench::Settings& s){
    // One-time requested setting update. 240..243 are outside all four
    // existing 31-byte records (0/64/128/192). Keep their format compatible
    // with production rollback. Commit the settings BEFORE the migration tag.
    const uint8_t tag[4]={'L','G','1','S'};
    bool done=true;
    for(uint8_t i=0;i<4;i++)if(EEPROM.read(240+i)!=tag[i])done=false;
    if(done)return true;
    s.switchGuard=1000;
    if(!saveActive(s))return false;
    for(uint8_t i=0;i<4;i++)EEPROM.update(240+i,tag[i]);
    return true;
  }
};
#endif
