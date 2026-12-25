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

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Pin {
    pub port: Port,
    pub index: u8,
}

impl Pin {
    pub const fn is_on(self, port: Port) -> bool {
        self.port as u8 == port as u8
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Signal {
    pub net: &'static str,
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

pub const FIELD_ODD_EVEN: Signal = Signal::new("SEP_OE", Port::E, 0);

pub const VIDEO_BLANK: Signal = Signal::new("LM1205_BLANK", Port::E, 7);

pub const EHT_PWM: Signal = Signal::new("EHT_PWM", Port::B, 6);

pub const HV_PROTECT: Signal = Signal::new("HV_PROTECT", Port::B, 5);

pub const BEAM_CURRENT: Signal = Signal::new("BEAM_CURRENT", Port::A, 5);

pub const HV_HI: Signal = Signal::new("HV_HI", Port::B, 14);

pub const HV_LO: Signal = Signal::new("HV_LO", Port::B, 15);

pub const EHT_VOLTAGE_DIVIDER: Signal = Signal::new("EHT_VOLTAGE_DIVIDER", Port::A, 3);

pub const EHT_TERTIARY_WINDING: Signal = Signal::new("EHT_TERTIARY_WINDING", Port::B, 1);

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
