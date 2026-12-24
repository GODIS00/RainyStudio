//! What the keys do: the two layers of the keyboard, and the page that changes them.
use std::fs;
use std::path::PathBuf;

use serde_json::{Value, json};
use slint::winit_030::winit::keyboard::KeyCode;

use crate::codes::{CATALOG, NAMES, SYSTEM, WITH_FN};
use crate::lang::tr;
use crate::config::{folder, replace};
use crate::fx::{KEYS, N};

/// The codes of all keys: alone, and together with Fn
pub type Layers = [[u16; N]; 2];

/// Without the key Fn nobody would reach its layer any more.
pub const FN: usize = 76;
/// "Play this mix", "the next one", "on and off". Firmware V9 and newer
pub const MIXES: std::ops::Range<u16> = 0x7E40..0x7E47;
const MACROS: std::ops::Range<u16> = 0x7700..0x7780;
/// The macros this keyboard plays by itself
const PLAYED: std::ops::Range<u16> = 0x7702..0x7712;
const MODS: [(u16, &str, char); 4] = [(1, "Ctrl", '^'), (2, "Shift", '⇧'), (4, "Alt", '⌥'), (8, "Win", '⊞')];
const RIGHT: u16 = 16;
pub const MODEL: &str = "Rainy75-Pro-ANSI-V0111";
const LAYERS: [&str; 2] = ["Основной слой", "Слой Fn"];
const INVALID: &str = "Неверная раскладка или модель";
pub const SURE: &str = "Заменить системную функцию? Она станет недоступна до переназначения или возврата к исходной настройке.";
pub const LOCKED: &str = "Эта клавиша защищена от переназначения";

/// What the keys of the basic layer type on a keyboard nobody has changed
const BASE: [u8; N] = [
    0x29, 0x3a, 0x3b, 0x3c, 0x3d, 0x3e, 0x3f, 0x40, 0x41, 0x42, 0x43, 0x44, 0x45, 0x4c, 0x4a, 0x35, 0x1e, 0x1f, 0x20, 0x21, 0x22, 0x23,
    0x24, 0x25, 0x26, 0x27, 0x2d, 0x2e, 0x2a, 0x4d, 0x2b, 0x14, 0x1a, 0x08, 0x15, 0x17, 0x1c, 0x18, 0x0c, 0x12, 0x13, 0x2f, 0x30, 0x31,
    0x4b, 0x39, 0x04, 0x16, 0x07, 0x09, 0x0a, 0x0b, 0x0d, 0x0e, 0x0f, 0x33, 0x34, 0x28, 0x4e, 0xe1, 0x1d, 0x1b, 0x06, 0x19, 0x05, 0x11,
    0x10, 0x36, 0x37, 0x38, 0xe5, 0x52, 0xe0, 0xe3, 0xe2, 0x2c, 0x00, 0xe4, 0x50, 0x51, 0x4f,
];

/// What a key does on a keyboard nobody has changed
pub fn basic(layer: usize, key: usize) -> u16 {
    match layer {
        0 => BASE[key].into(),
        _ => WITH_FN.iter().find(|(k, _)| *k == key).map_or(1, |(_, code)| *code),
    }
}

fn entry(code: u16) -> Option<&'static (u16, &'static str, &'static str, bool)> {
    NAMES.binary_search_by_key(&code, |entry| entry.0).ok().map(|n| &NAMES[n])
}

/// The held keys and the key of a code like Ctrl+C
pub fn combo(code: u16) -> Option<(u16, u16)> {
    ((0x0100..0x2000).contains(&code) && (code >> 8) & 15 != 0).then_some((code >> 8, code & 255))
}

pub fn name(code: u16) -> String {
    if let Some((mods, key)) = combo(code) {
        let side = if mods & RIGHT != 0 { tr("Правый Ctrl").trim_end_matches("Ctrl") } else { "" };
        let mut parts: Vec<String> = MODS.iter().filter(|m| mods & m.0 != 0).map(|m| format!("{side}{}", m.1)).collect();
        parts.push(entry(key).map_or_else(|| format!("0x{key:02X}"), |e| tr(e.1).into()));
        return parts.join("+");
    }
    if PLAYED.contains(&code) {
        return format!("{} {}", tr("Макрос"), code - PLAYED.start + 1);
    }
    entry(code).map_or_else(|| format!("0x{code:04X}"), |e| tr(e.1).into())
}

