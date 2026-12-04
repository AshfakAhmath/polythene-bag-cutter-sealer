"""Read-only capture of current checked firmware. Opening the port resets Uno."""
import argparse
import json
from pathlib import Path
import sys
import time
from datetime import datetime

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import serial
from bench.protocol import SERIAL_BAUD,parse_line,ProtocolError


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',required=True)
    parser.add_argument('--seconds',type=float,default=30)
    args=parser.parse_args()
    if not 5<=args.seconds<=120:parser.error('--seconds must be 5–120')
    records=[];good=bad=0;streak=maximum_streak=0;last_status=None;max_gap=0.0
    states=set();first_status=None;last_sequence=None;unsafe=False
    with serial.Serial(args.port,SERIAL_BAUD,timeout=.05) as link:
        start=time.monotonic();buffer=bytearray()
        while time.monotonic()-start<args.seconds:
            data=link.read(min(max(link.in_waiting,1),512))
            for value in data:
                if value==64 and buffer:
                    at=time.monotonic()-start
                    records.append(dict(at=round(at,4),discarded_prefix=bytes(buffer).hex()))
                    if at>=2:bad+=1;streak+=1;maximum_streak=max(maximum_streak,streak)
                    buffer.clear()
                if value!=10:
                    buffer.append(value)
                    if len(buffer)>512:raise RuntimeError('Receive frame exceeded 512 bytes')
                    continue
                at=time.monotonic()-start;raw=bytes(buffer);buffer.clear()
                if not raw:continue
                record=dict(at=round(at,4),raw=raw.decode('ascii',errors='backslashreplace'))
                try:
                    item=parse_line(raw.decode('ascii').rstrip('\r'))
                    if item.get('wire')!=2:raise ProtocolError('Expected checked firmware')
                    record.update(valid=True,kind=item['kind'])
                    if item['kind']=='STATUS':
                        record.update(state=item['state'],sequence=item['sequence'])
                        states.add(item['state'])
                        if item['state']!='IDLE' or item['crank'] or item['feed']:unsafe=True
                        if at>=2:
                            if last_sequence is not None and not 0<((item['sequence']-last_sequence)&65535)<32768:
                                raise ProtocolError('Status sequence repeated/backwards')
                            last_sequence=item['sequence']
                            good+=1;streak=0
                            if last_status is not None:max_gap=max(max_gap,at-last_status)
                            if first_status is None:first_status=at
                            last_status=at
                except (ProtocolError,UnicodeDecodeError) as error:
                    record.update(valid=False,error=str(error))
                    if at>=2:bad+=1;streak+=1;maximum_streak=max(maximum_streak,streak)
                records.append(record)
        if last_status is not None:max_gap=max(max_gap,args.seconds-last_status)
    passed=good>0 and bad==0 and not unsafe and max_gap<=.5 and first_status is not None and first_status<=2.5
    summary=dict(port=args.port,baud=SERIAL_BAUD,seconds=args.seconds,commands_sent=0,
                 steady_valid_status=good,steady_bad_frames=bad,max_status_gap=round(max_gap,4),
                 maximum_bad_streak=maximum_streak,states=sorted(states),clean_idle_link=passed)
    directory=Path(__file__).resolve().parents[1]/'logs';directory.mkdir(exist_ok=True)
    output=directory/f"checked_link_{datetime.now().strftime('%Y-%m-%d_%H%M%S')}.json"
    output.write_text(json.dumps(dict(summary=summary,records=records),indent=2),encoding='utf-8')
    print(json.dumps({**summary,'report':str(output)},indent=2))
    return 0 if passed else 1


if __name__=='__main__':
    try:raise SystemExit(main())
    except (serial.SerialException,OSError,RuntimeError) as error:
        print(f'Link check failed: {error}',file=sys.stderr)
        raise SystemExit(1)
