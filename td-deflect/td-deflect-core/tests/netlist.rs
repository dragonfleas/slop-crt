//! Checks the firmware pin map against the KiCad board files in this repository.
//!
//! The firmware once read the odd/even field flag from PC15 and drove fault
//! blanking on PC14, while the board routes those nets to PE0 and PE7. These
//! tests read the netlists from the `.kicad_pcb` files, so a pin map that
//! drifts from the board fails here.

use std::fs;
use std::path::PathBuf;

use td_deflect_core::blanking;
use td_deflect_core::pins::{self, Pin, Port, Signal};

const DEFLECT_BOARD: &str = "../td-deflect.kicad_pcb";
const RGB_BOARD: &str = "../../td-rgbinput-lm1205/td-rgbinput-lm1205.kicad_pcb";

/// A node of a KiCad s-expression file.
enum Sexp {
    Atom(String),
    List(Vec<Sexp>),
}

impl Sexp {
    fn parse(text: &str) -> Sexp {
        let mut stack: Vec<Vec<Sexp>> = vec![Vec::new()];
        let mut chars = text.chars().peekable();
        while let Some(c) = chars.next() {
            match c {
                '(' => stack.push(Vec::new()),
                ')' => {
                    let list = stack.pop().expect("unbalanced ')'");
                    stack
                        .last_mut()
                        .expect("unbalanced ')'")
                        .push(Sexp::List(list));
                }
                '"' => {
                    let mut atom = String::new();
                    while let Some(c) = chars.next() {
                        match c {
                            '"' => break,
                            '\\' => atom.extend(chars.next()),
                            _ => atom.push(c),
                        }
                    }
                    stack
                        .last_mut()
                        .expect("atom outside a list")
                        .push(Sexp::Atom(atom));
                }
                c if c.is_whitespace() => {}
                _ => {
                    let mut atom = String::from(c);
                    while let Some(&next) = chars.peek() {
                        if next.is_whitespace() || next == '(' || next == ')' {
                            break;
                        }
                        atom.push(next);
                        chars.next();
                    }
                    stack
                        .last_mut()
                        .expect("atom outside a list")
                        .push(Sexp::Atom(atom));
                }
            }
        }
        let mut root = stack.pop().expect("empty file");
        assert!(stack.is_empty(), "unbalanced '('");
        root.pop().expect("empty file")
    }

    fn items(&self) -> &[Sexp] {
        match self {
            Sexp::List(items) => items,
            Sexp::Atom(_) => &[],
        }
    }

    fn atom(&self) -> Option<&str> {
        match self {
            Sexp::Atom(text) => Some(text),
            Sexp::List(_) => None,
        }
    }

    /// Child lists whose first element is `name`.
    fn children<'a>(&'a self, name: &'a str) -> impl Iterator<Item = &'a Sexp> {
        self.items()
            .iter()
            .filter(move |child| child.items().first().and_then(Sexp::atom) == Some(name))
    }

    /// Last atom of the first child list named `name`, such as the net name
    /// in `(net 19 "SEP_OE")`.
    fn last_atom_of(&self, name: &str) -> Option<String> {
        let child = self.children(name).next()?;
        child.items().last()?.atom().map(str::to_owned)
    }
}

struct Pad {
    net: Option<String>,
    function: Option<String>,
}

struct Footprint {
    reference: String,
    value: String,
    pads: Vec<Pad>,
}

impl Footprint {
    fn has_pad_on(&self, net: &str) -> bool {
        self.pads.iter().any(|pad| pad.net.as_deref() == Some(net))
    }
}

fn load_board(relative_path: &str) -> Vec<Footprint> {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(relative_path);
    let text = fs::read_to_string(&path)
        .unwrap_or_else(|error| panic!("cannot read {}: {error}", path.display()));
    let board = Sexp::parse(&text);
    let footprints: Vec<Footprint> = board
        .children("footprint")
        .map(|footprint| {
            let property = |name: &str| {
                footprint
                    .children("property")
                    .find(|property| property.items().get(1).and_then(Sexp::atom) == Some(name))
                    .and_then(|property| property.items().get(2)?.atom())
                    .unwrap_or_default()
                    .to_owned()
            };
            Footprint {
                reference: property("Reference"),
                value: property("Value"),
                pads: footprint
                    .children("pad")
                    .map(|pad| Pad {
                        net: pad.last_atom_of("net"),
                        function: pad.last_atom_of("pinfunction"),
                    })
                    .collect(),
            }
        })
        .collect();
    assert!(
        !footprints.is_empty(),
        "no footprints in {}",
        path.display()
    );
    footprints
}

