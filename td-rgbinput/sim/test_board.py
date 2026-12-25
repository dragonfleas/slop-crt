"""Electrical checks of td-rgbinput, run on the netlist of the schematic.

Run from the repository root:

    python -m unittest discover -s td-rgbinput/sim -v

The limits come from the datasheets of the parts on the board and from the
boards that connect to it. Each test names its source.
"""
import os
import unittest

import kicad
from bench import (CHANNELS, CHANNEL_BIAS_POT, LINE, SCHEMATIC, T_AFTER_BACK_PORCH, T_BACK_PORCH, T_BLACK_AFTER, T_SYNC,
                   T_WHITE, T_WHITE_END, TRIM_POT, Bench, corner_frequency, db, netlist, pots)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.join(HERE, "..", "..")

NO_VIDEO = {ch: 0.0 for ch in CHANNELS}
FULL_VIDEO = {ch: 0.7 for ch in CHANNELS}       # 0.7 V is full white for analog RGB

# Pot corners that bound the supply load: the bias pots at maximum load the +5 V
# rail, and the gain pots at minimum load the -5 V rail.
POT_CORNERS = {
    "all minimum": pots(0, 0, 0, 0),
    "all centered": pots(0.5, 0.5, 0.5, 0.5),
    "all maximum": pots(1, 1, 1, 1),
    "gain minimum, bias maximum": pots(0, 1, 0, 1),
    "gain maximum, bias minimum": pots(1, 0, 1, 0),
}

# +5 V regulators by part number: maximum output current, maximum dropout at that
# current or the nearest figure above the board's load, and junction-to-ambient
# thermal resistance of the 8-lead SOIC in degrees C per watt.
REGULATORS = {
    "ADP7104": {"rated_a": 0.500, "dropout_max_v": 0.325, "theta_ja": 48.5},     # dropout at 300 mA
    "ADP7142": {"rated_a": 0.200, "dropout_max_v": 0.42, "theta_ja": 52.7},
}
LM2776_RATED_A = 0.200
AD8337_IQ_MAX_A = 0.0255        # quiescent current, maximum
ADA4891_SUPPLY_MAX_V = 5.5
ADA4891_INPUT_HEADROOM_V = 0.8  # input range ends this far below the positive supply
AD8337_OUTPUT_SWING_V = 2.4     # about VCOM, with +-5 V supplies
MCU_INPUT_MAX_V = 3.6           # the STM32 pins on td-deflect J5 are 3.3 V inputs
MCU_INPUT_HIGH_V = 2.3          # 0.7 * VDD
MCU_INPUT_LOW_V = 1.0           # 0.3 * VDD
LM2406_GAIN = 14.5


class ConnectorTests(unittest.TestCase):
    """The pinout that other boards in the repository expect."""

    @classmethod
    def setUpClass(cls):
        cls.net = netlist()

    def other_board(self, folder):
        return kicad.export_netlist(os.path.join(REPO, folder, folder + ".kicad_sch"))

    def test_deflection_connector_matches_td_deflect(self):
        deflect = self.other_board("td-deflect").components["J5"].pins
        names = {"GND": "GND", "+12V": "+12V", "VGA_VSYNC": "/vga_vsync", "SEP_HSYNC": "/sep_hsync",
                 "SEP_OE": "/sep_oe", "SEP_VSYNC": "/sep_vsync", "LM1205_BLANK": "/uc_blank"}
        expected = {pin: names[net] for pin, net in deflect.items()}
        self.assertEqual(self.net.components["J2"].pins, expected)

    def test_sync_outputs_come_from_the_sync_separator(self):
        separator = self.net.components["U15"].pins
        connector = self.net.components["J2"].pins
        self.assertTrue(self.net.components["U15"].value.startswith("LMH1980"))
        self.assertEqual(connector["4"], separator["6"], "HSOUT")
        self.assertEqual(connector["5"], separator["10"], "OEOUT")
        self.assertEqual(connector["6"], separator["7"], "VSOUT")
        self.assertEqual(connector["3"], self.net.components["J5"].pins["14"], "vertical sync passes straight through")

    def test_neck_connector_matches_td_neck_294(self):
        neck = self.other_board("td-neck-294").components["J1"].pins
        names = {"+12V": "+12V", "GND": "GND", "/R_IN": "/neck_red", "/G_IN": "/neck_green", "/B_IN": "/neck_blue"}
        ours = self.net.components["J3"].pins
        for pin, net in neck.items():
            self.assertEqual(ours[pin], names[net], "pin %s" % pin)

    def test_no_logic_input_floats(self):
        gates = self.net.components["U4"].pins
        for pin in ("1", "2", "4", "5", "9", "10", "12", "13"):
            self.assertGreaterEqual(len(self.net.nets[gates[pin]]), 2, "U4 pin %s is not connected" % pin)

    def test_output_amplifier_supply_is_inside_its_rating(self):
        amp = self.net.components["U3"]
        self.assertTrue(amp.value.startswith("ADA4891-3"))
        self.assertEqual(amp.pins["4"], "+5V")
        self.assertEqual(amp.pins["11"], "GND")


