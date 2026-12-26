import math
import os
import re

import deflect_circuit
from deflect_circuit import Stage

import kicad      # noqa: E402
import ngspice    # noqa: E402
from hv_bench import Trace    # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMATIC = os.environ.get("TD_DEFLECT_SCHEMATIC") or os.path.join(HERE, "..", "td-deflect.kicad_sch")
FIRMWARE = os.path.join(HERE, "..", "td-deflect-firmware", "src")
CORE = os.path.join(HERE, "..", "td-deflect-core", "src")
GUI = os.path.join(HERE, "..", "td-deflect-gui", "src", "main.rs")
CLOCK_HZ = 170e6
LINE = 63.556e-6
EDGE = 30e-9
MICROCONTROLLER = "U2"
SUPPLY_OHMS = 0.5
SUPPLY_FARADS = 8.2e-6

_cache = {}


def netlist():
    if "netlist" not in _cache:
        _cache["netlist"] = kicad.export_netlist(SCHEMATIC)
    return _cache["netlist"]


def firmware(name):
    if name not in _cache:
        with open(os.path.join(FIRMWARE, name), encoding="utf-8") as f:
            _cache[name] = f.read()
    return _cache[name]


def hot_on_share():
    m = re.search(r"let turn_off_time = period \* (\d+) / (\d+);", firmware("horizontal.rs"))
    return 1.0 - int(m.group(1)) / int(m.group(2))


def width_dead_time():
    m = re.search(r"tp\.bdtr\(\)\.write\(.*?dtg\(\)\.bits\((0x[0-9a-fA-F]+|\d+)\)", firmware("horizontal.rs"), re.S)
    code = int(m.group(1), 0)
    if code >= 0x80:
        raise ValueError("dead time code %#x uses a prescaled range" % code)
    return code / CLOCK_HZ


def s_cap_signals():
    part = netlist().components[MICROCONTROLLER]
    out = {}
    for port in re.finditer(r"gpio([a-g])\.odr\(\)\.modify\((.*?)\}\);", firmware("main.rs"), re.S):
        for pin, mask in re.findall(r"odr(\d+)\(\)\.bit\(\(config\.crt\.s_cap & 0b([01]+)\) == 0\)", port.group(2)):
            name = "P%s%s_" % (port.group(1).upper(), pin)
            number = next(n for n, function in part.functions.items() if function.startswith(name))
            out[int(mask, 2).bit_length() - 1] = part.pins[number]
    return out


def pulses(windows, high=3.3):
    points = ["0 0"]
    for start, stop in windows:
        if stop - start <= 2 * EDGE:
            continue
        if start <= 0:
            points = ["0 %g" % high]
        else:
            points.append("%.9g 0 %.9g %g" % (start, start + EDGE, high))
        points.append("%.9g %g %.9g 0" % (stop, high, stop + EDGE))
    return "PWL(%s)" % " ".join(points)


