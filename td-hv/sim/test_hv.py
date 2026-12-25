"""Simulation checks of td-hv, built from the KiCad schematic.

    python -m unittest discover -s td-hv/sim -v

A test marked as an expected failure describes a fault of the board as drawn. It reports an
unexpected success once the schematic fixes the fault.
"""
import os
import re
import unittest

import hv_bench
from flyback import coupling
from hv_bench import Bench, EARLIER_FIRMWARE_ON_TIME, FIRMWARE_ON_TIME, LINE, firmware_on_time
from hv_circuit import rating
from hv_parts import (BAT54_REVERSE_V, MCU_PIN_MAX_V, MCU_PIN_MIN_V, Q12_DRAIN_V, Q12_PEAK_A)

# The B+ modules on td-deflect supply 100 V to 200 V. The K7000 runs this flyback from 123 V.
SUPPLIES = (100.0, 123.0, 200.0)
# The flyback values that the schematic note does not give, varied across a plausible range.
VARIANTS = {
    "nominal": {},
    "loose primary": {"primary_leakage": 0.10},
    "winding capacitance": {"hv_capacitance": 1.5e-9},
}
DERATING = 0.8                 # share of a voltage or current rating the design may use
MCU_INPUT_LOW_V = 0.3 * 3.3
DRIVER_INPUT_HIGH_V, DRIVER_INPUT_LOW_V = 2.4, 0.8      # MCP1416
COMPARATOR_INPUT_MAX_V = 12.0 - 2.0                     # LM2903 on 12 V
FUSE_A = 0.4
K7000_SUPPLY_V = 123.0

_benches = {}


def bench(variant="nominal"):
    if variant not in _benches:
        _benches[variant] = Bench(**VARIANTS[variant])
    return _benches[variant]


def gate_rises(trace, node, after=0.0):
    t, g = trace.time, trace.v[node]
    return [k for k in range(1, len(t)) if g[k - 1] < 6.0 <= g[k] and t[k] > after]


class FlybackTests(unittest.TestCase):
    """What the inductances noted on the flyback sheet say about the windings."""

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
        # The K7000 rectifies pin 4 for +24 V and pin 5 for +12 V. The turns ratios give those
        # voltages while the supply is across the primary, which places both taps positive
        # during the on-time. A tap that rectified the flyback pulse would give several times more.
        self.assertTrue(24.0 < self.flyback.ratio[4] * K7000_SUPPLY_V < 28.0)
        self.assertTrue(12.0 < self.flyback.ratio[5] * K7000_SUPPLY_V < 15.5)

    def test_symbol_has_a_pin_for_every_pad(self):
        footprint = os.path.join(os.path.dirname(hv_bench.SCHEMATIC), "td-hv.pretty", "053X0528-001.kicad_mod")
        with open(footprint, encoding="utf-8") as f:
            pads = set(re.findall(r'\(pad "?(\d+)"? thru_hole', f.read()))
        self.assertEqual(pads, set(hv_bench.netlist().components["L1"].pins))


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
    """The output stage with JP1 closed and the on-time the firmware uses."""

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
            for k in gate_rises(t, b.gate, after=t.start):
                self.assertLess(t.v[b.drain][k - 3], 10.0)

    def test_switch_turns_on_near_zero_volts_at_higher_line_rates(self):
        # The on-time follows the line period. The earlier fixed on-time turned the switch on
        # at the top of the pulse at 24 kHz and was longer than the line at 31.5 kHz.
        b = bench()
        for rate in (24000.0, 31500.0):
            t = b.run(period=1 / rate, cycles=70)
            with self.subTest(rate=rate):
                for k in gate_rises(t, b.gate, after=t.start):
                    self.assertLess(t.v[b.drain][k - 3], 0.1 * 123.0)
        self.assertGreater(EARLIER_FIRMWARE_ON_TIME, 1 / 31500.0)
        early = b.run(period=1 / 24000.0, on_time=EARLIER_FIRMWARE_ON_TIME, cycles=70)
        self.assertGreater(max(early.v[b.drain][k - 3] for k in gate_rises(early, b.gate, after=early.start)), 123.0)

    def test_pulse_ends_before_the_next_on_time(self):
        for b, ht in self.cases():
            t = b.run(ht=ht)
            width = t.width_above(b.drain, 0.05 * t.high(b.drain)) / 3
            self.assertLess(width, 0.8 * (LINE - FIRMWARE_ON_TIME))

    def test_switch_current_is_inside_its_rating(self):
        for b, ht in self.cases():
            t = b.run(ht=ht)
            # skip the gate charge spike at each edge of the drive
            amps = t.high(b.j1["current"], t.start + 5e-6, t.start + 30e-6) / 0.01
            self.assertLess(amps, DERATING * Q12_PEAK_A)

    def test_gate_drive_levels(self):
        b = bench()
        driver_in = b.circuit.pin("U13", 3)
        t = b.run(extra_vectors=(driver_in,))
        self.assertGreater(t.high(driver_in), DRIVER_INPUT_HIGH_V)
        self.assertLess(t.low(driver_in), DRIVER_INPUT_LOW_V)
        self.assertGreater(t.high(b.gate), 11.5)      # the transistor is specified at a 12 V gate
        self.assertLess(t.low(b.gate), 0.5)

    def test_pulse_follows_the_supply(self):
        # Characterization: the peak is a fixed multiple of the supply voltage.
        for variant in VARIANTS:
            b = bench(variant)
            ratios = [b.run(ht=ht).high(b.drain) / ht for ht in SUPPLIES]
            with self.subTest(variant):
                self.assertLess(max(ratios) / min(ratios), 1.03)
                self.assertTrue(4.0 < min(ratios) and max(ratios) < 6.5)

    def test_on_time_does_not_set_the_pulse(self):
        # Characterization: past the point where the switch turns on at zero volts, a longer
        # on-time leaves the pulse unchanged. The firmware cannot regulate with it.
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
        # Characterization: the firmware leaves HV_HI and HV_LO low. With JP1 open the primary
        # then has no supply, and the board makes no high voltage.
        b = bench()
        self.assertLess(b.run(jumper_closed=False, cycles=30).high(b.anode), 1000.0)

    def test_supply_current_is_inside_the_fuse_rating(self):
        for variant in VARIANTS:
            b = bench(variant)
            with self.subTest(variant):
                amps = -b.run(beam=0.5e-3, cycles=80).mean("i(vtbht)")
                self.assertLess(amps, DERATING * FUSE_A)

    @unittest.expectedFailure
    def test_board_ends_a_stuck_drive_signal(self):
        # EHT_PWM held high keeps the switch on. The primary current then rises until the fuse
        # opens. Nothing on the board ends the on-time.
        b = bench()
        t = b.run(pwm="high", cycles=30, keep=30)
        self.assertLess(t.at(b.gate, 1.5e-3), 0.5)


