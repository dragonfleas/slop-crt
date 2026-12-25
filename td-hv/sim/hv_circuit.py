"""Turn the td-hv netlist into a SPICE circuit.

Every component in the netlist must be handled here. A part with no model stops the build,
so the simulation cannot silently leave a part out.
"""
import re

from hv_parts import LIBRARY, SCHMITT_3V3

_SUFFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "": 1.0}

_IGNORED_PARTS = ("MountingHole", "TestPoint", "Conn_")
# value prefix -> on-resistance, avalanche voltage, threshold, body diode emission factor
_FETS = {
    "IMBF170R650": dict(ron=0.65, bv=1700, vt=4.5, nd=4, coss="200p"),
    "BSC16DN25": dict(ron=0.165, bv=250, vt=3, nd=1.2, coss="400p"),
    "BSZ42DN25": dict(ron=0.425, bv=250, vt=3, nd=1.2, coss="200p"),
}
FUSE_OHMS = 0.5


def parse_value(text):
    """'0.1uF' -> 1e-7, '47pF 2000V NP0' -> 4.7e-11, '1M 3000V' -> 1e6, '0.01' -> 0.01."""
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*([pnuµmkKMG]?)(?:F|R|ohm)?(?:\s|$)", text)
    if not m:
        raise ValueError("cannot read component value %r" % text)
    return float(m.group(1)) * _SUFFIX[m.group(2)]


def rating(text):
    """Voltage rating written in a value, such as '4700pF 2000V'. None when the value has none."""
    m = re.search(r"(\d+)\s*V\b", text)
    return float(m.group(1)) if m else None


