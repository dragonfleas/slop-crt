import json
import os
import re
import tempfile
import unittest

import bringup
import hv_bench
from flyback import coupling, dotted_pins
from hv_bench import (Bench, EARLIER_FIRMWARE_ON_TIME, FIRMWARE_ON_TIME, LINE, firmware_constant, firmware_on_time,
                      firmware_start, firmware_start_delay)
from hv_circuit import parse_value, rating
from hv_parts import (BAT54_REVERSE_V, HALF_BRIDGE_DRAIN_V, MCU_PIN_MAX_V, MCU_PIN_MIN_V, Q12_DRAIN_V, Q12_PEAK_A,
                      SCHMITT_3V3)

SUPPLIES = (100.0, 123.0, 200.0)
VARIANTS = {
    "nominal": {},
    "loose primary": {"primary_leakage": 0.10},
    "winding capacitance": {"hv_capacitance": 1.5e-9},
    "catalog ratio": {"hv_ratio": 37.0},
}
if hv_bench.measured_part():
    VARIANTS["measured"] = hv_bench.measured_part()
DERATING = 0.8
GATE_STILL_OFF_V = 1.5
MCU_INPUT_LOW_V = 0.3 * 3.3
DRIVER_INPUT_HIGH_V, DRIVER_INPUT_LOW_V = 2.4, 0.8
COMPARATOR_INPUT_MAX_V = 12.0 - 2.0
FUSE_A = 0.4
K7000_SUPPLY_V = 123.0
HR_7717_TAP_VPP = {4: 200.0, 5: 100.0, 6: 150.0, 9: 25.0, 10: 140.0}
HR_7717_RISING_ENDS = {6, 10}
HR_7717_ANODE_V = 25200.0
R0805_W, R0805_V = 0.125, 150.0
SENSE_OHMS = 0.01

_benches = {}


def bench(variant="nominal"):
    if variant not in _benches:
        _benches[variant] = Bench(**VARIANTS[variant])
    return _benches[variant]


def gate_rises(trace, node, after=0.0):
    t, g = trace.time, trace.v[node]
    return [k for k in range(1, len(t)) if g[k - 1] < 6.0 <= g[k] and t[k] > after]


def closing_volts(trace, gate, node, source=None, after=None):
    after = trace.start if after is None else after
    drive = trace.v[gate] if source is None else [g - s for g, s in zip(trace.v[gate], trace.v[source])]
    across = trace.v[node] if source is None else [n - s for n, s in zip(trace.v[node], trace.v[source])]
    return [across[k - 1] for k in range(1, len(drive))
            if drive[k - 1] < GATE_STILL_OFF_V <= drive[k] and trace.time[k] > after]


def gate_falls(trace, node, after=0.0):
    t, g = trace.time, trace.v[node]
    return [k for k in range(1, len(t)) if g[k - 1] >= 6.0 > g[k] and t[k] > after]


class FlybackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.measured = hv_bench.measurements()
        cls.flyback = bench().flyback

    def test_note_gives_every_winding(self):
        for pair in ((1, 2), (3, 4), (3, 5), (3, 6), (4, 5), (5, 6), (7, 9), (7, 10), (9, 10)):
            with self.subTest(pair):
                self.assertIn(pair, self.measured)

    def test_pins_4_and_5_share_a_sense_and_pin_6_opposes_them(self):
        self.assertGreater(coupling(self.measured, 3, 4, 5), 0.9)
        self.assertLess(coupling(self.measured, 3, 5, 6), -0.8)

    def test_pins_9_and_10_share_a_sense(self):
        self.assertGreater(coupling(self.measured, 7, 9, 10), 0.9)

    def test_taps_4_and_5_fit_the_k7000_scan_rectified_supplies(self):
        self.assertTrue(24.0 < self.flyback.ratio[4] * K7000_SUPPLY_V < 28.0)
        self.assertTrue(12.0 < self.flyback.ratio[5] * K7000_SUPPLY_V < 15.5)

    def turns(self, pin):
        common = 3 if pin in (4, 5, 6) else 7
        return (self.measured[tuple(sorted((common, pin)))] / self.measured[(1, 2)]) ** 0.5

    def test_taps_fit_the_hr_7717_diagram(self):
        for pin, volts in HR_7717_TAP_VPP.items():
            with self.subTest(pin):
                by_turns = self.turns(pin) / self.turns(5) * HR_7717_TAP_VPP[5]
                self.assertAlmostEqual(by_turns / volts, 1.0, delta=0.1)

    def anode_volts_at_the_hr_7717_tap_voltages(self, variant):
        b = bench(variant)
        t = b.run(ht=K7000_SUPPLY_V, cycles=70)
        return [t.mean(b.anode) / t.high(b.drain) * HR_7717_TAP_VPP[pin] / self.turns(pin) for pin in (4, 5, 6)]

    def test_catalog_ratio_gives_the_hr_7717_anode_voltage_or_more(self):
        volts = self.anode_volts_at_the_hr_7717_tap_voltages("catalog ratio")
        self.assertAlmostEqual(min(volts) / HR_7717_ANODE_V, 1.0, delta=0.03)
        self.assertLess(max(volts), 1.2 * HR_7717_ANODE_V)

    def test_assumed_ratio_gives_less_than_the_hr_7717_anode_voltage(self):
        self.assertLess(max(self.anode_volts_at_the_hr_7717_tap_voltages("nominal")), 0.92 * HR_7717_ANODE_V)

    def test_symbol_dots_mark_the_ends_that_rise_in_the_flyback_pulse(self):
        folder = os.path.dirname(hv_bench.SCHEMATIC)
        rising = {pin for pin in HR_7717_RISING_ENDS if self.flyback.ratio[pin] < 0}
        self.assertEqual(rising, HR_7717_RISING_ENDS)
        self.assertGreater(self.flyback.ratio[4], 0)
        for name in ("td-hv.kicad_sym", "flyback.kicad_sch"):
            with self.subTest(name), open(os.path.join(folder, name), encoding="utf-8") as f:
                dotted, anode_ends = dotted_pins(f.read())
                self.assertEqual(dotted, {1} | HR_7717_RISING_ENDS)
                self.assertEqual(anode_ends, 1)

    def test_symbol_has_a_pin_for_every_pad(self):
        footprint = os.path.join(os.path.dirname(hv_bench.SCHEMATIC), "td-hv.pretty", "053X0528-001.kicad_mod")
        with open(footprint, encoding="utf-8") as f:
            pads = set(re.findall(r'\(pad "?(\d+)"? thru_hole', f.read()))
        self.assertEqual(pads, set(hv_bench.netlist().components["L1"].pins))


class MeasuredPartTests(unittest.TestCase):
    TRUE_RATIO = 33.0
    TRUE_BLEEDER_OHMS = 420e6
    LOW_SUPPLY_V = 40.0

    def write(self, entered):
        handle, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.remove, path)
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(entered, f)
        return path

    def test_file_without_values_adds_no_model(self):
        path = self.write({"inductances_mh": {"1-2": None}, "primary_ohms": None, "hv_ratio": None})
        self.assertEqual(hv_bench.measured_part(path), {})

    def test_entered_values_reach_the_flyback_model(self):
        path = self.write({"inductances_mh": {"2-1": 5.2, "3-6": None}, "primary_ohms": 1.1, "hv_ratio": 31.5,
                           "bleeder_ohms": None})
        b = Bench(**hv_bench.measured_part(path))
        self.assertAlmostEqual(b.flyback.lp, 5.2e-3)
        self.assertEqual(b.flyback.measured[(3, 6)], hv_bench.measurements()[(3, 6)])
        self.assertEqual((b.flyback.p["primary_ohms"], b.flyback.p["hv_ratio"]), (1.1, 31.5))
        self.assertEqual(b.flyback.p["bleeder_ohms"], bench().flyback.p["bleeder_ohms"])

    def test_readings_at_a_low_supply_give_back_the_turns_ratio_and_the_divider_resistance(self):
        part = Bench(hv_ratio=self.TRUE_RATIO, bleeder_ohms=self.TRUE_BLEEDER_OHMS)
        seen = bringup.readings(part, self.LOW_SUPPLY_V)
        anode = 1e3 * seen["anode_kv"]
        ratio = bringup.fit_ratio(self.LOW_SUPPLY_V, seen["pulse"], anode, {"bleeder_ohms": self.TRUE_BLEEDER_OHMS})
        self.assertAlmostEqual(ratio, self.TRUE_RATIO, delta=0.5)
        sense_ohms = parse_value(hv_bench.netlist().components[bringup.SENSE_RESISTOR].value)
        ohms = bringup.fit_bleeder(anode, seen["divider"], sense_ohms)
        self.assertAlmostEqual(ohms / self.TRUE_BLEEDER_OHMS, 1.0, delta=0.03)

    def test_bring_up_document_carries_the_readings_of_both_stock_models(self):
        with open(os.path.join(os.path.dirname(hv_bench.SCHEMATIC), "BRINGUP.md"), encoding="utf-8") as f:
            written = bringup.documented(f.read())
        self.assertEqual(len(written), len(bringup.RATIOS))
        for ratio, rows in zip(bringup.RATIOS, written):
            b = Bench(hv_ratio=ratio)
            simulated = bringup.documented(bringup.table([bringup.readings(b, ht) for ht in bringup.STEPS]))[0]
            self.assertEqual(len(rows), len(simulated))
            for row, expected in zip(rows, simulated):
                for cell, value in zip(row, expected):
                    last_digit = 10.0 ** -len(cell.partition(".")[2])
                    with self.subTest(ratio=ratio, ht=row[0], written=cell):
                        self.assertLessEqual(abs(float(cell) - float(value)), max(1.5 * last_digit, 0.02 * float(value)))

    def test_first_step_stays_below_four_kilovolts(self):
        for ratio in bringup.RATIOS:
            with self.subTest(ratio):
                self.assertLess(bringup.readings(Bench(hv_ratio=ratio), bringup.STEPS[0])["anode_kv"], 4.0)


class LayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        board = os.path.splitext(hv_bench.SCHEMATIC)[0] + ".kicad_pcb"
        cls.report = hv_bench.kicad.design_rule_check(board)

    def test_every_connection_is_routed(self):
        self.assertEqual([v["description"] for v in self.report.get("unconnected_items", [])], [])

    def test_layout_has_the_parts_and_nets_of_the_schematic(self):
        self.assertEqual([(v["description"], [i["description"] for i in v["items"]])
                          for v in self.report.get("schematic_parity", [])], [])

    def test_no_design_rule_is_broken(self):
        errors = [v["description"] for v in self.report.get("violations", []) if v["severity"] == "error"]
        self.assertEqual(errors, [])


class DriveTests(unittest.TestCase):
    def cases(self):
        for variant in VARIANTS:
            for ht in SUPPLIES:
                with self.subTest(variant=variant, supply=ht):
                    yield bench(variant), ht

    def test_flyback_pulse_is_inside_the_voltage_ratings(self):
        parts = hv_bench.netlist().components
        limit = min(Q12_DRAIN_V, rating(parts["C24"].value), rating(parts["R41"].value), rating(parts["C5"].value))
        for b, ht in self.cases():
            self.assertLess(b.run(ht=ht).high(b.drain), DERATING * limit)

    def test_switch_turns_on_at_zero_volts(self):
        for b, ht in self.cases():
            t = b.run(ht=ht)
            volts = closing_volts(t, b.gate, b.drain)
            self.assertEqual(len(volts), 3)
            self.assertLess(max(volts), 10.0)

    def test_switch_turns_on_at_zero_volts_up_to_24_khz(self):
        for variant in VARIANTS:
            b = bench(variant)
            t = b.run(period=1 / 24000.0, cycles=70)
            with self.subTest(variant=variant):
                self.assertLess(max(closing_volts(t, b.gate, b.drain)), 10.0)
        b = bench()
        self.assertGreater(EARLIER_FIRMWARE_ON_TIME, 1 / 31500.0)
        early = b.run(period=1 / 24000.0, on_time=EARLIER_FIRMWARE_ON_TIME, cycles=70)
        self.assertGreater(max(closing_volts(early, b.gate, b.drain)), 123.0)

    def test_switch_turns_on_with_voltage_across_it_at_31_khz(self):
        for variant in VARIANTS:
            b = bench(variant)
            t = b.run(period=1 / 31500.0, cycles=70)
            with self.subTest(variant=variant):
                self.assertGreater(max(closing_volts(t, b.gate, b.drain)), 0.2 * 123.0)

    def test_pulse_ends_before_the_next_on_time(self):
        for b, ht in self.cases():
            t = b.run(ht=ht)
            width = t.width_above(b.drain, 0.05 * t.high(b.drain)) / 3
            self.assertLess(width, 0.8 * (LINE - FIRMWARE_ON_TIME))

    def test_switch_current_is_inside_its_rating(self):
        for b, ht in self.cases():
            t = b.run(ht=ht)
            amps = t.high(b.j1["current"], t.start + 5e-6, t.start + 30e-6) / 0.01
            self.assertLess(amps, DERATING * Q12_PEAK_A)

    def test_gate_drive_levels(self):
        b = bench()
        driver_in = b.circuit.pin("U13", 3)
        t = b.run(extra_vectors=(driver_in,))
        self.assertGreater(t.high(driver_in), DRIVER_INPUT_HIGH_V)
        self.assertLess(t.low(driver_in), DRIVER_INPUT_LOW_V)
        self.assertGreater(t.high(b.gate), 11.5)
        self.assertLess(t.low(b.gate), 0.5)

    def test_pulse_follows_the_supply(self):
        for variant in VARIANTS:
            b = bench(variant)
            ratios = [b.run(ht=ht).high(b.drain) / ht for ht in SUPPLIES]
            with self.subTest(variant):
                self.assertLess(max(ratios) / min(ratios), 1.03)
                self.assertTrue(4.0 < min(ratios) and max(ratios) < 6.5)

    def test_on_time_does_not_set_the_pulse(self):
        for variant in ("nominal", "winding capacitance"):
            b = bench(variant)
            peaks = [b.run(on_time=x).high(b.drain) for x in (25e-6, FIRMWARE_ON_TIME, 40e-6)]
            with self.subTest(variant):
                self.assertLess(max(peaks) / min(peaks), 1.03)

    def test_no_drive_without_a_drive_signal(self):
        b = bench()
        for mode in ("low", "open"):
            with self.subTest(mode):
                self.assertLess(b.run(pwm=mode, cycles=20).high(b.gate), 0.5)

    def test_idle_half_bridge_needs_jp1(self):
        b = bench()
        self.assertLess(b.run(jumper_closed=False, cycles=30).high(b.anode), 1000.0)

    def test_supply_current_is_inside_the_fuse_rating(self):
        for variant in VARIANTS:
            b = bench(variant)
            with self.subTest(variant):
                amps = -b.run(beam=0.5e-3, cycles=80).mean("i(vtbht)")
                self.assertLess(amps, DERATING * FUSE_A)

    def test_board_ends_a_stuck_drive_signal(self):
        b = bench()
        t = b.run(pwm="high", cycles=30, keep=30)
        self.assertLess(t.at(b.gate, 1.5e-3), 0.5)

    def test_stuck_drive_signal_costs_one_long_pulse(self):
        b = bench()
        stick_at = 40 * LINE + 5e-6
        lengths = {}
        for thresholds in SCHMITT_3V3:
            t = b.run(ht=max(SUPPLIES), cycles=60, keep=22, stick_at=stick_at, schmitt=thresholds)
            start = t.time[gate_rises(t, b.gate, after=stick_at - 10e-6)[0]]
            falls = gate_falls(t, b.gate, after=start)
            end = t.time[falls[-1]]
            lengths[thresholds] = end - start
            with self.subTest(thresholds=thresholds):
                self.assertEqual(len(gate_rises(t, b.gate, after=end)), 0)
                self.assertLess(end - start, 150e-6)
                self.assertLess(t.at(b.j1["current"], end - 1e-6) / SENSE_OHMS, DERATING * Q12_PEAK_A)
        self.assertGreater(min(lengths.values()), 1.1 * firmware_on_time(1 / 15500.0))


    def test_stuck_drive_pulse_stays_below_the_drain_rating_at_the_k7000_supply(self):
        b = bench()
        stick_at = 40 * LINE + 5e-6
        for thresholds in SCHMITT_3V3:
            t = b.run(ht=K7000_SUPPLY_V, cycles=60, keep=22, stick_at=stick_at, schmitt=thresholds)
            with self.subTest(thresholds=thresholds):
                self.assertLess(t.high(b.drain, stick_at), 0.9 * Q12_DRAIN_V)


