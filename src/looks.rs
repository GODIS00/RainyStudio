//! Profiles to give away: a .rainy file holds a colouring, a mix, a layout of the keys, or any of
//! the three. Nothing else of the PC gets into it. Also the file with everything.
use std::path::{Path, PathBuf};

use serde_json::{Map, Value, json};

use crate::keys::{Keymap, Layers, MODEL};
use crate::lang::tr;
use crate::macros::{Place, place_of};
use crate::mix::{self, Layer};
use crate::paint::{self, Look};
use crate::{App, Errand, Studio, Toggle, ask, config, list, notify, system, warn};

const STRANGE: &str = "Это не профиль Rainy Studio";
const HEADING: &str = "Профиль .rainy";
/// Longest name in a file
const NAME: usize = 40;

#[derive(Clone, Debug, Default, PartialEq)]
pub struct Parts {
    pub name: String,
    pub colours: Option<Look>,
    pub mix: Option<Vec<Layer>>,
    pub layout: Option<Layers>,
}

/// One line, no signs nobody can see
fn clean(name: &str) -> String {
    let seen: String = name.chars().map(|c| if c.is_control() { ' ' } else { c }).collect();
    let short: String = seen.split_whitespace().collect::<Vec<_>>().join(" ").chars().take(NAME).collect();
    short.trim_end().into()
}

/// The name, or the first "name 2", "name 3" that nobody uses
fn free(name: &str, taken: impl Fn(&str) -> bool) -> String {
    let base: String = name.chars().take(NAME - 4).collect();
    let more = (2..).map(|n| format!("{base} {n}"));
    std::iter::once(name.to_owned()).chain(more).find(|name| !taken(name)).expect("a free name")
}

impl Parts {
    /// Everything is checked before anything is used.
    pub fn read(text: &str) -> Result<Self, &'static str> {
        let data: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).map_err(|_| STRANGE)?;
        let (true, Some(version)) = (data["model"] == MODEL, data["version"].as_u64()) else { return Err(STRANGE) };
        if version > 1 {
            return Err("Профиль создан в более новой версии программы");
        }
        let (Some(body), 3) = (data["rainy"].as_object(), data.as_object().map_or(0, Map::len)) else { return Err(STRANGE) };
        let known = |key: &String| ["name", "colors", "mix", "layout"].contains(&key.as_str());
        let name = body.get("name").and_then(Value::as_str).filter(|_| body.len() > 1 && body.keys().all(known) && version == 1);
        let mut parts = Self { name: clean(name.ok_or(STRANGE)?), ..Self::default() };
        if parts.name.is_empty() {
            parts.name = tr("Профиль").into();
        }
        if let Some(part) = body.get("colors") {
            let level = part[1].as_u64().filter(|level| *level <= 100).ok_or(STRANGE)? as u8;
            parts.colours = Some(Look { colours: paint::colours(&part[0]).ok_or(STRANGE)?, level });
        }
        if let Some(part) = body.get("mix") {
            parts.mix = Some(mix::read(part).ok_or(STRANGE)?);
        }
        if let Some(part) = body.get("layout") {
            parts.layout = Some(Keymap::unpack(part).ok_or(STRANGE)?);
        }
        Ok(parts)
    }

    pub fn text(&self) -> String {
        let mut body = Map::new();
        body.insert("name".into(), self.name.clone().into());
        if let Some(look) = &self.colours {
            body.insert("colors".into(), json!([paint::row(look), look.level]));
        }
        if let Some(layers) = &self.mix {
            body.insert("mix".into(), mix::json(layers));
        }
        if let Some(layout) = &self.layout {
            body.insert("layout".into(), Keymap::pack(layout));
        }
        json!({ "model": MODEL, "version": 1, "rainy": body }).to_string()
    }

    /// The same without the parts nobody wants
    fn only(mut self, chosen: [bool; 3]) -> Self {
        self.colours = self.colours.filter(|_| chosen[0]);
        self.mix = self.mix.filter(|_| chosen[1]);
        self.layout = self.layout.filter(|_| chosen[2]);
        self
    }
}

/// The names of the effects in a mix, short enough for one line
fn effects(layers: &[Layer]) -> String {
    let mut names: Vec<&str> = Vec::new();
    for layer in layers {
        if !names.contains(&layer.effect.name) {
            names.push(layer.effect.name);
        }
    }
    let text = names.into_iter().map(tr).collect::<Vec<_>>().join(" + ");
    if text.chars().count() <= 44 { text } else { text.chars().take(43).chain(['…']).collect() }
}

/// What the window with the parts is about
pub enum Trade {
    Give,
    Take(Box<Parts>),
}

