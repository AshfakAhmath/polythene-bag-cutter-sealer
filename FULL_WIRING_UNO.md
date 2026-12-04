# Full wiring - final bag-machine controller

Main sketch: `firmware/crank_dashboard/crank_dashboard.ino`.
Upper must stay pressed during settle/feed. Upper ignore 1.5s; lower ignore 1s.
Disconnect 24V and every USB/5V source before changing wiring.

## Uno pin map

| Uno | Connection |
|---|---|
| D0 / D1 | Reserved for USB serial |
| D2 | Lower switch NO |
| D3 | START button |
| D4 | STOP button |
| D5 / D6 | Crank driver RPWM / LPWM |
| D7 | Crank driver R_EN AND L_EN together |
| D8 | Upper switch NO; no driver wire or enable pulldown here |
| D9 / D10 | Feed driver RPWM / LPWM |
| D11 / D12 | Feed driver R_EN / L_EN |
| D13 | 5V active-LOW buzzer SIG |
| A0 / A1 | UP / DOWN buttons |
| A2 / A3 | OK / BACK buttons |
| A4 or labelled SDA | LCD SDA, electrically the same pin |
| A5 or labelled SCL | LCD SCL, electrically the same pin |
| RESET header | Seventh button, other contact GND |
| 5V / GND | Regulated logic power and common reference |

Switches: COM -> GND, NO -> D2 or D8, NC unused. Six GPIO button other contacts
also go to GND. INPUT_PULLUP is used; no 5V or 24V is applied to switch contacts.
RESET is hardware reset and cannot measure button hold duration in code.

## Logic power / ground distribution

Uno regulated 5V branches in parallel to LCD VCC, both driver small VCCs and
buzzer VCC. Uno GND branches to LCD, both driver small GNDs, buzzer, buttons,
switch COMs and motor supply V- reference. Two Uno GND sockets are enough with
secure distribution. A direct LCD GND plus a separate distribution connection
is possible; do not wedge loose multiple pins into one socket.

A breadboard rail can be split; verify continuity with all power OFF. Permanent
assembly can use a screw-terminal shield or soldered distribution with strain
relief. No 24V on Uno 5V/VIN, LCD, buttons, signal pins or driver small VCC.
USB supplies the current Uno/logic installation.

## BTS7960 screw terminals - one driver per motor

| Driver terminal | Connection |
|---|---|
| B+ | 24V supply positive through appropriately sized fuse |
| B- | Heavy wire directly to supply V- |
| M+ / M- | That driver's motor wires |
| Small VCC / GND | Regulated 5V / common logic reference |
| R_IS / L_IS | Unused |

Crank RPWM D5, LPWM D6, both enables D7. Feed RPWM D9, LPWM D10, enables
D11/D12. Do not tie enables permanently HIGH. The former crank L_EN on D8
must move to D7; remove any old D8-to-GND enable pulldown. Optional enable
pulldowns on D7/D11/D12 keep outputs disabled while reset makes pins inputs.
Motor currents must not travel through Uno, breadboard or small jumpers.
The reference wire does not replace heavy direct B- motor-current returns.
24V/15A supply rating alone does not determine motor fuse size; use actual
starting/stall requirements and the wire rating. Physical emergency isolation
is separate from the software STOP button.

## LCD / buzzer

LCD four pins: VCC -> 5V, GND -> common GND, SDA -> A4/SDA, SCL -> A5/SCL.
Both ends of the 16-pin LCD/backpack header must be soldered. Secure cables;
power/data loss is not fixed by adjusting contrast. A4/SDA and A5/SCL labels
are duplicate sockets, not independent remappable signals.

Buzzer: VCC -> 5V, GND -> common, SIG -> D13. Active LOW: HIGH silent, LOW sound.
A brief bootloader chirp is possible at reset/upload. Built-in D13 LED no longer
indicates crank motion. See [BUZZER_CONTROL.md](BUZZER_CONTROL.md).

## First check after rewiring

24V OFF, USB only: HELD IDLE -> check buttons -> START -> upper press/hold
through settle/feed -> CRANK DOWN -> release upper -> lower click/release ->
full hold/count -> CRANK UP. STOP then release STOP and RESET leaves motors
OFF and confirmed values retained. RESET does not move the hardware home.
Mount upper so it remains pressed while the head is stopped clear of film.
Full cycle: [UPPER_SWITCH_CONTROL.md](UPPER_SWITCH_CONTROL.md).

## References

- [Official Uno R3 pinout](https://docs.arduino.cc/resources/pinouts/A000066-full-pinout.pdf)
- [BTS7960 module terminals](https://www.handsontec.com/dataspecs/module/BTS7960%20Motor%20Driver.pdf)
- [Arduino pull-up switch input](https://docs.arduino.cc/built-in-examples/digital/InputPullupSerial/)
