"""Strict protocol parsing shared by the desktop and communication tests."""
from bench.engine import Settings
import binascii

SERIAL_BAUD=38400

VERBS={"HELLO","PING","SET","START","STOP","PAUSE","RESUME","RESET","ESTOP"}
STATES={"IDLE","SEEK","HOLD","RUN","PAUSED","STOPPED","COMPLETE","ERROR","OPEN","FEED","RAISE"}


class ProtocolError(ValueError): pass
class FrameError(ProtocolError): pass


def frame_payload(payload):
    if any(c in payload for c in "@*\r\n"):
        raise ProtocolError("Invalid frame payload")
    data=payload.encode("ascii")
    return f"@{payload}*{binascii.crc_hqx(data,0xffff):04X}\n"


def unframe(line):
    line=line.rstrip("\r\n")
    if not line.startswith("@") or line.count("*")!=1:
        raise FrameError("Damaged frame boundary")
    payload,check=line[1:].split("*")
    if len(check)!=4 or any(c not in "0123456789abcdefABCDEF" for c in check):
        raise FrameError("Damaged checksum")
    try:actual=binascii.crc_hqx(payload.encode("ascii"),0xffff)
    except UnicodeEncodeError:raise FrameError("Non-ASCII frame") from None
    if actual!=int(check,16):raise FrameError("Checksum mismatch")
    return payload


def parse_checked(line):
    fields=unframe(line).split(",")
    if len(fields)==3 and fields[:2]==["R","2"] and fields[2] in ("5","6","7","8","9","10","11","12","13","14"):
        return dict(kind="READY",proto=1,outputs=2,profile="PARALLEL_BENCH",wire=2,
                    speed_control=1,crank_speed_control=1,switch_guard_control=int(fields[2] in ("6","7","8","9","10","11","12","13","14")),upper_control=int(fields[2] in ("11","12","13","14")),upper_latch_control=int(fields[2] in ("12","13","14")),firmware="parallel_controller_"+fields[2])
    if fields[0] in ("A","E") and len(fields)==3:
        item=parse_line(f"{'ACK' if fields[0]=='A' else 'ERR'} {fields[1]} {fields[2]}")
        return {**item,"wire":2}
    if fields[0]!="S" or len(fields) not in (12,14,16,17):
        raise ProtocolError("Unsupported checked frame")
    _,sequence,state,elapsed,feed_elapsed,completed,target,flags,fault,crank_speed,feed_speed,total=fields[:12]
    numbers=(sequence,elapsed,feed_elapsed,completed,target,flags,crank_speed,feed_speed,total)
    if not all(v.isascii() and v.isdigit() for v in numbers):raise ProtocolError("Invalid checked status number")
    flags=int(flags)
    if not 0<=int(sequence)<=65535 or not 0<=flags<=127 or any(int(v)>0xffffffff for v in numbers):
        raise ProtocolError("Checked status outside bounds")
    if fault not in {"NONE","FEED_WINDOW","SWITCH_STUCK","LOWER_TIMEOUT","POSITION_CHANGED","ESTOP","ESTOP_INPUT","HOST_TIMEOUT","LCD_LINK","UPPER_TIMEOUT","UPPER_STUCK","UPPER_LOST","SWITCH_CONFLICT","SWITCH_SEQUENCE","OUTPUT_CONFLICT"}:
        raise ProtocolError("Unknown checked fault")
    values=dict(proto=1,outputs=2,profile="PARALLEL_BENCH",state=state,mode="SWITCH",
                elapsed=elapsed,feed_elapsed=feed_elapsed,completed=completed,target=target,
                lower=flags&1,raw_lower=(flags>>1)&1,feed=(flags>>2)&1,crank=(flags>>3)&1,
                feed_enabled=(flags>>4)&1,driver=(flags>>5)&1,feed_driver=(flags>>6)&1,
                fault=fault,crank_speed_control=1,crank_speed=crank_speed,
                speed_control=1,feed_speed=feed_speed,total=total)
    values['pwm']=(int(crank_speed)*255+50)//100 if values['driver'] else 0
    values['feed_pwm']=(int(feed_speed)*255+50)//100 if values['feed_driver'] else 0
    if len(fields)>=14:
        if not all(x.isascii() and x.isdigit() for x in fields[12:]):raise ProtocolError("Invalid switch guard telemetry")
        values.update(switch_guard_control=1,switch_guard=int(fields[12]),ignored_switch=int(fields[13]))
    if len(fields)>=16:values.update(upper_control=1,upper=int(fields[14]),raw_upper=int(fields[15]))
    if len(fields)==17:values.update(upper_latch_control=1,upper_latched=int(fields[16]))
    item=parse_line("STATUS "+" ".join(f"{k}={v}" for k,v in values.items()))
    return {**item,"wire":2,"sequence":int(sequence)}