class LayoutTests(unittest.TestCase):
    """The circuit board against the schematic that the other tests simulate."""

    # Ground pads that reach the pour through one thermal spoke where the board's rule asks for two.
    # The v1.1 layout has 24 of them. They are a soldering aid and leave the pad connected.
    INHERITED = {"starved_thermal"}

    @classmethod
    def setUpClass(cls):
        cls.report = kicad.design_rule_check(os.path.splitext(SCHEMATIC)[0] + ".kicad_pcb")

    def describe(self, findings):
        return "\n".join("%s: %s (%s)" % (f["type"], f["description"], "; ".join(i["description"] for i in f["items"]))
                         for f in findings)

    def test_layout_has_the_parts_and_nets_of_the_schematic(self):
        self.assertEqual(self.report["schematic_parity"], [], self.describe(self.report["schematic_parity"]))

    def test_every_connection_is_routed(self):
        self.assertEqual(self.report["unconnected_items"], [], self.describe(self.report["unconnected_items"]))

    def test_no_design_rule_errors(self):
        errors = [v for v in self.report["violations"] if v["severity"] == "error" and v["type"] not in self.INHERITED]
        self.assertEqual(errors, [], self.describe(errors))


class SupplyTests(unittest.TestCase):
    """Rail voltages and regulator loads at the pot settings that draw the most current."""

    METERS = (("U2", "+5V"), ("U11", "-5V"))

    @classmethod
    def setUpClass(cls):
        cls.bench = b = Bench()
        cls.i5 = b.current("U2", "+5V")
        part = b.net.components["U2"].value
        cls.regulator = next(limits for name, limits in REGULATORS.items() if part.startswith(name))
        cls.ineg = b.current("U11", "-5V")
        cls.vectors = [b.node("+5V"), b.node("-5V"), b.node("+3.3V"), b.board.pin("U2", 8), cls.i5, cls.ineg]
        cls.typical = {name: b.op(cls.vectors, meters=cls.METERS, pot=p, video=NO_VIDEO) for name, p in POT_CORNERS.items()}
        worst = POT_CORNERS["gain minimum, bias maximum"]
        cls.worst = {supply: b.op(cls.vectors, meters=cls.METERS, pot=worst, video=NO_VIDEO, supply=supply,
                                  ad8337_iq=AD8337_IQ_MAX_A) for supply in (10.8, 13.2)}

    def every_case(self):
        cases = dict(self.typical)
        cases.update({"maximum quiescent current, %.1f V supply" % s: r for s, r in self.worst.items()})
        return cases.items()

    def test_rails_are_in_regulation(self):
        b = self.bench
        for name, r in self.every_case():
            with self.subTest(name):
                self.assertAlmostEqual(r[b.node("+5V")], 5.0, delta=0.1)
                self.assertAlmostEqual(r[b.node("+3.3V")], 3.3, delta=0.1)
                # the charge pump output sags by its 2.5 ohm output resistance
                self.assertLess(r[b.node("-5V")], -4.6)
                self.assertGreater(r[b.node("-5V")], -5.05)

    def test_5v_regulator_load_is_inside_its_rating(self):
        # The worst case has every AD8337 at its maximum quiescent current and the
        # bias pots at maximum. It leaves a fifth of the rating spare.
        for name, r in self.every_case():
            with self.subTest(name):
                self.assertLess(r[self.i5], 0.8 * self.regulator["rated_a"])

    def test_5v_regulator_has_headroom_at_low_supply(self):
        b = self.bench
        r = self.worst[10.8]
        self.assertGreater(r[b.board.pin("U2", 8)] - r[b.node("+5V")], self.regulator["dropout_max_v"] + 1.0)

    def test_5v_regulator_temperature_rise(self):
        b = self.bench
        r = self.worst[13.2]
        watts = (r[b.board.pin("U2", 8)] - r[b.node("+5V")]) * r[self.i5]
        self.assertLess(watts * self.regulator["theta_ja"], 65.0, "junction rise above ambient, degrees C")

    def test_series_resistor_dissipation(self):
        dropper = self.bench.net.components["R59"]
        self.assertIn("2512", dropper.footprint, "a 1 W part")
        for supply, r in self.worst.items():
            with self.subTest(supply=supply):
                ohms = float(dropper.value)
                self.assertLess(r[self.i5] ** 2 * ohms, 0.7)

    def test_negative_rail_load_is_inside_the_charge_pump_rating(self):
        for name, r in self.every_case():
            with self.subTest(name):
                self.assertLess(abs(r[self.ineg]), 0.5 * LM2776_RATED_A)


