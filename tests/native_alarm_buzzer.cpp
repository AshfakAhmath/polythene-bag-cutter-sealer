#include "stubs/Arduino.h"
#include <cassert>
#include <limits>
uint32_t fakeNow=0;
int fakePins[20];
int fakeModes[20]={0};
bool fakeOverlap=false;
FakeSerial Serial;
#include "../firmware/crank_dashboard/AlarmBuzzer.h"
int main(){
  for(int &pin:fakePins)pin=7;
  AlarmBuzzer buzzer;buzzer.begin();
  assert(fakePins[13]==HIGH);
  buzzer.service(bench::IDLE,0);assert(fakePins[13]==HIGH);
  buzzer.service(bench::SEEK,10);assert(fakePins[13]==LOW);
  buzzer.service(bench::SEEK,110);assert(fakePins[13]==HIGH);
  // Normal lower/hold/restart transitions do not add a beep every cycle.
  buzzer.service(bench::HOLD,120);assert(fakePins[13]==HIGH);
  buzzer.service(bench::RUN,2120);assert(fakePins[13]==HIGH);
  buzzer.service(bench::PAUSED,2200);assert(fakePins[13]==LOW);
  buzzer.service(bench::PAUSED,2280);assert(fakePins[13]==HIGH);
  buzzer.service(bench::PAUSED,2380);assert(fakePins[13]==LOW);
  buzzer.service(bench::PAUSED,2460);assert(fakePins[13]==HIGH);
  buzzer.service(bench::RUN,2500);assert(fakePins[13]==LOW);
  // A fault immediately preempts any other cue and stays latched, even when
  // serviced repeatedly or after many periods; the pulse clock is not reset.
  buzzer.service(bench::ERROR,2501);assert(fakePins[13]==LOW);
  buzzer.service(bench::ERROR,2681);assert(fakePins[13]==HIGH);
  buzzer.service(bench::ERROR,2861);assert(fakePins[13]==LOW);
  buzzer.service(bench::ERROR,3401);assert(fakePins[13]==HIGH);
  buzzer.service(bench::ERROR,2501+1800*100);assert(fakePins[13]==LOW);
  buzzer.service(bench::IDLE,200000);assert(fakePins[13]==HIGH);
  buzzer.service(bench::COMPLETE,200001);assert(fakePins[13]==LOW);
  buzzer.service(bench::COMPLETE,201001);assert(fakePins[13]==HIGH);
  buzzer.service(bench::STOPPED,201002);assert(fakePins[13]==LOW);
  buzzer.service(bench::STOPPED,201202);assert(fakePins[13]==HIGH);
  buzzer.service(bench::STOPPED,201402);assert(fakePins[13]==LOW);
  buzzer.service(bench::STOPPED,201602);assert(fakePins[13]==HIGH);
  // Millis rollover does not stick the buzzer ON or restart a finished cue.
  buzzer.begin();uint32_t at=std::numeric_limits<uint32_t>::max()-50;
  buzzer.service(bench::SEEK,at);assert(fakePins[13]==LOW);
  buzzer.service(bench::SEEK,uint32_t(at+99));assert(fakePins[13]==LOW);
  buzzer.service(bench::SEEK,uint32_t(at+100));assert(fakePins[13]==HIGH);
  buzzer.service(bench::SEEK,uint32_t(at+2000));assert(fakePins[13]==HIGH);
  // This module must never write any motor/button/LCD pin.
  for(int i=0;i<20;i++)if(i!=13)assert(fakePins[i]==7);
}
