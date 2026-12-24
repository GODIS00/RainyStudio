//! The layers of the constructor: as settings, as the bytes the keyboard takes, and the hand
//! that edits them (layers.py, mix.py and layer_panel.py of the Python version).
use std::fs;
use std::path::PathBuf;

use serde_json::{Map, Value, json};

use crate::config::{folder, read_values, replace, values_json};
use crate::lang::tr;
use crate::effects::{EFFECTS, SOLID};
use crate::fx::{Effect, Frame, N, Rgb, Values};
use crate::paint::group;

pub const LIMIT: usize = 6;
pub const MODES: [&str; 5] = ["Обычный", "Сложение", "Экран", "Светлее", "Умножение"];
/// The names of paint::group, and the keys that are none of them
pub const ZONES: [(&str, i32); 5] = [("Все", 4), ("WASD", 0), ("Стрелки", 1), ("F1–F12", 2), ("Цифры", 3)];
const BREATH: u8 = 5;
/// Bytes of one layer
const ROW: usize = 48;
pub const LONGEST: usize = 4 + LIMIT * ROW + 3 * N;

#[derive(Clone, Debug, PartialEq)]
pub struct Layer {
    pub effect: &'static Effect,
    /// Percent
    pub opacity: u8,
    /// A place in MODES
    pub blend: u8,
    pub enabled: bool,
    pub keys: [bool; N],
    pub values: Values,
}

pub fn effects() -> impl Iterator<Item = &'static Effect> {
    std::iter::once(&SOLID).chain(&EFFECTS)
}

impl Layer {
    pub fn new(effect: &'static Effect, opacity: u8) -> Self {
        Self { effect, opacity, blend: 2, enabled: true, keys: [true; N], values: effect.defaults() }
    }

    /// An effect on its own
    pub fn alone(effect: &'static Effect, values: &Values) -> Self {
        Self { blend: 0, values: values.clone(), ..Self::new(effect, 100) }
    }

    pub fn visible(&self) -> bool {
        self.enabled && self.opacity > 0 && self.keys.contains(&true)
    }

    fn read(data: &Value) -> Option<Self> {
        let effect = effects().find(|e| data["effect"] == e.id)?;
        let mut layer = Self { keys: [false; N], ..Self::new(effect, 100) };
        for key in data["keys"].as_array()? {
            *layer.keys.get_mut(usize::try_from(key.as_u64()?).ok()?)? = true;
        }
        read_values(effect, data["params"].is_object().then_some(&data["params"])?, &mut layer.values);
        let number = |name: &str, most: u8| data[name].as_u64().and_then(|n| u8::try_from(n).ok()).filter(|n| *n <= most);
        layer.opacity = number("opacity", 100).unwrap_or(100);
        layer.blend = number("blend", MODES.len() as u8 - 1).unwrap_or(2);
        layer.enabled = data["enabled"] != false;
        Some(layer)
    }

    fn json(&self) -> Value {
        json!({
            "effect": self.effect.id, "opacity": self.opacity, "blend": self.blend, "enabled": self.enabled,
            "keys": (0..N).filter(|i| self.keys[*i]).collect::<Vec<_>>(), "params": values_json(self.effect, &self.values),
        })
    }
}

/// None when it is not a mix at all
pub fn read(data: &Value) -> Option<Vec<Layer>> {
    let layers: Option<Vec<Layer>> = data.as_array()?.iter().map(Layer::read).collect();
    layers.filter(|layers| (1..=LIMIT).contains(&layers.len()))
}

pub fn json(layers: &[Layer]) -> Value {
    layers.iter().map(Layer::json).collect()
}

/// The oldest firmware that draws all visible layers
pub fn firmware(layers: &[Layer]) -> u8 {
    layers.iter().filter(|l| l.visible()).map(|l| l.effect.firmware()).max().unwrap_or(8)
}

