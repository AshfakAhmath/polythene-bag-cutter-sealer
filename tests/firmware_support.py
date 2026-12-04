"""Shared offline driver of the actual production sketch; never opens a port."""
import subprocess
from bench.protocol import parse_line,frame_payload

class FirmwareBoard:
    def __init__(self,exe):self.exe=exe

    @staticmethod
    def rx(text):
        return "RX "+frame_payload("C,"+text.replace(" ",",")).strip()

    def execute(self,steps,panel=False):
        commands=[self.rx(x[3:]) if x.startswith('RX ') and not x.startswith('RX @') else x for x in steps]
        # A read-only PING forces a final checked status without moving motors.
        commands.append(self.rx('PING 65000'))
        text=subprocess.run([str(self.exe)]+(['--panel'] if panel else []),input="\n".join(commands)+"\n",check=True,capture_output=True,text=True).stdout
        frames=[parse_line(x) for x in text.splitlines() if x.startswith('@')]
        return text,[x for x in frames if x['kind']=='STATUS']

    @staticmethod
    def home(feed=200,target=2,delay=100,timeout=1000,enabled=1,crank=50,speed=50):
        return [f'RX SET 1 200 {delay} {feed} 4000 {timeout} {target} SWITCH {enabled} {speed} {crank} 100',
                'RX START 2','PIN 8 0','T 50',f'T {max(100,delay)}']