class HorizontalBench:
    def __init__(self, yoke_h=2e-3, yoke_ohms=3.0, choke_h=10e-3, choke_ohms=5.0):
        self.net = netlist()
        self.stage = Stage(self.net, "/")
        self.yoke_h, self.yoke_ohms, self.choke_h, self.choke_ohms = yoke_h, yoke_ohms, choke_h, choke_ohms
        c = self.stage
        self.out = c.pin("J10", 1)
        self.s_top = c.pin("J10", 2)
        self.supply_side = c.pin("J7", 2)
        self.b_plus = c.pin("Q1", 5)
        self.hot_gate = c.pin("Q2", 1)
        self.high_gate, self.low_gate = c.pin("Q1", 4), c.pin("Q3", 4)
        self.bootstrap = c.pin("U6", 8)
        self.sense = c.pin("R72", 1)
        self.s_voltage = c.pin("R28", 1)
        self.hot_voltage = c.pin("R67", 1)
        self.hot_source = c.pin("R4", 1)
        self.switches = {ref: (c.pin(ref, 2), c.pin(ref, 1)) for ref in ("Q8", "Q9", "Q10", "Q11")}

    def capacitance(self, s_cap):
        parts = self.net.components
        total = 0.0
        for ref in self.stage.parts():
            comp = parts[ref]
            if comp.part != "C" or self.s_top not in (self.stage.pin(ref, 1), self.stage.pin(ref, 2)):
                continue
            other = comp.pins["2"] if self.stage.pin(ref, 1) == self.s_top else comp.pins["1"]
            switch = next((q for q in self.switches if parts[q].pins["2"] == other), None)
            if switch is None:
                total += deflect_circuit.parse_value(comp.value)
                continue
            gate = parts[switch].pins["1"]
            driver, pin = next((r, p) for r, p in self.net.nets[gate] if r.startswith("U"))
            inp = {out: inp for inp, out in deflect_circuit.DUAL_DRIVER_CHANNELS}[int(pin)]
            signal = parts[driver].pins[str(inp)]
            bit = next(b for b, name in s_cap_signals().items() if name == signal)
            if not s_cap & (1 << bit):
                total += deflect_circuit.parse_value(comp.value)
        return total

    def sources(self, supply, period, duty, s_cap, lines, hot_on, dead):
        c = self.stage
        node = c.node
        out = ["Vtb12 %s 0 12" % node("+12V"), "Vtb33 %s 0 3.3" % node("+3.3VA"), "Vtbb tb_bplus 0 %g" % supply,
               "Rtbb tb_bplus %s %g" % (self.b_plus, SUPPLY_OHMS), "Ctbb %s 0 %g" % (self.b_plus, SUPPLY_FARADS)]
        hot, high, low = [], [], []
        for line in range(lines + 1):
            t0 = line * period
            hot.append((t0 + (1.0 - hot_on) * period, t0 + period))
            high.append((t0 + dead, t0 + duty * period))
            low.append((t0 + duty * period + dead, t0 + period))
        if duty >= 1.0:
            high, low = [(dead, (lines + 1) * period)], []
        for name, net, windows in (("hot", "HOT_IN", hot), ("hi", "PIN_HI", high), ("lo", "PIN_LO", low)):
            out.append("Vtb%s tb_%s 0 %s" % (name, name, pulses(windows)))
            out.append("Rtb%s tb_%s %s 50" % (name, name, node(net)))
        for bit, name in s_cap_signals().items():
            out.append("Vtbs%d %s 0 %g" % (bit, node(name), 0.0 if s_cap & (1 << bit) else 3.3))
        out.append("Ltbyoke %s tb_yoke %.6g" % (self.out, self.yoke_h))
        out.append("Rtbyoke tb_yoke %s %.6g" % (self.s_top, self.yoke_ohms))
        out.append("Ltbchoke %s tb_choke %.6g" % (self.supply_side, self.choke_h))
        out.append("Rtbchoke tb_choke %s %.6g" % (self.out, self.choke_ohms))
        out.append("Rtbsv %s 0 100meg" % self.s_voltage)
        out.append("Rtbhv %s 0 100meg" % self.hot_voltage)
        out.append(".ic V(%s)=%g" % (self.s_top, duty * supply))
        out.append(".options method=gear reltol=1e-3 abstol=1e-9 vntol=1e-4")
        return out

    def run(self, supply=120.0, duty=0.9, s_cap=1, period=LINE, lines=60, keep=2, hot_on=None, dead=None, step=50e-9,
            extra_vectors=(), **board):
        hot_on = hot_on_share() if hot_on is None else hot_on
        dead = width_dead_time() if dead is None else dead
        key = repr((self.yoke_h, self.yoke_ohms, self.choke_h, self.choke_ohms, supply, duty, s_cap, period, lines, keep,
                    hot_on, dead, step, extra_vectors, sorted(board.items())))
        if key in _cache:
            return _cache[key]
        vectors = ["time", self.out, self.s_top, self.supply_side, self.hot_gate, self.high_gate, self.low_gate,
                   self.bootstrap, self.sense, self.s_voltage, self.hot_voltage, self.hot_source, "i(ltbyoke)",
                   "i(ltbchoke)", "i(vtbb)"] + [n for pair in self.switches.values() for n in pair] + list(extra_vectors)
        vectors = list(dict.fromkeys(vectors))
        deck = self.stage.deck("td-deflect horizontal", self.sources(supply, period, duty, s_cap, lines, hot_on, dead),
                               **board)
        start = (lines - keep) * period
        result = ngspice.run(deck, ["tran %.9g %.9g %.9g %.9g uic" % (step, lines * period, start, step)], vectors)
        trace = Trace(result, start)
        _cache[key] = trace
        return trace