/// The name for the drawn key, six signs at most
fn short(code: u16) -> String {
    if let Some((mods, key)) = combo(code) {
        let marks = MODS.iter().filter(|m| mods & m.0 != 0).map(|m| m.2);
        return marks.chain(entry(key).map_or("?", |e| e.2).chars().take(4)).collect();
    }
    if PLAYED.contains(&code) {
        return format!("M{}", code - PLAYED.start + 1);
    }
    match entry(code) {
        Some((_, _, label, _)) if !label.is_empty() => tr(label).chars().take(6).collect(),
        _ => format!("{code:04X}"),
    }
}

/// A code that may be given to any key
fn known(code: u16) -> bool {
    MACROS.contains(&code) || entry(code).is_some_and(|e| e.3) || combo(code).is_some_and(|(_, key)| key <= 0xE7 && entry(key).is_some())
}

/// The code of a key that was pressed on any keyboard
pub fn pressed(key: KeyCode) -> Option<u16> {
    use KeyCode::*;
    /// Keys whose codes follow one another
    const ROWS: [(u16, &[KeyCode]); 7] = [
        (0x04, &[KeyA, KeyB, KeyC, KeyD, KeyE, KeyF, KeyG, KeyH, KeyI, KeyJ, KeyK, KeyL, KeyM, KeyN, KeyO, KeyP, KeyQ, KeyR, KeyS, KeyT, KeyU, KeyV, KeyW, KeyX, KeyY, KeyZ]),
        (0x1E, &[Digit1, Digit2, Digit3, Digit4, Digit5, Digit6, Digit7, Digit8, Digit9, Digit0, Enter, Escape, Backspace, Tab, Space, Minus, Equal, BracketLeft, BracketRight, Backslash]),
        (0x33, &[Semicolon, Quote, Backquote, Comma, Period, Slash, CapsLock, F1, F2, F3, F4, F5, F6, F7, F8, F9, F10, F11, F12, PrintScreen, ScrollLock, Pause, Insert, Home, PageUp, Delete, End, PageDown, ArrowRight, ArrowLeft, ArrowDown, ArrowUp, NumLock]),
        (0x54, &[NumpadDivide, NumpadMultiply, NumpadSubtract, NumpadAdd, NumpadEnter, Numpad1, Numpad2, Numpad3, Numpad4, Numpad5, Numpad6, Numpad7, Numpad8, Numpad9, Numpad0, NumpadDecimal, IntlBackslash, ContextMenu]),
        (0x68, &[F13, F14, F15, F16, F17, F18, F19, F20, F21, F22, F23, F24]),
        (0xA8, &[AudioVolumeMute, AudioVolumeUp, AudioVolumeDown, MediaTrackNext, MediaTrackPrevious, MediaStop, MediaPlayPause]),
        (0xE0, &[ControlLeft, ShiftLeft, AltLeft, SuperLeft, ControlRight, ShiftRight, AltRight, SuperRight]),
    ];
    ROWS.iter().find_map(|(first, keys)| Some(first + keys.iter().position(|k| *k == key)? as u16))
}

#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub enum Role {
    #[default]
    Usual,
    /// Does something else than at first
    Changed,
    System,
    /// Does something of its own together with Fn
    WithFn,
}

pub enum Deed {
    /// Was only read
    Read,
    /// This key of this layer had that code before.
    Assigned(u8, usize, u16),
    /// All keys were written, and this is how it was.
    Restored(Box<Layers>),
}

/// What an import waits for while the keyboard is read
pub enum Errand {
    Export(PathBuf),
    Import(Box<Layers>),
    /// A .rainy file that waits for the layout
    Give(PathBuf, Box<crate::looks::Parts>),
    /// The file with all settings
    All(PathBuf),
}

