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
}
