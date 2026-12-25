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

The 32 tests take about 2 minutes.

Set `TD_HV_SCHEMATIC` to the path of another `td-hv.kicad_sch` to run the tests on a different revision.

## Files

| File | Purpose |
| --- | --- |
| `test_hv.py` | The tests and the limits they check. |
| `hv_bench.py` | The test bench: supplies, the drive signals from td-deflect, the tube load, and the transient analysis. |
| `hv_circuit.py` | Turns the netlist into a SPICE circuit. |
| `flyback.py` | Reads the inductance note and builds the flyback model. |
| `hv_parts.py` | Behavioral SPICE models of the parts on the board. |

## Tests

| Group | Checks |
| --- | --- |
| `FlybackTests` | The inductance note covers every winding. The pair measurements give the winding sense. The tap voltages fit the K7000's supplies. The symbol has a pin for every footprint pad. |
| `LayoutTests` | KiCad's design rule check: the layout has the parts and nets of the schematic, every connection is routed, and no rule is broken. |
| `DriveTests` | Flyback pulse against the voltage ratings of Q12, C24, C5 and R41. Turn-on at zero volts. Pulse width, switch current, gate drive levels and fuse current. The behavior with no drive signal, with a stuck drive signal, and with JP1 open. |
| `SenseTests` | The signals to the microcontroller against its pin limits, and their scale. |
| `DetectorTests` | Reverse voltage on the detector diodes. |
| `ProtectionTests` | Threshold range, comparator input range, the trip signal to td-deflect, the hold after a trip, and the response to a higher flyback pulse and to an open retrace capacitor. |

Six tests are marked as expected failures. Each describes a fault of the board as drawn, and the td-hv README lists them. A fixed schematic turns the test into an unexpected success, which the test run reports.

Three tests are characterizations. They record how the stage behaves and guard that record: the pulse follows the supply voltage, the on-time does not set the pulse, and the idle half bridge needs JP1.

The tests of the drive stage run on three versions of the flyback model, which differ in the values listed under [Assumptions](#assumptions).

## Model

The flyback model has one node that carries the voltage of the magnetizing inductance. Each winding is a source of its turns ratio times that voltage, in series with a leakage inductance and a resistance.

- The turns ratio of a winding comes from its inductance in the note.
- The sense of a winding comes from the inductance of a pin pair in the note. The coupling factors are 0.98 for pins 4 and 5, -0.88 for pins 5 and 6, and 0.92 for pins 9 and 10.
- The leakage inductance of a winding comes from the same coupling factors.

The switch models conduct in both directions when on and carry a body diode with the forward voltage and the avalanche voltage from the datasheet. The Schottky model has no breakdown, so that a test can read the reverse voltage the circuit applies. The header of `hv_parts.py` lists the datasheets.

## Results

Figures for revision 2.1 with JP1 closed, a 15.734 kHz line rate, the firmware on-time of 33.4 us, and the nominal flyback model.

| Quantity | HT 100 V | HT 123 V | HT 200 V |
| --- | --- | --- | --- |
| Flyback pulse peak at the drain | 596 V | 733 V | 1189 V |
| Peak primary current | 0.48 A | 0.59 A | 0.96 A |
| Peak of pin 6 | 71 V | 87 V | 142 V |
| Detector level at U2 | 0.82 V | 1.02 V | 1.66 V |
| `EHT_TERTIARY_WINDING` | 0.85 V | 1.05 V | 1.71 V |
| `EHT_FLYBACK_VOLTAGE` peak | 0.60 V | 0.73 V | 1.19 V |
| Reverse voltage on D3 | 56 V | 69 V | 112 V |
| Reverse voltage on D4 | 123 V | 151 V | 244 V |

| Quantity | Value |
| --- | --- |
| Pulse peak over supply voltage, across the three flyback models | 5.0 to 6.0 |
| Pulse width | 16 to 19 us |
| Pulse peak at 123 V with an on-time of 25, 33.4 and 40 us | 741, 733 and 731 V |
| Pulse peak at 123 V with C24 at 2700 pF | 999 V, with the detector level 6 % higher |
| HT current with a 0.5 mA beam | 65 to 78 mA |
| `BEAM_CURRENT` with a 0.5 mA beam | -0.55 V on average, -2.9 V at the lowest |
| Drain voltage with C24 open | 1700 V, the avalanche voltage of Q12 |
| Primary current 1 ms after `EHT_PWM` sticks high | 18 A |

Line rates, at HT 123 V with the nominal flyback model:

| Line rate | On-time | Pulse peak over supply | Drain voltage at turn-on |
| --- | --- | --- | --- |
| 15.7 kHz | 33.4 us | 6.0 | 0 V |
| 24 kHz | 17.0 us | 3.6 | 0 V |
| 31.5 kHz | 9.6 us | 2.3 | 6 V |
| 38 kHz | 5.5 us | 2.0 | 152 V |
| 24 kHz | 32.3 us | 6.6 | 800 V |

The first four rows use the on-time of the firmware, which the bench reads from `td-deflect/td-deflect-core/src/eht.rs`. The last row is the fixed on-time the firmware used before, which is also longer than a 31.5 kHz line.

The model with 1.5 nF of winding capacitance gives 3.0 times the supply and 0 V at 24 kHz. At 31.5 kHz it turns on with 121 V. It turns on with 120 V or more there at on-times of 9, 11 and 13 us, so no on-time removes that.

At start-up the drain pulse overshoots its settled value while the tube capacitance charges. With a 200 V supply and tube capacitances from 100 pF to 1500 pF, the highest pulse of the run is 1300 V to 1430 V at an on-time of 32 us, against 1189 V settled. A 24 us on-time gives 990 V to 1300 V.

## Assumptions

The items in this section are estimates. No datasheet or measurement backs them.

- The high-voltage winding has 28 times the turns of the primary, a leakage inductance of 10 %, and a resistance of 300 ohms. The anode voltage in the simulation scales with this ratio, and no test checks it.
- The primary has a leakage inductance of 2 % and a resistance of 1.5 ohms. One model version uses 10 %.
- The capacitance of the high-voltage winding is zero in the nominal model. One model version places 1.5 nF across the winding, as seen from the primary.
- The focus and screen divider is 300 megohms.
- The winding 10-9-7 has the sense of pins 4 and 5.
- The core does not saturate. The stuck drive result understates the current in a real core.
- The tube is a 100 pF capacitor with a current sink for the beam.
- The switch model has a fixed on-resistance. The current of a turn-on with voltage across the switch is higher in the model than in the part.
- The fuse is 0.5 ohms and does not open.
- The circuit has no layout parasitics.

No part of this board revision has been built or measured by this fork.
