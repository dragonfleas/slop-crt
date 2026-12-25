"""Model of the 053X0528-001 flyback, built from the inductances noted on the flyback sheet.

The schematic note gives the inductance between pairs of pins. One winding's inductance sets its
turns ratio to the primary. A pair measured in series gives the sense of two windings relative
to each other and how well they are coupled.

The note says nothing about the high-voltage winding, the coupling to the primary, or the winding
resistances. Those values are the assumptions listed in ASSUMED, and the tests vary them.
"""
import math
import re

_UNIT = {"mH": 1e-3, "uH": 1e-6, "µH": 1e-6}

# Not on the schematic and not measured. README.md lists these under Assumptions.
ASSUMED = {
    "primary_leakage": 0.02,     # fraction of the primary inductance that does not couple
    "primary_ohms": 1.5,
    "hv_ratio": 28.0,            # high-voltage winding turns over primary turns
    "hv_leakage": 0.10,
    "hv_ohms": 300.0,
    "hv_capacitance": 0.0,       # farads across the high-voltage winding, as seen from the primary
    "bleeder_ohms": 300e6,       # focus and screen divider, anode to pin 7
    "core_loss_ohms": 1e6,
    "heater_sense": 1,           # sense of the pin 7 windings relative to the primary: unknown
}


def read_measurements(schematic_text):
    """{(pin, pin): henries} from the note on the flyback sheet. Pairs marked 'nc' are left out."""
    note = next((m for m in re.findall(r'\(text "((?:[^"\\]|\\.)*)"', schematic_text) if "1-2:" in m), None)
    if note is None:
        raise ValueError("the flyback sheet has no note with the winding inductances")
    out = {}
    for a, b, number, unit in re.findall(r"(\d+)-(\d+):\s*([\d.]+)\s*(mH|uH|µH)", note):
        out[(int(a), int(b))] = float(number) * _UNIT[unit]
    return out


def coupling(measured, common, a, b):
    """Coupling factor of the windings common-a and common-b, from the a-b measurement.

    Positive when a and b move the same way relative to the common pin."""
    la, lb = measured[tuple(sorted((common, a)))], measured[tuple(sorted((common, b)))]
    lab = measured[tuple(sorted((a, b)))]
    return (la + lb - lab) / (2 * math.sqrt(la * lb))


class Flyback:
    def __init__(self, measured, **assumed):
        unknown = set(assumed) - set(ASSUMED)
        if unknown:
            raise ValueError("unknown flyback parameters: %s" % sorted(unknown))
        self.measured = measured
        self.p = dict(ASSUMED, **assumed)
        self.lp = measured[(1, 2)]
        k45 = coupling(measured, 3, 4, 5)
        k56 = coupling(measured, 3, 5, 6)
        k910 = coupling(measured, 7, 9, 10)
        self.k = {"4-5": k45, "5-6": k56, "9-10": k910}
        # leakage fraction of each winding, from the coupling inside its group
        leak45 = 1 - abs(k45)
        leak6 = 1 - k56 * k56 / (1 - leak45)
        leak910 = 1 - abs(k910)
        self.leakage = {4: leak45, 5: leak45, 6: leak6, 9: leak910, 10: leak910}
        # sense relative to pin 4. Pin 4 is positive while the primary switch is on (see README.md).
        sense = {4: 1, 5: 1 if k45 > 0 else -1}
        sense[6] = sense[5] * (1 if k56 > 0 else -1)
        sense[9] = self.p["heater_sense"]
        sense[10] = sense[9] * (1 if k910 > 0 else -1)
        self.sense = sense
        self.lm = self.lp * (1 - self.p["primary_leakage"])
        self.ratio = {}
        for pin, common in ((4, 3), (5, 3), (6, 3), (9, 7), (10, 7)):
            l = measured[tuple(sorted((common, pin)))]
            self.ratio[pin] = sense[pin] * math.sqrt(l * (1 - self.leakage[pin]) / self.lm)

    def retrace_time(self, capacitance):
        """Half period of the primary with the retrace capacitor."""
        return math.pi * math.sqrt(self.lp * capacitance)

    def subcircuit(self, name="FLYBACK"):
        """SPICE subcircuit with nodes p1 to p10 and anode.

        One node, core, carries the voltage across the magnetizing inductance as seen from the
        primary. Each winding is a source of ratio times that voltage in series with its leakage
        inductance and resistance, and returns ratio times its current to the core node."""
        p = self.p
        lines = [".subckt %s p1 p2 p3 p4 p5 p6 p7 p8 p9 p10 anode" % name,
                 "Lm core 0 %.6g" % self.lm, "Rcore core 0 %.6g" % p["core_loss_ohms"]]

        def winding(tag, dot, other, ratio, leak_h, ohms):
            lines.extend(["E%s w%sa %s core 0 %.6g" % (tag, tag, other, ratio),
                          "V%s w%sa w%sb 0" % (tag, tag, tag),
                          "L%s w%sb w%sc %.6g" % (tag, tag, tag, leak_h),
                          "R%s w%sc %s %.6g" % (tag, tag, dot, ohms),
                          "F%s core 0 V%s %.6g" % (tag, tag, ratio)])

        winding("pri", "p2", "p1", 1.0, self.lp * p["primary_leakage"], p["primary_ohms"])
        for pin, common in ((4, 3), (5, 3), (6, 3), (9, 7), (10, 7)):
            l = self.measured[tuple(sorted((common, pin)))]
            winding("t%d" % pin, "p%d" % pin, "p%d" % common, self.ratio[pin], l * self.leakage[pin], 0.2)
        # High-voltage winding: positive at the rectifier end during the flyback pulse.
        n = p["hv_ratio"]
        winding("hv", "hvtop", "p8", -n, self.lm * n * n * p["hv_leakage"], p["hv_ohms"])
        if p["hv_capacitance"]:
            lines.append("Chv hvtop p8 %.6g" % (p["hv_capacitance"] / (n * n)))
        lines.extend(["Dhv hvtop anode DHV", ".model DHV D(Is=1e-12 N=40 Rs=2k Cjo=0.5p)",
                      "Rbleed anode p7 %.6g" % p["bleeder_ohms"], "Ranode anode 0 1e12", ".ends"])
        return lines
