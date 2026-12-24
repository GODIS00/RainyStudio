//! The colouring: tools, undo, profiles and their file. The Python version's files are read
//! once, to take the user's work over, and never written.
use std::fs;
use std::path::PathBuf;

use serde_json::{Map, Value, json};

use crate::config::{colour, folder, hex, replace};
use crate::effects::PRESETS;
use crate::fx::{Frame, KEYS, N, Rgb};

const STEPS: usize = 100;
/// Longest name of a profile
pub const NAME: usize = 48;
/// The gap between a key and its cell, in key units
const GAP: f32 = 0.05;

#[derive(Clone, Copy, PartialEq)]
pub enum Tool {
    Brush,
    Select,
    Gradient,
    Erase,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Look {
    pub colours: Frame,
    /// Brightness in percent
    pub level: u8,
}

impl Look {
    /// The colours as the keyboard gets them
    pub fn frame(&self) -> Frame {
        let level = f32::from(self.level) / 100.0;
        self.colours.map(|c| c.map(|v| (f32::from(v) * level).round_ties_even() as u8))
    }
}

struct Stroke {
    start: (f32, f32),
    last: (f32, f32),
    /// The selection it began with
    base: [bool; N],
    colours: Frame,
}

pub struct Editor {
    pub look: Look,
    pub inks: [Rgb; 2],
    pub ink: usize,
    pub tool: Tool,
    pub chosen: [bool; N],
    /// The user's own, in the order they were saved
    pub profiles: Vec<(String, Look)>,
    past: Vec<Look>,
    future: Vec<Look>,
    /// The last step only moved the brightness: more of that joins it.
    dimming: bool,
    stroke: Option<Stroke>,
}

/// Left, top, right, bottom of a key in key units
fn cell(i: usize) -> [f32; 4] {
    let key = &KEYS[i];
    [key.x + GAP, key.y + GAP, key.x + key.w - GAP, key.y + 1.0 - GAP]
}

pub fn hit((x, y): (f32, f32)) -> Option<usize> {
    (0..N).find(|i| {
        let [left, top, right, bottom] = cell(*i);
        x >= left && x < right && y >= top && y < bottom
    })
}

fn blend(a: Rgb, b: Rgb, ratio: f32) -> Rgb {
    let ratio = ratio.clamp(0.0, 1.0);
    std::array::from_fn(|n| {
        let (a, b) = (f32::from(a[n]), f32::from(b[n]));
        (a + (b - a) * ratio).round_ties_even() as u8
    })
}

/// The keys of the quick choices, in the order of their buttons
pub fn group(n: i32) -> [bool; N] {
    std::array::from_fn(|i| match n {
        0 => matches!(i, 32 | 46..=48),
        1 => matches!(i, 71 | 78..=80),
        2 => (1..=12).contains(&i),
        3 => (16..=25).contains(&i),
        4 => true,
        _ => false,
    })
}

pub fn presets() -> impl Iterator<Item = (&'static str, Look)> {
    PRESETS.iter().map(|(name, text)| {
        let colours = std::array::from_fn(|i| colour(&text[6 * i..6 * i + 6]).unwrap_or_default());
        (*name, Look { colours, level: 100 })
    })
}

impl Default for Editor {
    fn default() -> Self {
        let (_, look) = presets().find(|(name, _)| *name == "Аркада").expect("a preset");
        Self {
            look,
            inks: [[0x6c, 0xe0, 0xff], [0xbc, 0x76, 0xff]],
            ink: 0,
            tool: Tool::Brush,
            chosen: [false; N],
            profiles: Vec::new(),
            past: Vec::new(),
            future: Vec::new(),
            dimming: false,
            stroke: None,
        }
    }
}

impl Editor {
    /// What to draw: the colouring, or the stroke that is being made
    pub fn colours(&self) -> &Frame {
        self.stroke.as_ref().map_or(&self.look.colours, |s| &s.colours)
    }