class StartTests(unittest.TestCase):
    LARGE_TUBE = 2.5e-9
    MODEL_TUBE = 100e-12
    LINES = 420

    def start(self, ramp):
        b = bench()
        on_times = firmware_start(LINE, self.LINES, ramp)
        return b, b.run(ht=max(SUPPLIES), tube_farads=self.MODEL_TUBE, cycles=self.LINES, keep=self.LINES,
                        on_times=on_times)

    def test_ramp_keeps_the_start_pulse_near_its_settled_value(self):
        ramp = firmware_constant("START_RAMP_NS") * 1e-9 * self.MODEL_TUBE / self.LARGE_TUBE
        self.assertLess(ramp, 0.8 * self.LINES * LINE)
        b, t = self.start(ramp)
        settled = t.high(b.drain, (self.LINES - 3) * LINE)
        highest = t.high(b.drain, 0.0)
        self.assertLess(highest, 1.05 * settled)
        self.assertLess(highest, DERATING * Q12_DRAIN_V)
        self.assertLess(t.high(b.anode, 0.0), 1.02 * t.at(b.anode, t.time[-1]))

    def test_start_at_the_full_on_time_overshoots(self):
        b = bench()
        t = b.run(ht=max(SUPPLIES), tube_farads=self.MODEL_TUBE, cycles=60, keep=60)
        settled = b.run(ht=max(SUPPLIES), tube_farads=self.MODEL_TUBE).high(b.drain)
        self.assertGreater(t.high(b.drain, 0.0), 1.1 * settled)
        self.assertGreater(t.high(b.drain, 0.0), DERATING * Q12_DRAIN_V)


