# td-hv simulation

These tests check the electrical behavior of td-hv as drawn and the match between its layout and its schematic.

The tests export the netlist from the KiCad schematic, build a SPICE circuit from it, and run that circuit in the ngspice library that ships with KiCad. The flyback model is built from the winding inductances in the note on the flyback sheet. A value changed in the schematic changes the test results with no other step.

## Requirements

- KiCad 10, for `kicad-cli` and the ngspice shared library.
- Python 3. The tests use the standard library only.
- The folder `td-rgbinput/sim` of this repository. The netlist export (`kicad.py`) and the ngspice runner (`ngspice.py`) live there.

Set `KICAD_BIN` to the folder that holds `kicad-cli` when KiCad is installed outside the default folders.

## Usage

Run every test from the repository root:

```
python -m unittest discover -s td-hv/sim -v
```

The 67 tests take about 10 minutes.

Set `TD_HV_SCHEMATIC` to the path of another `td-hv.kicad_sch` to run the tests on a different revision. Set `TD_HV_MEASURED` to the path of another measurement file.

## Files

| File | Purpose |
| --- | --- |
| `test_hv.py` | The tests and the limits they check. |
| `hv_bench.py` | The test bench: supplies, the drive signals from td-deflect, the tube load, and the transient analysis. It reads the drive timing, the start sequence and the half bridge timing from the firmware source. |
| `hv_circuit.py` | Turns the netlist into a SPICE circuit. |
| `flyback.py` | Reads the inductance note and builds the flyback model. |
| `hv_parts.py` | Behavioral SPICE models of the parts on the board. |
| `bringup.py` | Prints the readings to expect at each step of [BRINGUP.md](../BRINGUP.md), and turns bench readings into the turns ratio of the high-voltage winding and the resistance of the focus and screen divider. |
| `measured.json` | Measurements of the flyback in hand. Empty until a part is measured. |

## Tests

| Group | Checks |
| --- | --- |
| `FlybackTests` | The inductance note covers every winding. The pair measurements give the winding sense. The tap voltages fit the K7000's supplies and the winding diagram of the HR 7717. The dots of the symbol, in the library and in the schematic, sit on pins 1, 6 and 10 and on the anode end. The model with the catalog turns ratio gives the anode voltage of the HR 7717 catalog. The symbol has a pin for every footprint pad. |
| `MeasuredPartTests` | Values entered in `measured.json` reach the flyback model, and an empty file adds no model. Readings at a low HT voltage give back the turns ratio and the divider resistance of the model they came from. Each figure in the tables of `BRINGUP.md` is within 2 %, or within one unit of its last digit, of the simulation. |
| `LayoutTests` | KiCad's design rule check: the layout has the parts and nets of the schematic, every connection is routed, and no rule is broken. |
| `DriveTests` | Flyback pulse against the voltage ratings of Q12, C24, C5 and R41. Turn-on at zero volts. Pulse width, switch current, gate drive levels and fuse current. The behavior with no drive signal and with JP1 open. The end of a stuck drive signal, the length of its last on-time across the thresholds of U1, and the pulse that follows. |
| `StartTests` | The start sequence of the firmware against the overshoot of the flyback pulse, and a start at the full on-time for comparison. |
| `RegulationTests` | The half bridge with JP1 open and the window timing of the firmware: the high voltage against the window, the longest window against the flyback pulse, the voltage across Q1 and Q2 when they close, the dead time, the supply of the high-side driver, the fuse current, the two sense signals under beam load, the probe for a closed JP1, and a start by a window ramp. |
| `SenseTests` | The signals to the microcontroller against its pin limits, and their scale. The winding signal against the flyback pulse. |
| `BeamLimitTests` | The board at the default beam current limit of the firmware: the reading of the firmware against the beam current, the fuse current, the flyback pulse and the turn-on voltage. The reading with no beam. |
| `DetectorTests` | Reverse voltage on the detector diodes. Voltage and power in the divider resistors. |
| `ProtectionTests` | Threshold range, comparator input range, the trip signal to td-deflect, the hold after a trip, the power-on reset against the start delay of the firmware, the margin at start-up, and the response to a higher flyback pulse and to an open retrace capacitor. |

No test is marked as an expected failure. On the revision 2.1 files, 11 tests fail. They cover the five faults that revision 2.2 fixes, and the td-hv README lists those.

Three tests are characterizations. They record how the stage behaves and guard that record: the pulse follows the supply voltage, the on-time does not set the pulse, and the idle half bridge needs JP1.

