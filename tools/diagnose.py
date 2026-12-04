"""Read-only environment/COM inventory; does not open any serial port."""
import sys
import tkinter
import serial
from serial.tools import list_ports

print("Python:",sys.version.split()[0])
print("Tk:",tkinter.TkVersion)
print("PySerial:",serial.VERSION)
found=list(list_ports.comports())
print("COM ports:",len(found))
for port in found:print(port.device,"—",port.description)
print("No serial port opened; no motor command sent.")