#[derive(Default)]
pub struct Keymap {
    pub codes: Option<Layers>,
    /// How it was when the program saw the keyboard first
    pub backup: Option<Layers>,
    /// The file with it can not be read. It is never replaced then.
    spoilt: bool,
    pub layer: usize,
    pub target: usize,
    /// The keyboard is at work.
    pub busy: bool,
    past: Vec<(Layers, Layers)>,
    undoing: bool,
    /// Macros by their code
    pub names: Vec<(u16, String)>,
    /// What waits for a yes
    pub asked: Option<Request>,
    pub errand: Option<Errand>,
}

/// Something to write into the keyboard
#[derive(Clone, Debug, PartialEq)]
pub enum Request {
    Assign { layer: u8, key: usize, old: u16, new: u16 },
    /// Everything, if the keyboard still is as expected
    Restore { layers: Box<Layers>, expected: Box<Layers> },
}

/// What became of a wish to change a key
#[derive(Debug, PartialEq)]
pub enum Verdict {
    Nothing,
    Refused(&'static str),
    /// A function of the keyboard would go: ask first.
    Ask(Request, String),
    Go(Request),
}

impl Keymap {
    pub fn new() -> Self {
        Self { target: 16, ..Self::default() }
    }

    pub fn default_code(&self, layer: usize, key: usize) -> u16 {
        let base = self.codes.map_or(0, |codes| codes[0][key]);
        match self.backup {
            Some(backup) => backup[layer][key],
            None if layer == 1 => WITH_FN.iter().find(|(k, _)| *k == key).map_or(base, |(_, code)| *code),
            None => base,
        }
    }

    fn system(&self, key: usize) -> bool {
        self.layer == 1 && SYSTEM.contains(&key)
    }

    pub fn locked(&self) -> bool {
        self.codes.is_some() && self.target == FN
    }

    pub fn current(&self) -> Option<u16> {
        self.codes.map(|codes| codes[self.layer][self.target])
    }

    fn title(&self, code: u16) -> Option<&str> {
        self.names.iter().find(|(c, _)| *c == code).map(|(_, name)| name.as_str())
    }

    /// A macro has the name its owner gave it.
    fn caption(&self, code: u16) -> String {
        self.title(code).map_or_else(|| name(code), Into::into)
    }

    /// The role and the second line of every drawn key
    pub fn picture(&self) -> [(Role, String); N] {
        std::array::from_fn(|i| {
            let Some(codes) = &self.codes else { return Default::default() };
            let code = codes[self.layer][i];
            let changed = code != self.default_code(self.layer, i);
            let special = self.layer == 1 && code != codes[0][i];
            let label = if changed || special {
                self.title(code).map_or_else(|| short(code), |name| name.chars().take(5).collect())
            } else {
                String::new()
            };
            let role = if i == FN || (self.system(i) && !changed) {
                Role::System
            } else if changed {
                Role::Changed
            } else if special {
                Role::WithFn
            } else {
                Role::Usual
            };
            (role, label)
        })
    }

    /// What is special about the chosen key
    pub fn state(&self) -> &'static str {
        match self.target {
            FN => "защищена",
            key if self.system(key) => "системная",
            _ => "",
        }
    }

    /// The chosen key and what it does
    pub fn pair(&self) -> Option<(&'static str, String)> {
        Some((KEYS[self.target].label, self.caption(self.current()?)))
    }

    /// The same in one line
    pub fn heading(&self) -> Option<String> {
        let (key, action) = self.pair()?;
        let state = self.state();
        let with = if self.layer == 1 { "Fn + " } else { "" };
        let gap = if state.is_empty() { "" } else { "   ·   " };
        Some(format!("{with}{key}   →   {action}{gap}{}", tr(state)))
    }

    /// The actions of a group, or those a search has found
    pub fn actions(&self, group: usize, query: &str) -> Vec<(u16, String)> {
        let query = query.trim().to_lowercase();
        if query.is_empty() {
            return match CATALOG.get(group) {
                Some((_, entries)) => entries.iter().map(|(code, name)| (*code, tr(name).into())).collect(),
                None => self.names.clone(),
            };
        }
        let mut found: Vec<(u16, String)> = Vec::new();
        for (group, entries) in CATALOG {
            for (code, name) in entries {
                let fits = tr(name).to_lowercase().contains(&query) || tr(group).to_lowercase().contains(&query);
                if fits && !found.iter().any(|(c, _)| c == code) {
                    found.push((*code, tr(name).into()));
                }
            }
        }
        found
    }

