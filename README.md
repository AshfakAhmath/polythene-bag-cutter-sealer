# Polythene Bag Cutter and Sealer

An Arduino Uno controls the film feed and the crank of a polythene bag cutting and heat-sealing machine. A 16×2 LCD and seven buttons run the machine locally. A Python dashboard provides optional USB control.

## How a cycle works

1. The crank moves to the upper limit switch. The switch stays pressed while the head settles and the feed motor advances the film.
2. The feed motor stops before the crank moves down. The lower limit switch stops the crank for the full sealing hold.
3. At the end of the hold, the controller counts one bag. It lifts the head for the next cycle or keeps both motors off when the target is reached.

The final controller uses a **1.5 s upper repeat filter** when the crank moves down and a **1.0 s default lower repeat filter** when it moves up. The LCD settings survive a normal reset. The Arduino controls motion and timing. The heater uses its own controls.

## Wiring and operation

- The illustrated manual covers the pin map, both motor drivers, the seven buttons, LCD menus, fault messages, and the Arduino source appendix. [PDF manual](docs/Bag_Machine_Full_Manual.pdf)
- Find motor, switch, button, LCD, and buzzer connections in the [full Uno pin map](FULL_WIRING_UNO.md).
- Set the target, save values, pause, and reset using the [LCD and button guide](DISPLAY_CONTROL.md).
- See the [switch sequence](UPPER_SWITCH_CONTROL.md) and [buzzer guide](BUZZER_CONTROL.md) for the cycle and alarms.

The machine uses two 24 V geared DC motors, one BTS7960 per motor, two position switches, and a 5 V active-low buzzer. Disconnect motor and logic power before changing wiring.

## Arduino setup

1. Install the Arduino AVR Boards core and the **hd44780** library by Bill Perry in Arduino IDE. The verified build used AVR core 1.8.8 and hd44780 1.3.2.
2. Open [crank_dashboard.ino](firmware/crank_dashboard/crank_dashboard.ino) with its six headers in the same folder. Select **Arduino Uno** and choose **Verify**.
3. For an intentional upload, switch off the 24 V supply, close other serial apps, and select the board's actual port. After uploading, check the LCD and switches with the 24 V supply still off.

On Windows, `./tools/compile_firmware.ps1` builds without opening the serial port. Pass `-ArduinoCLI` or `-ConfigPath` if your tooling uses a custom installation or configuration.

## Laptop dashboard

Use Python with Tk installed. From the repo root, install dependencies and launch the app.

```sh
python -m pip install -r requirements.txt
python -B run_app.py
```

Windows users can also open `START_DASHBOARD.cmd`. To take control, connect to the Uno's port and select **USB** in the stopped LCD's **Control source** menu. Choose **PANEL** for local control. The laptop-only animation shows the earlier parallel concept.

## Tests

Run the offline checks from the repo root. The native controller tests use MinGW `g++` on Windows. Put it on PATH or set `BENCH_CXX` to its executable. The dashboard smoke checks require a display and Tk.

```sh
python -c "from pathlib import Path; Path('build').mkdir(exist_ok=True)"
python -B -m unittest discover -s tests -p "test_*.py"
python -B -m unittest tests.gui_smoke
```

The [firmware baseline](docs/FIRMWARE_BASELINE.json) records the checks and firmware hashes for the working release.