class SenseTests(unittest.TestCase):
    """The signals td-hv sends to the microcontroller on the main board."""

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

    def test_winding_signal_follows_the_supply(self):
        # Characterization: the rectified pin 4 voltage is the on-time voltage of the tap.
        b = bench()
        low, high = (b.run(ht=ht).mean(b.j1["tertiary"]) for ht in (100.0, 200.0))
        self.assertAlmostEqual(high / low, 2.0, delta=0.1)

    @unittest.expectedFailure
    def test_beam_current_signal_is_inside_the_pin_limits(self):
        # The beam current returns from ground through R8 into pin 8, so BEAM_CURRENT sits
        # below ground by 1 V per mA. The K7000 returns pin 8 to +12 V for this reason.
        b = bench()
        t = b.run(beam=0.5e-3, cycles=80)
        self.assertGreater(t.low(b.j1["beam"]), MCU_PIN_MIN_V)
        self.assertLess(t.high(b.j1["beam"]), MCU_PIN_MAX_V)


class DetectorTests(unittest.TestCase):
    @unittest.expectedFailure
    def test_detector_diodes_are_inside_their_reverse_rating(self):
        # Each tap swings to several times its on-time voltage during the flyback pulse. One of
        # the two polarities reverse biases the diode whichever way the winding is phased.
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


class ProtectionTests(unittest.TestCase):
    """The comparator that blocks the drive. RV1 sets its threshold to 6 V times the pot position."""

    TRIP_POT = 0.2           # 1.2 V: above the detector level at 123 V, below the level at 200 V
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

    @unittest.expectedFailure
    def test_trip_holds_the_drive_off(self):
        # The comparator has no latch and no hysteresis. It releases the drive as soon as the
        # detector capacitor discharges, in the middle of a flyback pulse.
        b, t = self.trip()
        tripped = next(t.time[k] for k in range(len(t.time))
                       if t.time[k] > self.STEP_AT and t.v[b.j1["protect"]][k] < MCU_INPUT_LOW_V)
        self.assertEqual(len(gate_rises(t, b.gate, after=tripped + 100e-6)), 0)

    @unittest.expectedFailure
    def test_detector_follows_the_flyback_pulse(self):
        # A smaller retrace capacitor raises the pulse, and with it the high voltage, at the
        # same supply voltage. The detector on pin 5 rectifies the on-time voltage and misses it.
        b = bench()
        normal, raised = b.run(), b.run(values={"C24": "2700pF"})
        pulse = raised.high(b.drain) / normal.high(b.drain)
        self.assertGreater(pulse, 1.25)
        self.assertGreater(raised.mean(b.detector) / normal.mean(b.detector), 1 + 0.5 * (pulse - 1))

    @unittest.expectedFailure
    def test_open_retrace_capacitor_trips_the_protection(self):
        b = bench()
        t = b.run(pot=self.TRIP_POT, removed=("C24",))
        self.assertLess(t.low(b.j1["protect"]), MCU_INPUT_LOW_V)


if __name__ == "__main__":
    unittest.main()