    /// The code of an action together with the held keys. mods: bits, 16 is "the right ones"
    pub fn with(code: u16, mods: u16) -> u16 {
        if mods & 15 != 0 && (4..=0xE7).contains(&code) { mods << 8 | code } else { code }
    }

    /// The chosen key shall do this. version: of the firmware
    pub fn assign(&self, new: u16, version: u8) -> Verdict {
        let Some(old) = self.current() else { return Verdict::Nothing };
        let (key, usual) = (self.target, self.default_code(self.layer, self.target));
        if MIXES.contains(&new) && version < 9 {
            return Verdict::Refused("Нужна прошивка V10. Она есть в настройках.");
        }
        if key == FN || !(known(new) || new == usual) {
            return Verdict::Refused("Клавишу Fn переназначить нельзя: без неё пропадёт слой Fn");
        }
        if new == old {
            return Verdict::Nothing;
        }
        let request = Request::Assign { layer: self.layer as u8, key, old, new };
        if !self.system(key) || new == usual {
            return Verdict::Go(request);
        }
        let text = format!(
            "Fn + {}   ·   {} → {}\n\n{}",
            KEYS[key].label, name(old), name(new), tr(SURE),
        );
        Verdict::Ask(request, text)
    }

    pub fn usual(&self) -> u16 {
        self.default_code(self.layer, self.target)
    }

    /// All keys as they were at first
    pub fn restore(&self) -> Option<Request> {
        Some(Request::Restore { layers: Box::new(self.backup?), expected: Box::new(self.codes?) })
    }

    pub fn can_undo(&self) -> bool {
        !self.busy && self.past.last().is_some_and(|(_, after)| Some(*after) == self.codes)
    }

    pub fn undo(&mut self) -> Option<Request> {
        let (before, after) = *self.past.last().filter(|_| self.can_undo())?;
        self.undoing = true;
        Some(Request::Restore { layers: Box::new(before), expected: Box::new(after) })
    }

    /// The keyboard was read, perhaps after a change. True when this is the first look at it,
    /// which has to be kept.
    pub fn learn(&mut self, codes: Layers, deed: Deed) -> bool {
        let old = match deed {
            Deed::Read => None,
            Deed::Assigned(layer, key, code) => {
                let mut old = codes; // only our own step back, whatever else has changed
                old[usize::from(layer)][key] = code;
                Some(old)
            }
            Deed::Restored(old) => Some(*old),
        };
        if let Some(old) = old {
            if std::mem::take(&mut self.undoing) {
                self.past.pop_if(|(before, _)| *before == codes);
            } else if old != codes {
                self.past.push((old, codes));
                if self.past.len() > 20 {
                    self.past.remove(0);
                }
            }
        }
        (self.codes, self.busy) = (Some(codes), false);
        let first = self.backup.is_none();
        self.backup.get_or_insert(codes);
        first
    }

    pub fn failed(&mut self) {
        (self.busy, self.undoing, self.errand) = (false, false, None);
    }

    // -- files ----------------------------------------------------------------------------
    /// What an import would change, a line for each key
    pub fn changes(&self, target: &Layers, version: u8) -> Result<Vec<String>, String> {
        let Some(codes) = &self.codes else { return Ok(Vec::new()) };
        let mut lines = Vec::new();
        for (layer, key) in (0..2).flat_map(|layer| (0..N).map(move |key| (layer, key))) {
            let (old, new) = (codes[layer][key], target[layer][key]);
            if old == new {
                continue;
            }
            if key == FN {
                return Err(LOCKED.into());
            }
            let usual = layer == 1 && WITH_FN.contains(&(key, new));
            if !known(new) && !usual && self.backup.is_none_or(|own| own[layer][key] != new) {
                return Err(format!("{} 0x{new:04X}", tr("Неверный код клавиши")));
            }
            if MIXES.contains(&new) && version < 9 {
                return Err("Нужна прошивка V10. Она есть в настройках.".into());
            }
            let mark = if layer == 1 && SYSTEM.contains(&key) { "⚠ " } else { "" };
            lines.push(format!("{mark}{} · {}    {} → {}  [0x{new:04X}]", tr(LAYERS[layer]), KEYS[key].label, name(old), name(new)));
        }
        Ok(lines)
    }

