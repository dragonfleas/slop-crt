//! Checks that stats written by the firmware parse in the desktop app.
//!
//! The firmware writes JSON with `serde-json-core` into a fixed buffer, and
//! the app reads it with `serde_json`.

use td_crt_protocol::{CRTStats, HvDrive};

/// Size of the buffer the firmware serializes stats into.
const FIRMWARE_BUFFER: usize = 8192;

fn firmware_json(stats: &CRTStats) -> Vec<u8> {
    let mut buffer = [0u8; FIRMWARE_BUFFER];
    let length = serde_json_core::to_slice(stats, &mut buffer).expect("stats do not fit the buffer");
    buffer[..length].to_vec()
}

#[test]
fn the_high_voltage_fields_survive_the_trip_to_the_app() {
    let stats = CRTStats {
        hv_drive: HvDrive::Tripped,
        beam_current_ma: 0.75,
        ..CRTStats::default()
    };

    let parsed: CRTStats = serde_json::from_slice(&firmware_json(&stats)).expect("the app cannot parse the stats");

    assert_eq!(parsed.hv_drive, HvDrive::Tripped);
    assert!((parsed.beam_current_ma - 0.75).abs() < 1e-6);
}

#[test]
fn every_drive_state_has_its_own_name_on_the_wire() {
    for state in [HvDrive::Waiting, HvDrive::Starting, HvDrive::Running, HvDrive::Tripped] {
        let stats = CRTStats {
            hv_drive: state,
            ..CRTStats::default()
        };

        let parsed: CRTStats = serde_json::from_slice(&firmware_json(&stats)).expect("the app cannot parse the stats");

        assert_eq!(parsed.hv_drive, state);
    }
}

#[test]
fn stats_from_firmware_without_the_high_voltage_fields_still_parse() {
    let mut json: serde_json::Value = serde_json::from_slice(&firmware_json(&CRTStats::default())).expect("valid JSON");
    let fields = json.as_object_mut().expect("stats are a JSON object");
    assert!(fields.remove("hv_drive").is_some());
    assert!(fields.remove("beam_current_ma").is_some());

    let parsed: CRTStats = serde_json::from_value(json).expect("older stats no longer parse");

    assert_eq!(parsed.hv_drive, HvDrive::Waiting);
    assert_eq!(parsed.beam_current_ma, 0.0);
}

#[test]
fn a_field_of_scan_currents_fits_the_firmware_buffer() {
    // One sample per line of a 272-line field, with every digit an `f32` can carry.
    let lines = 272;
    let mut stats = CRTStats {
        hv_drive: HvDrive::Starting,
        beam_current_ma: 0.123_456_79,
        ..CRTStats::default()
    };
    for line in 0..lines {
        let current = -0.531_234_57 + 1.062_469_1 * line as f32 / lines as f32;
        stats.vertical_class_d_current_per_scanline.push(current).expect("room for a field");
        stats.vertical_target_current_per_scanline.push(current).expect("room for a field");
    }

    let json = firmware_json(&stats);

    assert!(json.len() < FIRMWARE_BUFFER);
}
