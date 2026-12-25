"""Turn the board's KiCad netlist into a SPICE circuit.

Every component in the netlist must be handled here. A part with no model
stops the build, so the simulation cannot silently leave a part out.
"""
import re

from models import LIBRARY

_SUFFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "R": 1.0}


def parse_value(text):
    """'0.1uF' -> 1e-7, '1k' -> 1000.0, '75' -> 75.0, '4k7' -> 4700.0."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([pnuµmkKMGR]?)(\d*)\s*(?:F|ohm|Ω)?\s*", text)
    if not m:
        raise ValueError("cannot read component value %r" % text)
    number, suffix, tail = m.groups()
    if tail:
        number = number + "." + tail
    return float(number) * _SUFFIX.get(suffix, 1.0)


# Parts that carry no signal in this simulation.
_IGNORED_PARTS = ("MountingHole", "Conn_", "DB15_", "AT24CS01", "24LC")

# value prefix -> (pin numbers of each amplifier: +in, -in, out, power-down), V+ pin, V- pin, subcircuit
_TRIPLE_AMPS = {
    "ADA4861-3": "ADA4861_AMP",
    "ADA4891-3": "ADA4891_AMP",
}
# dual op amps in the standard 8-pin pinout: value prefix -> subcircuit of one amplifier
_DUAL_AMPS = {
    "TLC272": "TLC272_AMP",
    "TLV9152": "TLV9152_AMP",
}
_TRIPLE_PINS = (("5", "6", "7", "1"), ("12", "13", "14", "2"), ("10", "9", "8", "3"))


class Board:
    def __init__(self, netlist):
        self.netlist = netlist
        names = {}
        for net in netlist.nets:
            names.setdefault(self.node(net), []).append(net)
        clashes = {k: v for k, v in names.items() if len(v) > 1}
        if clashes:
            raise ValueError("nets that map to the same SPICE node: %s" % clashes)

    # ---- node names ----
    @staticmethod
    def node(net):
        """SPICE node name of a KiCad net. '+5V' becomes n_p5v and '-5V' becomes n_m5v."""
        if net == "GND":
            return "0"
        text = net.replace("+", "p").replace("-", "m").replace("~", "n")
        return "n_" + re.sub(r"[^A-Za-z0-9]", "_", text).lower().strip("_")

    def pin(self, ref, pin):
        """SPICE node of a component pin."""
        comp = self.netlist.components[ref]
        if str(pin) in comp.pins:
            return self.node(comp.pins[str(pin)])
        return "nc_%s_%s" % (ref.lower(), pin)

    def flying_cap(self, comp, pin_a, pin_b):
        caps = self.netlist.between(comp.pins[pin_a], comp.pins[pin_b], "C")
        if len(caps) != 1:
            raise ValueError("%s needs exactly one flying capacitor, found %s" % (comp.ref, caps))
        return parse_value(caps[0].value)

    # ---- circuit ----
    def elements(self, pots=None, dip_closed=(1, 2, 3, 4), meters=(), vos=None, switched_pump=False):
        """SPICE lines for the board.

        pots: {ref: position}. Position 0 puts the wiper at pin 3, position 1 at pin 1. Default 0.5.
        dip_closed: which positions of the termination DIP switch are closed.
        meters: (ref, net) pairs. A 0 V source named vm_<ref>_<net node> carries the current
            that flows out of that part into that net.
        vos: {ref: volts} output offset for AD8337 instances.
        switched_pump: model the MAX1720 with its switches for ripple; otherwise averaged.
        """
        pots = pots or {}
        vos = vos or {}
        meters = set(meters)
        lines = []
        used_pots = set()

        def p(comp, number):
            net = comp.pins.get(str(number))
            if net is not None and (comp.ref, net) in meters:
                return "m_%s_%s" % (comp.ref.lower(), self.node(net))
            return self.pin(comp.ref, number)

        for ref, net in sorted(meters):
            lines.append("Vm_%s_%s m_%s_%s %s 0" % (ref.lower(), self.node(net), ref.lower(), self.node(net), self.node(net)))

        for comp in sorted(self.netlist.components.values(), key=lambda c: c.ref):
            ref, value, part = comp.ref, comp.value, comp.part
            if comp.dnp or value.upper() == "DNP":
                continue
            if any(part.startswith(x) or value.startswith(x) for x in _IGNORED_PARTS):
                continue
            if part == "R":
                lines.append("R%s %s %s %g" % (ref, p(comp, 1), p(comp, 2), parse_value(value)))
            elif part in ("C", "C_Polarized", "CP"):
                lines.append("C%s %s %s %g" % (ref, p(comp, 1), p(comp, 2), parse_value(value)))
            elif part in ("R_POT", "R_Potentiometer", "R_Potentiometer_Trim"):
                total = parse_value(value)
                pos = min(max(pots.get(ref, 0.5), 0.0), 1.0)
                used_pots.add(ref)
                lines.append("R%sa %s %s %g" % (ref, p(comp, 1), p(comp, 2), total * (1 - pos) + 0.5))
                lines.append("R%sb %s %s %g" % (ref, p(comp, 2), p(comp, 3), total * pos + 0.5))
            elif part == "SW_DIP_x04":
                for k in range(1, 5):
                    r = 0.05 if k in dip_closed else 1e9
                    lines.append("R%s_%d %s %s %g" % (ref, k, p(comp, k), p(comp, 9 - k), r))
            elif part in ("Jumper_NC_Small", "SolderJumper_2_Bridged"):
                lines.append("R%s %s %s 0.01" % (ref, p(comp, 1), p(comp, 2)))
            elif part in ("Jumper_3_Bridged12", "SolderJumper_3_Bridged12"):
                lines.append("R%s %s %s 0.01" % (ref, p(comp, 1), p(comp, 2)))
            elif part == "2N7002":
                lines.append("X%s %s %s %s Q2N7002" % (ref, p(comp, 3), p(comp, 1), p(comp, 2)))
            elif value.startswith("AD8337"):
                lines.append("X%s %s AD8337 vos=%g" % (ref, " ".join(p(comp, n) for n in range(1, 9)), vos.get(ref, 0.0)))
            elif any(value.startswith(k) for k in _TRIPLE_AMPS):
                sub = next(v for k, v in _TRIPLE_AMPS.items() if value.startswith(k))
                for i, (inp, inn, out, pd) in enumerate(_TRIPLE_PINS, 1):
                    lines.append("X%s_%d %s %s %s %s %s %s %s" % (ref, i, p(comp, inp), p(comp, inn), p(comp, out),
                                                                  p(comp, 4), p(comp, 11), p(comp, pd), sub))
            elif any(value.startswith(k) for k in _DUAL_AMPS):
                sub = next(v for k, v in _DUAL_AMPS.items() if value.startswith(k))
                lines.append("X%s_a %s %s %s %s %s %s" % (ref, p(comp, 3), p(comp, 2), p(comp, 1), p(comp, 8), p(comp, 4), sub))
                lines.append("X%s_b %s %s %s %s %s %s" % (ref, p(comp, 5), p(comp, 6), p(comp, 7), p(comp, 8), p(comp, 4), sub))
            elif value.startswith("74HCT00"):
                for i, (a, b, y) in enumerate((("1", "2", "3"), ("4", "5", "6"), ("9", "10", "8"), ("12", "13", "11")), 1):
                    lines.append("X%s_%d %s %s %s %s %s HCT_NAND" % (ref, i, p(comp, a), p(comp, b), p(comp, y), p(comp, 14), p(comp, 7)))
            elif value.startswith("ADP7142"):
                # pins 1-3 output and sense, 7-8 input, 4 and 9 ground, 5 enable
                lines.append("X%s %s %s %s LDO vnom=5 dropout=0.2 ignd=50u" % (ref, p(comp, 7), p(comp, 1), p(comp, 4)))
            elif value.startswith("ADP7104"):
                # 1 output, 2 sense, 8 input, 3, 6 and 9 ground, 5 enable, 7 power good
                # dropout and ground current: the maximum figures at 300 mA
                lines.append("X%s %s %s %s LDO vnom=5 dropout=0.325 ignd=1.4m" % (ref, p(comp, 8), p(comp, 1), p(comp, 3)))
            elif value.startswith("AP2205"):
                lines.append("X%s %s %s %s LDO vnom=3.3 dropout=0.35 ignd=40u" % (ref, p(comp, 1), p(comp, 5), p(comp, 2)))
            elif value.startswith("MAX1720"):
                # 1 OUT, 2 IN, 3 C1-, 4 GND, 5 SHDN, 6 C1+
                if switched_pump:
                    lines.append("X%s %s MAX1720_SW" % (ref, " ".join(p(comp, n) for n in range(1, 7))))
                else:
                    rout = 14.67 + 1.0 / (12e3 * self.flying_cap(comp, "3", "6"))
                    lines.append("X%s %s %s %s INVERTER_AVG rout=%g iq=50u" % (ref, p(comp, 2), p(comp, 1), p(comp, 4), rout))
                    lines.append("R%s_c1p %s %s 1e9" % (ref, p(comp, 6), p(comp, 4)))
                    lines.append("R%s_c1m %s %s 1e9" % (ref, p(comp, 3), p(comp, 4)))
            elif value.startswith("LM2776"):
                # 1 VOUT, 2 GND, 3 VIN, 4 EN, 5 C1+, 6 C1-
                self.flying_cap(comp, "5", "6")
                lines.append("X%s %s %s %s INVERTER_AVG rout=2.5 iq=100u" % (ref, p(comp, 3), p(comp, 1), p(comp, 2)))
                lines.append("R%s_c1p %s %s 1e9" % (ref, p(comp, 5), p(comp, 2)))
                lines.append("R%s_c1m %s %s 1e9" % (ref, p(comp, 6), p(comp, 2)))
            elif value.startswith("LMH1980"):
                lines.append("X%s %s LMH1980" % (ref, " ".join(p(comp, n) for n in range(1, 11))))
            else:
                raise ValueError("no simulation model for %s (%s, %s)" % (ref, value, part))
        unknown = set(pots) - used_pots
        if unknown:
            raise ValueError("pot settings for parts that are not on the board: %s" % sorted(unknown))
        return lines

    def deck(self, title, body, **kwargs):
        """A complete deck: models, the board, and the test bench lines in body."""
        return [title] + LIBRARY.splitlines() + self.elements(**kwargs) + list(body) + [".end"]
