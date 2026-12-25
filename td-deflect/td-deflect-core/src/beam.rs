//! Beam current, read from the `BEAM_CURRENT` signal of td-hv revision 2.2.
//!
//! The current of the high-voltage winding flows from +3.3 V through a 1k
//! resistor on td-hv into the low end of the winding. The signal is the
//! voltage at that end, so it falls from 3.3 V by 1 V per milliamp. The
//! winding also feeds the focus and screen divider of the flyback, which adds
//! a steady 0.05 mA to 0.1 mA to the reading.
//!
//! Revision 2.1 of td-hv returns the resistor to ground. Its signal sits
//! below 0 V and reads as full scale here.

/// Supply that the sense resistor on td-hv returns to, in volts.
const SENSE_SUPPLY_VOLTS: f32 = 3.3;

/// Sense resistor R8 on td-hv, in ohms.
const SENSE_OHMS: f32 = 1000.0;

const MILLIAMPS_PER_AMP: f32 = 1000.0;

/// Returns the current of the high-voltage winding in milliamps for a
/// `BEAM_CURRENT` level in volts.
///
/// A level above the sense supply reads as zero.
pub fn milliamps(sense_volts: f32) -> f32 {
    ((SENSE_SUPPLY_VOLTS - sense_volts) / SENSE_OHMS * MILLIAMPS_PER_AMP).max(0.0)
}

/// Mean of the beam current over one field.
#[derive(Debug, Default)]
pub struct FieldMean {
    sum_milliamps: f32,
    samples: u32,
}

impl FieldMean {
    /// Creates a mean with no samples.
    pub const fn new() -> Self {
        Self {
            sum_milliamps: 0.0,
            samples: 0,
        }
    }

    /// Records one reading of `BEAM_CURRENT` in volts, taken once per line.
    pub fn push(&mut self, sense_volts: f32) {
        self.sum_milliamps += milliamps(sense_volts);
        self.samples = self.samples.saturating_add(1);
    }

    /// Returns the mean in milliamps and starts a new field.
    ///
    /// The result is zero when the field holds no samples.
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
        // td-hv/sim gives 2.71 V at a 0.5 mA beam and 3.22 V with no beam.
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
