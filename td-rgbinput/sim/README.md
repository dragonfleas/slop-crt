# td-rgbinput simulation

These tests check the electrical behavior of td-rgbinput and the match between its layout and its schematic.

The tests export the netlist from the KiCad schematic, build a SPICE circuit from it, and run that circuit in the ngspice library that ships with KiCad. A value changed in the schematic changes the test results with no other step.

## Requirements

- KiCad 10, for `kicad-cli` and the ngspice shared library.
- Python 3. The tests use the standard library only.

The tests were written against KiCad 10.0.9 and Python 3.15.

The tests look for `kicad-cli` on the `PATH` and in the default install folders. Set `KICAD_BIN` to the folder that holds `kicad-cli` when KiCad is installed elsewhere. Set `NGSPICE_LIB_DIR` when the ngspice library is in a different folder from `kicad-cli`.

## Usage

Run every test from the repository root:

```
python -m unittest discover -s td-rgbinput/sim -v
```

The 43 tests take about 40 seconds.

Run one group:

```
python -m unittest discover -s td-rgbinput/sim -k SupplyTests
```

Set `TD_RGBINPUT_SCHEMATIC` to the path of another `td-rgbinput.kicad_sch` to run the tests on a different revision. The layout tests read the `.kicad_pcb` file next to that schematic.

## Files

| File | Purpose |
| --- | --- |
| `test_board.py` | The tests and the limits they check. |
| `bench.py` | The test bench: video and sync sources, pot settings, neck board loads, and the three analyses (operating point, transient, AC). |
| `board.py` | Turns the netlist into a SPICE circuit. |
| `models.py` | Behavioral SPICE models of the parts on the board. |
| `kicad.py` | Netlist export and design rule check through `kicad-cli`. |
| `ngspice.py` | Runs a circuit in the ngspice shared library. |

## Tests

| Group | Checks |
| --- | --- |
| `ConnectorTests` | J2 against J5 of td-deflect and J3 against J1 of td-neck-294, both read from the other boards' schematics. Logic inputs are tied. The output amplifier supply is inside its rating. |
| `LayoutTests` | KiCad's design rule check: the layout has the parts and nets of the schematic, every connection is routed, and no rule is broken. |
| `SupplyTests` | Rail voltages, regulator and charge pump load at the pot settings that load them most, regulator headroom at a 10.8 V supply, regulator temperature rise, and the dissipation of R59. |
| `OutputStageTests` | Output gain, black level range, and the independence of gain, bias and channels. |
| `GainTests` | Gain range, trim range, channel matching, and bandwidth into each neck board load. |
| `BlankingTests` | Blank input levels for 3.3 V logic, and blanking with the input open. |
| `LineTests` | A full video line with sync: clamp timing, sync output levels, drive to the LM2406, and edge behavior. |
| `ClampTests` | 400 lines with a different DC offset on each channel and a 0.3 V step in the source level: the black level recovers and the picture height stays the same. |

`LayoutTests` leaves one finding out. The design rules ask for two thermal spokes on each ground pad, and 21 pads have one. The v1.1 layout has 24 such pads. Each pad is still connected to ground.

## Models

Each model in `models.py` implements the datasheet figures that the tests depend on. A model is linear inside the part's specified input and output ranges, and the tests check that every part stays inside those ranges. The header of `models.py` lists the datasheets.

The charge pumps are averaged models: an ideal inverter behind the output resistance from the datasheet. The models have no switching ripple.

## Results

Figures for v1.2, with the +12 V supply at 12.0 V unless stated.

| Quantity | Value |
| --- | --- |
| +5 V rail | 5.00 V |
| -5 V rail | -4.81 to -4.84 V |
| +3.3 V rail | 3.30 V |
| +5 V regulator load | 145 to 166 mA, and 208 mA with the maximum AD8337 quiescent current |
| +5 V regulator input | 9.5 to 9.8 V, and 7.7 V at a 10.8 V supply with the maximum quiescent current |
| +5 V regulator dissipation | 0.70 to 0.75 W |
| R59 dissipation | 0.32 to 0.45 W |
| -5 V load | 64 to 73 mA |
| Gain, input to output | 0.30 to 4.72 |
| Gain trim at mid gain | about 27 % up and down |
| Black level at the output | 0.01 to 2.12 V |
| Output when blanked | 0.015 V |
| Bandwidth into the LM2406 model | 52.8 MHz |
| Cathode swing on td-neck-294 | 74.2 V at black to 27.7 V at white, with both bias pots near mid travel |

The v1.1 files fail 23 checks. `SupplyTests` and `LineTests` stop during setup on v1.1, because that circuit has no 3.3 V rail and no sync separator outputs to measure.

## Assumptions

The items in this section are estimates. No datasheet or measurement backs them.

- The LM2406 on td-neck-294 is modeled with a 20 kilohm and 5 pF input, and its output limits are estimated.
- The transistor stage on td-neck-cr31 is modeled with a generic high voltage transistor. The 11.7 MHz bandwidth that the tests find into this load depends on that model.
- The AD8337 preamplifier's inverting input resistance and transimpedance are estimated.
- The circuit has no layout parasitics: no trace inductance, no stray capacitance, and no ground impedance.
- The tests use typical part values. The named corners are the pot settings, the 10.8 V supply, and the maximum AD8337 quiescent current.

No part of this board revision has been built or measured.
