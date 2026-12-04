#include <cassert>
#include <cstring>
#include "stubs/Arduino.h"
#include "../firmware/crank_dashboard/PanelSettings.h"

static void otherValues(const bench::Settings& s){
  assert(s.hold==2300 && s.delay==700 && s.feed==1400 && s.timeout==9000);
  assert(s.target==17 && s.feedSpeed==65 && s.crankSpeed==80 && s.feedEnabled);
}

int main(){
  bench::Settings old=PanelSettings::defaults();old.hold=2300;old.delay=700;
  old.feed=1400;old.timeout=9000;old.target=17;old.feedSpeed=65;
  old.crankSpeed=80;old.switchGuard=500;
  assert(PanelSettings::saveActive(old));
  FakeEEPROM baseline=EEPROM;
  // Interrupt at every write boundary, then reboot and retry. Existing CRC /
  // commit-last storage preserves the remaining chosen settings in all cases.
  for(int budget=0;budget<80;budget++){
    EEPROM=baseline;EEPROM.allowedWrites=budget;
    try{
      bench::Settings s;assert(PanelSettings::loadActive(s));
      PanelSettings::upgradeLowerGuard(s);
    }catch(const std::runtime_error&){}
    EEPROM.allowedWrites=-1;
    bench::Settings recovered;assert(PanelSettings::loadActive(recovered));otherValues(recovered);
    assert(PanelSettings::upgradeLowerGuard(recovered));
    assert(recovered.switchGuard==1000);otherValues(recovered);
    bench::Settings stored;assert(PanelSettings::loadActive(stored));
    assert(stored.switchGuard==1000);otherValues(stored);
    int writes=EEPROM.totalWrites;
    assert(PanelSettings::upgradeLowerGuard(stored));assert(EEPROM.totalWrites==writes);
    // The upgrade happens once. A deliberate later menu change is retained,
    // instead of being silently forced back to 1s at every reset.
    stored.switchGuard=900;assert(PanelSettings::saveActive(stored));
    assert(PanelSettings::loadActive(recovered));assert(PanelSettings::upgradeLowerGuard(recovered));
    assert(recovered.switchGuard==900);otherValues(recovered);
    // Manual preset bank is unchanged, and record version is still 1.
    assert(std::memcmp(EEPROM.bytes,baseline.bytes,128)==0);
  }
}
