// UPPER HOLD EXPERIMENT: continuous upper contact is required through settle/feed.
// Conflict ALARM replaced by immediate inhibition; persistent invalid signals stop.
// No feed while lower is active; clocks freeze while inhibited. STOP retained.
// TWO SWITCH CONTROL: crank PWM D5/D6, BOTH crank enables D7; upper D8.
// Feed D9-D12, lower D2. D8 is now INPUT, never a driver enable output.
// LCD A4/A5; buttons UP A0, DOWN A1, OK A2, BACK A3, START D3, STOP D4.
// Seventh momentary button: RESET header to GND (hardware reboot, not a GPIO).
// RESET/reboot keeps confirmed panel settings; factory defaults are menu-only.
// Active LOW buzzer module SIG=D13; replaces the built-in crank LED signal.
// Boots stopped. A detected LCD selects local control; no LCD selects USB.
#include <Arduino.h>
#include <stdlib.h>
#include <string.h>
#include "MachineCore.h"
#include "UpperSwitchMachine.h"
#include "CheckedSerial.h"
#include "LocalPanel.h"
#include "AlarmBuzzer.h"

bool driverOn=false,feedDriverOn=false;
const uint8_t LOWER_PIN=2, UPPER_PIN=8, SOFTWARE_STOP_PIN=4;
// Two independent BTS7960 modules; enables LOW on startup and all stops.
const uint8_t DISABLED_PINS[]={5,6,7,9,10,11,12};
const uint32_t HEARTBEAT_TIMEOUT=1500;
bench::UpperSwitchMachine machine;
LocalPanel panel;
AlarmBuzzer alarm;
char line[128]; uint8_t used=0; bool overflow=false;
uint32_t lastTick=0,lastStatus=0,lastHost=0,rawChanged=0;
bool lastRaw=false,stableLower=false;
bool lastUpperRaw=false,stableUpper=false;
uint32_t upperChanged=0;
uint32_t inhibitLastUnsafe=0,inhibitStarted=0;
bool inhibitActive=false;
CheckedWriter wire;
uint16_t statusSequence=0;
struct Receipt {uint16_t id=0,crc=0;const __FlashStringHelper* rejection=nullptr;};
Receipt receipts[8];uint8_t nextReceipt=0;
bool recording=false;uint16_t requestCrc=0;

void remember(uint32_t id,const __FlashStringHelper* rejection) {
  if(!recording || !id)return;
  receipts[nextReceipt].id=uint16_t(id);receipts[nextReceipt].crc=requestCrc;
  receipts[nextReceipt].rejection=rejection;nextReceipt=(nextReceipt+1)%8;
}