The tests of the drive stage run on four versions of the flyback model, which differ in the values listed under [Assumptions](#assumptions). Values in `measured.json` add a fifth version, named `measured`.

## Model

The flyback model has one node that carries the voltage of the magnetizing inductance. Each winding is a source of its turns ratio times that voltage, in series with a leakage inductance and a resistance.

- The turns ratio of a winding comes from its inductance in the note.
- The sense of a winding comes from the inductance of a pin pair in the note. The coupling factors are 0.98 for pins 4 and 5, -0.88 for pins 5 and 6, and 0.92 for pins 9 and 10.
- The leakage inductance of a winding comes from the same coupling factors.
- The winding 10-9-7 has the sense of pin 6, after the winding diagram of the HR 7717 replacement part. Nothing on the board connects to it.

The switch models conduct in both directions when on and carry a body diode with the forward voltage and the avalanche voltage from the datasheet. The Schottky model has no breakdown, so that a test can read the reverse voltage the circuit applies.

The models in `hv_parts.py` use these datasheet figures:

| Part | Datasheet | Figures |
| --- | --- | --- |
| IMBF170R650M1 | Infineon, Revision 1.10 | 1700 V, 650 milliohms at a 12 V gate, 4.5 V threshold, body diode 3.9 V at 1.5 A, 18.7 A peak drain current. The maximum ratings give no avalanche energy. |
| BSC16DN25NS3 | Infineon | 250 V, 165 milliohms |
| BSZ42DN25NS3 | Infineon | 250 V, 425 milliohms, taken from the part number |
| 2ED2101S06F | Infineon | Lockout below 8.9 V on each supply, inputs switch near 2.1 V and 0.9 V, bootstrap diode inside the part with 36 ohms |
| MCP1416 | Microchip DS20002092 | Non-inverting, input high above 2.4 V and low below 0.8 V |
| LM2903 | TI SLCS005 | Open collector, 150 mV at 4 mA, inputs work from 0 V to 2 V below the supply |
| SN74HC00 | TI SCLS181 | Switches near half the supply |
| SN74HC132 | TI SCLS034 | Schmitt input thresholds |
| BAT54A | Diodes Incorporated | 30 V reverse, 200 mA, two diodes with a common anode on pin 3 |
| AP2205 | Diodes Incorporated | 3.3 V regulator |

The model of U1 has the rising and falling input thresholds of the 74HC132 at 3.3 V. `hv_parts.py` holds three pairs: the lowest, the typical and the highest. The tests of the stuck drive signal run on all three.

The bench replaces the reset capacitor C11 with 1 nF, which ends the power-on reset inside the first two lines of a run. One test runs the reset with the value on the board.

## Results

Figures for revision 2.2 with JP1 closed, a 15.734 kHz line rate, the firmware on-time of 33.4 us, and the nominal flyback model.

| Quantity | HT 100 V | HT 123 V | HT 200 V |
| --- | --- | --- | --- |
| Flyback pulse peak at the drain | 601 V | 738 V | 1197 V |
| Peak primary current | 0.49 A | 0.60 A | 0.97 A |
| Peak of pin 6 | 72 V | 88 V | 143 V |
| Detector level at U2 | 1.86 V | 2.31 V | 3.83 V |
| `EHT_TERTIARY_WINDING` | 0.81 V | 1.01 V | 1.68 V |
| `EHT_FLYBACK_VOLTAGE` peak | 0.60 V | 0.74 V | 1.20 V |
| Reverse voltage on D3 | 2.4 V | 2.9 V | 4.8 V |
| Reverse voltage on D4 | 2.1 V | 2.6 V | 4.3 V |

| Quantity | Value |
| --- | --- |
| Pulse peak over supply voltage, across the four flyback models | 5.0 to 6.0 |
| Pulse width | 16 to 19 us |
| Pulse peak at 123 V with an on-time of 25, 33.4 and 40 us | 741, 733 and 732 V |
| Pulse peak at 123 V with C24 at 2700 pF | 1008 V, with the detector level 43 % higher |
| Detector level at 123 V, across the four flyback models | 1.88 to 2.32 V |
| HT current with a 0.5 mA beam | 65 to 78 mA |
| `BEAM_CURRENT` with a beam of 0, 0.5 and 1.5 mA | 3.22, 2.71 and 1.72 V |
| Trip after HT steps from 123 V to 200 V, with the threshold at 2.76 V | 0.14 ms |
| Trip with C24 open, from the first pulse | 0.9 ms, with the drain at 1700 V until then |
| Power-on reset with the lowest, typical and highest thresholds of U1 | 42, 84 and 126 ms |

A stuck `EHT_PWM` signal, across the thresholds of U1:

| Quantity | Lowest | Typical | Highest |
| --- | --- | --- | --- |
| Last on-time | 111 us | 70 us | 41 us |
| Switch current at its end, HT 123 V | 2.4 A | 1.5 A | 0.7 A |
| Drain peak of the pulse that follows, HT 123 V | 1459 V | 1123 V | 837 V |
| Anode peak in that pulse, against 16.3 kV settled | 23.5 kV | 19.3 kV | 17.1 kV |
| Drain peak, HT 140 V | 1661 V | 1278 V | 953 V |
| Drain peak, HT 200 V | 1700 V | 1700 V | 1360 V |

The 1700 V entries are the avalanche voltage of Q12 in the model.

The half bridge with JP1 open, at HT 200 V with the nominal flyback model:

| Quantity | Value |
| --- | --- |
| High voltage with a window of 10, 20, 30 and 40 us | 5.8, 11.4, 17.0 and 22.5 kV |
| High voltage with the longest window of 44.1 us | 24.7 kV, against 26.5 kV with JP1 closed |
| Flyback pulse peak with the longest window | 932 V, against 1197 V with JP1 closed |
| High voltage with a window of 50 us and 60 us, which both start inside the flyback pulse | 27.9 kV and 24.6 kV |
| Voltage across Q1, Q2 and Q12 when each closes, with a window of 10 us or more | 0 V, with the body diode conducting |
| Voltage across Q1 and Q2 when each closes, with a 5 us window | 25 V and 3 V. At HT 123 V: 32 V and 17 V |
| Supply of the high-side driver, lowest value | 11.1 V |
| High voltage with a 35 us window and a beam of 0, 0.5, 1.0 and 1.5 mA | 19.7, 19.5, 19.4 and 19.2 kV |
| `EHT_TERTIARY_WINDING` at the same four beam currents | 1.24, 1.27, 1.30 and 1.32 V |
| HT current with a 35 us window and a 1.5 mA beam | 157 mA |
| `EHT_TERTIARY_WINDING` and `EHT_VOLTAGE_DIVIDER` with the bridge off | 0.00 V and 0.03 V |
| Start by a window ramp to 40 us: highest pulse, against 848 V settled | 863 V, with Q12 closing on 8 V or less |
| Start at a 40 us window from the first line | 1059 V, with Q12 closing on up to 435 V and the anode 10 % above its settled value |

A beam of 1.5 mA, the default limit of the firmware, with JP1 closed:

| Quantity | HT 100 V | HT 123 V | HT 200 V |
| --- | --- | --- | --- |
| Reading of the firmware, across the four flyback models | 1.53 to 1.54 mA | 1.54 to 1.60 mA | 1.57 to 1.62 mA |
| Reading with no beam, nominal model | 0.05 mA | 0.06 mA | 0.09 mA |
| HT current, across the models | 105 to 185 mA | 133 to 232 mA | 171 to 281 mA |
| Flyback pulse peak, across the models | 395 to 725 V | 552 to 869 V | 1115 to 1354 V |
| High voltage against the value with no beam, across the models | 41 % to 96 % | 75 % to 96 % | 93 % to 98 % |
| Voltage across Q12 when it closes, highest of the models | 7 V | 16 V | 0 V |

The turns ratio of the HR 7717 catalog against the assumed one, with no beam:

| Quantity | Assumed ratio of 28 | Catalog ratio of 37 |
| --- | --- | --- |
| High voltage with JP1 closed at HT 100, 123, 150 and 200 V | 13.3, 16.3, 19.9 and 26.5 kV | 17.5, 21.5, 26.1 and 34.8 kV |
| High voltage at HT 200 V with a window of 10, 20, 30, 40 and 44.1 us | 5.8, 11.4, 17.0, 22.5 and 24.7 kV | 7.7, 15.0, 22.3, 29.6 and 32.5 kV |
| Flyback pulse with JP1 closed at HT 123 V and 200 V | 738 V and 1198 V | 743 V and 1205 V |
| Detector level at U2 with JP1 closed at HT 123 V and 200 V | 2.31 V and 3.83 V | 2.32 V and 3.85 V |
| `EHT_VOLTAGE_DIVIDER` with JP1 closed at HT 123 V and 200 V | 2.55 V and 4.14 V | 3.36 V and 5.45 V |
| High voltage at 1.5 mA against no beam, JP1 closed, at HT 123 V | 93 % | 82 % |
| HT current at 1.5 mA, JP1 closed, at HT 200 V | 214 mA | 281 mA |

The pulse and the detector level do not depend on the turns ratio, so the detector level at a given high voltage does: 2.3 V stands for 16.3 kV with the assumed ratio and for 21.5 kV with the catalog ratio.

Line rates, at HT 123 V with the nominal flyback model:

| Line rate | On-time | Pulse peak over supply | Drain voltage at turn-on |
| --- | --- | --- | --- |
| 15.7 kHz | 33.4 us | 6.0 | 0 V |
| 24 kHz | 17.0 us | 3.6 | 0 V |
| 31.5 kHz | 9.6 us | 2.3 | 32 V |
| 38 kHz | 5.5 us | 2.0 | 152 V |
| 24 kHz | 32.3 us | 6.6 | 801 V |

The first four rows use the on-time of the firmware, which the bench reads from `td-deflect/td-deflect-core/src/eht.rs`. The last row is the fixed on-time the firmware used before, which is also longer than a 31.5 kHz line.

The model with 1.5 nF of winding capacitance gives 3.0 times the supply and 0 V at 24 kHz. At 31.5 kHz it turns on with 123 V. It turns on with 122 V or more there at on-times of 9, 11 and 13 us, so no on-time removes that.

A drive that starts at the full on-time overshoots. While the tube charges, no energy returns from the flyback, so the primary current rises from zero through the whole on-time and ends higher than in settled operation. The pulse is high when the tube stops taking that energy. A rising on-time removes the overshoot when the rise is long against the charge time of the tube.

Highest drain pulse of a start at HT 200 V, against 1197 V settled:

| Start | 100 pF tube | 500 pF tube | 1500 pF tube |
| --- | --- | --- | --- |
| Full on-time from the first line | 1395 V | 1386 V | 1453 V |
| On-time rising over 64 lines | 1350 V | 1387 V | 1384 V |
| On-time rising over 126 lines | 1287 V | | |
| On-time rising over 256 lines | 1234 V | 1344 V | 1388 V |
| On-time rising over 315 lines | 1222 V | | |
| On-time rising over 512 lines | | | 1365 V |

The firmware raises the on-time over 0.5 s, which is 7868 lines. A run of that length is too long to simulate. The 315-line row stands for it: 100 pF with 315 lines has the ratio of ramp to tube capacitance of 2.5 nF with 7868 lines. The anode peaks 0.7 % above its settled voltage in that run.

During a start with JP1 closed the switch closes on up to 402 V at HT 200 V, twice the supply. With the ramp this lasts for the ramp. At the full on-time it happens on 2 lines, with up to 321 V.

## Assumptions

The items in this section are estimates. No datasheet or measurement backs them.

- The high-voltage winding has 28 times the turns of the primary, a leakage inductance of 10 %, and a resistance of 300 ohms. The anode voltage in the simulation scales with this ratio.
- One model version uses a turns ratio of 37. The HR 7717 catalog gives 25.2 kV, and its winding diagram gives 100, 200 and 150 Vpp on pins 5, 4 and 6. Those three tap voltages put the flyback pulse at 877 V, 943 V and 915 V, and the ratio that gives 25.2 kV at those pulses is 37, 34 and 35. The model takes the highest, which gives the most high voltage. The catalog does not state the conditions of its figures.
- The primary has a leakage inductance of 2 % and a resistance of 1.5 ohms. One model version uses 10 %.
- The capacitance of the high-voltage winding is zero in the nominal model. One model version places 1.5 nF across the winding, as seen from the primary.
- The focus and screen divider is 300 megohms.
- The core does not saturate. The stuck drive result understates the current in a real core.
- The overshoot of a start depends on the ratio of ramp time to tube capacitance. The table of starts supports this: 500 pF with 256 lines gives 1344 V and 100 pF with 64 lines gives 1350 V.
- The tube is a 100 pF capacitor with a current sink for the beam. A tube with more capacitance takes more of the energy of a long pulse and rises less.
- The thresholds of U1 at 3.3 V are interpolated between the 2 V and 4.5 V rows of the datasheet.
- The switch model has a fixed on-resistance. The current of a turn-on with voltage across the switch is higher in the model than in the part.
- The fuse is 0.5 ohms and does not open.
- The tests read the voltage across a switch at the last sample before its gate reaches 1.5 V. Revisions of these tests before the beam limit read it after the switch of the model had closed, which under-read the voltage.
- The half bridge transistors are switches with a fixed on-resistance and a fixed output capacitance. The voltage across them when they close depends on that capacitance and on the dead time.
- The regulation tests drive the half bridge with a fixed window or a ramp. The control loop of the firmware runs in the unit tests of `td-deflect-core`, against a tube model with a source resistance of 0.4 to 3 megohms and a capacitance of 1 to 4 nF.
- The circuit has no layout parasitics.

No part of this board revision has been built or measured by this fork.
