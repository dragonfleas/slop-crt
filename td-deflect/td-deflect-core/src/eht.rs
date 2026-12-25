//! Drive timing for the flyback switch on the td-hv high-voltage board.
//!
//! The switch conducts for the on-time, then opens, and the flyback primary
//! rings with the retrace capacitor for one pulse. After the pulse the body
//! diode of the switch carries the returning current. The switch has to close
//! while that diode conducts, which is the first half of the time left in the
//! line after the pulse. Closing later finds voltage on the retrace capacitor
//! and discharges it through the switch.
//!
//! The firmware once used a fixed on-time of half the longest line period,
//! 32.3 us. That suits 15.7 kHz. At 24 kHz it closes the switch at the top of
//! the pulse, and above 31 kHz it is longer than the line, which holds the
//! switch closed for good. The on-time here follows the line period.
//!
//! [`Drive`] decides line by line whether the switch runs. It waits for td-hv
//! to report no trip, raises the on-time gradually, and stops for good when
//! td-hv reports a trip.
//!
//! The constants come from the simulation in `td-hv/sim`, which runs on
//! winding inductances noted on the td-hv schematic. No flyback has been
//! measured on a bench.

/// Timer output mode that drives the switch: PWM mode 1, high while the
/// counter is below the compare value.
pub const OUTPUT_MODE_DRIVE: u8 = 0b110;

/// Timer output mode that holds the drive signal low: forced inactive level.
pub const OUTPUT_MODE_OFF: u8 = 0b100;

/// Time set aside for the flyback pulse, in nanoseconds.
///
/// The simulated pulse lasts 16 us to 19 us with the 4700 pF retrace
/// capacitor, and up to 22 us with added winding capacitance.
pub const RETRACE_ALLOWANCE_NS: u32 = 19_000;

/// Share of the line left after the pulse that the on-time takes, as a
/// fraction `ON_TIME_NUMERATOR / ON_TIME_DENOMINATOR`.
///
/// The switch is on for the last three quarters of that time, so it closes one
/// quarter of the way in, the middle of the span in which the body diode
/// conducts.
const ON_TIME_NUMERATOR: u64 = 3;
const ON_TIME_DENOMINATOR: u64 = 4;

const NS_PER_SECOND: u64 = 1_000_000_000;

/// Time `HV_PROTECT` has to stay clear before the drive starts, in
/// nanoseconds.
///
/// The trip latch on td-hv cannot block the drive during its own power-on
/// reset, which lasts 42 ms to 126 ms in simulation, and it reports no trip
/// for that time. The delay keeps the switch off until the latch works.
pub const START_DELAY_NS: u64 = 250_000_000;

/// Time over which the on-time rises from zero to its full value, in
/// nanoseconds.
///
/// A drive that starts at the full on-time charges the tube as fast as the
/// supply allows, and the flyback pulse overshoots when the tube is full. In
/// simulation that overshoot is 16 % to 21 % of the settled pulse. A slow rise
/// lets the tube follow, and this one leaves 2 % with a 2.5 nF tube.
pub const START_RAMP_NS: u64 = 500_000_000;

/// Lines in a row on which td-hv has to report a trip before the drive stops.
///
/// A single reading can come from noise on the cable, such as a tube arc.
/// td-hv blocks the drive by itself on a real trip, so the wait costs nothing.
pub const TRIP_LINES: u32 = 4;

/// What the flyback drive is doing.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DriveState {
    /// Off until td-hv has reported no trip for [`START_DELAY_NS`].
    Waiting {
        /// Timer ticks for which td-hv has reported no trip so far.
        clear_ticks: u64,
    },
    /// On, with the on-time rising over [`START_RAMP_NS`].
    Starting {
        /// Timer ticks since the start of the rise.
        ramp_ticks: u64,
    },
    /// On, with the full on-time.
    Running,
    /// Off until the microcontroller resets, after td-hv reported a trip.
    Tripped,
}

/// Start sequence and trip handling of the flyback drive.
///
/// The firmware calls [`Drive::update`] once per line and writes the result
/// to the compare register of the drive timer.
#[derive(Debug)]
pub struct Drive {
    state: DriveState,
    trip_lines: u32,
}

impl Drive {
    /// Creates a drive that is off and waits for td-hv.
    pub const fn new() -> Self {
        Self {
            state: DriveState::Waiting { clear_ticks: 0 },
            trip_lines: 0,
        }
    }

