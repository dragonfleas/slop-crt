use crate::eht::{self, DriveState, RETRACE_ALLOWANCE_NS};

pub const LEAD_NS: u32 = 500;
pub const DEAD_NS: u32 = 200;
pub const RAMP_NS: u64 = 500_000_000;
pub const PROBE_NS: u64 = 100_000_000;
pub const GAIN_PER_SECOND: f32 = 20.0;
pub const FALL_ERROR_LIMIT: f32 = 0.01;
pub const PROBE_DIVIDER_FRACTION: f32 = 0.25;
pub const PROBE_TERTIARY_VOLTS: f32 = 0.2;
pub const FAILED_CHARGE_FRACTION: f32 = 0.5;
pub const TARGET_LIMIT_VOLTS: f32 = 3.0;

const NS_PER_SECOND: f32 = 1.0e9;

const _: () = assert!(RAMP_NS <= 1_000_000_000 && PROBE_NS <= 1_000_000_000);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Window {
    pub compare: u32,
    pub counter: u32,
}

#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct Sense {
    pub divider_volts: f32,
    pub tertiary_volts: f32,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Off,
    Probing { clear_ticks: u64 },
    Bypassed,
    Regulating,
    Failed,
    Refused,
}

#[derive(Debug)]
pub struct Regulator {
    mode: Mode,
    charge_ticks: f32,
}

#[must_use]
pub const fn dead_ticks(clock_hz: u32) -> u32 {
    eht::ticks(DEAD_NS as u64, clock_hz) as u32
}

#[must_use]
pub const fn limit_ticks(period_ticks: u32, clock_hz: u32) -> u32 {
    let reserved = eht::ticks(RETRACE_ALLOWANCE_NS as u64 + LEAD_NS as u64, clock_hz);
    (period_ticks as u64).saturating_sub(reserved) as u32
}

#[must_use]
pub const fn window(charge_ticks: u32, on_time_ticks: u32, period_ticks: u32, clock_hz: u32) -> Window {
    if period_ticks == 0 {
        return Window { compare: 0, counter: 0 };
    }
    let period = period_ticks as u64;
    let limit = limit_ticks(period_ticks, clock_hz) as u64;
    let charge = if (charge_ticks as u64) < limit { charge_ticks as u64 } else { limit };
    let end = (on_time_ticks as u64).saturating_sub(eht::ticks(LEAD_NS as u64, clock_hz)) % period;
    Window {
        compare: charge as u32,
        counter: ((period - end + charge) % period) as u32,
    }
}

impl Regulator {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            mode: Mode::Off,
            charge_ticks: 0.0,
        }
    }

    #[must_use]
    pub const fn mode(&self) -> Mode {
        self.mode
    }

    #[must_use = "the charge window has to reach the bridge timer"]
    pub fn update(
        &mut self,
        drive: DriveState,
        target_volts: f32,
        sense: Sense,
        period_ticks: u32,
        clock_hz: u32,
    ) -> Option<u32> {
        let wanted = target_volts.is_finite() && target_volts > 0.0;
        if !wanted || matches!(drive, DriveState::Waiting { .. } | DriveState::Tripped) {
            self.mode = Mode::Off;
            self.charge_ticks = 0.0;
            return None;
        }
        if target_volts > TARGET_LIMIT_VOLTS {
            self.mode = Mode::Refused;
            self.charge_ticks = 0.0;
            return None;
        }
        if matches!(self.mode, Mode::Bypassed | Mode::Failed) {
            return None;
        }
        if self.mode != Mode::Regulating {
            let quiet = sense.divider_volts < PROBE_DIVIDER_FRACTION * target_volts
                && sense.tertiary_volts < PROBE_TERTIARY_VOLTS;
            if !quiet {
                self.mode = Mode::Bypassed;
                return None;
            }
            let clear_ticks = match (self.mode, drive) {
                (Mode::Probing { clear_ticks }, DriveState::Running) => {
                    clear_ticks.saturating_add(u64::from(period_ticks))
                }
                _ => 0,
            };
            if clear_ticks < eht::ticks(PROBE_NS, clock_hz) {
                self.mode = Mode::Probing { clear_ticks };
                return None;
            }
            self.mode = Mode::Regulating;
            self.charge_ticks = 0.0;
        }
        let limit = limit_ticks(period_ticks, clock_hz) as f32;
        let heard = sense.divider_volts >= PROBE_DIVIDER_FRACTION * target_volts;
        if !heard && self.charge_ticks >= FAILED_CHARGE_FRACTION * limit {
            self.mode = Mode::Failed;
            self.charge_ticks = 0.0;
            return None;
        }
        let line_seconds = period_ticks as f32 / clock_hz as f32;
        let error = (target_volts - sense.divider_volts) / target_volts;
        let error = if error.is_finite() { error.clamp(-FALL_ERROR_LIMIT, 1.0) } else { -FALL_ERROR_LIMIT };
        let slew = limit * line_seconds * NS_PER_SECOND / RAMP_NS as f32;
        let step = (GAIN_PER_SECOND * error * limit * line_seconds).clamp(-slew, slew);
        self.charge_ticks = (self.charge_ticks + step).clamp(0.0, limit);
        Some(self.charge_ticks as u32)
    }
}

