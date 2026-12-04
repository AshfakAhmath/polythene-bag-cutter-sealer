#ifndef BENCH_LOCAL_PANEL_H
#define BENCH_LOCAL_PANEL_H
#include <Wire.h>
#include <hd44780.h>
#include <hd44780ioClass/hd44780_I2Cexp.h>
#include <stdio.h>
#include "PanelSettings.h"

// The motor state machine stays in MachineCore.h. This class only supplies
// settings/actions and renders a bounded, fixed-size 16x2 character display.
class LocalPanel {
  struct Button {
    uint8_t pin=0;bool raw=false,down=false,locked=false,repeating=false;
    uint32_t changed=0,lastRepeat=0;
    void begin(uint8_t p,uint32_t now){pin=p;pinMode(p,INPUT_PULLUP);raw=down=digitalRead(p)==LOW;locked=down;changed=now;}
    bool poll(uint32_t now) {
      bool value=digitalRead(pin)==LOW;
      if(value!=raw){raw=value;changed=now;}
      if(uint32_t(now-changed)<30 || down==raw)return false;
      down=raw;if(!down){locked=repeating=false;return false;}
      if(locked)return false;
      locked=repeating=true;lastRepeat=now;return true;
    }
    bool repeat(uint32_t now){
      if(repeating && down && raw && uint32_t(now-changed)>=600 && uint32_t(now-lastRepeat)>=100){lastRepeat=now;return true;}
      return false;
    }
    uint32_t held(uint32_t now)const{return uint32_t(now-changed);}
  } buttons[5]; // Stop D4 is sampled immediately by the sketch, not debounced.
  hd44780_I2Cexp lcd;
  static const uint8_t COLS=16,ROWS=2,CELLS=COLS*ROWS;
  char wanted[CELLS];
  uint8_t scan=0,remaining=0,address=0;
  uint32_t lastRender=0,lastProbe=0,noticeUntil=0;
  const __FlashStringHelper* notice=nullptr;
  bool dirty=false;
  bool confirmDefaults=false;
  uint32_t confirmAt=0;