class OutputStageTests(unittest.TestCase):
    """Black level control and the output amplifiers, without a video signal."""

    @classmethod
    def setUpClass(cls):
        cls.bench = Bench()

    def levels(self, pot, **kw):
        b = self.bench
        vectors = list(b.out.values()) + [b.node("/mixed_%s" % ch) for ch in CHANNELS]
        return b.op(vectors, pot=pot, video=NO_VIDEO, **kw)

    def test_output_amplifiers_are_enabled_with_a_gain_of_two(self):
        b = self.bench
        r = self.levels(pots())
        for ch in CHANNELS:
            with self.subTest(ch):
                mixed = r[b.node("/mixed_%s" % ch)]
                self.assertGreater(mixed, 0.3)
                self.assertAlmostEqual(r[b.out[ch]] / mixed, 2.0, delta=0.04)

    def test_black_level_range(self):
        # td-neck-294 needs about 1.6 V to 2.0 V at black: the LM2406 gives 50 V out for
        # 3.3 V in with a gain of -14.5, and black sits near 70 V to 75 V with an 80 V supply.
        b = self.bench
        low = self.levels(pots(bias=0, channel_bias=0))
        high = self.levels(pots(bias=1, channel_bias=1))
        for ch in CHANNELS:
            with self.subTest(ch):
                self.assertLess(low[b.out[ch]], 0.1)
                self.assertGreater(high[b.out[ch]], 2.0)

    def test_bias_pots_work_across_their_travel(self):
        # Each tenth of the travel moves the black level. The last tenth moves it less,
        # because the buffer output stops just short of the +5 V rail under load.
        b = self.bench
        steps = [i / 10 for i in range(11)]
        for name, setting in (("global", lambda s: pots(bias=s)), ("channel", lambda s: pots(channel_bias=s))):
            blacks = [self.levels(setting(s))[b.out["red"]] for s in steps]
            for s, lower, upper in zip(steps, blacks, blacks[1:]):
                with self.subTest(pot=name, position=s):
                    self.assertGreater(upper - lower, 0.1 if s < 0.9 else 0.02)

    def test_black_level_does_not_move_with_gain(self):
        b = self.bench
        blacks = [self.levels(pots(gain=g))[b.out["red"]] for g in (0.0, 0.5, 1.0)]
        self.assertLess(max(blacks) - min(blacks), 0.01)

    def test_channel_bias_moves_only_its_channel(self):
        b = self.bench
        before = self.levels(pots())
        after = self.levels(pots(**{CHANNEL_BIAS_POT["red"]: 0.9}))
        self.assertGreater(after[b.out["red"]] - before[b.out["red"]], 0.3)
        for ch in ("green", "blue"):
            self.assertAlmostEqual(after[b.out[ch]], before[b.out[ch]], delta=0.005)

    def test_output_amplifier_input_stays_inside_its_range(self):
        b = self.bench
        r = self.levels(pots(1, 1, 1, 1))
        for ch in CHANNELS:
            # black at its maximum plus the largest swing the AD8337 can add through the mixer
            mixer = b.net.components
            video, bias_a, bias_b = (float(_ohms(mixer[ref].value)) for ref in ("R17", "R51", "R53"))
            share = (bias_a * bias_b / (bias_a + bias_b)) / (video + bias_a * bias_b / (bias_a + bias_b))
            peak = r[b.node("/mixed_%s" % ch)] + AD8337_OUTPUT_SWING_V * share
            self.assertLess(peak, 5.0 - ADA4891_INPUT_HEADROOM_V)