    /// False: nothing is different.
    pub fn put(&mut self, look: Look) -> bool {
        if look == self.look {
            return false;
        }
        let dimming = look.colours == self.look.colours;
        let old = std::mem::replace(&mut self.look, look);
        if !(dimming && self.dimming) {
            self.past.push(old);
            if self.past.len() > STEPS {
                self.past.remove(0);
            }
        }
        self.dimming = dimming;
        self.future.clear();
        true
    }

    pub fn can_undo(&self) -> bool {
        !self.past.is_empty()
    }

    pub fn can_redo(&self) -> bool {
        !self.future.is_empty()
    }

    pub fn undo(&mut self) -> bool {
        let Some(look) = self.past.pop() else { return false };
        self.future.push(std::mem::replace(&mut self.look, look));
        self.dimming = false;
        true
    }

    pub fn redo(&mut self) -> bool {
        let Some(look) = self.future.pop() else { return false };
        self.past.push(std::mem::replace(&mut self.look, look));
        self.dimming = false;
        true
    }

    /// The chosen keys, or all when none is chosen
    fn open(&self) -> [bool; N] {
        if self.chosen.contains(&true) { self.chosen } else { [true; N] }
    }

    pub fn fill(&mut self) -> bool {
        let (open, ink) = (self.open(), self.inks[self.ink]);
        let mut look = self.look.clone();
        for (colour, open) in look.colours.iter_mut().zip(open) {
            if open {
                *colour = ink;
            }
        }
        self.put(look)
    }

    pub fn sample(&self, at: (f32, f32)) -> Option<Rgb> {
        hit(at).map(|i| self.look.colours[i])
    }

    /// `more`: Ctrl is held, the selection grows or shrinks instead of starting anew.
    pub fn press(&mut self, at: (f32, f32), more: bool) {
        let base = if more { self.chosen } else { [false; N] };
        self.stroke = Some(Stroke { start: at, last: at, base, colours: self.look.colours });
        self.drag(at);
    }

    pub fn drag(&mut self, at: (f32, f32)) {
        let open = self.open();
        let Some(stroke) = &mut self.stroke else { return };
        let (dx, dy) = (at.0 - stroke.start.0, at.1 - stroke.start.1);
        match self.tool {
            Tool::Select => {
                let (left, right) = (at.0.min(stroke.start.0), at.0.max(stroke.start.0));
                let (top, bottom) = (at.1.min(stroke.start.1), at.1.max(stroke.start.1));
                self.chosen = std::array::from_fn(|i| {
                    let [l, t, r, b] = cell(i);
                    stroke.base[i] ^ (l <= right && r >= left && t <= bottom && b >= top)
                });
            }
            Tool::Gradient => {
                let length = dx * dx + dy * dy;
                if length > 0.002 {
                    for i in (0..N).filter(|i| open[*i]) {
                        let [l, t, r, b] = cell(i);
                        let (x, y) = ((l + r) / 2.0 - stroke.start.0, (t + b) / 2.0 - stroke.start.1);
                        stroke.colours[i] = blend(self.inks[0], self.inks[1], (x * dx + y * dy) / length);
                    }
                }
            }
            Tool::Brush | Tool::Erase => {
                let ink = if self.tool == Tool::Erase { [0; 3] } else { self.inks[self.ink] };
                // A quick hand must not skip keys.
                let (dx, dy) = (at.0 - stroke.last.0, at.1 - stroke.last.1);
                let steps = (((dx.abs() + dy.abs()) / 0.25) as usize).clamp(1, 200);
                for step in 1..=steps {
                    let part = step as f32 / steps as f32;
                    if let Some(i) = hit((stroke.last.0 + dx * part, stroke.last.1 + dy * part))
                        && open[i]
                    {
                        stroke.colours[i] = ink;
                    }
                }
            }
        }
        stroke.last = at;
    }

    /// Ends the stroke. True: the colouring has changed.
    pub fn release(&mut self) -> bool {
        let Some(stroke) = self.stroke.take() else { return false };
        self.put(Look { colours: stroke.colours, level: self.look.level })
    }

