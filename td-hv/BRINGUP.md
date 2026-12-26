# td-hv bring-up

This is the order of work for the first power-up of a td-hv board at revision 2.2. This fork has not run it on hardware. Every expected value comes from the simulation that [sim/README.md](sim/README.md) describes.

The board makes a lethal voltage. Every step runs with the anode cap seated on a tube and the neck board fitted, so that no live high-voltage part is exposed. An anode cap off a tube is a bare clip at more than 20 kV, and the focus and screen leads of the flyback carry several kilovolts.

A tube emits X-rays when its beam runs above the rated anode voltage. The heater has no supply until step 8, so the tube has no beam while the anode voltage of the board is still unknown.

A tube holds its anode charge after the power is removed. Discharge the anode to the ground braid of the tube before touching the cap.

## Equipment

- A high-voltage probe rated for 30 kV or more.
- A tube with its neck board, rated for the anode voltage the board is meant to reach.
- A discharge tool: an insulated probe wired to the ground braid of the tube.
- A bench supply for HT that goes from 0 V to 150 V at 0.5 A, with a current limit.
- A 12 V supply.
- An oscilloscope with 10:1 probes. Every test point on the board stays below 12 V.
- A multimeter and an LCR meter.
- A source for `EHT_PWM`. td-deflect with its firmware is one. A function generator is the other: 3.3 V pulses, 33.4 us wide, at 15.734 kHz, into J1 pin 5.

With td-deflect as the source, the HT wire of the cable (J1 pin 3) comes from the bench supply for steps 4 to 7.

## Flyback measurements

The flyback model of the simulation uses the inductances that the flyback sheet of the schematic records for one part. A measurement of the part in hand replaces them.

1. Measure the inductance of each pin pair with the flyback out of the board: 1-2, 3-4, 3-5, 3-6, 4-5, 5-6, 7-9, 7-10 and 9-10. A test frequency of 10 kHz is the closest common setting to the line rate.
2. Measure the resistance of the primary, pins 1 and 2.
3. Enter the values in [sim/measured.json](sim/measured.json), with the inductances in millihenries. An entry left at `null` keeps the value of the schematic.

Once the file holds a value, the simulation has a fifth flyback model named `measured`, and every test that runs across the models covers it.

## Test points

| Point | Signal |
| --- | --- |
| TP4 | Drain of Q12 divided by 1001 |
| TP6 | `BEAM_CURRENT`, 3.3 V minus 1 V per mA |
| TP7 | `EHT_VOLTAGE_DIVIDER` |
| TP8 | Pin 6 of the flyback divided by 32, ahead of D4 |
| TP9 | Level of the second detector, twice `EHT_TERTIARY_WINDING` |
| TP10 | Level of the protection detector |
| RV1 wiper, U2 pin 3 | Protection threshold |
| D1, red LED | Lit while the protection latch is set and `HV_PROTECT` is low |

## Steps

### 1. Set-up

- Fit the flyback.
- Seat the anode cap on the tube and fit the neck board. The focus and screen leads of the flyback end in the neck board.
- Connect the ground braid of the tube to board ground.
- Leave the heater without a supply. With td-deflect as the source, its heater output on J3 pin 3 stays unconnected.
- Clip the ground lead of the high-voltage probe to the ground braid. Then slide the probe tip under the anode cap until it touches the clip.
- Close JP1.
- Leave HT disconnected.

### 2. Logic supply

Apply 12 V.

| Reading | Expected |
| --- | --- |
| +3.3 V across C9 | 3.3 V |
| `HV_PROTECT`, J1 pin 8 | 3.3 V within 126 ms of power-on |
| D1, the red LED | Off after the first 126 ms |
| TP6 | 3.2 V to 3.3 V |
| RV1 wiper over its travel | 0 V to 6 V |

D1 is lit while `HV_PROTECT` is low. Both show one state: the protection latch is set and blocks the drive until the 12 V supply is removed.

With the wiper at 0 V the threshold is at the level of the idle detector, so the latch can set while the wiper travels. A set latch at this point is expected.

Set the RV1 wiper to 6.0 V, then remove the 12 V supply and apply it again. The protection cannot trip in the steps below at that setting, so the HT current limit and the steps of the HT voltage are the protection until step 7.

Stop if D1 is still lit after that power cycle. The latch is then set with no high voltage on the board, and no later step works with the drive blocked.

### 3. Drive

Start `EHT_PWM` with HT still disconnected.

| Reading | Expected |
| --- | --- |
| Gate of Q12, at R35 | Pulses from 0 V to 12 V, 33.4 us wide, once per line |
| TP4 | 0 V |

Stop when the gate stays high or carries no pulse.

### 4. First high voltage

Set the HT supply to 20 V with a current limit of 100 mA, then connect it.

| Reading | Expected |
| --- | --- |
| TP4 | A pulse of 0.12 V once per line, 11 us wide at half its height |
| TP8 | 0.39 V during the pulse on TP4, and -0.18 V while the gate of Q12 is high |
| TP10 | 0.31 V |
| TP9 | 0.24 V |
| HT current | 4 mA to 5 mA |
| Anode | 2.7 kV to 3.6 kV |
| TP7 | 0.43 V to 0.56 V with a focus and screen divider of 300 megohms |

