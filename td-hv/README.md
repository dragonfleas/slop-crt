**td-hv** is the high-voltage board. It drives the flyback transformer of the Wells-Gardner K7000 arcade monitor, part 053X0528-001, as a supply that is separate from horizontal deflection. The flyback also provides the focus and screen voltages.

The design files are at revision 2.2. This fork has not built or measured the board. A simulation checks the board as drawn, and [sim/README.md](sim/README.md) describes it. Revision 2.2 fixes five faults that the simulation found in revision 2.1, listed under [Changes](#changes).

High voltage work on this board is lethal, and a tube emits X-rays when its high voltage is set too high. Bench work uses a dummy load and a high-voltage probe before any tube is connected.

[BRINGUP.md](BRINGUP.md) gives the order of work for the first power-up, with the reading that the simulation expects at each step.

## Output stage

Q12 is a 1700 V silicon carbide MOSFET that switches pin 1 of the flyback primary to ground. Pin 2 of the primary connects to the HT supply. C24 (4700 pF) is the retrace capacitor. R6 and C5 damp the switch node.

The stage works like a horizontal output stage with no yoke:

1. While Q12 is on, the primary current rises at a rate set by the supply voltage.
2. When Q12 turns off, the primary and C24 ring for half a cycle. The drain rises to several times the supply voltage in a pulse about 16 us wide. The high-voltage winding steps the pulse up, and the rectifier inside the flyback charges the tube.
3. After the pulse, the body diode of Q12 conducts and the remaining energy returns to the supply. Q12 turns on again during this interval, with no voltage across it.

In simulation the pulse peaks at about 6 times the supply voltage at a 15.7 kHz line rate.

## Drive

The microcontroller on td-deflect sends one `EHT_PWM` pulse per line, and the firmware sets the on-time from the line period. It allows 19 us for the flyback pulse and keeps Q12 on for three quarters of the rest of the line, which is 33.4 us at 15.734 kHz. U13 drives the gate of Q12.

The signal reaches U1 through the capacitor C10 (6.8 nF), so U1 sees the edges of `EHT_PWM` and no steady level. R33 (10k) discharges C10 during the on-time, and D5 returns the charge at the falling edge. With an `EHT_PWM` signal that stays high, the on-time ends by itself, 41 us to 111 us after the rising edge. The spread comes from the input threshold of U1. R33 also holds the drive off while the cable is unplugged.

The firmware runs the drive in four states:

1. Waiting. The switch stays off until `HV_PROTECT` has been high for 250 ms. A pull-down on the microcontroller pin makes an unplugged td-hv read as tripped.
2. Starting. The on-time rises from zero to its full value over 0.5 s, which holds the overshoot of the flyback pulse to about 2 % for a 2.5 nF tube in simulation.
3. Running.
4. Tripped. `HV_PROTECT` low on 4 lines in a row stops the drive until the microcontroller resets.

U1 is a 74HC132 with Schmitt inputs. Gates D and C pass the drive while `HV_PROTECT` is high. Gates A and B form the protection latch.

## Primary supply

HT arrives from td-deflect through the fuse F1 (400 mA). A half bridge (Q1, Q2 and the driver U4) sits between HT and pin 2 of the flyback, under the control of `HV_HI` and `HV_LO`. JP1 bypasses the half bridge.

- With JP1 closed, pin 2 sits at HT and the high voltage follows the HT voltage and the line period.
- With JP1 open, the firmware regulates the high voltage through the half bridge.

## Regulation

The half bridge has no inductor and no filter capacitor behind it, so it cannot make a lower supply voltage for the flyback. The firmware uses it as a switch on the primary instead.

Once per line, Q1 connects pin 2 to HT for a window. The window ends 0.5 us before Q12 turns off. For the rest of the line, which includes the flyback pulse, Q2 holds pin 2 at ground. Between the windows the primary current circulates through Q2 and Q12 and keeps its value. The current at the end of the window sets the flyback pulse, so the high voltage is proportional to the length of the window.

![Simulated waveforms of the half bridge, Q12 and the flyback over two lines with a 35 us window](images/regulation-waveforms.png)

The figure shows a simulation with a 35 us window at HT 200 V. After the flyback pulse the current is negative and flows through Q2 and the body diode of Q12 until the next window starts.

| Window at HT 200 V | 10 us | 20 us | 30 us | 40 us | 44.1 us | JP1 closed |
| --- | --- | --- | --- | --- | --- | --- |
| High voltage in simulation | 5.8 kV | 11.4 kV | 17.0 kV | 22.5 kV | 24.7 kV | 26.5 kV |
| High voltage with the turns ratio of the HR 7717 catalog | 7.7 kV | 15.0 kV | 22.3 kV | 29.6 kV | 32.5 kV | 34.8 kV |

The longest window is the line period less the 19 us that the firmware allows for the flyback pulse and the 0.5 us lead. That is 44.1 us at 15.734 kHz, and it gives 93 % of the voltage of a closed JP1.

The high-voltage winding of the flyback has no measured turns ratio. The first row uses an assumed ratio of 28. The second row uses 37, which the figures of the [HR 7717 catalog](#supported-flybacks) imply, as [Inference](#inference) describes. A real part can give either voltage or one between them, so a high-voltage probe is the only reading of the anode voltage. Regulation therefore needs an HT voltage above the one that suits the tube with JP1 closed: about 10 % for the window limit, plus the drop of the flyback under beam load.

Timer 15 of the microcontroller drives `HV_HI` and `HV_LO` as one complementary output pair. The timer hardware inserts a dead time of 200 ns between the two signals.

`EHT_VOLTAGE_DIVIDER` is the feedback. Under beam load it falls in proportion to the anode voltage. `EHT_TERTIARY_WINDING` rises under the same load, by 6 % at 1.5 mA in simulation while the anode falls by 3 %, so it cannot serve as feedback.

The target is `hv_target_volts` in the tube configuration, in volts at the `EHT_VOLTAGE_DIVIDER` pin. The desktop app has a field for it. The default of zero turns regulation off.

The firmware refuses a target above 3.0 V. The microcontroller reads the pin up to 3.3 V, so a higher target could never read as reached, and the regulator would hold its longest window. With the 300 megohm divider that the simulation assumes, 3.0 V stands for 19 kV. A tube that needs more takes a lower value for R7.

The regulator has six states, and the desktop app shows the state, the window and the divider voltage:

| State | Half bridge | Meaning |
| --- | --- | --- |
| Off | Both transistors off | No target is set, or the drive is waiting or tripped. |
| Probing | Both transistors off | The drive ramps up and then runs for 100 ms while the firmware checks that no high voltage appears. |
| Bypassed | Both transistors off | High voltage appeared during the probe, which means JP1 is closed. The board runs without regulation until the drive starts again. |
| Regulating | Switching | The window follows the divider voltage. |
| Failed | Both transistors off | The window reached half its limit and the divider voltage stayed below a quarter of the target. The bridge stays off until the drive starts again. |
| Refused | Both transistors off | The target is above 3.0 V. The board makes no high voltage until the target is lower. A lower target starts with a new probe and a window of zero. |

The probe exists because Q2 would short HT to ground through a closed JP1. With JP1 open and the bridge off, the board makes no high voltage: the winding signal reads 0.00 V and the divider reads 0.03 V in simulation. With JP1 closed, the winding signal reads 0.81 V at HT 100 V and more at a higher supply. The firmware treats a winding signal above 0.2 V, or a divider voltage above a quarter of the target, as a closed jumper.

While regulating, the firmware changes the window once per line by 20 times the relative error per second, as a share of the longest window. Two limits apply:

- The window grows by its full range in 0.5 s at most. This is the start ramp of a regulated board.
- An anode voltage above the target counts as an error of 1 % at most. A tube without beam current discharges only through the focus and screen divider, which takes about a second, and a window that followed the full error down would be too short when the beam returns.

A trip of `HV_PROTECT` turns the half bridge off together with the drive. A firmware panic releases both signals, and R10 and R11 (10k) pull them low.

The steps to set the target, which this fork has not run on hardware:

1. Close JP1 and leave the target at zero.
2. Set HT so that a high-voltage probe on the anode reads the voltage the tube needs.
3. Read the divider voltage in the desktop app.
4. Remove the power, open JP1 and raise HT by 15 % or more.
5. Enter the divider voltage as the target.

## Protection

The detector follows the flyback pulse. Pin 6 of the flyback carries the pulse at 0.164 times the primary voltage. R14 and R19 divide it by 32, and D3 rectifies it into C4. In simulation the detector level is 1.86 V at HT 100 V, 2.31 V at 123 V and 3.83 V at 200 V.

U2 compares the detector level with a threshold from RV1, which spans 0 V to 6 V. A level above the threshold sets the latch in U1. The latch blocks the drive, holds `HV_PROTECT` low and lights D1 until the power is removed. R20 and C11 clear the latch at power-on. The latch cannot block the drive during that reset, which lasts 42 ms to 126 ms, and the 250 ms wait of the firmware covers it.

In simulation a trip follows a step of HT from 123 V to 200 V within 0.14 ms, with RV1 at 2.76 V.

The detector reads the pulse and has no reading of the anode voltage. The 2.31 V at HT 123 V stands for 16.3 kV with the assumed turns ratio of the high-voltage winding and for 21.5 kV with the ratio of the HR 7717 catalog.

## Beam current limit

The firmware limits the beam current that `BEAM_CURRENT` reports. It filters the reading with a time constant of 0.5 s and compares it with `beam_limit_ma` in the tube configuration. The default is 1.5 mA, the desktop app has a field for it, and zero turns the limit off.

| State | Action | Entered when |
| --- | --- | --- |
| Clear | None | |
| Blanked | The video is blanked | The filtered current exceeds the limit. Twice the limit takes 0.35 s, and 10 % above the limit takes 1.2 s. |
| Stopped | The video is blanked and the drive stops as on a trip | The video has been blanked for 1 s or more and the filtered current exceeds the limit. Blanking did not remove the beam. |

Both states hold until the microcontroller resets. A limit of zero releases the Blanked state. The firmware ignores the reading while the drive is waiting or tripped.

The chassis has no control over the video gain, so blanking is the only step below a stop.

The reading includes the current of the focus and screen divider, which is 0.04 mA to 0.09 mA in simulation. At a beam of 1.5 mA the firmware reads 1.53 mA to 1.59 mA.

## Sense signals

- `EHT_TERTIARY_WINDING` is a second detector on pin 6, made of R16, R17, D4 and C7. R105 and R106 halve its level. It reads 0.81 V at HT 100 V, 1.01 V at 123 V and 1.68 V at 200 V in simulation.
- `BEAM_CURRENT` is the voltage on pin 8, the low end of the high-voltage winding. The beam current flows from +3.3 V through R8 (1k) into pin 8, so the signal is 3.3 V minus 1 V per mA. C6 filters it, D6 keeps it above ground, and R21 (10k) limits the current into the microcontroller pin. The current of the focus and screen divider also flows through R8. The signal reads 3.2 V with no beam, 2.71 V at 0.5 mA and 1.72 V at 1.5 mA in simulation. The firmware reports its mean over each field in the stats, and the desktop app shows it. The [beam current limit](#beam-current-limit) acts on it.
- `EHT_FLYBACK_VOLTAGE` is the drain voltage of Q12 divided by 1001.
- `EHT_FLYBACK_CURRENT` is the voltage across R36 (10 milliohms) in the source of Q12.
- `EHT_VOLTAGE_DIVIDER` is the voltage across R7 (47k), which carries the current of the focus and screen divider. It is the feedback of the regulator.

## Flyback

The pin functions in the K7000 come from the schematic in the [K7000 service manual](https://www.arcade-museum.com/manuals-videogames/W/Wells-Gardner-Service-Manual-For-K7000--163000103.pdf). The turns ratios are the square root of each winding's inductance over the primary inductance. The flyback sheet of the schematic records those inductances.

| Pin | Winding | Ratio to the primary | K7000 | td-hv |
| --- | --- | --- | --- | --- |
| 1 | Primary, switched end | | Horizontal output transistor | Drain of Q12, C24 |
| 2 | Primary, supply end | 1 | B+ (123 V) | HT through JP1 or the half bridge |
| 3 | Common of the tapped winding 4-5-3-6 | | Ground | Ground |
| 4 | Tap | 0.212 | Rectifier of the +24 V supply | R15, unpopulated |
| 5 | Tap | 0.114 | Rectifier of the +12 V supply | R13, unpopulated |
| 6 | End of the tapped winding | 0.164 | Unused | R14 to the protection detector, R16 to `EHT_TERTIARY_WINDING` |
| 7 | Return of the focus and screen divider, common of the winding 10-9-7 | | Ground | R7 (47k) to ground, `EHT_VOLTAGE_DIVIDER` |
| 8 | Low end of the high-voltage winding | | 1k to +12 V | R8 (1k) to +3.3 V, `BEAM_CURRENT` through R21 |
| 9 | Tap | 0.028 | Tube heater | Unconnected |
| 10 | End of the winding 10-9-7 | 0.153 | Pulse for horizontal AFC and blanking | Unconnected |

The inductances of pin pairs on the flyback sheet give the sense of the windings. Pins 4 and 5 are wound in the same sense from pin 3, and pin 6 in the opposite sense. Pins 9 and 10 share a sense from pin 7. The symbol draws both windings in that order.

## Supported flybacks

The board is drawn for the flyback of the Wells-built K7000 and for the parts that replace it.

| Part | Kind | Notes |
| --- | --- | --- |
| 053X0528-001 | Wells-Gardner part number | T1 in the parts list of the [K7000 service manual](https://archive.org/details/wells-gardner-k7000-service-manual), which covers the 9K7700, 13K7800, 19K7600 and 19K7900 series. A supplier listing, quoted in a [forum thread](https://forums.arcade-museum.com/threads/flyback-not-the-same.476879/), names the same part for the K70xx, K76xx and K79xx (19 inch), K71xx (25 inch), K77xx (9 inch) and K78xx (13 inch) series. |
| TLF09-04 | Marking on some original parts | Named by a [supplier listing](https://www.arcadepartsandrepair.com/store/monitors/monitor-flybacks/053x0528-001-wells-gardner-k7000-series-flyback/) as the part its replacement stands in for. |
| HR 7717 | Replacement by HR Diemen | The [catalog page](https://web.archive.org/web/20260103140238/https://www.hrdiemen.com/reparation/flyback/model/7717) lists it for the Wells-Gardner K 7000, and the [winding diagram](https://web.archive.org/web/20260103135048/https://www.hrdiemen.com/reparation/flyback/scheme/7717) gives the pins. |
| Replacements sold as 053X0528-001 | Replacement | On sale at [Arcade Parts and Repair](https://www.arcadepartsandrepair.com/store/monitors/monitor-flybacks/053x0528-001-wells-gardner-k7000-series-flyback/) on 2026-12-25. That supplier has not tested the part in the medium-resolution K7000 chassis. |

The K7000A chassis, which Zenith built, takes a different flyback: Wells-Gardner 053X0605-001, Zenith 95-4149 and A-15945. Forum posts report that the 053X0528-001 fits that chassis neither mechanically nor electrically, and that no replacement is made ([part numbers](https://forum.arcadecontrols.com/index.php/topic,156848.0.html), [description](https://forum.arcadecontrols.com/index.php/topic,32784.0.html)). This board does not cover it.

The winding diagram of the HR 7717 agrees with this board on three points:

- The windings are 1-2, 6-3-5-4 and 10-9-7, as the pin pair inductances on the flyback sheet show. The schematic in the K7000 manual draws them as 1-2, 3-4-6 and 5-7-9-10, and a [forum post](https://forums.arcade-museum.com/threads/k7000-flyback-schematic.391353/) reports the same difference between that schematic and a real part.
- Pin 6 carries a positive pulse, and pins 4 and 5 carry a negative pulse. Both detectors of this board need the positive pulse on pin 6.
- The diagram gives 150 Vpp on pin 6, 100 Vpp on pin 5 and 200 Vpp on pin 4. The turns ratios of this board's flyback sheet give 143 and 186 for a pin 5 at 100.

The diagram also shows a positive pulse on pins 9 and 10, of 25 Vpp and 140 Vpp, where the turns ratios give 24 and 134. The winding 10-9-7 therefore has the sense of pin 6, and the symbol carries a dot on pin 10. The focus and screen divider returns to pin 7, and pin 8 is the low end of the high-voltage winding.

No source for an original part gives its pin voltages. The comparison above is between this board's measured replacement part and the HR 7717 diagram.

## Connector

J1 connects to J9 of td-deflect with a straight cable.

| J1 pin | Signal | Direction | Scale |
| --- | --- | --- | --- |
| 1 | +12 V | In | |
| 2, 4 | Ground | | |
| 3 | HT | In | |
| 5 | `EHT_PWM` | In | 3.3 V logic, high turns Q12 on |
| 6 | `HV_HI` | In | 3.3 V logic, high turns Q1 on. Timer 15 channel 1 |
| 7 | `HV_LO` | In | 3.3 V logic, high turns Q2 on. Timer 15 channel 1, complementary output |
| 8 | `HV_PROTECT` | Out | Low from a trip until the power is removed |
| 9 | `EHT_TERTIARY_WINDING` | Out | Flyback pulse on pin 6, 1.01 V at HT 123 V |
| 10 | `EHT_FLYBACK_VOLTAGE` | Out | Drain voltage divided by 1001 |
| 11 | `BEAM_CURRENT` | Out | 3.3 V minus 1 V per mA |
| 12 | `EHT_VOLTAGE_DIVIDER` | Out | 47 mV per uA of divider current |
| 13 | `EHT_FLYBACK_CURRENT` | Out | 10 mV per A in Q12 |
| 14 | Unconnected | | |

## Ordering

[BOM.md](BOM.md) lists a manufacturer part number and a Digi-Key number for every fitted part. It also lists the parts that stay unfitted, the parts for the cables, and notes on stock and substitutes. The numbers were read on 2026-12-25, and stock changes.

`tools/fab.py` checks the board and writes the files for an order into `td-hv/fab`, which git ignores. Run it from the repository root:

```
python tools/fab.py td-hv
```

| File | Use |
| --- | --- |
| `td-hv-2.2-gerbers.zip` | Gerber and drill files for the board house |
| `td-hv-2.2-positions.csv` | Part positions for assembly |
| `td-hv-2.2-bom.csv` | The parts table of `BOM.md` |
| `td-hv-2.2-digikey.csv` | Quantity and number of each part and accessory, for the list upload at Digi-Key. `--boards 3` multiplies the quantities by three. |

The board has two layers, measures 90 mm by 71 mm and is 1.6 mm thick in the board file. The smallest track is 0.25 mm wide and the smallest clearance is 0.2 mm.

The script stops when a fitted part has no part number, when the layout differs from the schematic, or when the layout breaks a design rule. It needs KiCad 10 and Python 3, set up as [sim/README.md](sim/README.md) describes. It also rewrites `BOM.md`, and a test in `tools/test_fab.py` fails when that file is out of date.

The flyback comes from another source, and [Supported flybacks](#supported-flybacks) lists the parts. Three notes in `BOM.md` matter before an order: the DC rating of F1, the land pattern of R36, and the stock of U4 and U7.

## Changes

Revision 2.2 answers five faults that the simulation found in revision 2.1.

| Fault in revision 2.1 | Revision 2.2 |
| --- | --- |
| D3 and D4, rated for 30 V, saw 56 V to 244 V in reverse on each flyback pulse. | The dividers R14, R19 and R16, R17 sit ahead of the diodes. The reverse voltage is 4.8 V at HT 200 V. |
| `BEAM_CURRENT` went to -1 V per mA on a microcontroller pin with a lower limit of -0.3 V. | R8 returns pin 8 to +3.3 V, as the K7000 returns it to +12 V. D6 and R21 protect the pin. |
| The protection detector rectified pin 5 during the on-time and followed the supply voltage only. | Both detectors rectify the flyback pulse on pin 6. A smaller retrace capacitor raises the detector level with the pulse. |
| A trip released the drive in the middle of a flyback pulse. | The latch in U1 holds the drive off until the power is removed. |
| `EHT_PWM` stuck high kept Q12 on until F1 opened. | C10 passes edges only, and a stuck signal costs one long pulse. |

Parts that differ from revision 2.1:

| Ref | Revision 2.1 | Revision 2.2 |
| --- | --- | --- |
| U1 | 74HC00 | 74HC132, with the gates reassigned |
| R13, R15, R9 | 10k, 1k, 1k | Unpopulated |
| R14, R16 | Unpopulated | 47k |
| R19, R17 | Unpopulated | 1.5k |
| R12 | 1k | 330k |
| C4 | 0.1 uF | 10 nF |
| R105, R106 | 22k, 1k | 47k, 47k |
| C6 | 0.01 uF | 1 uF |
| R8 | 1k to ground | 1k to +3.3 V |
| C10 | | 6.8 nF NP0, 0805 |
| C11 | | 1 uF, 0805 |
| R20, R21 | | 100k, 10k, 0805 |
| D5, D6 | | BAT54A |
| Q2 | BSZ42DN25NS3 | BSC16DN25NS3, the part of Q1. The BSZ42DN25NS3 has a 3.3 mm package, and the layout has the 5 mm by 6 mm footprint of Q1 at Q2. |

![Half bridge with the earlier part name at Q2 beside the BSC16DN25NS3](images/schematic-q2-v2.2.png)

TP6 moves to the connector side of R21. The board outline, the connector and the mounting holes are the same.

![Drive and protection logic, revision 2.1 above revision 2.2](images/schematic-logic-v2.2.png)

![Detectors and beam current sense, revision 2.1 above revision 2.2](images/schematic-sense-v2.2.png)

![Layout around J1, U1 and the beam current sense, revision 2.1 beside revision 2.2](images/layout-v2.2.png)

## Limits

- RV1 has no calibrated setting. The detector level at a given high voltage depends on the flyback, and the four flyback models give 1.88 V to 2.32 V at HT 123 V, for a high voltage of 13.8 kV to 21.5 kV. One volt at the detector stands for 6.7 kV to 9.3 kV. The threshold is set on the bench with a high-voltage probe.
- With JP1 closed and the turns ratio of the HR 7717 catalog, the simulation gives 26.1 kV at HT 150 V and 34.8 kV at HT 200 V. A first start with JP1 closed begins at a low HT voltage, with a high-voltage probe on the anode.
- A stuck `EHT_PWM` signal costs one on-time of 41 us to 111 us, against 33.4 us in normal operation. The flyback pulse that follows is higher. At HT 123 V the drain reaches 840 V to 1460 V, and the high voltage rises by 4 % to 44 % for that pulse in a model with a 100 pF tube. Above about HT 140 V, a gate with the lowest thresholds lets the drain reach the 1700 V rating of Q12. The datasheet of Q12 gives no avalanche rating.
- With C24 open, the protection trips after about 15 lines. The drain reaches 1700 V on those lines.
- The default beam current limit of 1.5 mA is the highest beam current that the simulation covers. It is no rating of a tube or of the flyback. At 1.5 mA and HT 200 V the flyback pulse reaches 1354 V, which is 80 % of the rating of Q12, and the HT current is 281 mA.
- The beam current limit latches. A picture that exceeds it stays blanked until a reset.
- The flyback models lose 2 % to 59 % of the high voltage at 1.5 mA with JP1 closed. The largest loss is at HT 100 V in the model with the turns ratio of the HR 7717 catalog.
- The firmware expects revision 2.2. On revision 2.1 the comparator releases `HV_PROTECT` within a line, which the firmware can miss, and `BEAM_CURRENT` reads as 3.3 mA.
- With JP1 closed, Q12 closes on up to twice the HT voltage while the tube charges, because no energy returns from the flyback. This lasts for the start, with and without the ramp. A regulated start closes Q12 on 8 V or less.
- With a window of 10 us or more, Q1, Q2 and Q12 close at zero volts in simulation. With a 5 us window Q1 closes on 56 V to 60 V.
- With JP1 closed, the board has no regulation. The flyback pulse follows the HT voltage and the line period. An on-time between 25 us and 40 us gives the same pulse, so the firmware cannot regulate with the on-time.
- The regulator holds a voltage at the `EHT_VOLTAGE_DIVIDER` pin. The high voltage that belongs to it comes from a measurement with a high-voltage probe.
- The microcontroller reads `EHT_VOLTAGE_DIVIDER` up to 3.3 V. The flyback models give 3.9 V at 24.7 kV and 3.3 V at 21 kV. A board whose divider reads above 3.3 V at the wanted high voltage needs a lower value for R7.
- The regulator is slower than the tube. A step in beam current moves the high voltage by the full drop of the flyback first, and the regulator removes the error within 0.3 s. After the beam current falls, the high voltage stays above the target until the tube has discharged.
- The firmware looks for a closed JP1 at each start of the drive only. Closing JP1 while the half bridge switches shorts HT to ground through Q2 until F1 opens.
- At HT 200 V the half bridge transistors, rated for 250 V, carry 80 % of their rating.
- The pulse shrinks as the line rate rises: 6.0 times the supply at 15.7 kHz, 3.6 times at 24 kHz and 2.3 times at 31.5 kHz in the nominal flyback model. The high voltage falls with it unless HT rises.
- Q12 turns on at zero volts up to 24 kHz in every flyback model. At 31.5 kHz the pulse takes half the line period. The nominal model turns on with 32 V across Q12 there, and the model with winding capacitance with 123 V. At 38 kHz the nominal model turns on with 152 V.
- The firmware accepts line rates from 15.5 kHz to 16 kHz only.
- The scale of `EHT_VOLTAGE_DIVIDER` in volts per kilovolt depends on the resistance of the focus and screen divider, which is not recorded.
- F1 is a Schurter UMZ 250, rated to break 250 V AC and 125 V DC. HT reaches 200 V DC, so above 125 V the fuse works outside its DC rating.
- The layout carries the part values of the schematic. The schematic names the IMBF170R650M1 for Q12 and the BSC16DN25NS3 for Q1 and Q2.

## Inference

The statements in this section are reasoning from the recorded inductances and the K7000 manual. No measurement backs them.

- Pins 4 and 5 are positive while Q12 is on, and pin 6 is positive during the flyback pulse. At the K7000's 123 V supply, the turns ratios give 26 V on pin 4 and 14 V on pin 5 while the supply is across the primary. Those voltages fit the +24 V and +12 V supplies that the K7000 rectifies from these pins. The dots on the symbol follow this reading. Both detectors of revision 2.2 depend on the sense of pin 6. With the opposite sense they would read the on-time voltage, about a fifth of the expected level. The winding diagram of the HR 7717 shows this sense, as [Supported flybacks](#supported-flybacks) describes. A scope on pin 6 at a low HT voltage confirms it for the part in hand before the first run with a tube.
- The sense of the winding 10-9-7, and the dot on pin 10 of the symbol, come from the HR 7717 diagram alone.
- The HR 7717 catalog page gives 25.2 in a column headed MAT, which reads as an anode voltage of 25.2 kV. The tap voltages of the diagram and the turns ratios of this board put the primary pulse at 880 V to 940 V. The anode voltage would then be 27 to 29 times the pulse. The simulation gives 22 times, from its assumed turns ratio of 28, and 27 to 29 times with a ratio of 34 to 37. One flyback model of the simulation uses 37. If the catalog figures hold, the real flyback gives 20 % to 30 % more high voltage than the assumed ratio at the same pulse, and 25.2 kV needs a pulse of about 900 V. With JP1 closed that is an HT voltage of 145 V to 160 V.
- The K7000 manual states a B+ of 123 V. Forum posts give 130 V for the 25 inch chassis. The manual gives no anode voltage and no X-ray limit in kilovolts. Its hold-down circuit watches the +12 V supply that pin 5 feeds, and the threshold is a trimmer setting.
- The K7000 manual calls the +12 V supply flyback pulse derived. The tap voltages fit rectification during the scan, as the first item of this section describes: 14 V on pin 5 during the scan against a pulse of about 85 V.
- The turns ratio of the high-voltage winding is unknown. The simulation assumes 28, and one model version uses 37.
- The regulator's gain and limits come from a model of the flyback and tube as a source resistance of 0.4 to 3 megohms, a tube capacitance of 1 to 4 nF and a 300 megohm divider. The values of a real K7000 flyback and tube are unknown. A flyback with a higher source resistance or a larger tube responds more slowly, and the high voltage could then overshoot the target at a start.