    // -- profiles ------------------------------------------------------------------
    /// The name as it will be saved. None: it cannot be used.
    pub fn name(text: &str) -> Option<String> {
        let name = text.trim();
        let fine = !name.is_empty() && name.chars().count() <= NAME && PRESETS.iter().all(|(n, _)| *n != name);
        fine.then(|| name.to_owned())
    }

    pub fn keep(&mut self, name: String) {
        let look = self.look.clone();
        match self.profiles.iter_mut().find(|(n, _)| *n == name) {
            Some((_, old)) => *old = look,
            None => self.profiles.push((name, look)),
        }
    }

    /// The profile with this name, also a ready one
    pub fn find(&self, name: &str) -> Option<Look> {
        let own = self.profiles.iter().find(|(n, _)| n == name).map(|(_, look)| look.clone());
        own.or_else(|| presets().find(|(n, _)| *n == name).map(|(_, look)| look))
    }

    // -- files ---------------------------------------------------------------------
    /// None: it is no file of ours. A damaged profile is left out, the others stay.
    fn read(text: &str) -> Option<Self> {
        let data: Value = serde_json::from_str(text).ok()?;
        let level = |v: &Value| v.as_u64().filter(|v| *v <= 100).map(|v| v as u8);
        let look = Look { colours: colours(&data["colours"])?, level: level(&data["brightness"]).unwrap_or(100) };
        let mut editor = Self { look, ..Self::default() };
        for (name, row) in data["profiles"].as_object().into_iter().flatten() {
            if let (Some(name), Some(colours), Some(level)) = (Self::name(name), colours(&row[0]), level(&row[1])) {
                editor.profiles.push((name, Look { colours, level }));
            }
        }
        Some(editor)
    }

    /// The colouring (editor.json) and the settings (studio.json) of the Python version
    fn adopt(colours: Option<&str>, settings: Option<&str>) -> Option<Self> {
        let parse = |text: Option<&str>| serde_json::from_str::<Value>(text?.trim_start_matches('\u{feff}')).ok();
        let settings = parse(settings).unwrap_or_default();
        let joined = json!({
            "colours": parse(colours)?, "brightness": settings["brightness"], "profiles": settings["profiles"]
        });
        Self::read(&joined.to_string())
    }

    pub fn text(&self) -> String {
        let profiles: Map<String, Value> =
            self.profiles.iter().map(|(name, look)| (name.clone(), json!([row(look), look.level]))).collect();
        json!({"colours": row(&self.look), "brightness": self.look.level, "profiles": profiles}).to_string()
    }

    fn path() -> Option<PathBuf> {
        Some(folder()?.join("colours.json"))
    }

    /// Only the colours, as the Python version writes them
    pub fn plain(&self) -> String {
        json!(row(&self.look)).to_string()
    }

    pub fn from_plain(text: &str) -> Option<Look> {
        let data: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
        Some(Look { colours: colours(&data)?, level: 100 })
    }

    pub fn load() -> Self {
        let Some(path) = Self::path() else { return Self::default() };
        if let Ok(text) = fs::read_to_string(&path) {
            return Self::read(&text).unwrap_or_else(|| {
                crate::config::aside(&path);
                Self::default()
            });
        }
        let python = path.parent().and_then(|p| p.parent()).map(|p| p.to_path_buf()).unwrap_or_default();
        let read = |name| fs::read_to_string(python.join(name)).ok();
        Self::adopt(read("editor.json").as_deref(), read("studio.json").as_deref()).unwrap_or_default()
    }

    pub fn save(&self) {
        if let Some(path) = Self::path() {
            replace(&path, &self.text());
        }
    }
}

pub fn row(look: &Look) -> Value {
    look.colours.iter().map(|c| hex(*c)).collect()
}

pub fn colours(value: &Value) -> Option<Frame> {
    let row: Option<Vec<Rgb>> = value.as_array()?.iter().map(|c| colour(c.as_str()?)).collect();
    row?.try_into().ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    const RED: Rgb = [255, 0, 0];

    fn middle(label: &str) -> (f32, f32) {
        let key = KEYS.iter().find(|k| k.label == label).unwrap();
        (key.x + key.w / 2.0, key.y + 0.5)
    }

    fn painted(editor: &Editor, ink: Rgb) -> Vec<&'static str> {
        (0..N).filter(|i| editor.look.colours[*i] == ink).map(|i| KEYS[i].label).collect()
    }

