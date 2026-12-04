#include <assert.h>
#include "../firmware/crank_dashboard/PanelSettings.h"
int main(){
  bench::Settings old=PanelSettings::defaults(),next=old,loaded;
  old.hold=2100;old.feedEnabled=true;next.hold=3300;next.target=100;
  assert(!PanelSettings::load(loaded));assert(loaded.feedEnabled);
  assert(PanelSettings::save(old));uint8_t snapshot[1024];memcpy(snapshot,EEPROM.bytes,1024);
  for(int cut=0;cut<40;cut++){
    memcpy(EEPROM.bytes,snapshot,1024);EEPROM.allowedWrites=cut;
    bool finished=false;
    try{finished=PanelSettings::save(next);}catch(const std::runtime_error&){}
    EEPROM.allowedWrites=-1;assert(PanelSettings::load(loaded));
    assert(loaded.hold==(finished?next.hold:old.hold));
  }
  memcpy(EEPROM.bytes,snapshot,1024);assert(PanelSettings::save(next));
  // Newest record in slot 1; corrupt it. The valid prior record remains.
  EEPROM.bytes[64+6]^=1;assert(PanelSettings::load(loaded));assert(loaded.hold==old.hold);
  old.feedSpeed=0;assert(!PanelSettings::save(old));
  // Last-confirmed settings have an independent CRC/dual-record bank.
  old.feedSpeed=80;old.hold=2500;next=old;next.hold=2600;
  assert(PanelSettings::saveActive(old));memcpy(snapshot,EEPROM.bytes,1024);
  for(int cut=0;cut<40;cut++){
    memcpy(EEPROM.bytes,snapshot,1024);EEPROM.allowedWrites=cut;
    bool finished=false;
    try{finished=PanelSettings::saveActive(next);}catch(const std::runtime_error&){}
    EEPROM.allowedWrites=-1;assert(PanelSettings::loadActive(loaded));
    assert(loaded.hold==(finished?next.hold:old.hold));
    // Auto-save must not replace the operator's explicit manual preset.
    bench::Settings preset;assert(PanelSettings::load(preset));assert(preset.hold==2100);
  }
  memcpy(EEPROM.bytes,snapshot,1024);assert(PanelSettings::saveActive(next));
  int writes=EEPROM.totalWrites;assert(PanelSettings::saveActive(next));
  assert(EEPROM.totalWrites==writes); // No EEPROM wear for unchanged values.
  EEPROM.bytes[192+6]^=1;assert(PanelSettings::loadActive(loaded));assert(loaded.hold==2500);
  next.target=0;assert(!PanelSettings::saveActive(next));
  return 0;
}
