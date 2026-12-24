//! The chosen effect and the settings of all effects, in a file of their own. The values have
//! the same names as in the Python version, whose files are left alone.
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, PoisonError};

use serde_json::{Map, Value, json};

use crate::effects::EFFECTS;
use crate::fx::{Effect, Kind, Rgb, Values};
use crate::power::Power;
use crate::updater::Memory;

#[derive(Clone, Debug, PartialEq)]
pub struct Config {
    pub current: usize,
    /// The constructor is chosen, not an effect of the list.
    pub mix: bool,
    /// The list stands on an effect of the keyboard itself.
    pub stock: bool,
    /// 0: dark, 1: light, 2: as in Windows
    pub look: u8,
    pub accent: Rgb,
    /// The accent is the strongest colour of the colouring.
    pub follow: bool,
    /// The colouring comes back when the keyboard does.
    pub back: bool,
    /// An animation was playing. It plays on after the next start.
    pub playing: bool,
    pub power: Power,
    pub updates: Memory,
    /// None: as in the Python version or in Windows
    pub language: Option<usize>,
    /// Programs (the name of the file in small letters) and the profiles they bring
    pub rules: Vec<(String, String)>,
    /// In the order of EFFECTS
    pub values: Vec<Values>,
}

pub const ACCENT: Rgb = [0x54, 0x75, 0xbe];

impl Default for Config {
    fn default() -> Self {
        let current = EFFECTS.iter().position(|e| e.id == "aurora").unwrap_or(0);
        Self {
            current,
            mix: false,
            stock: false,
            look: 0,
            accent: ACCENT,
            follow: false,
            back: false,
            playing: false,
            power: Power::default(),
            updates: Memory::default(),
            language: None,
            rules: Vec::new(),
            values: EFFECTS.iter().map(|e| e.defaults()).collect(),
        }
    }
}

pub fn hex(colour: Rgb) -> String {
    let [r, g, b] = colour;
    format!("#{r:02x}{g:02x}{b:02x}")
}

pub fn colour(text: &str) -> Option<Rgb> {
    let digits = text.trim().trim_start_matches('#');
    if digits.len() != 6 || !digits.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    let [_, r, g, b] = u32::from_str_radix(digits, 16).ok()?.to_be_bytes();
    Some([r, g, b])
}

/// Where the settings live
pub fn folder() -> Option<PathBuf> {
    Some(PathBuf::from(std::env::var_os("LOCALAPPDATA")?).join("RainyStudio").join("Rust"))
}

fn language(data: &Value) -> Option<usize> {
    data["language"].as_u64().map(|n| n as usize).filter(|n| *n < crate::lang::NAMES.len())
}

/// The language that was chosen in the Python version
pub fn python_language() -> Option<usize> {
    let path = folder()?.parent()?.join("language.json");
    language(&serde_json::from_str(&fs::read_to_string(path).ok()?).ok()?)
}

/// Nothing was ever saved here.
pub fn is_new() -> bool {
    folder().is_some_and(|folder| fs::read_dir(folder).map_or(true, |mut files| files.next().is_none()))
}

/// Writes a new file first, so that a crash never leaves half of one.
pub fn put(path: &Path, text: &str) -> io::Result<()> {
    let fresh = path.with_extension("new");
    if let Some(folder) = path.parent() {
        fs::create_dir_all(folder)?;
    }
    fs::write(&fresh, text)?;
    fs::rename(fresh, path)
}

static BROKEN: Mutex<Vec<String>> = Mutex::new(Vec::new());

/// Puts a damaged file aside instead of writing over it.
pub fn aside(path: &Path) {
    let kept = path.with_extension("broken");
    let name = |path: &Path| path.file_name().unwrap_or_default().to_string_lossy().into_owned();
    if fs::rename(path, &kept).is_ok() {
        BROKEN.lock().unwrap_or_else(PoisonError::into_inner).push(format!("{} → {}", name(path), name(&kept)));
    }
}

/// What was put aside in this start
pub fn broken() -> String {
    BROKEN.lock().unwrap_or_else(PoisonError::into_inner).join("\n")
}

/// The same for what can be made again
pub fn replace(path: &Path, text: &str) {
    let _ = put(path, text);
}

/// Whatever is missing or damaged stays as it is.
pub fn read_values(effect: &Effect, saved: &Value, values: &mut Values) {
    for (param, number) in effect.params.iter().zip(&mut values.numbers) {
        match &saved[param.key] {
            Value::Bool(on) => *number = param.check(i32::from(*on)),
            Value::Number(n) => {
                if let Some(n) = n.as_i64().and_then(|n| i32::try_from(n).ok()) {
                    *number = param.check(n);
                }
            }
            _ => {}
        }
    }
    if let (false, Some(stops)) = (effect.palette.is_empty(), saved["stops"].as_array()) {
        let stops: Option<Vec<Rgb>> = stops.iter().map(|s| colour(s.as_str()?)).collect();
        if let Some(stops) = stops.filter(|s| (1..=6).contains(&s.len())) {
            values.stops = stops;
        }
    }
}