/// Parses a pad function such as `PE7` into a pin.
fn parse_pin(function: &str) -> Option<Pin> {
    let mut chars = function.chars();
    if chars.next()? != 'P' {
        return None;
    }
    let port = match chars.next()? {
        'A' => Port::A,
        'B' => Port::B,
        'C' => Port::C,
        'D' => Port::D,
        'E' => Port::E,
        'F' => Port::F,
        'G' => Port::G,
        _ => return None,
    };
    let index = chars.as_str().parse().ok()?;
    Some(Pin { port, index })
}

/// Returns the microcontroller pin the td-deflect board routes `net` to.
fn board_pin_for(net: &str) -> Pin {
    let board = load_board(DEFLECT_BOARD);
    let mcu = board
        .iter()
        .find(|footprint| footprint.value.starts_with("STM32G474"))
        .expect("no STM32G474 on the td-deflect board");
    let pins: Vec<Pin> = mcu
        .pads
        .iter()
        .filter(|pad| pad.net.as_deref() == Some(net))
        .map(|pad| {
            let function = pad.function.as_deref().unwrap_or_default();
            parse_pin(function)
                .unwrap_or_else(|| panic!("net {net} is on a non-GPIO pad {function:?}"))
        })
        .collect();
    assert_eq!(
        pins.len(),
        1,
        "net {net} should reach one microcontroller pin"
    );
    pins[0]
}

fn assert_matches_board(signal: Signal) {
    assert_eq!(
        signal.pin,
        board_pin_for(signal.net),
        "firmware pin for net {} differs from the board",
        signal.net
    );
}

#[test]
fn field_odd_even_pin_matches_the_board() {
    assert_matches_board(pins::FIELD_ODD_EVEN);
}

#[test]
fn video_blank_pin_matches_the_board() {
    assert_matches_board(pins::VIDEO_BLANK);
}

#[test]
fn eht_pwm_pin_matches_the_board() {
    assert_matches_board(pins::EHT_PWM);
}

#[test]
fn hv_protect_pin_matches_the_board() {
    assert_matches_board(pins::HV_PROTECT);
}

#[test]
fn beam_current_pin_matches_the_board() {
    assert_matches_board(pins::BEAM_CURRENT);
}

#[test]
fn field_odd_even_net_comes_from_the_sync_separator_field_output() {
    let board = load_board(RGB_BOARD);

    let driven_by_field_output = board
        .iter()
        .filter(|footprint| footprint.value == "LMH1980")
        .flat_map(|footprint| &footprint.pads)
        .any(|pad| {
            pad.function.as_deref() == Some("OEOUT")
                && pad.net.as_deref() == Some(pins::FIELD_ODD_EVEN.net)
        });

    assert!(driven_by_field_output);
}

#[test]
fn blanked_level_matches_the_blank_gate_polarity() {
    let board = load_board(RGB_BOARD);
    let gate = board
        .iter()
        .filter(|footprint| footprint.value == "LM1205")
        .flat_map(|footprint| &footprint.pads)
        .find(|pad| {
            pad.function
                .as_deref()
                .is_some_and(|f| f.contains("BLANK_GATE"))
        })
        .expect("no blank gate pad on the LM1205");
    // KiCad writes an active-low pin name as `~{NAME}`.
    let gate_is_active_low = gate
        .function
        .as_deref()
        .is_some_and(|f| f.starts_with("~{"));
    let gate_net = gate.net.as_deref().expect("blank gate is not connected");

    // The only part between the blank net and the gate is a series resistor,
    // so the level the microcontroller drives reaches the gate uninverted.
    let links: Vec<&Footprint> = board
        .iter()
        .filter(|footprint| {
            footprint.has_pad_on(pins::VIDEO_BLANK.net) && footprint.has_pad_on(gate_net)
        })
        .collect();

    assert_eq!(
        links.len(),
        1,
        "expected one part between blank net and gate"
    );
    assert!(
        links[0].reference.starts_with('R'),
        "link is {}",
        links[0].reference
    );
    assert_eq!(links[0].pads.len(), 2);
    assert_eq!(blanking::BLANKED_LEVEL, !gate_is_active_low);
}