class Circuit:
    def __init__(self, netlist, flyback):
        self.netlist = netlist
        self.flyback = flyback
        names = {}
        for net in netlist.nets:
            names.setdefault(self.node(net), []).append(net)
        clashes = {k: v for k, v in names.items() if len(v) > 1}
        if clashes:
            raise ValueError("nets that map to the same SPICE node: %s" % clashes)

    @staticmethod
    def node(net):
        if net == "GND":
            return "0"
        text = net.replace("+", "p").replace("-", "m").replace("~", "n")
        return "n_" + re.sub(r"[^A-Za-z0-9]", "_", text).lower().strip("_")

    def pin(self, ref, pin):
        comp = self.netlist.components[ref]
        if str(pin) in comp.pins:
            return self.node(comp.pins[str(pin)])
        return "nc_%s_%s" % (ref.lower(), pin)

    def populated(self, ref):
        return not self.netlist.components[ref].dnp

    def elements(self, jumper_closed=True, pot=0.5, values=None, removed=(), schmitt="typical"):
        """SPICE lines for the board.

        jumper_closed: JP1, which connects the primary to HT past the half bridge.
        pot: position of RV1, 0 with the wiper at pin 1 and 1 with the wiper at pin 3.
        values: {ref: value text} in place of the schematic values.
        removed: refs to leave out, for a part that has failed open.
        schmitt: which pair of input thresholds a Schmitt trigger gate has, a key of SCHMITT_3V3.
        """
        values = values or {}
        lines = []
        p = self.pin
        for ref in sorted(self.netlist.components):
            comp = self.netlist.components[ref]
            value = values.get(ref, comp.value)
            if comp.dnp or ref in removed or comp.part.startswith(_IGNORED_PARTS):
                continue
            if comp.part == "R":
                lines.append("R%s %s %s %.6g" % (ref, p(ref, 1), p(ref, 2), parse_value(value)))
            elif comp.part in ("C", "C_Polarized"):
                lines.append("C%s %s %s %.6g" % (ref, p(ref, 1), p(ref, 2), parse_value(value)))
            elif comp.part == "R_Potentiometer":
                total = parse_value(value)
                lines.append("R%sa %s %s %.6g" % (ref, p(ref, 1), p(ref, 2), max(total * pot, 1.0)))
                lines.append("R%sb %s %s %.6g" % (ref, p(ref, 2), p(ref, 3), max(total * (1 - pot), 1.0)))
            elif comp.part == "Fuse":
                lines.append("R%s %s %s %g" % (ref, p(ref, 1), p(ref, 2), FUSE_OHMS))
            elif comp.part.startswith("Jumper"):
                lines.append("R%s %s %s %s" % (ref, p(ref, 1), p(ref, 2), "1m" if jumper_closed else "1g"))
            elif comp.part == "LED":
                lines.append("D%s %s %s LED_RED" % (ref, p(ref, 2), p(ref, 1)))
            elif value.startswith("BAT54A"):
                lines.append("D%s_1 %s %s BAT54" % (ref, p(ref, 3), p(ref, 1)))
                lines.append("D%s_2 %s %s BAT54" % (ref, p(ref, 3), p(ref, 2)))
                lines.append("R%s_1 %s 0 1g" % (ref, p(ref, 1)))
            elif any(value.startswith(k) for k in _FETS):
                f = next(v for k, v in _FETS.items() if value.startswith(k))
                # KiCad names repeated pins S_1, S_2 and so on
                pins = {}
                for number in sorted(comp.functions, key=int):
                    pins.setdefault(comp.functions[number].split("_")[0], number)
                drain, source = pins["D"], pins["S"]
                lines.append("X%s %s %s %s NFET ron=%g vt=%g nd=%g coss=%s bv=%g" % (
                    ref, p(ref, drain), p(ref, pins["G"]), p(ref, source), f["ron"], f["vt"], f["nd"], f["coss"], f["bv"]))
            elif value.startswith("74HC00"):
                for a, b, y in ((1, 2, 3), (4, 5, 6), (9, 10, 8), (12, 13, 11)):
                    lines.append("X%s_%d %s %s %s %s NAND2" % (ref, y, p(ref, a), p(ref, b), p(ref, y), p(ref, 14)))
                    lines.append("R%s_%d %s 0 1g" % (ref, y, p(ref, y)))
            elif value.startswith("74HC132"):
                rising, falling = SCHMITT_3V3[schmitt]
                for a, b, y in ((1, 2, 3), (4, 5, 6), (9, 10, 8), (12, 13, 11)):
                    lines.append("X%s_%d %s %s %s %s NAND2S vtp=%g vtn=%g" % (
                        ref, y, p(ref, a), p(ref, b), p(ref, y), p(ref, 14), rising, falling))
                    lines.append("R%s_%d %s 0 1g" % (ref, y, p(ref, y)))
            elif value.startswith("LM2903"):
                lines.append("X%s_a %s %s %s %s COMP_OC" % (ref, p(ref, 3), p(ref, 2), p(ref, 1), p(ref, 4)))
                lines.append("X%s_b %s %s %s %s COMP_OC" % (ref, p(ref, 5), p(ref, 6), p(ref, 7), p(ref, 4)))
            elif value.startswith("2ED2101"):
                lines.append("X%s %s HB_DRIVER" % (ref, " ".join(p(ref, n) for n in range(1, 9))))
            elif value.startswith("MCP1416"):
                lines.append("X%s %s %s %s %s GATE_DRIVER" % (ref, p(ref, 3), p(ref, 5), p(ref, 2), p(ref, 4)))
            elif value.startswith("AP2205"):
                lines.append("X%s %s %s %s LDO33" % (ref, p(ref, 1), p(ref, 5), p(ref, 2)))
            elif value.startswith("053X0528"):
                lines.append("X%s %s tb_anode FLYBACK" % (ref, " ".join(p(ref, n) for n in range(1, 11))))
                for n in range(1, 11):
                    lines.append("R%s_leak%d %s 0 1g" % (ref, n, p(ref, n)))
            else:
                raise ValueError("no simulation model for %s (%s, %s)" % (ref, comp.part, value))
        return lines

    def deck(self, title, bench, **options):
        return [title] + LIBRARY.strip().splitlines() + self.flyback.subcircuit() + self.elements(**options) + list(bench) + [".end"]