def _ohms(text):
    from board import parse_value
    return parse_value(text)


class GainTests(unittest.TestCase):
    """Small-signal gain from the terminated input to the neck connector."""

    @classmethod
    def setUpClass(cls):
        cls.bench = Bench()

    def response(self, pot, channel="red", neck="lm2406"):
        b = self.bench
        r = b.ac([b.out[channel], b.vin[channel]], pot=pot, video={channel: 0.0}, neck=neck)
        frequency = [f.real for f in r["frequency"]]
        gain = [o / i for o, i in zip(r[b.out[channel]], r[b.vin[channel]])]
        return frequency, gain

    def gain(self, pot, channel="red"):
        return abs(self.response(pot, channel)[1][0])

    def test_gain_range(self):
        # Full white is 0.7 V. The LM2406 swings 50 V at most, which takes 3.4 V of drive.
        self.assertLess(self.gain(pots(gain=0.0)), 0.4)
        top = self.gain(pots(gain=1.0))
        self.assertGreater(top * 0.7, 3.0)
        self.assertLess(top * 0.7, 3.6)

    def test_gain_pot_works_across_its_travel(self):
        # Each twentieth of the travel raises the gain. The first and the last
        # twentieth raise it less, where the AD8337 reaches the end of its range.
        steps = [i / 20 for i in range(21)]
        gains = [self.gain(pots(gain=s)) for s in steps]
        for s, lower, upper in zip(steps, gains, gains[1:]):
            with self.subTest(position=s):
                self.assertGreater(upper / lower, 1.1 if 0.05 <= s < 0.95 else 1.02)

    def test_trim_range(self):
        centered = self.gain(pots())
        self.assertLess(self.gain(pots(trim=0.0)) / centered, 0.8)
        self.assertGreater(self.gain(pots(trim=1.0)) / centered, 1.2)

    def test_trim_changes_only_its_channel(self):
        before = self.gain(pots(), "green")
        after = self.gain(pots(**{TRIM_POT["red"]: 1.0}), "green")
        self.assertAlmostEqual(after / before, 1.0, delta=0.01)

    def test_channels_match(self):
        gains = [self.gain(pots(), ch) for ch in CHANNELS]
        self.assertLess(max(gains) / min(gains), 1.01)

    def test_bandwidth_into_the_lm2406(self):
        for setting in (0.0, 0.5, 1.0):
            with self.subTest(gain_pot=setting):
                frequency, gain = self.response(pots(gain=setting))
                self.assertGreater(corner_frequency(frequency, gain), 30e6)
                self.assertLess(max(db(abs(g) / abs(gain[0])) for g in gain), 1.0, "peaking, dB")

    def test_bandwidth_into_a_transistor_base(self):
        # td-neck-cr31 puts a transistor base on each output. Its model is assumed.
        frequency, gain = self.response(pots(gain=1.0), neck="cr31")
        self.assertGreater(corner_frequency(frequency, gain), 8e6)
        self.assertLess(max(db(abs(g) / abs(gain[0])) for g in gain), 1.5, "peaking, dB")


class BufferTests(unittest.TestCase):
    """The op amp buffers that drive the bypassed control voltages."""

    @classmethod
    def setUpClass(cls):
        cls.bench = b = Bench()
        cls.nodes = {
            "global bias": b.node("/bias_buffered"),
            "global gain": b.node("/gain_buffered"),
            "channel bias": b.board.pin("C34", 1),
        }

    def test_buffers_settle_after_a_load_step(self):
        # A 1 mA step into each bypassed node. The op amp sees the bypass capacitor
        # through its output impedance, so this is where a buffer would ring.
        b = self.bench
        for name, node in self.nodes.items():
            for position in (0.05, 0.5, 0.9):
                with self.subTest(buffer=name, pots=position):
                    times, deviation = b.load_step(node, 1e-3, pot=pots(position, position, position, position))
                    peak = max(abs(d) for d in deviation)
                    self.assertLess(peak, 0.05)
                    crossings = sum(1 for d1, d2 in zip(deviation, deviation[1:])
                                    if d1 * d2 < 0 and max(abs(d1), abs(d2)) > 0.02 * peak)
                    self.assertLessEqual(crossings, 2)
                    late = [abs(d) for t, d in zip(times, deviation) if t > 60e-6]
                    self.assertLess(max(late), 0.05 * peak)


