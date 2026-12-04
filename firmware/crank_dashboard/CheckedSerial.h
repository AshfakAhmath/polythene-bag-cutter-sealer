#ifndef CHECKED_SERIAL_H
#define CHECKED_SERIAL_H

// CRC-16/CCITT-FALSE: polynomial 0x1021, initial 0xffff.
inline uint16_t checkedCrc(uint16_t crc,uint8_t value) {
  crc^=uint16_t(value)<<8;
  for(uint8_t bit=0;bit<8;++bit)crc=(crc&0x8000)?uint16_t((crc<<1)^0x1021):uint16_t(crc<<1);
  return crc;
}
class CheckedWriter {
  uint16_t crc=0xffff;
 public:
  void begin(){crc=0xffff;Serial.write('@');}
  void put(char value){crc=checkedCrc(crc,uint8_t(value));Serial.write(uint8_t(value));}
  void text(const char* value){while(*value)put(*value++);}
  void text(const __FlashStringHelper* value){
    const char* p=reinterpret_cast<const char*>(value);char c;
    while((c=pgm_read_byte(p++)))put(c);
  }
  void number(uint32_t value){
    char digits[10];uint8_t count=0;
    do{digits[count++]=char('0'+value%10);value/=10;}while(value);
    while(count)put(digits[--count]);
  }
  void comma(){put(',');}
  void end(){
    Serial.write('*');
    for(int8_t shift=12;shift>=0;shift-=4){uint8_t n=(crc>>shift)&15;Serial.write(uint8_t(n<10?'0'+n:'A'+n-10));}
    Serial.write('\n');
  }
};

inline int8_t checkedHex(char c){
  if(c>='0'&&c<='9')return c-'0';
  if(c>='A'&&c<='F')return c-'A'+10;
  if(c>='a'&&c<='f')return c-'a'+10;
  return -1;
}
// Validate before tokenizing, changing settings, driving outputs or heartbeat.
inline bool checkedInput(char* input,uint16_t& checksum) {
  if(input[0]!='@')return false;
  char* star=strchr(input,'*');
  if(!star || strlen(star+1)!=4)return false;
  uint16_t supplied=0,actual=0xffff;
  for(uint8_t i=1;i<=4;++i){int8_t n=checkedHex(star[i]);if(n<0)return false;supplied=(supplied<<4)|n;}
  for(char* p=input+1;p<star;++p)actual=checkedCrc(actual,uint8_t(*p));
  if(supplied!=actual || input[1]!='C' || input[2]!=',')return false;
  checksum=actual;*star=0;
  return true;
}
#endif