    /// Returns what the drive is doing.
    #[must_use]
    pub const fn state(&self) -> DriveState {
        self.state
    }

    /// Returns whether the drive stopped because td-hv reported a trip.
    #[must_use]
    pub const fn is_tripped(&self) -> bool {
        matches!(self.state, DriveState::Tripped)
    }

    /// Advances the drive by one line and returns the on-time for the next
    /// line, in timer ticks. Zero keeps the switch off.
    ///
    /// `protect_clear` is the level of `HV_PROTECT`, which is high while td-hv
    /// reports no trip. `period_ticks` is the line period and `clock_hz` the
    /// timer clock.
    #[must_use = "the on-time has to reach the drive timer"]
    pub fn update(&mut self, protect_clear: bool, period_ticks: u32, clock_hz: u32) -> u32 {
        let period = u64::from(period_ticks);
        let ramp_ticks = match self.state {
            DriveState::Tripped => return 0,
            DriveState::Waiting { clear_ticks } => {
                let clear_ticks = if protect_clear {
                    clear_ticks.saturating_add(period)
                } else {
                    0
                };
                self.state = if clear_ticks >= ticks(START_DELAY_NS, clock_hz) {
                    self.trip_lines = 0;
                    DriveState::Starting { ramp_ticks: 0 }
                } else {
                    DriveState::Waiting { clear_ticks }
                };
                return 0;
            }
            DriveState::Starting { ramp_ticks } => Some(ramp_ticks),
            DriveState::Running => None,
        };
        if self.trip_confirmed(protect_clear) {
            self.state = DriveState::Tripped;
            return 0;
        }
        let full = on_time_ticks(period_ticks, clock_hz);
        let Some(ramp_ticks) = ramp_ticks else {
            return full;
        };
        let ramp_ticks = ramp_ticks.saturating_add(period);
        let ramp_end = ticks(START_RAMP_NS, clock_hz);
        if ramp_ticks >= ramp_end {
            self.state = DriveState::Running;
            return full;
        }
        self.state = DriveState::Starting { ramp_ticks };
        // `ramp_ticks` is below `ramp_end`, so the result is below `full` and
        // fits in a `u32`.
        (u128::from(full) * u128::from(ramp_ticks) / u128::from(ramp_end)) as u32
    }

    /// Counts lines with a trip reported and returns whether enough came in a
    /// row.
    fn trip_confirmed(&mut self, protect_clear: bool) -> bool {
        self.trip_lines = if protect_clear {
            0
        } else {
            self.trip_lines.saturating_add(1)
        };
        self.trip_lines >= TRIP_LINES
    }
}

impl Default for Drive {
    fn default() -> Self {
        Self::new()
    }
}

// `ticks` relies on both times being a second at most.
const _: () = assert!(START_DELAY_NS <= NS_PER_SECOND && START_RAMP_NS <= NS_PER_SECOND);

/// Converts a time of up to one second, in nanoseconds, to timer ticks.
const fn ticks(nanoseconds: u64, clock_hz: u32) -> u64 {
    // The result is `clock_hz` at most, so it fits in a `u64`.
    (nanoseconds as u128 * clock_hz as u128 / NS_PER_SECOND as u128) as u64
}

