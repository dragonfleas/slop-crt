**td-deflect** is the primary PCB of td-crt, containing most of the pieces of a complete chassis.

The chassis is a multisync design with separate HV and deflection, allowing arbitrary scan rates, within the voltage and current limits of the ciruit.

RGB input
---------

There is a completely analog RGB path, based on a M51387P RGB amplifier IC. While effective, the chip has been out of production for a long time and therefore the **td-rgbinput** board exists as a future design that eliminates the IC.

Sync processing
---------------

The sync is separated by a LMH1980 sync separator IC. This is responsible for AC coupling the sync input, and separating it into separate H and V syncs (in the case of composite sync). It is also relied on for the back porch output, which is fed in to the clamping circuts, and the odd/even output, which is used for interlacing support.

Horizontal PLL
--------------

There is no analog horizontal PLL - instead, the horizontal sync is fed directly into the timers of the STM32F7. A software PLL is implemented using the internal timers. While this leads to quite robust sync processing, it also results in a minimum PLL jitter of a single clock period of 4.6ns. This is adequate for 15kHz content but not ideal. A future board may use the STM32G4 instead, which has an internal DLL that leads to minimum jitter on the order of 184ps.

Vertical ramp generator
-----------------------

The vertical ramp is generated in software. A software correction is applied for linearity, after which the firmware calculates the duty of the vertical amplifier from it.

Vertical amplifier
------------------

The vertical amplifier of revision 0.3 is a class D full bridge (Q501 to Q504) with an LC output filter and a 10 milliohm current sense resistor. It replaces the discrete class AB amplifier that this document described before.

The firmware sets the duty of the bridge by feed-forward from the yoke resistance and inductance in `v_class_d.rs`. The sensed current feeds the scan fault and has no part in the drive.

The schematic feeds the bridge from 48V. The firmware calculates the drive for 20V, and [sim/README.md](sim/README.md) lists the effect under its limits.

Horizontal circuit
------------------

The horizontal circuit is a classic CRT horizontal class-C amplifier, which recovers the energy stored in the yoke for retrace.

The horizontal output transistor is a silicon carbide MOSFET for its very high voltage handling abilities. BJT-based HOTs are still manufactured as a backup option, however SiC MOSFETs are actually cheaper now and offer better performance. In addition, their intrinisic body diode renders an external freewheeling diode unnecessary.

A fixed film cap is used as the retrace timing capacitor.

There is a bank of 4 switchable S-capacitors allowing for 16 total possible S correction values.

There is no E-W correction or horizontal DC bias adjustment.

There is a current sense transformer provided for current feedback, but it is currently untested.

B+ power supply
---------------

The B+ power supply is a 100-200V boost converter to power the horizontal deflection circuits. It is based on a LT3758A asynchronous boost controller and is capable of up to 500mA of output current. It is currently thermally limited and could use a bit of work to increase efficiency and therefore boost the output power.

12V power supply
----------------

There is a 12V buck converter for 12V.

Negative 12V power supply
-----------------

There is a boost topology -12V converter. It currently does not work.


Heater power supply
-------------------

A BD9G341AEFJ buck converter (U7) supplies the heater through the 2A fuse F3. R7 (5.36k) and R8 (1k) set 6.36V.

Revision 0.3 was drawn with 11k for R7, which sets 12V on a 6.3V heater. The change is a different resistor value on the same footprint, and the layout is the same.

![Heater supply with 11k and with 5.36k at R7](images/schematic-heater-r7.png)

Untested.

HV circuit
----------

Part of an extremely basic HV driver is present on the PCB, but is untested.

Simulation
----------

The folder [sim](sim/) holds tests that simulate the horizontal stage, the vertical stage and the heater supply from the schematic and the firmware source. [sim/README.md](sim/README.md) has the setup, the results and the limits found in revision 0.3.

Software
--------

The on-board STM32 handles horizontal and vertical deflection, though the rest of the board runs without software intervention. The software is based on the [RTIC](https://rtic.rs) framework and written in Rust. It provides a very primitive serial interface to upload configuration and download runtime statistics. The software is also responsible for implementing all of the self protection logic.

There is a companion desktop GTK4 app with an extremely basic "remote" GUI.
