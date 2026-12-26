# td-deflect simulation

These tests check the horizontal stage, the vertical stage and the heater supply of td-deflect as drawn, together with the firmware values that drive them.

The tests export the netlist from the KiCad schematic, build a SPICE circuit from two of its sheets, and run that circuit in the ngspice library that ships with KiCad. The drive timing, the vertical feed-forward, the presets and the signal scales are read from the firmware source. A value changed in the schematic or in the firmware changes the test results with no other step.

No td-deflect board was measured for this work. Every figure below is a simulation result.

## Requirements

- KiCad 10, for `kicad-cli` and the ngspice shared library.
- Python 3. The tests use the standard library only.
- The folders `td-rgbinput/sim` and `td-hv/sim` of this repository. The netlist export, the ngspice runner, the circuit builder and the part models live there.

Set `KICAD_BIN` to the folder that holds `kicad-cli` when KiCad is installed outside the default folders.

## Usage

Run every test from the repository root:

```
python -m unittest discover -s td-deflect/sim -v
```

The 36 tests take about 70 seconds.

## Files

| File | Purpose |
| --- | --- |
| `test_deflect.py` | The tests and the limits they check. |
| `deflect_bench.py` | The test benches: supplies, the yoke and choke, the drive signals, and the transient analysis. It reads the timer settings, the vertical feed-forward constants, the scan lines and the presets from the firmware source. |
| `deflect_circuit.py` | Turns one sheet of the netlist into a SPICE circuit. |

## Tests

| Group | Checks |
| --- | --- |
| `BoardTests` | The dividers of the 12 V supply and the heater supply. The heater path through F3 to J3 and the standoff voltage of D17. The scales of the S voltage and the vertical current against the firmware. The supply voltage signal against the converter input. The four S capacitor select lines and the capacitance the presets select. |
| `HorizontalTests` | S voltage and scan current against the width duty. Retrace time and pulse against the yoke, the choke and C6. The pulse against the rating of Q2. The body diode of Q2 before its gate turns on. Cross conduction, voltage and high-side supply of the width half bridge. The width range of the desktop program. Voltage on the S capacitors and their switches. The S voltage and retrace signals to the microcontroller. |
| `VerticalTests` | Scan current against the setpoint for every preset. The effect of the supply voltage and of the yoke resistance on the scan current. The end of the vertical retrace against the blanked lines. The beam state during the retrace. The current in the filter inductors against their saturation rating. Sign, scale and range of the current signal. The scan fault with and without a yoke. |

No test is marked as an expected failure.

