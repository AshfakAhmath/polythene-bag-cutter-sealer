#ifndef CRANK_DASHBOARD_CORE_H
#define CRANK_DASHBOARD_CORE_H
#include <stdint.h>

namespace bench {
enum State { IDLE, SEEK, HOLD, RUN, PAUSED, STOPPED, COMPLETE, ERROR, OPEN, FEED, RAISE };
struct Settings {
  uint32_t hold=3000, delay=1000, feed=1000, revolution=4000, timeout=30000;
  uint16_t target=5;
  bool automatic=false;
  bool feedEnabled=false;
  uint8_t feedSpeed=50;
  uint8_t crankSpeed=50;
  uint16_t switchGuard=0; // Additional repeat-ignore time after crank restart.
  uint8_t feedPwm()const{return (uint16_t(feedSpeed)*255+50)/100;}
  uint8_t crankPwm()const{return (uint16_t(crankSpeed)*255+50)/100;}
  bool valid() const {
    if(feedSpeed<1 || feedSpeed>100)return false;
    if(crankSpeed<1 || crankSpeed>100)return false;
    if(switchGuard>1000)return false;
    if(automatic || hold<100 || hold>30000 || timeout<1000 || timeout>120000 || target<1 || target>10000)return false;
    return !feedEnabled || (delay<=30000 && feed>=100 && feed<=30000 && delay+feed<timeout);
  }
};

class Machine {
 public:
  Settings config;
  State state=IDLE, pausedState=IDLE;
  uint32_t elapsed=0, feedElapsed=0, total=0;
  uint16_t completed=0;
  bool primed=false, lower=false, armed=true;
  uint32_t repeatRemaining=0,ignoredSwitch=0,lowerHeld=0;
  const char* error="NONE";
  bool busy() const { return state==SEEK || state==HOLD || state==RUN || state==PAUSED; }
  bool crankOn() const { return state==SEEK || state==RUN; }
  bool feedOn() const { return config.feedEnabled && state==RUN && !lower && elapsed>=config.delay && feedElapsed<config.feed; }
  bool configure(const Settings& value) {
    if (busy() || state==ERROR || !value.valid()) return false;
    config=value; return true;
  }
  void reset() {
    state=IDLE; pausedState=IDLE; elapsed=feedElapsed=total=0; completed=0;
    primed=lower=false; armed=true; error="NONE";
    repeatRemaining=ignoredSwitch=lowerHeld=0;
  }
  void fault(const char* reason) { state=ERROR; error=reason; pausedState=IDLE; }
  bool start(bool input=false) {
    if (busy() || state==ERROR || !config.valid()) return false;
    reset(); lower=input;
    if (!config.automatic && input) enterHold(); else state=SEEK;
    return true;
  }
  void stop() { if (state!=ERROR) {state=STOPPED; pausedState=IDLE;} }
  void pause() { if (state==SEEK || state==HOLD || state==RUN) {pausedState=state;state=PAUSED;} }
  void resume() { if (state==PAUSED) {state=pausedState;pausedState=IDLE;} }
  void advance(uint32_t delta, bool input=false) {
    if (!config.automatic) {
      if (state==PAUSED && lower!=input) fault("POSITION_CHANGED");
      lower=input;
      if (!input) {armed=true;lowerHeld=0;}
      else if(armed && repeatRemaining && (state==HOLD || state==RUN)) {
        ++ignoredSwitch;armed=false; // Consume this edge; do not defer it.
      }
      else if (armed && (state==SEEK || state==RUN)) {
        if(state==RUN && config.feedEnabled && feedElapsed<config.feed)fault("FEED_WINDOW");
        else enterHold();
      }
    }
    while (delta>0 && (state==SEEK || state==HOLD || state==RUN)) {
      uint32_t limit=state==HOLD ? config.hold : (state==SEEK ? config.revolution/2 : config.revolution);
      if (!config.automatic && state!=HOLD) limit=config.timeout;
      uint32_t boundary=limit;
      if (state==RUN) {
        if(config.feedEnabled && config.delay>elapsed && config.delay<boundary)boundary=config.delay;
        if(feedOn() && elapsed+config.feed-feedElapsed<boundary)boundary=elapsed+config.feed-feedElapsed;
        if (!config.automatic && lower && lowerHeld<1000 && elapsed+1000-lowerHeld<boundary)boundary=elapsed+1000-lowerHeld;
      }
      uint32_t step=delta < boundary-elapsed ? delta : boundary-elapsed;
      if (feedOn()) feedElapsed+=step;
      if(state==RUN && lower)lowerHeld+=step;
      repeatRemaining=step>=repeatRemaining?0:repeatRemaining-step;
      elapsed+=step; total+=step; delta-=step;
      if (!config.automatic && state==RUN && lower && lowerHeld>=1000) {fault("SWITCH_STUCK");break;}
      if (elapsed>=limit) {
        if (state==HOLD) {
          if (primed) ++completed;
          primed=true;
          if (completed>=config.target) state=COMPLETE;
          else {state=RUN;elapsed=feedElapsed=lowerHeld=0;}
        } else if (!config.automatic) fault("LOWER_TIMEOUT");
        else enterHold();
      }
      if (config.automatic) lower=state==HOLD || state==COMPLETE || (state==RUN && elapsed<50);
    }
  }
  const char* stateName() const {
    switch(state) {
      case IDLE:return "IDLE";case SEEK:return "SEEK";case HOLD:return "HOLD";
      case RUN:return "RUN";case PAUSED:return "PAUSED";case STOPPED:return "STOPPED";
      case COMPLETE:return "COMPLETE";default:return "ERROR";
    }
  }
 private:
  void enterHold() {state=HOLD;elapsed=0;armed=false;lower=true;lowerHeld=0;repeatRemaining=config.hold+config.switchGuard;}
};
}
#endif
