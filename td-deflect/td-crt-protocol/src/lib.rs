#![cfg_attr(not(test), no_std)]

use serde::{Serialize, Deserialize};
use heapless::Vec;

/// What the firmware is doing with the flyback drive of td-hv.
#[derive(Default, Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum HvDrive {
    /// Off, waiting for td-hv to report no trip.
    #[default]
    Waiting,
    /// On, with the on-time rising.
    Starting,
    /// On.
    Running,
    /// Off until reset, after td-hv reported a trip.
    Tripped,
}

/// Debug stats
#[derive(Default, Clone, Serialize, Deserialize)]
pub struct CRTStats {
    pub h_output_period: i32,
    pub h_output_period_min: i32,
    pub h_output_period_max: i32,
    pub h_input_period: i32,
    pub h_input_period_min: i32,
    pub h_input_period_max: i32,
    pub hot_source_current: u16,
    pub v_lines: u16,
    pub s_voltage: f32,
    pub odd: bool,
    pub faulted: bool,
    /// State of the flyback drive.
    #[serde(default)]
    pub hv_drive: HvDrive,
    /// Mean current of the high-voltage winding over the last field, in
    /// milliamps: the beam current plus the current of the focus divider.
    #[serde(default)]
    pub beam_current_ma: f32,
    pub vertical_class_d_current_per_scanline: Vec<f32, 512>,
    pub vertical_target_current_per_scanline: Vec<f32, 512>,
}

/// Configuration to match driver board to a particular tube/yoke
#[allow(unused)]
#[derive(Copy, Clone, Deserialize)]
pub struct CRTConfig {
    pub v_mag_amps: f32,
    pub v_offset_amps: f32,
    #[serde(default)]
    pub vertical_linearity: f32,
    // s-capacitor value, 0 = highest capacitance
    #[serde(default)]
    pub s_cap: u8,
    #[serde(default)]
    pub h_pincushion: f32,
}

/// Configuration for a particular input
#[allow(unused)]
#[derive(Copy, Clone, Deserialize)]
pub struct InputConfig {
    pub h_size: f32,
    pub h_phase: f32,
}