/// Names of visible layers that need the PC: sound and load
pub fn missing(layers: &[Layer]) -> Vec<&'static str> {
    let mut names = Vec::new();
    for layer in layers.iter().filter(|l| l.visible() && l.effect.fed()) {
        if !names.contains(&layer.effect.name) {
            names.push(layer.effect.name);
        }
    }
    names
}

/// The bytes for the keyboard, bottom layer first. None when no layer can run there.
/// fed: the program stays and sends levels, so every effect can.
pub fn pack(layers: &[Layer], drawing: &Frame, fed: bool) -> Option<Vec<u8>> {
    let chosen: Vec<&Layer> = layers.iter().filter(|l| l.visible() && (fed || !l.effect.fed())).collect();
    if chosen.is_empty() {
        return None;
    }
    let mut out = vec![1, chosen.len() as u8, 0, 0];
    for layer in chosen.iter().rev() {
        let (effect, values) = (layer.effect, &layer.values);
        out[2] |= u8::from(effect.sharp) | u8::from(effect.number == BREATH) << 1;
        let stops = if values.stops.is_empty() { &[[255; 3]][..] } else { &values.stops };
        out.extend([effect.number, layer.blend, layer.opacity, stops.len() as u8]);
        for n in 0..7 {
            out.extend((values.numbers.get(n).copied().unwrap_or(0) as u16).to_le_bytes());
        }
        let end = out.len() + 18;
        out.extend(stops.iter().flatten());
        out.resize(end + 11, 0);
        for key in (0..N).filter(|i| layer.keys[*i]) {
            out[end + key / 8] |= 1 << (key % 8);
        }
        let speed = effect.params.iter().position(|p| p.key == "speed");
        out.push(speed.map_or(5, |n| values.numbers[n] as u8));
    }
    if out[2] & 2 != 0 {
        out.resize(4 + LIMIT * ROW, 0);
        out.extend(drawing.iter().flatten());
    }
    Some(out)
}

/// The colouring that travels with a mix that breathes with it
pub fn drawing(blob: &[u8]) -> Option<Frame> {
    (blob.len() == LONGEST).then(|| std::array::from_fn(|i| std::array::from_fn(|n| blob[4 + LIMIT * ROW + 3 * i + n])))
}

/// Layers out of a stored mix, top layer first. None if it is damaged.
pub fn unpack(blob: &[u8]) -> Option<Vec<Layer>> {
    let [1, count @ 1..=6, flags @ 0..=3, 0, rest @ ..] = blob else { return None };
    if blob.len() != if flags & 2 != 0 { LONGEST } else { 4 + ROW * usize::from(*count) } {
        return None;
    }
    let mut layers = Vec::new();
    for row in rest.chunks(ROW).take((*count).into()) {
        let effect = effects().find(|e| e.number == row[0])?;
        let (blend, opacity, colours) = (row[1], row[2], usize::from(row[3]));
        if !(1..=6).contains(&colours)
            || usize::from(blend) >= MODES.len()
            || opacity > 100
            || row[46] & 0xfe != 0
            || !(1..=10).contains(&row[47])
            || (effect.number == BREATH && flags & 2 == 0)
        {
            return None;
        }
        let number = |n: usize| i32::from(u16::from_le_bytes([row[4 + 2 * n], row[5 + 2 * n]]));
        let mut values = effect.defaults();
        for (n, param) in effect.params.iter().enumerate() {
            values.numbers[n] = param.check(if param.key == "speed" { row[47].into() } else { number(n) });
        }
        if !effect.palette.is_empty() {
            values.stops = row[18..18 + 3 * colours].chunks(3).map(|c| [c[0], c[1], c[2]]).collect();
        }
        let keys = std::array::from_fn(|k| row[36 + k / 8] >> (k % 8) & 1 != 0);
        layers.insert(0, Layer { effect, opacity, blend, enabled: true, keys, values });
    }
    Some(layers)
}

