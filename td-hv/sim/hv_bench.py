import bisect
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "..", "td-rgbinput", "sim"))

import kicad      # noqa: E402
import ngspice    # noqa: E402
from flyback import Flyback, read_measurements    # noqa: E402
from hv_circuit import Circuit                    # noqa: E402

SCHEMATIC = os.environ.get("TD_HV_SCHEMATIC") or os.path.join(HERE, "..", "td-hv.kicad_sch")
MEASURED_PART = os.environ.get("TD_HV_MEASURED") or os.path.join(HERE, "measured.json")
MEASURED_PARAMETERS = ("primary_ohms", "hv_ratio", "bleeder_ohms")

LINE = 63.556e-6
FIRMWARE_SOURCE = os.path.join(HERE, "..", "..", "td-deflect")
FIRMWARE_FILES = ("td-deflect-core/src/eht.rs", "td-deflect-core/src/bridge.rs", "td-deflect-core/src/beam.rs",
                  "td-crt-protocol/src/lib.rs")
EARLIER_FIRMWARE_ON_TIME = 5483 / 170e6
EDGE = 30e-9
FAST_RESET = "1nF"
GATE_INPUTS = ("1", "2", "4", "5", "9", "10", "12", "13")
J1 = {"12v": 1, "ht": 3, "pwm": 5, "hv_hi": 6, "hv_lo": 7, "protect": 8, "tertiary": 9, "drain_sense": 10,
      "beam": 11, "divider": 12, "current": 13}

_cache = {}


def firmware_text():
    if "firmware" not in _cache:
        text = ""
        for source in FIRMWARE_FILES:
            with open(os.path.join(FIRMWARE_SOURCE, source), encoding="utf-8") as f:
                text += f.read()
        _cache["firmware"] = text
    return _cache["firmware"]


def firmware_constant(name):
    return int(re.search(r"const %s: u\d+ = ([\d_]+);" % name, firmware_text()).group(1).replace("_", ""))


def firmware_float(name):
    return float(re.search(r"const %s: f32 = ([\d_.]+);" % name, firmware_text()).group(1).replace("_", ""))


def firmware_timing():
    return (firmware_constant("RETRACE_ALLOWANCE_NS") * 1e-9,
            firmware_constant("ON_TIME_NUMERATOR") / firmware_constant("ON_TIME_DENOMINATOR"))


def firmware_bridge_timing():
    return {"lead": firmware_constant("LEAD_NS") * 1e-9, "dead": firmware_constant("DEAD_NS") * 1e-9}


def firmware_charge_limit(period):
    return period - firmware_constant("RETRACE_ALLOWANCE_NS") * 1e-9 - firmware_constant("LEAD_NS") * 1e-9


def firmware_start_delay():
    return firmware_constant("START_DELAY_NS") * 1e-9


def firmware_start(period, lines, ramp=None):
    if ramp is None:
        ramp = firmware_constant("START_RAMP_NS") * 1e-9
    full = firmware_on_time(period)
    return [full * min(1.0, (line + 1) * period / ramp) for line in range(lines)]


def firmware_on_time(period):
    allowance, share = firmware_timing()
    return max(0.0, share * (period - allowance))


FIRMWARE_ON_TIME = firmware_on_time(LINE)


def half_bridge_drive(charge, lines, period=LINE, on_time=None, lead=None, dead=None):
    timing = firmware_bridge_timing()
    lead = timing["lead"] if lead is None else lead
    dead = timing["dead"] if dead is None else dead
    if on_time is None:
        on_time = firmware_on_time(period)
    charges = [charge] * (lines + 1) if isinstance(charge, (int, float)) else list(charge)
    charges += [charges[-1]] * (lines + 1 - len(charges))
    high, low, low_from = [], [], None
    for line in range(lines + 1):
        off = line * period + on_time - lead
        if charges[line] > 0:
            on = off - charges[line]
            if low_from is not None:
                low.append((low_from, on - dead))
            high.append((on, off))
            low_from = off + dead
        elif low_from is None:
            low_from = 0.0
    low.append((low_from, (lines + 2) * period))

    def source(windows):
        points = ["0 0"]
        for start, stop in windows:
            if stop <= 0:
                continue
            if start <= 0:
                points = ["0 3.3"]
            else:
                points.append("%.9g 0 %.9g 3.3" % (start, start + EDGE))
            points.append("%.9g 3.3 %.9g 0" % (stop, stop + EDGE))
        return "PWL(%s)" % " ".join(points)
    return source(high), source(low)


def netlist():
    if "netlist" not in _cache:
        _cache["netlist"] = kicad.export_netlist(SCHEMATIC)
    return _cache["netlist"]


