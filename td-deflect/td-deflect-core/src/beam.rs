use crate::eht::{self, DriveState};

pub const FILTER_NS: u64 = 500_000_000;
pub const STOP_DELAY_NS: u64 = 1_000_000_000;

const NS_PER_SECOND: f32 = 1.0e9;

const SENSE_SUPPLY_VOLTS: f32 = 3.3;

const SENSE_OHMS: f32 = 1000.0;

const MILLIAMPS_PER_AMP: f32 = 1000.0;

pub fn milliamps(sense_volts: f32) -> f32 {
    ((SENSE_SUPPLY_VOLTS - sense_volts) / SENSE_OHMS * MILLIAMPS_PER_AMP).max(0.0)
}

#[derive(Debug, Default)]
pub struct FieldMean {
    sum_milliamps: f32,
    samples: u32,
}

impl FieldMean {
    pub const fn new() -> Self {
        Self {
            sum_milliamps: 0.0,
            samples: 0,
        }
    }

    pub fn push(&mut self, sense_volts: f32) {
        self.sum_milliamps += milliamps(sense_volts);
        self.samples = self.samples.saturating_add(1);
    }

    pub fn take(&mut self) -> f32 {
        let mean = if self.samples == 0 {
            0.0
        } else {
            self.sum_milliamps / self.samples as f32
        };
        *self = Self::new();
        mean
    }
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum LimitState {
    #[default]
    Clear,
    Blanked,
    Stopped,
}

#[derive(Debug, Default)]
pub struct Limiter {
    state: LimitState,
    filtered_milliamps: f32,
    blanked_ticks: u64,
}

impl Limiter {
    #[must_use]
    pub const fn new() -> Self {
        Self {
            state: LimitState::Clear,
            filtered_milliamps: 0.0,
            blanked_ticks: 0,
        }
    }

    #[must_use]
    pub const fn state(&self) -> LimitState {
        self.state
    }

    #[must_use]
    pub const fn blanks_video(&self) -> bool {
        !matches!(self.state, LimitState::Clear)
    }

    #[must_use]
    pub const fn stops_drive(&self) -> bool {
        matches!(self.state, LimitState::Stopped)
    }

    #[must_use]
    pub const fn filtered_milliamps(&self) -> f32 {
        self.filtered_milliamps
    }

    pub fn update(&mut self, sense_volts: f32, limit_milliamps: f32, drive: DriveState, period_ticks: u32, clock_hz: u32) {
        if !matches!(drive, DriveState::Starting { .. } | DriveState::Running) {
            self.filtered_milliamps = 0.0;
            return;
        }
        let line_ns = period_ticks as f32 / clock_hz as f32 * NS_PER_SECOND;
        let share = (line_ns / FILTER_NS as f32).min(1.0);
        self.filtered_milliamps += (milliamps(sense_volts) - self.filtered_milliamps) * share;
        if limit_milliamps.is_nan() || limit_milliamps <= 0.0 {
            if self.state == LimitState::Blanked {
                self.state = LimitState::Clear;
            }
            return;
        }
        let over = self.filtered_milliamps > limit_milliamps;
        match self.state {
            LimitState::Clear => {
                if over {
                    self.state = LimitState::Blanked;
                    self.blanked_ticks = 0;
                }
            }
            LimitState::Blanked => {
                self.blanked_ticks = self.blanked_ticks.saturating_add(u64::from(period_ticks));
                if over && self.blanked_ticks >= eht::ticks(STOP_DELAY_NS, clock_hz) {
                    self.state = LimitState::Stopped;
                }
            }
            LimitState::Stopped => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const TOLERANCE_MILLIAMPS: f32 = 1e-3;

    fn assert_close(actual: f32, expected: f32) {
        assert!(
            (actual - expected).abs() < TOLERANCE_MILLIAMPS,
            "{actual} mA is not {expected} mA"
        );
    }

    #[test]
    fn the_signal_falls_by_one_volt_per_milliamp() {
        assert_close(milliamps(3.3), 0.0);
        assert_close(milliamps(2.3), 1.0);
        assert_close(milliamps(1.8), 1.5);
    }

    #[test]
    fn the_simulated_level_at_half_a_milliamp_of_beam_reads_as_beam_plus_divider() {
        let divider = milliamps(3.22);

        let reading = milliamps(2.71);

        assert_close(reading - divider, 0.51);
    }

    #[test]
    fn a_level_above_the_sense_supply_reads_as_no_current() {
        assert_close(milliamps(3.4), 0.0);
    }

    #[test]
    fn a_grounded_signal_reads_as_full_scale() {
        assert_close(milliamps(0.0), 3.3);
    }

    #[test]
    fn the_field_mean_is_the_mean_of_its_readings() {
        let mut mean = FieldMean::new();

        for sense_volts in [3.3, 2.3, 2.3, 1.3] {
            mean.push(sense_volts);
        }

        assert_close(mean.take(), 1.0);
    }

    #[test]
    fn taking_the_mean_starts_a_new_field() {
        let mut mean = FieldMean::new();
        mean.push(1.3);
        let _ = mean.take();

        mean.push(2.8);

        assert_close(mean.take(), 0.5);
    }

    #[test]
    fn a_field_with_no_readings_has_a_mean_of_zero() {
        let mut mean = FieldMean::new();

        assert_close(mean.take(), 0.0);
    }

    const CLOCK: u32 = 170_000_000;
    const PERIOD: u32 = 10_805;
    const LINE_SECONDS: f32 = PERIOD as f32 / CLOCK as f32;
    const LIMIT: f32 = 1.5;

    fn sense(beam_milliamps: f32) -> f32 {
        3.3 - beam_milliamps
    }

    fn run(limiter: &mut Limiter, beam_milliamps: f32, limit: f32, drive: DriveState, seconds: f32) {
        for _ in 0..(seconds / LINE_SECONDS) as usize {
            limiter.update(sense(beam_milliamps), limit, drive, PERIOD, CLOCK);
        }
    }

    fn seconds_until(limiter: &mut Limiter, beam_milliamps: f32, wanted: LimitState) -> f32 {
        for line in 0..(10.0 / LINE_SECONDS) as usize {
            limiter.update(sense(beam_milliamps), LIMIT, DriveState::Running, PERIOD, CLOCK);
            if limiter.state() == wanted {
                return line as f32 * LINE_SECONDS;
            }
        }
        panic!("the limiter never reached {wanted:?}");
    }

    #[test]
    fn current_below_the_limit_never_blanks() {
        let mut limiter = Limiter::new();

        run(&mut limiter, 0.95 * LIMIT, LIMIT, DriveState::Running, 20.0);

        assert_eq!(limiter.state(), LimitState::Clear);
        assert!(!limiter.blanks_video() && !limiter.stops_drive());
        assert_close(limiter.filtered_milliamps(), 0.95 * LIMIT);
    }

    #[test]
    fn twice_the_limit_blanks_after_one_filter_half_life() {
        let mut limiter = Limiter::new();

        let seconds = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Blanked);

        let half_life = 0.5 * core::f32::consts::LN_2;
        assert!((seconds - half_life).abs() < 0.01, "{seconds}");
        assert!(limiter.blanks_video() && !limiter.stops_drive());
    }

    #[test]
    fn small_excess_takes_longer_to_blank() {
        let mut limiter = Limiter::new();

        let seconds = seconds_until(&mut limiter, 1.1 * LIMIT, LimitState::Blanked);

        assert!((seconds - 0.5 * 11.0_f32.ln()).abs() < 0.02, "{seconds}");
    }

    #[test]
    fn short_flash_does_not_blank() {
        let mut limiter = Limiter::new();
        run(&mut limiter, 0.5, LIMIT, DriveState::Running, 3.0);

        run(&mut limiter, 2.0 * LIMIT, LIMIT, DriveState::Running, 0.1);
        run(&mut limiter, 0.5, LIMIT, DriveState::Running, 3.0);

        assert_eq!(limiter.state(), LimitState::Clear);
    }

    #[test]
    fn blanking_that_removes_the_beam_keeps_the_drive_running() {
        let mut limiter = Limiter::new();
        let _ = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Blanked);

        run(&mut limiter, 0.08, LIMIT, DriveState::Running, 20.0);

        assert_eq!(limiter.state(), LimitState::Blanked);
        assert!(limiter.blanks_video() && !limiter.stops_drive());
    }

