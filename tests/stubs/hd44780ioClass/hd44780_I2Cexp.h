#ifndef BENCH_FAKE_LCD_H
#define BENCH_FAKE_LCD_H
#include <Wire.h>
static char fakeLCD[2][17];
static bool fakeLCDOverflow=false;
class hd44780_I2Cexp {
  uint8_t col=0,row=0;
 public:
  enum I2CexpProp {Prop_addr};
  int getProp(I2CexpProp){return 0x27;}
  void setExecTimes(uint16_t,uint16_t){}
  int begin(uint8_t columns,uint8_t rows){
    if(columns!=16 || rows!=2){fakeLCDOverflow=true;return -1;}
    for(uint8_t r=0;r<2;r++){memset(fakeLCD[r],' ',16);fakeLCD[r][16]=0;}return fakeLCDPresent?0:-1;
  }
  int setCursor(uint8_t c,uint8_t r){
    col=c;row=r;if(c>=16 || r>=2){fakeLCDOverflow=true;return -1;}return fakeLCDPresent?0:-1;
  }
  size_t write(uint8_t c){
    if(!fakeLCDPresent)return 0;
    if(row>=2 || col>=16){fakeLCDOverflow=true;return 0;}
    fakeLCD[row][col++]=c;return 1;
  }
};
#endif
