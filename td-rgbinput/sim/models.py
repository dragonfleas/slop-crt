LIBRARY = r"""
.subckt OUTSTAGE drive out vpos vneg ro=1
Bo no 0 V = min(max(V(drive), V(vneg)), V(vpos))
Vso no ns 0
Ro ns out {ro}
Bsp vpos 0 I = max(I(Vso), 0)
Bsn 0 vneg I = max(-I(Vso), 0)
.ends

.subckt AD8337 vout vcom inpp inpn prao vneg gain vpos vos=0 iq=18.5m
Bq vpos vneg I = {iq} * min(max(V(vpos, vneg) / 2, 0), 1)
Ebuf nb 0 inpp 0 1
Vse nb nb2 0
Rinn nb2 inpn 50
Fz 0 nz Vse 1
Rz nz 0 500k
Cz nz 0 4p
Bzc nz 0 I = max(V(nz) - (V(vpos) - 1.3), 0) + min(V(nz) - (V(vneg) + 1.3), 0)
Xpo nz prao vpos vneg OUTSTAGE ro=2
Ratt prao vcom 265
Rgain gain vcom 70meg
Bdb ndb 0 V = min(max(19.7 * (V(gain) - V(vcom)) + 6.65, -6), 18)
Bv nv 0 V = V(vcom) + {vos} + exp(0.11512925 * V(ndb)) * (V(prao) - V(vcom))
Rp nv nvp 1k
Cp nvp 0 0.568p
Bvc nvc 0 V = min(max(V(nvp), V(vneg) + 2.6), V(vpos) - 2.6)
Xvo nvc vout vpos vneg OUTSTAGE ro=1
.ends

.subckt VFBAMP inp inn out vpos vneg gbw=1meg a0=100k ro=50 hp=0.05 hn=0.05 iq=1m cin=1p
Bq vpos vneg I = {iq} * min(max(V(vpos, vneg) / 2, 0), 1)
Cin inp inn {cin}
Bg 0 ng I = 1m * (V(inp) - V(inn))
Rg ng 0 {a0 / 1m}
Cg ng 0 {1m / (6.2831853 * gbw)}
Bgc ng 0 I = max(V(ng) - (V(vpos) - {hp}), 0) + min(V(ng) - (V(vneg) + {hn}), 0)
Xo ng out vpos vneg OUTSTAGE ro={ro}
.ends

.subckt VFBAMP_RR inp inn out vpos vneg gbw=1meg a0=1meg ro=500 rsat=60 hp=0.01 hn=0.01 iq=1m cin=1p
Bq vpos vneg I = {iq} * min(max(V(vpos, vneg) / 2, 0), 1)
Cin inp inn {cin}
Bg 0 ng I = 1m * (V(inp) - V(inn))
Rg ng 0 {a0 / 1m}
Cg ng 0 {1m / (6.2831853 * gbw)}
Bhi nhi 0 V = V(vpos) - {hp} + I(Vso) * ({ro} - {rsat})
Blo nlo 0 V = V(vneg) + {hn} + I(Vso) * ({ro} - {rsat})
Bgc ng 0 I = max(V(ng) - V(nhi), 0) + min(V(ng) - V(nlo), 0)
Eo no 0 ng 0 1
Vso no ns 0
Ro ns out {ro}
Bsp vpos 0 I = max(I(Vso), 0)
Bsn 0 vneg I = max(-I(Vso), 0)
.ends

.subckt TLV9152_AMP inp inn out vpos vneg
X1 inp inn out vpos vneg VFBAMP_RR gbw=4.5meg a0=3meg ro=525 rsat=60 hp=0.01 hn=0.01 iq=0.56m cin=3p
.ends

.subckt TLC272_AMP inp inn out vpos vneg
X1 inp inn out vpos vneg VFBAMP gbw=1.7meg a0=200k ro=150 hp=1.1 hn=0.02 iq=0.56m cin=2p
.ends

.subckt ADA4891_AMP inp inn out vpos vneg pd
Rpd pd vpos 10meg
X1 inp inn no vpos vneg VFBAMP gbw=192meg a0=30k ro=5 hp=0.02 hn=0.01 iq=4.4m cin=3.2p
Ben nen 0 V = 0.5 * (1 + tanh((V(pd) - V(vneg) - 2.4) / 0.05))
Gen no out cur = V(no, out) * (1e-8 + 10 * V(nen))
Roff out 0 100meg
.ends

.subckt ADA4861_AMP inp inn out vpos vneg pd
Rpd pd vneg 10meg
Bq vpos vneg I = 6m * min(max(V(vpos, vneg) / 2, 0), 1)
Ebuf nb 0 inp 0 1
Vse nb nb2 0
Rinn nb2 inn 90
Fz 0 nz Vse 1
Rz nz 0 720k
Cz nz 0 1.2p
Bzc nz 0 I = max(V(nz) - (V(vpos) - 1.1), 0) + min(V(nz) - (V(vneg) + 1.1), 0)
Xo nz no vpos vneg OUTSTAGE ro=2
Ben nen 0 V = 0.5 * (1 - tanh((V(pd) - V(vneg) - 1.0) / 0.05))
Gen no out cur = V(no, out) * (1e-8 + 10 * V(nen))
Roff out 0 100meg
.ends

.subckt HCT_NAND a b y vcc gnd
Ra a nth 100meg
Rb b nth 100meg
Vth nth gnd 1.4
Ca a gnd 3.5p
Cb b gnd 3.5p
By ny gnd V = V(vcc, gnd) * (1 - 0.25 * (1 + tanh((V(a, gnd) - 1.4) / 0.05)) * (1 + tanh((V(b, gnd) - 1.4) / 0.05)))
Ry ny y 40
Cy y gnd 15p
.ends

.subckt Q2N7002 d g s
M1 d g s s MN7002
Cgs g s 20.6p
Cgd g d 3p
Cds d s 1.6p
Db s d DB7002
.model MN7002 NMOS(LEVEL=1 VTO=1.6 KP=0.118 LAMBDA=0.005)
.model DB7002 D(IS=1e-12 N=1.3 RS=0.3)
.ends

.subckt LDO vin vout gnd vnom=5 dropout=0.2 ignd=50u rout=0.02
Bo no gnd V = min({vnom}, max(V(vin, gnd) - {dropout}, 0))
Vs no ns 0
Ro ns vout {rout}
Bi vin gnd I = max(I(Vs), 0) + {ignd}
.ends

.subckt INVERTER_AVG vin vout gnd rout=23 iq=50u
Bo no gnd V = -V(vin, gnd)
Vs no ns 0
Ro ns vout {rout}
Bi vin gnd I = max(-I(Vs), 0) + {iq}
.ends

.subckt MAX1720_SW out vin capm gnd shdn capp
Rshdn shdn gnd 100meg
Vclk clk 0 PULSE(0 1 0 200n 200n 41.4667u 83.3333u)
S1 vin capp clk 0 SWA
S2 capm gnd clk 0 SWA
S3 capp gnd 0 clk SWB
S4 capm out 0 clk SWB
.model SWA SW(RON=1.84 ROFF=100meg VT=0.5 VH=0.1)
.model SWB SW(RON=1.84 ROFF=100meg VT=-0.5 VH=0.1)
.ends

.subckt LMH1980 rext gnd vcc vin hd hsout vsout csout bpout oeout
Bcc vcc gnd I = 10.5m * min(max(V(vcc, gnd) / 2, 0), 1)
Rr rext gnd 100meg
Rhd hd vcc 100meg
Bcl gnd vin I = 2m * 0.5 * (1 + tanh((0.7 - V(vin, gnd)) / 0.02))
Idis vin gnd 2u
Cvin vin gnd 2p
Dp vin vcc DESD
Dn gnd vin DESD
.model DESD D(IS=1e-14 RS=20)
Bs nsi 0 V = 0.5 * (1 + tanh((0.77 - V(vin, gnd)) / 0.02))
Rsf nsi ns 1k
Csf ns 0 5p
Bramp 0 nr I = 1u * 0.5 * (1 - tanh((V(nr) - 10) / 0.1))
Cramp nr 0 1p
Srst nr 0 ns 0 SWRST
.model SWRST SW(RON=200 ROFF=1e12 VT=0.5 VH=0.1)
Bbp nbp gnd V = V(vcc, gnd) * (1 - 0.25 * (1 + tanh((V(nr) - 0.4) / 0.02)) * (1 - tanh((V(nr) - 3.4) / 0.02)))
Rbp nbp bpout 100
Cbp bpout gnd 5p
Bhs nhs gnd V = V(vcc, gnd) * (1 - V(ns))
Rhs nhs hsout 100
Chs hsout gnd 5p
Rcs nhs csout 100
Rvs vcc vsout 100
Roe vcc oeout 100
.ends

.subckt NECK_LM2406 in cathode vcc
Rin in 0 20k
Cin in 0 5p
Bv nv 0 V = min(max(50 - 14.5 * (V(in) - 3.3), 10), V(vcc) - 5)
Rp nv np 1k
Cp np 0 4.08p
Eo no 0 np 0 1
Ro no cathode 100
Ck cathode 0 10p
.ends

.subckt NECK_CR31 in cathode bplus cpk=680p
Q1 nc in ne QHV
R4 ne 0 280
R9 ne 0 330
C5 ne 0 {cpk}
R3 bplus nc 15k
R12 nc cathode 2.7k
Ck cathode 0 10p
.model QHV NPN(IS=5e-14 BF=60 VAF=300 CJC=6p CJE=70p TF=2n RB=50)
.ends
"""