    #[test]
    fn beam_that_survives_the_blanking_stops_the_drive_after_a_second() {
        let mut limiter = Limiter::new();
        let _ = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Blanked);

        let seconds = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Stopped);

        assert!((seconds - 1.0).abs() < 0.001, "{seconds}");
        assert!(limiter.blanks_video() && limiter.stops_drive());
    }

    #[test]
    fn beam_that_returns_while_blanked_stops_the_drive() {
        let mut limiter = Limiter::new();
        let _ = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Blanked);
        run(&mut limiter, 0.08, LIMIT, DriveState::Running, 5.0);

        let seconds = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Stopped);

        assert!(seconds > 0.3 && seconds < 0.4, "{seconds}");
    }

    #[test]
    fn stop_stays_after_the_drive_trips_and_the_limit_is_turned_off() {
        let mut limiter = Limiter::new();
        let _ = seconds_until(&mut limiter, 2.0 * LIMIT, LimitState::Stopped);

        run(&mut limiter, 0.0, LIMIT, DriveState::Tripped, 1.0);
        run(&mut limiter, 0.0, 0.0, DriveState::Running, 1.0);

        assert_eq!(limiter.state(), LimitState::Stopped);
    }

    #[test]
    fn readings_without_high_voltage_are_ignored() {
        for drive in [DriveState::Waiting { clear_ticks: 0 }, DriveState::Tripped] {
            let mut limiter = Limiter::new();

            run(&mut limiter, 3.3, LIMIT, drive, 5.0);

            assert_eq!(limiter.state(), LimitState::Clear);
            assert_close(limiter.filtered_milliamps(), 0.0);
        }
    }

    #[test]
    fn start_of_the_drive_is_watched() {
        let mut limiter = Limiter::new();

        run(&mut limiter, 2.0 * LIMIT, LIMIT, DriveState::Starting { ramp_ticks: 0 }, 0.5);

        assert_eq!(limiter.state(), LimitState::Blanked);
    }

    #[test]
    fn limit_of_zero_turns_the_limiter_off_and_releases_the_blanking() {
        for off in [0.0, -1.0, f32::NAN] {
            let mut limiter = Limiter::new();
            run(&mut limiter, 3.3, off, DriveState::Running, 5.0);
            assert_eq!(limiter.state(), LimitState::Clear);

            let _ = seconds_until(&mut limiter, 3.3, LimitState::Blanked);
            run(&mut limiter, 0.5, off, DriveState::Running, 0.001);

            assert_eq!(limiter.state(), LimitState::Clear);
        }
    }
}