/// The effects of a stored mix, the top one first
pub fn title(blob: &[u8]) -> String {
    let mut names: Vec<&str> = Vec::new();
    for layer in unpack(blob).unwrap_or_default() {
        if !names.contains(&layer.effect.name) {
            names.push(layer.effect.name);
        }
    }
    if names.is_empty() { "?".into() } else { names.into_iter().map(tr).collect::<Vec<_>>().join(" + ") }
}

/// What the constructor works on. The layers stand in visual order, the topmost first.
#[derive(Debug, Default, PartialEq)]
pub struct Builder {
    pub layers: Vec<Layer>,
    pub index: usize,
    /// Mixes the user has saved
    pub presets: Vec<(String, Vec<Layer>)>,
    past: Vec<Vec<Layer>>,
    future: Vec<Vec<Layer>>,
    /// The layers at the last step
    mark: Vec<Layer>,
    /// What the held button does to further keys
    adding: Option<bool>,
}

impl Builder {
    pub fn layer(&self) -> Option<&Layer> {
        self.layers.get(self.index)
    }

    pub fn layer_mut(&mut self) -> Option<&mut Layer> {
        self.layers.get_mut(self.index)
    }

    /// Opens a mix that came from elsewhere.
    pub fn show(&mut self, layers: Vec<Layer>) {
        (self.layers, self.index) = (layers, 0);
    }

    // -- undo ---------------------------------------------------------------------
    /// Called once the hand rests, so dragging a slider makes one step.
    pub fn note(&mut self) {
        if self.layers != self.mark {
            if self.past.len() >= 50 {
                self.past.remove(0);
            }
            self.past.push(std::mem::replace(&mut self.mark, self.layers.clone()));
            self.future.clear();
        }
    }

    pub fn can_undo(&self) -> bool {
        !self.past.is_empty() || self.layers != self.mark
    }

    pub fn can_redo(&self) -> bool {
        !self.future.is_empty()
    }

    pub fn undo(&mut self) -> bool {
        self.note();
        let Some(layers) = self.past.pop() else { return false };
        self.future.push(self.mark.clone());
        self.put(layers);
        true
    }

    pub fn redo(&mut self) -> bool {
        self.note();
        let Some(layers) = self.future.pop() else { return false };
        self.past.push(self.mark.clone());
        self.put(layers);
        true
    }

    /// The chosen layer stays chosen, wherever it is now.
    fn put(&mut self, layers: Vec<Layer>) {
        let mut from = vec![None; layers.len()];
        let mut spare: Vec<usize> = (0..self.layers.len()).collect();
        for exact in [true, false] {
            for (n, layer) in layers.iter().enumerate().filter(|(n, _)| from[*n].is_none()).collect::<Vec<_>>() {
                let fits = |old: &Layer| if exact { old == layer } else { old.effect == layer.effect };
                if let Some(at) = spare.iter().position(|i| fits(&self.layers[*i])) {
                    from[n] = Some(spare.remove(at));
                }
            }
        }
        let same = from.iter().position(|old| *old == Some(self.index));
        self.index = same.unwrap_or(self.index.min(layers.len().saturating_sub(1)));
        self.mark = layers.clone();
        self.layers = layers;
    }

    // -- the list -------------------------------------------------------------------
    /// A layer is dragged to another place.
    pub fn carry(&mut self, from: usize, to: usize) {
        if from < self.layers.len() && to < self.layers.len() {
            let layer = self.layers.remove(from);
            self.layers.insert(to, layer);
            self.index = to;
        }
    }

    pub fn insert(&mut self, effect: &'static Effect) {
        // The first one has nothing below it to shine through.
        self.add(Layer::new(effect, if self.layers.is_empty() { 100 } else { 75 }));
    }

    pub fn double(&mut self) {
        if let Some(layer) = self.layer().cloned() {
            self.add(layer);
        }
    }

    fn add(&mut self, layer: Layer) {
        if self.layers.len() < LIMIT {
            self.layers.insert(self.index.min(self.layers.len()), layer);
        }
    }

