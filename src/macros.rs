//! Macros: their steps, the bytes the keyboard keeps, and the copy on this PC.
//!
//! The factory firmware plays 16 macros out of 512 bytes, one after another, each ended by a
//! zero. The program plays up to 12 more, started by F13 to F24.
use std::fs;
use std::io::{self, ErrorKind};
use std::ops::Range;
use std::path::{Path, PathBuf};

use serde_json::{Value, json};

use crate::codes::CATALOG;
use crate::lang::tr;
use crate::config::{folder, put};
use crate::fx::N;
use crate::keys::{Layers, combo};

const SLOTS: usize = 16;
pub const SIZE: usize = 512;
/// Every macro is ended by a zero, an empty one too.
pub const ROOM: usize = SIZE - SLOTS;
/// The keycode of macro 1 in the keyboard
const FIRST: u16 = 0x7702;
/// F13 to F24 start the macros of the program.
pub const TRIGGERS: Range<u16> = 0x68..0x74;
pub const PAUSE: u32 = 60000;
const BAD: &str = "Такой шаг для макроса не подходит";
/// Macros on this PC, and the bytes their file may have
const LIMIT: usize = 200;
const FILE: usize = 4 * 1024 * 1024;
const STEPS: usize = 500;
pub const LETTERS: usize = 2000;
pub const NAME: usize = 48;
const SHIFT: u8 = 0xE1;
pub const MODS: Range<u8> = 0xE0..0xE8;
pub const MEDIA: Range<u8> = 0xA8..0xAF;
const UNKNOWN: &str = "Этот макрос записан другой программой, его шаги неизвестны";

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Button {
    Left,
    Right,
    Middle,
    Back,
    Forward,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Act {
    Click,
    Down,
    Up,
}

pub const BUTTONS: [(Button, &str); 5] =
    [(Button::Left, "left"), (Button::Right, "right"), (Button::Middle, "middle"), (Button::Back, "back"), (Button::Forward, "forward")];
const ACTS: [(Act, &str); 3] = [(Act::Click, "click"), (Act::Down, "down"), (Act::Up, "up")];

#[derive(Clone, Debug, PartialEq)]
pub enum Step {
    /// A press, together with the held keys: bits, 1 is Ctrl, 2 Shift, 4 Alt, 8 Win
    Key(u8, u8),
    Down(u8),
    Up(u8),
    Pause(u32),
    Text(String),
    Mouse(Button, Act),
    Wheel(i32),
    Run(String),
}

/// Can a macro press this key?
pub fn usable(code: u16) -> bool {
    let place = (4..0x74).contains(&code) || u8::try_from(code).is_ok_and(|c| MODS.contains(&c) || MEDIA.contains(&c));
    place && CATALOG.iter().any(|(_, entries)| entries.iter().any(|(c, _)| *c == code))
}

impl Step {
    /// Steps come from a file or from another program.
    fn fits(&self) -> bool {
        match self {
            Self::Key(code, mods) => usable((*code).into()) && *mods < 16,
            Self::Down(code) | Self::Up(code) => usable((*code).into()),
            Self::Pause(ms) => (1..=PAUSE).contains(ms),
            Self::Wheel(by) => *by != 0 && (-100..=100).contains(by),
            Self::Mouse(..) => true,
            Self::Text(text) => {
                !text.is_empty() && text.chars().count() <= LETTERS && text.chars().all(|c| c >= ' ' || c == '\n' || c == '\t')
            }
            Self::Run(target) => {
                // A program by its full path, or a page. Nothing else gets started.
                let page = target.strip_prefix("https://").or_else(|| target.strip_prefix("http://"));
                let page = page.is_some_and(|rest| !rest.is_empty() && !rest.contains(char::is_whitespace));
                let mut path = target.chars();
                let path = path.next().is_some_and(|c| c.is_ascii_alphabetic())
                    && path.as_str().strip_prefix(":\\").is_some_and(|rest| !rest.is_empty() && rest.chars().all(|c| c >= ' '));
                target.chars().count() <= 1000 && (page || path)
            }
        }
    }

    fn read(data: &Value) -> Option<Self> {
        let code = || data["code"].as_u64().and_then(|n| u8::try_from(n).ok());
        let words = |name: &str| data[name].as_str().map(str::to_owned);
        let step = match data["do"].as_str()? {
            "key" => Self::Key(code()?, data["mods"].as_u64()?.try_into().ok()?),
            "down" => Self::Down(code()?),
            "up" => Self::Up(code()?),
            "pause" => Self::Pause(data["ms"].as_u64()?.try_into().ok()?),
            "text" => Self::Text(words("text")?),
            "mouse" => Self::Mouse(
                BUTTONS.iter().find(|(_, name)| data["button"] == *name)?.0,
                ACTS.iter().find(|(_, name)| data["act"] == *name)?.0,
            ),
            "wheel" => Self::Wheel(data["by"].as_i64()?.try_into().ok()?),
            "run" => Self::Run(words("target")?),
            _ => return None,
        };
        step.fits().then_some(step)
    }

    fn json(&self) -> Value {
        let named = |list: &[(Button, &'static str)], button: Button| list.iter().find(|(b, _)| *b == button).map(|(_, name)| *name);
        match self {
            Self::Key(code, mods) => json!({ "do": "key", "code": code, "mods": mods }),
            Self::Down(code) => json!({ "do": "down", "code": code }),
            Self::Up(code) => json!({ "do": "up", "code": code }),
            Self::Pause(ms) => json!({ "do": "pause", "ms": ms }),
            Self::Text(text) => json!({ "do": "text", "text": text }),
            Self::Mouse(button, act) => {
                let act = ACTS.iter().find(|(a, _)| a == act).map(|(_, name)| *name);
                json!({ "do": "mouse", "button": named(&BUTTONS, *button), "act": act })
            }
            Self::Wheel(by) => json!({ "do": "wheel", "by": by }),
            Self::Run(target) => json!({ "do": "run", "target": target }),
        }
    }

    /// The key it is about
    fn code(&self) -> Option<u8> {
        match self {
            Self::Key(code, _) | Self::Down(code) | Self::Up(code) => Some(*code),
            _ => None,
        }
    }
}

/// The player types only these when they come as plain bytes.
fn raw_sign(sign: char) -> bool {
    sign.is_ascii_alphanumeric() || sign == ' '
}

/// Other signs by their place on a US keyboard: the key, and is it with Shift
fn sign_key(sign: char) -> Option<(u8, bool)> {
    match sign {
        '\n' => return Some((0x28, false)),
        '\t' => return Some((0x2B, false)),
        _ => {}
    }
    [("1234567890", "!@#$%^&*()", 0x1E), ("-=[]\\", "_+{}|", 0x2D), (";'`,./", ":\"~<>?", 0x33)].iter().find_map(|(plain, shifted, code)| {
        let at = |signs: &str| signs.chars().position(|c| c == sign).map(|n| code + n as u8);
        at(plain).map(|code| (code, false)).or_else(|| at(shifted).map(|code| (code, true)))
    })
}

/// Bytes for the player in the keyboard. Whatever is still down at the end is let go.
/// None: it can not do one of the steps.
fn encode(steps: &[Step]) -> Option<Vec<u8>> {
    const TAP: u8 = 1;
    const DOWN: u8 = 2;
    const UP: u8 = 3;
    fn release(out: &mut Vec<u8>, held: &mut Vec<u8>, code: u8) {
        out.extend([1, UP, code]);
        if let Some(n) = held.iter().position(|c| *c == code) {
            held.remove(n);
        }
    }
    let (mut out, mut held) = (Vec::new(), Vec::new());
    for step in steps {
        match step {
            Step::Key(code, mods) => {
                let mods: Vec<u8> = MODS.enumerate().filter(|(bit, c)| *bit < 4 && mods >> bit & 1 != 0 && !held.contains(c)).map(|(_, c)| c).collect();
                for code in &mods {
                    out.extend([1, DOWN, *code]);
                    held.push(*code);
                }
                out.extend([1, TAP, *code]);
                for code in mods.iter().rev() {
                    release(&mut out, &mut held, *code);
                }
            }
            Step::Down(code) => {
                out.extend([1, DOWN, *code]);
                held.push(*code);
            }
            Step::Up(code) => release(&mut out, &mut held, *code),
            Step::Pause(ms) => {
                out.extend([1, 4]);
                out.extend(format!("{ms}|").bytes());
            }
            Step::Text(text) => {
                let mut shifted = false;
                for sign in text.chars().map(Some).chain([None]) {
                    let (code, shift) = match sign {
                        Some(sign) if !raw_sign(sign) => sign_key(sign).map(|(code, shift)| (Some(code), shift))?,
                        _ => (None, false),
                    };
                    if shift != shifted && !held.contains(&SHIFT) {
                        // a Shift of the macro itself stays down
                        out.extend([1, if shift { DOWN } else { UP }, SHIFT]);
                        shifted = shift;
                    }
                    match (code, sign) {
                        (Some(code), _) => out.extend([1, TAP, code]),
                        (None, Some(sign)) => out.push(sign as u8),
                        _ => {}
                    }
                }
            }
            Step::Mouse(..) | Step::Wheel(_) | Step::Run(_) => return None,
        }
    }
    for code in held.clone().into_iter().rev() {
        release(&mut out, &mut held, code);
    }
    Some(out)
}

/// The steps in a macro of the keyboard. None: this one was not made by VIA.
fn decode(data: &[u8]) -> Option<Vec<Step>> {
    let (mut steps, mut at) = (Vec::new(), 0);
    while at < data.len() {
        if data[at] != 1 {
            let sign = char::from(data[at]);
            if !matches!(sign, '\n' | '\t' | ' '..='~') {
                return None;
            }
            if let Some(Step::Text(text)) = steps.last_mut() {
                text.push(sign);
            } else {
                steps.push(Step::Text(sign.into()));
            }
            at += 1;
            continue;
        }
        let kind = *data.get(at + 1)?;
        if kind == 4 {
            let end = at + data[at..].iter().position(|b| *b == b'|')?;
            let digits = std::str::from_utf8(data.get(at + 2..end)?).ok()?;
            if digits.is_empty() || digits.len() > 5 || !digits.bytes().all(|b| b.is_ascii_digit()) {
                return None;
            }
            match digits.parse::<u32>().ok()? {
                0 => {}
                ms => steps.push(Step::Pause(ms.min(PAUSE))),
            }
            at = end + 1;
            continue;
        }
        let code = *data.get(at + 2)?;
        let step = match kind {
            1 => Step::Key(code, 0),
            2 => Step::Down(code),
            3 => Step::Up(code),
            _ => return None,
        };
        steps.push(Some(step).filter(Step::fits)?);
        at += 3;
    }
    Some(combine(steps))
}

/// Ctrl down, C, Ctrl up is one step: Ctrl+C. With two keys in between it stays as it is:
/// Alt+Tab twice is not the same as Tab twice while Alt is held.
pub fn combine(steps: impl IntoIterator<Item = Step>) -> Vec<Step> {
    let mut out: Vec<Step> = Vec::new();
    for step in steps {
        let up = matches!(step, Step::Up(_));
        out.push(step);
        let mut size = 1;
        while up && out.len() > 2 * size && size <= 4 {
            let start = out.len() - 2 * size - 1;
            let (downs, rest) = out[start..].split_at(size);
            let bits: Vec<u8> = downs.iter().filter_map(|s| if let Step::Down(c @ 0xE0..=0xE3) = s { Some(c - 0xE0) } else { None }).collect();
            let sorted = bits.len() == size && bits.windows(2).all(|pair| pair[0] < pair[1]);
            let ups = rest[1..].iter().rev().zip(downs).all(|(up, down)| matches!(up, Step::Up(_)) && up.code() == down.code());
            let nested = start > 0 && matches!(out[start - 1], Step::Down(c) if MODS.contains(&c));
            match rest[0] {
                Step::Key(code, 0) if sorted && ups && !nested && !MODS.contains(&code) => {
                    out.truncate(start);
                    out.push(Step::Key(code, bits.iter().map(|bit| 1 << bit).sum()));
                    break;
                }
                _ => size += 1,
            }
        }
    }
    out
}

/// About how long the keyboard plays it over the cable, in ms
pub fn length(steps: &[Step]) -> u32 {
    let one = |step: &Step| match step {
        Step::Key(_, mods) => 16 + 16 * mods.count_ones(),
        Step::Down(_) | Step::Up(_) => 8,
        Step::Pause(ms) => *ms,
        Step::Text(text) => 16 * text.chars().count() as u32,
        _ => 0,
    };
    steps.iter().map(one).sum()
}

/// Keys that are down during a pause: long enough to be cut off by another macro
fn held(steps: &[Step]) -> Vec<u8> {
    let (mut down, mut found) = (Vec::new(), Vec::new());
    for step in steps {
        match step {
            Step::Down(code) => down.push(*code),
            Step::Up(code) => {
                if let Some(n) = down.iter().position(|c| c == code) {
                    down.remove(n);
                }
            }
            Step::Pause(_) => found.extend(&down),
            _ => {}
        }
    }
    found
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Place {
    Board,
    Pc,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Repeat {
    Once,
    Times,
    Hold,
    Toggle,
}

pub const REPEATS: [(Repeat, &str); 4] = [(Repeat::Once, "once"), (Repeat::Times, "times"), (Repeat::Hold, "hold"), (Repeat::Toggle, "toggle")];

/// Who plays the macro with this code
pub fn place_of(code: u16) -> Option<Place> {
    if (FIRST..FIRST + SLOTS as u16).contains(&code) {
        Some(Place::Board)
    } else {
        TRIGGERS.contains(&code).then_some(Place::Pc)
    }
}

fn slot(code: u16) -> Option<usize> {
    (place_of(code) == Some(Place::Board)).then(|| usize::from(code - FIRST))
}

#[derive(Clone, Debug, PartialEq)]
pub struct Macro {
    pub id: i64,
    pub name: String,
    pub place: Place,
    /// The keycode that starts it
    pub code: Option<u16>,
    /// The code a write that has not been confirmed gives it
    pub next: Option<u16>,
    pub steps: Vec<Step>,
    pub repeat: Repeat,
    pub count: u32,
    pub gap: u32,
    /// The bytes another program wrote
    pub raw: Option<Vec<u8>>,
}

impl Macro {
    pub fn new(id: i64, name: String) -> Self {
        Self { id, name, place: Place::Board, code: None, next: None, steps: Vec::new(), repeat: Repeat::Once, count: 2, gap: 50, raw: None }
    }

    /// There is something to play.
    pub fn filled(&self) -> bool {
        !self.steps.is_empty() || self.raw.is_some()
    }

    /// Another program wrote it, and nobody here can read its steps.
    pub fn sealed(&self) -> bool {
        self.raw.is_some() && self.steps.is_empty()
    }

    /// Its key can not simply be forgotten: the keyboard knows of it.
    pub fn rooted(&self) -> bool {
        self.code.is_some() || self.next.is_some()
    }

    fn settled(&self) -> bool {
        self.code.is_some_and(|code| place_of(code) == Some(self.place))
    }

    fn onboard(&self) -> bool {
        self.place == Place::Board && self.filled()
    }

    /// Why the macro cannot live there
    fn obstacle(&self, place: Place) -> Option<&'static str> {
        if place == Place::Pc {
            let own = self.steps.iter().filter_map(Step::code).any(|code| TRIGGERS.contains(&code.into()));
            return own.then_some("Клавиши F13–F24 запускают макросы программы, поэтому нажимать их она не может");
        }
        if self.repeat != Repeat::Once {
            return Some("Повторять макрос умеет только программа");
        }
        self.steps.iter().find_map(|step| match step {
            Step::Mouse(..) | Step::Wheel(_) | Step::Run(_) => Some("Мышь, программы и сайты доступны только через программу"),
            Step::Text(text) if !text.chars().all(|c| raw_sign(c) || sign_key(c).is_some()) => {
                Some("Клавиатура печатает только латинские буквы, цифры и знаки")
            }
            step if step.code().is_some_and(|code| MEDIA.contains(&code)) => Some("Мультимедийные клавиши доступны только через программу"),
            _ => None,
        })
    }

    /// A macro from a file, without its number and code
    fn read(data: &Value) -> Option<Self> {
        let name = data["name"].as_str().filter(|name| (1..=NAME).contains(&name.chars().count()))?;
        let number = |key: &str, range: std::ops::RangeInclusive<u64>| data[key].as_u64().filter(|n| range.contains(n)).map(|n| n as u32);
        let steps = data["steps"].as_array().filter(|steps| steps.len() <= STEPS)?;
        let mut item = Self {
            place: match data["place"].as_str()? {
                "board" => Place::Board,
                "pc" => Place::Pc,
                _ => return None,
            },
            steps: steps.iter().map(Step::read).collect::<Option<_>>()?,
            repeat: REPEATS.iter().find(|(_, name)| data["repeat"] == *name)?.0,
            count: number("count", 2..=999)?,
            gap: number("gap", 10..=PAUSE.into())?,
            ..Self::new(0, name.into())
        };
        if let Some(raw) = data.get("raw") {
            item.raw = Some(unhex(raw)?);
            if item.raw.iter().flatten().any(|b| *b == 0) || item.place != Place::Board || item.repeat != Repeat::Once {
                return None;
            }
        } else if item.obstacle(item.place).is_some() {
            return None;
        }
        Some(item)
    }

    /// What it does, without what it is on this keyboard
    fn json(&self) -> Value {
        json!({
            "name": self.name, "place": if self.place == Place::Board { "board" } else { "pc" },
            "steps": self.steps.iter().map(Step::json).collect::<Vec<_>>(),
            "repeat": REPEATS.iter().find(|(r, _)| *r == self.repeat).map(|(_, name)| *name), "count": self.count, "gap": self.gap,
        })
    }
}

fn hex(data: &[u8]) -> String {
    data.iter().map(|b| format!("{b:02x}")).collect()
}

fn unhex(data: &Value) -> Option<Vec<u8>> {
    let text = data.as_str().filter(|text| text.len() % 2 == 0 && text.bytes().all(|b| b.is_ascii_hexdigit()))?;
    (0..text.len()).step_by(2).map(|n| u8::from_str_radix(&text[n..n + 2], 16).ok()).collect()
}

/// What the keyboard keeps, macro by macro. Without a zero in the last byte that is nothing:
/// it never had a macro, or a write broke off half way.
fn split(raw: &[u8]) -> Vec<Vec<u8>> {
    let mut parts: Vec<Vec<u8>> =
        if raw.last() == Some(&0) { raw.split(|b| *b == 0).take(SLOTS).map(<[u8]>::to_vec).collect() } else { Vec::new() };
    parts.resize(SLOTS, Vec::new());
    parts
}

fn join(parts: &[Vec<u8>]) -> Vec<u8> {
    let mut raw = parts.join(&0);
    raw.resize(SIZE, 0);
    raw
}

/// Everything one write has to do
#[derive(Clone, Debug, PartialEq)]
pub struct Plan {
    /// The memory for macros as it was seen, and as it shall be
    pub expected: Vec<u8>,
    pub image: Vec<u8>,
    codes: Vec<(i64, Option<u16>)>,
    remove: Option<i64>,
    /// Keys that change: layer, key, old and new code
    pub keys: Vec<(u8, usize, u16, u16)>,
}

/// What else a write shall change
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Wish {
    Nothing,
    /// This key of this layer starts the macro.
    Assign(i64, usize, usize),
    /// This key starts none any more.
    Clear(usize, usize),
    Remove(i64),
}

#[derive(Default)]
pub struct Store {
    path: Option<PathBuf>,
    pub items: Vec<Macro>,
    /// The keyboard's memory as it was seen last, and as a write that has not been confirmed
    /// would leave it
    sent: Vec<u8>,
    planned: Vec<u8>,
    /// The file could not be understood and was put aside.
    pub broken: bool,
    /// It could not even be read: never write over it.
    blocked: Option<String>,
}

/// The bytes the keyboard gets for one of the macros
fn bytes_of(items: &[Macro], m: &Macro) -> Vec<u8> {
    if let Some(raw) = &m.raw {
        return raw.clone();
    }
    let others = items.iter().filter(|o| o.id != m.id && o.place == Place::Board);
    let mut loose: Vec<u8> = others.flat_map(|o| held(&o.steps)).collect();
    loose.sort_unstable();
    loose.dedup();
    let mut bytes: Vec<u8> = loose.into_iter().flat_map(|code| [1, 3, code]).collect();
    bytes.extend(encode(&m.steps).unwrap_or_default());
    bytes
}

/// What the memory has to hold, macro by macro
fn parts(items: &[Macro], code: impl Fn(&Macro) -> Option<u16>, raw: &[u8]) -> Vec<Vec<u8>> {
    let mut parts = vec![Vec::new(); SLOTS];
    for m in items {
        let Some(n) = code(m).and_then(slot) else { continue };
        if m.place == Place::Pc {
            parts[n] = split(raw).swap_remove(n); // the program has no key for it yet
        } else if m.filled() {
            parts[n] = bytes_of(items, m);
        }
    }
    parts
}

impl Store {
    /// The first time it takes over the macros of the Python version.
    pub fn load() -> Self {
        let Some(own) = folder().map(|p| p.join("macros.json")) else {
            return Self { blocked: Some("LOCALAPPDATA".into()), ..Self::default() };
        };
        let python = own.parent().and_then(Path::parent).map(|p| p.to_path_buf().join("macros.json"));
        let mut store = Self::open(own.clone());
        if !own.exists() && !store.broken && store.blocked.is_none()
            && let Some(Ok(text)) = python.map(fs::read_to_string)
            && let Some((items, sent, planned)) = Self::read(&text)
        {
            (store.items, store.sent, store.planned) = (items, sent, planned);
            let _ = store.save();
        }
        store
    }

    pub fn open(path: PathBuf) -> Self {
        let mut store = Self { path: Some(path.clone()), ..Self::default() };
        let text = match fs::read(&path) {
            Ok(text) => text,
            Err(error) if error.kind() == ErrorKind::NotFound => return store,
            Err(error) => {
                store.blocked = Some(error.to_string());
                return store;
            }
        };
        match std::str::from_utf8(&text).ok().filter(|text| text.len() <= FILE).and_then(Self::read) {
            Some((items, sent, planned)) => (store.items, store.sent, store.planned) = (items, sent, planned),
            None => match put_aside(&path) {
                Ok(()) => store.broken = true,
                Err(error) => store.blocked = Some(error.to_string()),
            },
        }
        store
    }

    fn read(text: &str) -> Option<(Vec<Macro>, Vec<u8>, Vec<u8>)> {
        let data: Value = serde_json::from_str(text).ok()?;
        let list = data["macros"].as_array().filter(|list| data["version"] == 1 && list.len() <= 5 * LIMIT)?;
        let sent = unhex(&data["sent"])?;
        let planned = data.get("planned").map_or(Some(Vec::new()), unhex)?;
        if ![&sent, &planned].iter().all(|memory| [0, SIZE].contains(&memory.len())) {
            return None;
        }
        let (mut items, mut seen): (Vec<Macro>, Vec<u16>) = (Vec::new(), Vec::new());
        for item in list {
            let code = |name: &str| match item.get(name) {
                None | Some(Value::Null) => Some(None),
                Some(code) => code.as_u64().and_then(|c| u16::try_from(c).ok()).filter(|c| place_of(*c).is_some()).map(Some),
            };
            let (now, next) = (code("code")?, code("next")?);
            let m = Macro { id: item["id"].as_i64()?, code: now, next, ..Macro::read(item)? };
            let taken: Vec<u16> = now.into_iter().chain(next.filter(|next| Some(*next) != now)).collect();
            if items.iter().any(|other| other.id == m.id) || taken.iter().any(|code| seen.contains(code)) {
                return None;
            }
            seen.extend(taken);
            items.push(m);
        }
        Some((items, sent, planned))
    }

    /// The keyboard's memory as it was seen last, for the pictures
    #[cfg(feature = "shot")]
    pub fn seen(&self) -> Vec<u8> {
        self.sent.clone()
    }

    pub fn save(&self) -> Result<(), String> {
        let failed = |error: &str| Err(format!("{} · {error}", tr("Ошибка записи")));
        if let Some(error) = &self.blocked {
            return failed(error);
        }
        let whole = |m: &Macro| {
            let mut row = json!({ "id": m.id, "code": m.code });
            if let (Some(row), Value::Object(what)) = (row.as_object_mut(), m.json()) {
                row.extend(what);
                if let Some(raw) = &m.raw {
                    row.insert("raw".into(), hex(raw).into());
                }
                if let Some(next) = m.next {
                    row.insert("next".into(), next.into());
                }
            }
            row
        };
        let macros: Vec<Value> = self.items.iter().map(whole).collect();
        let text = json!({ "version": 1, "sent": hex(&self.sent), "planned": hex(&self.planned), "macros": macros }).to_string();
        if text.len() > FILE {
            return Err("Макросы слишком большие. Сократи текст.".into());
        }
        match self.path.as_ref().map(|path| put(path, &text)) {
            Some(Err(error)) => failed(&error.to_string()),
            _ => Ok(()),
        }
    }

    // -- the list
    pub fn get(&self, id: i64) -> Option<&Macro> {
        self.items.iter().find(|m| m.id == id)
    }

    fn fresh(&self) -> i64 {
        self.items.iter().map(|m| m.id).max().unwrap_or(0) + 1
    }

    pub fn add(&mut self) -> Result<i64, String> {
        self.check_room(1)?;
        let name = (1..999).map(|n| format!("{} {n}", tr("Макрос"))).find(|name| self.items.iter().all(|m| m.name != *name));
        let id = self.fresh();
        self.items.push(Macro::new(id, name.unwrap_or_else(|| tr("Макрос").into())));
        self.save()?;
        Ok(id)
    }

    fn check_room(&self, more: usize) -> Result<(), String> {
        if self.items.len() + more > LIMIT { Err("Макросов может быть не больше 200".into()) } else { Ok(()) }
    }

    /// The macros for a file: what they do, not where they are in this keyboard
    pub fn portable(&self) -> Value {
        let one = |m: &Macro| {
            let away = !m.steps.is_empty() && m.obstacle(Place::Board).is_some();
            let mut row = Macro { place: if away { Place::Pc } else { m.place }, ..m.clone() }.json();
            if let (true, Some(raw)) = (m.steps.is_empty(), &m.raw) {
                row["raw"] = hex(raw).into();
            }
            row
        };
        self.items.iter().map(one).collect()
    }

    /// Adds the macros of a file. They get no key: somebody should see the steps first.
    pub fn bring(&mut self, data: &Value) -> Result<i64, String> {
        let list = data.as_array().filter(|list| !list.is_empty()).ok_or("В этом файле нет макросов")?;
        self.check_room(list.len())?;
        let mut fresh: Vec<Macro> = list.iter().map(Macro::read).collect::<Option<_>>().ok_or(BAD)?;
        let (before, first) = (self.items.len(), self.fresh());
        for (n, m) in fresh.iter_mut().enumerate() {
            if !m.steps.is_empty() && m.raw.take().is_some() && m.obstacle(Place::Board).is_some() {
                m.place = Place::Pc; // only the steps count, they are what the page shows
            }
            let (name, mut tail) = (m.name.clone(), 2);
            while self.items.iter().any(|other| other.name == m.name) {
                m.name = format!("{} {tail}", name.chars().take(NAME - 4).collect::<String>());
                tail += 1;
            }
            m.id = first + n as i64;
            self.items.push(m.clone());
        }
        if let Err(error) = self.save() {
            self.items.truncate(before);
            return Err(error);
        }
        Ok(first)
    }

    /// For one that the keyboard has never heard of. The others go through a plan.
    pub fn drop(&mut self, id: i64) -> Result<(), String> {
        self.items.retain(|m| m.id != id);
        self.save()
    }

    /// Changes a macro. What the keyboard cannot play moves into the program: returns why.
    /// Err: it can be played nowhere, or not where it was asked to be.
    pub fn edit(&mut self, mut new: Macro) -> Result<Option<&'static str>, String> {
        let n = self.items.iter().position(|m| m.id == new.id).ok_or(BAD)?;
        let (steps, place) = (new.steps != self.items[n].steps, new.place != self.items[n].place);
        if steps {
            if new.steps.len() > STEPS {
                return Err("В макросе может быть до 500 шагов".into());
            }
            if !new.steps.iter().all(Step::fits) {
                return Err(BAD.into());
            }
        }
        let known = !steps && new.raw.is_some() && new.repeat == Repeat::Once;
        let why = if known { None } else { new.obstacle(Place::Board) };
        if let (Place::Board, Some(why)) = (new.place, why) {
            if place {
                return Err(why.into());
            }
            new.place = Place::Pc;
        }
        if (steps || new.place == Place::Pc) && new.raw.take().is_some() && new.steps.is_empty() && !steps {
            return Err(UNKNOWN.into());
        }
        if let (Place::Pc, Some(why)) = (new.place, new.obstacle(Place::Pc)) {
            return Err(why.into());
        }
        let moved = why.filter(|_| new.place != self.items[n].place && !place);
        self.put(n, new)?;
        Ok(moved)
    }

    /// A macro as it was before a change. Its place in the keyboard may have changed since:
    /// that stays.
    pub fn back(&mut self, before: Macro) -> Result<(), String> {
        let n = self.items.iter().position(|m| m.id == before.id).ok_or(BAD)?;
        let (code, next) = (self.items[n].code, self.items[n].next);
        self.put(n, Macro { code, next, ..before })
    }

    fn put(&mut self, n: usize, new: Macro) -> Result<(), String> {
        let old = std::mem::replace(&mut self.items[n], new);
        let saved = self.save();
        if saved.is_err() {
            self.items[n] = old;
        }
        saved
    }

    pub fn title(&self, code: u16) -> Option<&str> {
        self.items.iter().find(|m| m.code == Some(code)).map(|m| m.name.as_str())
    }

    /// The codes that start a macro
    pub fn codes(&self) -> Vec<u16> {
        self.items.iter().filter_map(|m| m.code).collect()
    }

    /// The macros that have a code, for the page with the keys
    pub fn entries(&self) -> Vec<(u16, String)> {
        self.items.iter().filter_map(|m| Some((m.code?, m.name.clone()))).collect()
    }

    /// Where the macro is: layer and key
    pub fn keys(&self, m: &Macro, codes: Option<&Layers>) -> Vec<(usize, usize)> {
        let (Some(code), Some(codes)) = (m.code, codes) else { return Vec::new() };
        (0..2).flat_map(|layer| (0..N).map(move |key| (layer, key))).filter(|(layer, key)| codes[*layer][*key] == code).collect()
    }

    // -- the memory of the keyboard
    pub fn used(&self) -> usize {
        self.items.iter().filter(|m| m.onboard()).map(|m| bytes_of(&self.items, m).len()).sum()
    }

    /// Does the keyboard still have to learn something?
    pub fn pending(&self, raw: &[u8]) -> bool {
        self.items.iter().any(|m| (m.code.is_some() || m.onboard()) && !m.settled() || m.next.is_some())
            || parts(&self.items, |m| m.code, raw) != split(raw)
    }

    /// Looks at what the keyboard holds. Macros nobody here knows come into the list. True: a
    /// known one is not what was written last, and somebody has to decide.
    pub fn adopt(&mut self, raw: &[u8]) -> Result<bool, String> {
        if raw.last() != Some(&0) {
            return Ok(false); // empty: nothing to choose from, the macros here are the only ones
        }
        let known: Vec<usize> = self.items.iter().flat_map(|m| [m.code, m.next]).flatten().filter_map(slot).collect();
        let (now, mut before) = (split(raw), split(&self.sent));
        if !self.planned.is_empty() && now == split(&self.planned) {
            before.clone_from(&now); // our own write, the link broke before the keys were done
        }
        let conflict = known.iter().any(|n| now[*n] != before[*n]);
        let mut fresh = false;
        for n in (0..SLOTS).filter(|n| !now[*n].is_empty() && !known.contains(n)) {
            fresh = true;
            let made = Macro::new(self.fresh(), format!("VIA {}", n + 1));
            let steps = decode(&now[n]).unwrap_or_default();
            self.items.push(Macro { code: Some(FIRST + n as u16), steps, raw: Some(now[n].clone()), ..made });
        }
        if !conflict && (fresh || raw != self.sent) {
            self.sent = raw.to_vec();
            self.save()?;
        }
        Ok(conflict)
    }

    /// The keyboard is right: what was changed there replaces the copy here.
    pub fn take(&mut self, raw: &[u8]) -> Result<(), String> {
        let (now, before) = (split(raw), split(&self.sent));
        for m in &mut self.items {
            let Some(n) = m.code.and_then(slot).filter(|n| now[*n] != before[*n]) else { continue };
            m.next = None;
            if now[n].is_empty() {
                m.code = None; // gone from the keyboard, still here
                continue;
            }
            m.steps = decode(&now[n]).unwrap_or_default();
            (m.place, m.repeat, m.raw) = (Place::Board, Repeat::Once, Some(now[n].clone()));
        }
        (self.sent, self.planned) = (raw.to_vec(), Vec::new());
        self.save()
    }

    /// Everything one write has to do. home: what a key does without macros
    pub fn plan(&mut self, codes: &Layers, raw: &[u8], home: impl Fn(usize, usize) -> u16, wish: Wish) -> Result<Plan, String> {
        let remove = if let Wish::Remove(id) = wish { Some(id) } else { None };
        let assigned = |m: &Macro| matches!(wish, Wish::Assign(id, ..) if id == m.id);
        let mut items = self.items.clone();
        items.retain(|m| Some(m.id) != remove);
        let mut layout = *codes;
        let ours: Vec<u16> = self.items.iter().flat_map(|m| [m.code, m.next]).flatten().collect();
        // What a macro in the keyboard presses must not start one of the program.
        let onboard = items.iter().filter(|m| m.place == Place::Board);
        let pressed: Vec<u16> =
            onboard.flat_map(|m| m.steps.iter().filter_map(Step::code)).map(u16::from).filter(|code| TRIGGERS.contains(code)).collect();
        let mut foreign = pressed.clone();
        foreign.extend(codes.iter().flatten().filter(|code| !ours.contains(code)).map(|code| combo(*code).map_or(*code, |(_, key)| key)));
        let mut new: Vec<(i64, Option<u16>)> = Vec::new();
        for m in &items {
            if m.onboard() || m.code.is_some() || assigned(m) {
                let mut wanted = [m.next, m.code].into_iter().flatten();
                new.push((m.id, wanted.find(|code| place_of(*code) == Some(m.place) && !pressed.contains(code))));
            }
        }
        let mut late = None; // why one of them has to wait
        for m in &items {
            let Some(n) = new.iter().position(|(id, code)| *id == m.id && code.is_none()) else { continue };
            let room = if m.place == Place::Board { FIRST..FIRST + SLOTS as u16 } else { TRIGGERS };
            let mut free: Vec<u16> = room.filter(|code| !ours.contains(code) && new.iter().all(|(_, taken)| *taken != Some(*code))).collect();
            if m.place == Place::Pc || free.iter().any(|code| !foreign.contains(code)) {
                free.retain(|code| !foreign.contains(code));
            }
            if free.is_empty() {
                let why = if m.place == Place::Board {
                    "В клавиатуре заняты все 16 мест для макросов"
                } else {
                    "Заняты все клавиши F13–F24, которыми запускаются макросы программы"
                };
                if assigned(m) {
                    return Err(why.into());
                }
                late = Some(why);
            }
            new[n].1 = free.first().copied().or(m.code); // without a place it stays as it is
        }
        let code_of = |id: i64| new.iter().find(|(i, _)| *i == id).and_then(|(_, code)| *code);
        let mut moves: Vec<(u16, Option<u16>)> = Vec::new();
        for m in &self.items {
            let to = code_of(m.id);
            moves.extend([m.code, m.next].into_iter().flatten().filter(|code| Some(*code) != to).map(|code| (code, to)));
        }
        for (layer, keys) in layout.iter_mut().enumerate() {
            for (key, code) in keys.iter_mut().enumerate() {
                if let Some((_, to)) = moves.iter().rev().find(|(from, _)| from == code) {
                    *code = to.unwrap_or_else(|| home(layer, key));
                }
            }
        }
        match wish {
            Wish::Clear(layer, key) => layout[layer][key] = home(layer, key),
            Wish::Assign(id, layer, key) => layout[layer][key] = code_of(id).ok_or(BAD)?,
            _ => {}
        }
        let parts = parts(&items, |m| code_of(m.id), raw);
        if parts.iter().map(Vec::len).sum::<usize>() > ROOM {
            return Err("Макросы не помещаются в клавиатуру. Сократи их или переведи один в программу.".into());
        }
        // Nothing new for the memory: leave it alone.
        let same = parts == split(raw);
        let image = if same { raw.to_vec() } else { join(&parts) };
        let all = (0..2).flat_map(|layer| (0..N).map(move |key| (layer, key)));
        let changed = all.filter(|(layer, key)| codes[*layer][*key] != layout[*layer][*key]);
        let keys: Vec<_> = changed.map(|(layer, key)| (layer as u8, key, codes[layer][key], layout[layer][key])).collect();
        if let (Some(late), true, true, None) = (late, same, keys.is_empty(), remove) {
            return Err(late.into());
        }
        // Noted before the first byte goes out: if the link breaks half way, the next try uses
        // the same codes and finds the keys that have them already.
        for m in &mut self.items {
            if let Some((_, code)) = new.iter().find(|(id, code)| *id == m.id && *code != m.code) {
                m.next = *code;
            }
        }
        self.planned.clone_from(&image);
        self.save()?;
        Ok(Plan { expected: raw.to_vec(), image, codes: new, remove, keys })
    }

    /// The keyboard has confirmed the plan.
    pub fn done(&mut self, plan: Plan) -> Result<(), String> {
        self.items.retain(|m| Some(m.id) != plan.remove);
        for m in &mut self.items {
            m.next = None;
            if let Some((_, code)) = plan.codes.iter().find(|(id, _)| *id == m.id) {
                m.code = *code;
            }
        }
        (self.sent, self.planned) = (plan.image, Vec::new());
        self.save()
    }
}

/// Keeps the damaged file, and the one from the time before as well.
fn put_aside(path: &Path) -> io::Result<()> {
    let kept = path.with_file_name("macros-broken.json");
    if kept.exists() {
        let time = fs::metadata(&kept)?.modified()?.duration_since(std::time::UNIX_EPOCH).map_or(0, |t| t.as_nanos());
        fs::rename(&kept, kept.with_file_name(format!("macros-broken-{time}.json")))?;
    }
    fs::rename(path, kept)
}

#[cfg(test)]
pub mod tests {
    use super::*;

    /// What the Python version does, made by tools/macros.py
    pub fn fixture(name: &str) -> Vec<Value> {
        let data: Value = serde_json::from_str(include_str!("../tests/macros.json")).unwrap();
        data[name].as_array().unwrap().clone()
    }

    pub fn steps(data: &Value) -> Vec<Step> {
        data.as_array().unwrap().iter().map(|step| Step::read(step).unwrap()).collect()
    }

    #[test]
    fn steps_are_those_of_the_python_version() {
        for case in fixture("lists") {
            let list = steps(&case["steps"]);
            assert_eq!(list.iter().map(Step::json).collect::<Value>(), case["steps"]);
            if case["bytes"].is_string() {
                let bytes = encode(&list).unwrap();
                assert_eq!(hex(&bytes), case["bytes"], "{case}");
                assert_eq!(decode(&bytes).unwrap(), steps(&case["back"]), "{case}");
            }
            assert_eq!(combine(list.clone()), steps(&case["combined"]), "{case}");
            assert_eq!(length(&list), case["length"]);
            let mut down = held(&list);
            down.sort_unstable();
            down.dedup();
            assert_eq!(json!(down), case["held"]);
            let repeat = REPEATS.iter().find(|(_, name)| case["repeat"] == *name).unwrap().0;
            let m = Macro { steps: list, repeat, ..Macro::new(1, "a".into()) };
            assert_eq!(json!([m.obstacle(Place::Board), m.obstacle(Place::Pc)]), json!([case["board"], case["pc"]]));
        }
        for case in fixture("wild") {
            let back = decode(&unhex(&case["bytes"]).unwrap());
            assert_eq!(back, case["back"].as_array().map(|_| steps(&case["back"])), "{case}");
        }
    }

    #[test]
    fn a_store_does_what_that_of_the_python_version_does() {
        let folder = std::env::temp_dir().join(format!("rainy-macros-{}", std::process::id()));
        for (n, run) in fixture("runs").iter().enumerate() {
            let path = folder.join(n.to_string()).join("macros.json");
            let (mut store, mut plan, mut raw) = (Store::open(path.clone()), None, Vec::new());
            for (at, step) in run.as_array().unwrap().iter().enumerate() {
                let place = format!("run {n}, operation {at}: {step}");
                if let Some(new) = unhex(&step["raw"]) {
                    raw = new;
                }
                let text = |result: Result<Value, String>| result.unwrap_or_else(Value::String);
                let result = match step["op"].as_str().unwrap() {
                    "add" => text(store.add().map(|_| Value::Null)),
                    "edit" => {
                        let mut m = store.get(step["id"].as_i64().unwrap()).unwrap().clone();
                        let new = &step["new"];
                        if new["steps"].is_array() {
                            m.steps = steps(&new["steps"]);
                        }
                        m.name = new["name"].as_str().map_or(m.name, Into::into);
                        m.gap = new["gap"].as_u64().map_or(m.gap, |gap| gap as u32);
                        m.place = new["place"].as_str().map_or(m.place, |p| if p == "pc" { Place::Pc } else { Place::Board });
                        m.repeat = REPEATS.iter().find(|(_, name)| new["repeat"] == *name).map_or(m.repeat, |(repeat, _)| *repeat);
                        text(store.edit(m).map(|why| json!(why)))
                    }
                    "plan" => {
                        let wish = &step["wish"];
                        let number = |value: &Value| value.as_u64().unwrap() as usize;
                        let wish = match () {
                            _ if wish["assign"].is_array() => {
                                let a = &wish["assign"];
                                Wish::Assign(a[0].as_i64().unwrap(), number(&a[1]), number(&a[2]))
                            }
                            _ if wish["clear"].is_array() => Wish::Clear(number(&wish["clear"][0]), number(&wish["clear"][1])),
                            _ if wish["remove"].is_i64() => Wish::Remove(wish["remove"].as_i64().unwrap()),
                            _ => Wish::Nothing,
                        };
                        let codes = ["0", "1"].map(|layer| std::array::from_fn(|key| number(&step["codes"][layer][key]) as u16));
                        text(store.plan(&codes, &raw, crate::keys::basic, wish).map(|made| {
                            let told = json!({ "image": hex(&made.image), "keys": made.keys });
                            plan = Some(made);
                            told
                        }))
                    }
                    "done" => text(store.done(plan.take().unwrap()).map(|()| Value::Null)),
                    "adopt" => text(store.adopt(&raw).map(Value::Bool)),
                    "take" => text(store.take(&raw).map(|()| Value::Null)),
                    _ => {
                        store = Store::open(path.clone());
                        Value::Bool(store.broken)
                    }
                };
                assert_eq!(result, step["result"], "{place}");
                let file = fs::read_to_string(&path).map_or(Value::Null, |text| serde_json::from_str(&text).unwrap());
                assert_eq!(file, step["file"], "{place}");
                assert_eq!(store.used(), step["used"], "{place}");
                if step["raw"].is_string() {
                    assert_eq!(store.pending(&raw), step["pending"], "{place}");
                }
            }
        }
        fs::remove_dir_all(folder).unwrap();
    }

    #[test]
    fn a_damaged_file_is_put_aside() {
        let folder = std::env::temp_dir().join(format!("rainy-damaged-{}", std::process::id()));
        let path = folder.join("macros.json");
        for _ in 0..2 {
            put(&path, "{\"version\": 1, \"macros\": [{}]}").unwrap();
            assert!(Store::open(path.clone()).broken);
            assert!(!path.exists());
        }
        assert_eq!(fs::read_dir(&folder).unwrap().count(), 2);
        fs::remove_dir_all(folder).unwrap();
        for target in ["calc.exe", "ftp://a", "https://", "C:/x.exe", "https://a b"] {
            assert!(!Step::Run(target.into()).fits(), "{target}");
        }
    }

    #[test]
    fn macros_travel_in_a_file() {
        let mut store = Store::default();
        store.add().unwrap();
        store.edit(Macro { steps: vec![Step::Text("я".into())], ..store.items[0].clone() }).unwrap();
        let first = store.bring(&store.portable()).unwrap();
        let fresh = store.get(first).unwrap();
        assert_eq!((fresh.name.as_str(), fresh.place, fresh.code), ("Макрос 1 2", Place::Pc, None));
        assert_eq!(fresh.steps, store.items[0].steps);
        assert!(store.bring(&json!([])).is_err() && store.bring(&json!([{ "name": "x" }])).is_err());
        assert_eq!(store.items.len(), 2);
    }
}
