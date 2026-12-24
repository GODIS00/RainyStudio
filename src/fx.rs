//! The keys, the effects with their settings, and the engine that draws the preview.
//!
//! The engine is the code of the firmware itself (firmware/mix.c), so the picture on the
//! screen and the one on the keyboard come from the same lines.
use std::sync::{LazyLock, Mutex, PoisonError};
use std::time::{SystemTime, UNIX_EPOCH};

pub const N: usize = 81;
/// 16 bands of sound, the bass, the loudness, the load of the processor and of the memory
pub const LEVELS: usize = 20;
pub type Rgb = [u8; 3];
pub type Frame = [Rgb; N];

/// LED order of the ANSI matrix. Sizes and gaps are in key units.
const ROWS: [&str; 6] = [
    "Esc F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 Del Home",
    "` 1 2 3 4 5 6 7 8 9 0 - = Backspace End",
    "Tab Q W E R T Y U I O P [ ] \\ PgUp",
    "Caps A S D F G H J K L ; ' Enter PgDn",
    "Shift Z X C V B N M , . / Shift ↑",
    "Ctrl Win Alt Space Fn Ctrl ← ↓ →",
];

pub struct Key {
    pub label: &'static str,
    pub x: f32,
    pub y: f32,
    pub w: f32,
}

pub static KEYS: LazyLock<Vec<Key>> = LazyLock::new(|| {
    let mut keys = Vec::with_capacity(N);
    for (row, labels) in ROWS.iter().enumerate() {
        let y = row as f32 + if row > 0 { 0.27 } else { 0.0 };
        let mut x = 0.0;
        for label in labels.split(' ') {
            let i = keys.len();
            x += match i {
                1 => 0.5,
                5 | 9 | 13 => 0.3,
                29 | 44 | 58 => 0.4,
                71 => 0.25,
                78 => 1.25,
                _ => 0.0,
            };
            let w = match i {
                28 => 2.0,
                30 | 43 => 1.5,
                45 | 70 => 1.75,
                57 | 59 => 2.25,
                72..=74 => 1.25,
                75 => 6.25,
                _ => 1.0,
            };
            keys.push(Key { label, x, y, w });
            x += w;
        }
    }
    keys
});

#[derive(Debug)]
pub enum Kind {
    /// From, to, unit
    Slider(i32, i32, &'static str),
    Toggle,
    Choice(&'static [&'static str]),
}

#[derive(Debug)]
pub struct Param {
    pub key: &'static str,
    pub label: &'static str,
    pub start: i32,
    pub kind: Kind,
}

impl Param {
    pub fn check(&self, value: i32) -> i32 {
        match self.kind {
            Kind::Slider(lo, hi, _) => value.clamp(lo, hi),
            Kind::Toggle => i32::from(value != 0),
            Kind::Choice(options) => value.rem_euclid(options.len() as i32),
        }
    }
}

#[derive(Debug)]
pub struct Effect {
    pub id: &'static str,
    /// Its place in the list of firmware/mix.c
    pub number: u8,
    pub name: &'static str,
    pub group: usize,
    pub about: &'static str,
    /// Empty when the effect picks its colours itself
    pub palette: &'static [Rgb],
    /// Hard flashes: no gliding between frames
    pub sharp: bool,
    pub reactive: bool,
    pub params: &'static [Param],
}

