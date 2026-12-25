"""Simulation checks of td-hv, built from the KiCad schematic.

    python -m unittest discover -s td-hv/sim -v
"""
import os
import re
import unittest

import hv_bench
from flyback import coupling
from hv_bench import (Bench, EARLIER_FIRMWARE_ON_TIME, FIRMWARE_ON_TIME, LINE, firmware_constant, firmware_on_time,
                      firmware_start, firmware_start_delay)
from hv_circuit import parse_value, rating
from hv_parts import (BAT54_REVERSE_V, MCU_PIN_MAX_V, MCU_PIN_MIN_V, Q12_DRAIN_V, Q12_PEAK_A, SCHMITT_3V3)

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
R0805_W, R0805_V = 0.125, 150.0                        # thick film 0805: power and working voltage
SENSE_OHMS = 0.01                                       # R36

_benches = {}


def bench(variant="nominal"):
    if variant not in _benches:
        _benches[variant] = Bench(**VARIANTS[variant])
    return _benches[variant]


def gate_rises(trace, node, after=0.0):
    t, g = trace.time, trace.v[node]
    return [k for k in range(1, len(t)) if g[k - 1] < 6.0 <= g[k] and t[k] > after]


def gate_falls(trace, node, after=0.0):
    t, g = trace.time, trace.v[node]
    return [k for k in range(1, len(t)) if g[k - 1] >= 6.0 > g[k] and t[k] > after]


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

    def test_board_ends_a_stuck_drive_signal(self):
        # C10 passes the edges of EHT_PWM only. R33 discharges it, and the gate input falls
        # below its threshold. Revision 2.1 kept the switch on until the fuse opened.
        b = bench()
        t = b.run(pwm="high", cycles=30, keep=30)
        self.assertLess(t.at(b.gate, 1.5e-3), 0.5)

    def test_stuck_drive_signal_costs_one_long_pulse(self):
        # EHT_PWM sticks high in the middle of normal operation, at the highest supply. The
        # length of the last on-time depends on the input threshold of U1, which varies widely.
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
        # The limit never cuts an on-time the firmware asks for at a supported line rate. The
        # margin covers the tolerance of C10 and R33.
        self.assertGreater(min(lengths.values()), 1.1 * firmware_on_time(1 / 15500.0))


    def test_stuck_drive_pulse_stays_below_the_drain_rating_at_the_k7000_supply(self):
        # The long on-time stores more energy than a normal line, and the flyback pulse that
        # follows is higher. The datasheet of Q12 gives no avalanche rating. Above about 140 V of
        # supply, a gate with low thresholds lets this pulse reach the drain rating.
        b = bench()
        stick_at = 40 * LINE + 5e-6
        for thresholds in SCHMITT_3V3:
            t = b.run(ht=K7000_SUPPLY_V, cycles=60, keep=22, stick_at=stick_at, schmitt=thresholds)
            with self.subTest(thresholds=thresholds):
                self.assertLess(t.high(b.drain, stick_at), 0.9 * Q12_DRAIN_V)


class StartTests(unittest.TestCase):
    """The start sequence of the firmware: the on-time rises from zero over the ramp time.

    The tube charges through the flyback, and a larger tube takes longer. A run of the whole
    ramp with a large tube is too long to simulate, so these tests scale it: a 100 pF tube and a
    ramp shortened in proportion stand for a 2.5 nF tube and the ramp of the firmware."""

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
        # The reason for the ramp. The firmware once started the drive at the full on-time.
        b = bench()
        t = b.run(ht=max(SUPPLIES), tube_farads=self.MODEL_TUBE, cycles=60, keep=60)
        settled = b.run(ht=max(SUPPLIES), tube_farads=self.MODEL_TUBE).high(b.drain)
        self.assertGreater(t.high(b.drain, 0.0), 1.1 * settled)
        self.assertGreater(t.high(b.drain, 0.0), DERATING * Q12_DRAIN_V)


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

    def test_winding_signal_follows_the_flyback_pulse(self):
        # EHT_TERTIARY_WINDING is the rectified peak of pin 6, which carries the flyback pulse.
        b = bench()
        low, high = (b.run(ht=ht, cycles=120) for ht in (100.0, 200.0))
        signal = high.mean(b.j1["tertiary"]) / low.mean(b.j1["tertiary"])
        pulse = (high.high(b.drain) - 200.0) / (low.high(b.drain) - 100.0)
        self.assertAlmostEqual(signal / pulse, 1.0, delta=0.1)

    def test_beam_current_signal_is_inside_the_pin_limits(self):
        # The beam current flows from +3.3 V through R8 into pin 8, so BEAM_CURRENT falls from
        # 3.3 V by 1 V per mA. Revision 2.1 returned pin 8 to ground, which put the signal below it.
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


