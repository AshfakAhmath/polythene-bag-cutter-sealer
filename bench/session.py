"""Handshake, ACK tracking and status timeout handling; independent of Tk."""
import queue
import time
import logging
from collections import deque
from bench.protocol import command,parse_line,ProtocolError,FrameError,SERIAL_BAUD
from bench.serial_worker import SerialWorker


class UnoSession:
    def __init__(self,clock=time.monotonic,worker_factory=SerialWorker,allow_legacy=False):
        self.clock,self.worker_factory=clock,worker_factory
        self.allow_legacy=allow_legacy
        self.worker=None
        self.ready=False
        self.status=None
        self.profile="DRY"
        self.feed_speed_supported=False
        self.crank_speed_supported=False
        self.switch_guard_supported=False
        self.upper_supported=False
        self.upper_latch_supported=False
        self.error=""
        self.message="Disconnected"
        self.pending={}
        self.next_id=1
        self.after_set=False
        self.hello_ack=False
        self.capabilities=False
        self.opened=False
        self.deadline=0
        self.last_hello=self.last_ping=self.last_status=0
        self.recent_lines=deque(maxlen=8)
        self.startup_discarded=0
        self.checked_transport=False
        self.bad_streak=self.damaged_total=0
        self.last_sequence=None
        self.packets={};self.retries={}

    def connect(self,port):
        if self.worker:raise ValueError("Disconnect before reconnecting")
        self.error="";self.status=None;self.ready=False;self.opened=False
        self.profile="DRY"
        self.feed_speed_supported=False
        self.crank_speed_supported=False
        self.switch_guard_supported=False
        self.upper_supported=False
        self.upper_latch_supported=False
        self.hello_ack=self.capabilities=False
        self.pending.clear();self.after_set=False
        self.recent_lines.clear();self.startup_discarded=0
        self.checked_transport=False;self.bad_streak=self.damaged_total=0;self.last_sequence=None
        self.packets.clear();self.retries.clear()
        self.worker=self.worker_factory(port)
        self.deadline=self.clock()+6
        self.last_hello=self.last_ping=self.last_status=self.clock()
        self.message=f"Opening {port}…"
        self.worker.start()

    def disconnect(self):
        if self.worker:self.worker.close()
        self.worker=None;self.ready=False;self.opened=False
        self.pending.clear();self.after_set=False
        self.packets.clear();self.retries.clear()
        self.message="Disconnected; firmware watchdog stops active logical commands"
        if self.status:
            self.status={**self.status,"state":"ERROR","feed":0,"crank":0,"fault":"DISCONNECTED"}

    def fail(self,message):
        logging.getLogger("parallel-bench").error("COMMUNICATION_FAILURE %s recent_rx=%r",message,list(self.recent_lines))
        self.disconnect()
        self.error=message;self.message=message
        self.status={**(self.status or {}),"state":"ERROR","feed":0,"crank":0,"fault":"COMMUNICATION"}

    def send(self,verb,settings=None):
        if not self.worker or (verb!="HELLO" and not self.ready):
            raise ValueError("Wait for the Uno handshake")
        rid=self.next_id;self.next_id=1 if rid==65535 else rid+1
        packet=command(verb,rid,settings,include_feed=self.profile=="PARALLEL_BENCH",include_speed=self.profile=="PARALLEL_BENCH" and self.feed_speed_supported,include_crank_speed=self.profile=="PARALLEL_BENCH" and self.crank_speed_supported,framed=self.checked_transport or not self.allow_legacy,include_switch_guard=self.profile=="PARALLEL_BENCH" and self.switch_guard_supported)
        if verb=="HELLO" and not self.checked_transport and self.allow_legacy:
            # Only read-only HELLO is probed in both formats; motion commands
            # are never sent until ACK + capabilities + fresh status agree.
            self.worker.send(command("HELLO",rid,framed=True))
        self.worker.send(packet)
        self.pending[rid]=(verb,self.clock())
        self.packets[rid]=packet;self.retries[rid]=(0,self.clock())
        return rid

    def ready_message(self):
        text={"CRANK_BENCH":"UNO READY — ONE REAL CRANK MOTOR (D5–D8); lower switch D2", "PARALLEL_BENCH":"UNO READY — CRANK + OPTIONAL FEED; switch D2"}.get(self.profile,"UNO READY — physical outputs locked OFF")
        if self.upper_supported:text='UNO READY — upper D8 / lower D2; crank stops during feeding'
        if self.upper_latch_supported:text+='; main controller requires upper held through settle/feed'
        if self.checked_transport:text+=f" | checked USB {SERIAL_BAUD} | recovered packets: {self.damaged_total}"
        return text

    def recover_damaged(self,now):
        if not self.checked_transport:return False
        self.bad_streak+=1;self.damaged_total+=1
        # Invalid frames never update status or its freshness timestamp. A
        # local Uno cycle may continue only while verified telemetry is fresh.
        if self.bad_streak<=3 and (not self.ready or now-self.last_status<=.5):
            self.message=f"USB damaged packet discarded; waiting for verified status ({self.damaged_total})"
            return True
        return False

    def start_job(self,settings):
        if not self.ready:raise ValueError("Connect to the bench firmware first")
        if self.after_set or any(v[0] not in ("HELLO","PING") for v in self.pending.values()):
            raise ValueError("Wait for the previous command acknowledgement before Start")
        self.send("SET",settings)
        self.after_set=True

    def action(self,verb):
        if verb in ("STOP","ESTOP","RESET","PAUSE"):
            self.after_set=False
            # Never retry an earlier motion request after an intentional stop.
            # It might have been lost rather than merely lost its receipt.
            for rid,(pending_verb,_) in list(self.pending.items()):
                if pending_verb not in ("HELLO","PING"):
                    self.pending.pop(rid,None);self.packets.pop(rid,None);self.retries.pop(rid,None)
        return self.send(verb)

    def poll(self):
        if not self.worker:return
        now=self.clock()
        for _ in range(100):
            try:kind,value=self.worker.events.get_nowait()
            except queue.Empty:break
            try:
                if kind=="connected":self.opened=True;self.message="Uno boot / handshake…";self.last_hello=now-1
                elif kind in ("closed","error"):
                    self.fail("Arduino disconnected" if kind=="closed" else f"Serial error: {value}");return
                elif kind in ("corrupt_line","framing_loss"):
                    raw=bytes(value[:512])
                    tag="NON_ASCII_SERIAL_LINE" if kind=="corrupt_line" else "DAMAGED_SERIAL_FRAME"
                    self.recent_lines.append(tag+" "+raw.hex(" "))
                    logging.getLogger("parallel-bench").error("%s raw_hex=%s raw=%r",tag,raw.hex(" "),raw)
                    if self.recover_damaged(now):continue
                    # Unprotected legacy profiles retain their strict behavior;
                    # checked profiles use only the bounded recovery above.
                    if not self.ready and not self.capabilities and not self.hello_ack and self.startup_discarded<3:
                        self.startup_discarded+=1
                        self.message="Waiting for a clean Uno startup message…"
                        continue
                    detail="non-ASCII" if kind=="corrupt_line" else "lost frame boundary"
                    self.fail(f"Arduino serial data corrupted ({detail}). Turn motor power OFF; reconnect USB. Details: logs/bench.log")
                    return
                elif kind=="line":
                    self.recent_lines.append(value[:512])
                    try:
                        if self.checked_transport and not value.startswith("@"):
                            raise FrameError("Damaged checked-frame boundary")
                        item=parse_line(value)
                        if not self.allow_legacy and item.get('wire')!=2:
                            raise ProtocolError('Outdated unprotected firmware: upload current checked USB sketch')
                    except ProtocolError as error:
                        logging.getLogger("parallel-bench").error("INVALID_SERIAL_LINE reason=%s raw=%r",error,value[:512])
                        if isinstance(error,FrameError) and self.recover_damaged(now):continue
                        framing_errors={"Malformed field","Malformed acknowledgement","Duplicate/empty field","Incomplete status","Unknown response","Empty response","Damaged frame boundary","Damaged checksum","Checksum mismatch"}
                        # Opening a USB serial port can begin mid-line before a
                        # reset/boot banner. No motion command is allowed yet.
                        # Once any handshake evidence arrives, fail closed.
                        if not self.ready and not self.capabilities and not self.hello_ack and self.startup_discarded<3 and str(error) in framing_errors:
                            self.startup_discarded+=1
                            self.message="Waiting for a complete Uno boot/status message…"
                            continue
                        self.fail(f"Arduino data invalid: {error}. Turn motor power OFF and reconnect USB. Details: logs/bench.log")
                        return
                    if item.get("wire")==2:
                        self.checked_transport=True;self.worker.checked_transport=True
                    if item["kind"]=="READY":
                        if self.ready:self.fail("Arduino restarted; reset and start intentionally");return
                        self.checked_transport=item.get("wire")==2
                        self.worker.checked_transport=self.checked_transport
                        self.last_sequence=None
                        if self.checked_transport:self.status=None
                        self.capabilities=True
                        self.profile=item.get("profile","DRY")
                        self.feed_speed_supported=bool(item.get("speed_control",0))
                        self.crank_speed_supported=bool(item.get("crank_speed_control",0))
                        self.switch_guard_supported=bool(item.get("switch_guard_control",0))
                        self.upper_supported=bool(item.get("upper_control",0))
                        self.upper_latch_supported=bool(item.get('upper_latch_control',0))
                    elif item["kind"]=="STATUS":
                        if self.upper_supported and not item.get('upper_control',0):
                            self.fail('Upper-switch status missing; motor power OFF and reconnect');return
                        if self.upper_latch_supported and not item.get('upper_latch_control',0):
                            self.fail('Upper-latch status missing; motor power OFF and reconnect');return
                        if item.get("wire")==2:
                            self.checked_transport=True;self.worker.checked_transport=True
                            sequence=item['sequence']
                            if self.last_sequence is not None:
                                difference=(sequence-self.last_sequence)&65535
                                if difference==0:continue
                                if difference>=32768:
                                    self.fail("Arduino status sequence restarted/backwards; Reset and start intentionally");return
                            self.last_sequence=sequence;self.bad_streak=0
                        self.capabilities=True;self.last_status=now
                        self.profile=item.get("profile","DRY")
                        self.feed_speed_supported=bool(item.get("speed_control",0))
                        self.crank_speed_supported=bool(item.get("crank_speed_control",0))
                        self.switch_guard_supported=bool(item.get("switch_guard_control",0))
                        self.upper_supported=bool(item.get("upper_control",0))
                        self.upper_latch_supported=bool(item.get('upper_latch_control',0))
                        self.status={k:v for k,v in item.items() if k!="kind"}
                        if self.ready:self.message=self.ready_message()
                    elif item["kind"] in ("ACK","ERR"):
                        expected=self.pending.pop(item["id"],None)
                        self.packets.pop(item['id'],None);self.retries.pop(item['id'],None)
                        if expected is None:continue
                        if item["kind"]=="ERR":
                            self.after_set=False
                            self.error=("LCD controls the machine. On the stopped LCD: OK menu > Control source > USB, then try again."
                                        if item['value']=='SELECT_USB_ON_LCD' else f"Uno rejected {expected[0]}: {item['value']}")
                        else:
                            if expected[0]!=item["value"]:raise ProtocolError("ACK command mismatch")
                            if item["value"]=="HELLO":self.hello_ack=True
                            if item["value"]=="RESET":self.error=""
                            if item["value"]=="SET" and self.after_set:
                                self.after_set=False;self.send("START")
            except (ValueError,RuntimeError) as error:
                self.fail(str(error));return
        if not self.ready:
            if self.hello_ack and self.capabilities and (not self.checked_transport or self.status is not None):
                self.ready=True
                self.message=self.ready_message()
                self.pending={k:v for k,v in self.pending.items() if v[0]!="HELLO"}
                self.packets={k:v for k,v in self.packets.items() if k in self.pending}
                self.retries={k:v for k,v in self.retries.items() if k in self.pending}
                self.last_ping=now
            elif now>self.deadline:
                self.fail("Handshake timeout: upload current crank_dashboard sketch (checked USB 38400), close Serial Monitor, check port");return
            elif self.opened and now-self.last_hello>=.75:
                try:self.send("HELLO")
                except Exception as error:self.fail(str(error));return
                self.last_hello=now
        if self.ready:
            if now-self.last_status>(.5 if self.checked_transport else 2):
                self.fail("Arduino status timeout");return
            for rid,(verb,sent) in list(self.pending.items()):
                if now-sent>1.2:
                    self.fail(f"Command acknowledgement timeout: {verb}");return
                if self.checked_transport:
                    count,last_retry=self.retries[rid]
                    if count<2 and now-last_retry>=.25:
                        self.worker.send(self.packets[rid]);self.retries[rid]=(count+1,now)
                        logging.getLogger("parallel-bench").info("CHECKED_COMMAND_RETRY id=%s command=%s retry=%s",rid,verb,count+1)
            if now-self.last_ping>=.4:
                try:self.send("PING")
                except Exception as error:self.fail(str(error));return
                self.last_ping=now
