# td-hv bill of materials

Revision 2.2. `tools/fab.py` writes this file from the schematic and from `ordering.json`. The part numbers and the stock notes were read at Digi-Key on 2026-12-25.

## Parts

| Quantity | References | Value | Manufacturer | Part number | Digi-Key number |
| --- | --- | --- | --- | --- | --- |
| 4 | C1, C3, C7, C19 | 0.1uF | Samsung Electro-Mechanics | CL21B104KACNNNC | 1276-1099-1-ND |
| 1 | C2 | 15uF 250V | Nichicon | ULV2E150MNL1GS | 493-6738-1-ND |
| 1 | C4 | 10nF | Yageo | CC0805KRX7R9BB103 | 311-1136-1-ND |
| 1 | C5 | 47pF 2000V NP0 | Yageo | CC1812JKNPOEBN470 | 311-2065-1-ND |
| 3 | C6, C9, C11 | 1uF | Yageo | CC0805KKX7R7BB105 | 311-1365-1-ND |
| 1 | C8 | 0.1uF 250V | TDK | C3216X7R2E104K160AE | 445-8899-1-ND |
| 1 | C10 | 6.8nF NP0 | Murata | GRM2195C1H682JA01D | 490-1638-1-ND |
| 1 | C24 | 4700pF 2000V | TDK | B32672L8472J000 | 495-3227-ND |
| 1 | D1 | RED | Dialight | 5988120107F | 350-2039-1-ND |
| 4 | D3, D4, D5, D6 | BAT54A | onsemi | BAT54ALT1G | BAT54ALT1GOSCT-ND |
| 1 | F1 | 400mA | Schurter | 3404.2412.11 | 486-4326-ND |
| 1 | J1 | Conn_01x14 | JST | B14B-XH-A | 455-B14B-XH-A-ND |
| 1 | JP1 | Jumper_2_Open | Wurth Elektronik | 61300211121 | 732-5315-ND |
| 2 | Q1, Q2 | BSC16DN25NS3GATMA1 | Infineon | BSC16DN25NS3GATMA1 | BSC16DN25NS3GATMA1CT-ND |
| 1 | Q12 | IMBF170R650M1XTMA1 | Infineon | IMBF170R650M1XTMA1 | 448-IMBF170R650M1XTMA1CT-ND |
| 4 | R1, R2, R8, R42 | 1k | Yageo | RC0805FR-071KL | 311-1.00KCRCT-ND |
| 3 | R3, R4, R35 | 1 | Yageo | RC0805FR-071RL | 311-1.00CRCT-ND |
| 6 | R5, R10, R11, R21, R33, R34 | 10k | Yageo | RC0805FR-0710KL | 311-10.0KCRCT-ND |
| 1 | R6 | 3k | Yageo | RC2512FK-073KL | 13-RC2512FK-073KLCT-ND |
| 3 | R7, R105, R106 | 47k | Yageo | RC0805FR-0747KL | 311-47.0KCRCT-ND |
| 1 | R12 | 330k | Yageo | RC0805FR-07330KL | 311-330KCRCT-ND |
| 2 | R14, R16 | 47k | Panasonic | ERJ-P06F4702V | 10-ERJ-P06F4702VCT-ND |
| 2 | R17, R19 | 1.5k | Yageo | RC0805FR-071K5L | 311-1.50KCRCT-ND |
| 1 | R20 | 100k | Yageo | AC0805FR-07100KL | YAG3688CT-ND |
| 1 | R36 | 0.01 | Stackpole Electronics | CSRF0805FT10L0 | CSRF0805FT10L0CT-ND |
| 1 | R41 | 1M 3000V | Bourns | CHV2512-FX-1004ELF | CHV2512-FX-1004ELFCT-ND |
| 1 | RV1 | 10k | Bourns | 3314G-1-103E | 3314G-103ECT-ND |
| 6 | TP4, TP6, TP7, TP8, TP9, TP10 | TestPoint | Keystone Electronics | 5019 | 36-5019CT-ND |
| 1 | U1 | 74HC132 | Texas Instruments | SN74HC132DR | 296-14832-1-ND |
| 1 | U2 | LM2903 | Diodes Incorporated | LM2903QS-13 | LM2903QS-13DICT-ND |
| 1 | U4 | 2ED2101S06FXUMA1 | Infineon | 2ED2101S06FXUMA1 | 448-2ED2101S06FXUMA1CT-ND |
| 1 | U7 | AP2205 | Diodes Incorporated | AP2205-33W5-7 | 31-AP2205-33W5-7CT-ND |
| 1 | U13 | MCP1416 | Microchip | MCP1416T-E/OT | MCP1416T-E/OTCT-ND |

## Not fitted

| References | Value |
| --- | --- |
| R9, R15 | 1k |
| R13 | 10k |
| D2 | DNP |

## Other sources

| Reference | Part |
| --- | --- |
| L1 | Flyback transformer of the Wells-Gardner K7000, part 053X0528-001, or a replacement from [Supported flybacks](README.md#supported-flybacks). |

## Accessories

The schematic does not carry these parts.

| Quantity | For | Part | Manufacturer | Part number | Digi-Key number |
| --- | --- | --- | --- | --- | --- |
| 1 | J1 | Housing with 14 positions for the cable to J9 of td-deflect | JST | XHP-14 | 455-2213-ND |
| 1 | J1 | Crimp contacts for the housing, strip of 100 | JST | SXH-001T-P0.6 | 455-1135-100-ND |
| 1 | JP1 | Shunt, 2.54 mm, rated for 3 A | Wurth Elektronik | 60900213421 | 732-2678-ND |

## Notes

| References | Note |
| --- | --- |
| C5 | Rated for 3000 V, against 2000 V in the schematic. The part that the schematic named before had no stock. |
| D3, D4, D5, D6 | The package is SOT-23. Digi-Key lists the BAT54A of SMC Diode Solutions, which the schematic named before, in SOT-523. |
| F1 | Rated for 250 V AC and 125 V DC. HT reaches 200 V DC, as [Limits](README.md#limits) describes. |
| JP1 | The shunt under Accessories closes JP1. With JP1 closed at HT 200 V and a beam of 1.5 mA, the simulation puts 0.55 A RMS and a peak of 1.1 A through it. |
| Q1, Q2 | Q2 named the BSZ42DN25NS3 before. That part has a 3.3 mm package and the layout has the 5 mm by 6 mm footprint. |
| R20 | The AC0805 series replaces the RC0805 part, which had no stock. |
| R36 | Replaces the Yageo PF0805FRM7W0R01L, which is obsolete. The land pattern of the Stackpole datasheet is not yet compared with the 0805 footprint. The Susumu KRL1220E-M-R010-F-T5 is a second choice. |
| RV1 | The footprint is the Bourns 3314G. The number that the schematic carried before belongs to the Nidec ST-4ETB103, which had no stock. |
| U4 | No stock at Digi-Key on the check date. RS, element14 and LCSC listed stock. |
| U7 | No stock at Digi-Key on the check date. LCSC and Avnet listed stock. |
