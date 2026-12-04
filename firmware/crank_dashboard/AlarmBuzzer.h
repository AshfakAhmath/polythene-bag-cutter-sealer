#ifndef BENCH_ALARM_BUZZER_H
#define BENCH_ALARM_BUZZER_H
#include <Arduino.h>
#include "MachineCore.h"

// 5V active LOW module: VCC=5V, GND=common, SIG=D13.
// D13's former crank LED indication is replaced by the buzzer signal.
// No tone(), timers, delays, motor commands or changes to MachineCore timing.
class AlarmBuzzer {
  enum Cue { SILENT, STARTED, PAUSE_NOTICE, STOP_NOTICE, FINISHED, FAULT_ALARM };
  static const uint8_t PIN=13;
  Cue cue=SILENT;
  bench::State previous=bench::IDLE;
  uint32_t started=0;

  void select(Cue next,uint32_t now){cue=next;started=now;}
 public:
  void begin() {
    // Set the OFF level before selecting output mode (module is active LOW).
    digitalWrite(PIN,HIGH);pinMode(PIN,OUTPUT);
    cue=SILENT;previous=bench::IDLE;started=0;
  }
  void service(bench::State state,uint32_t now) {
    if(state!=previous) {
      if(state==bench::ERROR)select(FAULT_ALARM,now);
      else if(state==bench::COMPLETE)select(FINISHED,now);
      else if(state==bench::PAUSED)select(PAUSE_NOTICE,now);
      else if(state==bench::STOPPED)select(STOP_NOTICE,now);
      else if((state==bench::SEEK || state==bench::HOLD || state==bench::RUN ||
               state==bench::OPEN || state==bench::FEED || state==bench::RAISE) &&
              (previous==bench::IDLE || previous==bench::STOPPED ||
               previous==bench::COMPLETE || previous==bench::PAUSED))select(STARTED,now);
      else if(state==bench::IDLE)select(SILENT,now);
      previous=state;
    }
    uint32_t age=uint32_t(now-started);
    bool on=false;
    switch(cue) {
      case FAULT_ALARM:
        // Three 180ms pulses, then a gap; repeats while the fault is latched.
        age%=1800;
        on=age<900 && age%360<180;
        break;
      case STARTED:on=age<100;if(age>=100)cue=SILENT;break;
      case PAUSE_NOTICE:on=age<260 && age%180<80;if(age>=260)cue=SILENT;break;
      case STOP_NOTICE:on=age<600 && age%400<200;if(age>=600)cue=SILENT;break;
      case FINISHED:on=age<1000 && age%400<200;if(age>=1000)cue=SILENT;break;
      default:break;
    }
    digitalWrite(PIN,on?LOW:HIGH);
  }
};
#endif
