//! Hardware-independent parts of the td-deflect firmware.
//!
//! The firmware crate only builds for the microcontroller, so nothing in it
//! can run under `cargo test`. Logic that does not touch a peripheral lives
//! here, where the host can test it. `tests/netlist.rs` also checks the pin
//! map in [`pins`] against the KiCad board files in this repository.

#![cfg_attr(not(test), no_std)]

pub mod beam;
pub mod blanking;
pub mod eht;
pub mod pins;
pub mod scan_fault;