Seven tests are characterizations. They record a behavior listed under [Limits](#limits) and guard that record: the body diode step, the high-side supply at full duty, the smallest S capacitance, the supply voltage of the vertical stage (two tests), the filter inductors at 48 V, and the yoke resistance.

## Model

### Horizontal stage

The circuit holds every part of the root sheet: the width half bridge (Q1, Q3, U6), the output transistor Q2 with its driver U1, the retrace capacitor C6, the S capacitors with their switches (Q8 to Q11) and drivers, and the dividers to the microcontroller. The test bench adds the yoke between the two pins of J10 and the choke between the two pins of J7.

The bench drives the stage with the signals of the firmware. The output transistor turns off at the start of the line and on at half the line. The width half bridge runs once per line with the dead time of the timer setting, 329 ns. The B+ supply is a voltage source behind 0.5 ohms and the 8.2 uF output capacitor of the td-bplus-psu module.

Transistors are switches with the on-resistance, breakdown voltage and output capacitance of their datasheets, and a body diode. The gate drivers are behavioral. The model of the half bridge driver takes 200 uA from the high-side supply and stops driving below 8.5 V.

### Vertical stage

The circuit holds the output filter and the current sense parts of the `v_classd` sheet. The two legs of the bridge are voltage sources that carry the average voltage of each leg, line by line. The duty of each leg comes from a copy of the feed-forward calculation in `v_class_d.rs`, built from the constants in that file. The yoke is the one the firmware assumes, 10 mH and 10.2 ohms.

Dead time, switching loss and the high-side supplies of the vertical bridge are outside this model.

## Results

### Heater supply

U7 regulates its feedback pin to 1.0 V. R7 and R8 set the output.

| R7 | Output |
| --- | --- |
| 11 k (revision 0.3) | 12.0 V |
| 5.36 k | 6.36 V |

The heater is rated for 6.3 V, and D17 on the heater net has a standoff voltage of 6.5 V.

### Width

The yoke is 2 mH and 3 ohms, the choke 10 mH and 5 ohms, B+ 120 V, S capacitor setting 1.

| Width duty | S voltage | Scan current, peak to peak | Retrace pulse | B+ current |
| --- | --- | --- | --- | --- |
| 0.50 | 60.8 V | 1.72 A | 527 V | 15 mA |
| 0.75 | 91.8 V | 2.58 A | 799 V | 31 mA |
| 0.90 | 110.7 V | 3.11 A | 964 V | 42 mA |
| 0.95 | 117.0 V | 3.28 A | 1019 V | 46 mA |

The S voltage is B+ times the width duty, and the scan current and the retrace pulse follow it.

The high-side supply of U6 stays at 11.3 V at a duty of 0.95. At a duty of 1.0 the bootstrap capacitor never recharges and the supply falls to 8.4 V, where the driver model stops.

### Retrace

The scan supply (B+ times the width duty) is 100 V and the width duty 0.95.

| Yoke | C6 | Retrace time | Retrace pulse | Scan current, peak to peak | Scan supply at 80 % of the 1700 V rating |
| --- | --- | --- | --- | --- | --- |
| 1 mH, 1.5 ohms | 7.3 nF | 8.0 us | 1235 V | 6.23 A | 111 V |
| 2 mH, 3 ohms | 7.3 nF | 11.3 us | 895 V | 2.88 A | 156 V |
| 3 mH, 4.5 ohms | 7.3 nF | 13.6 us | 745 V | 1.81 A | 185 V |
| 1 mH, 1.5 ohms | 4.7 nF | 6.4 us | 1531 V | 6.24 A | 89 V |
| 2 mH, 3 ohms | 4.7 nF | 8.9 us | 1125 V | 2.96 A | 123 V |
| 3 mH, 4.5 ohms | 4.7 nF | 10.7 us | 944 V | 1.90 A | 146 V |

The retrace time is within 8 % of pi times the square root of L times C6, with L the yoke and the choke in parallel.

With the 2 mH yoke, a choke of 5 mH gives a pulse of 946 V and a choke current of -0.50 A to 0.57 A. A choke of 20 mH gives 871 V and -0.12 A to 0.16 A.

![Simulated waveforms of the horizontal stage](../images/sim-horizontal.png)

### Body diode of Q2

The retrace ends 11 us into the line and the gate of Q2 turns on at 32 us. Between the two, the yoke current flows through the body diode of Q2. The drain sits at -3.6 V and steps to -0.2 V when the gate turns on. The slope of the scan current changes by 1.2 % at that step, which is a step in the scan speed at the middle of the picture.

With the gate turned on at 30 % of the line, the drain is at -0.7 V by 35 % of the line and the retrace pulse is the same.

### S capacitors

The scan supply is 100 V, the yoke 2 mH and 3 ohms. The four presets use setting 1.

| Setting | Capacitance | S voltage | Highest voltage across an open switch | Scan current, peak to peak |
| --- | --- | --- | --- | --- |
| 0 | 922 nF | 84 V to 110 V | 0 V | 2.71 A |
| 8 | 866 nF | 83 V to 110 V | 27 V | 2.72 A |
| 4 | 802 nF | 81 V to 109 V | 34 V | 2.70 A |
| 12 | 746 nF | 80 V to 111 V | 36 V | 2.71 A |
| 2 | 702 nF | 79 V to 113 V | 45 V | 2.74 A |
| 10 | 646 nF | 76 V to 113 V | 46 V | 2.73 A |
| 6 | 582 nF | 74 V to 116 V | 49 V | 2.76 A |
| 14 | 526 nF | 71 V to 117 V | 51 V | 2.77 A |
| 1 | 452 nF | 66 V to 121 V | 63 V | 2.80 A |
| 9 | 396 nF | 61 V to 123 V | 68 V | 2.81 A |
| 5 | 332 nF | 52 V to 129 V | 78 V | 2.86 A |
| 13 | 276 nF | 41 V to 137 V | 95 V | 2.91 A |
| 3 | 232 nF | 27 V to 146 V | 118 V | 2.98 A |
| 11 | 176 nF | -3 V to 168 V | 170 V | 3.14 A |
| 7 | 112 nF | -101 V to 245 V | 345 V | 3.69 A |
| 15 | 56 nF | -216 V to 342 V | 550 V | 4.04 A |

The S capacitors are rated for 250 V and their switches for 500 V. At setting 15 the open switches reach the breakdown voltage of the model.

### Vertical scan

One field has 262 lines. The firmware blanks lines 0 to 19, scans lines 20 to 250, and returns the setpoint to the top at line 251.

| Preset | Supply | Scan current divided by the setpoint | Peak current in L501 and L502 | Last line more than 6 % off after the retrace |
| --- | --- | --- | --- | --- |
| Panasonic S901Y | 20 V | 0.967 | 2.91 A | 3 |
| Panasonic CTN-1061R | 20 V | 0.967 | 3.04 A | 6 |
| Realistic 16-108 | 20 V | 0.968 | 2.69 A | 2 |
| NEC KD-252 | 20 V | 0.968 | 2.68 A | 2 |
| Panasonic S901Y | 48 V | 2.32 | 6.98 A | 3 |
| Panasonic CTN-1061R | 48 V | 2.32 | 7.30 A | 6 |
| Realistic 16-108 | 48 V | 2.32 | 6.46 A | 2 |
| NEC KD-252 | 48 V | 2.32 | 6.43 A | 2 |

At 20 V the scan current stays within 3.5 % of the scan amplitude of the setpoint on every scanned line. The missing 3 % is the resistance of the two filter inductors and the sense resistor, which the feed-forward leaves out.

The feed-forward has no feedback from the measured current. With a yoke of 15.3 ohms in place of 10.2 ohms, the scan current is 0.65 times the current at 10.2 ohms on line 40 and 0.72 times on line 200.

The yoke current returns to the top over lines 251 to 257. The firmware keeps the beam off from line 251. That is a change made with this simulation, and before it the beam was on for lines 251 to 261.

With no yoke on J501, R509 carries no current and the scan fault of the firmware trips.

![Simulated vertical scan](../images/sim-vertical.png)

![Simulated filter inductor current at the vertical retrace](../images/sim-vertical-retrace.png)

## Limits

These are findings about revision 0.3 and its firmware that this work does not fix.

- The firmware calculates the vertical drive for a 20 V supply (`INPUT_VOLTAGE` in `v_class_d.rs`). The schematic feeds the vertical bridge from 48 V. At 48 V the scan current is 2.3 times the setpoint and the filter inductors peak at 6.4 A to 7.3 A at each retrace, against a saturation current of 3.5 A. The board has a divider for the supply voltage (R15, R16) that the firmware does not read.
- The vertical scan current depends on the yoke constants in `v_class_d.rs`. All four presets share one pair of constants.
- The gate of Q2 turns on at half the line, which leaves the body diode step described above.
- A width duty of 1.0 starves the high-side driver of the width half bridge. The desktop program limits the width to 0.5 to 0.95. The firmware accepts any value.
- With a 2 mH yoke at a scan supply of 100 V, S capacitor setting 15 puts 342 V on the S capacitors, rated for 250 V, and reaches the 500 V rating of the open switches. Setting 7 puts 345 V across the open switches.
- With the 7.3 nF of the schematic, a 1 mH yoke reaches 80 % of the rating of Q2 at a scan supply of 111 V.
- The schematic names Digi-Key part 495-3227-ND for C6 and the layout names 495-3231-ND.
- The comment at the dead time setting in `horizontal.rs` refers to 75 ohm gate resistors. R64 and R65 are 1 ohm.
- KiCad's design rule check reports 38 differences between the layout and the schematic, 22 thermal relief errors and 12 drill size errors on revision 0.3. The tests do not run that check.

## Assumptions

- The horizontal yoke and choke values are examples. The repository holds no measured yoke. The tests run on yokes of 1 mH, 2 mH and 3 mH with a time constant of 0.67 ms, and a choke of 10 mH with 5 ohms.
- The vertical yoke of 10 mH and 10.2 ohms comes from the constants in `v_class_d.rs`, which a comment assigns to the Realistic 16-108.
- The filter inductors are the Codaca CSAB1260A-101M: 0.16 ohms typical, saturation current 3.5 A typical for a 30 % drop in inductance. The model keeps their inductance constant above that current.
- Q2 has the on-resistance of the datasheet at a gate voltage of 15 V, 0.63 ohms at most. The board drives the gate with 12 V, and the datasheet has no table value for that voltage.
- The lockout of the half bridge driver model is at 8.5 V. The datasheet of the 2ED2101S06F gives 8.0 V falling and 8.9 V rising, typical.

## Unverified

The following items are not confirmed against a source.

- The Digi-Key number entered for the new R7, 311-5.36KCRCT-ND, follows the pattern of the other Yageo resistors on the board. The Digi-Key page for it was not readable. The part is Yageo RC0805FR-075K36L.
- Digi-Key part 495-3227-ND, named for C6 in the schematic, may be a 4.7 nF capacitor. The table under [Retrace](#retrace) shows both values for that reason.
- The td-bplus-psu module can reach about 257 V at the end of its trimmer range, by calculation from R39, RV1 and R40 with a feedback voltage of 1.6 V. Q1 and Q3 are rated for 250 V.