class RegulationTests(unittest.TestCase):
    HT = max(SUPPLIES)
    LARGE_TUBE = 2.5e-9
    MODEL_TUBE = 100e-12
    DRIVER_LOCKOUT_V = 8.9

    @classmethod
    def setUpClass(cls):
        cls.limit = hv_bench.firmware_charge_limit(LINE)

    def switch_voltages(self, b, t):
        return (closing_volts(t, b.high_gate, b.j1["ht"], source=b.bridge_node),
                closing_volts(t, b.low_gate, b.bridge_node))

    def test_window_sets_the_high_voltage_in_proportion(self):
        b = bench()
        windows = (10e-6, 20e-6, 30e-6, 40e-6)
        slopes = [b.regulated(w, ht=self.HT).mean(b.anode) / w for w in windows]
        for slope in slopes:
            self.assertLess(abs(slope / slopes[-1] - 1.0), 0.05)

    def test_no_window_makes_no_high_voltage(self):
        b = bench()
        t = b.regulated(0.0, ht=self.HT)
        self.assertLess(t.mean(b.anode), 100.0)
        self.assertLess(t.high(b.drain), 5.0)

    def test_longest_window_gives_most_of_the_voltage_of_the_closed_jumper(self):
        b = bench()
        for ht in SUPPLIES:
            with self.subTest(ht=ht):
                regulated, direct = b.regulated(self.limit, ht=ht), b.run(ht=ht)
                share = regulated.mean(b.anode) / direct.mean(b.anode)
                self.assertGreater(share, 0.9)
                self.assertLess(share, 1.0)
                self.assertLess(regulated.high(b.drain), direct.high(b.drain))

    def test_longest_window_leaves_the_primary_grounded_for_the_whole_flyback_pulse(self):
        for variant in VARIANTS:
            b = bench(variant)
            t = b.regulated(self.limit, ht=self.HT)
            peak = t.high(b.drain)
            during = [node for node, drain in zip(t.window(b.bridge_node), t.window(b.drain)) if drain > 0.05 * peak]
            with self.subTest(variant=variant):
                self.assertGreater(len(during), 100)
                self.assertLess(max(during), 0.05 * self.HT)

    def test_both_switches_close_on_less_than_a_tenth_of_the_supply(self):
        b = bench()
        for window in (10e-6, 20e-6, self.limit):
            with self.subTest(window=window):
                at_high, at_low = self.switch_voltages(b, b.regulated(window, ht=self.HT))
                self.assertEqual((len(at_high), len(at_low)), (3, 3))
                self.assertLess(max(at_high), 0.1 * self.HT)
                self.assertLess(max(at_low), 0.1 * self.HT)
                self.assertLess(max(closing_volts(b.regulated(window, ht=self.HT), b.gate, b.drain)), 10.0)

    def test_window_of_5_us_closes_the_high_side_with_voltage_across_it(self):
        b = bench()
        at_high, _ = self.switch_voltages(b, b.regulated(5e-6, ht=self.HT))
        self.assertGreater(max(at_high), 0.1 * self.HT)
        self.assertLess(max(at_high), 0.3 * self.HT)

    def test_switches_never_conduct_together(self):
        b = bench()
        for window in (20e-6, self.limit):
            t = b.regulated(window, ht=self.HT)
            node = t.v[b.bridge_node]
            both = [k for k in range(len(t.time)) if t.v[b.high_gate][k] - node[k] > 2.0 and t.v[b.low_gate][k] > 2.0]
            with self.subTest(window=window):
                self.assertEqual(both, [])

    def test_high_side_supply_stays_above_the_driver_lockout(self):
        b = bench()
        for window in (0.0, 20e-6, self.limit):
            t = b.regulated(window, ht=self.HT)
            with self.subTest(window=window):
                self.assertGreater(min(t.difference(b.bootstrap, b.bridge_node)), self.DRIVER_LOCKOUT_V + 1.0)

    def test_bridge_node_stays_inside_the_switch_rating(self):
        b = bench()
        t = b.regulated(self.limit, ht=self.HT)
        self.assertLess(t.high(b.bridge_node), self.HT + 2.0)
        self.assertGreater(t.low(b.bridge_node), -2.0)
        self.assertLessEqual(t.high(b.bridge_node), DERATING * HALF_BRIDGE_DRAIN_V + 2.0)

    def test_supply_current_at_full_beam_is_inside_the_fuse_rating(self):
        b = bench()
        t = b.regulated(35e-6, ht=self.HT, beam=1.5e-3, cycles=120)
        self.assertLess(-t.mean("i(vtbht)"), DERATING * FUSE_A)

    def test_divider_follows_the_anode_under_beam_load_and_the_winding_signal_does_not(self):
        b = bench()
        dark = b.regulated(35e-6, ht=self.HT, cycles=120)
        bright = b.regulated(35e-6, ht=self.HT, beam=1.5e-3, cycles=120)
        anode = bright.mean(b.anode) / dark.mean(b.anode)
        divider = bright.mean(b.j1["divider"]) / dark.mean(b.j1["divider"])
        self.assertLess(anode, 0.99)
        self.assertLess(abs(divider / anode - 1.0), 0.005)
        self.assertGreater(bright.mean(b.j1["tertiary"]), dark.mean(b.j1["tertiary"]))

    def test_idle_bridge_tells_a_closed_jumper_from_an_open_one(self):
        b = bench()
        winding = hv_bench.firmware_float("PROBE_TERTIARY_VOLTS")
        share = hv_bench.firmware_float("PROBE_DIVIDER_FRACTION")
        for ht in SUPPLIES:
            closed, opened = b.run(ht=ht, cycles=120), b.run(ht=ht, jumper_closed=False, cycles=120)
            lowest_target = b.regulated(self.limit, ht=ht).mean(b.j1["divider"]) / 2.0
            with self.subTest(ht=ht):
                self.assertGreater(closed.mean(b.j1["tertiary"]), 2.0 * winding)
                self.assertLess(opened.high(b.j1["tertiary"]), winding / 2.0)
                self.assertGreater(closed.mean(b.j1["divider"]), 2.0 * share * lowest_target)
                self.assertLess(opened.high(b.j1["divider"]), share * lowest_target / 2.0)

    def test_start_by_the_window_ramp_closes_the_switch_at_zero_and_does_not_overshoot(self):
        b = bench()
        final = 40e-6
        ramp = hv_bench.firmware_constant("RAMP_NS") * 1e-9 * final / self.limit * self.MODEL_TUBE / self.LARGE_TUBE
        ramp_lines, lines = int(ramp / LINE), 400
        self.assertLess(ramp_lines, 0.8 * lines)
        windows = [final * min(1.0, (line + 1) / ramp_lines) for line in range(lines + 1)]
        t = b.regulated(windows, ht=self.HT, tube_farads=self.MODEL_TUBE, cycles=lines, keep=lines)
        settled = t.high(b.drain, (lines - 3) * LINE)
        self.assertLess(t.high(b.drain, 0.0), 1.05 * settled)
        self.assertLess(t.high(b.anode, 0.0), 1.02 * t.at(b.anode, t.time[-1]))
        self.assertLess(max(closing_volts(t, b.gate, b.drain, after=0.0)), 0.05 * self.HT)


