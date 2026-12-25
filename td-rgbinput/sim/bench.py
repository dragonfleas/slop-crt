"""Test bench around the board: supply, video source, sync, blank input and neck load."""
import bisect
import math
import os

import kicad
import ngspice
from board import Board

HERE = os.path.dirname(os.path.abspath(__file__))
# TD_RGBINPUT_SCHEMATIC points the bench at another revision of the schematic.
SCHEMATIC = os.environ.get("TD_RGBINPUT_SCHEMATIC") or os.path.join(HERE, "..", "td-rgbinput.kicad_sch")

LINE = 63.556e-6        # NTSC line period
SYNC = 4.7e-6           # horizontal sync width
BAR_START = 19.4e-6     # white bar position inside the line
BAR_WIDTH = 30e-6
T_SYNC = 2.0e-6         # sample points inside one line
T_BACK_PORCH = 6.5e-6
T_AFTER_BACK_PORCH = 9.2e-6
T_BLACK_BEFORE = 17e-6
T_WHITE = 35e-6
T_WHITE_END = 48e-6
T_BLACK_AFTER = 58e-6

EDGE = 20e-9            # rise and fall time of the test sources

NECKS = {"lm2406": ("NECK_LM2406", 80.0), "cr31": ("NECK_CR31", 180.0)}   # model and its supply voltage
CHANNELS = ("red", "green", "blue")
VGA_PIN = {"red": 1, "green": 2, "blue": 3}      # J5
NECK_PIN = {"red": 2, "green": 3, "blue": 4}     # J3
GAIN_POT, BIAS_POT = "RV1", "RV2"
TRIM_POT = {"red": "RV4", "green": "RV6", "blue": "RV8"}
CHANNEL_BIAS_POT = {"red": "RV5", "green": "RV7", "blue": "RV9"}

_netlist = None


def netlist():
    global _netlist
    if _netlist is None:
        _netlist = kicad.export_netlist(SCHEMATIC)
    return _netlist


def pots(gain=0.5, bias=0.4, trim=0.5, channel_bias=0.4, **overrides):
    """Pot positions, 0 to 1. Position 1 is the wiper at the positive end."""
    out = {GAIN_POT: gain, BIAS_POT: bias}
    for ch in CHANNELS:
        out[TRIM_POT[ch]] = trim
        out[CHANNEL_BIAS_POT[ch]] = channel_bias
    out.update(overrides)
    return out