def command(verb, request_id, settings=None,include_feed=False,include_speed=False,include_crank_speed=False,framed=False,include_switch_guard=False):
    if verb not in VERBS or not 0 <= request_id <= 65535:
        raise ProtocolError("Invalid command or request ID")
    text=f"{verb} {request_id}"
    if verb=="SET":
        if not isinstance(settings,Settings): raise ProtocolError("SET requires settings")
        settings.validate()
        text += f" {settings.hold} {settings.delay} {settings.feed} {settings.revolution} {settings.timeout} {settings.target} {settings.mode}"
        if include_feed:text += f" {int(settings.feed_enabled)}"
        if include_speed:
            if not include_feed:raise ProtocolError("Feed speed requires the feed-capable format")
            text += f" {settings.feed_speed}"
        if include_crank_speed:
            if not include_speed:raise ProtocolError("Crank speed requires the speed-capable format")
            text += f" {settings.crank_speed}"
        if include_switch_guard:
            if not include_crank_speed:raise ProtocolError("Switch guard requires the complete motor settings format")
            text += f" {settings.switch_guard}"
    return frame_payload("C,"+text.replace(" ",",")) if framed else text+"\n"


def parse_line(line):
    if len(line)>512: raise ProtocolError("Response too long")
    if line.startswith("@"):return parse_checked(line)
    words=line.strip().split()
    if not words: raise ProtocolError("Empty response")
    kind=words[0]
    if kind in ("ACK","ERR"):
        if len(words)!=3 or not words[1].isdigit() or not 0<=int(words[1])<=65535:
            raise ProtocolError("Malformed acknowledgement")
        if kind=="ACK" and words[2] not in VERBS: raise ProtocolError("Unknown acknowledgement")
        return dict(kind=kind,id=int(words[1]),value=words[2])
    if kind not in ("READY","STATUS"): raise ProtocolError("Unknown response")
    result={"kind":kind}
    for field in words[1:]:
        if field.count("=")!=1: raise ProtocolError("Malformed field")
        key,value=field.split("=")
        if not key or not value or key in result: raise ProtocolError("Duplicate/empty field")
        result[key]=value
    crank_profile=result.get("outputs")=="1" and result.get("profile")=="CRANK_BENCH"
    parallel_profile=result.get("outputs")=="2" and result.get("profile")=="PARALLEL_BENCH"
    if result.get("proto")!="1" or (result.get("outputs")!="0" and not crank_profile and not parallel_profile):
        raise ProtocolError("Incompatible firmware profile/output count")
    if result.get("outputs")=="0" and result.get("profile") in ("CRANK_BENCH","PARALLEL_BENCH"):
        raise ProtocolError("Physical profile/output count mismatch")
    for name in ("proto","outputs","elapsed","feed_elapsed","completed","target","lower","raw_lower","feed","crank","driver","pwm","feed_enabled","feed_driver","feed_pwm","speed_control","feed_speed","crank_speed_control","crank_speed","total","switch_guard_control","switch_guard","ignored_switch","upper_control","upper","raw_upper","upper_latch_control","upper_latched"):
        if name in result:
            if not str(result[name]).isdigit(): raise ProtocolError(f"Invalid {name}")
            result[name]=int(result[name])
    if result.get("speed_control",0) not in (0,1):raise ProtocolError("Invalid speed capability")
    if result.get("crank_speed_control",0) not in (0,1):raise ProtocolError("Invalid crank speed capability")
    if result.get("crank_speed_control",0) and not result.get("speed_control",0):raise ProtocolError("Inconsistent speed capabilities")
    if result.get("switch_guard_control",0) not in (0,1):raise ProtocolError("Invalid switch guard capability")
    if result.get("upper_control",0) not in (0,1):raise ProtocolError("Invalid upper switch capability")
    if result.get('upper_latch_control',0) not in (0,1) or (result.get('upper_latch_control',0) and not result.get('upper_control',0)):
        raise ProtocolError('Invalid upper latch capability')
    if kind=="STATUS":
        required={"state","mode","elapsed","feed_elapsed","completed","target","lower","feed","crank","fault","total"}
        # A damaged/missing telemetry key is an incomplete frame, not evidence
        # that a motor driver's reported values disagree. Check presence first.
        if crank_profile or parallel_profile:required.update(("driver","pwm"))
        if parallel_profile:
            required.update(("feed_enabled","feed_driver","feed_pwm"))
            if result.get("speed_control",0):required.add("feed_speed")
            if result.get("crank_speed_control",0):required.add("crank_speed")
            if result.get("switch_guard_control",0):required.update(("switch_guard","ignored_switch"))
            if result.get("upper_control",0):required.update(("upper","raw_upper","raw_lower"))
            if result.get('upper_latch_control',0):required.add('upper_latched')
        if not required.issubset(result): raise ProtocolError("Incomplete status")
        if result.get("switch_guard_control",0) and (not 0<=result['switch_guard']<=1000 or result['ignored_switch']>0xffffffff):raise ProtocolError("Invalid switch guard telemetry")
        if result["state"] not in STATES or result["mode"] not in ("AUTO","SWITCH"):
            raise ProtocolError("Unknown state/mode")
        if any(result[name] not in (0,1) for name in ("lower","feed","crank")):
            raise ProtocolError("Invalid logical output")
        if not 1<=result["target"]<=10000 or result["completed"]>result["target"]:
            raise ProtocolError("Invalid production counts")
        if result["state"] in ("PAUSED","ERROR","IDLE","STOPPED","COMPLETE","HOLD","OPEN") and (result["feed"] or result["crank"]):
            raise ProtocolError("Unsafe logical status")
        if crank_profile:
            if result["mode"]!="SWITCH" or result["feed"]!=0:
                raise ProtocolError("Crank-only firmware must use SWITCH and cannot drive feed")
            if result.get("driver")!=result["crank"] or result.get("pwm")!=(128 if result["crank"] else 0):
                raise ProtocolError("Crank driver status mismatch")
        if parallel_profile:
            if result["mode"]!="SWITCH":raise ProtocolError("Real motors require SWITCH mode")
            if result.get("feed_enabled") not in (0,1):raise ProtocolError("Missing/invalid feed enable")
            crank_speed=result.get("crank_speed") if result.get("crank_speed_control",0) else 50
            if not isinstance(crank_speed,int) or not 1<=crank_speed<=100:raise ProtocolError("Invalid configured crank speed")
            crank_pwm=(crank_speed*255+50)//100
            if result.get("driver")!=result["crank"] or result.get("pwm")!=(crank_pwm if result["crank"] else 0):
                raise ProtocolError("Crank driver status mismatch")
            speed=result.get("feed_speed") if result.get("speed_control",0) else 50
            if not isinstance(speed,int) or not 1<=speed<=100:raise ProtocolError("Invalid configured feed speed")
            pwm=(speed*255+50)//100
            if result.get("feed_driver")!=result["feed"] or result.get("feed_pwm")!=(pwm if result["feed"] else 0):
                raise ProtocolError("Feed driver status mismatch")
            if result.get('upper_control',0):
                if any(result[k] not in (0,1) for k in ('upper','raw_upper','raw_lower')):raise ProtocolError('Invalid upper switch status')
                latched=bool(result.get('upper_latch_control',0))
                if latched and (result['upper_latched'] not in (0,1) or (result['upper_latched'] and result['state'] not in ('OPEN','FEED','PAUSED'))):
                    raise ProtocolError('Invalid upper latch status')
                top_permitted=result['upper_latched']==1 if latched else result['upper']==1 and result['raw_upper']==1
                if result['feed'] and (not result['feed_enabled'] or result['lower'] or result['raw_lower'] or not top_permitted or result['crank'] or result['state']!='FEED'):
                    raise ProtocolError('Invalid upper feed interlock status')
                if result['crank'] and result['state'] not in ('SEEK','RUN','RAISE'):raise ProtocolError('Invalid crank phase')
            elif result["feed"] and (not result["feed_enabled"] or result["lower"] or not result["crank"] or result["state"]!="RUN"):
                raise ProtocolError("Invalid feed interlock status")
    return result
