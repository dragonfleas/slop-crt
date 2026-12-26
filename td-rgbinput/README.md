**td-rgbinput** is the RGB analog path of the chassis. It sits between the RGB input and the video amplifier on the neck board, and it provides the color controls. It also separates sync for td-deflect. The current revision is 1.2b.

Consumer sets use an integrated RGB amplifier IC for this job, and none of those ICs are still in production. This board uses amplifier parts that are in production.

Revision 1.2b exists as design files. It has not been built or measured. Simulation checks its behavior, and [sim/README.md](sim/README.md) describes those checks and their results.

## Signal path

The three channels are the same circuit.

1. A DIP switch connects a 75 ohm termination. The input is divided by 1k and 270 ohms, then AC coupled through 1 uF.
2. A 2N7002 connects the coupled signal to the black level reference during the back porch of every line. This clamp restores the DC level. JP1 ties the black level reference to ground.
3. An AD8337 voltage controlled amplifier sets the gain. Its gain pin receives the buffered global gain voltage through 8.2k and the channel's buffered trim voltage through 33k, with 1.2k to ground.
4. A resistor adder mixes the amplified signal with the buffered global bias and the buffered channel bias. A second 2N7002 pulls this node to ground while the picture is blanked.
5. One section of an ADA4891-3 amplifies the result by 2 and drives the neck board through 47 ohms.

The global gain and bias voltages are buffered by a TLV9152 with a 0.1 uF capacitor at each output, which keeps the high frequency response of the channels intact. Three more TLV9152s buffer the trim and bias voltages of the channels.

## Sync and blanking

An LMH1980 separates sync from the signal on the horizontal sync input. Its horizontal sync, vertical sync and field outputs go to td-deflect as 3.3 V logic. Its back porch pulse drives the clamps through one gate of a 74HCT00. The vertical sync input also passes straight through to td-deflect.

td-deflect drives the blank input high to show the picture. A 10k resistor pulls the input low, so the picture is blanked while the input is open.

## Power

td-deflect supplies +12 V on J2.

| Rail | Source | Use |
| --- | --- | --- |
| +5 V | ADP7104 regulator, fed through R59 (12 ohms, 1 W) | Amplifiers, logic, pots |
| -5 V | LM2776 charge pump from +5 V | AD8337, TLV9152, gain pots |
| +3.3 V | AP2205 regulator from +12 V | LMH1980 |

The +5 V regulator is rated for 500 mA. It carries 145 to 173 mA with typical parts, and 215 mA with all three AD8337s at their maximum quiescent current and the bias pots at maximum. R59 takes about 0.3 W of the drop from 12 V to 5 V, which leaves about 0.8 W in the regulator.

## Connectors

J5 is the VGA input. An AT24CS01 EEPROM sits on its DDC lines. J1 carries the same signals on a header.

| J1 pin | Signal |
| --- | --- |
| 1 | Red |
| 2 | Green |
| 3 | Blue |
| 4 | Ground |
| 5 | Horizontal or composite sync |
| 6 | Vertical sync |

J2 connects to J5 of td-deflect v0.3 with a straight cable.

| J2 pin | Signal | Direction |
| --- | --- | --- |
| 1 | Ground | |
| 2 | +12 V | In |
| 3 | Vertical sync from the input connector | Out |
| 4 | Separated horizontal sync | Out |
| 5 | Separated field (odd or even) | Out |
| 6 | Separated vertical sync | Out |
| 7 | Blank, low blanks the picture | In |

J3 connects to J1 of td-neck-294 with a straight cable.

| J3 pin | Signal |
| --- | --- |
| 1 | +12 V |
| 2 | Red |
| 3 | Green |
| 4 | Blue |
| 5, 6 | Ground |

## Controls

| Control | Function | Simulated range |
| --- | --- | --- |
| RV1 | Gain, all channels | 0.34 to 4.71 from input to output |
| RV2 | Bias, all channels | Black level of 0.01 to 2.86 V at the output, with the channel bias pots at the same setting |
| RV4, RV6, RV8 | Gain trim for red, green, blue | 29 % down to 41 % up at mid gain, which is 3 dB each way |
| RV5, RV7, RV9 | Bias for red, green, blue | |
| SW1 | 75 ohm termination for red, green, blue and horizontal sync | |

## Ordering

[BOM.md](BOM.md) lists a manufacturer part number and a Digi-Key number for every fitted part. It also lists the parts that stay unfitted, the parts for the cables, and notes on stock and substitutes. The numbers were read on 2026-12-25, and stock changes.

`tools/fab.py` checks the board and writes the files for an order into `td-rgbinput/fab`, which git ignores. Run it from the repository root:

```
python tools/fab.py td-rgbinput
```

