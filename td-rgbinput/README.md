**td-rgbinput** is the RGB analog path of the chassis. It sits between the RGB input and the video amplifier on the neck board, and it provides the color controls. Revision 1.2 also separates sync for td-deflect.

Consumer sets use an integrated RGB amplifier IC for this job, and none of those ICs are still in production. This board uses amplifier parts that are in production.

Revision 1.2 exists as design files. It has not been built or measured. Simulation checks its behavior, and [sim/README.md](sim/README.md) describes those checks and their results.

## Signal path

The three channels are the same circuit.

1. A DIP switch connects a 75 ohm termination. The input is divided by 1k and 270 ohms, then AC coupled through 1 uF.
2. A 2N7002 connects the coupled signal to the black level reference during the back porch of every line. This clamp restores the DC level. JP1 ties the black level reference to ground.
3. An AD8337 voltage controlled amplifier sets the gain. Its gain pin receives the buffered global gain voltage through 4.7k and the channel's buffered trim voltage through 33k, with 1.2k to ground.
4. A resistor adder mixes the amplified signal with the buffered global bias and the buffered channel bias. A second 2N7002 pulls this node to ground while the picture is blanked.
5. One section of an ADA4891-3 amplifies the result by 2 and drives the neck board through 47 ohms.

The global gain and bias voltages are buffered by a TLC272 with a 0.1 uF capacitor at each output, which keeps the high frequency response of the channels intact.

## Sync and blanking

An LMH1980 separates sync from the signal on the horizontal sync input. Its horizontal sync, vertical sync and field outputs go to td-deflect as 3.3 V logic. Its back porch pulse drives the clamps through one gate of a 74HCT00. The vertical sync input also passes straight through to td-deflect.

td-deflect drives the blank input high to show the picture. A 10k resistor pulls the input low, so the picture is blanked while the input is open.

## Power

td-deflect supplies +12 V on J2.

| Rail | Source | Use |
| --- | --- | --- |
| +5 V | ADP7142 regulator, fed through R59 (15 ohms, 1 W) | Amplifiers, logic, pots |
| -5 V | LM2776 charge pump from +5 V | AD8337, TLC272, gain pots |
| +3.3 V | AP2205 regulator from +12 V | LMH1980 |

R59 takes about 0.4 W of the drop from 12 V to 5 V, which leaves about 0.7 W in the regulator.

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
| RV1 | Gain, all channels | 0.30 to 4.72 from input to output |
| RV2 | Bias, all channels | Black level of 0.01 to 2.12 V at the output |
| RV4, RV6, RV8 | Gain trim for red, green, blue | About 27 % up and down at mid gain |
| RV5, RV7, RV9 | Bias for red, green, blue | |
| SW1 | 75 ohm termination for red, green, blue and horizontal sync | |

## Changes from v1.1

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

## Limits

- The +5 V regulator carries 145 to 166 mA with typical parts. With all three AD8337s at their maximum quiescent current it carries 208 mA, which is above its 200 mA rating and below its 250 mA minimum current limit.
- The top quarter of RV2's travel has no effect, because the TLC272 buffer reaches its output limit at about 3.4 V.
- About 15 % of RV1's travel at each end has no effect, because the AD8337 gain range ends there.
- The clamp switch adds a fixed offset of about -20 mV to the black level at the output.
- td-neck-cr31 has a different connector pinout from J3 and needs an adapter cable. Simulated bandwidth into its transistor stage is 11.7 MHz, against 52.8 MHz into the LM2406 on td-neck-294. The transistor model behind the 11.7 MHz figure is an estimate.
- The LMH1980 needs sync on the horizontal sync input. Its vertical sync and field outputs are valid with composite sync on that pin. With separate sync, td-deflect takes vertical sync from J2 pin 3.
