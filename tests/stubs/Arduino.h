#ifndef BENCH_ARDUINO_STUB
#define BENCH_ARDUINO_STUB
#include <stdint.h>
#include <sstream>
#include <string>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT_PULLUP 2
#define LED_BUILTIN 13
#define A0 14
#define A1 15
#define A2 16
#define A3 17
#define A4 18
#define A5 19
class __FlashStringHelper;
#define F(x) reinterpret_cast<const __FlashStringHelper*>(x)
#define PSTR(x) x
#define snprintf_P snprintf
#define strcmp_P strcmp
#define pgm_read_byte(p) (*(p))
extern uint32_t fakeNow;
extern int fakePins[20];
extern int fakeModes[20];
extern bool fakeOverlap;
inline void checkFakeOverlap(){
  if(fakeModes[5]==OUTPUT && fakeModes[7]==OUTPUT && fakeModes[9]==OUTPUT && fakeModes[11]==OUTPUT && fakeModes[12]==OUTPUT &&
     fakePins[5]>0 && fakePins[7]==HIGH && fakePins[9]>0 && fakePins[11]==HIGH && fakePins[12]==HIGH)fakeOverlap=true;
}
inline uint32_t millis(){return fakeNow;}
inline int digitalRead(uint8_t pin){return fakePins[pin];}
inline void digitalWrite(uint8_t pin,int value){fakePins[pin]=value;checkFakeOverlap();}
inline void analogWrite(uint8_t pin,int value){fakePins[pin]=value;checkFakeOverlap();}
inline void pinMode(uint8_t pin,int mode){fakeModes[pin]=mode;checkFakeOverlap();}
struct FakeSerial {
  std::string input,output;
  size_t position=0;
  unsigned long baud=0;
  void begin(unsigned long value){baud=value;}
  void write(uint8_t value){output+=char(value);}
  int available(){return int(input.size()-position);}
  int read(){return position<input.size()?input[position++]:-1;}
  template<class T>void print(T value){std::ostringstream s;s<<value;output+=s.str();}
  template<class T>void println(T value){print(value);output+='\n';}
};
extern FakeSerial Serial;
#endif