impl Default for Regulator {
    fn default() -> Self {
        Self::new()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const CLOCK: u32 = 170_000_000;
    const PERIOD: u32 = 10_805;
    const ON_TIME: u32 = 5_678;
    const LINE_SECONDS: f32 = PERIOD as f32 / CLOCK as f32;
    const TARGET: f32 = 2.0;
    const DIVIDER: f32 = 47.0e3 / 300.0e6;
    const QUIET: Sense = Sense { divider_volts: 0.03, tertiary_volts: 0.0 };
    const ADC_FULL_SCALE: f32 = 3.3;
    const TUBES: [(f32, f32, f32); 7] = [
        (3.3, 0.4e6, 2.5e-9),
        (3.3, 1.5e6, 2.5e-9),
        (3.3, 3.0e6, 2.5e-9),
        (2.2, 3.0e6, 4.0e-9),
        (5.0, 0.4e6, 1.0e-9),
        (5.0, 3.0e6, 1.0e-9),
        (2.2, 1.5e6, 4.0e-9),
    ];

    struct Tube {
        volts_per_tick: f32,
        source_ohms: f32,
        farads: f32,
        anode: f32,
    }

    impl Tube {
        fn new((volts_per_tick, source_ohms, farads): (f32, f32, f32)) -> Self {
            Self { volts_per_tick, source_ohms, farads, anode: 0.0 }
        }

        fn line(&mut self, charge_ticks: u32, beam_amps: f32) -> Sense {
            let open = self.volts_per_tick * charge_ticks as f32;
            let load = beam_amps + self.anode / 300.0e6;
            let feed = ((open - self.anode) / self.source_ohms).max(0.0);
            self.anode = (self.anode + (feed - load) * LINE_SECONDS / self.farads).max(0.0);
            Sense { divider_volts: self.anode * DIVIDER, tertiary_volts: 0.0 }
        }
    }

    fn lines(seconds: f32) -> usize {
        (seconds / LINE_SECONDS) as usize
    }

    fn step(regulator: &mut Regulator, drive: DriveState, sense: Sense) -> Option<u32> {
        regulator.update(drive, TARGET, sense, PERIOD, CLOCK)
    }

    fn first_charge(regulator: &mut Regulator) -> u32 {
        for _ in 0..lines(0.11) {
            if let Some(charge) = step(regulator, DriveState::Running, QUIET) {
                return charge;
            }
        }
        panic!("the bridge never turned on");
    }

    fn regulating() -> Regulator {
        let mut regulator = Regulator::new();
        let _ = first_charge(&mut regulator);
        assert_eq!(regulator.mode(), Mode::Regulating);
        regulator
    }

    fn run(regulator: &mut Regulator, tube: &mut Tube, seconds: f32, beam_amps: f32) -> (f32, f32) {
        let mut sense = Sense { divider_volts: tube.anode * DIVIDER, tertiary_volts: 0.0 };
        let (mut low, mut high) = (f32::MAX, f32::MIN);
        for _ in 0..lines(seconds) {
            let charge = step(regulator, DriveState::Running, sense).expect("the bridge stays on");
            sense = tube.line(charge, beam_amps);
            low = low.min(sense.divider_volts / TARGET);
            high = high.max(sense.divider_volts / TARGET);
        }
        (low, high)
    }

    fn active_ticks(window: Window) -> Vec<u32> {
        (0..PERIOD).filter(|tick| (window.counter + tick) % PERIOD < window.compare).collect()
    }

    #[test]
    fn dead_time_is_200_ns_of_timer_ticks() {
        assert_eq!(dead_ticks(CLOCK), 34);
    }

    #[test]
    fn limit_leaves_the_retrace_and_the_lead_free() {
        assert_eq!(limit_ticks(PERIOD, CLOCK), 10_805 - 3_230 - 85);
        assert_eq!(limit_ticks(100, CLOCK), 0);
    }

    #[test]
    fn window_ends_the_lead_before_the_drive_pulse_ends() {
        let ticks = active_ticks(window(1_000, ON_TIME, PERIOD, CLOCK));

        assert_eq!(ticks.len(), 1_000);
        assert_eq!(ticks.first(), Some(&(ON_TIME - 85 - 1_000)));
        assert_eq!(ticks.last(), Some(&(ON_TIME - 85 - 1)));
    }

    #[test]
    fn window_longer_than_the_drive_pulse_starts_in_the_line_before() {
        let ticks = active_ticks(window(7_000, ON_TIME, PERIOD, CLOCK));
        let end = ON_TIME - 85;

        assert_eq!(ticks.len(), 7_000);
        assert!(ticks.iter().all(|&tick| tick < end || tick >= PERIOD - (7_000 - end)));
    }

    #[test]
    fn longest_window_stays_clear_of_the_retrace() {
        let retrace = ON_TIME..ON_TIME + 3_230;

        let ticks = active_ticks(window(u32::MAX, ON_TIME, PERIOD, CLOCK));

        assert_eq!(ticks.len(), 7_490);
        assert!(ticks.iter().all(|tick| !retrace.contains(tick)));
    }

    #[test]
    fn no_charge_keeps_the_high_side_off_for_the_whole_line() {
        assert!(active_ticks(window(0, ON_TIME, PERIOD, CLOCK)).is_empty());
        assert_eq!(window(500, ON_TIME, 0, CLOCK), Window { compare: 0, counter: 0 });
    }

    #[test]
    fn bridge_stays_off_without_a_target() {
        for target in [0.0, -1.0, f32::NAN, f32::INFINITY] {
            let mut regulator = Regulator::new();
            for _ in 0..lines(0.3) {
                assert_eq!(regulator.update(DriveState::Running, target, QUIET, PERIOD, CLOCK), None);
            }
            assert_eq!(regulator.mode(), Mode::Off);
        }
    }

    #[test]
    fn bridge_stays_off_until_the_drive_runs() {
        let mut regulator = Regulator::new();

        for drive in [DriveState::Waiting { clear_ticks: 0 }, DriveState::Tripped] {
            assert_eq!(step(&mut regulator, drive, QUIET), None);
            assert_eq!(regulator.mode(), Mode::Off);
        }
        for _ in 0..lines(1.0) {
            assert_eq!(step(&mut regulator, DriveState::Starting { ramp_ticks: 0 }, QUIET), None);
        }
        assert_eq!(regulator.mode(), Mode::Probing { clear_ticks: 0 });
    }

    #[test]
    fn bridge_turns_on_after_100_ms_of_quiet_running() {
        let mut regulator = Regulator::new();

        for _ in 0..lines(0.09) {
            assert_eq!(step(&mut regulator, DriveState::Running, QUIET), None);
        }
        for _ in 0..lines(0.02) {
            let _ = step(&mut regulator, DriveState::Running, QUIET);
        }

        assert_eq!(regulator.mode(), Mode::Regulating);
    }

    #[test]
    fn closed_jumper_keeps_the_bridge_off() {
        let closed_at_100_v = Sense { divider_volts: 2.08, tertiary_volts: 0.81 };
        let mut regulator = Regulator::new();
        let _ = step(&mut regulator, DriveState::Starting { ramp_ticks: 0 }, QUIET);

        assert_eq!(step(&mut regulator, DriveState::Starting { ramp_ticks: 1 }, closed_at_100_v), None);
        assert_eq!(regulator.mode(), Mode::Bypassed);
        for _ in 0..lines(0.5) {
            assert_eq!(step(&mut regulator, DriveState::Running, QUIET), None);
        }
        assert_eq!(regulator.mode(), Mode::Bypassed);
    }

    #[test]
    fn either_sense_signal_alone_reports_a_closed_jumper() {
        for sense in [
            Sense { divider_volts: 0.0, tertiary_volts: 0.81 },
            Sense { divider_volts: 2.08, tertiary_volts: 0.0 },
            Sense { divider_volts: f32::NAN, tertiary_volts: 0.0 },
            Sense { divider_volts: 0.0, tertiary_volts: f32::NAN },
        ] {
            let mut regulator = Regulator::new();

            assert_eq!(step(&mut regulator, DriveState::Running, sense), None);

            assert_eq!(regulator.mode(), Mode::Bypassed);
        }
    }

    #[test]
    fn restart_of_the_drive_probes_again() {
        let mut regulator = Regulator::new();
        let _ = step(&mut regulator, DriveState::Running, Sense { divider_volts: 2.08, tertiary_volts: 0.81 });
        assert_eq!(regulator.mode(), Mode::Bypassed);

        let _ = step(&mut regulator, DriveState::Waiting { clear_ticks: 0 }, QUIET);
        for _ in 0..lines(0.11) {
            let _ = step(&mut regulator, DriveState::Running, QUIET);
        }

        assert_eq!(regulator.mode(), Mode::Regulating);
    }

    #[test]
    fn charge_starts_at_zero_and_takes_the_ramp_time_to_reach_the_limit() {
        let mut regulator = Regulator::new();
        let limit = limit_ticks(PERIOD, CLOCK);
        let far_below = Sense { divider_volts: 0.6, tertiary_volts: 0.0 };

        assert!(first_charge(&mut regulator) <= 1);
        for _ in 0..lines(0.24) {
            let _ = step(&mut regulator, DriveState::Running, far_below);
        }
        let midway = step(&mut regulator, DriveState::Running, far_below).expect("on");
        for _ in 0..lines(0.3) {
            let _ = step(&mut regulator, DriveState::Running, far_below);
        }

        assert!(midway > limit * 45 / 100 && midway < limit / 2, "{midway}");
        assert_eq!(step(&mut regulator, DriveState::Running, far_below), Some(limit));
    }

    #[test]
    fn start_reaches_the_target_without_overshoot() {
        for tube in TUBES {
            let mut regulator = regulating();
            let mut tube = Tube::new(tube);

            let (_, highest) = run(&mut regulator, &mut tube, 1.5, 0.0);
            let (low, high) = run(&mut regulator, &mut tube, 0.2, 0.0);

            assert!(highest < 1.005, "{highest}");
            assert!(low > 0.998 && high < 1.002, "{low} {high}");
        }
    }

    #[test]
    fn beam_load_is_corrected_inside_300_ms() {
        for tube in TUBES {
            let droop = tube.1 * 1.0e-3 * DIVIDER / TARGET;
            let mut regulator = regulating();
            let mut tube = Tube::new(tube);
            let _ = run(&mut regulator, &mut tube, 1.7, 0.0);

            let (dip, _) = run(&mut regulator, &mut tube, 0.3, 1.0e-3);
            let (low, high) = run(&mut regulator, &mut tube, 0.2, 1.0e-3);

            assert!(dip > 1.0 - droop, "{dip} {droop}");
            assert!(low > 0.998 && high < 1.002, "{low} {high}");
        }
    }

    #[test]
    fn dark_scene_after_a_bright_one_does_not_wind_the_charge_down() {
        for tube in TUBES {
            let mut regulator = regulating();
            let mut tube = Tube::new(tube);
            let _ = run(&mut regulator, &mut tube, 1.7, 0.0);
            let (first_dip, _) = run(&mut regulator, &mut tube, 0.5, 1.0e-3);

            let (dark_low, _) = run(&mut regulator, &mut tube, 1.0, 0.0);
            let (second_dip, _) = run(&mut regulator, &mut tube, 0.5, 1.0e-3);

            assert!(dark_low > 0.998, "{dark_low}");
            assert!(second_dip > first_dip - 0.005, "{second_dip} {first_dip}");
        }
    }

    #[test]
    fn target_out_of_reach_holds_the_longest_window() {
        let mut regulator = regulating();
        let mut tube = Tube::new((1.0, 0.4e6, 2.5e-9));

        let (_, high) = run(&mut regulator, &mut tube, 1.5, 0.0);

        assert!(high < 0.6);
        assert_eq!(step(&mut regulator, DriveState::Running, Sense { divider_volts: high * TARGET, tertiary_volts: 0.0 }),
            Some(limit_ticks(PERIOD, CLOCK)));
        assert_eq!(regulator.mode(), Mode::Regulating);
    }

    #[test]
    fn target_above_the_measurable_range_keeps_the_bridge_off() {
        for target in [TARGET_LIMIT_VOLTS * 1.01, ADC_FULL_SCALE, 3.9, 100.0] {
            let mut regulator = Regulator::new();
            for _ in 0..lines(1.0) {
                assert_eq!(regulator.update(DriveState::Running, target, QUIET, PERIOD, CLOCK), None);
            }
            assert_eq!(regulator.mode(), Mode::Refused);
        }
    }

    #[test]
    fn target_at_the_top_of_the_measurable_range_regulates() {
        let mut regulator = Regulator::new();
        let mut charge = None;

        for _ in 0..lines(0.11) {
            charge = regulator.update(DriveState::Running, TARGET_LIMIT_VOLTS, QUIET, PERIOD, CLOCK);
        }

        assert!(charge.is_some());
        assert_eq!(regulator.mode(), Mode::Regulating);
    }

    #[test]
    fn target_raised_above_the_measurable_range_turns_the_bridge_off() {
        let mut regulator = regulating();
        let mut tube = Tube::new(TUBES[0]);
        let _ = run(&mut regulator, &mut tube, 1.0, 0.0);
        let sense = Sense { divider_volts: TARGET, tertiary_volts: 0.0 };

        assert_eq!(regulator.update(DriveState::Running, ADC_FULL_SCALE, sense, PERIOD, CLOCK), None);

        assert_eq!(regulator.mode(), Mode::Refused);
    }

    #[test]
    fn target_lowered_into_the_measurable_range_probes_and_starts_at_zero() {
        let mut regulator = Regulator::new();
        for _ in 0..lines(0.5) {
            assert_eq!(regulator.update(DriveState::Running, ADC_FULL_SCALE, QUIET, PERIOD, CLOCK), None);
        }

        assert_eq!(step(&mut regulator, DriveState::Running, QUIET), None);
        assert_eq!(regulator.mode(), Mode::Probing { clear_ticks: 0 });
        assert!(first_charge(&mut regulator) <= 1);
    }

    #[test]
    fn reading_at_the_top_of_the_adc_range_shortens_the_window() {
        let mut regulator = regulating();
        let mut tube = Tube::new(TUBES[0]);
        let _ = run(&mut regulator, &mut tube, 1.0, 0.0);
        let clipped = Sense { divider_volts: ADC_FULL_SCALE, tertiary_volts: 0.0 };
        let at_the_limit = |regulator: &mut Regulator| {
            regulator.update(DriveState::Running, TARGET_LIMIT_VOLTS, clipped, PERIOD, CLOCK).expect("the bridge stays on")
        };
        let before = at_the_limit(&mut regulator);

        let mut after = before;
        for _ in 0..lines(0.5) {
            after = at_the_limit(&mut regulator);
        }

        assert!(after < before, "{after} {before}");
    }

    #[test]
    fn missing_feedback_stops_the_bridge_at_half_the_longest_window() {
        let mut regulator = regulating();
        let limit = limit_ticks(PERIOD, CLOCK);
        let mut longest = 0;

        for _ in 0..lines(1.0) {
            match step(&mut regulator, DriveState::Running, QUIET) {
                Some(charge) => longest = longest.max(charge),
                None => break,
            }
        }

        assert_eq!(regulator.mode(), Mode::Failed);
        assert!(longest <= limit / 2 && longest > limit * 49 / 100, "{longest}");
        for _ in 0..lines(0.2) {
            assert_eq!(step(&mut regulator, DriveState::Running, QUIET), None);
        }
    }

    #[test]
    fn trip_turns_the_bridge_off_and_the_next_start_begins_at_zero() {
        let mut regulator = regulating();
        let mut tube = Tube::new(TUBES[0]);
        let _ = run(&mut regulator, &mut tube, 1.0, 0.0);

        assert_eq!(step(&mut regulator, DriveState::Tripped, QUIET), None);
        assert_eq!(regulator.mode(), Mode::Off);

        assert!(first_charge(&mut regulator) <= 1);
    }
}
