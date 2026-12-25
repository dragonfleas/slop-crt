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

The 44 tests take about 50 seconds.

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
| `SupplyTests` | Rail voltages, regulator and charge pump load at the pot settings that load them most and with the maximum AD8337 quiescent current, regulator headroom at a 10.8 V supply, regulator temperature rise, and the dissipation of R59. |
| `OutputStageTests` | Output gain, black level range, the travel of the bias pots, and the independence of gain, bias and channels. |
| `GainTests` | Gain range, the travel of the gain pot, trim range, channel matching, and bandwidth into each neck board load. |
| `BufferTests` | A 1 mA load step on each bypassed control voltage: the op amp buffer settles within 60 microseconds and crosses its final value at most twice. |
| `BlankingTests` | Blank input levels for 3.3 V logic, and blanking with the input open. |
| `LineTests` | A full video line with sync: clamp timing, sync output levels, drive to the LM2406, and edge behavior. |
| `ClampTests` | 400 lines with a different DC offset on each channel and a 0.3 V step in the source level: the black level recovers and the picture height stays the same. |

`LayoutTests` leaves one finding out. The design rules ask for two thermal spokes on each ground pad, and 21 pads have one. The v1.1 layout has 24 such pads. Each pad is still connected to ground.

## Models

Each model in `models.py` implements the datasheet figures that the tests depend on. A model is linear inside the part's specified input and output ranges, and the tests check that every part stays inside those ranges.

The models use these datasheets:

| Maker | Datasheets |
| --- | --- |
| Analog Devices | AD8337 Rev. C, ADA4861-3 Rev. A, ADA4891-1/-2/-3/-4 Rev. F, ADP7104 Rev. I, ADP7142 Rev. A, MAX1719/MAX1720/MAX1721 19-1439 Rev 2 |
| Texas Instruments | TLV9152 SBOS986E, TLC272 SLOS091F, LMH1980 SNLS263A, LM2776 SNVSA56B |
| Nexperia | 2N7002NXBK, 74HC00/74HCT00 Rev. 9 |
| Diodes Incorporated | AP2205 DS41592 |

The charge pumps are averaged models: an ideal inverter behind the output resistance from the datasheet. The models have no switching ripple.

## Results

Figures for v1.2b, with the +12 V supply at 12.0 V unless stated.

| Quantity | Value |
| --- | --- |
| +5 V rail | 5.00 V |
| -5 V rail | -4.81 to -4.84 V |
| +3.3 V rail | 3.30 V |
| +5 V regulator load | 145 to 173 mA, and 215 mA with the maximum AD8337 quiescent current, against a 500 mA rating |
| +5 V regulator input | 9.9 to 10.2 V, and 8.2 V at a 10.8 V supply with the maximum quiescent current |
| +5 V regulator dissipation | 0.76 to 0.85 W, and 1.20 W at a 13.2 V supply with the maximum quiescent current |
| R59 dissipation | 0.25 to 0.36 W, and 0.55 W with the maximum quiescent current |
| -5 V load | 64 to 75 mA, and 96 mA with the maximum quiescent current |
| Gain, input to output | 0.34 to 4.71 |
| Gain pot travel | Every twentieth of the travel raises the gain by 15 %, apart from the first (11 %) and the last (4 %) |
| Gain trim at mid gain | 29 % down to 41 % up |
| Black level at the output | 0.01 to 2.86 V |
| Bias pot travel | Every tenth of RV2's travel raises the black level by 0.15 V, apart from the last (0.04 V) |
| Output when blanked | 0.021 V |
| Bandwidth into the LM2406 model | 52.8 MHz |
| Cathode swing on td-neck-294 | 74.2 V at black to 27.7 V at white, with both bias pots near mid travel |

The v1.2 files fail four tests: the regulator load, the travel of the gain pot, the travel of the bias pots, and the buffer settling at high pot settings, where the TLC272 output is at its limit.

The v1.1 files fail 19 tests and stop two more with errors. `SupplyTests` and `LineTests` stop during setup on v1.1, because that circuit has no 3.3 V rail and no sync separator outputs to measure.

## Assumptions

The items in this section are estimates. No datasheet or measurement backs them.

- The LM2406 on td-neck-294 is modeled with a 20 kilohm and 5 pF input, and its output limits are estimated.
- The transistor stage on td-neck-cr31 is modeled with a generic high voltage transistor. The 11.7 MHz bandwidth that the tests find into this load depends on that model.
- The AD8337 preamplifier's inverting input resistance and transimpedance are estimated.
- The circuit has no layout parasitics: no trace inductance, no stray capacitance, and no ground impedance.
- The tests use typical part values. The named corners are the pot settings, the 10.8 V and 13.2 V supplies, and the maximum AD8337 quiescent current.
- The TLV9152 model uses the datasheet's open loop output impedance of 525 ohms at every frequency. The buffer settling result holds in simulation from half to twice that value.

No part of this board revision has been built or measured.