    pub fn pack(layers: &Layers) -> Value {
        let [base, with_fn] = layers.map(|codes| codes.to_vec());
        json!({ "base": base, "fn": with_fn })
    }

    pub fn unpack(data: &Value) -> Option<Layers> {
        read(data, ["base", "fn"])
    }

    pub fn export(layers: &Layers) -> String {
        json!({ "model": MODEL, "version": 1, "layout": Self::pack(layers) }).to_string()
    }

    /// Reads a file with a layout, or a backup of everything with one in it.
    pub fn import(text: &str) -> Result<Layers, &'static str> {
        let data: Value = serde_json::from_str(text).map_err(|_| "Некорректный JSON")?;
        if data["model"] != MODEL || data["version"] != 1 {
            return Err(INVALID);
        }
        let layout = data.get("layout").unwrap_or(&data["backup"]["layout"]);
        Self::unpack(layout).ok_or(INVALID)
    }

    fn path() -> Option<PathBuf> {
        Some(folder()?.join("keymap-backup.json"))
    }

    /// The Python version may know longer how the keyboard was at first.
    pub fn load() -> Self {
        let mut keymap = Self::new();
        let Some(path) = Self::path() else { return keymap };
        let python = path.parent().and_then(|p| p.parent()).map(|p| p.to_path_buf().join("keymap-backup.json"));
        for (path, own) in [(Some(path), true), (python, false)] {
            let Some(path) = path.filter(|path| path.exists()) else { continue };
            let data = fs::read_to_string(path).ok().and_then(|text| serde_json::from_str::<Value>(&text).ok());
            keymap.backup = data.and_then(|data| read(&data, ["0", "1"]));
            keymap.spoilt = keymap.backup.is_none();
            if !own {
                keymap.keep();
            }
            break;
        }
        keymap
    }

    /// Writes down how the keyboard was. False when that must not be.
    pub fn keep(&self) -> bool {
        if let (false, Some(path), Some([base, with_fn])) = (self.spoilt, Self::path(), self.backup) {
            replace(&path, &json!({ "0": base.to_vec(), "1": with_fn.to_vec() }).to_string());
        }
        !self.spoilt
    }
}

fn read(data: &Value, names: [&str; 2]) -> Option<Layers> {
    let layer = |name: &str| -> Option<[u16; N]> {
        let codes: Option<Vec<u16>> = data[name].as_array()?.iter().map(|v| v.as_u64()?.try_into().ok()).collect();
        codes?.try_into().ok()
    };
    Some([layer(names[0])?, layer(names[1])?])
}

#[cfg(test)]
mod tests {
    use super::*;

    fn keymap() -> Keymap {
        let base: [u16; N] = std::array::from_fn(|i| if i == FN { 0x5221 } else { 4 + i as u16 });
        let mut with_fn = base;
        WITH_FN.iter().for_each(|(key, code)| with_fn[*key] = *code);
        let mut keymap = Keymap::new();
        assert!(keymap.learn([base, with_fn], Deed::Read));
        keymap
    }

    fn put(keymap: &mut Keymap, new: u16) {
        let Verdict::Go(Request::Assign { layer, key, old, new }) = keymap.assign(new, 10) else { panic!("not allowed") };
        let mut codes = keymap.codes.unwrap();
        codes[usize::from(layer)][key] = new;
        assert!(!keymap.learn(codes, Deed::Assigned(layer, key, old)));
    }

    #[test]
    fn all_names_are_those_of_the_python_version() {
        for (high, sum) in include_str!("../tests/codes.txt").lines().enumerate() {
            let codes = (0..256).map(|low| (high * 256 + low) as u16);
            let text: String = codes.map(|c| format!("{}|{}|{}\n", name(c), short(c), u8::from(known(c)))).collect();
            assert_eq!(crc32fast::hash(text.as_bytes()).to_string(), sum, "from 0x{high:02X}00:\n{text}");
        }
    }