    pub fn delete(&mut self) {
        if self.index < self.layers.len() {
            self.layers.remove(self.index);
            self.index = self.index.min(self.layers.len().saturating_sub(1));
        }
    }

    // -- its keys -------------------------------------------------------------------
    /// A place in ZONES, or the one behind them: keys of its own
    pub fn zone(&self) -> usize {
        let keys = self.layer().map(|l| l.keys);
        ZONES.iter().position(|(_, n)| Some(group(*n)) == keys).unwrap_or(ZONES.len())
    }

    pub fn set_zone(&mut self, zone: usize) {
        if let (Some((_, n)), Some(layer)) = (ZONES.get(zone), self.layer_mut()) {
            layer.keys = group(*n);
        }
    }

    /// The first click on a full board starts a zone of its own, and giving up its last key
    /// fills the board again. A layer is never left without keys.
    pub fn key(&mut self, key: usize) {
        let Some(layer) = self.layer_mut() else { return };
        if layer.keys == [true; N] {
            layer.keys = [false; N];
        }
        let adding = !layer.keys[key];
        layer.keys[key] = adding;
        let empty = !layer.keys.contains(&true);
        if empty {
            layer.keys = [true; N];
        }
        self.adding = (!empty).then_some(adding);
    }

    /// The pointer goes on to another key with the button held.
    pub fn sweep(&mut self, key: usize) {
        let Some(adding) = self.adding else { return };
        let Some(layer) = self.layer_mut() else { return };
        let last = !adding && layer.keys.iter().filter(|on| **on).count() == 1;
        if !last {
            layer.keys[key] = adding;
        }
    }

    // -- the file -------------------------------------------------------------------
    /// Empty layers are fine here: that is what everybody starts with.
    fn read(data: &Value) -> Self {
        let layers = read(&data["stack"]).unwrap_or_default();
        let saved = data["mixes"].as_object().into_iter().flatten().take(32);
        let presets = saved
            .filter(|(name, _)| (1..=40).contains(&name.chars().count()))
            .filter_map(|(name, mix)| Some((name.clone(), read(mix)?)))
            .collect();
        Self { mark: layers.clone(), layers, presets, ..Self::default() }
    }

    pub fn text(&self) -> String {
        let mixes: Map<String, Value> = self.presets.iter().map(|(name, mix)| (name.clone(), json(mix))).collect();
        format!("{:#}\n", json!({"stack": json(&self.layers), "mixes": mixes}))
    }

    /// The settings of the Python version (studio.json)
    fn adopt(text: &str) -> Option<Self> {
        let data: Value = serde_json::from_str(text.trim_start_matches('\u{feff}')).ok()?;
        let mut builder = Self::read(&data["pc"]);
        let names: Vec<&str> = builder.layers.iter().map(|l| l.effect.id).collect();
        if data["pc"]["blank"] != true && names == ["trail", "gradient", "aurora"] {
            builder.show(Vec::new()); // an older version put it there, not the user
            builder.mark.clear();
        }
        Some(builder)
    }

    fn path() -> Option<PathBuf> {
        Some(folder()?.join("mixes.json"))
    }

    pub fn load() -> Self {
        let Some(path) = Self::path() else { return Self::default() };
        if let Ok(text) = fs::read_to_string(&path) {
            return serde_json::from_str(&text).map_or_else(
                |_| {
                    crate::config::aside(&path);
                    Self::default()
                },
                |data| Self::read(&data),
            );
        }
        let python = path.parent().and_then(|p| p.parent()).map(|p| p.to_path_buf().join("studio.json"));
        python.and_then(|path| fs::read_to_string(path).ok()).and_then(|text| Self::adopt(&text)).unwrap_or_default()
    }

    pub fn save(&self) {
        if let Some(path) = Self::path() {
            replace(&path, &self.text());
        }
    }
}

