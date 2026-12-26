import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "..", "td-rgbinput", "sim"))
sys.path.append(os.path.join(HERE, "..", "..", "td-hv", "sim"))

from hv_circuit import _FETS as HV_FETS, Circuit, parse_value    # noqa: E402
from hv_parts import LIBRARY                   # noqa: E402

FETS = dict(HV_FETS, **{
    "G3R450MT17J": dict(ron=0.63, bv=1700, vt=2.7, nd=4, coss="20p"),
    "IPD50R380CE": dict(ron=0.38, bv=550, vt=3, nd=1.2, coss="130p"),
    "BSC340N08": dict(ron=0.034, bv=80, vt=3, nd=1.2, coss="156p"),
})
DUAL_DRIVER_CHANNELS = ((2, 7), (4, 5))
INDUCTOR_OHMS = 0.16
IGNORED_PARTS = ("MountingHole", "TestPoint", "Conn_", "Barrel_Jack", "USB_C")
SENSE_AMPLIFIERS = ("INA181", "AD8417")


def inductance(text):
    return parse_value(re.sub(r"H\s*$", "", text.strip()))


class Stage(Circuit):
    def __init__(self, netlist, sheet):
        super().__init__(netlist, None)
        self.sheet = sheet

    def parts(self):
        return sorted(ref for ref, comp in self.netlist.components.items() if comp.sheet == self.sheet)

    def elements(self, values=None, removed=()):
        values = values or {}
        lines = []
        p = self.pin
        for ref in self.parts():
            comp = self.netlist.components[ref]
            value = values.get(ref, comp.value)
            if comp.dnp or ref in removed or comp.part.startswith(IGNORED_PARTS):
                continue
            if comp.part == "R":
                lines.append("R%s %s %s %.6g" % (ref, p(ref, 1), p(ref, 2), parse_value(value)))
            elif comp.part in ("C", "C_Polarized"):
                lines.append("C%s %s %s %.6g" % (ref, p(ref, 1), p(ref, 2), parse_value(value)))
            elif comp.part == "L":
                lines.append("L%s %s %s_r %.6g" % (ref, p(ref, 1), p(ref, 2), inductance(value)))
                lines.append("R%s_dcr %s_r %s %g" % (ref, p(ref, 2), p(ref, 2), INDUCTOR_OHMS))
            elif any(value.startswith(k) for k in FETS):
                f = next(v for k, v in FETS.items() if value.startswith(k))
                pins = {}
                for number in sorted(comp.functions, key=int):
                    pins.setdefault(comp.functions[number].split("_")[0], number)
                lines.append("X%s %s %s %s NFET ron=%g vt=%g nd=%g coss=%s bv=%g" % (
                    ref, p(ref, pins["D"]), p(ref, pins["G"]), p(ref, pins["S"]), f["ron"], f["vt"], f["nd"],
                    f["coss"], f["bv"]))
            elif "2ED2101" in value:
                lines.append("X%s %s HB_DRIVER" % (ref, " ".join(p(ref, n) for n in range(1, 9))))
            elif value.startswith("MCP1416"):
                lines.append("X%s %s %s %s %s GATE_DRIVER" % (ref, p(ref, 3), p(ref, 5), p(ref, 2), p(ref, 4)))
            elif value.startswith("MIC4427"):
                for channel, (inp, out) in enumerate(DUAL_DRIVER_CHANNELS):
                    lines.append("X%s_%d %s %s %s %s GATE_DRIVER" % (ref, channel, p(ref, inp), p(ref, out), p(ref, 6),
                                                                      p(ref, 3)))
            elif value.startswith(SENSE_AMPLIFIERS):
                continue
            else:
                raise ValueError("no simulation model for %s (%s, %s)" % (ref, comp.part, value))
        return lines

    def deck(self, title, bench, **options):
        return [title] + LIBRARY.strip().splitlines() + self.elements(**options) + list(bench) + [".end"]