    #[test]
    fn a_pressed_key_has_its_code() {
        use KeyCode::*;
        let known = [
            (KeyZ, "Z"), (Digit0, "0"), (Escape, "Esc"), (Backslash, "\\"), (Semicolon, ";"), (CapsLock, "Caps Lock"), (F12, "F12"),
            (Pause, "Pause"), (PageUp, "Page Up"), (ArrowRight, "→"), (NumLock, "Num Lock"), (NumpadEnter, "Num Enter"),
            (Numpad9, "Num 9"), (NumpadDecimal, "Num ."), (IntlBackslash, "ISO \\"), (ContextMenu, "Меню"), (F24, "F24"),
            (AudioVolumeUp, "Громкость +"), (MediaPlayPause, "Пуск / пауза"), (SuperRight, "Правый Win"),
        ];
        for (key, wanted) in known {
            assert_eq!(name(pressed(key).unwrap()), wanted);
        }
        assert_eq!(pressed(Fn), None);
    }

    #[test]
    fn a_key_goes_there_and_back() {
        let mut keymap = keymap();
        let before = keymap.codes;
        assert!(!keymap.can_undo());
        assert_eq!(keymap.assign(keymap.current().unwrap(), 10), Verdict::Nothing);
        put(&mut keymap, Keymap::with(6, 1));
        assert_eq!(keymap.heading().unwrap(), "1   →   Ctrl+C");
        assert_eq!(keymap.picture()[16], (Role::Changed, "^C".into()));
        let Some(Request::Restore { layers, expected }) = keymap.undo() else { panic!("no way back") };
        assert_eq!((Some(*layers), Some(*expected)), (before, keymap.codes));
        keymap.learn(*layers, Deed::Restored(expected));
        assert!(keymap.codes == before && !keymap.can_undo());
    }

    #[test]
    fn what_must_not_be_lost() {
        let mut keymap = keymap();
        assert!(matches!(keymap.assign(0x7E40, 8), Verdict::Refused(_)));
        assert!(matches!(keymap.assign(0x4321, 10), Verdict::Refused(_)));
        keymap.target = FN;
        assert!(keymap.locked() && matches!(keymap.assign(4, 10), Verdict::Refused(_)));
        (keymap.layer, keymap.target) = (1, 1);
        assert_eq!(keymap.heading().unwrap(), "Fn + F1   →   Bluetooth 1   ·   системная");
        let Verdict::Ask(_, text) = keymap.assign(4, 10) else { panic!("not asked") };
        assert!(text.starts_with("Fn + F1   ·   Bluetooth 1 → A\n\n"));
        let mut codes = keymap.codes.unwrap();
        codes[1][1] = 4;
        keymap.learn(codes, Deed::Assigned(1, 1, 0x7F02));
        put(&mut keymap, 0x7F02); // back to its own function needs no question
    }

    #[test]
    fn a_search_finds_names_and_groups() {
        let keymap = keymap();
        assert_eq!(keymap.actions(0, " громк ").len(), 2);
        assert_eq!(keymap.actions(0, "мышь").len(), 16);
        assert_eq!(keymap.actions(1, "").len(), 23);
        assert!(keymap.actions(CATALOG.len(), "").is_empty());
    }

    #[test]
    fn files_go_there_and_back() {
        let keymap = keymap();
        let mut codes = keymap.codes.unwrap();
        assert_eq!(Keymap::import(&Keymap::export(&codes)), Ok(codes));
        assert_eq!(Keymap::import("{}"), Err(INVALID));
        assert_eq!(Keymap::import("["), Err("Некорректный JSON"));
        assert_eq!(keymap.changes(&codes, 10), Ok(vec![]));
        codes[1][1] = 0;
        let lines = keymap.changes(&codes, 10).unwrap();
        assert_eq!(lines, ["⚠ Слой Fn · F1    Bluetooth 1 → Отключить клавишу  [0x0000]"]);
        codes[0][FN] = 4;
        assert_eq!(keymap.changes(&codes, 10), Err(LOCKED.into()));
    }
}