impl Studio {
    /// A layout for somebody else: the number of a macro means nothing on another keyboard.
    fn common(&self, mut layers: Layers) -> Layers {
        for (layer, codes) in layers.iter_mut().enumerate() {
            for (key, code) in codes.iter_mut().enumerate() {
                if place_of(*code) == Some(Place::Board) || self.macros.store.title(*code).is_some() {
                    *code = self.home(layer, key);
                }
            }
        }
        layers
    }

    fn offer(&mut self, app: &App, trade: Trade, name: &str, rows: Vec<(i32, String, bool)>) {
        self.trade = Some(trade);
        app.set_parts_name(name.into());
        app.set_parts(list(rows.into_iter().map(|(id, label, on)| Toggle { id, label: label.into(), on })));
        app.set_parts_open(if matches!(self.trade, Some(Trade::Give)) { 1 } else { 2 });
    }

    /// Asks what shall go into a file.
    pub fn offer_look(&mut self, app: &App) {
        let mut rows = vec![(0, tr("Раскраска").to_owned(), true)];
        if !self.builder.layers.is_empty() {
            rows.push((1, format!("{}: {}", tr("Микс"), effects(&self.builder.layers)), true));
        }
        rows.push((2, tr("Раскладка клавиш").into(), false));
        self.offer(app, Trade::Give, tr("Мой профиль"), rows);
    }

    /// Asks what to take out of a file.
    pub fn open_look(&mut self, app: &App, path: &Path) {
        let small = std::fs::metadata(path).is_ok_and(|data| data.len() <= 1 << 20);
        let text = std::fs::read_to_string(path).ok().filter(|_| small);
        let parts = match text.ok_or("Не получилось прочитать файл").and_then(|text| Parts::read(&text)) {
            Ok(parts) => parts,
            Err(note) => return warn(app, HEADING, note),
        };
        let mut rows = Vec::new();
        if parts.colours.is_some() {
            rows.push((0, tr("Раскраска").into(), true));
        }
        if let Some(layers) = &parts.mix {
            rows.push((1, format!("{}: {}", tr("Микс"), effects(layers)), true));
        }
        if parts.layout.is_some() {
            // It goes into the memory of the keyboard, so it is never taken unasked.
            rows.push((2, tr("Раскладка клавиш").into(), rows.is_empty()));
        }
        let name = parts.name.clone();
        self.offer(app, Trade::Take(Box::new(parts)), &name, rows);
    }

    /// The window with the parts was answered with yes.
    pub fn trade(&mut self, app: &App, name: &str, chosen: [bool; 3]) {
        let name = clean(name);
        match self.trade.take() {
            Some(Trade::Take(parts)) => self.take_look(app, Parts { name, ..parts.only(chosen) }),
            Some(Trade::Give) => {
                let colours = chosen[0].then(|| self.editor.look.clone());
                let mix = chosen[1].then(|| self.builder.layers.clone());
                // The layout is read from the keyboard once there is a file for it.
                self.giving = Some((Parts { name: name.clone(), colours, mix, layout: None }, chosen[2]));
                ask(app, 2, "Rainy Studio|*.rainy", Some(name.trim_matches(['.', ' ']).to_owned()));
            }
            None => {}
        }
    }

    /// There is a name for the file.
    pub fn give_look(&mut self, app: &App, path: &Path) {
        match self.giving.take() {
            Some((parts, true)) => {
                self.keymap.errand = Some(Errand::Give(path.into(), Box::new(parts)));
                self.read_keys(app);
            }
            Some((parts, false)) => save(app, HEADING, path, &parts.text()),
            None => {}
        }
    }

    /// The layout for a file has come.
    pub fn finish_look(&mut self, app: &App, path: &Path, mut parts: Parts, layers: Layers) {
        parts.layout = Some(self.common(layers));
        save(app, HEADING, path, &parts.text());
    }

    fn take_look(&mut self, app: &App, parts: Parts) {
        if let Some(look) = parts.colours {
            if !self.looks().any(|(_, other, _)| *other == look) {
                let title = free(&parts.name, |name| self.editor.find(name).is_some());
                self.editor.profiles.insert(0, (title, look.clone()));
            }
            self.editor.chosen = paint::group(-1);
            self.editor.put(look);
            self.edited(app);
            app.invoke_go(1);
        }
        if let Some(layers) = parts.mix {
            if self.builder.presets.iter().all(|(_, other)| *other != layers) {
                if self.builder.presets.len() >= 32 {
                    warn(app, "Мои миксы", "До 32 миксов, до 40 символов");
                } else {
                    let title = free(&parts.name, |name| self.builder.presets.iter().any(|(other, _)| other == name));
                    self.builder.presets.push((title, layers.clone()));
                    self.show_mix_menus(app);
                }
            }
            self.open_mix(app, layers);
            app.invoke_go(0);
        }
        self.saving.restart();
        notify(app, "Профиль загружен");
        if let Some(layout) = parts.layout {
            self.keymap.errand = Some(Errand::Import(Box::new(layout)));
            self.read_keys(app);
        }
    }