pub fn values_json(effect: &Effect, values: &Values) -> Map<String, Value> {
    let mut row = Map::new();
    for (param, number) in effect.params.iter().zip(&values.numbers) {
        let toggle = matches!(param.kind, Kind::Toggle);
        row.insert(param.key.into(), if toggle { json!(*number != 0) } else { json!(number) });
    }
    if !effect.palette.is_empty() {
        row.insert("stops".into(), values.stops.iter().map(|s| hex(*s)).collect());
    }
    row
}

impl Config {
    /// Whatever is missing or damaged stays at its default.
    fn read(text: &str) -> Self {
        let mut config = Self::default();
        let Ok(data) = serde_json::from_str::<Value>(text) else { return config };
        if let Some(n) = EFFECTS.iter().position(|e| data["effect"] == e.id) {
            config.current = n;
        }
        config.stock = data["stock"] == true;
        config.mix = data["effect"] == "stack";
        config.look = data["look"].as_u64().filter(|n| *n < 3).unwrap_or(0) as u8;
        config.accent = data["accent"].as_str().and_then(colour).unwrap_or(ACCENT);
        config.follow = data["follow"] == true;
        config.back = data["back"] == true;
        config.playing = data["playing"] == true;
        config.power = Power::read(&data["power"]);
        config.updates = Memory::read(&data["updates"]);
        config.language = language(&data);
        let rules = data["rules"].as_object().into_iter().flatten();
        config.rules = rules.filter_map(|(app, name)| Some((app.clone(), name.as_str()?.to_owned()))).collect();
        for (effect, values) in EFFECTS.iter().zip(&mut config.values) {
            read_values(effect, &data["fx"][effect.id], values);
        }
        config
    }

    pub fn text(&self) -> String {
        let mut fx = Map::new();
        for (effect, values) in EFFECTS.iter().zip(&self.values) {
            if *values == effect.defaults() {
                continue;
            }
            fx.insert(effect.id.into(), values_json(effect, values).into());
        }
        let data = json!({
            "effect": if self.mix { "stack" } else { EFFECTS[self.current].id }, "stock": self.stock, "look": self.look,
            "accent": hex(self.accent), "follow": self.follow, "back": self.back, "playing": self.playing, "power": self.power.json(), "updates": self.updates.json(), "language": self.language,
            "rules": self.rules.iter().map(|(app, name)| (app.clone(), json!(name))).collect::<Map<_, _>>(), "fx": fx,
        });
        format!("{data:#}\n")
    }

    fn path() -> Option<PathBuf> {
        Some(folder()?.join("effects.json"))
    }

    pub fn load() -> Self {
        let Some(path) = Self::path() else { return Self::default() };
        let Ok(text) = fs::read_to_string(&path) else { return Self::default() };
        if !serde_json::from_str::<Value>(&text).is_ok_and(|data| data.is_object()) {
            aside(&path);
        }
        Self::read(&text)
    }

    pub fn save(&self) {
        if let Some(path) = Self::path() {
            replace(&path, &self.text());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_is_saved_comes_back() {
        let mut config = Config { current: 3, stock: true, ..Config::default() };
        (config.look, config.accent, config.back, config.playing) = (2, [1, 2, 3], true, true);
        config.power.marks = [0, 7, 3];
        config.language = Some(7);
        config.updates = Memory { auto: true, last: 5, told: "1.0.0".into() };
        config.rules = vec![("b.exe".into(), "Закат".into()), ("a.exe".into(), "Мой".into())];
        config.values[3].numbers[0] = 9;
        config.values[3].stops = vec![[1, 2, 255]];
        config.values[1].numbers[5] = 1;
        assert_eq!(Config::read(&config.text()), config);
        let config = Config { mix: true, ..Config::default() };
        assert_eq!(Config::read(&config.text()), config);
    }

    #[test]
    fn a_damaged_file_is_kept_aside() {
        let path = std::env::temp_dir().join(format!("rainy-{}.json", std::process::id()));
        fs::write(&path, "{ half").unwrap();
        aside(&path);
        assert!(!path.exists() && broken().contains(".broken"));
        assert_eq!(fs::read_to_string(path.with_extension("broken")).unwrap(), "{ half");
        fs::remove_file(path.with_extension("broken")).unwrap();
    }

    #[test]
    fn damaged_files_do_no_harm() {
        for text in ["", "[]", "{\"fx\": 5}", "{\"effect\": 3, \"level\": \"x\"}", "{\"look\": 7, \"accent\": 1}", "{\"language\": 8}"] {
            assert_eq!(Config::read(text), Config::default());
        }
        let odd = r##"{"fx": {"aurora": {"speed": 99, "size": 1e40, "stops": ["#12345"]}, "old": {}}}"##;
        let config = Config::read(odd);
        let aurora = &config.values[config.current];
        assert_eq!((aurora.numbers[0], aurora.numbers[1]), (10, 5));
        assert_eq!(aurora.stops.len(), 4);
        assert_eq!((colour("#ff8000"), colour("ff80"), colour("+12345")), (Some([255, 128, 0]), None, None));
    }
}