class DetectorTests(unittest.TestCase):
    """The two rectifiers on pin 6 of the flyback, each behind a resistor divider."""

    def test_detector_diodes_are_inside_their_reverse_rating(self):
        # The tap swings both ways, by 142 V at the highest supply. The dividers R14, R19 and
        # R16, R17 bring that down ahead of each diode. Revision 2.1 put the tap on the diodes.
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
    """The comparator and the latch that block the drive.

    RV1 sets the threshold to 6 V times the pot position. A trip sets a latch, which holds the
    drive off and HV_PROTECT low until the power is removed."""

    TRIP_POT = 0.46          # 2.76 V: 1.2 times the detector level at 123 V, below the level at 200 V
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
        # The detector capacitor discharges once the drive stops. The latch keeps the drive off
        # all the same. Revision 2.1 had no latch and drove the switch again in mid pulse.
        b, t = self.trip()
        tripped = next(t.time[k] for k in range(len(t.time))
                       if t.time[k] > self.STEP_AT and t.v[b.j1["protect"]][k] < MCU_INPUT_LOW_V)
        self.assertLess(tripped - self.STEP_AT, 1e-3)
        self.assertEqual(len(gate_rises(t, b.gate, after=tripped + 1e-6)), 0)
        self.assertLess(t.at(b.detector, t.time[-1]), 0.5 * 6.0 * self.TRIP_POT)
        self.assertLess(t.at(b.j1["protect"], t.time[-1]), MCU_INPUT_LOW_V)

    def test_protection_stays_clear_at_start_up(self):
        # The pulse overshoots while the tube capacitance charges.
        b = bench()
        for tube in (100e-12, 500e-12, 1.5e-9):
            t = b.run(pot=self.TRIP_POT, tube_farads=tube, cycles=60, keep=60)
            with self.subTest(tube=tube):
                self.assertGreater(t.low(b.j1["protect"], 0.5e-3), 3.0)

    def test_power_on_reset_clears_the_latch(self):
        # With the reset capacitor at its real value. The drive signal is idle.
        b = bench()
        reset = b.reset
        t = b.run(pwm="low", full_reset=True, period=1e-3, cycles=400, keep=400, step=20e-6, extra_vectors=(reset,))
        released = next(t.time[k] for k in range(len(t.time)) if t.v[reset][k] > SCHMITT_3V3["typical"][0])
        self.assertGreater(released, 50e-3)
        self.assertLess(released, 150e-3)
        # The latch cannot block the drive during its reset. The firmware keeps the switch off
        # for longer than the reset of a gate with the highest thresholds.
        longest = next(t.time[k] for k in range(len(t.time)) if t.v[reset][k] > SCHMITT_3V3["high"][0])
        self.assertGreater(firmware_start_delay(), 1.5 * longest)
        self.assertGreater(t.low(b.j1["protect"], 1e-3), 3.0)
        self.assertLess(t.high(b.gate, 1e-3), 0.5)

    def test_detector_follows_the_flyback_pulse(self):
        # A smaller retrace capacitor raises the pulse, and with it the high voltage, at the
        # same supply voltage. Revision 2.1 rectified the on-time voltage of pin 5 and missed it.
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