    /// Everything in one file. The parts with keys, macros and shortcuts can be imported again.
    pub fn save_all(&mut self, app: &App, path: PathBuf) {
        self.keymap.errand = Some(Errand::All(path.clone()));
        if app.get_linked() {
            return self.read_keys(app);
        }
        self.keymap.errand = None;
        self.finish_all(app, &path, None);
    }

    pub fn finish_all(&self, app: &App, path: &Path, layers: Option<Layers>) {
        let text = |text: String| serde_json::from_str::<Value>(&text).unwrap_or_default();
        let backup = json!({
            "settings": text(self.config.text()), "colors": text(self.editor.text()), "mixes": text(self.builder.text()),
            "language": crate::lang::name(), "startup": app.get_startup(),
            "shortcuts": self.shortcuts.rows, "macros": self.macros.store.portable(),
            "layout": layers.as_ref().map(Keymap::pack), "original_layout": self.keymap.backup.as_ref().map(Keymap::pack),
        });
        save(app, "Конфигурации", path, &json!({ "model": MODEL, "version": 1, "backup": backup }).to_string());
        if layers.is_none() {
            notify(app, "Сохранено без раскладки");
        }
    }
}

fn save(app: &App, title: &str, path: &Path, text: &str) {
    match std::fs::write(path, text) {
        Ok(()) => notify(app, "Файл сохранён"),
        Err(error) => warn(app, title, &error.to_string()),
    }
}

/// How the keys were before an import, beside the settings. False: nothing could be written.
pub fn keep_layout(layers: &Layers) -> bool {
    let path = config::folder().map(|folder| folder.join("backups").join(format!("layout-{}.json", system::stamp())));
    path.is_some_and(|path| config::put(&path, &Keymap::export(layers)).is_ok())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::effects::SOLID;
    use crate::fx::N;

    fn parts() -> Parts {
        let look = Look { colours: [[255, 0, 0]; N], level: 40 };
        let layout = [std::array::from_fn(|i| 4 + i as u16), [1; N]];
        Parts { name: "Мой".into(), colours: Some(look), mix: Some(vec![Layer::new(&SOLID, 70)]), layout: Some(layout) }
    }

    #[test]
    fn a_profile_travels_in_a_file() {
        let whole = parts();
        assert_eq!(Parts::read(&whole.text()).unwrap(), whole);
        for chosen in [[true, false, false], [false, true, false], [false, false, true], [true, false, true]] {
            let some = whole.clone().only(chosen);
            assert_eq!([some.colours.is_some(), some.mix.is_some(), some.layout.is_some()], chosen);
            assert_eq!(Parts::read(&some.text()).unwrap(), some);
        }
        // for the check by the Python version
        if let Some(path) = std::env::var_os("RAINY_GIVE") {
            std::fs::write(path, whole.text()).unwrap();
        }
    }

    #[test]
    fn strange_files_are_refused() {
        let text = parts().text();
        let bad = [
            String::new(), "{}".into(), "[1]".into(), text.replace("Rainy75", "Other"), text.replace(",40]", ",400]"),
            text.replacen("#ff0000", "red", 1), text.replace("\"solid\"", "\"nothing\""), text.replace("[4,5", "[70000,5"),
            text.replace("\"mix\"", "\"run\""), text.replace("\"version\":1", "\"version\":1,\"x\":1"),
            text.replace("\"version\":1", "\"version\":0"), Parts { name: "a".into(), ..Parts::default() }.text(),
        ];
        for bad in bad {
            assert_eq!(Parts::read(&bad), Err(STRANGE), "{bad:.300}");
        }
        assert!(Parts::read(&text.replace("\"version\":1", "\"version\":2")).unwrap_err().contains("новой"));
    }

    #[test]
    fn names_are_clean_and_free() {
        assert_eq!(clean("  a\n\tb  "), "a b");
        assert_eq!(clean(&"ж".repeat(90)).chars().count(), 40);
        assert_eq!(Parts::read(&Parts { name: "\n".into(), ..parts() }.text()).unwrap().name, "Профиль");
        let taken = ["Закат", "Закат 2"];
        assert_eq!(free("Закат", |name| taken.contains(&name)), "Закат 3");
        assert_eq!(free("Лес", |name| taken.contains(&name)), "Лес");
        assert_eq!(free(&"ж".repeat(40), |name| name.chars().count() == 40).chars().count(), 38);
    }

    #[test]
    fn long_mixes_are_told_in_one_line() {
        let all: Vec<Layer> = mix::effects().take(6).map(|e| Layer::new(e, 100)).collect();
        assert!(effects(&all).chars().count() <= 44 && effects(&all).ends_with('…'));
        assert_eq!(effects(&[all[0].clone(), all[0].clone()]), all[0].effect.name);
    }
}
