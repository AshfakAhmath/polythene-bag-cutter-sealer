# Final LCD and seven-button control

The main sketch is `firmware/crank_dashboard/crank_dashboard.ino`.
LCD **HELD IDLE** identifies the final held-upper controller. Existing saved
values remain; factory values are hold 2s, settle .5s, feed 1s, target 50,
feed 100%, crank 70%, lower ignore 1s, travel timeout 30s.

| LCD | Meaning |
|---|---|
| HELD IDLE | Local control, stopped |
| FIND UPPER | Fresh upper reference; feed OFF, no count |
| TOP SETTLE | Both OFF; upper must remain pressed |
| FEED ...s | Feed alone; upper must remain pressed |
| CRANK DOWN | Feed OFF; lower click stops crank |
| P HOLD ...s | Full pasting stop; P means panel control |
| CRANK UP | Feed OFF; waiting for upper |
| PAUSED OK resume | Both OFF; OK explicitly resumes |
| COMPLETE | Target reached, both OFF |
| FAULT - RESET | Second row identifies the latched fault |

Upper qualifies for 50ms; raw loss during settle/feed drops feed immediately.
A very brief contact interruption pauses timing; a qualified loss faults.
Normal lower release/reclick during pasting HOLD or paused HOLD does not
restart its countdown. Upper must stay pressed during a paused top phase.

## Buttons

| Button | Uno | Function |
|---|---|---|
| UP | A0 | Previous item / increase |
| DOWN | A1 | Next item / decrease |
| OK | A2 | Open/select/confirm; pause/resume local cycle |
| BACK | A3 | Confirm valid edit and return home |
| START | D3 | New job, fresh upper reference first |
| STOP | D4 | Immediate latched stop/alarm |
| RESET | RESET header | Reboot stopped, count zero, retain confirmed values |

All other button contacts go to GND. RESET is a hardware reset, not a timed
GPIO button. Release STOP before RESET. Reset does not physically reposition.

## Menu

Pasting hold; Upper settle; Feed run time; Target bags; Feed speed; Crank speed;
Switch ignore; Switch timeout; Feed enable; Save settings; Load saved;
Reset count; Control source; Factory defaults.

**Switch ignore means LOWER departure ignore**, currently 1.0s. Upper departure
ignore is fixed at 1.5s from crank-down start; it clears at lower HOLD. Neither
window is extended by repeats. An ignored press remains consumed until release.

OK/BACK confirms and auto-saves; unconfirmed edits are discarded on RESET.
Manual Save/Load is independent. Factory defaults needs two OK presses within
5s, stopped/local/no fault. Settings changes and EEPROM writes do not run during
motion. The one-time lower-1s migration preserves all other saved values; future
explicit menu changes still persist. Its tag uses EEPROM 240..243 outside the
existing compatible CRC records. Bank layout/format is unchanged.

## Fault details

| LCD row 1 | Trigger |
|---|---|
| LOWER ON UP | Fresh lower edge after its ignore period while raising |
| UPPER ON DOWN | Upper release/recontact outside departure filtering |
| UPPER IN HOLD | Opposite upper signal during lower pasting hold |

Row 2, e.g. `U1 L0 raw U1L0`, freezes the triggering sample. First U/L pair is
qualified; raw pair is the physical pin observation. 1=asserted/GND, 0=released.
Note both lines before RESET; contact release afterward does not erase them.
Other faults include UPPER_LOST, travel/stuck, POSITION_CHANGED, LCD_LINK,
HOST_TIMEOUT and STOP. Resolve the condition before deliberately restarting.

## Laptop

Root START_DASHBOARD.cmd opens the dashboard. Use the actual COM port, Connect,
then select USB on the stopped LCD Control source menu. In PANEL ownership,
host motion/settings commands are rejected; STOP remains available. USB jobs
require heartbeat. The original parallel preview is labelled legacy and does
not model or prove this held-upper machine sequence.
