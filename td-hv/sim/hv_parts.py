"""Behavioral SPICE models of the parts on td-hv.

Each model implements the datasheet figures that the tests depend on.

Datasheets:
  IMBF170R650M1  Infineon, Revision 1.10. 1700 V, 650 mOhm at a 12 V gate, 4.5 V threshold,
                 body diode 3.9 V at 1.5 A, 18.7 A peak drain current. The maximum ratings give no
                 avalanche energy.
  BSC16DN25NS3   Infineon. 250 V, 165 mOhm.
  BSZ42DN25NS3   Infineon. 250 V, 425 mOhm. The on-resistance comes from the part number.
  2ED2101S06F    Infineon. Lockout below 8.9 V on each supply, inputs switch near 2.1 V and 0.9 V,
                 bootstrap diode inside the part with 36 ohms.
  MCP1416        Microchip DS20002092. Non-inverting, input high above 2.4 V and low below 0.8 V.
  LM2903         TI SLCS005. Open collector, 150 mV at 4 mA, inputs work from 0 V to VCC - 2 V.
  SN74HC00       TI SCLS181. Switches near half the supply.
  SN74HC132      TI SCLS034. Schmitt inputs. SCHMITT_3V3 below holds the thresholds.
  BAT54A         Diodes Incorporated. 30 V reverse, 200 mA. Two diodes with a common anode on pin 3.
  AP2205         Diodes Incorporated. 3.3 V regulator.
"""

BAT54_REVERSE_V = 30.0
Q12_DRAIN_V = 1700.0
Q12_PEAK_A = 18.7
HALF_BRIDGE_DRAIN_V = 250.0
MCU_PIN_MIN_V = -0.3        # STM32G474 datasheet, absolute minimum on any pin
MCU_PIN_MAX_V = 3.6         # VDDA + 0.3 V on an analog input

# SN74HC132 input thresholds (rising, falling) at 3.3 V and 25 C, interpolated between the 2 V and
# 4.5 V rows of the datasheet: the lowest, the typical and the highest pair.
SCHMITT_3V3 = {"low": (1.14, 0.61), "typical": (1.88, 1.12), "high": (2.36, 1.75)}

LIBRARY = r"""
* ---- diodes ----
* The Schottky model has no breakdown, so a test can read the reverse voltage the circuit applies.
.model BAT54 D(Is=2e-7 N=1.03 Rs=1.2 Cjo=10p)
.model LED_RED D(Is=1e-18 N=1.9 Rs=5)
.model DBOOT D(Is=1e-12 N=1.6 Rs=1)

* ---- power MOSFET as a switch with its body diode ----
* The switch conducts in both directions when the gate is high. The diode carries the output
* capacitance and the avalanche voltage.
.subckt NFET d g s ron=0.65 vt=4.5 nd=4 rd=0.2 coss=200p ciss=400p bv=1700
S1 d s g s FETSW
.model FETSW SW(Ron={ron} Roff=200meg Vt={vt} Vh=0.3)
D1 s d FETD
.model FETD D(Is=1e-15 N={nd} Rs={rd} Cjo={coss} Vj=1 M=0.5 BV={bv} Ibv=1m)
Cg g s {ciss}
Rg g s 100meg
.ends

* ---- 74HC00, one gate ----
.subckt NAND2 a b y vcc
Ra a 0 100meg
Rb b 0 100meg
Bx x 0 V = V(vcc) * (1 - (0.5 + 0.5 * tanh(20 * (V(a) - 0.5 * V(vcc)))) * (0.5 + 0.5 * tanh(20 * (V(b) - 0.5 * V(vcc)))))
Rx x y 100
Cy y 0 50p
.ends

* ---- MCP1416 gate driver ----
.subckt NAND2S a b y vcc vtp=1.88 vtn=1.12
Ra a 0 100meg
Rb b 0 100meg
Bta ta 0 V = {vtp} - ({vtp} - {vtn}) * V(qa)
Bqa qax 0 V = 0.5 + 0.5 * tanh(100 * (V(a) - V(ta)))
Rqa qax qa 1k
Cqa qa 0 20p
Btb tb 0 V = {vtp} - ({vtp} - {vtn}) * V(qb)
Bqb qbx 0 V = 0.5 + 0.5 * tanh(100 * (V(b) - V(tb)))
Rqb qbx qb 1k
Cqb qb 0 20p
Bx x 0 V = V(vcc) * (1 - V(qa) * V(qb))
Rx x y 100
Cy y 0 50p
.ends
.subckt GATE_DRIVER in out vdd gnd
Rin in gnd 100meg
Bx x gnd V = V(vdd, gnd) * (0.5 + 0.5 * tanh(10 * (V(in, gnd) - 1.75)))
Rx x xd 50
Cx xd gnd 1n
Eo xo gnd xd gnd 1
Ro xo out 4
.ends

* ---- LM2903, one comparator with an open collector output ----
.subckt COMP_OC inp inn out gnd
Rin inp inn 100meg
Bx x gnd V = 0.5 + 0.5 * tanh(2000 * (V(inn) - V(inp)))
Rx x xd 1k
Cx xd gnd 1n
S1 out gnd xd gnd OCSW
.model OCSW SW(Ron=40 Roff=200meg Vt=0.5 Vh=0.1)
.ends

* ---- 2ED2101S06F half-bridge driver ----
.subckt HB_DRIVER vcc hin lin com lo vs ho vb
Rhin hin com 100meg
Rlin lin com 100meg
Dbs vcc vbx DBOOT
Rbs vbx vb 36
Rqb vb vs 60k
Blo xl com V = V(vcc, com) * (0.5 + 0.5 * tanh(10 * (V(lin, com) - 1.5))) * (0.5 + 0.5 * tanh(10 * (V(vcc, com) - 8.5)))
Rlo xl lo 30
Bho xh vs V = V(vb, vs) * (0.5 + 0.5 * tanh(10 * (V(hin, com) - 1.5))) * (0.5 + 0.5 * tanh(10 * (V(vb, vs) - 8.5)))
Rho xh ho 30
.ends

* ---- AP2205 3.3 V regulator ----
.subckt LDO33 in out gnd
Bo x gnd V = min(3.3, max(V(in, gnd) - 0.3, 0))
Ro x out 0.5
.ends
"""
