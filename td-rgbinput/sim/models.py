"""Behavioral SPICE models for the parts on the board.

Each model implements the datasheet figures that the tests depend on and
nothing more. Figures marked "assumed" are not in the datasheet. A model is
linear inside the part's specified input and output ranges; the tests check
that every part stays inside those ranges.

Datasheets used:
  AD8337 Rev. C, ADA4861-3 Rev. A, ADA4891-1/-2/-3/-4 Rev. F (Analog Devices)
  TLV9152 SBOS986E, TLC272 SLOS091F, LMH1980 SNLS263A, LM2776 SNVSA56B
    (Texas Instruments)
  2N7002NXBK, 74HC00/74HCT00 Rev. 9 (Nexperia)
  ADP7104 Rev. I, ADP7142 Rev. A, MAX1719/MAX1720/MAX1721 19-1439 Rev 2
    (Analog Devices)
  AP2205 DS41592 (Diodes Incorporated)
"""

LIBRARY = r"""
* Quiescent currents fall to zero as a part's supply falls below 2 V, so an
* unpowered board draws nothing and the operating point has one solution.
* ---------------------------------------------------------------------------
* Output stage helper used by the amplifier models: a voltage held inside the
* supply rails, with a series resistance, whose load current is drawn from the
* supply pins.
.subckt OUTSTAGE drive out vpos vneg ro=1
Bo no 0 V = min(max(V(drive), V(vneg)), V(vpos))
Vso no ns 0
Ro ns out {ro}
Bsp vpos 0 I = max(I(Vso), 0)
Bsn 0 vneg I = max(-I(Vso), 0)
.ends

* ---------------------------------------------------------------------------
* AD8337 variable gain amplifier.
*   Preamplifier: current feedback, gain set by the external resistors.
*     Inverting input resistance 50 ohm and transimpedance 500k / 4 pF: assumed.
*   Attenuator input resistance 265 ohm (Theory of Operation, Attenuator).
*   VGA gain in dB = 19.7 * (VGAIN - VCOM) + 6.65, limited to -6 dB .. +18 dB.
*     (Table 1: slope 19.7 dB/V, intercept 12.65 dB including a 6 dB preamp,
*      range 24 dB.)
*   Output: VCOM +/- 2.4 V on +/-5 V supplies, modeled as 2.6 V of headroom to
*     each rail. 1 ohm output impedance. 280 MHz bandwidth.
*   Quiescent current 18.5 mA through both supply pins. GAIN input 70 Mohm.
*   vos is the output offset; the datasheet limits are +/-25 mV.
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

* ---------------------------------------------------------------------------
* Voltage feedback op amp, one amplifier. gm stage into a single pole.
*   hp, hn: output headroom to the positive and negative rail.
.subckt VFBAMP inp inn out vpos vneg gbw=1meg a0=100k ro=50 hp=0.05 hn=0.05 iq=1m cin=1p
Bq vpos vneg I = {iq} * min(max(V(vpos, vneg) / 2, 0), 1)
Cin inp inn {cin}
Bg 0 ng I = 1m * (V(inp) - V(inn))
Rg ng 0 {a0 / 1m}
Cg ng 0 {1m / (6.2831853 * gbw)}
Bgc ng 0 I = max(V(ng) - (V(vpos) - {hp}), 0) + min(V(ng) - (V(vneg) + {hn}), 0)
Xo ng out vpos vneg OUTSTAGE ro={ro}
.ends

* Voltage feedback op amp with a rail-to-rail output, one amplifier.
*   ro: open loop output impedance, which sets the stability with a
*     capacitive load.
*   hp, hn: output headroom to each rail with no load. A load current costs a
*     further rsat ohms of headroom.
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

* TLV9152, one amplifier. Supply current 560 uA. Gain bandwidth 4.5 MHz.
* Open loop gain 130 dB. Open loop output impedance 525 ohm. Inputs work
* across both rails. Output headroom 10 mV with no load and 250 mV into 2 kohm
* on a 16 V supply, which is 60 ohm (the maximum figures).
.subckt TLV9152_AMP inp inn out vpos vneg
X1 inp inn out vpos vneg VFBAMP_RR gbw=4.5meg a0=3meg ro=525 rsat=60 hp=0.01 hn=0.01 iq=0.56m cin=3p
.ends

* TLC272, one amplifier. Supply current 1.12 mA per package. Unity gain
* bandwidth 1.7 MHz (the lower of the two figures TI has published). Output
* reaches the negative rail and stops 1.1 V below the positive rail.
* Open loop output resistance 150 ohm: assumed.
.subckt TLC272_AMP inp inn out vpos vneg
X1 inp inn out vpos vneg VFBAMP gbw=1.7meg a0=200k ro=150 hp=1.1 hn=0.02 iq=0.56m cin=2p
.ends

* ADA4891-3, one amplifier, with its power-down pin.
*   Enabled when PD is above 2.4 V (VS = 5 V) or left open; disabled below.
*   Gain bandwidth 192 MHz, from the 96 MHz bandwidth at a gain of 2.
*   Output swing 0.01 V to 4.98 V into 1 kohm. Quiescent 4.4 mA.
*   Input capacitance 3.2 pF.
.subckt ADA4891_AMP inp inn out vpos vneg pd
Rpd pd vpos 10meg
X1 inp inn no vpos vneg VFBAMP gbw=192meg a0=30k ro=5 hp=0.02 hn=0.01 iq=4.4m cin=3.2p
Ben nen 0 V = 0.5 * (1 + tanh((V(pd) - V(vneg) - 2.4) / 0.05))
* the enable is a controlled conductance: 0.1 ohm when on, 100 Mohm when off
Gen no out cur = V(no, out) * (1e-8 + 10 * V(nen))
Roff out 0 100meg
.ends

* ADA4861-3, one amplifier, with its power-down pin. Current feedback.
*   Powered down when PD is more than 1 V above the negative supply; enabled
*   when PD is lower or left open (Power-Down Pins section).
*   Inverting input resistance 90 ohm. Transresistance 720 kohm.
*   Output swing: 1.1 V of headroom to each rail (150 ohm load, typical).
*   Quiescent 6 mA.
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
* the enable is a controlled conductance: 0.1 ohm when on, 100 Mohm when off
Gen no out cur = V(no, out) * (1e-8 + 10 * V(nen))
Roff out 0 100meg
.ends

* ---------------------------------------------------------------------------
* 74HCT00, one NAND gate. Input threshold 1.4 V (VIL 0.8 V max, VIH 2.0 V min).
* An input that is left open floats at the threshold through 100 Mohm.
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

* ---------------------------------------------------------------------------
* 2N7002NXBK. Threshold 1.6 V, 2.5 ohm at VGS = 5 V, Ciss 23.6 pF, Coss 4.6 pF,
* Crss 3 pF, body diode 0.87 V at 200 mA.
.subckt Q2N7002 d g s
M1 d g s s MN7002
Cgs g s 20.6p
Cgd g d 3p
Cds d s 1.6p
Db s d DB7002
.model MN7002 NMOS(LEVEL=1 VTO=1.6 KP=0.118 LAMBDA=0.005)
.model DB7002 D(IS=1e-12 N=1.3 RS=0.3)
.ends

* ---------------------------------------------------------------------------
* Linear regulators: output is the nominal voltage or the input less the
* dropout, whichever is lower. The load current is drawn from the input.
.subckt LDO vin vout gnd vnom=5 dropout=0.2 ignd=50u rout=0.02
Bo no gnd V = min({vnom}, max(V(vin, gnd) - {dropout}, 0))
Vs no ns 0
Ro ns vout {rout}
Bi vin gnd I = max(I(Vs), 0) + {ignd}
.ends

* Charge pump voltage inverter, averaged: VOUT = -(VIN - IOUT * ROUT), and the
* input supplies the output current.
.subckt INVERTER_AVG vin vout gnd rout=23 iq=50u
Bo no gnd V = -V(vin, gnd)
Vs no ns 0
Ro ns vout {rout}
Bi vin gnd I = max(-I(Vs), 0) + {iq}
.ends

* MAX1720, switched. 12 kHz oscillator. Each of the four switches is 1.84 ohm
* (assumed split), which reproduces the datasheet's 23 ohm output resistance
* with 10 uF capacitors.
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

* ---------------------------------------------------------------------------
* LMH1980 sync separator, reduced to what the video path needs.
*   VIN: sync tip clamp at 0.7 V, slice level 70 mV above it.
*   BPOUT: low for 3.0 us, starting 400 ns after the trailing edge of sync
*     (the SDTV figures from the datasheet tables). A ramp that restarts at
*     the end of every sync pulse measures the time.
*   HSOUT and CSOUT: low while sync is low. The real part gives HSOUT a fixed
*     width; the video path does not depend on it.
*   VSOUT is held high and OEOUT is held high, as for a progressive signal
*     outside vertical sync.
*   Supply current 10.5 mA. Clamp current 2 mA and discharge 2 uA: assumed.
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
* ramp: 1 V per microsecond after sync ends, held at zero during sync, stops at 10 V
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

* ---------------------------------------------------------------------------
* One channel of the LM2406 CRT driver on td-neck-294, used as the load.
*   Gain -14.5. Output 50 V with 3.3 V at the input (VCC = 80 V, VBIAS = 12 V).
*   Rise and fall time 9 ns, modeled as one pole at 39 MHz.
*   Output limits of 10 V and VCC - 5 V: assumed.
*   Input resistance 20 kohm and capacitance 5 pF: assumed. The datasheet
*   calls the input high impedance and gives no figure.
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

* ---------------------------------------------------------------------------
* One channel of the td-neck-cr31 neck board, used as the load: a common
* emitter stage whose base is driven by the video board. The transistor is a
* generic high voltage NPN with the 2N6517's order of gain and capacitance
* (assumed). The 330 ohm and capacitor network is returned to ground.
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
