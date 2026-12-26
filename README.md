> this is a slop fork of the genius tdaede's open source crt chassis design to help speed up iteration, i don't intend to push this upstream ever, don't ask me to, use at your own risk, with any luck we'll end up accidentally blasting xrays straight into our face if we use this

___

# td-crt

This repo contains work-in-progress electronics that drive a CRT monitor, also called a CRT chassis. It is a fork of [tdaede/td-crt](https://github.com/tdaede/td-crt).

A CRT chassis produces lethal voltages, and a tube can emit X-rays when its high voltage is set too high. The changes made in this fork are checked with simulation and automated tests, and are untested on hardware.

## Projects

Each folder is a separate KiCad project. The files were saved by KiCad versions 5 through 10.

### Main board

* **[td-deflect](td-deflect/)** is the main PCB, at revision 0.3. It holds the STM32G474 microcontroller, the horizontal and vertical deflection circuits, the degaussing circuit, and the sockets for the B+ supply modules. The folder also holds the firmware (`td-deflect-firmware`), the firmware logic that runs without the hardware (`td-deflect-core`), a desktop control program (`td-deflect-gui`), and the serial protocol they share (`td-crt-protocol`). The firmware locks to 15 kHz video only.

### Power

* **[td-bplus-psu](td-bplus-psu/)** is a plug-in boost converter module based on the LT3758A, with a trimmer that sets its output voltage. The main board takes several of them.
* **[td-bplus-psu-gan](td-bplus-psu-gan/)** is a version of td-bplus-psu for a GaN transistor.
* **[td-split-rail-psu](td-split-rail-psu/)** is a split-rail supply module based on the BD9G341A buck converter.
* **[td-hv](td-hv/)** is the high-voltage supply. It drives a 053X0528-001 replacement flyback, which also provides the focus and screen voltages.
* **[td-180v](td-180v/)** is a 180 V and heater boost converter that mounts on a neck board and supplies the cathode amplifiers. Its README describes the design as too noisy for practical use.

### Video

* **[td-rgbinput-lm1205](td-rgbinput-lm1205/)** is the RGB input board that matches td-deflect revision 0.3. It uses the LM1205 video preamplifier, which is out of production, and the LMH1980 sync separator.
* **[td-rgbinput](td-rgbinput/)** is an RGB input board that uses parts still in production: three AD8337 variable-gain amplifiers, an ADA4891-3 output amplifier and the LMH1980 sync separator. It is at revision 1.2, which matches td-deflect revision 0.3 and td-neck-294. Revision 1.2 exists as design files and has not been built.
* **[td-combined-remote](td-combined-remote/)** is a potentiometer board for the picture controls. It has one connector for the video controls and one for the geometry controls.
* **[td-rgbinput-remote](td-rgbinput-remote/)** is a potentiometer board for the video controls only.
* **[td-neck-294](td-neck-294/)** is a neck board with an LM2406 cathode driver.
* **[td-neck-cr31](td-neck-cr31/)** is a neck board with discrete 2N6517 cathode amplifiers.

### Other

* **[td-rgb](td-rgb/)** is an old RGB mod PCB that is unrelated to the chassis.

## Tests

The firmware logic has unit tests, and a test that checks the firmware's pin map against the board files. Run them from `td-deflect/td-deflect-core`:

```
cargo test
```

td-deflect has electrical tests that simulate its horizontal stage, its vertical stage and its heater supply from the schematic and the firmware source. They need KiCad 10 and Python 3, and [td-deflect/sim/README.md](td-deflect/sim/README.md) describes the setup and the results. Run them from the repository root:

```
python -m unittest discover -s td-deflect/sim -v
```

td-rgbinput has electrical tests that simulate the board from its schematic, and layout checks. They need KiCad 10 and Python 3, and [td-rgbinput/sim/README.md](td-rgbinput/sim/README.md) describes the setup. Run them from the repository root:

```
python -m unittest discover -s td-rgbinput/sim -v
```

## Ordering

td-hv and td-rgbinput each have a bill of materials with part numbers in `BOM.md`. `tools/fab.py` checks a board and writes its Gerber, drill, position and Digi-Key list files, as the README of each board describes:

```
python tools/fab.py td-hv
python tools/fab.py td-rgbinput
```

The script has tests, which run from the repository root:

```
python -m unittest discover -s tools
```