| File | Use |
| --- | --- |
| `td-rgbinput-1.2b-gerbers.zip` | Gerber and drill files for the board house |
| `td-rgbinput-1.2b-positions.csv` | Part positions for assembly |
| `td-rgbinput-1.2b-bom.csv` | The parts table of `BOM.md` |
| `td-rgbinput-1.2b-digikey.csv` | Quantity and number of each part and accessory, for the list upload at Digi-Key. `--boards 3` multiplies the quantities by three. |

The board has two layers, measures 165 mm by 50 mm and is 1.6 mm thick in the board file. The smallest track is 0.25 mm wide and the smallest clearance is 0.15 mm.

The script stops when a fitted part has no part number, when the layout differs from the schematic, or when the layout breaks a design rule. It needs KiCad 10 and Python 3, set up as [sim/README.md](sim/README.md) describes. It also rewrites `BOM.md`, and a test in `tools/test_fab.py` fails when that file is out of date.

The design rule check reports 21 thermal reliefs with fewer spokes than the rule asks for. The script accepts them, because each pad keeps its connection. Two notes in `BOM.md` matter before an order: the drawing of the replacement for J5, and the stock of the TLV9152, the ADP7104 and the AP2205.

## Changes

v1.1 has these faults as drawn:

- The power-down pins of the ADA4861-3 output amplifier are tied to +12 V, which turns the amplifier off.
- The output amplifier runs from a single supply and has to drive close to ground, which the ADA4861-3 cannot do.
- The MAX1720 charge pump is overloaded. The -5 V rail sits near -1.5 V in simulation.
- The +5 V regulator carries about 197 mA against a 200 mA rating.
- J2 does not match the connector on td-deflect v0.3.
- Two inputs of the 74HCT00 float.
- The silkscreen labels J2 pin 3 "hsync" and pin 4 "vsync". The nets are the other way around.

v1.2 makes these changes:

- The output amplifier is an ADA4891-3 on +5 V. It has rail-to-rail outputs and the same pinout.
- The charge pump is an LM2776, rated for 200 mA.
- All eight pots are 10k, which lowers the load on both 5 V rails.
- R59 moves part of the +5 V regulator's dissipation into a resistor.
- An LMH1980 and a 3.3 V regulator provide separated sync, and J2 matches td-deflect v0.3.
- The clamp pulse comes from the LMH1980 back porch output. v1.1 took it from td-deflect.
- The blank input takes 3.3 V logic and blanks the picture when open.
- The gain network has a resistor to ground in place of a capacitor, so that the gain pot covers the AD8337's control range.
- The resistor values of the input divider, the mixer and the output stage are rescaled for the new output amplifier.
- The layout follows the schematic, with the silkscreen corrected.

v1.2 has these limits in simulation:

- The +5 V regulator carries 208 mA with all three AD8337s at their maximum quiescent current, against a 200 mA rating.
- The top quarter of RV2's travel has no effect, because the TLC272 buffer reaches its output limit at about 3.4 V.
- About 15 % of RV1's travel at each end has no effect, because the gain voltage runs past the AD8337's control range.

v1.2b makes these changes:

- The +5 V regulator is an ADP7104, rated for 500 mA. It has the package of the ADP7142 and a different pinout, so the copper around U2 is rerouted.
- The op amps U1, U12, U13 and U14 are TLV9152s. Their inputs and outputs work across both supply rails, and they have the pinout of the TLC272.
- R35, R42 and R49 are 8.2k in place of 4.7k, which fits the travel of RV1 to the AD8337's control range.
- R59 is 12 ohms in place of 15 ohms. The wider bias range raises the largest regulator current, and the lower value keeps R59 at 0.55 W in that case.

## Limits

- The last 7 % of RV2's travel has a reduced effect. The buffer supplies about 5 mA to the three mixers there, and the buffered voltage stops about 0.3 V below the +5 V rail.
- The last 5 % of RV1's travel has a reduced effect, because the AD8337 reaches its maximum gain there. At the other end the gain stops at 0.34, and the AD8337 can go down to 0.30.
- The regulator's simulated temperature rise is 37 to 41 degrees C with typical parts and 58 degrees C in the worst case. These figures use the datasheet's thermal resistance, which is for a four-layer board. This board has two layers, so the real rise is higher.
- The clamp switch adds a fixed offset of about -20 mV to the black level at the output.
- td-neck-cr31 has a different connector pinout from J3 and needs an adapter cable. Simulated bandwidth into its transistor stage is 11.7 MHz, against 52.8 MHz into the LM2406 on td-neck-294. The transistor model behind the 11.7 MHz figure is an estimate.
- The LMH1980 needs sync on the horizontal sync input. Its vertical sync and field outputs are valid with composite sync on that pin. With separate sync, td-deflect takes vertical sync from J2 pin 3.