class BlankingTests(unittest.TestCase):
    """J2 pin 7 is LM1205_BLANK on td-deflect: low blanks the picture."""

    @classmethod
    def setUpClass(cls):
        cls.bench = Bench()

    def outputs(self, blank):
        b = self.bench
        r = b.op(list(b.out.values()), pot=pots(1, 1, 1, 1), blank=blank, video=NO_VIDEO)
        return [r[b.out[ch]] for ch in CHANNELS]

    def test_low_blanks_every_channel(self):
        self.assertLess(max(self.outputs(0.0)), 0.05)

    def test_open_input_blanks(self):
        # the main board's pin is high impedance until its firmware starts
        self.assertLess(max(self.outputs(None)), 0.05)

    def test_3v3_high_shows_the_picture(self):
        self.assertGreater(min(self.outputs(3.3)), 2.0)

    def test_input_thresholds_suit_3v3_logic(self):
        # 74HCT inputs: low below 0.8 V, high above 2.0 V
        self.assertLess(max(self.outputs(0.8)), 0.05)
        self.assertGreater(min(self.outputs(2.0)), 2.0)

    def test_blanking_holds_against_full_white(self):
        b = self.bench
        trace = b.tran(list(b.out.values()), lines=4, pot=pots(1, 1, 1, 1), blank=0.0, video=FULL_VIDEO)
        for ch in CHANNELS:
            self.assertLess(trace.span(b.out[ch], 0, LINE)[1], 0.1)


class LineTests(unittest.TestCase):
    """One video line at full gain: a 0.7 V bar on black, sync on the separate sync input."""

    @classmethod
    def setUpClass(cls):
        cls.bench = b = Bench()
        cls.signals = [b.node(name) for name in ("clamp", "/sep_hsync", "/sep_vsync", "/sep_oe")]
        # the bias pots put black near 1.6 V, where td-neck-294 needs it
        cls.pot = pots(gain=1.0, bias=0.5, channel_bias=0.6)
        vectors = list(b.out.values()) + list(b.cathode.values()) + cls.signals
        cls.trace = b.tran(vectors, lines=6, pot=cls.pot, video=FULL_VIDEO)

    def test_clamp_is_on_only_during_the_back_porch(self):
        clamp = self.bench.node("clamp")
        self.assertLess(self.trace.at(clamp, T_SYNC), 0.3)
        self.assertGreater(self.trace.at(clamp, T_BACK_PORCH), 4.5)
        self.assertLess(self.trace.at(clamp, T_AFTER_BACK_PORCH), 0.3)
        self.assertLess(self.trace.span(clamp, T_AFTER_BACK_PORCH, LINE)[1], 0.3)

    def test_sync_outputs_are_3v3_logic(self):
        b = self.bench
        hsync = b.node("/sep_hsync")
        self.assertLess(self.trace.at(hsync, T_SYNC), MCU_INPUT_LOW_V)
        self.assertGreater(self.trace.at(hsync, T_WHITE), MCU_INPUT_HIGH_V)
        for name in ("/sep_hsync", "/sep_vsync", "/sep_oe"):
            with self.subTest(name):
                low, high = self.trace.span(b.node(name), 0, LINE)
                self.assertLess(high, MCU_INPUT_MAX_V)
                self.assertGreater(low, -0.3)
        # outside vertical sync, and for a progressive signal, both stay high
        self.assertGreater(self.trace.span(b.node("/sep_vsync"), 0, LINE)[0], MCU_INPUT_HIGH_V)
        self.assertGreater(self.trace.span(b.node("/sep_oe"), 0, LINE)[0], MCU_INPUT_HIGH_V)

    def test_full_drive_for_the_lm2406(self):
        b = self.bench
        for ch in CHANNELS:
            with self.subTest(ch):
                black = self.trace.at(b.out[ch], T_BLACK_AFTER)
                white = self.trace.at(b.out[ch], T_WHITE)
                self.assertAlmostEqual(black, 1.65, delta=0.15)
                self.assertGreater(white - black, 3.0)
                swing = self.trace.at(b.cathode[ch], T_BLACK_AFTER) - self.trace.at(b.cathode[ch], T_WHITE)
                self.assertGreater(swing, 40.0, "cathode swing in volts")
                self.assertAlmostEqual(swing / (white - black), LM2406_GAIN, delta=0.5, msg="the LM2406 must not clip")

    def test_bar_is_flat(self):
        b = self.bench
        for ch in CHANNELS:
            start, end = self.trace.at(b.out[ch], T_WHITE), self.trace.at(b.out[ch], T_WHITE_END)
            self.assertAlmostEqual(end / start, 1.0, delta=0.005)

    def test_edges_do_not_ring(self):
        b = self.bench
        out = b.out["red"]
        black, white = self.trace.at(out, T_BLACK_AFTER), self.trace.at(out, T_WHITE)
        low, high = self.trace.span(out, T_AFTER_BACK_PORCH + 1e-6, LINE)
        self.assertLess(high - white, 0.05 * (white - black))
        self.assertLess(black - low, 0.05 * (white - black))

    def test_5v_sync_source(self):
        b = self.bench
        out, clamp = b.out["red"], b.node("clamp")
        trace = b.tran([out, clamp, b.node("/sep_hsync")], lines=40, pot=self.pot, video=FULL_VIDEO, sync_high=5.0)
        self.assertGreater(trace.at(clamp, T_BACK_PORCH), 4.5)
        self.assertLess(trace.span(clamp, T_AFTER_BACK_PORCH, LINE)[1], 0.3)
        self.assertLess(trace.span(b.node("/sep_hsync"), 0, LINE)[1], MCU_INPUT_MAX_V)
        self.assertGreater(trace.at(out, T_WHITE) - trace.at(out, T_BLACK_AFTER), 3.0)