Stop when:

- The HT supply reaches its current limit.
- The pulse on TP4 exceeds 0.15 V.
- TP8 goes negative during the pulse on TP4. Pin 6 then has the opposite sense, and both detectors of the board are blind. The board needs a change before it runs again.
- The anode reads above 4 kV.

### 5. Turns ratio

Raise HT to 40 V and read the peak of TP4, the anode voltage and TP7. From the repository root, run:

```
python td-hv/sim/bringup.py fit --ht 40 --pulse 244 --anode 6200 --divider 0.93
```

The pulse is the TP4 peak times 1001, and the figures above are an example. The command prints `hv_ratio` and `bleeder_ohms` for `sim/measured.json`. The first is the turns ratio of the high-voltage winding, and the second is the resistance of the focus and screen divider.

With the file filled in, this command prints the readings to expect from the part in hand at each HT voltage:

```
python td-hv/sim/bringup.py table
```

### 6. Working voltage

Raise HT in steps of 20 V. At each step compare the readings with the table of the measured part. Stop at the anode voltage that the tube needs.

The two stock models of the simulation give these readings. A real part can sit between them or outside them.

Assumed turns ratio of 28

| HT | Flyback pulse | TP4 peak | TP10 | J1 pin 9 | TP7 | HT current | Anode |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 20 V | 123 V | 0.12 V | 0.31 V | 0.12 V | 0.43 V | 4 mA | 2.7 kV |
| 40 V | 242 V | 0.24 V | 0.69 V | 0.28 V | 0.84 V | 6 mA | 5.4 kV |
| 60 V | 362 V | 0.36 V | 1.08 V | 0.45 V | 1.25 V | 8 mA | 8.0 kV |
| 80 V | 482 V | 0.48 V | 1.47 V | 0.62 V | 1.66 V | 10 mA | 10.6 kV |
| 100 V | 601 V | 0.60 V | 1.86 V | 0.79 V | 2.08 V | 11 mA | 13.3 kV |
| 123 V | 738 V | 0.74 V | 2.31 V | 0.98 V | 2.55 V | 13 mA | 16.3 kV |

Turns ratio of the HR 7717 catalog, 37

| HT | Flyback pulse | TP4 peak | TP10 | J1 pin 9 | TP7 | HT current | Anode |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 20 V | 124 V | 0.12 V | 0.31 V | 0.12 V | 0.56 V | 5 mA | 3.6 kV |
| 40 V | 244 V | 0.24 V | 0.69 V | 0.28 V | 1.10 V | 8 mA | 7.0 kV |
| 60 V | 364 V | 0.36 V | 1.08 V | 0.45 V | 1.65 V | 11 mA | 10.5 kV |
| 80 V | 485 V | 0.48 V | 1.47 V | 0.62 V | 2.19 V | 14 mA | 14.0 kV |
| 100 V | 605 V | 0.60 V | 1.86 V | 0.79 V | 2.73 V | 16 mA | 17.5 kV |
| 123 V | 743 V | 0.74 V | 2.32 V | 0.98 V | 3.36 V | 19 mA | 21.5 kV |

The readings hold for no beam current. The anode capacitance does not change them: 10 pF and 2.5 nF give the same anode voltage in simulation.

Stop when:

- The anode voltage reaches the rating of the tube.
- A reading leaves the table of the measured part by more than 10 %.
- The pulse on TP4 exceeds 1.36 V, which is 80 % of the rating of Q12.

### 7. Protection threshold

1. At the working voltage, read TP10.
2. Lower the RV1 wiper until D1 lights. The wiper voltage at the trip is close to the TP10 reading, which shows that the comparator and the latch work. The drive stays off until the 12 V supply is removed.
3. Remove both supplies. Apply 12 V alone and set the wiper to the TP10 reading times the highest anode voltage the tube may see, divided by the working voltage.

Between HT 80 V and HT 123 V in the tables above, TP10 per kilovolt of anode voltage changes by less than 3 %, so the proportion holds for a limit near the working voltage. The threshold holds for the flyback it was set on, and a different flyback needs this step again.

### 8. Beam

1. Remove both supplies. Wait until the probe reads below 50 V on the anode, then discharge the anode.
2. Connect the heater supply and the deflection.
3. Run at the working voltage and read TP6. The beam current is 3.3 V minus the reading, at 1 mA per volt. The firmware blanks the picture above `beam_limit_ma`, as the [README](README.md#beam-current-limit) describes.

The flyback loses 2 % to 59 % of its high voltage at 1.5 mA in simulation, so the anode voltage under a bright picture is lower than the reading of step 6.

### 9. Regulation

The [README](README.md#regulation) gives the steps to open JP1 and set the target. Three readings belong to them:

| Condition | Reading | Expected |
| --- | --- | --- |
| JP1 open, drive on, target at zero | TP7 | 0.03 V |
| JP1 open, drive on, target at zero | `EHT_TERTIARY_WINDING`, J1 pin 9 | 0.00 V |
| TP7 at the working voltage with JP1 closed | Target | The same voltage, 3.0 V at most |

A TP7 reading above 3.0 V at the working voltage needs a lower value for R7. TP7 is proportional to R7, so a reading of 3.9 V with 47k becomes 2.7 V with 33k.