/// Typing and sound for the little pictures of the ready mixes: made up, nothing is listened to.
pub fn made_up(t: f32) -> [u8; crate::fx::LEVELS] {
    let beat = (1.0 - t % 0.5 * 5.0).max(0.0);
    std::array::from_fn(|k| {
        let n = k as f32;
        let level = match k {
            16 => 0.15 + 0.85 * beat,
            17 => 0.4 + 0.4 * beat,
            18.. => 0.0,
            _ => ((0.9 - n * 0.03) * (t * (1.3 + n * 0.37) + n).sin().abs()).clamp(0.05, 1.0),
        };
        (level * 255.0).round() as u8
    })
}

/// A layer of one colour, for a mix that shows nothing at all
pub fn darkness() -> Vec<Layer> {
    vec![Layer::alone(&SOLID, &Values { numbers: Vec::new(), stops: vec![Rgb::default()] })]
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::effects::MIXES;
    use crate::fx::Engine;

    fn effect(id: &str) -> &'static Effect {
        effects().find(|e| e.id == id).unwrap()
    }

    fn builder(ids: &[&str]) -> Builder {
        let layers: Vec<Layer> = ids.iter().map(|id| Layer::new(effect(id), 100)).collect();
        Builder { mark: layers.clone(), layers, ..Builder::default() }
    }

    fn names(builder: &Builder) -> Vec<&str> {
        builder.layers.iter().map(|l| l.effect.id).collect()
    }

    /// tests/mixes.txt comes from the Python version (tools/effects.py).
    #[test]
    fn mixes_travel_as_in_the_python_version() {
        let hex = |blob: Option<Vec<u8>>| blob.unwrap_or_default().iter().map(|b| format!("{b:02x}")).collect::<String>();
        let mut engine = Engine::new();
        for line in include_str!("../tests/mixes.txt").lines() {
            let row: Value = serde_json::from_str(line).unwrap();
            let layers = read(&row[0]).unwrap();
            assert_eq!(read(&json(&layers)), Some(layers.clone()));
            let live = pack(&layers, &[[255; 3]; N], true);
            assert!(live.is_none() || engine.set(live.as_ref().unwrap()));
            assert_eq!(hex(live), row[1], "{line}");
            let kept = pack(&layers, &[[255; 3]; N], false);
            assert_eq!(hex(kept.clone()), row[2], "{line}");
            assert_eq!(title(kept.as_deref().unwrap_or_default()), row[3]);
            assert_eq!(kept.and_then(|blob| unpack(&blob)), read(&row[4]));
        }
    }

    #[test]
    fn damaged_mixes_are_refused() {
        let blob = pack(&builder(&["fire"]).layers, &[[0; 3]; N], true).unwrap();
        assert!(unpack(&blob).is_some());
        for (at, value) in [(0, 2), (1, 0), (1, 2), (2, 2), (3, 1), (4, 200), (5, 5), (6, 101), (7, 0), (50, 2), (51, 0)] {
            let mut bad = blob.clone();
            bad[at] = value;
            assert_eq!(unpack(&bad), None, "{at}");
        }
        for text in ["[]", "5", r#"[{"effect": "fire"}]"#, r#"[{"effect": "fire", "keys": [81], "params": {}}]"#] {
            assert_eq!(read(&serde_json::from_str(text).unwrap()), None);
        }
        assert_eq!(title(&[]), "?");
    }

    #[test]
    fn the_ready_mixes_and_the_dark_one_play() {
        let mut engine = Engine::new();
        for (name, text) in MIXES {
            let layers = read(&serde_json::from_str(text).unwrap()).expect(name);
            assert!(engine.set(&pack(&layers, &[[0; 3]; N], true).unwrap()), "{name}");
            assert_eq!(firmware(&layers), 8);
        }
        assert!(engine.set(&pack(&darkness(), &[[0; 3]; N], true).unwrap()));
        assert_eq!(engine.frame(0.03, &[], &[0; 20]), [[0; 3]; N]);
    }

    #[test]
    fn steps_go_back_and_forth() {
        let mut b = builder(&["fire", "stars"]);
        assert!(!b.can_undo() && !b.undo());
        b.index = 1;
        b.layer_mut().unwrap().opacity = 40;
        b.layer_mut().unwrap().opacity = 30;
        b.note();
        b.insert(effect("rainbow"));
        assert_eq!((names(&b), b.layer().unwrap().opacity), (vec!["fire", "rainbow", "stars"], 75));
        b.index = 2;
        assert!(b.undo());
        assert_eq!((names(&b), b.index), (vec!["fire", "stars"], 1), "the same layer stays chosen");
        assert!(b.undo() && !b.can_undo() && !b.undo());
        assert_eq!(b.layers[1].opacity, 100);
        assert!(b.redo() && b.redo() && !b.redo());
        assert_eq!(names(&b), ["fire", "rainbow", "stars"]);
        assert!(b.undo());
        b.delete();
        b.note();
        assert!(!b.can_redo());
    }

    #[test]
    fn layers_change_places() {
        let mut b = builder(&["fire", "stars", "rainbow"]);
        b.carry(0, 2);
        assert_eq!((names(&b), b.index), (vec!["stars", "rainbow", "fire"], 2));
        b.carry(0, 7);
        b.delete();
        assert_eq!((names(&b), b.index), (vec!["stars", "rainbow"], 1));
        for _ in 0..9 {
            b.double();
        }
        assert_eq!(b.layers.len(), LIMIT);
        for _ in 0..9 {
            b.delete();
        }
        assert_eq!((b.layers.len(), b.index), (0, 0));
        b.double();
        b.key(3);
        b.sweep(4);
        assert!(b.layers.is_empty());
    }

    #[test]
    fn a_layer_always_has_keys() {
        let mut b = builder(&["fire"]);
        let keys = |b: &Builder| (0..N).filter(|i| b.layers[0].keys[*i]).collect::<Vec<_>>();
        assert_eq!(b.zone(), 0);
        b.key(5);
        b.sweep(6);
        b.sweep(6);
        assert_eq!((keys(&b), b.zone()), (vec![5, 6], 5));
        b.key(5); // now it takes away
        b.sweep(6);
        b.sweep(7);
        assert_eq!(keys(&b), [6]);
        b.key(6);
        assert_eq!(keys(&b).len(), N);
        b.sweep(9);
        assert_eq!(keys(&b).len(), N);
        b.set_zone(1);
        assert_eq!((keys(&b), b.zone()), (vec![32, 46, 47, 48], 1));
        b.set_zone(5);
        assert_eq!(b.zone(), 1);
    }

    #[test]
    fn the_file_comes_back() {
        let mut b = builder(&["fire", "solid"]);
        b.key(5);
        b.mark = b.layers.clone();
        b.adding = None;
        b.presets = vec![("Я".into(), b.layers.clone()), ("А".into(), vec![Layer::new(effect("load"), 0)])];
        assert_eq!(Builder::read(&serde_json::from_str(&b.text()).unwrap()), b);
        assert_eq!(Builder::read(&json!({"stack": 5, "mixes": {"x": [], "": 1}})), Builder::default());
    }

    #[test]
    fn mixes_of_the_python_version_are_taken_over() {
        let old = builder(&["trail", "gradient", "aurora"]).layers;
        let text = |blank: bool| json!({"pc": {"fx": {}, "blank": blank, "stack": json(&old), "mixes": {"Мой": json(&old)}}}).to_string();
        let taken = Builder::adopt(&text(true)).unwrap();
        assert_eq!((taken.layers.len(), taken.presets.len(), taken.can_undo()), (3, 1, false));
        let taken = Builder::adopt(&text(false)).unwrap();
        assert_eq!((taken.layers.len(), taken.presets.len(), taken.can_undo()), (0, 1, false));
        assert_eq!(Builder::adopt("{}"), Some(Builder::default()));
        assert_eq!(Builder::adopt("?"), None);
    }
}
