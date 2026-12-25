//! Vertical scan fault detection, to blank the video before it burns the tube.
//!
//! A collapsed vertical scan draws the whole picture on a few lines of
//! phosphor. The detector watches the measured vertical deflection current
//! and requires the beam to spend part of every window well above the centre
//! of the scan and part of it well below. A beam that does both crosses the
//! area in between, so the scan covers at least the band between the two
//! thresholds.
//!
//! The threshold follows the commanded scan amplitude. Yokes differ widely
//! in the current a full scan takes (0.22 A to 0.53 A across the presets in
//! the firmware), and a fixed threshold sized for one yoke either trips on a
//! smaller one or misses a partial collapse on a larger one.

/// Fraction of the commanded amplitude the beam must reach on each side.
const THRESHOLD_FRACTION: f32 = 0.25;

/// Lowest threshold used, in amps, so that sensor noise around zero never
/// counts as a scan when the commanded amplitude is very small.
const THRESHOLD_FLOOR_AMPS: f32 = 0.03;

/// Fraction of each window the beam must spend beyond each threshold.
const MIN_FRACTION: f32 = 0.2;

/// Samples per window. One sample per scanline makes this about two fields.
pub const WINDOW: u32 = 512;

const MIN_SAMPLES: u32 = (WINDOW as f32 * MIN_FRACTION) as u32;

/// Returns the detection threshold for a commanded scan amplitude, in amps.
pub fn threshold_amps(commanded_amplitude_amps: f32) -> f32 {
    let amplitude = if commanded_amplitude_amps < 0.0 {
        -commanded_amplitude_amps
    } else {
        commanded_amplitude_amps
    };
    (amplitude * THRESHOLD_FRACTION).max(THRESHOLD_FLOOR_AMPS)
}

/// Detects a vertical scan that no longer covers the screen.
///
/// No fault is reported before the first full window, so the detector does
/// not trip while the scan starts up. The verdict is renewed every window,
/// so a fault clears once the scan recovers.
#[derive(Debug, Default)]
pub struct ScanFault {
    samples: u32,
    above: u32,
    below: u32,
    fault: bool,
}

impl ScanFault {
    /// Creates a detector with no fault and an empty window.
    pub const fn new() -> Self {
        Self {
            samples: 0,
            above: 0,
            below: 0,
            fault: false,
        }
    }

    /// Records one sample of deflection current, taken once per scanline.
    ///
    /// `deflection_amps` is the measured current relative to the centre of
    /// the scan, so the caller subtracts any commanded offset first.
    /// `threshold_amps` comes from [`threshold_amps`].
    pub fn push(&mut self, deflection_amps: f32, threshold_amps: f32) {
        if deflection_amps >= threshold_amps {
            self.above += 1;
        }
        if deflection_amps <= -threshold_amps {
            self.below += 1;
        }
        self.samples += 1;
        if self.samples >= WINDOW {
            self.fault = self.above < MIN_SAMPLES || self.below < MIN_SAMPLES;
            self.samples = 0;
            self.above = 0;
            self.below = 0;
        }
    }

    /// Returns whether the last full window failed to cover the screen.
    pub fn is_faulted(&self) -> bool {
        self.fault
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const LINES_PER_FIELD: usize = 262;
    const RETRACE_LINES: usize = 11;

    /// One field of deflection current: a linear sweep from `top` to
    /// `bottom`, then retrace lines held at `top`.
    fn field(top: f32, bottom: f32) -> impl Iterator<Item = f32> {
        let sweep_lines = LINES_PER_FIELD - RETRACE_LINES;
        let sweep = (0..sweep_lines).map(move |line| {
            let progress = line as f32 / (sweep_lines - 1) as f32;
            top + (bottom - top) * progress
        });
        sweep.chain(std::iter::repeat_n(top, RETRACE_LINES))
    }

    /// Feeds whole fields until at least `windows` windows have completed.
    fn run(top: f32, bottom: f32, threshold: f32, windows: u32) -> ScanFault {
        let mut detector = ScanFault::new();
        let samples = (WINDOW * windows) as usize + LINES_PER_FIELD;
        for current in std::iter::repeat_with(|| field(top, bottom))
            .flatten()
            .take(samples)
        {
            detector.push(current, threshold);
        }
        detector
    }

    #[test]
    fn full_scan_does_not_fault_at_any_preset_amplitude() {
        // Vertical amplitudes of the CRT presets in the firmware, in amps.
        for amplitude in [0.22, 0.23, 0.414, 0.53] {
            let detector = run(amplitude, -amplitude, threshold_amps(amplitude), 4);

            assert!(!detector.is_faulted(), "faulted at {amplitude} A");
        }
    }

    #[test]
    fn scan_at_half_the_commanded_amplitude_does_not_fault() {
        let commanded = 0.23;

        let detector = run(
            commanded * 0.5,
            -commanded * 0.5,
            threshold_amps(commanded),
            4,
        );

        assert!(!detector.is_faulted());
    }

    #[test]
    fn collapsed_scan_faults() {
        let detector = run(0.0, 0.0, threshold_amps(0.23), 2);

        assert!(detector.is_faulted());
    }

    #[test]
    fn scan_covering_only_the_top_half_faults() {
        // The detector once counted every sample below the positive threshold
        // as a visit to the bottom, so a scan stuck in one half passed.
        let detector = run(0.23, 0.0, threshold_amps(0.23), 2);

        assert!(detector.is_faulted());
    }

    #[test]
    fn scan_covering_only_the_bottom_half_faults() {
        let detector = run(0.0, -0.23, threshold_amps(0.23), 2);

        assert!(detector.is_faulted());
    }

    #[test]
    fn no_fault_is_reported_before_the_first_full_window() {
        let mut detector = ScanFault::new();
        let threshold = threshold_amps(0.23);

        for _ in 0..WINDOW - 1 {
            detector.push(0.0, threshold);
        }
        let faulted_before_window_end = detector.is_faulted();
        detector.push(0.0, threshold);

        assert!(!faulted_before_window_end);
        assert!(detector.is_faulted());
    }

    #[test]
    fn fault_clears_once_the_scan_recovers() {
        let threshold = threshold_amps(0.23);
        let mut detector = run(0.0, 0.0, threshold, 2);
        assert!(detector.is_faulted());

        for current in std::iter::repeat_with(|| field(0.23, -0.23))
            .flatten()
            .take(2 * WINDOW as usize)
        {
            detector.push(current, threshold);
        }

        assert!(!detector.is_faulted());
    }

    #[test]
    fn threshold_is_a_quarter_of_the_commanded_amplitude() {
        assert!((threshold_amps(0.4) - 0.1).abs() < 1e-6);
        assert!((threshold_amps(-0.4) - 0.1).abs() < 1e-6);
    }

    #[test]
    fn threshold_stays_above_sensor_noise_for_a_tiny_amplitude() {
        assert!((threshold_amps(0.0) - 0.03).abs() < 1e-6);
    }
}