class SenseTests(unittest.TestCase):
    def test_drain_and_winding_signals_stay_inside_the_pin_limits(self):
        for variant in VARIANTS:
            b = bench(variant)
            t = b.run(ht=max(SUPPLIES))
            for name in ("drain_sense", "tertiary"):
                with self.subTest(variant=variant, signal=name):
                    self.assertGreater(t.low(b.j1[name]), MCU_PIN_MIN_V)
                    self.assertLess(t.high(b.j1[name]), 3.3)

    def test_drain_signal_scale(self):
        b = bench()
        t = b.run()
        self.assertAlmostEqual(t.high(b.j1["drain_sense"]) * 1001.0 / t.high(b.drain), 1.0, delta=0.02)

    def test_winding_signal_follows_the_flyback_pulse(self):
        b = bench()
        low, high = (b.run(ht=ht, cycles=120) for ht in (100.0, 200.0))
        signal = high.mean(b.j1["tertiary"]) / low.mean(b.j1["tertiary"])
        pulse = (high.high(b.drain) - 200.0) / (low.high(b.drain) - 100.0)
        self.assertAlmostEqual(signal / pulse, 1.0, delta=0.1)

    def test_beam_current_signal_is_inside_the_pin_limits(self):
        b = bench()
        for beam in (0.0, 0.5e-3, 1.5e-3):
            t = b.run(beam=beam, cycles=80)
            with self.subTest(beam=beam):
                self.assertGreater(t.low(b.j1["beam"]), 0.0)
                self.assertLess(t.high(b.j1["beam"]), 3.3 + 0.01)

    def test_beam_current_signal_scale(self):
        b = bench()
        low, high = (b.run(beam=beam, cycles=80).mean(b.j1["beam"]) for beam in (0.5e-3, 1.5e-3))
        self.assertAlmostEqual((low - high) / 1e-3, 1000.0, delta=50.0)


class BeamLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.limit = hv_bench.firmware_float("DEFAULT_BEAM_LIMIT_MA") * 1e-3

    def cases(self):
        yield from (("nominal", ht) for ht in SUPPLIES)
        yield from ((variant, max(SUPPLIES)) for variant in VARIANTS if variant != "nominal")

    def at_the_limit(self, variant, ht):
        b = bench(variant)
        return b, b.run(ht=ht, beam=self.limit, cycles=120)

    def test_firmware_reads_the_default_limit_within_a_tenth(self):
        for variant, ht in self.cases():
            b, t = self.at_the_limit(variant, ht)
            reading = (3.3 - t.mean(b.j1["beam"])) / 1000.0
            with self.subTest(variant=variant, ht=ht):
                self.assertGreater(reading, self.limit)
                self.assertLess(reading, 1.1 * self.limit)
                self.assertGreater(t.low(b.j1["beam"]), 0.5)

    def test_board_is_inside_its_ratings_at_the_default_limit(self):
        for variant, ht in self.cases():
            b, t = self.at_the_limit(variant, ht)
            with self.subTest(variant=variant, ht=ht):
                self.assertLess(-t.mean("i(vtbht)"), DERATING * FUSE_A)
                self.assertLess(t.high(b.drain), DERATING * Q12_DRAIN_V)
                self.assertLess(max(closing_volts(t, b.gate, b.drain)), 0.1 * ht)

    def test_reading_without_a_beam_is_a_tenth_of_the_default_limit_or_less(self):
        b = bench()
        for ht in SUPPLIES:
            reading = (3.3 - b.run(ht=ht, cycles=120).mean(b.j1["beam"])) / 1000.0
            with self.subTest(ht=ht):
                self.assertLess(reading, 0.1 * self.limit)


class DetectorTests(unittest.TestCase):
    def test_detector_diodes_are_inside_their_reverse_rating(self):
        b = bench()
        c = b.circuit
        nodes = {ref: (c.pin(ref, 2), c.pin(ref, 3)) for ref in ("D3", "D4")}
        extra = tuple(n for pair in nodes.values() for n in pair)
        worst = {}
        for ht in SUPPLIES:
            t = b.run(ht=ht, extra_vectors=extra)
            for ref, (cathode, anode) in nodes.items():
                worst[ref, ht] = max(t.difference(cathode, anode))
        for key, volts in worst.items():
            with self.subTest(diode=key[0], supply=key[1]):
                self.assertLess(volts, BAT54_REVERSE_V)


    def test_divider_resistors_are_inside_their_ratings(self):
        b = bench()
        c = b.circuit
        parts = hv_bench.netlist().components
        for ref in ("R14", "R16"):
            ends = (c.pin(ref, 1), c.pin(ref, 2))
            t = b.run(ht=max(SUPPLIES), extra_vectors=ends)
            across = t.difference(*ends)
            mean_square = sum(v * v for v in across) / len(across)
            with self.subTest(ref):
                self.assertLess(mean_square ** 0.5, DERATING * R0805_V)
                self.assertLess(mean_square / parse_value(parts[ref].value), DERATING * R0805_W)


