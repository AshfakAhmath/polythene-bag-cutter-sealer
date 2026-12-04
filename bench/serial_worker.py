"""All serial IO lives on one worker; Tk never waits on serial reads."""
import queue
import threading
import serial
from serial.tools import list_ports
from bench.protocol import SERIAL_BAUD,command


def ports():
    return [(p.device,p.description) for p in list_ports.comports()]


class SerialWorker:
    def __init__(self,port,serial_factory=serial.Serial):
        self.port=port
        self.factory=serial_factory
        self.events=queue.Queue(maxsize=300)
        self.outgoing=queue.Queue(maxsize=100)
        self.stopping=threading.Event()
        self.thread=threading.Thread(target=self._run,daemon=True,name="bench-serial")
        self.checked_transport=False

    def start(self): self.thread.start()

    def send(self,text):
        try:self.outgoing.put_nowait(text.encode("ascii"))
        except queue.Full:raise RuntimeError("Serial command queue full") from None

    def close(self): self.stopping.set()

    def _event(self,event):
        try:self.events.put_nowait(event)
        except queue.Full:
            # A stalled GUI must lead to connection shutdown, not growing memory.
            self.stopping.set()

    def _run(self):
        connection=None
        try:
            connection=self.factory(self.port,baudrate=SERIAL_BAUD,timeout=.02,write_timeout=.2)
            self._event(("connected",self.port))
            buffer=bytearray()
            while not self.stopping.is_set():
                for _ in range(10):
                    if self.stopping.is_set():break
                    try:data=self.outgoing.get_nowait()
                    except queue.Empty:break
                    if connection.write(data)!=len(data):raise OSError("Incomplete serial write")
                data=connection.read(min(max(connection.in_waiting,1),512))
                for value in data:
                    if value==64 and buffer:
                        # '@' cannot occur inside the checked payload. Recover
                        # a lost newline by discarding only the damaged prefix;
                        # the new frame still has to pass its own CRC.
                        self._event(("framing_loss",bytes(buffer)))
                        buffer.clear()
                    if value==10:
                        if buffer:
                            raw=bytes(buffer)
                            try:
                                decoded=raw.decode("ascii",errors="strict").rstrip("\r")
                            except UnicodeDecodeError:
                                # Preserve the entire damaged frame. Never
                                # discard bytes to manufacture a valid status.
                                self._event(("corrupt_line",raw))
                            else:
                                self._event(("line",decoded))
                        buffer.clear()
                    else:
                        buffer.append(value)
                        if len(buffer)>512:raise OSError("Serial line exceeded 512 bytes")
        except Exception as error:
            self._event(("error",str(error)))
        finally:
            if connection is not None:
                try:connection.write(command("STOP",0,framed=self.checked_transport).encode("ascii"))
                except Exception:pass
                try:connection.close()
                except Exception:pass
            self._event(("closed",self.port))