class ClampTests(unittest.TestCase):
    """The black level follows the clamp and ignores the DC level of the source.

    Each channel's source sits at a different DC level, and every source steps by 0.3 V
    at the start of the third line.
    """

    LINES = 400
    OFFSETS = {"red": 0.0, "green": 0.5, "blue": -0.3}
    STEP = 0.3

    @classmethod
    def setUpClass(cls):
        cls.bench = b = Bench()
        cls.trace = b.tran(list(b.out.values()), lines=cls.LINES, keep=cls.LINES - 1, pot=pots(gain=0.6),
                           video={ch: 0.3 for ch in CHANNELS}, offsets=cls.OFFSETS, offset_step=(cls.STEP, 2 * LINE))

    def black(self, channel, line):
        """Black level of a channel on a line, counted from 1."""
        return self.trace.line(self.LINES - line).at(self.bench.out[channel], T_BLACK_AFTER)

    def bar(self, channel, line):
        trace = self.trace.line(self.LINES - line)
        out = self.bench.out[channel]
        return trace.at(out, T_WHITE) - trace.at(out, T_BLACK_AFTER)

    def test_source_step_reaches_the_output_before_the_clamp_acts(self):
        # guards the test itself: the step must be visible, or the next tests prove nothing
        self.assertGreater(self.black("red", 4) - self.black("red", 2), 0.3)

    def test_black_level_recovers(self):
        settled = self.black("red", self.LINES)
        disturbed = self.black("red", 4) - settled
        self.assertLess(abs(self.black("red", 104) - settled), 0.35 * disturbed)
        self.assertLess(abs(self.black("red", 300) - settled), 0.02 * disturbed)

    def test_black_level_ignores_the_source_dc_level(self):
        blacks = [self.black(ch, self.LINES) for ch in CHANNELS]
        self.assertLess(max(blacks) - min(blacks), 0.01)

    def test_clamp_leaves_the_set_black_level(self):
        # switching the clamp injects charge, which moves black by a fixed few millivolts
        self.assertAlmostEqual(self.black("red", self.LINES), self.black("red", 2), delta=0.03)

    def test_bar_height_ignores_the_source_dc_level(self):
        bars = [self.bar(ch, self.LINES) for ch in CHANNELS]
        self.assertLess(max(bars) / min(bars), 1.01)
        self.assertAlmostEqual(self.bar("red", 4) / self.bar("red", self.LINES), 1.0, delta=0.01)


if __name__ == "__main__":
    unittest.main()
