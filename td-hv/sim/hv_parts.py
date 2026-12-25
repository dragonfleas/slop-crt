BAT54_REVERSE_V = 30.0
Q12_DRAIN_V = 1700.0
Q12_PEAK_A = 18.7
HALF_BRIDGE_DRAIN_V = 250.0
MCU_PIN_MIN_V = -0.3
MCU_PIN_MAX_V = 3.6

SCHMITT_3V3 = {"low": (1.14, 0.61), "typical": (1.88, 1.12), "high": (2.36, 1.75)}

LIBRARY = r"""
.model BAT54 D(Is=2e-7 N=1.03 Rs=1.2 Cjo=10p)
.model LED_RED D(Is=1e-18 N=1.9 Rs=5)
.model DBOOT D(Is=1e-12 N=1.6 Rs=1)

.subckt NFET d g s ron=0.65 vt=4.5 nd=4 rd=0.2 coss=200p ciss=400p bv=1700
S1 d s g s FETSW
.model FETSW SW(Ron={ron} Roff=200meg Vt={vt} Vh=0.3)
D1 s d FETD
.model FETD D(Is=1e-15 N={nd} Rs={rd} Cjo={coss} Vj=1 M=0.5 BV={bv} Ibv=1m)
Cg g s {ciss}
Rg g s 100meg
.ends

.subckt NAND2 a b y vcc
Ra a 0 100meg
Rb b 0 100meg
Bx x 0 V = V(vcc) * (1 - (0.5 + 0.5 * tanh(20 * (V(a) - 0.5 * V(vcc)))) * (0.5 + 0.5 * tanh(20 * (V(b) - 0.5 * V(vcc)))))
Rx x y 100
Cy y 0 50p
.ends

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

.subckt COMP_OC inp inn out gnd
Rin inp inn 100meg
Bx x gnd V = 0.5 + 0.5 * tanh(2000 * (V(inn) - V(inp)))
Rx x xd 1k
Cx xd gnd 1n
S1 out gnd xd gnd OCSW
.model OCSW SW(Ron=40 Roff=200meg Vt=0.5 Vh=0.1)
.ends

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

.subckt LDO33 in out gnd
Bo x gnd V = min(3.3, max(V(in, gnd) - 0.3, 0))
Ro x out 0.5
.ends
"""
