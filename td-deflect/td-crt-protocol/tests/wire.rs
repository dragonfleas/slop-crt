use td_crt_protocol::{BeamLimit, CRTConfig, CRTStats, HvBridge, HvDrive, DEFAULT_BEAM_LIMIT_MA};

const FIRMWARE_BUFFER: usize = 8192;

const _: () = assert!(DEFAULT_BEAM_LIMIT_MA > 0.0);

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
fn the_regulator_fields_survive_the_trip_to_the_app() {
    for state in [
        HvBridge::Off,
        HvBridge::Probing,
        HvBridge::Bypassed,
        HvBridge::Regulating,
        HvBridge::Failed,
        HvBridge::Refused,
    ] {
        let stats = CRTStats {
            hv_bridge: state,
            hv_divider_volts: 2.125,
            hv_charge_us: 35.5,
            ..CRTStats::default()
        };

        let parsed: CRTStats = serde_json::from_slice(&firmware_json(&stats)).expect("the app cannot parse the stats");

        assert_eq!(parsed.hv_bridge, state);
        assert!((parsed.hv_divider_volts - 2.125).abs() < 1e-6);
        assert!((parsed.hv_charge_us - 35.5).abs() < 1e-6);
    }
}

#[test]
fn stats_from_firmware_without_the_regulator_fields_still_parse() {
    let mut json: serde_json::Value = serde_json::from_slice(&firmware_json(&CRTStats::default())).expect("valid JSON");
    let fields = json.as_object_mut().expect("stats are a JSON object");
    for name in ["hv_bridge", "hv_divider_volts", "hv_charge_us"] {
        assert!(fields.remove(name).is_some());
    }

    let parsed: CRTStats = serde_json::from_value(json).expect("older stats no longer parse");

    assert_eq!(parsed.hv_bridge, HvBridge::Off);
    assert_eq!(parsed.hv_divider_volts, 0.0);
}

#[test]
fn a_config_without_a_high_voltage_target_leaves_regulation_off() {
    let (config, _): (CRTConfig, usize) =
        serde_json_core::from_slice(br#"{"v_mag_amps":0.23,"v_offset_amps":0.0}"#).expect("the firmware cannot parse the config");

    assert_eq!(config.hv_target_volts, 0.0);
}

#[test]
fn every_beam_limit_state_survives_the_trip_to_the_app() {
    for state in [BeamLimit::Clear, BeamLimit::Blanked, BeamLimit::Stopped] {
        let stats = CRTStats {
            beam_limit: state,
            ..CRTStats::default()
        };

        let parsed: CRTStats = serde_json::from_slice(&firmware_json(&stats)).expect("the app cannot parse the stats");

        assert_eq!(parsed.beam_limit, state);
    }
}

#[test]
fn a_config_without_a_beam_limit_keeps_the_default_limit() {
    let (config, _): (CRTConfig, usize) =
        serde_json_core::from_slice(br#"{"v_mag_amps":0.23,"v_offset_amps":0.0}"#).expect("the firmware cannot parse the config");

    assert_eq!(config.beam_limit_ma, DEFAULT_BEAM_LIMIT_MA);
}

#[test]
fn a_beam_limit_reaches_the_firmware() {
    for limit in [0.0, 0.8] {
        let json = format!(r#"{{"v_mag_amps":0.23,"v_offset_amps":0.0,"beam_limit_ma":{limit:?}}}"#);

        let (config, _): (CRTConfig, usize) = serde_json_core::from_slice(json.as_bytes()).expect("the firmware cannot parse the config");

        assert_eq!(config.beam_limit_ma, limit);
    }
}

#[test]
fn a_high_voltage_target_reaches_the_firmware() {
    let (config, _): (CRTConfig, usize) =
        serde_json_core::from_slice(br#"{"v_mag_amps":0.23,"v_offset_amps":0.0,"hv_target_volts":2.4}"#)
            .expect("the firmware cannot parse the config");

    assert!((config.hv_target_volts - 2.4).abs() < 1e-6);
}

#[test]
fn a_field_of_scan_currents_fits_the_firmware_buffer() {
    let lines = 272;
    let mut stats = CRTStats {
        hv_drive: HvDrive::Starting,
        beam_current_ma: 0.123_456_79,
        hv_bridge: HvBridge::Regulating,
        hv_divider_volts: 2.123_456_7,
        hv_charge_us: 35.123_456,
        beam_limit: BeamLimit::Blanked,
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