impl PartialEq for Effect {
    fn eq(&self, other: &Self) -> bool {
        self.id == other.id
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Values {
    /// In the order of the effect's params
    pub numbers: Vec<i32>,
    pub stops: Vec<Rgb>,
}

const LOAD: u8 = 35;
const GARLAND: u8 = 36;

impl Effect {
    pub fn defaults(&self) -> Values {
        Values { numbers: self.params.iter().map(|p| p.start).collect(), stops: self.palette.to_vec() }
    }

    pub fn hears(&self) -> bool {
        matches!(self.number, 32..=34 | 45)
    }

    /// The PC has to send levels while it plays.
    pub fn fed(&self) -> bool {
        self.hears() || self.number == LOAD
    }

    /// The oldest firmware that knows it
    pub fn firmware(&self) -> u8 {
        if self.number >= GARLAND { 10 } else { 8 }
    }
}

unsafe extern "C" {
    fn host_size() -> u32;
    fn host_swap(state: *mut u8);
    fn host_seed(seed: u32);
    fn host_set(blob: *const u8, length: u32) -> i32;
    fn host_frame(ticks: u32, keys: *const u8, count: u32, levels: *const u8) -> *const u8;
}

/// The C code keeps its state in one place, so the engines take turns.
static TURN: Mutex<()> = Mutex::new(());

/// Draws one mix. It holds the state of the C code while others are at work.
pub struct Engine(Vec<u8>);

impl Engine {
    pub fn new() -> Self {
        let seed = SystemTime::now().duration_since(UNIX_EPOCH).map_or(1, |t| t.subsec_nanos());
        // SAFETY: it only returns a number.
        let mut engine = Self(vec![0; unsafe { host_size() } as usize]);
        // SAFETY: see `turn`.
        engine.turn(|| unsafe { host_seed(seed) });
        engine
    }

    /// Runs C code with the state of this engine. Nobody else is in there meanwhile.
    fn turn<T>(&mut self, work: impl FnOnce() -> T) -> T {
        let _guard = TURN.lock().unwrap_or_else(PoisonError::into_inner);
        // SAFETY: the vector has the size that C asked for, and the guard keeps other callers out.
        unsafe { host_swap(self.0.as_mut_ptr()) };
        let result = work();
        // SAFETY: the same
        unsafe { host_swap(self.0.as_mut_ptr()) };
        result
    }

    /// False: the keyboard would refuse this mix as well.
    pub fn set(&mut self, blob: &[u8]) -> bool {
        // SAFETY: C copies the bytes and checks them.
        self.turn(|| unsafe { host_set(blob.as_ptr(), blob.len() as u32) != 0 })
    }

    /// The colours `seconds` after the last frame, with the keys pressed since then.
    pub fn frame(&mut self, seconds: f32, pressed: &[u8], levels: &[u8; LEVELS]) -> Frame {
        let ticks = (seconds.clamp(0.0, 0.1) * 16e6) as u32;
        // SAFETY: C reads `pressed.len()` keys and 20 levels, and returns 243 bytes that are
        // copied before anything else runs there.
        self.turn(|| unsafe {
            let picture = host_frame(ticks, pressed.as_ptr(), pressed.len() as u32, levels.as_ptr());
            *picture.cast::<Frame>()
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::effects::EFFECTS;
    use crate::mix;

    const WHITE: Frame = [[255; 3]; N];

    fn pack(effect: &'static Effect, values: &Values) -> Vec<u8> {
        mix::pack(&[mix::Layer::alone(effect, values)], &WHITE, true).unwrap()
    }

    fn bytes(hex: &str) -> Vec<u8> {
        (0..hex.len() / 2).map(|i| u8::from_str_radix(&hex[2 * i..2 * i + 2], 16).unwrap()).collect()
    }

    /// tests/golden.txt comes from the Python version (tools/effects.py).
    #[test]
    fn same_as_the_python_version() {
        let (mut engine, mut pictures) = (Engine::new(), 0);
        for line in include_str!("../tests/golden.txt").lines() {
            let [id, numbers, stops, blob, steps, picture] = line.split('|').collect::<Vec<_>>()[..] else {
                panic!("{line}")
            };
            let effect = EFFECTS.iter().find(|e| e.id == id).unwrap();
            let values = Values {
                numbers: numbers.split_whitespace().map(|v| v.parse().unwrap()).collect(),
                stops: stops.split_whitespace().map(|v| bytes(v).try_into().unwrap()).collect(),
            };
            assert_eq!(pack(effect, &values), bytes(blob), "{id}");
            if picture.is_empty() {
                continue;
            }
            let other = EFFECTS.iter().find(|e| e.id != id).unwrap();
            assert!(engine.set(&pack(other, &other.defaults()))); // so that the clock starts anew
            assert!(engine.set(&pack(effect, &values)));
            let mut frame = WHITE;
            for _ in 0..steps.parse().unwrap() {
                frame = engine.frame(0.1, &[], &[0; LEVELS]);
            }
            for (i, (ours, theirs)) in frame.iter().flatten().zip(bytes(picture)).enumerate() {
                assert!(ours.abs_diff(theirs) <= 4, "{id} {values:?} byte {i}: {ours} {theirs}");
            }
            pictures += 1;
        }
        assert_eq!(pictures, 28);
    }

    #[test]
    fn engines_do_not_disturb_each_other() {
        let run = |other: bool| {
            let (mut one, mut two) = (Engine::new(), Engine::new());
            let [a, b] = ["aurora", "plasma"].map(|id| EFFECTS.iter().find(|e| e.id == id).unwrap());
            assert!(one.set(&pack(a, &a.defaults())) && two.set(&pack(b, &b.defaults())));
            for _ in 0..20 {
                one.frame(0.05, &[], &[0; LEVELS]);
                if other {
                    two.frame(0.1, &[], &[9; LEVELS]);
                }
            }
            one.frame(0.05, &[], &[0; LEVELS])
        };
        assert_eq!(run(false), run(true));
    }

    #[test]
    fn every_effect_draws() {
        let mut engine = Engine::new();
        for effect in &EFFECTS {
            let blob = pack(effect, &effect.defaults());
            assert!(engine.set(&blob), "{}", effect.id);
            let (mut bright, mut last, mut changes) = (0, WHITE, 0);
            for n in 0..120 {
                let pressed: &[u8] = if n % 10 == 0 { &[33, 40] } else { &[] };
                let levels = [if n % 20 < 10 { 230 } else { 40 }; LEVELS];
                let frame = engine.frame(0.033, pressed, &levels);
                bright = bright.max(frame.iter().flatten().copied().max().unwrap());
                changes += usize::from(frame != last);
                last = frame;
            }
            assert!(bright > 100, "{} is dark: {bright}", effect.id);
            assert!(changes > 5, "{} stands still", effect.id);
        }
        assert!(!engine.set(&[1, 1, 0, 0]));
    }
}