def measurements():
    if "measured" not in _cache:
        sheet = os.path.join(os.path.dirname(SCHEMATIC), "flyback.kicad_sch")
        with open(sheet, encoding="utf-8") as f:
            _cache["measured"] = read_measurements(f.read())
    return _cache["measured"]


def measured_part(path=None):
    with open(path or MEASURED_PART, encoding="utf-8") as f:
        entered = json.load(f)
    part = {name: float(entered[name]) for name in MEASURED_PARAMETERS if entered.get(name) is not None}
    pairs = {}
    for pair, millihenries in (entered.get("inductances_mh") or {}).items():
        if millihenries is not None:
            a, b = sorted(int(pin) for pin in pair.split("-"))
            pairs[(a, b)] = float(millihenries) * 1e-3
    if pairs:
        part["inductances"] = pairs
    return part


class Trace:
    def __init__(self, vectors, start):
        self.v = vectors
        self.time = vectors["time"]
        self.start = start

    def window(self, name, t0=None, t1=None):
        i = bisect.bisect_left(self.time, self.start if t0 is None else t0)
        j = len(self.time) if t1 is None else bisect.bisect_right(self.time, t1)
        return self.v[name][i:j]

    def low(self, name, t0=None, t1=None):
        return min(self.window(name, t0, t1))

    def high(self, name, t0=None, t1=None):
        return max(self.window(name, t0, t1))

    def mean(self, name, t0=None, t1=None):
        i = bisect.bisect_left(self.time, self.start if t0 is None else t0)
        j = len(self.time) if t1 is None else bisect.bisect_right(self.time, t1)
        total = sum(0.5 * (self.v[name][k] + self.v[name][k + 1]) * (self.time[k + 1] - self.time[k]) for k in range(i, j - 1))
        return total / (self.time[j - 1] - self.time[i])

    def at(self, name, t):
        return self.v[name][min(bisect.bisect_left(self.time, t), len(self.time) - 1)]

    def difference(self, a, b, t0=None, t1=None):
        return [x - y for x, y in zip(self.window(a, t0, t1), self.window(b, t0, t1))]

    def width_above(self, name, level, t0=None, t1=None):
        i = bisect.bisect_left(self.time, self.start if t0 is None else t0)
        j = len(self.time) if t1 is None else bisect.bisect_right(self.time, t1)
        return sum(self.time[k + 1] - self.time[k] for k in range(i, j - 1) if self.v[name][k] > level)


