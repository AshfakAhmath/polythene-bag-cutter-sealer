#ifndef BENCH_UPPER_SWITCH_MACHINE_H
#define BENCH_UPPER_SWITCH_MACHINE_H
#include "MachineCore.h"

namespace bench {
// Sequential two-switch controller. The legacy Machine remains available to
// older desktop preview code; production firmware uses only this controller.
class UpperSwitchMachine {
  bool upperArmed=true,upperReleased=false,upperRepeatSuppressed=false;
  uint32_t upperRepeatRemaining=0;
  void clearUpperRepeat(){upperRepeatRemaining=0;upperRepeatSuppressed=false;}
  void sequenceFault(uint8_t reason){
    // Capture the triggering sample once, rather than the live input levels
    // seen after motors stop and contacts release. Serial fault stays compatible.
    fault("SWITCH_SEQUENCE");sequenceReason=reason;
    sequenceInputs=(upper?1:0)|(lower?2:0)|(upperRaw?4:0)|(lowerRaw?8:0);
  }
  void enter(State next){state=next;elapsed=0;}
  void open(){upperLatched=true;enter(OPEN);feedElapsed=0;upperRepeatRemaining=500;upperRepeatSuppressed=false;}
  void descend(){
    upperLatched=false;enter(RUN);upperReleased=!upper;
    // The stopped settle/feed can outlast the top-click window. Start a
    // separate fixed departure window when crank movement actually begins.
    upperRepeatRemaining=1500;upperRepeatSuppressed=false;
  }
 public:
  Settings config;
  State state=IDLE,pausedState=IDLE;
  uint32_t elapsed=0,feedElapsed=0,total=0,repeatRemaining=0,ignoredSwitch=0;
  uint16_t completed=0;
  bool lower=false,upper=false;
  bool upperLatched=false;
  bool upperRaw=false;
  bool lowerRaw=false;
  uint8_t sequenceReason=0,sequenceInputs=0;
  bool inhibited=false; // Physical output inhibition, not a latched conflict alarm.
  const char* error="NONE";
  bool busy()const{return state==SEEK || state==OPEN || state==FEED || state==RUN || state==HOLD || state==RAISE || state==PAUSED;}
  bool crankOn()const{return !inhibited && (state==SEEK || state==RUN || state==RAISE);}
  bool feedOn()const{return !inhibited && config.feedEnabled && state==FEED && upperLatched && upper && upperRaw && !lower && feedElapsed<config.feed;}
  uint32_t settleTime()const{return config.delay<100?100:config.delay;}
  bool configure(const Settings& value){if(busy() || state==ERROR || !value.valid())return false;config=value;return true;}
  void reset(){state=pausedState=IDLE;elapsed=feedElapsed=total=repeatRemaining=ignoredSwitch=0;completed=0;lower=upper=upperLatched=upperRaw=lowerRaw=inhibited=false;sequenceReason=sequenceInputs=0;upperArmed=true;upperReleased=false;clearUpperRepeat();error="NONE";}
  void fault(const char* reason){state=ERROR;pausedState=IDLE;upperLatched=inhibited=false;clearUpperRepeat();error=reason;}
  bool start(bool low=false,bool high=false){
    if(busy() || state==ERROR || !config.valid())return false;
    reset();lower=low;upper=high;
    inhibited=lower && upper;
    // Even an already-pressed upper switch must release and give a fresh edge.
    // This startup reference turn never feeds or counts a bag.
    upperArmed=!upper;enter(SEEK);return true;
  }
  void stop(){upperLatched=false;clearUpperRepeat();if(state!=ERROR){state=STOPPED;pausedState=IDLE;}}
  void pause(){if(busy() && state!=PAUSED){pausedState=state;state=PAUSED;}}
  void resume(){if(state==PAUSED){state=pausedState;pausedState=IDLE;}}
  void advance(uint32_t delta,bool low=false,bool high=false){
    bool oldLower=lower,oldUpper=upper;lower=low;upper=high;
    if(!busy())return;

    // Fixed window from the top click, refreshed once at descent start, including
    // pauses. Repeats never extend it. Consume an ignored press through
    // release so it cannot turn into a deferred position event at expiry.
    upperRepeatRemaining=delta>=upperRepeatRemaining?0:upperRepeatRemaining-delta;
    bool wasSuppressed=upperRepeatSuppressed;
    if(!upper)upperRepeatSuppressed=false;
    else if(!oldUpper && upperRepeatRemaining){upperRepeatSuppressed=true;++ignoredSwitch;}
    bool ignoredUpperChange=upperRepeatSuppressed || wasSuppressed;
    if(!upper)upperArmed=true;
    bool top=state==OPEN || state==FEED || (state==PAUSED && (pausedState==OPEN || pausedState==FEED));
    if(top && !upper){fault("UPPER_LOST");return;}
    if(inhibited)return; // Freeze phase clocks while physical outputs are OFF.
    if(state==PAUSED){
      // A latched top click is a reference, not a continuously-held contact.
      // Its normal release/repeat while paused at top does not discard timing.
      bool topPause=upperLatched && (pausedState==OPEN || pausedState==FEED);
      // HOLD itself stores the accepted lower edge. As in normal HOLD, its
      // contact may release/reclick while paused without restarting seal time.
      bool bottomPause=pausedState==HOLD;
      if((!bottomPause && lower!=oldLower) || (!topPause && !ignoredUpperChange && upper!=oldUpper))fault("POSITION_CHANGED");
      return;
    }
    total+=delta;
    repeatRemaining=delta>=repeatRemaining?0:repeatRemaining-delta;
    if(state==OPEN || state==FEED){
      if(!upperLatched){fault("UPPER_LOST");return;}
      if(lower)return; // Feeding remains forbidden at an asserted lower input.
    }else if(state==SEEK || state==RAISE){
      if(state==RAISE && lower && !oldLower){
        if(repeatRemaining)++ignoredSwitch;
        else {sequenceFault(1);return;}
      }
      // A qualified upper arrival may have occurred while outputs were
      // inhibited. Accept its still-valid level after recovery, without
      // requiring the operator to release/reclick at the top position.
      if(upper && upperRaw && upperArmed && !upperRepeatSuppressed){open();return;}
    }else if(state==RUN){
      if(!upper)upperReleased=true;
      else if(!oldUpper && upperReleased && !upperRepeatSuppressed){sequenceFault(2);return;}
      // One lower edge starts the entire configured seal hold. Neither release
      // nor further lower edges in HOLD reset elapsed time or add bag counts.
      if(lower && !oldLower){
        // Departure filtering must not mask an opposite upper signal at the
        // lower seal position, even on an unusually short mechanical stroke.
        clearUpperRepeat();enter(HOLD);return;
      }
    }else if(state==HOLD){
      if(upper && !upperRepeatSuppressed){sequenceFault(3);return;}
      if(lower && !oldLower)++ignoredSwitch;
    }
    // Time belongs to the phase that was actually commanded last loop. Never
    // credit an old interval to newly enabled feeding or carry overshoot into
    // a motor phase that has not yet been applied to physical outputs.
    uint32_t limit=(state==HOLD?config.hold:(state==OPEN?settleTime():(state==FEED?config.feed:config.timeout)));
    if(delta<limit-elapsed){elapsed+=delta;if(state==FEED)feedElapsed=elapsed;return;}
    elapsed=limit;
    if(state==OPEN){if(config.feedEnabled)enter(FEED);else descend();}
    else if(state==FEED){feedElapsed=config.feed;descend();}
    else if(state==HOLD){
      ++completed;
      if(completed>=config.target){clearUpperRepeat();enter(COMPLETE);}
      else {enter(RAISE);upperArmed=true;repeatRemaining=config.switchGuard;}
    }else if(state==RUN)fault(upper?"UPPER_STUCK":"LOWER_TIMEOUT");
    else fault(lower?"SWITCH_STUCK":"UPPER_TIMEOUT");
  }
  const char* stateName()const{
    switch(state){case IDLE:return "IDLE";case SEEK:return "SEEK";case OPEN:return "OPEN";case FEED:return "FEED";
      case RUN:return "RUN";case HOLD:return "HOLD";case RAISE:return "RAISE";case PAUSED:return "PAUSED";
      case STOPPED:return "STOPPED";case COMPLETE:return "COMPLETE";default:return "ERROR";}
  }
};
}
#endif
