#include "stubs/Arduino.h"
#include <iostream>
uint32_t fakeNow=0;
int fakePins[20];
int fakeModes[20]={0};
bool fakeOverlap=false;
FakeSerial Serial;
#include "../firmware/crank_dashboard/crank_dashboard.ino"
int main(int argc,char** argv){
  bool testingPanel=argc>1 && std::string(argv[1])=="--panel";
  fakeLCDPresent=testingPanel;
  for(int &pin:fakePins)pin=HIGH;
  if(testingPanel && argc>2 && std::string(argv[2])=="--start-held")fakePins[3]=LOW;
  if(testingPanel && argc>2 && std::string(argv[2])=="--legacy-preset"){
    bench::Settings legacy=PanelSettings::defaults();legacy.hold=2300;
    PanelSettings::save(legacy);
  }
  setup();std::string input;
  while(std::getline(std::cin,input)){
    if(input.substr(0,3)=="RX ")Serial.input+=input.substr(3)+"\n";
    else if(input.substr(0,2)=="T ")fakeNow+=uint32_t(std::stoul(input.substr(2)));
    else if(input.substr(0,4)=="PIN "){
      std::istringstream fields(input.substr(4));int pin,value;fields>>pin>>value;
      if(pin<0||pin>=20)return 2;
      fakePins[pin]=value;
    }else if(input=="LCD OFF")fakeLCDPresent=false;
    else if(input=="LOAD"){
      bench::Settings saved;PanelSettings::load(saved);
      std::cout<<"SAVED "<<saved.hold<<","<<saved.delay<<","<<saved.feed<<","<<saved.target<<","<<saved.feedEnabled<<"\n";
    }else if(input=="REBOOT"){
      // Model hardware reset: fresh globals and UART state, EEPROM retained.
      machine=bench::UpperSwitchMachine();panel=LocalPanel();driverOn=feedDriverOn=false;
      used=0;overflow=recording=false;requestCrc=statusSequence=0;nextReceipt=0;
      lastTick=lastStatus=lastHost=rawChanged=fakeNow=0;lastRaw=stableLower=false;
      lastUpperRaw=stableUpper=false;upperChanged=0;inhibitActive=false;inhibitStarted=inhibitLastUnsafe=0;
      for(int &mode:fakeModes)mode=0;
      for(Receipt& r:receipts)r=Receipt();
      Serial.input.clear();Serial.position=0;setup();
    }else return 3;
    do{loop();}while(Serial.available());
    if(feedDriverOn){
      if(fakePins[9]!=machine.config.feedPwm()||fakePins[10]!=0||fakePins[11]!=HIGH||fakePins[12]!=HIGH)return 4;
      if(!machine.feedOn()||driverOn)return 5;
    }else if(fakePins[9]||fakePins[10]||fakePins[11]||fakePins[12])return 8;
    if(driverOn){
      if(fakePins[5]!=machine.config.crankPwm()||fakePins[6]!=0||fakePins[7]!=HIGH||feedDriverOn)return 6;
    }else if(fakePins[5]||fakePins[6]||fakePins[7])return 7;
    if(fakeOverlap)return 10;
    if(fakeModes[8]!=INPUT_PULLUP)return 11;
    Serial.print("IO ");Serial.print(fakePins[5]);Serial.print(',');Serial.print(fakePins[6]);
    Serial.print(',');Serial.print(fakePins[7]);Serial.print(',');Serial.println(fakePins[7]);
    Serial.print("FEEDIO ");Serial.print(fakePins[9]);Serial.print(',');Serial.print(fakePins[10]);
    Serial.print(',');Serial.print(fakePins[11]);Serial.print(',');Serial.println(fakePins[12]);
    Serial.print("BUZZER ");Serial.println(fakePins[13]==LOW?1:0);
    Serial.print("EEPROM_WRITES ");Serial.println(EEPROM.totalWrites);
    if(testingPanel){
      Serial.print("PANEL ");Serial.print(panel.local);Serial.print(',');Serial.print(panel.menu);
      Serial.print(',');Serial.print(int(panel.item));Serial.print(',');Serial.print(panel.editing);
      Serial.print(',');Serial.print(machine.config.hold);Serial.print(',');Serial.print(machine.config.delay);
      Serial.print(',');Serial.print(machine.config.target);Serial.print(',');Serial.println(machine.config.feedEnabled);
      Serial.print("VALUES ");Serial.print(panel.settings.hold);Serial.print(',');Serial.print(panel.settings.delay);
      Serial.print(',');Serial.print(panel.settings.feed);Serial.print(',');Serial.print(panel.settings.timeout);
      Serial.print(',');Serial.print(panel.settings.target);Serial.print(',');Serial.print(int(panel.settings.feedSpeed));
      Serial.print(',');Serial.print(int(panel.settings.crankSpeed));Serial.print(',');Serial.print(panel.settings.switchGuard);
      Serial.print(',');Serial.println(panel.settings.feedEnabled);
      for(uint8_t r=0;r<2;r++){Serial.print("LCD ");Serial.println(fakeLCD[r]);}
      if(fakeLCDOverflow)return 9;
    }
  }
  std::cout<<Serial.output;
}