class Bench:
    def __init__(self):
        self.net = netlist()
        self.board = Board(self.net)
        self.out = {ch: self.board.pin("J3", NECK_PIN[ch]) for ch in CHANNELS}
        self.cathode = {ch: "tb_cathode_%s" % ch for ch in CHANNELS}
        self.vin = {ch: self.board.pin("J5", VGA_PIN[ch]) for ch in CHANNELS}

    def node(self, net):
        return self.board.node(net)

    def body(self, blank=3.3, video=None, offsets=None, offset_step=None, sync=True, sync_high=3.3, neck="lm2406",
             supply=12.0, extra=()):
        """Test bench lines.

        blank: voltage the main board drives on J2 pin 7, or None to leave the pin open.
        video: {channel: bar amplitude in volts at the terminated input}; None means no source.
        offsets: {channel: DC level of the source's black}.
        offset_step: (volts, time). Every source's black level moves by that much at that time.
        sync_high: the high level of the horizontal sync source.
        neck: "lm2406" (td-neck-294), "cr31" (td-neck-cr31) or None for an open output.
        """
        b = self.board
        lines = ["Vsup %s 0 %g" % (b.node("+12V"), supply)]
        if blank is not None:
            lines += ["Vblank tb_blank 0 %g" % blank, "Rblank tb_blank %s 100" % b.pin("J2", 7)]
        if sync:
            # a 3.3 V logic sync source with 75 ohm output, idle high, low during sync
            lines += ["Vhs tb_hs 0 PULSE(%g 0 0 20n 20n %g %g)" % (sync_high, SYNC, LINE),
                      "Rhs tb_hs %s 75" % b.pin("J5", 13)]
        else:
            lines += ["Vhs tb_hs 0 %g" % sync_high, "Rhs tb_hs %s 75" % b.pin("J5", 13)]
        step = "0"
        if offset_step is not None:
            volts, when = offset_step
            lines += ["Vstep tb_step 0 PWL(0 0 %.9g 0 %.9g %g)" % (when, when + 1e-6, 2 * volts)]
            step = "tb_step"
        for ch in CHANNELS:
            if video is None:
                continue
            amp = video.get(ch, 0.0)
            off = (offsets or {}).get(ch, 0.0)
            # the source EMF is twice the terminated level
            lines += ["V%s tb_src_%s %s DC %g AC 2 PULSE(%g %g %g %g %g %g %g)" % (
                          ch, ch, step, 2 * off, 2 * off, 2 * (off + amp), BAR_START, EDGE, EDGE, BAR_WIDTH, LINE),
                      "Rs%s tb_src_%s %s 75" % (ch, ch, self.vin[ch])]
        if neck is not None:
            model, bplus = NECKS[neck]
            lines += ["Vbplus tb_bplus 0 %g" % bplus]
            for ch in CHANNELS:
                lines += ["Xneck_%s %s tb_cathode_%s tb_bplus %s" % (ch, self.out[ch], ch, model)]
        return lines + list(extra) + [".option rshunt=1e12"]

    def current(self, ref, net):
        """Vector name of the current that part `ref` delivers into `net`. Needs meters=((ref, net),)."""
        return "vm_%s_%s#branch" % (ref.lower(), self.board.node(net))

    def op(self, vectors, meters=(), pot=None, ad8337_iq=None, **kw):
        """DC operating point. ad8337_iq overrides the AD8337 quiescent current, in amps."""
        deck = self.board.deck("operating point", self.body(sync=False, **kw), pots=pot or pots(), meters=meters)
        if ad8337_iq is not None:
            deck = [line + " iq=%g" % ad8337_iq if " AD8337 " in line and line.startswith("X") else line for line in deck]
        result = ngspice.run(deck, ["op"], list(vectors))
        return {k: v[0] for k, v in result.items()}

    def tran(self, vectors, lines=4, pot=None, keep=1, **kw):
        """Simulate whole lines and return a Trace of the last one. keep: how many final lines to store."""
        stop = lines * LINE
        deck = self.board.deck("transient", self.body(**kw), pots=pot or pots())
        result = ngspice.run(deck, ["tran 50n %.9g %.9g 100n" % (stop, stop - (keep + 0.02) * LINE)], ["time"] + list(vectors))
        return Trace(result, (lines - 1) * LINE)

    def load_step(self, node, amps, pot=None, at=100e-6, stop=600e-6):
        """Step a current into a node. Returns the times after the step and the node's
        deviation from its final value."""
        extra = ["Iload 0 %s PULSE(0 %g %g 50n 50n 1 2)" % (node, amps, at)]
        deck = self.board.deck("load step", self.body(sync=False, video={ch: 0.0 for ch in CHANNELS}, extra=extra),
                               pots=pot or pots())
        result = ngspice.run(deck, ["tran 20n %.9g 0 50n" % stop], ["time", node])
        final = result[node][-1]
        after = [(t - at, v - final) for t, v in zip(result["time"], result[node]) if t >= at]
        return [t for t, _ in after], [d for _, d in after]

    def ac(self, vectors, pot=None, **kw):
        deck = self.board.deck("small signal", self.body(sync=False, **kw), pots=pot or pots())
        return ngspice.run(deck, ["ac dec 20 10k 300meg"], ["frequency"] + list(vectors))


class Trace:
    """Samples of one video line. Times are measured from the leading edge of its sync pulse."""

    def __init__(self, result, line_start):
        self.result = result
        self.t0 = line_start

    def line(self, back):
        """The trace of the line that is `back` lines before the last one."""
        return Trace(self.result, self.t0 - back * LINE)

    def at(self, name, t):
        times, values = self.result["time"], self.result[name]
        i = bisect.bisect_left(times, self.t0 + t)
        if i <= 0:
            return values[0]
        if i >= len(times):
            return values[-1]
        t1, t2 = times[i - 1], times[i]
        f = (self.t0 + t - t1) / (t2 - t1) if t2 > t1 else 0.0
        return values[i - 1] + f * (values[i] - values[i - 1])

    def span(self, name, t_from, t_to):
        times, values = self.result["time"], self.result[name]
        i, j = bisect.bisect_left(times, self.t0 + t_from), bisect.bisect_right(times, self.t0 + t_to)
        window = values[i:j] or [self.at(name, t_from)]
        return min(window), max(window)


def db(ratio):
    return 20.0 * math.log10(ratio)


def corner_frequency(frequencies, gains, drop_db=3.0):
    """Lowest frequency where the gain magnitude falls drop_db below its low frequency value."""
    reference = abs(gains[0])
    for f, g in zip(frequencies, gains):
        if db(abs(g) / reference) < -drop_db:
            return f.real if isinstance(f, complex) else f
    last = frequencies[-1]
    return last.real if isinstance(last, complex) else last