void outputsOff() {
  digitalWrite(7,LOW);
  analogWrite(5,0);analogWrite(6,0);
  digitalWrite(11,LOW);digitalWrite(12,LOW);
  analogWrite(9,0);analogWrite(10,0);
  driverOn=feedDriverOn=false;
}
void beginInhibit(uint32_t now) {
  if(!inhibitActive){inhibitActive=true;inhibitStarted=now;}
  inhibitLastUnsafe=now;machine.inhibited=true;
}
void updateInhibit() {
  uint32_t now=millis();
  bool top=machine.state==bench::OPEN || machine.state==bench::FEED;
  bool low=digitalRead(LOWER_PIN)==LOW,high=digitalRead(UPPER_PIN)==LOW;
  machine.upperRaw=high;
  machine.lowerRaw=low;
  bool unsafe=machine.busy() && machine.state!=bench::PAUSED &&
    ((top && !high) || (low && (top || high || stableUpper)) || (stableLower && (top || stableUpper)));
  if(!machine.busy() || machine.state==bench::PAUSED){inhibitActive=false;machine.inhibited=false;return;}
  if(unsafe)beginInhibit(now);
  // Re-enable only after 25ms continuously clear. No missed interval is
  // credited as feeding; a persistent invalid input ends in SWITCH_STUCK.
  if(inhibitActive && !unsafe && uint32_t(now-inhibitLastUnsafe)>=25)inhibitActive=false;
  machine.inhibited=inhibitActive;
  if(inhibitActive && uint32_t(now-inhibitStarted)>=machine.config.timeout){
    machine.fault("SWITCH_STUCK");inhibitActive=false;
  }
}
void applyOutputs() {
  updateInhibit();
  if((machine.state==bench::OPEN || machine.state==bench::FEED) && !machine.upperLatched)
    machine.fault("UPPER_LOST");
  bool crank=machine.crankOn() && !machine.config.automatic;
  bool feed=machine.feedOn() && !machine.config.automatic;
  if(crank && feed){machine.fault("OUTPUT_CONFLICT");crank=feed=false;}
  // Disable departing outputs BEFORE enabling the other motor, including the
  // FEED -> RUN transition. Both motors are never intentionally powered together.
  if(!feed){digitalWrite(11,LOW);digitalWrite(12,LOW);analogWrite(9,0);analogWrite(10,0);feedDriverOn=false;}
  if(!crank){digitalWrite(7,LOW);analogWrite(5,0);analogWrite(6,0);driverOn=false;}
  if(crank) {
    if(!driverOn) {
      analogWrite(6,0);analogWrite(5,machine.config.crankPwm());
      digitalWrite(7,HIGH);driverOn=true;
    }
  } else {
    digitalWrite(7,LOW);analogWrite(5,0);analogWrite(6,0);driverOn=false;
  }
  if(feed){
    if(!feedDriverOn){
      analogWrite(10,0);analogWrite(9,machine.config.feedPwm());
      digitalWrite(11,HIGH);digitalWrite(12,HIGH);feedDriverOn=true;
    }
  }else{
    digitalWrite(11,LOW);digitalWrite(12,LOW);analogWrite(9,0);analogWrite(10,0);feedDriverOn=false;
  }
}
void ack(uint32_t id,const char* command) {
  remember(id,nullptr);
  wire.begin();wire.text(F("A,"));wire.number(id);wire.comma();wire.text(command);wire.end();
}
void reject(uint32_t id,const __FlashStringHelper* why) {
  remember(id,why);
  wire.begin();wire.text(F("E,"));wire.number(id);wire.comma();wire.text(why);wire.end();
}
void status() {
  bool rawUpper=digitalRead(UPPER_PIN)==LOW;
  bool rawLower=digitalRead(LOWER_PIN)==LOW;
  // Re-sample before reporting so a raw lower assertion drops physical
  // outputs and the reported command together, without a conflict alarm.
  applyOutputs();
  bool top=machine.state==bench::OPEN || machine.state==bench::FEED;
  if(machine.busy() && machine.state!=bench::PAUSED && ((rawLower && (top || rawUpper)) || (top && !rawUpper))){
    beginInhibit(millis());outputsOff();
  }
  uint8_t flags=(machine.lower?1:0)|(rawLower?2:0)|(machine.feedOn()?4:0)|
    (machine.crankOn()?8:0)|(machine.config.feedEnabled?16:0)|(driverOn?32:0)|(feedDriverOn?64:0);
  wire.begin();wire.text(F("S,"));wire.number(statusSequence++);wire.comma();wire.text(machine.stateName());
  wire.comma();wire.number(machine.elapsed);wire.comma();wire.number(machine.feedElapsed);
  wire.comma();wire.number(machine.completed);wire.comma();wire.number(machine.config.target);
  wire.comma();wire.number(flags);wire.comma();wire.text(machine.error);
  wire.comma();wire.number(machine.config.crankSpeed);wire.comma();wire.number(machine.config.feedSpeed);
  wire.comma();wire.number(machine.total);wire.comma();wire.number(machine.config.switchGuard);
  wire.comma();wire.number(machine.ignoredSwitch);wire.comma();wire.number(stableUpper);
  wire.comma();wire.number(rawUpper);wire.comma();wire.number(machine.upperLatched);wire.end();
}
bool number(const char* value,uint32_t& result) {
  if(!value || !*value) return false;
  for(const char* p=value;*p;++p) if(*p<'0'||*p>'9')return false;
  char* end; result=strtoul(value,&end,10);
  return !*end && result<=120000UL;
}
void handle(char* input) {
  char* args[13];uint8_t n=0;char* save;
  for(char* token=strtok_r(input," ",&save);token;token=strtok_r(nullptr," ",&save)) {
    if(n==13){reject(0,F("TOO_MANY_TOKENS"));return;}args[n++]=token;
  }
  uint32_t id;
  if(n<2||!number(args[1],id)||id>65535){reject(0,F("BAD_ID"));return;}
  const char* cmd=args[0];
  // One control owner. A connected laptop cannot reconfigure/start a local
  // production job; STOP/ESTOP remain available from either source.
  if(panel.local && strcmp_P(cmd,PSTR("HELLO")) && strcmp_P(cmd,PSTR("PING")) &&
     strcmp_P(cmd,PSTR("STOP")) && strcmp_P(cmd,PSTR("ESTOP"))){
    reject(id,F("SELECT_USB_ON_LCD"));return;
  }
  // Same ID + checksum replays its receipt, never repeats START/RESET/SET.
  if(id)for(const Receipt& previous:receipts)if(previous.id==id){
    recording=false;
    if(previous.crc!=requestCrc){reject(id,F("ID_REUSE"));return;}
    if(previous.rejection)reject(id,previous.rejection);
    else {lastHost=millis();ack(id,cmd);}
    status();return;
  }
  bool accepted=true;
  if(!strcmp_P(cmd,PSTR("SET"))) {
    if(n!=9 && n!=10 && n!=11 && n!=12 && n!=13){reject(id,F("BAD_SET"));return;}
    uint32_t v[6];for(uint8_t i=0;i<6;i++)if(!number(args[i+2],v[i])){reject(id,F("BAD_NUMBER"));return;}
    if(v[5]>10000 || (strcmp_P(args[8],PSTR("AUTO")) && strcmp_P(args[8],PSTR("SWITCH")))){reject(id,F("BAD_SETTINGS"));return;}
    bench::Settings s;s.hold=v[0];s.delay=v[1];s.feed=v[2];s.revolution=v[3];s.timeout=v[4];s.target=v[5];s.automatic=!strcmp_P(args[8],PSTR("AUTO"));
    if(s.automatic){reject(id,F("USE_SWITCH_MODE"));return;}
    if(n>=10 && strcmp_P(args[9],PSTR("0")) && strcmp_P(args[9],PSTR("1"))){reject(id,F("BAD_FEED_ENABLE"));return;}
    s.feedEnabled=n>=10 && !strcmp_P(args[9],PSTR("1"));
    if(n>=11){
      uint32_t speed;
      if(!number(args[10],speed)||speed<1||speed>100){reject(id,F("BAD_FEED_SPEED"));return;}
      s.feedSpeed=uint8_t(speed);
    }
    if(n>=12){
      uint32_t speed;
      if(!number(args[11],speed)||speed<1||speed>100){reject(id,F("BAD_CRANK_SPEED"));return;}
      s.crankSpeed=uint8_t(speed);
    }
    if(n==13){
      uint32_t guard;
      if(!number(args[12],guard)||guard>1000){reject(id,F("BAD_SWITCH_GUARD"));return;}
      s.switchGuard=uint16_t(guard);
    }
    accepted=machine.configure(s);
  } else {
    if(n!=2){reject(id,F("BAD_ARITY"));return;}
    if(!strcmp_P(cmd,PSTR("HELLO"))||!strcmp_P(cmd,PSTR("PING"))) {}
    else if(!strcmp_P(cmd,PSTR("START"))) accepted=machine.start(stableLower,stableUpper);
    else if(!strcmp_P(cmd,PSTR("STOP"))) machine.stop();
    else if(!strcmp_P(cmd,PSTR("PAUSE"))) machine.pause();
    else if(!strcmp_P(cmd,PSTR("RESUME"))) machine.resume();
    else if(!strcmp_P(cmd,PSTR("RESET"))) {
      if(digitalRead(SOFTWARE_STOP_PIN)==LOW){reject(id,F("STOP_ACTIVE"));return;}
      machine.reset();
    }
    else if(!strcmp_P(cmd,PSTR("ESTOP"))) machine.fault("ESTOP");
    else {reject(id,F("UNKNOWN_COMMAND"));return;}
  }
  if(!accepted){reject(id,F("INVALID_STATE_OR_SETTINGS"));return;}
  lastHost=millis();applyOutputs();ack(id,cmd);status();
}
void setup() {
  for(uint8_t pin:DISABLED_PINS){digitalWrite(pin,LOW);pinMode(pin,OUTPUT);}
  pinMode(LOWER_PIN,INPUT_PULLUP);pinMode(UPPER_PIN,INPUT_PULLUP);pinMode(SOFTWARE_STOP_PIN,INPUT_PULLUP);
  alarm.begin();
  stableLower=lastRaw=digitalRead(LOWER_PIN)==LOW;
  stableUpper=lastUpperRaw=digitalRead(UPPER_PIN)==LOW;
  panel.begin(millis());
  if(panel.local){machine.configure(panel.settings);if(!panel.healthy)machine.fault("LCD_LINK");}
  Serial.begin(38400);lastTick=lastHost=millis();rawChanged=lastTick;
  upperChanged=lastTick;
  wire.begin();wire.text(F("R,2,14"));wire.end();status();
  alarm.service(machine.state,millis());
}
void loop() {
  // Stop-related input processing and timing always run; no blocking delay().
  uint32_t now=millis();bool raw=digitalRead(LOWER_PIN)==LOW;
  if(raw!=lastRaw){lastRaw=raw;rawChanged=now;}
  if(uint32_t(now-rawChanged)>=25) stableLower=raw;
  bool highRaw=digitalRead(UPPER_PIN)==LOW;
  if(highRaw!=lastUpperRaw){lastUpperRaw=highRaw;upperChanged=now;}
  if(uint32_t(now-upperChanged)>=50)stableUpper=highRaw;
  if(digitalRead(SOFTWARE_STOP_PIN)==LOW)machine.fault("ESTOP_INPUT");
  if(!panel.local && machine.busy() && uint32_t(now-lastHost)>HEARTBEAT_TIMEOUT)machine.fault("HOST_TIMEOUT");
  // Disable outputs on a raw invalid input before timing/LCD work.
  bool wasInhibited=machine.inhibited;
  applyOutputs();
  // The interval ending at recovery belonged to disabled outputs.
  uint32_t dt=wasInhibited && !machine.inhibited?0:uint32_t(now-lastTick);
  machine.advance(dt,stableLower,stableUpper);lastTick=now;
  applyOutputs();
  if(panel.poll(machine,stableLower,stableUpper,digitalRead(SOFTWARE_STOP_PIN)==LOW,now)){
    // Mode changes require idle and invalidate delayed requests from the
    // previous owner. No automatic restart or mode change follows link loss.
    for(Receipt& receipt:receipts)receipt=Receipt();
    used=0;overflow=false;lastHost=now;
    while(Serial.available())Serial.read();
  }
  applyOutputs();
  // At most 64 received bytes per loop prevents a serial flood starving timing.
  uint8_t budget=64;
  while(Serial.available() && budget--) {
    char c=Serial.read();
    if(c=='\r')continue;
    if(c=='@'){used=0;overflow=false;line[used++]=c;continue;}
    if(c=='\n') {
      recording=false;
      if(overflow)reject(0,F("LINE_TOO_LONG"));
      else if(used){
        line[used]=0;
        if(checkedInput(line,requestCrc)){
          for(char* p=line+3;*p;++p)if(*p==',')*p=' ';
          recording=true;handle(line+3);recording=false;
        }else if(line[0]=='@')reject(0,F("BAD_CRC"));
        // Unframed input is never allowed to command this firmware.
      }
      used=0;overflow=false;
    } else if(!overflow) {
      if(used>=sizeof(line)-1)overflow=true;
      else line[used++]=c;
    }
  }
  applyOutputs();
  if(uint32_t(now-lastStatus)>=100){lastStatus=now;status();}
  panel.service(machine,now);
  if(digitalRead(SOFTWARE_STOP_PIN)==LOW)machine.fault("ESTOP_INPUT");
  applyOutputs();
  // All fault sources, including LCD service, have now run and outputs are OFF
  // before their alarm starts. Audible cues never gate or start either motor.
  alarm.service(machine.state,millis());
}
