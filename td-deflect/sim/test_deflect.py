import math
import re
import unittest

import deflect_bench
from deflect_bench import LINE, HorizontalBench, VerticalBench
from deflect_circuit import parse_value

DERATING = 0.8
OUTPUT_TRANSISTOR_V = 1700.0
WIDTH_TRANSISTOR_V = 250.0
S_SWITCH_V = 500.0
S_CAPACITOR_V = 250.0
DRIVER_LOCKOUT_V = 8.9
ADC_PIN_V = 3.3
REGULATOR_FEEDBACK_V = 1.0
HEATER_V = 6.3
HEATER_CLAMP_STANDOFF_V = 6.5
SENSE_AMPLIFIER_GAIN = 60.0
FILTER_INDUCTOR_SATURATION_A = 3.5
SUPPLY = 120.0
YOKES = {"1 mH": (1e-3, 1.5), "2 mH": (2e-3, 3.0), "3 mH": (3e-3, 4.5)}
CHOKE_H = 10e-3


def horizontal(yoke="2 mH"):
    henries, ohms = YOKES[yoke]
    return HorizontalBench(yoke_h=henries, yoke_ohms=ohms, choke_h=CHOKE_H)


def scan_amps(trace):
    current = trace.window("i(ltbyoke)")
    return max(current) - min(current)


def retrace_seconds(trace, bench):
    return trace.width_above(bench.out, 0.05 * trace.high(bench.out)) / 2.0


def value(ref):
    return parse_value(deflect_bench.netlist().components[ref].value)


class BoardTests(unittest.TestCase):
    def divider_volts(self, upper, lower):
        return REGULATOR_FEEDBACK_V * (1.0 + value(upper) / value(lower))

    def feedback_divider(self, regulator):
        net = deflect_bench.netlist()
        feedback = net.components[regulator].pins["4"]
        parts = [ref for ref, _ in net.nets[feedback] if ref.startswith("R")]
        lower = next(ref for ref in parts if "GND" in net.components[ref].pins.values())
        upper = next(ref for ref in parts if ref != lower)
        output = next(n for n in net.components[upper].pins.values() if n != feedback)
        return upper, lower, output

    def test_logic_supply_divider_sets_12_volts(self):
        upper, lower, output = self.feedback_divider("U32")
        self.assertEqual(output, "+12V")
        self.assertAlmostEqual(self.divider_volts(upper, lower), 12.0, delta=0.3)

    def test_heater_supply_divider_sets_the_heater_voltage(self):
        upper, lower, output = self.feedback_divider("U7")
        self.assertEqual(output, "+6V")
        volts = self.divider_volts(upper, lower)
        self.assertAlmostEqual(volts / HEATER_V, 1.0, delta=0.05)
        self.assertLess(volts * 1.015, HEATER_CLAMP_STANDOFF_V)

    def test_heater_supply_reaches_the_heater_pin_through_the_fuse(self):
        net = deflect_bench.netlist()
        fuse = next(ref for ref, _ in net.nets["+6V"] if ref.startswith("F"))
        heater = next(n for n in net.components[fuse].pins.values() if n != "+6V")
        self.assertIn(("J3", "3"), net.nets[heater])
        self.assertIn("D17", [ref for ref, _ in net.nets[heater]])

    def test_s_voltage_scale_matches_the_firmware(self):
        scale = (value("R27") + value("R28")) / value("R28")
        text = re.search(r"const S_CAP_MULTIPLIER: f32 = ([\d.]+)/([\d.]+);", deflect_bench.firmware("adc.rs"))
        self.assertAlmostEqual(scale, float(text.group(1)) / float(text.group(2)))

    def test_vertical_current_scale_matches_the_firmware(self):
        text = re.search(r"const VERTICAL_CLASS_D_CURRENT_MULTIPLIER: f32 = 1\.0/([\d.]+)/([\d.]+);", deflect_bench.firmware("adc.rs"))
        self.assertAlmostEqual(float(text.group(1)), SENSE_AMPLIFIER_GAIN)
        self.assertAlmostEqual(float(text.group(2)), value(VerticalBench.SENSE))

    def test_supply_voltage_signal_fits_the_converter_input(self):
        share = value("R16") / (value("R15") + value("R16"))
        self.assertLess(48.0 * share, DERATING * ADC_PIN_V)

    def test_select_lines_switch_four_different_capacitors(self):
        b = horizontal()
        values = [b.capacitance(setting) for setting in range(16)]
        self.assertEqual(len({round(v * 1e12) for v in values}), 16)
        self.assertAlmostEqual(values[15], value("C11"))
        self.assertAlmostEqual(values[0], sum(value(ref) for ref in ("C11", "C13", "C14", "C15", "C16")))

    def test_presets_use_a_setting_with_the_largest_capacitor_out(self):
        b = horizontal()
        for name, preset in deflect_bench.presets().items():
            with self.subTest(preset=name):
                self.assertAlmostEqual(b.capacitance(int(preset["s_cap"])), 452e-9, delta=1e-9)


class HorizontalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.width = deflect_bench.default_width()

    def test_s_capacitor_voltage_is_the_supply_times_the_width_duty(self):
        b = horizontal()
        for duty in (0.5, 0.75, self.width):
            with self.subTest(duty=duty):
                self.assertAlmostEqual(b.run(supply=SUPPLY, duty=duty).mean(b.s_top) / (duty * SUPPLY), 1.0, delta=0.03)

    def test_scan_current_is_proportional_to_the_width_duty(self):
        b = horizontal()
        per_duty = [scan_amps(b.run(supply=SUPPLY, duty=duty)) / duty for duty in (0.5, 0.75, self.width)]
        for amps in per_duty:
            self.assertAlmostEqual(amps / per_duty[-1], 1.0, delta=0.03)

    def test_retrace_follows_the_yoke_the_choke_and_the_retrace_capacitor(self):
        for name, (henries, _) in YOKES.items():
            b = horizontal(name)
            t = b.run(supply=SUPPLY, duty=self.width)
            parallel = henries * CHOKE_H / (henries + CHOKE_H)
            expected = math.pi * math.sqrt(parallel * value("C6"))
            pulse = t.mean(b.s_top) * (1.0 + math.pi / 2.0 * (LINE - expected) / expected)
            with self.subTest(yoke=name):
                self.assertAlmostEqual(retrace_seconds(t, b) / expected, 1.0, delta=0.08)
                self.assertAlmostEqual(t.high(b.out) / pulse, 1.0, delta=0.08)

    def test_retrace_pulse_is_inside_the_transistor_rating_at_100_volts_of_scan_supply(self):
        for name in YOKES:
            b = horizontal(name)
            t = b.run(supply=100.0 / self.width, duty=self.width)
            with self.subTest(yoke=name):
                self.assertLess(t.high(b.out), DERATING * OUTPUT_TRANSISTOR_V)

    def test_output_transistor_of_td_hv_gives_the_same_retrace(self):
        b = horizontal()
        drawn = b.run(supply=SUPPLY, duty=self.width)
        other = b.run(supply=SUPPLY, duty=self.width, values={"Q2": "IMBF170R650M1XTMA1"})
        self.assertAlmostEqual(other.high(b.out) / drawn.high(b.out), 1.0, delta=0.03)
        self.assertAlmostEqual(scan_amps(other) / scan_amps(drawn), 1.0, delta=0.03)

    def test_retrace_ends_before_the_gate_turns_on(self):
        on_at = (1.0 - deflect_bench.hot_on_share()) * LINE
        for name in YOKES:
            b = horizontal(name)
            t = b.run(supply=SUPPLY, duty=self.width)
            with self.subTest(yoke=name):
                self.assertLess(retrace_seconds(t, b), 0.6 * on_at)
                self.assertLess(abs(t.at(b.out, t.start + on_at - 1e-6)), 10.0)

    def test_body_diode_carries_the_scan_until_the_gate_turns_on(self):
        b = horizontal()
        t = b.run(supply=SUPPLY, duty=self.width)
        on_at = t.start + (1.0 - deflect_bench.hot_on_share()) * LINE
        before, after = t.at(b.out, on_at - 0.5e-6), t.at(b.out, on_at + 1e-6)
        self.assertLess(before, -2.5)
        self.assertGreater(after, -1.0)
        self.assertLess((after - before) / t.mean(b.s_top), 0.05)

    def test_gate_turn_on_after_the_retrace_removes_the_diode_step(self):
        b = horizontal()
        late, early = b.run(supply=SUPPLY, duty=self.width), b.run(supply=SUPPLY, duty=self.width, hot_on=0.7)
        for share in (0.35, 0.45):
            self.assertGreater(early.at(b.out, early.start + share * LINE), -1.0)
        self.assertAlmostEqual(early.high(b.out) / late.high(b.out), 1.0, delta=0.01)

    def test_width_switches_never_conduct_together(self):
        b = horizontal()
        for duty in (0.5, self.width):
            t = b.run(supply=SUPPLY, duty=duty)
            node = t.v[b.supply_side]
            both = [k for k in range(len(t.time)) if t.v[b.high_gate][k] - node[k] > 2.0 and t.v[b.low_gate][k] > 2.0]
            with self.subTest(duty=duty):
                self.assertEqual(both, [])

    def test_width_half_bridge_stays_inside_the_transistor_rating(self):
        b = horizontal()
        supply = DERATING * WIDTH_TRANSISTOR_V
        t = b.run(supply=supply, duty=0.5)
        self.assertLess(t.high(b.supply_side), supply + 3.0)
        self.assertGreater(t.low(b.supply_side), -3.0)

    def test_high_side_supply_holds_at_the_default_width(self):
        b = horizontal()
        t = b.run(supply=SUPPLY, duty=self.width, lines=300, keep=4)
        self.assertGreater(min(t.difference(b.bootstrap, b.supply_side)), DRIVER_LOCKOUT_V + 1.0)

    def test_full_width_duty_starves_the_high_side_driver(self):
        b = horizontal()
        t = b.run(supply=SUPPLY, duty=1.0, lines=300, keep=4)
        self.assertLess(min(t.difference(b.bootstrap, b.supply_side)), DRIVER_LOCKOUT_V)

    def test_desktop_app_keeps_the_width_below_full_duty(self):
        with open(deflect_bench.GUI, encoding="utf-8") as f:
            scale = re.search(r"input_settings_h_size = Scale::with_range\(Orientation::Horizontal, ([\d.]+), ([\d.]+),", f.read())
        self.assertLessEqual(float(scale.group(2)), 0.97)
        self.assertLessEqual(self.width, float(scale.group(2)))

    def test_preset_capacitance_keeps_the_s_capacitors_and_their_switches_inside_the_ratings(self):
        for name in YOKES:
            b = horizontal(name)
            t = b.run(supply=100.0 / self.width, duty=self.width, s_cap=1, lines=120)
            across = [max(t.difference(drain, b.sense)) for drain, _ in b.switches.values()]
            with self.subTest(yoke=name):
                self.assertLess(max(across), DERATING * S_SWITCH_V)
                self.assertLess(t.high(b.s_top), DERATING * S_CAPACITOR_V)
                self.assertGreater(t.low(b.s_top), 0.0)

    def test_smallest_capacitance_overloads_the_open_switches_with_a_2_mh_yoke(self):
        b = horizontal()
        t = b.run(supply=100.0 / self.width, duty=self.width, s_cap=15, lines=120)
        self.assertGreater(max(max(t.difference(drain, b.sense)) for drain, _ in b.switches.values()), S_SWITCH_V)
        self.assertGreater(t.high(b.s_top), S_CAPACITOR_V)

    def test_s_voltage_signal_reads_the_capacitor_voltage(self):
        b = horizontal()
        t = b.run(supply=SUPPLY, duty=self.width)
        scale = (value("R27") + value("R28")) / value("R28")
        self.assertAlmostEqual(t.mean(b.s_voltage) * scale / t.mean(b.s_top), 1.0, delta=0.02)
        self.assertLess(t.high(b.s_voltage), DERATING * ADC_PIN_V)

    def test_retrace_signal_fits_the_converter_input_at_the_transistor_rating(self):
        share = value("R67") / (value("R66") + value("R67"))
        self.assertLess(OUTPUT_TRANSISTOR_V * share, DERATING * ADC_PIN_V)


class VerticalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bench = VerticalBench()
        cls.scan = cls.bench.scan
        cls.visible = range(cls.scan.blanked, cls.scan.last + 1)

    def errors(self, trace, magnitude):
        setpoints = trace.setpoints[-self.scan.lines:]
        return [(self.bench.yoke_amps(trace, line) - setpoints[line]) / magnitude for line in self.visible]

    def test_scan_current_follows_the_setpoint_at_the_supply_voltage_of_the_firmware(self):
        b = self.bench
        for name, preset in deflect_bench.presets().items():
            magnitude = preset["v_mag_amps"]
            with self.subTest(preset=name):
                errors = self.errors(b.run(magnitude=magnitude, linearity=preset["vertical_linearity"]), magnitude)
                self.assertLess(max(abs(e) for e in errors), 0.06)

    def test_scan_current_grows_with_the_supply_voltage(self):
        b = self.bench
        low, high = b.run(), b.run(supply=48.0)
        ratio = b.yoke_amps(high, 40) / b.yoke_amps(low, 40)
        self.assertAlmostEqual(ratio, 48.0 / b.drive.input_volts, delta=0.05)

    def test_board_supply_differs_from_the_supply_voltage_of_the_firmware(self):
        self.assertIn("+48V", deflect_bench.netlist().nets)
        self.assertEqual(self.bench.supply, self.bench.stage.node("+48V"))
        self.assertLess(self.bench.drive.input_volts, 48.0)

    def test_retrace_ends_inside_the_blanked_lines(self):
        b = self.bench
        for name, preset in deflect_bench.presets().items():
            magnitude = preset["v_mag_amps"]
            t = b.run(magnitude=magnitude, linearity=preset["vertical_linearity"])
            setpoints = t.setpoints[-self.scan.lines:]
            settled = [line for line in range(self.scan.blanked) if abs(b.yoke_amps(t, line) - setpoints[line]) > 0.06 * magnitude]
            with self.subTest(preset=name):
                self.assertLess(max(settled, default=0), self.scan.blanked - 5)

    def test_beam_is_off_while_the_yoke_current_returns_to_the_top(self):
        b = self.bench
        t = b.run()
        bottom, top = b.yoke_amps(t, self.scan.last), b.yoke_amps(t, self.scan.lines - 1)
        self.assertLess(bottom, -0.8 * 0.23)
        self.assertGreater(top, 0.8 * 0.23)
        self.assertTrue(self.scan.beam_ends_with_the_scan)

    def test_filter_inductor_current_at_retrace_is_inside_the_saturation_rating(self):
        b = self.bench
        for name, preset in deflect_bench.presets().items():
            t = b.run(magnitude=preset["v_mag_amps"], linearity=preset["vertical_linearity"])
            peak = max(abs(x) for x in t.window("i(ll501)") + t.window("i(ll502)"))
            with self.subTest(preset=name):
                self.assertLess(peak, FILTER_INDUCTOR_SATURATION_A)

    def test_filter_inductor_saturates_at_retrace_with_the_board_supply(self):
        t = self.bench.run(supply=48.0)
        self.assertGreater(max(abs(x) for x in t.window("i(ll501)")), FILTER_INDUCTOR_SATURATION_A)

    def test_scan_current_depends_on_the_yoke_constants_of_the_firmware(self):
        drive = self.bench.drive
        other = VerticalBench(yoke_ohms=1.5 * drive.resistance)
        ratio = other.yoke_amps(other.run(), 40) / self.bench.yoke_amps(self.bench.run(), 40)
        self.assertAlmostEqual(ratio, 1.0 / 1.5, delta=0.05)

    def test_sense_resistor_reads_the_yoke_current_with_the_sign_of_the_setpoint(self):
        b = self.bench
        t = b.run()
        for line in (40, 220):
            self.assertAlmostEqual(b.sensed_amps(t, line), b.yoke_amps(t, line), delta=0.002)
            self.assertGreater(b.sensed_amps(t, line) * t.setpoints[-self.scan.lines:][line], 0.0)

    def test_sense_signal_fits_the_converter_input_at_the_current_limit(self):
        swing = self.scan.limit * self.bench.sense_ohms * SENSE_AMPLIFIER_GAIN
        self.assertLess(ADC_PIN_V / 2.0 + swing, DERATING * ADC_PIN_V)
        self.assertGreater(ADC_PIN_V / 2.0 - swing, (1.0 - DERATING) * ADC_PIN_V)

    def scan_fault(self, trace, magnitude):
        constant = lambda name: deflect_bench.core_number("scan_fault.rs", name)    # noqa: E731
        threshold = max(magnitude * constant("THRESHOLD_FRACTION"), constant("THRESHOLD_FLOOR_AMPS"))
        seen = [self.bench.sensed_amps(trace, line) for line in range(self.scan.lines)]
        above = sum(1 for amps in seen if amps >= threshold) / len(seen)
        below = sum(1 for amps in seen if amps <= -threshold) / len(seen)
        return min(above, below) < constant("MIN_FRACTION")

    def test_scan_fault_stays_clear_with_a_yoke_and_trips_without_one(self):
        b = self.bench
        for name, preset in deflect_bench.presets().items():
            magnitude = preset["v_mag_amps"]
            with self.subTest(preset=name):
                self.assertFalse(self.scan_fault(b.run(magnitude=magnitude), magnitude))
                self.assertTrue(self.scan_fault(b.run(magnitude=magnitude, connected=False), magnitude))


if __name__ == "__main__":
    unittest.main()
