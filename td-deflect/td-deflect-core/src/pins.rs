//! Microcontroller pin assignments for td-deflect v0.3.
//!
//! Each [`Signal`] pairs a schematic net name with the pin the firmware uses
//! for it. `tests/netlist.rs` reads `td-deflect.kicad_pcb` and fails when a
//! signal here disagrees with the board.
//!
//! The register access crate selects a port by type (`GPIOC`, `GPIOE`), so
//! the firmware pairs each use of a signal with a compile-time
//! [`Pin::is_on`] assertion for the port it accesses.

/// A GPIO port of the microcontroller.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Port {
    A,
    B,
    C,
    D,
    E,
    F,
    G,
}

/// One microcontroller pin, such as PE7.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Pin {
    /// Port the pin belongs to.
    pub port: Port,
    /// Bit position within the port, 0 to 15.
    pub index: u8,
}

impl Pin {
    /// Returns whether this pin belongs to `port`.
    pub const fn is_on(self, port: Port) -> bool {
        self.port as u8 == port as u8
    }
}

/// A board signal and the pin that carries it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Signal {
    /// Net name in the td-deflect schematic.
    pub net: &'static str,
    /// Pin the firmware uses for this net.
    pub pin: Pin,
}

impl Signal {
    const fn new(net: &'static str, port: Port, index: u8) -> Self {
        Self {
            net,
            pin: Pin { port, index },
        }
    }
}

/// Odd/even field output of the LMH1980 sync separator, an input.
pub const FIELD_ODD_EVEN: Signal = Signal::new("SEP_OE", Port::E, 0);

/// Blank gate of the LM1205 video amplifier, an output.
///
/// [`crate::blanking`] defines the level that blanks the video.
pub const VIDEO_BLANK: Signal = Signal::new("LM1205_BLANK", Port::E, 7);

/// Drive signal for the flyback switch on td-hv, an output of TIM4 channel 1.
///
/// A high level turns the switch on. [`crate::eht`] sets its timing.
pub const EHT_PWM: Signal = Signal::new("EHT_PWM", Port::B, 6);

/// Trip report from td-hv, an input. A low level reports a trip.
///
/// [`crate::eht::Drive`] acts on it.
pub const HV_PROTECT: Signal = Signal::new("HV_PROTECT", Port::B, 5);

/// Beam current signal from td-hv, an analog input on channel 13 of ADC2.
///
/// [`crate::beam`] converts its level.
pub const BEAM_CURRENT: Signal = Signal::new("BEAM_CURRENT", Port::A, 5);

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_pin_is_on_its_own_port_only() {
        let pin = Pin {
            port: Port::E,
            index: 7,
        };

        assert!(pin.is_on(Port::E));
        assert!(!pin.is_on(Port::C));
    }
}