    fn red() -> Editor {
        Editor { inks: [RED, [0, 0, 255]], ..Editor::default() }
    }

    #[test]
    fn one_quick_stroke_paints_every_key_on_its_way() {
        let mut editor = red();
        editor.press(middle("Q"), false);
        editor.drag(middle("T"));
        assert!(editor.release());
        assert_eq!(painted(&editor, RED), ["Q", "W", "E", "R", "T"]);
        assert!(!editor.release());
        assert!(editor.undo() && painted(&editor, RED).is_empty() && !editor.can_undo());
        assert!(editor.redo() && painted(&editor, RED).len() == 5 && !editor.can_redo());
        editor.tool = Tool::Erase;
        editor.press(middle("W"), false);
        editor.release();
        assert_eq!(editor.look.colours[31 + 1], [0; 3]);
    }

    #[test]
    fn only_chosen_keys_take_the_ink() {
        let mut editor = red();
        editor.tool = Tool::Select;
        editor.press(middle("A"), false);
        editor.drag(middle("D"));
        assert!(!editor.release(), "a selection is no change");
        editor.press(middle("S"), true); // with Ctrl: out again
        editor.release();
        editor.tool = Tool::Brush;
        editor.press(middle("Caps"), false);
        editor.drag(middle("G"));
        editor.release();
        assert_eq!(painted(&editor, RED), ["A", "D"]);
        editor.chosen = group(1);
        editor.fill();
        assert_eq!(painted(&editor, RED), ["A", "D", "↑", "←", "↓", "→"]);
        assert_eq!([0, 1, 2, 3, 4, 5].map(|n| group(n).iter().filter(|on| **on).count()), [4, 4, 12, 10, 81, 0]);
    }

    #[test]
    fn a_gradient_goes_from_one_ink_to_the_other() {
        let mut editor = red();
        editor.tool = Tool::Gradient;
        editor.press(middle("Q"), false);
        editor.drag(middle("P"));
        editor.release();
        assert_eq!(editor.look.colours[31], RED);
        assert_eq!(editor.look.colours[40], [0, 0, 255]);
        let [r, _, b] = editor.look.colours[35];
        assert!(r > b && b > 80, "{r} {b}");
    }

    #[test]
    fn brightness_is_one_step_back() {
        let mut editor = red();
        for level in [90, 70, 50] {
            editor.put(Look { level, ..editor.look.clone() });
        }
        assert_eq!(editor.look.frame()[0], editor.look.colours[0].map(|v| (f32::from(v) / 2.0).round_ties_even() as u8));
        assert!(editor.undo() && editor.look.level == 100 && !editor.can_undo());
    }

    #[test]
    fn files_come_back_and_the_old_ones_are_understood() {
        let mut editor = red();
        editor.fill();
        editor.keep("Мой".into());
        editor.keep("Мой".into());
        let again = Editor::read(&editor.text()).unwrap();
        assert!(again.look == editor.look && again.profiles == editor.profiles && again.profiles.len() == 1);
        let row = vec!["#0A0b0c"; N];
        let settings = json!({"brightness": 97, "profiles": {"хз": [row, 40], "bad": [["#1"], 5], "Закат": [row, 1]}});
        let old = Editor::adopt(Some(&json!(row).to_string()), Some(&settings.to_string())).unwrap();
        assert_eq!((old.look.level, old.look.colours[80], old.profiles.len()), (97, [10, 11, 12], 1));
        assert_eq!((old.profiles[0].0.as_str(), old.profiles[0].1.level), ("хз", 40));
        assert!(Editor::adopt(Some("[1]"), None).is_none() && Editor::adopt(None, None).is_none());
        assert!(Editor::read("{").is_none());
        assert_eq!((Editor::name(" a "), Editor::name(" "), Editor::name("Закат")), (Some("a".into()), None, None));
        assert_eq!(presets().count(), 8);
    }

}