def firmware_number(source, name):
    m = re.search(r"(?:const|let) %s(?:: \w+)? = ([^;]+);" % name, firmware(source))
    text = m.group(1).split("//")[0].strip().replace("_", "")
    return float(int(text, 0)) if re.fullmatch(r"0x[0-9a-fA-F]+|\d+", text) else float(text)


def core_number(source, name):
    with open(os.path.join(CORE, source), encoding="utf-8") as f:
        return float(re.search(r"const %s: \w+ = ([\d.]+);" % name, f.read()).group(1))


def default_width():
    return float(re.search(r"InputConfig \{ h_size: ([\d.]+)", firmware("main.rs")).group(1))


def presets():
    found = re.findall(r"static CRT_CONFIG_(\w+): CRTConfig = CRTConfig \{(.*?)\};", firmware("main.rs"), re.S)
    return {name: {key: float(value) for key, value in re.findall(r"(\w+): (-?[\d.]+),", body)} for name, body in found}


class VerticalDrive:
    def __init__(self):
        number = lambda name: firmware_number("v_class_d.rs", name)    # noqa: E731
        self.period = number("PERIOD")
        self.input_volts = number("INPUT_VOLTAGE")
        self.resistance = number("V_RESISTANCE")
        self.inductance = number("V_INDUCTANCE")
        self.low, self.high = int(number("DUTY_CYCLE_MIN") * self.period), int(number("DUTY_CYCLE_MAX") * self.period)
        m = re.search(r"v_drive_classd\.update\(1\.0/([\d.]+)\)", firmware("main.rs"))
        self.timestep = 1.0 / float(m.group(1))
        self.previous = 0.0

    def update(self, setpoint):
        midpoint = self.period / 2.0
        volts_per_count = self.input_volts / self.period
        target = setpoint * self.resistance + (setpoint - self.previous) * self.inductance / self.timestep
        counts = [min(max(int(midpoint + sign * 0.5 * target / volts_per_count), self.low), self.high) for sign in (1, -1)]
        real = (counts[0] - counts[1]) * volts_per_count
        self.previous += (real - self.previous * self.resistance) * self.timestep / self.inductance
        return counts

    def high_side_share(self, counts):
        return 1.0 - counts / self.period


class Scan:
    def __init__(self):
        self.lines = int(firmware_number("main.rs", "total_lines"))
        self.blanked = int(firmware_number("main.rs", "VERTICAL_BLANKING_SCANLINES"))
        self.last = int(firmware_number("main.rs", "VERTICAL_LAST_SCANLINE"))
        self.limit = firmware_number("main.rs", "VERTICAL_MAX_AMPS")
        self.beam_ends_with_the_scan = "VERTICAL_BLANKING_SCANLINES, VERTICAL_LAST_SCANLINE, fault)" in firmware("main.rs")

    def setpoints(self, magnitude, offset=0.0, linearity=0.55, odd=True):
        out = []
        center = self.lines // 2
        for line in range(self.lines):
            coordinate = ((0 if line > self.last else line) - center + (0.0 if odd else -0.5)) / self.lines * -2.0
            if linearity >= 0.1:
                coordinate = math.atan(coordinate * linearity) / math.atan(linearity)
            out.append(min(max(coordinate * magnitude + offset, -self.limit), self.limit))
        return out


