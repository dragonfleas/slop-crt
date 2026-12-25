**td-hv** is the high-voltage board. It drives the flyback transformer of the Wells-Gardner K7000 arcade monitor, part 053X0528-001, as a supply that is separate from horizontal deflection. The flyback also provides the focus and screen voltages.

The design files are at revision 2.1. This fork has not built or measured the board. A simulation checks the board as drawn, and [sim/README.md](sim/README.md) describes it. The simulation finds the faults listed under [Faults](#faults).

High voltage work on this board is lethal, and a tube emits X-rays when its high voltage is set too high. Bench work uses a dummy load and a high-voltage probe before any tube is connected.

## Output stage

Q12 is a 1700 V silicon carbide MOSFET that switches pin 1 of the flyback primary to ground. Pin 2 of the primary connects to the HT supply. C24 (4700 pF) is the retrace capacitor. R6 and C5 damp the switch node.

The stage works like a horizontal output stage with no yoke:

1. While Q12 is on, the primary current rises at a rate set by the supply voltage.
2. When Q12 turns off, the primary and C24 ring for half a cycle. The drain rises to several times the supply voltage in a pulse about 16 us wide. The high-voltage winding steps the pulse up, and the rectifier inside the flyback charges the tube.
3. After the pulse, the body diode of Q12 conducts and the remaining energy returns to the supply. Q12 turns on again during this interval, with no voltage across it.

In simulation the pulse peaks at about 6 times the supply voltage at a 15.7 kHz line rate.

## Drive

The microcontroller on td-deflect sends one `EHT_PWM` pulse per line, and the firmware sets the on-time from the line period. It allows 19 us for the flyback pulse and keeps Q12 on for three quarters of the rest of the line, which is 33.4 us at 15.734 kHz. The signal passes through U1, where the protection comparator can block it. U13 drives the gate of Q12. R33 holds the drive off while the cable is unplugged.

## Primary supply

HT arrives from td-deflect through the fuse F1 (400 mA). A half bridge (Q1, Q2 and the driver U4) sits between HT and pin 2 of the flyback, under the control of `HV_HI` and `HV_LO`. The firmware leaves both signals low, which keeps both transistors off. JP1 bypasses the half bridge. The board makes high voltage only with JP1 closed.

## Protection

U2 compares a rectified winding voltage with a threshold from RV1, which spans 0 V to 6 V. Above the threshold, U2 blocks the drive at U1, pulls `HV_PROTECT` low and lights D1. The detector rectifies pin 5 of the flyback through R13 and D3.

## Flyback

The pin functions in the K7000 come from the schematic in the [K7000 service manual](https://www.arcade-museum.com/manuals-videogames/W/Wells-Gardner-Service-Manual-For-K7000--163000103.pdf). The turns ratios are the square root of each winding's inductance over the primary inductance. The flyback sheet of the schematic records those inductances.

| Pin | Winding | Ratio to the primary | K7000 | td-hv |
| --- | --- | --- | --- | --- |
| 1 | Primary, switched end | | Horizontal output transistor | Drain of Q12, C24 |
| 2 | Primary, supply end | 1 | B+ (123 V) | HT through JP1 or the half bridge |
| 3 | Common of the tapped winding 4-5-3-6 | | Ground | Ground |
| 4 | Tap | 0.212 | Rectifier of the +24 V supply | R15 and D4 to `EHT_TERTIARY_WINDING` |
| 5 | Tap | 0.114 | Rectifier of the +12 V supply | R13 and D3 to the protection comparator |
| 6 | End of the tapped winding | 0.164 | Unused | R14 and R16, both unpopulated |
| 7 | Return of the focus and screen divider, common of the winding 10-9-7 | | Ground | R7 (47k) to ground, `EHT_VOLTAGE_DIVIDER` |
| 8 | Low end of the high-voltage winding | | 1k to +12 V | R8 (1k) to ground, `BEAM_CURRENT` |
| 9 | Tap | 0.028 | Tube heater | Unconnected |
| 10 | End of the winding 10-9-7 | 0.153 | Pulse for horizontal AFC and blanking | Unconnected |

The inductances of pin pairs on the flyback sheet give the sense of the windings. Pins 4 and 5 are wound in the same sense from pin 3, and pin 6 in the opposite sense. Pins 9 and 10 share a sense from pin 7. The symbol draws both windings in that order.

Zenith-built K7000 chassis take a different flyback, which this board does not cover.

## Connector

J1 connects to J9 of td-deflect with a straight cable.

| J1 pin | Signal | Direction | Scale |
| --- | --- | --- | --- |
| 1 | +12 V | In | |
| 2, 4 | Ground | | |
| 3 | HT | In | |
| 5 | `EHT_PWM` | In | 3.3 V logic, high turns Q12 on |
| 6 | `HV_HI` | In | 3.3 V logic, high turns Q1 on |
| 7 | `HV_LO` | In | 3.3 V logic, high turns Q2 on |
| 8 | `HV_PROTECT` | Out | Low while the comparator is tripped |
| 9 | `EHT_TERTIARY_WINDING` | Out | Peak of pin 4 divided by 23 |
| 10 | `EHT_FLYBACK_VOLTAGE` | Out | Drain voltage divided by 1001 |
| 11 | `BEAM_CURRENT` | Out | -1 V per mA |
| 12 | `EHT_VOLTAGE_DIVIDER` | Out | 47 mV per uA of divider current |
| 13 | `EHT_FLYBACK_CURRENT` | Out | 10 mV per A in Q12 |
| 14 | Unconnected | | |

## Faults

The simulation finds these faults in revision 2.1 as drawn. Each has a test that is marked as an expected failure.

1. D3 and D4 are BAT54A diodes with a 30 V reverse rating. They see 56 V to 244 V in reverse during each flyback pulse, across the HT range of 100 V to 200 V. Each tap swings both ways, so one of the two polarities exceeds the rating whichever way the winding is phased.
2. `BEAM_CURRENT` is negative. The beam current returns from ground through R8 into pin 8, which puts the signal at -1 V per mA on a microcontroller pin with a lower limit of -0.3 V. The K7000 returns pin 8 to +12 V for this reason.
3. The protection detector follows the supply voltage. It rectifies pin 5 during the on-time, when the tap carries 0.114 times the supply. A higher flyback pulse at the same supply voltage leaves the detector unchanged. With C24 open, the drain reaches the 1700 V limit of Q12 and the comparator stays quiet.
4. A trip does not hold. The comparator has no latch and no hysteresis. It releases the drive as the detector capacitor discharges, in the middle of a flyback pulse, and Q12 then turns on with several hundred volts across it. The K7000 keeps its oscillator off until power is removed.
5. Nothing on the board ends a stuck drive signal. `EHT_PWM` held high keeps Q12 on, and the primary current rises until F1 opens.

## Limits

- The board has no regulation. The flyback pulse follows the HT voltage and the line period. An on-time between 25 us and 40 us gives the same pulse, so the firmware cannot regulate with the on-time.
- The pulse shrinks as the line rate rises: 6.0 times the supply at 15.7 kHz, 3.6 times at 24 kHz and 2.3 times at 31.5 kHz in the nominal flyback model. The high voltage falls with it unless HT rises.
- Q12 turns on at zero volts up to 24 kHz in every flyback model. At 31.5 kHz the pulse takes half the line period. The nominal model still turns on near zero volts there, and the model with winding capacitance turns on with 120 V across Q12. At 38 kHz the nominal model turns on with 150 V.
- The firmware accepts line rates from 15.5 kHz to 16 kHz only.
- The scale of `EHT_VOLTAGE_DIVIDER` in volts per kilovolt depends on the resistance of the focus and screen divider, which is not recorded.
- The layout carries the part values of the schematic. The schematic names the IMBF170R650M1 for Q12 and the BSC16DN25NS3 for Q1.

## Inference

The statements in this section are reasoning from the recorded inductances and the K7000 manual. No measurement backs them.

- Pins 4 and 5 are positive while Q12 is on, and pin 6 is positive during the flyback pulse. At the K7000's 123 V supply, the turns ratios give 26 V on pin 4 and 14 V on pin 5 while the supply is across the primary. Those voltages fit the +24 V and +12 V supplies that the K7000 rectifies from these pins. The dots on the symbol follow this reading.
- The sense of the winding 10-9-7 relative to the primary is unknown, and the symbol gives it no dot.
- The turns ratio of the high-voltage winding is unknown. The simulation assumes 28.