class ProtectionTests(unittest.TestCase):
    TRIP_POT = 0.46
    STEP_AT = 2e-3

    def trip(self):
        b = bench()
        return b, b.run(ht=123.0, pot=self.TRIP_POT, ht_step=(self.STEP_AT, 200.0), cycles=130, keep=130)

    def test_threshold_range(self):
        b = bench()
        low = b.run(pot=0.0, cycles=4, keep=2).mean(b.threshold)
        high = b.run(pot=1.0, cycles=4, keep=2).mean(b.threshold)
        self.assertLess(low, 0.05)
        self.assertAlmostEqual(high, 6.0, delta=0.1)
        self.assertLess(high, COMPARATOR_INPUT_MAX_V)

    def test_detector_stays_inside_the_comparator_input_range(self):
        b = bench()
        t = b.run(ht=max(SUPPLIES))
        self.assertGreater(t.low(b.detector), -0.3)
        self.assertLess(t.high(b.detector), COMPARATOR_INPUT_MAX_V)

    def test_detector_level_rises_with_the_supply(self):
        b = bench()
        levels = [b.run(ht=ht).mean(b.detector) for ht in SUPPLIES]
        self.assertEqual(levels, sorted(levels))
        self.assertGreater(levels[-1] / levels[0], 1.8)

    def test_trip_is_reported_to_the_main_board(self):
        b, t = self.trip()
        self.assertGreater(t.low(b.j1["protect"], 0.5e-3, self.STEP_AT), 3.0)
        self.assertLess(t.low(b.j1["protect"], self.STEP_AT), MCU_INPUT_LOW_V)

    def test_trip_level_sits_between_the_two_supplies(self):
        b = bench()
        normal, high = (b.run(ht=ht, cycles=120).mean(b.detector) for ht in (123.0, 200.0))
        self.assertGreater(6.0 * self.TRIP_POT, 1.15 * normal)
        self.assertLess(6.0 * self.TRIP_POT, 0.85 * high)

    def test_trip_holds_the_drive_off(self):
        b, t = self.trip()
        tripped = next(t.time[k] for k in range(len(t.time))
                       if t.time[k] > self.STEP_AT and t.v[b.j1["protect"]][k] < MCU_INPUT_LOW_V)
        self.assertLess(tripped - self.STEP_AT, 1e-3)
        self.assertEqual(len(gate_rises(t, b.gate, after=tripped + 1e-6)), 0)
        self.assertLess(t.at(b.detector, t.time[-1]), 0.5 * 6.0 * self.TRIP_POT)
        self.assertLess(t.at(b.j1["protect"], t.time[-1]), MCU_INPUT_LOW_V)

    def test_protection_stays_clear_at_start_up(self):
        b = bench()
        for tube in (100e-12, 500e-12, 1.5e-9):
            t = b.run(pot=self.TRIP_POT, tube_farads=tube, cycles=60, keep=60)
            with self.subTest(tube=tube):
                self.assertGreater(t.low(b.j1["protect"], 0.5e-3), 3.0)

    def test_power_on_reset_clears_the_latch(self):
        b = bench()
        reset = b.reset
        t = b.run(pwm="low", full_reset=True, period=1e-3, cycles=400, keep=400, step=20e-6, extra_vectors=(reset,))
        released = next(t.time[k] for k in range(len(t.time)) if t.v[reset][k] > SCHMITT_3V3["typical"][0])
        self.assertGreater(released, 50e-3)
        self.assertLess(released, 150e-3)
        longest = next(t.time[k] for k in range(len(t.time)) if t.v[reset][k] > SCHMITT_3V3["high"][0])
        self.assertGreater(firmware_start_delay(), 1.5 * longest)
        self.assertGreater(t.low(b.j1["protect"], 1e-3), 3.0)
        self.assertLess(t.high(b.gate, 1e-3), 0.5)

    def test_detector_follows_the_flyback_pulse(self):
        b = bench()
        normal, raised = b.run(), b.run(values={"C24": "2700pF"})
        pulse = raised.high(b.drain) / normal.high(b.drain)
        self.assertGreater(pulse, 1.25)
        self.assertGreater(raised.mean(b.detector) / normal.mean(b.detector), 1 + 0.5 * (pulse - 1))

    def test_open_retrace_capacitor_trips_the_protection(self):
        b = bench()
        t = b.run(pot=self.TRIP_POT, removed=("C24",))
        self.assertLess(t.low(b.j1["protect"]), MCU_INPUT_LOW_V)


if __name__ == "__main__":
    unittest.main()