class VerticalBench:
    BRIDGE = ("Q501", "Q502", "Q503", "Q504", "U501", "U502", "R501", "R502", "R503", "R504", "C505", "C506")
    SENSE = "R509"

    def __init__(self, yoke_h=None, yoke_ohms=None):
        self.net = netlist()
        self.stage = Stage(self.net, "/v_classd/")
        self.drive = VerticalDrive()
        self.scan = Scan()
        self.yoke_h = self.drive.inductance if yoke_h is None else yoke_h
        self.yoke_ohms = self.drive.resistance if yoke_ohms is None else yoke_ohms
        c = self.stage
        self.legs = (c.pin("Q502", 5), c.pin("Q504", 5))
        self.yoke = (c.pin("J501", 1), c.pin("J501", 2))
        self.supply = c.pin("Q501", 5)
        amplifier = next(ref for ref, pin in self.net.nets[self.net.components["U2"].pins[self.after_pin()]]
                         if ref.startswith("U") and ref != "U2")
        self.sense_plus, self.sense_minus = c.pin(amplifier, 8), c.pin(amplifier, 1)
        self.sense_ohms = deflect_circuit.parse_value(self.net.components[self.SENSE].value)

    def after_pin(self):
        channel = int(firmware_number("adc.rs", "ADC2_CHANNEL_VERTICAL_CLASS_D_CURRENT_POST"))
        part = self.net.components[MICROCONTROLLER]
        return next(number for number, net in part.pins.items() if net == "V_CURRENT_CLASSD_AFTER" and channel)

    def sources(self, setpoints, supply, period, fields, connected):
        self.drive.previous = 0.0
        points = ([], [])
        sequence = list(setpoints) * fields
        for line, setpoint in enumerate(sequence):
            counts = self.drive.update(setpoint)
            for leg, count in zip((1, 0), counts):
                volts = supply * self.drive.high_side_share(count)
                at = (line + 1) * period
                points[leg].append("%.9g %.6g %.9g %.6g" % (at, volts, at + period - 1e-7, volts))
        out = ["Vtb12 %s 0 12" % self.stage.node("+12V"), "Vtb33 %s 0 3.3" % self.stage.node("+3.3VA"),
               "Vtb48 %s 0 %g" % (self.supply, supply)]
        for leg in (0, 1):
            out.append("Vtbleg%d %s 0 PWL(0 %g %s)" % (leg, self.legs[leg], supply / 2.0, " ".join(points[leg])))
        if connected:
            out.append("Ltbyoke %s tb_yoke %.6g" % (self.yoke[0], self.yoke_h))
            out.append("Rtbyoke tb_yoke %s %.6g" % (self.yoke[1], self.yoke_ohms))
        else:
            out.append("Vtbopen %s tb_yoke 0" % self.yoke[0])
            out.append("Rtbyoke tb_yoke %s 100meg" % self.yoke[1])
        out.append(".options method=gear reltol=1e-4")
        return out, sequence

    def run(self, magnitude=0.23, supply=None, fields=2, period=LINE, connected=True, **scan):
        supply = self.drive.input_volts if supply is None else supply
        key = repr(("field", self.yoke_h, self.yoke_ohms, magnitude, supply, fields, period, connected, sorted(scan.items())))
        if key in _cache:
            return _cache[key]
        sources, sequence = self.sources(self.scan.setpoints(magnitude, **scan), supply, period, fields, connected)
        deck = self.stage.deck("td-deflect vertical", sources, removed=self.BRIDGE)
        yoke_current = "i(ltbyoke)" if connected else "i(vtbopen)"
        vectors = ["time", yoke_current, self.yoke[0], self.yoke[1], self.legs[0], self.legs[1], self.sense_plus,
                   self.sense_minus, "i(ll501)", "i(ll502)"]
        result = ngspice.run(deck, ["tran %.9g %.9g 0 %.9g" % (period / 20, len(sequence) * period, period / 20)], vectors)
        trace = Trace(result, (fields - 1) * self.scan.lines * period)
        trace.setpoints, trace.period, trace.yoke_current = sequence, period, yoke_current
        _cache[key] = trace
        return trace

    def line_end(self, trace, line):
        first = len(trace.setpoints) - self.scan.lines
        return (first + line + 1.999) * trace.period

    def yoke_amps(self, trace, line):
        return trace.at(trace.yoke_current, self.line_end(trace, line))

    def sensed_amps(self, trace, line):
        at = self.line_end(trace, line)
        return (trace.at(self.sense_plus, at) - trace.at(self.sense_minus, at)) / self.sense_ohms