/// Returns the on-time of the flyback switch for one line, in timer ticks.
///
/// `period_ticks` is the line period and `clock_hz` the timer clock. The
/// result is zero when the line is too short to hold a flyback pulse, which
/// keeps the switch off.
pub const fn on_time_ticks(period_ticks: u32, clock_hz: u32) -> u32 {
    let retrace_ticks = clock_hz as u64 * RETRACE_ALLOWANCE_NS as u64 / NS_PER_SECOND;
    let after_pulse = (period_ticks as u64).saturating_sub(retrace_ticks);
    // The result is below `period_ticks`, so it fits in a `u32`.
    (after_pulse * ON_TIME_NUMERATOR / ON_TIME_DENOMINATOR) as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    const CLOCK_HZ: u32 = 170_000_000;

    fn period_ticks(line_hz: u32) -> u32 {
        CLOCK_HZ / line_hz
    }

    fn on_time_us(line_hz: u32) -> f64 {
        f64::from(on_time_ticks(period_ticks(line_hz), CLOCK_HZ)) * 1e6 / f64::from(CLOCK_HZ)
    }

    /// On-times, in microseconds, at which the simulated switch closes at
    /// zero volts for each line rate (`td-hv/sim/README.md`).
    const ZERO_VOLT_WINDOWS: [(u32, f64, f64); 3] = [
        (15_734, 25.0, 40.0),
        (24_000, 14.0, 18.0),
        (31_500, 9.0, 11.0),
    ];

    #[test]
    fn on_time_falls_in_the_simulated_zero_volt_window_at_each_line_rate() {
        for (line_hz, shortest, longest) in ZERO_VOLT_WINDOWS {
            let on_time = on_time_us(line_hz);

            assert!(
                (shortest..=longest).contains(&on_time),
                "{on_time:.1} us at {line_hz} Hz is outside {shortest} us to {longest} us"
            );
        }
    }

    #[test]
    fn on_time_stays_within_two_microseconds_of_the_former_fixed_value_at_supported_rates() {
        let former_us = 32.3;

        for line_hz in [15_500, 15_734, 16_000] {
            let change = (on_time_us(line_hz) - former_us).abs();

            assert!(change < 2.0, "{change:.1} us change at {line_hz} Hz");
        }
    }

    #[test]
    fn on_time_and_retrace_allowance_fit_in_the_line_at_every_rate() {
        let retrace_ticks = (u64::from(CLOCK_HZ) * u64::from(RETRACE_ALLOWANCE_NS)
            / NS_PER_SECOND) as u32;

        for line_hz in (10_000..=120_000).step_by(250) {
            let period = period_ticks(line_hz);
            let on_time = on_time_ticks(period, CLOCK_HZ);

            assert!(
                on_time == 0 || on_time + retrace_ticks < period,
                "no room for the pulse at {line_hz} Hz"
            );
        }
    }

    #[test]
    fn a_line_shorter_than_the_flyback_pulse_keeps_the_switch_off() {
        let fifteen_microseconds = CLOCK_HZ / 1_000_000 * 15;

        assert_eq!(on_time_ticks(fifteen_microseconds, CLOCK_HZ), 0);
        assert_eq!(on_time_ticks(0, CLOCK_HZ), 0);
    }

    #[test]
    fn a_shorter_line_never_gets_a_longer_on_time() {
        let mut previous = u32::MAX;

        for line_hz in (10_000..=120_000).step_by(250) {
            let on_time = on_time_ticks(period_ticks(line_hz), CLOCK_HZ);

            assert!(on_time <= previous, "on-time rose at {line_hz} Hz");
            previous = on_time;
        }
    }

    #[test]
    fn the_largest_inputs_do_not_overflow() {
        assert!(on_time_ticks(u32::MAX, u32::MAX) < u32::MAX);
    }

    const LINE_HZ: u32 = 15_734;

    fn seconds(lines: u32) -> f64 {
        f64::from(lines) * f64::from(period_ticks(LINE_HZ)) / f64::from(CLOCK_HZ)
    }

    /// Runs lines with `HV_PROTECT` at one level and returns the on-times.
    fn run(drive: &mut Drive, protect_clear: bool, lines: u32) -> Vec<u32> {
        (0..lines)
            .map(|_| drive.update(protect_clear, period_ticks(LINE_HZ), CLOCK_HZ))
            .collect()
    }

    /// Runs clear lines until the drive reaches `state` and returns how many
    /// it took.
    fn lines_until(drive: &mut Drive, state: fn(DriveState) -> bool) -> u32 {
        let mut lines = 0;
        while !state(drive.state()) {
            let _ = drive.update(true, period_ticks(LINE_HZ), CLOCK_HZ);
            lines += 1;
            assert!(lines < 1_000_000, "the drive never reached the state");
        }
        lines
    }

    fn running_drive() -> Drive {
        let mut drive = Drive::new();
        lines_until(&mut drive, |state| state == DriveState::Running);
        drive
    }

    #[test]
    fn the_switch_stays_off_until_protect_has_been_clear_for_a_quarter_second() {
        let mut drive = Drive::new();

        let lines_off = run(&mut drive, true, 100_000)
            .iter()
            .take_while(|&&on_time| on_time == 0)
            .count() as u32;

        let waited = seconds(lines_off);
        assert!((0.250..0.2503).contains(&waited), "waited {waited} s");
    }

    #[test]
    fn the_start_delay_outlasts_the_reset_of_the_trip_latch() {
        // td-hv/sim gives 126 ms for the longest reset.
        let longest_reset_ns = 126_000_000;

        assert!(START_DELAY_NS >= longest_reset_ns * 3 / 2);
    }

    #[test]
    fn a_trip_report_during_the_wait_restarts_the_delay() {
        let mut drive = Drive::new();
        let almost = (0.249 * f64::from(LINE_HZ)) as u32;
        let _ = run(&mut drive, true, almost);
        let _ = run(&mut drive, false, 1);

        let on_times = run(&mut drive, true, almost);

        assert!(on_times.iter().all(|&on_time| on_time == 0));
        assert!(matches!(drive.state(), DriveState::Waiting { .. }));
    }

    #[test]
    fn a_board_that_never_reports_clear_never_starts() {
        let mut drive = Drive::new();

        let on_times = run(&mut drive, false, 50_000);

        assert!(on_times.iter().all(|&on_time| on_time == 0));
        assert_eq!(drive.state(), DriveState::Waiting { clear_ticks: 0 });
        assert!(!drive.is_tripped());
    }

    #[test]
    fn the_on_time_rises_to_its_full_value_without_a_step() {
        let mut drive = Drive::new();
        lines_until(&mut drive, |state| matches!(state, DriveState::Starting { .. }));
        let full = on_time_ticks(period_ticks(LINE_HZ), CLOCK_HZ);
        // One percent of the full on-time, about 0.3 us.
        let largest_step = full / 100;

        let ramp_lines = lines_until(&mut drive, |state| state == DriveState::Running);
        let mut drive = Drive::new();
        lines_until(&mut drive, |state| matches!(state, DriveState::Starting { .. }));
        let on_times = run(&mut drive, true, ramp_lines + 10);

        let mut previous = 0;
        for &on_time in &on_times {
            assert!(on_time >= previous, "the on-time fell during the start");
            assert!(on_time - previous <= largest_step, "step of {} ticks", on_time - previous);
            previous = on_time;
        }
        assert_eq!(previous, full);
    }

    #[test]
    fn the_rise_takes_the_ramp_time() {
        let mut drive = Drive::new();
        lines_until(&mut drive, |state| matches!(state, DriveState::Starting { .. }));

        let ramp_lines = lines_until(&mut drive, |state| state == DriveState::Running);

        let expected = START_RAMP_NS as f64 / 1e9;
        let took = seconds(ramp_lines);
        assert!((took - expected).abs() < 0.0002, "the rise took {took} s");
    }

    #[test]
    fn a_running_drive_uses_the_on_time_of_the_line_period() {
        let mut drive = running_drive();

        for line_hz in [15_500, 15_734, 16_000] {
            let period = period_ticks(line_hz);

            assert_eq!(drive.update(true, period, CLOCK_HZ), on_time_ticks(period, CLOCK_HZ));
        }
    }

    #[test]
    fn a_short_trip_report_does_not_stop_a_running_drive() {
        let mut drive = running_drive();
        let full = on_time_ticks(period_ticks(LINE_HZ), CLOCK_HZ);

        let during = run(&mut drive, false, TRIP_LINES - 1);
        let after = run(&mut drive, true, 10);

        assert!(during.iter().chain(&after).all(|&on_time| on_time == full));
        assert_eq!(drive.state(), DriveState::Running);
    }

    #[test]
    fn short_trip_reports_do_not_add_up() {
        let mut drive = running_drive();

        for _ in 0..10 {
            let _ = run(&mut drive, false, TRIP_LINES - 1);
            let _ = run(&mut drive, true, 1);
        }

        assert_eq!(drive.state(), DriveState::Running);
    }

    #[test]
    fn a_lasting_trip_report_stops_the_drive_until_reset() {
        let mut drive = running_drive();

        let during = run(&mut drive, false, TRIP_LINES);
        let after = run(&mut drive, true, 50_000);

        assert_eq!(during.last(), Some(&0));
        assert!(after.iter().all(|&on_time| on_time == 0));
        assert!(drive.is_tripped());
    }

    #[test]
    fn a_trip_report_during_the_rise_stops_the_drive() {
        let mut drive = Drive::new();
        lines_until(&mut drive, |state| matches!(state, DriveState::Starting { .. }));
        let _ = run(&mut drive, true, 100);

        let _ = run(&mut drive, false, TRIP_LINES);

        assert!(drive.is_tripped());
    }

    #[test]
    fn the_longest_period_and_fastest_clock_do_not_overflow() {
        let mut drive = Drive::new();

        for _ in 0..1000 {
            let _ = drive.update(true, u32::MAX, u32::MAX);
        }

        assert!(drive.update(true, u32::MAX, u32::MAX) < u32::MAX);
    }
}