class Bench:
    def __init__(self, inductances=None, **flyback_parameters):
        self.net = netlist()
        self.flyback = Flyback({**measurements(), **(inductances or {})}, **flyback_parameters)
        self.circuit = Circuit(self.net, self.flyback)
        c = self.circuit
        self.j1 = {name: c.pin("J1", pin) for name, pin in J1.items()}
        self.drain = c.pin("Q12", 8)
        self.gate = c.pin("Q12", 1)
        self.primary_top = c.pin("L1", 2)
        self.tap = {n: c.pin("L1", n) for n in range(1, 11)}
        self.bridge_node = c.pin("Q2", 5)
        self.bootstrap = c.pin("U4", 8)
        self.high_gate = c.pin("Q1", 4)
        self.low_gate = c.pin("Q2", 4)
        self.anode = "tb_anode"
        self.threshold = c.pin("U2", 3)
        self.detector = c.pin("U2", 2)
        self.reset = self.reset_capacitor = None
        gates = self.net.components.get("U1")
        if gates is not None and gates.value.startswith("74HC132"):
            for pin in GATE_INPUTS:
                for ref, _ in self.net.nets[gates.pins[pin]]:
                    part = self.net.components[ref]
                    if part.part == "C" and "GND" in part.pins.values():
                        self.reset, self.reset_capacitor = c.pin("U1", int(pin)), ref

    def source_lines(self, ht, period, on_time, pwm, hv_hi, hv_lo, beam, tube_farads, ht_step, stick_at=None,
                     on_times=None):
        j = self.j1
        lines = ["Vtb12 %s 0 12" % j["12v"]]
        if ht_step:
            at, level = ht_step
            lines.append("Vtbht %s 0 PWL(0 %g %.9g %g %.9g %g)" % (j["ht"], ht, at, ht, at + 20e-6, level))
        else:
            lines.append("Vtbht %s 0 %g" % (j["ht"], ht))
        if pwm == "pulse" and on_times is not None:
            points = ["0 0"]
            for line, width in enumerate(on_times):
                if width > 2 * EDGE:
                    at = line * period + EDGE
                    points.append("%.9g 0 %.9g 3.3 %.9g 3.3 %.9g 0" % (at, at + EDGE, at + width, at + width + EDGE))
            lines.append("Vtbpwm tb_pwm 0 PWL(%s)" % " ".join(points))
            lines.append("Rtbpwm tb_pwm %s 50" % j["pwm"])
        elif pwm == "pulse" and stick_at is not None:
            lines.append("Vtbpulse tb_pulse 0 PULSE(0 3.3 0 %g %g %.9g %.9g)" % (EDGE, EDGE, on_time - EDGE, period))
            lines.append("Vtbstick tb_stick 0 PWL(0 0 %.9g 0 %.9g 3.3)" % (stick_at, stick_at + EDGE))
            lines.append("Btbpwm tb_pwm 0 V = max(V(tb_pulse), V(tb_stick))")
            lines.append("Rtbpwm tb_pwm %s 50" % j["pwm"])
        elif pwm == "pulse":
            lines.append("Vtbpwm tb_pwm 0 PULSE(0 3.3 0 %g %g %.9g %.9g)" % (EDGE, EDGE, on_time - EDGE, period))
            lines.append("Rtbpwm tb_pwm %s 50" % j["pwm"])
        elif pwm == "high":
            lines.append("Vtbpwm tb_pwm 0 PWL(0 0 100u 0 100.1u 3.3)")
            lines.append("Rtbpwm tb_pwm %s 50" % j["pwm"])
        elif pwm == "low":
            lines.append("Rtbpwm %s 0 50" % j["pwm"])
        elif pwm != "open":
            raise ValueError(pwm)
        for name, level in (("hv_hi", hv_hi), ("hv_lo", hv_lo)):
            if isinstance(level, str):
                lines.append("Vtb%s tb_%s 0 %s" % (name, name, level))
            else:
                lines.append("Vtb%s tb_%s 0 %g" % (name, name, level))
            lines.append("Rtb%s tb_%s %s 50" % (name, name, j[name]))
        for name in ("protect", "tertiary", "drain_sense", "beam", "divider", "current"):
            lines.append("Rtbin_%s %s 0 100meg" % (name, j[name]))
        lines.append("Ctbtube %s 0 %.6g" % (self.anode, tube_farads))
        if beam:
            lines.append("Btbbeam %s 0 I = %.6g * (0.5 + 0.5 * tanh((V(%s) - 500) / 100))" % (self.anode, beam, self.anode))
        lines.append(".options method=gear reltol=1e-3 abstol=1e-9 vntol=1e-4")
        return lines

    def regulated(self, charge, cycles=70, **arguments):
        high, low = half_bridge_drive(charge, cycles, arguments.get("period", LINE), arguments.get("on_time"))
        return self.run(jumper_closed=False, hv_hi=high, hv_lo=low, cycles=cycles, **arguments)

    def run(self, ht=123.0, period=LINE, on_time=None, pwm="pulse", hv_hi=0.0, hv_lo=0.0, beam=0.0,
            tube_farads=100e-12, cycles=45, keep=3, ht_step=None, stick_at=None, extra_vectors=(), step=50e-9,
            full_reset=False, on_times=None, **board):
        board.setdefault("pot", 1.0)
        if self.reset_capacitor and not full_reset:
            board = dict(board, values=dict({self.reset_capacitor: FAST_RESET}, **(board.get("values") or {})))
        if on_time is None:
            on_time = firmware_on_time(period)
        if on_times is not None:
            on_times = tuple(on_times)[:cycles]
        key = repr((self.flyback.p, sorted(self.flyback.measured.items()), ht, period, on_time, pwm, hv_hi, hv_lo, beam, tube_farads, cycles, keep, ht_step, stick_at,
                    extra_vectors, step, on_times, sorted(board.items())))
        if key in _cache:
            return _cache[key]
        stop = cycles * period
        start = (cycles - keep) * period
        c = self.circuit
        vectors = ["time", self.drain, self.gate, self.primary_top, self.anode, self.threshold, self.detector,
                   self.bridge_node, self.bootstrap, self.high_gate, self.low_gate, "i(vtbht)"] + sorted(set(self.j1.values()) | set(self.tap.values()) - {"0"}) + list(extra_vectors)
        vectors = list(dict.fromkeys(v for v in vectors if v != "0"))
        deck = c.deck("td-hv", self.source_lines(ht, period, on_time, pwm, hv_hi, hv_lo, beam, tube_farads, ht_step, stick_at,
                                                 on_times),
                      **board)
        result = ngspice.run(deck, ["tran %.9g %.9g %.9g %.9g uic" % (step, stop, 0.0 if keep >= cycles else start, step)], vectors)
        trace = Trace(result, start if keep < cycles else 0.0)
        _cache[key] = trace
        return trace
