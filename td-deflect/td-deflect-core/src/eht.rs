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
}
