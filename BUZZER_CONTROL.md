# Final active-LOW buzzer alarm

5V module: VCC -> regulated 5V, GND -> common GND, SIG -> D13. Disconnect all
power before changing wires. Read module labels; pin order can vary.
HIGH is silent; LOW sounds. Firmware uses no tone(), extra timer or blocking
delay. Patterns do not gate motor starts or change cycle timing.

| Event | Indication |
|---|---|
| Boot / idle / RESET | Silent |
| START | Short beep, no pre-motion countdown |
| Pause | Short two-pulse indication |
| Host STOP | Two pulses |
| Target complete | Three pulses, once |
| Fault / physical D4 STOP | Repeating three-pulse alarm |

Both motor commands are removed before a fault alarm starts. Release STOP and
RESET to clear its latched stop; saved values remain and motors stay OFF.
Button release alone does not restart. Upper must stay pressed through settle
and feed; qualified loss gives UPPER_LOST. Other switch/order/travel, LCD and
USB faults also stop and repeat the alarm. Sequence faults show the saved phase
and switch sample; note both LCD rows before RESET.

The module can chirp when Optiboot drives D13 at reset/upload. Built-in LED
follows buzzer logic and is not a crank indicator. Optional 10k pull-up from
SIG to 5V holds the input silent while floating, but cannot override active
bootloader pulses. Use secure connectors; wire motion must not break common
GND or short STOP to GND. The buzzer is an indication, not independent safety
hardware. Full cycle and display: [DISPLAY_CONTROL.md](DISPLAY_CONTROL.md).