  void say(const __FlashStringHelper* message,uint32_t now){notice=message;noticeUntil=now+1600;}
  bool finishEdit(uint32_t now) {
    if(dirty && !PanelSettings::saveActive(settings)){say(F("Check/save value"),now);return false;}
    dirty=false;editing=false;return true;
  }
  void text(uint8_t row,const char* value){uint8_t i=0;while(i<COLS && value[i]){wanted[row*COLS+i]=value[i];++i;}}
  void text(uint8_t row,const __FlashStringHelper* value){
    const char* p=reinterpret_cast<const char*>(value);
    for(uint8_t i=0;i<COLS;i++){char c=pgm_read_byte(p+i);if(!c)break;wanted[row*COLS+i]=c;}
  }
  void label(uint8_t row) {
    switch(item){
      case 0:text(row,F("Pasting hold"));break;
      case 1:text(row,F("Upper settle"));break;
      case 2:text(row,F("Feed run time"));break;
      case 3:text(row,F("Target bags"));break;
      case 4:text(row,F("Feed speed"));break;
      case 5:text(row,F("Crank speed"));break;
      case 6:text(row,F("Switch ignore"));break;
      case 7:text(row,F("Switch timeout"));break;
      case 8:text(row,F("Feed enable"));break;
      case 9:text(row,F("Save settings"));break;
      case 10:text(row,F("Load saved"));break;
      case 11:text(row,F("Reset count"));break;
      case 12:text(row,F("Control source"));break;
      default:text(row,F("Factory defaults"));break;
    }
  }
  uint32_t value()const {
    switch(item){case 0:return settings.hold;case 1:return settings.delay;case 2:return settings.feed;
      case 3:return settings.target;case 4:return settings.feedSpeed;case 5:return settings.crankSpeed;
      case 6:return settings.switchGuard;case 7:return settings.timeout;default:return settings.feedEnabled;}
  }
  void adjust(int8_t direction,uint32_t held) {
    int32_t v=value();uint16_t step=(item<=2 || item==6)?100:(item==7?1000:1);
    if(item==3 && held>=2000)step=held>=4000?100:10;
    if(item<=2 && held>=2000)step=1000;
    int32_t lo=(item==1||item==6||item==8)?0:((item<=2)?100:(item==7?1000:1));
    int32_t hi=item<=2?30000:(item==3?10000:(item<=5?100:(item==6?1000:(item==7?120000:1))));
    v+=direction*int32_t(step);if(v<lo)v=lo;if(v>hi)v=hi;
    switch(item){case 0:settings.hold=v;break;case 1:settings.delay=v;break;case 2:settings.feed=v;break;
      case 3:settings.target=v;break;case 4:settings.feedSpeed=v;break;case 5:settings.crankSpeed=v;break;
      case 6:settings.switchGuard=v;break;case 7:settings.timeout=v;break;case 8:settings.feedEnabled=v;break;}
    dirty=true;
  }
  template<class Machine> void render(Machine& m,uint32_t now) {
    memset(wanted,' ',sizeof(wanted));char b[17];
    if(menu && !m.busy()) {
      label(0);if(item<9)wanted[COLS-1]=editing?'*':(dirty?'!':' ');
      uint32_t v=value();
      if(item<=2 || item==6 || item==7){snprintf_P(b,sizeof(b),PSTR("%lu.%01lus"),(unsigned long)(v/1000),(unsigned long)((v%1000)/100));text(1,b);}
      else if(item==3){snprintf_P(b,sizeof(b),PSTR("%u"),settings.target);text(1,b);}
      else if(item<=5){snprintf_P(b,sizeof(b),PSTR("%lu%%"),(unsigned long)v);text(1,b);}
      else if(item==8)text(1,settings.feedEnabled?F("ON"):F("OFF"));
      else if(item==9)text(1,F("OK save to Uno"));
      else if(item==10)text(1,F("OK load from Uno"));
      else if(item==11)text(1,F("OK count/fault=0"));
      else if(item==12)text(1,local?F("PANEL OK -> USB"):F("USB OK -> PANEL"));
      else text(1,confirmDefaults?F("OK again reset"):F("OK then OK reset"));
      if(item<9){
        const char* p=reinterpret_cast<const char*>(editing?F("+/- OK"):F("OK edit"));
        for(uint8_t i=0;i<7;i++){char c=pgm_read_byte(p+i);if(!c)break;wanted[COLS+9+i]=c;}
      }
    } else {
      snprintf_P(b,sizeof(b),PSTR("%s %s"),local?"HELD":"HUSB",m.stateName());text(0,b);
      snprintf_P(b,sizeof(b),PSTR("Bags %u/%u"),m.completed,m.config.target);text(1,b);
      if(strlen(b)<COLS-2){wanted[CELLS-2]=m.lower?'L':'-';wanted[CELLS-1]=m.upper?'U':'-';}
      if(m.state==bench::ERROR){
        memset(wanted,' ',sizeof(wanted));
        if(m.sequenceReason){
          text(0,m.sequenceReason==1?F("LOWER ON UP"):(m.sequenceReason==2?F("UPPER ON DOWN"):F("UPPER IN HOLD")));
          uint8_t v=m.sequenceInputs;
          snprintf_P(b,sizeof(b),PSTR("U%u L%u raw U%uL%u"),unsigned(v&1),unsigned((v>>1)&1),unsigned((v>>2)&1),unsigned((v>>3)&1));text(1,b);
        }else {text(0,F("FAULT - RESET"));text(1,m.error);}
      }
      else if(m.state==bench::HOLD){uint32_t left=m.config.hold-m.elapsed;
        memset(wanted,' ',COLS);snprintf_P(b,sizeof(b),PSTR("%c HOLD %lu.%lus"),local?'P':'U',(unsigned long)(left/1000),(unsigned long)((left%1000)/100));text(0,b);}
      else if(m.state==bench::OPEN){memset(wanted,' ',COLS);text(0,F("TOP SETTLE"));}
      else if(m.state==bench::FEED){
        memset(wanted,' ',COLS);snprintf_P(b,sizeof(b),PSTR("FEED %lu.%lus"),(unsigned long)(m.feedElapsed/1000),(unsigned long)((m.feedElapsed%1000)/100));text(0,b);}
      else if(m.state==bench::RUN){memset(wanted,' ',COLS);text(0,F("CRANK DOWN"));}
      else if(m.state==bench::RAISE){memset(wanted,' ',COLS);text(0,F("CRANK UP"));}
      else if(m.state==bench::SEEK){memset(wanted,' ',COLS);text(0,F("FIND UPPER"));}
      else if(m.state==bench::PAUSED){memset(wanted,' ',COLS);text(0,local?F("PAUSED OK resume"):F("PAUSED PC resume"));}
    }
    if(notice && m.state!=bench::ERROR && int32_t(noticeUntil-now)>0){memset(wanted+COLS,' ',COLS);text(1,notice);}
    else notice=nullptr;
  }
 public:
  bench::Settings settings;
  bool local=false,healthy=false,menu=false,editing=false;
  uint8_t item=0;
  void begin(uint32_t now) {
    for(uint8_t i=0;i<4;i++)buttons[i].begin(A0+i,now);
    buttons[4].begin(3,now);
    // RESET/USB reconnect/power-on keep confirmed values, never resume motion.
    // First upgrade falls back to the old manual preset, then agreed defaults.
    if(!PanelSettings::loadActive(settings))PanelSettings::load(settings);
    if(!PanelSettings::upgradeLowerGuard(settings))say(F("Guard save fail"),now);
    memset(wanted,' ',sizeof(wanted));
    Wire.begin();Wire.setWireTimeout(2500,true);
    // No LCD fitted preserves USB dashboard operation; a detected but faulty
    // LCD never silently falls back to another control source.
    for(uint8_t a=0x20;a<=0x3f;a++) {
      if(a==0x28)a=0x38;
      Wire.beginTransmission(a);
      if(Wire.endTransmission()==0){address=a;break;}
    }
    local=address!=0;
    if(local){
      // Same conservative LCD instruction timing as the verified hardware test.
      lcd.setExecTimes(3000,100);
      healthy=lcd.begin(COLS,ROWS)==0;address=lcd.getProp(hd44780_I2Cexp::Prop_addr);
    }
    Wire.setWireTimeout(2500,true);Wire.clearWireTimeoutFlag();
  }
  // Called after STOP input and machine timing, before any LCD transaction.
  template<class Machine> bool poll(Machine& m,bool lower,bool upper,bool stopDown,uint32_t now) {
    bool press[5];for(uint8_t i=0;i<5;i++)press[i]=buttons[i].poll(now);
    if(menu && editing){for(uint8_t i=0;i<2;i++)press[i]=buttons[i].repeat(now)||press[i];}
    if(confirmDefaults && uint32_t(now-confirmAt)>=5000)confirmDefaults=false;
    if(stopDown){if(editing && dirty)finishEdit(now);menu=editing=false;confirmDefaults=false;return false;}
    if(!healthy)return false;
    if(m.busy()) {
      menu=editing=false;
      if(local && press[2]){if(m.state==bench::PAUSED)m.resume();else m.pause();}
      return false;
    }
    if(press[4] && local && !menu && m.state!=bench::ERROR) {
      if(m.configure(settings))m.start(lower,upper);
      else say(F("Invalid timing"),now);
      return false;
    }
    if(press[3]){if(editing && !finishEdit(now))return false;menu=false;confirmDefaults=false;}
    if(press[0] || press[1]) {
      int8_t d=press[0]?1:-1;
      confirmDefaults=false;
      if(menu){if(editing)adjust(d,buttons[press[0]?0:1].held(now));else item=uint8_t((item+(d>0?13:1))%14);}
    }
    if(press[2]) {
      if(!menu){menu=true;editing=false;}
      else if(item<9){
        if(!local)say(F("Select PANEL"),now);
        else if(editing)finishEdit(now);
        else editing=true;
      }
      else if(item==9){
        if(local && m.state!=bench::ERROR && PanelSettings::save(settings)){
          dirty=false;say(F("Settings saved"),now);
        }else say(F("Check settings"),now);
      }else if(item==10){
        if(!local)say(F("Select PANEL"),now);
        else if(m.state==bench::ERROR)say(F("Reset fault first"),now);
        else {
          bench::Settings saved;
          if(PanelSettings::load(saved) && PanelSettings::saveActive(saved) && m.configure(saved)){
            settings=saved;dirty=false;say(F("Settings loaded"),now);
          }else say(F("No saved preset"),now);
        }
      }else if(item==11){m.reset();if(local)m.configure(settings);say(F("Reset: IDLE"),now);}
      else if(item==12){local=!local;m.reset();if(local)m.configure(settings);menu=editing=false;say(local?F("PANEL control"):F("USB control"),now);return true;}
      else if(!local)say(F("Select PANEL"),now);
      else if(m.state==bench::ERROR)say(F("Reset fault first"),now);
      else if(!confirmDefaults){confirmDefaults=true;confirmAt=now;}
      else {
        bench::Settings factory=PanelSettings::defaults();confirmDefaults=false;
        if(PanelSettings::saveActive(factory)){
          settings=factory;dirty=false;m.reset();m.configure(settings);
          menu=editing=false;say(F("Defaults: IDLE"),now);
        }else say(F("Save failed"),now);
      }
    }
    if(local && !editing && m.state!=bench::ERROR && m.completed<=settings.target)m.configure(settings);
    return false;
  }
  // A single character per loop bounds I2C work; timeout protects the motor
  // loop from a disconnected/stuck bus. Reinitialization requires a reboot.
  template<class Machine> void service(Machine& m,uint32_t now) {
    if(!healthy)return;
    if(uint32_t(now-lastRender)>=200 && !remaining){lastRender=now;render(m,now);scan=0;remaining=CELLS;}
    bool ok=true;
    if(uint32_t(now-lastProbe)>=500){lastProbe=now;Wire.beginTransmission(address);ok=Wire.endTransmission()==0;}
    if(ok && remaining){
      if(scan%COLS==0)ok=lcd.setCursor(0,scan/COLS)>=0;
      if(ok)ok=lcd.write(uint8_t(wanted[scan]))==1;
      if(ok){++scan;--remaining;}
    }
    if(Wire.getWireTimeoutFlag()){Wire.clearWireTimeoutFlag();ok=false;}
    if(!ok){healthy=false;if(local)m.fault("LCD_LINK");}
  }
};
#endif
