//! Video blanking: when the beam may be on, and the pin level that turns it off.

/// Level on [`crate::pins::VIDEO_BLANK`] that blanks the video.
///
/// The net runs through a series resistor to LM1205 pin 13, an active-low
/// blank gate, so a low level blanks. `tests/netlist.rs` checks this against
/// the td-rgbinput-lm1205 board.
pub const BLANKED_LEVEL: bool = false;

/// Returns the level to drive on the blank pin for the wanted beam state.
pub const fn pin_level(beam_on: bool) -> bool {
    if beam_on {
        !BLANKED_LEVEL
    } else {
        BLANKED_LEVEL
    }
}

/// Returns whether the beam may be on for this scanline.
///
/// The beam is off for the first `blanking_lines` lines of a field, which
/// cover vertical retrace, and for every line while `fault` is set.
pub const fn beam_on(scanline: i32, blanking_lines: i32, fault: bool) -> bool {
    !fault && scanline >= blanking_lines
}

#[cfg(test)]
mod tests {
    use super::*;

    const BLANKING_LINES: i32 = 20;

    #[test]
    fn beam_is_off_during_vertical_blanking() {
        assert!(!beam_on(0, BLANKING_LINES, false));
        assert!(!beam_on(19, BLANKING_LINES, false));
    }

    #[test]
    fn beam_is_on_for_visible_lines() {
        assert!(beam_on(20, BLANKING_LINES, false));
        assert!(beam_on(261, BLANKING_LINES, false));
    }

    #[test]
    fn a_fault_keeps_the_beam_off_on_every_line() {
        for scanline in 0..280 {
            assert!(
                !beam_on(scanline, BLANKING_LINES, true),
                "beam on at line {scanline} during a fault"
            );
        }
    }

    #[test]
    fn beam_off_drives_the_blanked_level_and_beam_on_the_opposite() {
        assert_eq!(pin_level(false), BLANKED_LEVEL);
        assert_ne!(pin_level(true), pin_level(false));
    }
}
