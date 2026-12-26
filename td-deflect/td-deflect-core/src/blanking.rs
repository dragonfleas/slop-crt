pub const BLANKED_LEVEL: bool = false;

pub const fn pin_level(beam_on: bool) -> bool {
    if beam_on {
        !BLANKED_LEVEL
    } else {
        BLANKED_LEVEL
    }
}

pub const fn beam_on(scanline: i32, blanking_lines: i32, last_scan_line: i32, fault: bool) -> bool {
    !fault && scanline >= blanking_lines && scanline <= last_scan_line
}

#[cfg(test)]
mod tests {
    use super::*;

    const BLANKING_LINES: i32 = 20;
    const LAST_SCAN_LINE: i32 = 250;

    #[test]
    fn beam_is_off_during_vertical_blanking() {
        assert!(!beam_on(0, BLANKING_LINES, LAST_SCAN_LINE, false));
        assert!(!beam_on(19, BLANKING_LINES, LAST_SCAN_LINE, false));
    }

    #[test]
    fn beam_is_on_for_visible_lines() {
        assert!(beam_on(20, BLANKING_LINES, LAST_SCAN_LINE, false));
        assert!(beam_on(250, BLANKING_LINES, LAST_SCAN_LINE, false));
    }

    #[test]
    fn beam_is_off_while_the_vertical_scan_returns_to_the_top() {
        for scanline in 251..280 {
            assert!(
                !beam_on(scanline, BLANKING_LINES, LAST_SCAN_LINE, false),
                "beam on at line {scanline} during the vertical retrace"
            );
        }
    }

    #[test]
    fn a_fault_keeps_the_beam_off_on_every_line() {
        for scanline in 0..280 {
            assert!(
                !beam_on(scanline, BLANKING_LINES, LAST_SCAN_LINE, true),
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
