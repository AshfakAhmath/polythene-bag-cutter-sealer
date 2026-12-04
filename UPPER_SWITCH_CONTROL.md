# Final upper-hold / lower-click cycle

Use the verified controller in `firmware/crank_dashboard/crank_dashboard.ino`.

1. Both switches released -> START -> FIND UPPER. If upper is already held at
   START, release and press again to supply a fresh reference.
2. Upper NO on D8 qualifies for 50ms. Crank OFF, stopped settle, then feed alone.
   **Keep upper pressed throughout settle and feed.**
3. Feed finishes -> feed OFF before crank ON -> CRANK DOWN. Upper can release.
4. Lower NO on D2 click -> crank OFF for the complete pasting hold. Lower can
   release; count +1 once after the hold. At target, COMPLETE stays OFF.
5. Otherwise CRANK UP -> upper press/hold -> next feed cycle.

Both crank enables share D7. D8 is only upper input; no old enable wire/pulldown.
Full wiring: [FULL_WIRING_UNO.md](FULL_WIRING_UNO.md).

Upper departure filtering: fixed 1.5s from CRANK DOWN start, cleared at lower
HOLD. Lower departure filtering: current saved value 1.0s from CRANK UP start.
Repeats do not extend windows or restart phases. Later fresh wrong-order events
still stop and show the saved trigger detail. Both-active contacts/raw lower
at top inhibit outputs; persistent invalid signals time out. The former generic
SWITCH_CONFLICT alarm is not used. Held-upper loss, STOP, stuck/travel, LCD and
USB-link checks remain. Feed stays OFF throughout lower HOLD and all crank travel.

First wiring/button checks use 24V OFF with USB power only. For a hand cycle,
hold upper until CRANK DOWN, then release and click/release lower; wait for
CRANK UP before pressing upper again. STOP then RESET returns stopped with
confirmed settings retained. No automatic power-loss recovery or RESET homing.

Sequence details on LCD: LOWER ON UP, UPPER ON DOWN, UPPER IN HOLD, plus saved
qualified/raw U/L levels. Note both rows before RESET. See [DISPLAY_CONTROL.md](DISPLAY_CONTROL.md).
