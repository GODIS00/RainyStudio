#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

#[rustfmt::skip]
mod codes;
mod config;
mod device;
#[rustfmt::skip]
mod effects;
mod firmware;
mod fx;
mod journal;
mod keys;
mod lang;
mod link;
mod looks;
mod macro_page;
mod macros;
mod mix;
mod paint;
mod pc;
mod player;
mod power;
mod recorder;
mod shortcuts;
mod sound;
mod system;
mod tray;
mod updater;

use std::cell::{Cell, RefCell};
use std::path::Path;
use std::rc::Rc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::{Duration, Instant};

use slint::winit_030::winit::event::{ElementState, WindowEvent};
use slint::winit_030::winit::keyboard::{KeyCode, PhysicalKey};
use slint::winit_030::{EventResult, WinitWindowAccessor};
use slint::{
    Color, ComponentHandle, Image, Model, ModelRc, Rgba8Pixel, SharedPixelBuffer, SharedString, Timer, TimerMode, VecModel,
};

use raw_window_handle::{HasWindowHandle, RawWindowHandle};

use config::Config;
use effects::{EFFECTS, GROUPS, MIXES, PALETTES, SOLID, STOCK};
use fx::{Effect, Engine, Frame, Kind, N, Rgb, Values};
use lang::{about, tr};
use keys::{Deed, Errand, FN, Keymap, Request, Role, Verdict};
use link::{Battery, Light, NOBODY, News, Order, Scene, Slot, Word};
use mix::{Builder, Layer};
use paint::{Editor, Look, Tool};
use power::Warner;

slint::include_modules!();

/// The ready colours of the colouring page
const INKS: [Rgb; 12] = [
    [0xff, 0x57, 0x68], [0xff, 0x91, 0x56], [0xff, 0xdb, 0x71], [0x67, 0xef, 0xa9], [0x44, 0xe0, 0xde], [0x54, 0xca, 0xff],
    [0x59, 0x87, 0xff], [0x93, 0x72, 0xff], [0xd0, 0x82, 0xff], [0xff, 0x74, 0xc5], [0xff, 0xff, 0xff], [0x00, 0x00, 0x00],
];

/// The ready colours of the interface, the first one is the usual
const SEEDS: [(&str, Rgb); 6] = [
    ("Синий", config::ACCENT), ("Шалфей", [0x38, 0x78, 0x66]), ("Лаванда", [0x79, 0x60, 0xad]),
    ("Терракота", [0xa4, 0x56, 0x37]), ("Роза", [0xae, 0x52, 0x6d]), ("Графит", [0x60, 0x68, 0x75]),
];

/// Rows of the list from here on are effects of the keyboard itself.
const OWN: i32 = 1000;

/// The light of the keyboard on the screen. Over the receiver a picture takes a quarter of a
/// second, so the colours glide from one to the next.
struct Glass {
    from: Frame,
    to: Frame,
    at: Instant,
    gap: f32,
}

impl Glass {
    fn new() -> Self {
        Self { from: [[0; 3]; N], to: [[0; 3]; N], at: Instant::now(), gap: 0.03 }
    }

    fn put(&mut self, frame: Frame) {
        let gap = self.at.elapsed().as_secs_f32().clamp(0.03, 0.6);
        *self = Self { from: self.now(), to: frame, at: Instant::now(), gap };
    }

    fn now(&self) -> Frame {
        let part = self.at.elapsed().as_secs_f32() / self.gap;
        if self.gap < 0.07 || part >= 1.0 {
            return self.to; // by cable they come fast enough
        }
        std::array::from_fn(|i| {
            std::array::from_fn(|n| {
                let (a, b) = (f32::from(self.from[i][n]), f32::from(self.to[i][n]));
                (a + (b - a) * part).round() as u8
            })
        })
    }
}

struct Studio {
    config: Config,
    light: Light,
    /// When the window changed the light last. News from before that are old.
    touched: Option<Instant>,
    glass: Glass,
    watching: bool,
    words: Receiver<Word>,
    editor: Editor,
    paints: Rc<VecModel<Color>>,
    marks: Rc<VecModel<bool>>,
    engine: Engine,
    presses: pc::Presses,
    senses: pc::Senses,
    orders: Sender<Order>,
    saving: Timer,
    battery: Option<Battery>,
    warner: Warner,
    /// What the battery leaves of the brightness, in percent
    factor: u8,
    /// The program in front whose profile is on the keyboard, and the profile
    guest: Option<Frame>,
    /// When the program in front was looked at last
    looked: Instant,
    news: News,
    /// How long ago every key was down, for the picture of a pressed key
    released: [f32; N],
    deep: Rc<VecModel<f32>>,
    /// The keyboard shows its light as off.
    unlit: bool,
    /// The profile or the mix that may be replaced
    naming: String,
    builder: Builder,
    /// The keys of the chosen layer on the board
    zone: Rc<VecModel<bool>>,
    /// The mixes in the keyboard, once they are read
    stored: Option<Vec<Slot>>,
    /// The ready mixes while their window is open: an engine and a clock for each
    gallery: Vec<(Engine, f32)>,
    /// The last wish to the memory was a mix, not "none of them".
    choosing: bool,
    /// The first of those that move next
    turn: usize,
    keymap: Keymap,
    shortcuts: shortcuts::Shortcuts,
    /// The window with the parts of a .rainy file is about this.
    trade: Option<looks::Trade>,
    /// A .rainy file that waits for its name, and whether it wants the layout
    giving: Option<(looks::Parts, bool)>,
    /// The pages about the keyboard itself
    bench: device::Bench,
    updater: updater::Updater,
    /// The program ends to make room for the installer.
    leaving: bool,
    key_lights: Rc<VecModel<Color>>,
    key_legends: Rc<VecModel<SharedString>>,
    key_marks: Rc<VecModel<bool>>,
    macros: macro_page::Page,
    /// The actions on the screen, by their codes
    actions: Vec<(u16, String)>,
    /// The next key that is pressed becomes the action. The time of a first Esc
    capture: Option<Option<Instant>>,
    /// What the firmware can not do: nothing but its own effects, or the latest of ours
    barred: (bool, bool),
    /// An effect gave way to those of the keyboard for that reason. True: it was playing.
    parked: Option<bool>,
    /// The last word about a mix. The news that follow at once have nothing to add.
    told: Option<Instant>,
}

type Shared = Rc<RefCell<Studio>>;

const TITLE: &str = "Rainy Studio · Rust";
/// The version of the Python program that is copied here
const VERSION: &str = env!("CARGO_PKG_VERSION");
const NO_LINK: &str = "Нет связи";
const PLAIN: &str = "Заводская прошивка: доступны штатные эффекты и раскладка";
const WANTING: &str = "Для отправки нужна прошивка Rainy Studio";
const NOBODY_THERE: &str = "Нет связи. Подключи клавиатуру.";
const READING: &str = "Читаю миксы…";
const WRITING: &str = "Записываю микс в клавиатуру…";
const TALKING: &str = "Обмен с клавиатурой…";
const MIX_HINT: &str = "Клавиша микса включает его, а повторное нажатие возвращает штатный эффект.";
/// The constructor has no row in the list.
const NO_ROW: i32 = -5;

fn list<T: Clone + 'static>(items: impl IntoIterator<Item = T>) -> ModelRc<T> {
    ModelRc::new(VecModel::from_iter(items))
}

fn paint([r, g, b]: Rgb) -> Color {
    Color::from_rgb_u8(r, g, b)
}

impl Studio {
    fn effect(&self) -> &'static Effect {
        &EFFECTS[self.config.current]
    }

    /// What plays: the layers of the constructor, or an effect on its own
    fn layers(&self) -> Vec<Layer> {
        if self.config.mix {
            return self.builder.layers.clone();
        }
        vec![Layer::alone(self.effect(), &self.config.values[self.config.current])]
    }

    /// Whose settings are on the screen: of the effect, or of the chosen layer
    fn subject(&self) -> Option<(&'static Effect, &Values)> {
        if self.config.mix {
            return self.builder.layer().map(|layer| (layer.effect, &layer.values));
        }
        Some((self.effect(), &self.config.values[self.config.current]))
    }

    fn values_mut(&mut self) -> Option<&mut Values> {
        if self.config.mix {
            return self.builder.layer_mut().map(|layer| &mut layer.values);
        }
        self.config.values.get_mut(self.config.current)
    }

    fn blob(&self) -> Vec<u8> {
        let drawing = &self.editor.look.colours;
        let blob = mix::pack(&self.layers(), drawing, true).or_else(|| mix::pack(&mix::darkness(), drawing, true));
        blob.unwrap_or_default()
    }

    fn play(&self) {
        let seen: Vec<Layer> = self.layers().into_iter().filter(Layer::visible).collect();
        let hears = seen.iter().any(|layer| layer.effect.hears());
        let pace = seen.iter().any(|layer| layer.effect.fed()).then(|| Duration::from_millis(if hears { 33 } else { 500 }));
        let _ = self.orders.send(Order::Play(Scene { blob: self.blob(), dim: self.factor, pace }));
    }

    /// The battery has news, or its settings were changed.
    fn weigh(&mut self, app: &App, battery: Option<Battery>) {
        self.battery = battery;
        if let Some(battery) = battery
            && self.warner.check(&self.config.power, battery)
        {
            system::message("Rainy Studio", &format!("{} · {}%", tr("Низкий заряд"), battery.level), system::NIIF_WARNING);
        }
        // Between two links nothing is known of the battery, and nothing changes.
        let factor = if battery.is_some() { self.config.power.factor(battery) } else { self.factor };
        if std::mem::replace(&mut self.factor, factor) != factor && app.get_wanted() {
            self.play();
        }
    }

    /// The program in front may bring its own profile.
    fn look_around(&mut self) {
        if (self.config.rules.is_empty() && self.guest.is_none()) || self.looked.elapsed() < Duration::from_secs(1) {
            return;
        }
        self.looked = Instant::now();
        let Some(program) = system::program_in_front() else { return };
        let rule = self.config.rules.iter().find(|(app, _)| *app == program);
        let guest = rule.and_then(|(_, name)| self.editor.find(name)).map(|look| look.frame());
        if guest != self.guest {
            self.guest = guest;
            let _ = self.orders.send(Order::Guest(guest.map(Box::new)));
        }
    }

    fn show_rules(&self, app: &App) {
        app.set_rules(list(self.config.rules.iter().map(|(program, name)| Rule {
            app: program.into(),
            profile: tr(name).into(),
        })));
    }

    fn show_power(&self, app: &App) {
        let power = &self.config.power;
        let [mark1, mark2, mark3] = power.marks.map(i32::from);
        let minutes = self.news.idle.unwrap_or(1);
        app.set_energy(Energy {
            indicator: power.indicator,
            tray: power.tray,
            charging: power.charging,
            interval: power.interval.into(),
            alerts: power.alerts,
            mark1,
            mark2,
            mark3,
            save: power.save,
            threshold: power.threshold.into(),
            limit: power.limit.into(),
            rest: minutes > 0,
            rest_after: minutes.clamp(1, 100).into(),
        });
    }

    fn show_battery(&self, app: &App) {
        let charging = self.config.power.charging && self.battery.is_some_and(|b| b.powered);
        let (short, long): (SharedString, SharedString) = match self.battery {
            // The charger lifts the voltage, and with it the percentage.
            Some(Battery { full: false, .. }) if charging => (tr("Заряжается").into(), tr("Заряжается").into()),
            Some(Battery { level, .. }) if charging => (slint::format!("{level}%"), slint::format!("{} · {level}%", tr("Заряжено"))),
            Some(Battery { level, .. }) => (slint::format!("{level}%"), slint::format!("{level}%")),
            None => Default::default(),
        };
        app.set_battery(short);
        app.set_battery_status(long);
        app.set_battery_level(self.battery.map_or(0, |b| b.level.into()));
        app.set_battery_charging(self.battery.is_some_and(|b| b.powered && !b.full));
    }

    fn show_accent(&self, app: &App) {
        let accent = self.accent();
        dress(&app.global::<Theme>(), self.config.look, accent);
        self.show_keys(app); // the drawn keys are white in one look and graphite in the other
        self.show_keymap(app);
        self.show_macros(app);
        app.set_look(self.config.look.into());
        app.set_accent_follows(self.config.follow);
        app.set_own_accent(paint(accent));
        app.set_seeds(list(SEEDS.iter().map(|(name, colour)| Seed {
            name: (*name).into(),
            colour: paint(*colour),
            chosen: !self.config.follow && *colour == self.config.accent,
        })));
    }

    /// Everything that Rust has put into the window, once more in the language of now
    fn retranslate(&mut self, app: &App) {
        app.set_language(lang::index() as i32);
        app.set_rows(rows(&app.get_sought(), self.barred));
        app.set_action_groups(list(codes::CATALOG.iter().map(|(name, _)| tr(name).into()).chain([tr("Макросы").into()])));
        app.set_port(tr(self.news.port.unwrap_or(NO_LINK)).into());
        self.find_actions(app, "");
        self.show_mix_menus(app);
        self.show_places(app, app.get_places_known());
        app.set_storage_note(tr(MIX_HINT).into());
        self.show_cards(app, false);
        self.show_rules(app);
        self.show_accent(app);
        self.show(app);
        self.show_keymap(app);
        self.translate_macros(app);
        self.shortcuts.show(app);
        app.global::<Binds>().set_note(Default::default()); // a word in the old language
        self.show_battery(app);
        self.show_device(app);
        self.updater.show(app);
    }

    /// The chosen colour, or the most colourful bright one of the colouring
    fn accent(&self) -> Rgb {
        if !self.config.follow {
            return self.config.accent;
        }
        let strength = |colour: &Rgb| {
            let hsv = paint(*colour).to_hsva();
            if hsv.value > 0.15 { hsv.saturation * hsv.value } else { -1.0 }
        };
        let best = self.editor.look.colours.iter().copied().reduce(|a, b| if strength(&b) > strength(&a) { b } else { a });
        best.filter(|colour| strength(colour) >= 0.0).unwrap_or(config::ACCENT)
    }

    /// Something was changed: the preview, the keyboard and the file follow.
    fn changed(&mut self, app: &App) {
        self.engine.set(&self.blob());
        if app.get_wanted() {
            // Without a link it goes on by itself as soon as the keyboard wakes up.
            if app.get_fits() || !app.get_online() { self.play() } else { self.halt(app) }
        }
        self.saving.restart();
    }

    /// The keys of the colouring page, and which of them are chosen
    fn show_keys(&self, app: &App) {
        let level = f32::from(self.editor.look.level) / 100.0;
        let white = app.global::<Theme>().get_light();
        for (i, colour) in self.editor.colours().iter().enumerate() {
            update(&self.paints, i, on_screen(colour.map(|v| (f32::from(v) * level).round() as u8), white));
            update(&self.marks, i, self.editor.chosen[i]);
        }
    }

    /// Other keys are chosen on the colouring page.
    fn marked(&self, app: &App) {
        self.show_keys(app);
        let count = self.editor.chosen.iter().filter(|on| **on).count() as i32;
        if app.get_marked() != count {
            app.set_marked(count);
            notify(app, &if count > 0 { format!("{} {count}/81", tr("Выбрано клавиш")) } else { tr("Изменения сохраняются на этом ПК").into() });
        }
    }

    fn show_editor(&self, app: &App) {
        self.show_cards(app, false);
    }

    /// fresh: the pictures have other colours now
    fn show_cards(&self, app: &App, fresh: bool) {
        self.show_keys(app);
        app.set_dimming(self.editor.look.level.into());
        app.set_can_undo(self.editor.can_undo());
        app.set_can_redo(self.editor.can_redo());
        let own = self.editor.profiles.iter().map(|(name, _)| Entry { text: name.into(), ..Default::default() });
        app.set_delete_menu(list(own));
        // A new model would throw away the cards under the mouse.
        let cards: Vec<Profile> = self
            .looks()
            .map(|(name, look, own)| Profile {
                name: if own { name } else { tr(name) }.into(),
                picture: thumbnail(&look.colours, app.global::<Theme>().get_highest()),
                chosen: *look == self.editor.look,
                own,
            })
            .collect();
        let model = app.get_profiles();
        if model.row_count() == cards.len() {
            for (i, card) in cards.into_iter().enumerate() {
                let old = model.row_data(i).unwrap_or_default();
                if fresh || old.name != card.name || old.chosen != card.chosen || (card.chosen && card.own) {
                    model.set_row_data(i, card);
                }
            }
        } else {
            app.set_profiles(list(cards));
            app.set_looks(list(self.looks().enumerate().map(|(id, (name, ..))| Row { id: id as i32, text: tr(name).into(), off: false })));
            self.show_rules(app);
        }
    }

    /// All profiles as they stand in the row: the user's own first
    fn looks(&self) -> impl Iterator<Item = (&str, std::borrow::Cow<'_, Look>, bool)> {
        use std::borrow::Cow;
        let own = self.editor.profiles.iter().map(|(name, look)| (name.as_str(), Cow::Borrowed(look), true));
        own.chain(paint::presets().map(|(name, look)| (name, Cow::Owned(look), false)))
    }

    /// The colouring was changed.
    fn edited(&mut self, app: &App) {
        self.show_editor(app);
        notify(app, "Изменения в редакторе");
        self.engine.set(&self.blob()); // one effect breathes with these colours
        if app.get_live() && app.get_online() {
            self.apply(app);
        }
        self.saving.restart();
    }

    fn apply(&self, app: &App) {
        app.set_wanted(false);
        if app.get_linked() && !app.get_online() {
            return notify(app, WANTING);
        }
        notify(app, "Передаю профиль…");
        if self.config.follow {
            self.show_accent(app);
        }
        let _ = self.orders.send(Order::Paint(Box::new(self.editor.look.frame())));
    }

    fn start(&mut self, app: &App) {
        if app.get_linked() && !app.get_online() {
            return notify(app, WANTING);
        }
        app.set_wanted(true);
        // Nothing changes for the keyboard when something plays there already, so no news come.
        notify(app, &if self.news.playing { self.plays() } else { "Запуск эффекта с ПК…".into() });
        self.light.level = app.get_level() as u8;
        self.touched = Some(Instant::now());
        let _ = self.orders.send(Order::Level(self.light.level));
        self.play();
    }

    fn halt(&self, app: &App) {
        app.set_wanted(false);
        notify(app, "Включаю штатные эффекты…");
        let _ = self.orders.send(Order::Stop);
    }

    fn keep_profile(&mut self, app: &App, name: String) {
        notify(app, &format!("Файл сохранён · {name}"));
        self.editor.keep(name);
        self.show_editor(app);
        self.saving.restart();
    }

    fn show_inks(&self, app: &App) {
        app.set_ink(self.editor.ink as i32);
        app.set_inks(list(self.editor.inks.map(paint)));
        app.invoke_show_ink(paint(self.editor.inks[self.editor.ink]));
    }

    fn save(&self) {
        self.config.save();
        self.editor.save();
        self.builder.save();
    }

    fn stops(&self) -> Vec<Rgb> {
        self.subject().map(|(_, values)| values.stops.clone()).unwrap_or_default()
    }

    // -- the constructor --------------------------------------------------------------
    /// The layers were changed.
    fn layered(&mut self, app: &App) {
        self.show(app);
        self.changed(app);
    }

    /// The list of layers and what stands below it
    fn show_layers(&self, app: &App) {
        let layers = &self.builder.layers;
        let rows: Vec<Stratum> = layers
            .iter()
            .map(|layer| Stratum {
                name: tr(layer.effect.name).into(),
                on: layer.enabled,
                seen: layer.visible(),
                keyless: !layer.keys.contains(&true),
            })
            .collect();
        if app.get_layers().iter().ne(rows.iter().cloned()) {
            app.set_layers(list(rows));
        }
        app.set_layer(self.builder.index as i32);
        app.set_can_step_back(self.builder.can_undo());
        app.set_can_step_forward(self.builder.can_redo());
        if self.config.mix {
            app.set_firmware(mix::firmware(layers).into());
        }
        let shown = self.config.mix && !self.config.stock && app.get_building();
        let keys = self.builder.layer().map(|layer| layer.keys).filter(|keys| shown && *keys != [true; N]);
        for (i, on) in keys.unwrap_or([false; N]).into_iter().enumerate() {
            update(&self.zone, i, on);
        }
        if let Some(layer) = self.builder.layer() {
            app.set_layer_effect(tr(layer.effect.name).into());
            app.set_layer_effect_number(mix::effects().position(|e| e == layer.effect).map_or(0, |n| n as i32));
            app.set_zone(self.builder.zone() as i32);
            app.set_zone_count(layer.keys.iter().filter(|on| **on).count() as i32);
            app.set_blend(layer.blend.into());
            app.set_opacity_of_layer(layer.opacity.into());
        }
    }

    /// The menus of the constructor. An older firmware does not know every effect.
    fn show_mix_menus(&self, app: &App) {
        let old = app.get_online() && app.get_version() < 10;
        let entry = |effect: &Effect| Entry { text: tr(effect.name).into(), off: old && effect.firmware() > 8, ..Default::default() };
        app.set_effect_menu(list(mix::effects().map(entry)));
        let groups = GROUPS.iter().enumerate();
        app.set_effect_groups(list(groups.map(|(n, _)| Cluster { entries: list(EFFECTS.iter().filter(|e| e.group == n).map(entry)) })));
        let titles = GROUPS.iter().map(|title| Entry { text: tr(title).into(), more: true, ..Default::default() });
        app.set_group_menu(list(std::iter::once(entry(&SOLID)).chain(titles)));
        let own = || self.builder.presets.iter().map(|(name, _)| Entry { text: name.into(), ..Default::default() });
        app.set_own_mixes(list(own()));
        let mut lines = vec![Entry { text: slint::format!("{}…", tr("Готовые композиции")), ..Default::default() }];
        lines.extend(own());
        if lines.len() == 1 {
            lines.push(Entry { text: tr("Нет сохранённых миксов").into(), off: true, ..Default::default() });
        } else {
            lines.push(Entry { text: tr("Удалить").into(), more: true, line: true, ..Default::default() });
        }
        lines[1].line = true;
        app.set_mix_menu(list(lines));
    }

    /// Opens a mix in the constructor.
    fn open_mix(&mut self, app: &App, layers: Vec<Layer>) {
        self.builder.show(layers);
        if self.barred.0 {
            self.saving.restart();
            return notify(app, WANTING);
        }
        (self.config.mix, self.config.stock) = (true, false);
        app.set_building(true);
        self.layered(app);
    }

    fn keep_mix(&mut self, app: &App, name: String) {
        let layers = self.builder.layers.clone();
        match self.builder.presets.iter_mut().find(|(n, _)| *n == name) {
            Some((_, old)) => *old = layers,
            None => self.builder.presets.push((name, layers)),
        }
        self.show_mix_menus(app);
        self.saving.restart();
    }

    // -- the mixes in the keyboard --------------------------------------------------------
    fn show_places(&self, app: &App, known: bool) {
        let empty = vec![Slot::default(); link::SLOTS.into()];
        app.set_places(list(self.stored.as_ref().filter(|_| known).unwrap_or(&empty).iter().map(|slot| Place {
            name: slot.blob.as_deref().map(mix::title).unwrap_or("?".into()).into(),
            filled: slot.filled,
            chosen: slot.chosen,
            whole: slot.blob.is_some(),
        })));
        app.set_places_known(known);
    }

    /// The keyboard is at work. The buttons come back with its answer.
    fn occupy(&mut self, app: &App, note: &str, order: Order) {
        let there = app.get_online();
        app.set_storage_note(tr(if there { note } else { NOBODY_THERE }).into());
        self.show_places(app, false);
        if there {
            let _ = self.orders.send(order);
        }
    }

    /// The mix for the memory. Asks or explains when it is not that simple.
    /// sure: the user knows that some layers stay behind and that the place is taken.
    fn store(&mut self, app: &App, place: u8, sure: i32) {
        const TITLE: &str = "Записать в клавиатуру";
        let layers = &self.builder.layers;
        let alone: Vec<Layer> = layers.iter().filter(|layer| !layer.effect.fed()).cloned().collect();
        if app.get_online() && app.get_version() < 10 && mix::firmware(&alone) >= 10 {
            return warn(app, TITLE, "Нужна прошивка V10. Она есть в настройках.");
        }
        let lost = mix::missing(layers).into_iter().map(tr).collect::<Vec<_>>().join(", ");
        let Some(blob) = mix::pack(layers, &self.editor.look.colours, false) else {
            let why = if lost.is_empty() { tr("Включи хотя бы один слой").into() } else { format!("{}: {lost}", tr("Без программы не работают")) };
            return warn(app, TITLE, &why);
        };
        let question = |kind: i32, text: &str| {
            app.set_question_about(place.into());
            app.set_question_text(lang::say(text).into());
            app.set_question(kind);
        };
        if !lost.is_empty() && sure == 0 {
            return question(7, &format!("{}: {lost}\n{}", tr("Без программы не работают"), tr("Записать остальные слои?")));
        }
        let taken = self.stored.as_ref().is_some_and(|slots| slots[usize::from(place)].filled);
        if app.get_storage() && taken && sure != 6 {
            return question(6, "Заменить микс в этом слоте?");
        }
        if !app.get_online() {
            return notify(app, NOBODY_THERE);
        }
        app.set_wanted(false);
        app.set_live(false);
        notify(app, WRITING);
        self.occupy(app, WRITING, Order::Keep(blob, place));
    }

    fn choose_place(&mut self, app: &App, place: u8) {
        app.set_wanted(false);
        app.set_live(false);
        self.choosing = place != NOBODY;
        self.occupy(app, READING, Order::Choose(place));
    }

    /// Everything the keyboard answers about its mixes
    fn answer(&mut self, app: &App, word: Word) {
        let hint = |note: &str| SharedString::from(tr(if note.is_empty() { MIX_HINT } else { note }));
        match word {
            Word::Slots(slots) => {
                self.stored = Some(slots);
                if [tr(READING), tr(WRITING), ""].contains(&app.get_storage_note().as_str()) {
                    app.set_storage_note(tr(MIX_HINT).into());
                }
                return self.show_places(app, true);
            }
            Word::Kept(note) => {
                notify(app, if note.is_empty() { "Микс играет сам. Программу можно закрыть." } else { note });
                app.set_storage_note(hint(note));
            }
            Word::Chosen(note) => {
                notify(app, if !note.is_empty() { note } else if self.choosing { "Микс из памяти клавиатуры" } else { "Штатные эффекты включены" });
                app.set_storage_note(hint(note));
            }
            Word::Layout(layers, deed) => return self.learn_keys(app, *layers, deed),
            Word::Macros(raw, layers, plan) => {
                self.learn_keys(app, *layers, Deed::Read);
                return self.learn_macros(app, raw, plan.map(|plan| *plan));
            }
            Word::Keys(busy, layers) => {
                self.learn_keys(app, *layers, Deed::Read);
                notify(app, "Назначение записано в клавиатуру и проверено");
                let busy: Vec<String> = busy.iter().map(u8::to_string).collect();
                app.set_storage_note(if busy.is_empty() {
                    tr("Готово: Fn + 1…5 переключают миксы, даже без программы.").into()
                } else {
                    slint::format!("{}: Fn + {}", tr("Эти клавиши заняты, их назначение не изменено"), busy.join(", "))
                });
            }
            Word::Failed(note) => {
                self.keymap.failed();
                self.show_keymap(app);
                self.macros_failed(app);
                notify(app, note);
                app.set_storage_note(tr(note).into());
            }
            Word::Facts(facts) => return self.learn_facts(app, facts),
            Word::Unlit(note) => return self.unlit(app, note),
            Word::Board(target, found) => return self.learn_board(app, target, found),
            Word::Flashing(percent) => return app.global::<Machine>().set_percent(percent.into()),
            Word::Flashed(done) => return self.flashed(app, done),
            _ => return,
        }
        self.told = Some(Instant::now());
    }

    // -- the keys ---------------------------------------------------------------------------
    fn show_keymap(&self, app: &App) {
        let keymap = &self.keymap;
        let theme = app.global::<Theme>();
        let picture = keymap.picture();
        let colour = |role: Role| match role {
            Role::Usual => Color::default(),
            Role::Changed => theme.get_role_changed(),
            Role::System => theme.get_role_system(),
            Role::WithFn => theme.get_role_fn(),
        };
        let role = colour(picture[keymap.target].0);
        app.set_key_role(if role.alpha() == 0 { theme.get_key() } else { role });
        for (i, (role, legend)) in picture.into_iter().enumerate() {
            update(&self.key_lights, i, colour(role));
            update(&self.key_legends, i, legend.into());
            update(&self.key_marks, i, i == keymap.target);
        }
        app.set_key_layer(keymap.layer as i32);
        // Nothing was read yet and nothing can be: say why instead of waiting.
        let lost = keymap.codes.is_none() && !app.get_linked();
        let title = keymap.heading().unwrap_or_else(|| tr(if lost { NOBODY_THERE } else { "Чтение раскладки…" }).into());
        app.set_key_title(title.into());
        let (from, to) = keymap.pair().unwrap_or_default();
        app.set_key_from(from.into());
        app.set_key_to(to.into());
        app.set_key_state(tr(keymap.state()).into());
        app.set_key_locked(keymap.locked());
        app.set_keys_busy(keymap.busy || lost);
        app.set_can_undo_keys(keymap.can_undo());
        app.set_capturing(self.capture.is_some());
        let (mods, current) = (app.get_held() as u16, keymap.current());
        let actions = self.actions.iter().map(|(code, text)| Action {
            text: text.into(),
            on: current == Some(Keymap::with(*code, mods)),
        });
        let (model, actions) = (app.get_actions(), actions.collect::<Vec<_>>());
        if model.row_count() == actions.len() && model.iter().zip(&actions).all(|(a, b)| a.text == b.text) {
            for (i, action) in actions.into_iter().enumerate() {
                if model.row_data(i).is_some_and(|old| old.on != action.on) {
                    model.set_row_data(i, action);
                }
            }
        } else {
            app.set_actions(list(actions));
        }
    }

    /// The actions of the chosen group, or those a search has found
    fn find_actions(&mut self, app: &App, query: &str) {
        if !query.trim().is_empty() {
            app.set_action_group(-1);
        } else if app.get_action_group() < 0 {
            app.set_action_group(0);
        }
        self.actions = self.keymap.actions(app.get_action_group().max(0) as usize, query);
        self.show_keymap(app);
    }

    fn read_keys(&mut self, app: &App) {
        if app.get_linked() {
            notify(app, TALKING);
            let _ = self.orders.send(Order::Layout);
        } else {
            self.keymap.errand = None;
            notify(app, NOBODY_THERE);
        }
        self.show_keymap(app);
    }

    fn assign(&mut self, app: &App, code: u16) {
        match self.keymap.assign(code, self.news.version) {
            Verdict::Nothing => {}
            Verdict::Refused(note) => notify(app, note),
            Verdict::Ask(request, text) => {
                self.keymap.asked = Some(request);
                app.set_question_text(text.into());
                app.set_question(8);
            }
            Verdict::Go(request) => self.change_keys(app, request),
        }
        self.show_keymap(app);
    }

    /// Writes into the memory of the keyboard.
    fn change_keys(&mut self, app: &App, request: Request) {
        if !app.get_linked() {
            self.keymap.failed();
            return notify(app, NOBODY_THERE);
        }
        notify(app, TALKING);
        self.keymap.busy = true;
        self.show_keymap(app);
        let _ = self.orders.send(Order::Change(request));
    }

    fn undo_keys(&mut self, app: &App) {
        if let Some(request) = self.keymap.undo() {
            self.change_keys(app, request);
        }
    }

    /// The keyboard has told what its keys do.
    fn learn_keys(&mut self, app: &App, layers: keys::Layers, deed: Deed) {
        let (read, note) = match deed {
            Deed::Read => (true, "Раскладка прочитана с клавиатуры"),
            Deed::Assigned(..) => (false, "Назначение записано в клавиатуру и проверено"),
            Deed::Restored(_) => (false, "Раскладка восстановлена"),
        };
        notify(app, note);
        if self.keymap.learn(layers, deed) && !self.keymap.keep() {
            notify(app, "keymap-backup.json · Ошибка чтения");
        }
        self.show_keymap(app);
        self.show_macros(app);
        match self.keymap.errand.take().filter(|_| read) {
            Some(Errand::Export(path)) => match std::fs::write(path, Keymap::export(&layers)) {
                Ok(()) => notify(app, "Файл сохранён"),
                Err(error) => warn(app, "Конфигурации", &error.to_string()),
            },
            Some(Errand::Give(path, parts)) => self.finish_look(app, &path, *parts, layers),
            Some(Errand::All(path)) => self.finish_all(app, &path, Some(layers)),
            Some(Errand::Import(target)) => match self.keymap.changes(&target, self.news.version) {
                Err(note) => warn(app, "Конфигурации", &note),
                Ok(lines) if lines.is_empty() => notify(app, "Нет изменений"),
                Ok(lines) => {
                    let text = format!(
                        "{} ({})\n{}\n\n{}",
                        tr("Изменения клавиш"),
                        lines.len(),
                        tr("Проверь назначения. Системные клавиши отмечены ⚠. Не отключай клавиатуру."),
                        lines[..lines.len().min(5)].join("\n"),
                    );
                    app.set_import_lines(list(lines.into_iter().map(Into::into)));
                    self.keymap.asked = Some(Request::Restore { layers: target, expected: Box::new(layers) });
                    app.set_question_text(text.into());
                    app.set_question(10);
                }
            },
            None => {}
        }
    }

    fn stop_capture(&mut self, app: &App) {
        if self.capture.take().is_some() {
            self.show_keymap(app);
        }
    }

    /// A key was pressed while the page waits for one.
    fn captured(&mut self, app: &App, key: PhysicalKey) {
        let PhysicalKey::Code(key) = key else { return };
        let first = self.capture.flatten();
        if key == KeyCode::Escape && first.is_none() {
            // Once, with a pause after it, it is the wanted key. Twice cancels.
            self.capture = Some(Some(Instant::now()));
            return;
        }
        self.stop_capture(app);
        if key == KeyCode::Escape {
            return notify(app, "Назначение отменено");
        }
        match keys::pressed(key) {
            Some(code) => self.assign_held(app, code),
            None => notify(app, "Эту клавишу нельзя назначить"),
        }
    }

    fn assign_held(&mut self, app: &App, code: u16) {
        self.assign(app, Keymap::with(code, app.get_held() as u16));
    }

    /// The little pictures of the ready mixes go on, a few of them at a time.
    fn stir(&mut self, app: &App, passed: f32) {
        if !app.get_gallery() {
            return self.gallery.clear();
        }
        let (model, unlit) = (app.get_ready_mixes(), app.global::<Theme>().get_highest());
        let turn = self.turn;
        for n in (turn..turn + 4).map(|n| n % MIXES.len()) {
            let Some((engine, clock)) = self.gallery.get_mut(n) else { return };
            let step = (passed * MIXES.len() as f32 / 4.0).min(0.2) / 2.0;
            let mut frame = [[0; 3]; N];
            for _ in 0..2 {
                *clock += step;
                let random = (*clock * 7919.0).fract();
                let pressed = [((*clock * 104.729).fract() * N as f32) as u8];
                let pressed = if random < step * 2.5 { &pressed[..] } else { &[] };
                frame = engine.frame(step, pressed, &mix::made_up(*clock));
            }
            let picture = thumbnail(&frame.map(|light| light.map(lifted)), unlit);
            model.set_row_data(n, Profile { name: tr(MIXES[n].0).into(), picture, ..Default::default() });
        }
        self.turn = (turn + 4) % MIXES.len();
    }

    /// The settings of an effect of the keyboard
    fn show_own(&mut self, app: &App) {
        self.senses.listen(false);
        let light = self.light;
        let (name, _) = STOCK.get(light.mode as usize).copied().unwrap_or(STOCK[1]);
        app.set_current(OWN + i32::from(light.mode));
        app.set_name(tr(name).into());
        app.set_about(tr(if self.barred.0 {
            "Эффекты с ПК и конструктор заработают после установки прошивки."
        } else {
            "Штатный эффект применяется сразу. Превью показывает подсветку клавиатуры."
        }).into());
        app.set_firmware(8);
        self.show_light(app);
        app.set_slides(Default::default());
        app.set_choices(Default::default());
        app.set_toggles(Default::default());
        app.set_stops(Default::default());
    }

    fn show_light(&self, app: &App) {
        app.set_level(self.light.level.into());
        app.set_speed(self.light.speed.into());
        app.set_hue(self.light.hue.into());
        app.set_saturation(self.light.saturation.into());
    }

    /// The keyboard takes its own effect at once, there is no button for it.
    fn send_light(&mut self, app: &App) {
        if app.get_linked() {
            self.touched = Some(Instant::now());
            app.set_wanted(false);
            let _ = self.orders.send(Order::Light(self.light));
        }
    }

    fn hear(&mut self, app: &App) {
        while let Ok(word) = self.words.try_recv() {
            match word {
                Word::Mirror(mirror) => {
                    self.unlit = mirror.mode == 0 || mirror.level == 0;
                    self.glass.put(mirror.frame);
                }
                Word::News(news) => self.learn(app, news),
                word => self.answer(app, word),
            }
        }
    }

    fn learn(&mut self, app: &App, news: News) {
        // Linked: it answers. Online: it can also show what this program draws.
        let (linked, ready) = (news.port.is_some(), news.ready());
        let online = linked;
        let settled = self.touched.is_none_or(|at| at.elapsed() > Duration::from_millis(1500));
        let was = Light { level: news.light.level, ..self.news.light };
        let brighter = !settled && was == news.light && self.news.light != news.light;
        let was = Light { hue: news.light.hue, saturation: news.light.saturation, ..self.news.light };
        let tinted = !settled && was == news.light && self.news.light != news.light;
        if online && settled && news.light != self.light {
            let mode = self.light.mode;
            self.light = news.light; // a key of the keyboard, or the first look at it
            if self.config.stock && mode != self.light.mode {
                self.show_own(app);
            }
            self.show_light(app);
        }
        if online {
            self.weigh(app, news.battery);
        }
        self.show_battery(app);
        let other = app.get_online() != ready || app.get_version() != i32::from(news.version);
        app.set_linked(linked);
        app.set_online(ready);
        app.set_version(news.version.into());
        if other {
            self.show_mix_menus(app);
        }
        if linked {
            self.bar(app, (!ready, ready && news.version < 10)); // without an answer nothing new is known
        }
        if !online {
            self.stored = None;
            if app.get_storage() && !app.get_places_known() {
                app.set_storage_note(tr(NOBODY_THERE).into());
            }
        }
        app.set_port(tr(news.port.unwrap_or(NO_LINK)).into());
        app.set_playing(news.playing);
        if online && !news.playing && !news.note.is_empty() {
            app.set_wanted(false); // the keyboard went its own way
        }
        let old = std::mem::replace(&mut self.news, news);
        match (old.port, self.news.port) {
            (Some(_), None) => journal::info(&format!("No answer from the keyboard: {}", self.news.note)),
            (old, Some(port)) if old != Some(port) => {
                journal::info(&format!("Keyboard found: {port}, extension V{}.{}", self.news.version, self.news.minor));
            }
            _ => {}
        }
        if self.news.idle != old.idle && self.news.idle.is_some() {
            self.show_power(app);
        }
        if online != old.port.is_some() {
            if !online {
                self.keymap.failed();
                self.macros_lost(app);
            } else if self.keymap.codes.is_none() && app.get_page() == 2 {
                let _ = self.orders.send(Order::Layout);
            } else if self.wants_macros() && app.get_page() == 3 {
                let _ = self.orders.send(Order::Macros);
            }
            self.show_keymap(app);
        }
        let news = &self.news;
        let mixed = "Микс из памяти клавиатуры";
        let text = if !news.note.is_empty() {
            news.note.into()
        } else if !online || self.told.take().is_some_and(|at| at.elapsed() < Duration::from_millis(500)) {
            return;
        } else if news.guest {
            tr("Горит профиль приложения").into()
        } else if news.playing && brighter {
            format!("{} {}", tr("Яркость клавиатуры"), news.light.level)
        } else if news.playing {
            self.plays()
        } else if news.painted && news.paints != old.paints {
            "Цвета применены".into()
        } else if news.painted && !old.painted {
            "Связь восстановлена, последний профиль возвращён".into()
        } else if old.port.is_none() {
            self.connected()
        } else if (old.playing || old.painted || old.mix != news.mix) && !news.painted {
            if news.mix { mixed } else { "Штатные эффекты включены" }.into()
        } else if tinted && !news.painted {
            "Цвет эффекта записан в клавиатуру".into()
        } else if news.light != old.light && !news.painted {
            format!("Rainy 75 Pro   ·   Штатный режим   ·   {}", STOCK.get(news.light.mode as usize).unwrap_or(&STOCK[1]).0)
        } else {
            return;
        };
        notify(app, &text);
    }

    /// Another firmware answers: what it can not do is grey, and nothing of that stays chosen.
    fn bar(&mut self, app: &App, barred: (bool, bool)) {
        if self.barred == barred {
            return;
        }
        let opened = self.barred.0 && !barred.0 || self.barred.1 && !barred.1;
        self.barred = barred;
        app.set_locked(barred.0);
        app.set_rows(rows(&app.get_sought(), barred));
        let stuck = barred.0 || barred.1 && !self.config.mix && self.effect().firmware() > 8;
        if stuck && !self.config.stock {
            self.parked = Some(app.get_wanted());
            app.set_wanted(false);
            let _ = self.orders.send(Order::Stop);
            self.config.stock = true;
        } else if opened && let Some(playing) = self.parked.take().filter(|_| !stuck && self.config.stock) {
            self.config.stock = false;
            if playing {
                app.set_wanted(true);
                self.play();
            }
        }
        self.show(app);
    }

    fn plays(&self) -> String {
        format!("Играет в клавиатуре   ·   {}", if self.config.mix { "Конструктор" } else { self.effect().name })
    }

    fn connected(&self) -> String {
        if !self.news.ready() {
            return PLAIN.into();
        }
        format!("Клавиатура подключена   ·   {}", if self.news.painted { "Свой профиль" } else { "Штатные эффекты" })
    }

    /// All settings of the chosen effect, onto the screen.
    fn show(&mut self, app: &App) {
        app.set_stock(self.config.stock);
        app.set_mixing(self.config.mix && !self.config.stock);
        self.show_layers(app);
        if self.config.stock {
            return self.show_own(app);
        }
        let layers = self.layers();
        self.senses.listen(layers.iter().any(|layer| layer.visible() && layer.effect.hears()));
        app.set_level(self.light.level.max(1).into());
        app.set_firmware(mix::firmware(&layers).into());
        let subject = self.subject().map(|(effect, values)| (effect, values.clone()));
        if self.config.mix {
            app.set_current(NO_ROW);
            let open = subject.as_ref().filter(|_| app.get_building());
            app.set_name(open.map_or(tr("Конструктор").into(), |(effect, _)| slint::format!("{}  ·  {}", tr("Конструктор"), tr(effect.name))));
            let strobe = layers.iter().find(|layer| layer.enabled && layer.effect.id == "strobe");
            app.set_about(match strobe {
                Some(layer) => about(layer.effect).into(),
                None if open.is_some() => tr("Клавиши слоя выбирай на схеме: щёлкай или веди мышью. Верхний слой рисуется поверх остальных.").into(),
                None => Default::default(),
            });
        } else {
            let effect = self.effect();
            app.set_current(self.config.current as i32);
            app.set_name(tr(effect.name).into());
            let more = if effect.reactive { tr("Реагирует во всех программах.") } else { "" };
            app.set_about(format!("{} {more}", about(effect)).trim_end().into());
        }
        let Some((effect, values)) = subject else {
            app.set_slides(Default::default());
            app.set_choices(Default::default());
            app.set_toggles(Default::default());
            return app.set_stops(Default::default());
        };
        app.set_single(effect.id == "solid");
        let palettes = PALETTES.iter().enumerate().map(|(i, (name, stops))| Entry {
            text: tr(name).into(),
            line: i == 0,
            stops: list(stops.iter().map(|s| paint(*s))),
            ..Default::default()
        });
        app.set_palette_menu(list(std::iter::once(Entry { text: tr("Как задумано").into(), ..Default::default() }).chain(palettes)));
        let (mut slides, mut choices, mut toggles) = (Vec::new(), Vec::new(), Vec::new());
        for (id, (param, value)) in effect.params.iter().zip(&values.numbers).enumerate() {
            let (id, value) = (id as i32, *value);
            match param.kind {
                Kind::Slider(lo, hi, unit) => {
                    slides.push(Slider { id, label: tr(param.label).to_uppercase().into(), lo, hi, unit: units(unit).into(), value });
                }
                Kind::Choice(options) => {
                    let options = list(options.iter().map(|o| SharedString::from(tr(o))));
                    choices.push(Choice { id, label: tr(param.label).to_uppercase().into(), options, value });
                }
                Kind::Toggle => toggles.push(Toggle { id, label: tr(param.label).into(), on: value != 0 }),
            }
        }
        app.set_slides(list(slides));
        app.set_choices(list(choices));
        app.set_toggles(list(toggles));
        self.show_stops(app);
    }

    fn show_stops(&self, app: &App) {
        app.set_stops(list(self.stops().iter().map(|s| paint(*s))));
    }

    fn set_stops(&mut self, app: &App, stops: Vec<Rgb>) {
        if let Some(values) = self.values_mut() {
            values.stops = stops;
        }
        self.show_stops(app);
        self.changed(app);
    }
}

/// The ready mixes and their names
fn ready_mixes() -> impl Iterator<Item = (&'static str, Vec<Layer>)> {
    MIXES.iter().filter_map(|(name, text)| Some((*name, mix::read(&serde_json::from_str(text).ok()?)?)))
}

fn update<T: Clone + PartialEq + 'static>(model: &VecModel<T>, row: usize, value: T) {
    if model.row_data(row).as_ref() != Some(&value) {
        model.set_row_data(row, value);
    }
}

/// How a key looks with this light. Dim LEDs still read as their colour.
fn on_screen(light: Rgb, white: bool) -> Color {
    let most = f32::from(light.into_iter().max().unwrap_or(0));
    if most <= 8.0 {
        return Color::default(); // the bare cap
    }
    if white {
        // A white cap takes the colour of the light, the more the brighter it is.
        let part = (most / 255.0).powf(0.6);
        return paint(light.map(|v| (255.0 * (1.0 - part) + f32::from(v) * part * 255.0 / most).round() as u8));
    }
    if most >= 110.0 {
        return paint(light);
    }
    let lift = (0.25 * 255.0 + 0.75 * most) / most;
    paint(light.map(|v| (f32::from(v) * lift).round() as u8))
}

/// Everything but letters, digits, the space bar and F1 to F12
fn side(label: &str) -> bool {
    label.chars().count() > 1 && label != "Space" && !label[1..].bytes().all(|b| b.is_ascii_digit()) || "↑↓←→".contains(label)
}

/// A little keyboard for the card of a profile
fn thumbnail(colours: &Frame, unlit: Color) -> Image {
    const SCALE: f32 = 13.4;
    let (width, height) = (224, 84);
    let mut picture = SharedPixelBuffer::<Rgba8Pixel>::new(width, height);
    let pixels = picture.make_mut_slice();
    let unlit = [unlit.red(), unlit.green(), unlit.blue()];
    for (key, colour) in fx::KEYS.iter().zip(colours) {
        let [r, g, b] = if *colour == [0; 3] { unlit } else { *colour };
        let at = |v: f32| (v * SCALE).round() as usize;
        let (left, right) = (at(key.x + 0.1), at(key.x + key.w - 0.1));
        let (top, bottom) = (at(key.y + 0.1), at(key.y + 0.9));
        for y in top..bottom {
            let round = usize::from(y == top || y + 1 == bottom); // a hint of round corners
            let row = y * width as usize;
            pixels[row + left + round..row + right - round].fill(Rgba8Pixel::new(r, g, b, 255));
        }
    }
    Image::from_rgba8(picture)
}

/// The list on the left: the groups with the effects whose names contain the words.
/// barred: as in Studio. Those effects are grey.
fn rows(search: &str, (locked, old): (bool, bool)) -> ModelRc<Row> {
    let search = search.trim().to_lowercase();
    let mut rows = Vec::new();
    let fits = |name: &str| tr(name).to_lowercase().contains(&search);
    let mut own: Vec<(usize, &(&str, bool))> = STOCK.iter().enumerate().filter(|(_, (name, _))| fits(name)).collect();
    own.sort_by_key(|(id, (name, reactive))| (*id != 0, *reactive, tr(name)));
    let mut before = None;
    for (id, (name, reactive)) in own {
        if id != 0 && before != Some(*reactive) {
            before = Some(*reactive);
            rows.push(Row { id: -1, text: tr(if *reactive { "ОТ НАЖАТИЙ" } else { "САМИ ПО СЕБЕ" }).into(), off: false });
        }
        rows.push(Row { id: OWN + id as i32, text: tr(name).into(), off: false });
    }
    for (group, title) in GROUPS.iter().enumerate() {
        let mut found = EFFECTS
            .iter()
            .enumerate()
            .filter(|(_, e)| e.group == group && fits(e.name))
            .map(|(id, e)| Row { id: id as i32, text: tr(e.name).into(), off: locked || old && e.firmware() > 8 })
            .peekable();
        if found.peek().is_some() {
            rows.push(Row { id: -1, text: tr(title).into(), off: false });
            rows.extend(found);
        }
    }
    list(rows)
}

/// " Гц" and the like: the gap before it stays.
fn units(unit: &str) -> String {
    let word = unit.trim_start();
    format!("{}{}", &unit[..unit.len() - word.len()], tr(word))
}

/// The line at the lower edge of the window
fn notify(app: &App, text: &str) {
    app.set_status(lang::say(text).into());
}

/// Something that must not be missed
fn warn(app: &App, title: &str, text: &str) {
    app.set_notice_title(tr(title).into());
    app.set_notice(lang::say(text).into());
}

/// Asks for a file beside the window, one question at a time. `file-chosen` gets the answer.
fn ask(app: &App, kind: i32, filter: &'static str, save: Option<String>) {
    static OPEN: AtomicBool = AtomicBool::new(false);
    if OPEN.swap(true, Ordering::Relaxed) {
        return;
    }
    let window = app.as_weak();
    thread::spawn(move || {
        let path = system::ask_file(filter, save.as_deref());
        OPEN.store(false, Ordering::Relaxed);
        if let Some(path) = path {
            // An error means that the window is gone already.
            let _ = window.upgrade_in_event_loop(move |app| app.invoke_file_chosen(kind, path.display().to_string().into()));
        }
    });
}

/// Joins the window with the settings.
fn connect(app: &App, studio: &Shared) {
    // Every callback gets the window and the settings.
    macro_rules! on {
        ($event:ident, |$app:ident, $me:ident $(, $arg:ident)*| $body:expr) => {{
            let (window, studio) = (app.as_weak(), studio.clone());
            app.$event(move |$($arg),*| {
                let ($app, $me) = (&window.unwrap(), &mut *studio.borrow_mut());
                $body
            });
        }};
    }
    on!(on_search, |app, me, text| app.set_rows(rows(&text, me.barred)));
    on!(on_choose, |app, me, id| {
        (me.config.stock, me.config.mix) = (id >= OWN, false);
        if me.config.stock {
            me.light.mode = (id - OWN) as u8;
            me.light.level = me.light.level.max(1); // an effect nobody can see helps nobody
            me.send_light(app);
            me.show(app);
            me.saving.restart();
        } else {
            me.config.current = id as usize;
            me.show(app);
            me.changed(app);
        }
    });
    on!(on_change, |app, me, param, value| {
        if let Some(values) = me.values_mut() {
            values.numbers[param as usize] = value;
        }
        me.changed(app);
        me.show_layers(app);
    });
    on!(on_light_changed, |app, me| {
        let level = app.get_level() as u8;
        if me.config.stock {
            let (speed, hue, saturation) = (app.get_speed() as u8, app.get_hue() as u8, app.get_saturation() as u8);
            me.light = Light { mode: me.light.mode, level, speed, hue, saturation };
            me.send_light(app);
        } else {
            me.light.level = level;
            if app.get_wanted() {
                me.touched = Some(Instant::now());
                let _ = me.orders.send(Order::Level(level));
            }
        }
    });
    let (window, state) = (app.as_weak(), studio.clone());
    app.on_probe({
        let probe = studio.clone();
        move || {
            notify(&window.unwrap(), "Проверяю подключение…");
            let _ = probe.borrow().orders.send(Order::Probe);
            let (window, state) = (window.clone(), state.clone());
            Timer::single_shot(Duration::from_millis(900), move || {
                let Some(app) = window.upgrade() else { return };
                let me = state.borrow();
                if app.get_status() == tr("Проверяю подключение…") {
                    notify(&app, &if me.news.port.is_some() { me.connected() } else { me.news.note.to_owned() });
                }
            });
        }
    });
    on!(on_power_changed, |app, me| {
        let (energy, power) = (app.get_energy(), &mut me.config.power);
        (power.indicator, power.tray, power.charging) = (energy.indicator, energy.tray, energy.charging);
        power.alerts = energy.alerts;
        power.marks = [energy.mark1, energy.mark2, energy.mark3].map(|mark| mark as u8);
        power.save = energy.save;
        (power.threshold, power.limit, power.interval) = (energy.threshold as u8, energy.limit as u8, energy.interval as u8);
        me.config.back = app.get_bring_back();
        let _ = me.orders.send(Order::Every(me.config.power.interval));
        let _ = me.orders.send(Order::Return(me.config.back));
        me.weigh(app, me.battery);
        me.show_battery(app);
        me.saving.restart();
    });
    on!(on_set_rest, |app, me| {
        let energy = app.get_energy();
        let _ = me.orders.send(Order::Idle(if energy.rest { energy.rest_after as u8 } else { 0 }));
    });
    let window = app.as_weak();
    app.on_ask_program(move || ask(&window.unwrap(), 0, "Windows|*.exe", None));
    let window = app.as_weak();
    app.on_import_look(move || ask(&window.unwrap(), 1, "Rainy Studio|*.rainy", None));
    on!(on_export_look, |app, me| me.offer_look(app));
    on!(on_trade, |app, me, name| {
        let chosen = app.get_parts().iter().filter(|part| part.on).fold([false; 3], |mut chosen, part| {
            chosen[part.id as usize] = true;
            chosen
        });
        me.trade(app, &name, chosen);
    });
    let window = app.as_weak();
    app.on_export_all(move || ask(&window.unwrap(), 12, "JSON|*.json", Some("Rainy-backup".into())));
    let window = app.as_weak();
    app.on_import_colours(move || ask(&window.unwrap(), 3, "Rainy Studio|*.json", None));
    let window = app.as_weak();
    app.on_export_colours(move || ask(&window.unwrap(), 4, "Rainy Studio|*.json", Some("Rainy".into())));
    on!(on_file_chosen, |app, me, kind, path| {
        let path = Path::new(path.as_str());
        match kind {
            3 => match std::fs::read_to_string(path).ok().and_then(|text| Editor::from_plain(&text)) {
                Some(look) => {
                    me.editor.chosen = paint::group(-1);
                    if me.editor.put(look) {
                        me.edited(app);
                    }
                }
                None => warn(app, "Ошибка чтения", "В этом файле нет раскраски Rainy 75 Pro."),
            },
            4 => match std::fs::write(path, me.editor.plain()) {
                Ok(()) => notify(app, "Палитра экспортирована без регулировки яркости"),
                Err(error) => warn(app, "Ошибка записи", &error.to_string()),
            },
            5 => {
                let small = std::fs::metadata(path).is_ok_and(|data| data.len() <= 8 << 20);
                let text = std::fs::read_to_string(path).ok().filter(|_| small);
                match text.ok_or("Ошибка чтения").and_then(|text| Keymap::import(&text)) {
                    Ok(layers) => {
                        me.keymap.errand = Some(Errand::Import(Box::new(layers)));
                        me.read_keys(app);
                    }
                    Err(note) => warn(app, "Конфигурации", note),
                }
            }
            macro_page::PROGRAM..=macro_page::EXPORT => me.macro_file(app, kind, path),
            shortcuts::IMPORT..=shortcuts::EXPORT => me.shortcut_file(app, kind, path),
            6 => {
                me.keymap.errand = Some(Errand::Export(path.into()));
                me.read_keys(app);
            }
            0 => app.set_choosing(system::file_name(path).unwrap_or_default().into()),
            1 => me.open_look(app, path),
            12 => me.save_all(app, path.into()),
            device::FACTORY_FILE => me.adopt(app, path),
            device::REPORT_FILE => me.save_report(app, path),
            _ => me.give_look(app, path),
        }
    });
    on!(on_set_rule, |app, me, program, n| {
        let name = me.looks().nth(n as usize).map(|(name, ..)| name.to_owned());
        if let Some(name) = name {
            me.config.rules.retain(|(app, _)| *app != program.as_str());
            me.config.rules.push((program.into(), name));
            me.show_rules(app);
            me.saving.restart();
        }
    });
    on!(on_remove_rule, |app, me, program| {
        me.config.rules.retain(|(app, _)| *app != program.as_str());
        me.show_rules(app);
        me.saving.restart();
    });
    on!(on_set_look, |app, me, look| {
        me.config.look = look as u8;
        me.show_accent(app);
        me.show_cards(app, true);
        me.saving.restart();
    });
    on!(on_set_accent, |app, me, colour| {
        (me.config.accent, me.config.follow) = ([colour.red(), colour.green(), colour.blue()], false);
        me.show_accent(app);
        me.saving.restart();
    });
    on!(on_follow_accent, |app, me, on| {
        me.config.follow = on;
        me.show_accent(app);
        me.saving.restart();
    });
    on!(on_reset_program, |app, me| {
        me.save();
        if let Some(folder) = config::folder() {
            for name in ["effects.json", "colours.json", "mixes.json", "shortcuts.json"] {
                let _ = std::fs::copy(folder.join(name), folder.join(name).with_extension("backup"));
            }
        }
        me.halt(app);
        let _ = system::set_startup(0);
        app.set_startup(system::startup());
        (me.config, me.editor, me.builder) = (Config::default(), Editor::default(), Builder::default());
        me.shortcuts.forget();
        me.save_shortcuts(app, true);
        app.set_building(false);
        me.show_mix_menus(app);
        app.set_bring_back(false);
        app.set_live(false);
        me.show_accent(app);
        me.show_cards(app, true);
        me.show_power(app);
        me.show_rules(app);
        me.show_inks(app);
        me.show(app);
        me.engine.set(&me.blob());
        me.saving.restart();
        notify(app, "Настройки сброшены");
    });
    let window = app.as_weak();
    app.on_set_startup(move |mode| {
        let result = system::set_startup(mode);
        let app = window.unwrap();
        app.set_startup(system::startup()); // what Windows really keeps
        notify(&app, &match result {
            Ok(()) => if mode == 0 { "Автозапуск выключен" } else { "Автозапуск включён" }.into(),
            Err(error) => format!("{} · {error}", tr("Не удалось изменить автозапуск")),
        });
    });
    app.on_open_folder(|| {
        if let Some(folder) = config::folder() {
            let _ = std::fs::create_dir_all(&folder);
            system::open_folder(&folder);
        }
    });
    let window = app.as_weak();
    app.on_shrink(move || window.unwrap().window().set_minimized(true));
    let window = app.as_weak();
    app.on_widen(move || {
        let app = window.unwrap();
        app.window().set_maximized(!app.window().is_maximized());
    });
    on!(on_reset, |app, me| {
        if let Some((effect, _)) = me.subject()
            && let Some(values) = me.values_mut()
        {
            *values = effect.defaults();
        }
        me.show(app);
        me.changed(app);
    });
    on!(on_recolour, |app, me, index, colour| {
        let mut stops = me.stops();
        stops[index as usize] = [colour.red(), colour.green(), colour.blue()];
        me.set_stops(app, stops);
    });
    on!(on_add_colour, |app, me| {
        let mut stops = me.stops();
        let mut last = paint(stops[stops.len() - 1]).to_hsva();
        last.hue = (last.hue + 54.0) % 360.0;
        let next = Color::from_hsva(last.hue, last.saturation.max(0.7), last.value.max(0.9), 1.0);
        stops.push([next.red(), next.green(), next.blue()]);
        me.set_stops(app, stops);
    });
    on!(on_move_colour, |app, me, from, to| {
        let mut stops = me.stops();
        let colour = stops.remove(from as usize);
        stops.insert(to as usize, colour);
        me.set_stops(app, stops);
    });
    on!(on_remove_colour, |app, me, index| {
        let mut stops = me.stops();
        if stops.len() > 1 {
            stops.remove(index as usize);
            me.set_stops(app, stops);
        }
    });
    on!(on_take_palette, |app, me, n| {
        let own = me.subject().map_or(&[][..], |(effect, _)| effect.palette);
        let stops = if n == 0 { own } else { PALETTES[n as usize - 1].1 };
        me.set_stops(app, stops.to_vec());
    });
    on!(on_toggle, |app, me| {
        if app.get_wanted() { me.halt(app) } else { me.start(app) }
    });
    on!(on_play_mix, |app, me, kind, n| {
        if kind == 2 {
            return me.choose_place(app, n as u8);
        }
        let own = me.builder.presets.get(n as usize).map(|(_, layers)| layers.clone());
        let ready = || ready_mixes().nth(n as usize).map(|(_, layers)| layers);
        if let Some(layers) = if kind == 0 { own } else { ready() } {
            me.open_mix(app, layers);
            if !app.get_wanted() {
                me.start(app);
            }
        }
    });
    on!(on_stroke, |app, me, phase, x, y, more| {
        me.editor.tool = match app.get_tool() {
            0 => Tool::Brush,
            1 => Tool::Select,
            2 => Tool::Gradient,
            _ => Tool::Erase,
        };
        match phase {
            0 => me.editor.press((x, y), more),
            1 => me.editor.drag((x, y)),
            _ if me.editor.release() => me.edited(app),
            _ => {}
        }
        me.marked(app);
    });
    on!(on_sample, |app, me, x, y| {
        if let Some(colour) = me.editor.sample((x, y)) {
            me.editor.inks[me.editor.ink] = colour;
            me.show_inks(app);
        }
    });
    on!(on_mark, |app, me, group| {
        me.editor.chosen = paint::group(group);
        me.marked(app);
    });
    on!(on_clear, |app, me| {
        let (ink, n) = (me.editor.inks[me.editor.ink], me.editor.ink);
        me.editor.inks[n] = [0; 3];
        if me.editor.chosen.contains(&true) && me.editor.fill() {
            me.edited(app);
        }
        me.editor.inks[n] = ink;
    });
    on!(on_fill, |app, me| {
        if me.editor.fill() {
            me.edited(app);
        }
    });
    on!(on_undo, |app, me| {
        if me.editor.undo() {
            me.edited(app);
        }
    });
    on!(on_redo, |app, me| {
        if me.editor.redo() {
            me.edited(app);
        }
    });
    on!(on_dim_paint, |app, me, level| {
        if me.editor.put(Look { level: level as u8, ..me.editor.look.clone() }) {
            me.edited(app);
        }
    });
    on!(on_use_ink, |app, me, n| {
        me.editor.ink = n as usize;
        me.show_inks(app);
    });
    on!(on_mix_ink, |app, me, colour| {
        me.editor.inks[me.editor.ink] = [colour.red(), colour.green(), colour.blue()];
        app.set_inks(list(me.editor.inks.map(paint)));
    });
    on!(on_paint_ink, |app, me, colour| {
        me.editor.inks[me.editor.ink] = [colour.red(), colour.green(), colour.blue()];
        me.show_inks(app);
    });
    let window = app.as_weak();
    app.on_bad_code(move || notify(&window.unwrap(), "Введи шесть шестнадцатеричных цифр, например #7F9DFF"));
    app.on_copy(|text| system::copy(&text));
    on!(on_apply, |app, me| me.apply(app));
    on!(on_own_light, |app, me| {
        app.set_live(false);
        me.halt(app);
        let _ = me.orders.send(Order::Stock);
    });
    on!(on_build, |app, me| {
        let open = me.config.mix && !me.config.stock;
        app.set_building(!open || !app.get_building());
        (me.config.mix, me.config.stock) = (true, false);
        me.show(app);
        if !open {
            me.changed(app);
        }
    });
    on!(on_choose_layer, |app, me, n| {
        me.builder.index = n as usize;
        me.show(app);
    });
    on!(on_flip_layer, |app, me, n| {
        if let Some(layer) = me.builder.layers.get_mut(n as usize) {
            layer.enabled = !layer.enabled;
            me.layered(app);
        }
    });
    on!(on_carry_layer, |app, me, from, to| {
        me.builder.carry(from as usize, to as usize);
        me.show_layers(app);
        me.changed(app);
    });
    on!(on_layers_changed, |app, me| me.layered(app));
    on!(on_add_layer, |app, me, group, n| {
        let effect = if group < 0 { Some(&SOLID) } else { EFFECTS.iter().filter(|e| e.group == group as usize).nth(n as usize) };
        if let Some(effect) = effect {
            me.builder.insert(effect);
            me.layered(app);
        }
    });
    on!(on_double_layer, |app, me| {
        me.builder.double();
        me.layered(app);
    });
    on!(on_move_layer, |app, me, step| {
        let (from, to) = (me.builder.index, me.builder.index.saturating_add_signed(step as isize));
        me.builder.carry(from, to);
        me.layered(app);
    });
    on!(on_remove_layer, |app, me| {
        me.builder.delete();
        me.layered(app);
    });
    on!(on_set_layer_effect, |app, me, n| {
        if let (Some(effect), Some(layer)) = (mix::effects().nth(n as usize), me.builder.layer_mut())
            && layer.effect != effect
        {
            (layer.effect, layer.values) = (effect, effect.defaults());
            me.layered(app);
        }
    });
    on!(on_set_zone, |app, me, n| {
        me.builder.set_zone(n as usize);
        me.show_layers(app);
        me.changed(app);
    });
    on!(on_set_blend, |app, me, n| {
        if let Some(layer) = me.builder.layer_mut() {
            layer.blend = n as u8;
        }
        me.show_layers(app);
        me.changed(app);
    });
    on!(on_set_opacity, |app, me, value| {
        if let Some(layer) = me.builder.layer_mut() {
            layer.opacity = value as u8;
        }
        me.show_layers(app);
        me.changed(app);
    });
    on!(on_press_key, |app, me, first, x, y| {
        if let Some(key) = paint::hit((x, y)) {
            if first { me.builder.key(key) } else { me.builder.sweep(key) }
            me.show_layers(app);
            me.changed(app);
        }
    });
    on!(on_step_back, |app, me| {
        if me.builder.undo() {
            me.layered(app);
        }
    });
    on!(on_step_forward, |app, me| {
        if me.builder.redo() {
            me.layered(app);
        }
    });
    on!(on_open_gallery, |app, me| {
        let unlit = app.global::<Theme>().get_highest();
        me.gallery = ready_mixes()
            .map(|(_, layers)| {
                let mut engine = Engine::new();
                engine.set(&mix::pack(&layers, &[[0; 3]; N], true).unwrap_or_default());
                (engine, 100.0)
            })
            .collect();
        let pictures = me.gallery.iter_mut().zip(MIXES).map(|((engine, clock), (name, _))| {
            let mut frame = [[0; 3]; N];
            for _ in 0..20 {
                *clock += 0.1;
                frame = engine.frame(0.1, &[], &mix::made_up(*clock));
            }
            Profile { name: tr(name).into(), picture: thumbnail(&frame.map(|light| light.map(lifted)), unlit), ..Default::default() }
        });
        app.set_ready_mixes(list(pictures));
        app.set_gallery(true);
    });
    on!(on_take_ready, |app, me, n| {
        if let Some((_, layers)) = ready_mixes().nth(n as usize) {
            me.open_mix(app, layers);
        }
    });
    on!(on_load_mix, |app, me, n| {
        if let Some((_, layers)) = me.builder.presets.get(n as usize).cloned() {
            me.open_mix(app, layers);
        }
    });
    on!(on_save_mix, |app, me, name| {
        let name = name.trim().to_owned();
        let there = me.builder.presets.iter().any(|(n, _)| *n == name);
        if name.is_empty() {
        } else if name.chars().count() > 40 || (!there && me.builder.presets.len() >= 32) {
            warn(app, "Мои миксы", "До 32 миксов, до 40 символов");
        } else if there {
            me.naming = name;
            app.set_question_text(slint::format!("{}?", tr("Заменить")));
            app.set_question(4);
        } else {
            me.keep_mix(app, name);
        }
    });
    on!(on_keep_mix, |app, me| {
        if me.news.version < 9 && app.get_online() {
            return me.store(app, 0, 0); // there is only one place
        }
        app.set_storage(true);
        me.occupy(app, READING, Order::Slots);
    });
    on!(on_play_place, |app, me, n| {
        let chosen = me.stored.as_ref().is_some_and(|slots| slots[n as usize].chosen);
        me.choose_place(app, if chosen { NOBODY } else { n as u8 });
    });
    on!(on_open_place, |app, me, n| {
        let blob = me.stored.as_ref().and_then(|slots| slots[n as usize].blob.clone()).unwrap_or_default();
        if let Some(layers) = mix::unpack(&blob) {
            if let Some(colours) = mix::drawing(&blob).filter(|_| layers.iter().any(|layer| layer.effect.id == "breath")) {
                app.set_live(false); // it is for the preview, not for the keyboard
                if me.editor.put(Look { colours, ..me.editor.look.clone() }) {
                    me.edited(app);
                }
            }
            me.open_mix(app, layers);
        }
    });
    on!(on_store_place, |app, me, n| me.store(app, n as u8, 0));
    on!(on_assign_keys, |app, me| me.occupy(app, TALKING, Order::MixKeys));
    on!(on_set_language, |app, me, n| {
        me.config.language = Some(n as usize);
        lang::choose(n as usize);
        me.retranslate(app);
        notify(app, &format!("Язык · {}", lang::name()));
        me.saving.restart();
    });
    on!(on_agreed, |app, me, question, about| {
        match question {
            device::INSTALL => me.flash(app),
            updater::INSTALL => me.leave_for_update(app),
            4 => {
                let name = std::mem::take(&mut me.naming);
                me.keep_mix(app, name);
            }
            5 => {
                me.builder.presets.remove(about as usize);
                me.show_mix_menus(app);
                me.saving.restart();
            }
            8..=10 => {
                match me.keymap.asked.take() {
                    Some(Request::Restore { expected, .. }) if question == 10 && !looks::keep_layout(&expected) => {
                        warn(app, "Конфигурации", "Ошибка записи");
                    }
                    Some(request) => me.change_keys(app, request),
                    None => {}
                }
            }
            11 | 12 => me.agree(app),
            _ => me.store(app, about as u8, question),
        }
    });
    on!(on_visited, |app, me, page| {
        me.stop_capture(app);
        me.finish_recording(app);
        if page == 3 {
            me.show_macros(app);
            me.read_macros(app);
        }
        if page == 2 {
            me.name_macros(app);
            me.find_actions(app, "");
            me.read_keys(app);
        }
    });
    on!(on_stop_macros, |_app, me| me.macros.player.stop_all());
    on!(on_set_key_layer, |app, me, layer| {
        me.keymap.layer = layer as usize;
        me.show_keymap(app);
    });
    on!(on_pick_key, |app, me, key| {
        me.keymap.target = key as usize;
        if key as usize == FN {
            me.stop_capture(app);
        }
        me.show_keymap(app);
    });
    on!(on_read_keys, |app, me| me.read_keys(app));
    on!(on_undo_keys, |app, me| me.undo_keys(app));
    on!(on_restore_keys, |app, me| {
        me.keymap.asked = me.keymap.restore();
        if me.keymap.asked.is_some() {
            app.set_question_text(tr("Вернуть все клавиши обоих слоёв к сохранённой раскладке?").into());
            app.set_question(9);
        }
    });
    on!(on_capture, |app, me| {
        if me.capture.is_some() {
            return me.stop_capture(app);
        }
        me.capture = Some(None);
        me.show_keymap(app);
        notify(app, "Нажми клавишу, которую должна выдавать выбранная");
    });
    on!(on_usual_key, |app, me| {
        app.set_held(0);
        if me.keymap.codes.is_some() {
            me.assign(app, me.keymap.usual());
        }
    });
    on!(on_find_actions, |app, me, query| me.find_actions(app, &query));
    on!(on_take_action, |app, me, n| {
        if let Some((code, _)) = me.actions.get(n as usize) {
            me.assign_held(app, *code);
        }
    });
    let window = app.as_weak();
    app.on_import_layout(move || ask(&window.unwrap(), 5, "JSON|*.json", None));
    let window = app.as_weak();
    app.on_export_layout(move || ask(&window.unwrap(), 6, "JSON|*.json", Some("Rainy-layout".into())));
    app.on_key_at(|x, y| paint::hit((x, y)).map_or(-1, |key| key as i32));
    let (window, state) = (app.as_weak(), studio.clone());
    app.window().on_winit_window_event(move |_, event| {
        if let WindowEvent::DroppedFile(path) = event {
            let (path, window) = (path.clone(), window.clone());
            if path.extension().is_some_and(|end| end.eq_ignore_ascii_case("rainy")) {
                // Explorer waits for this call to end.
                Timer::single_shot(Duration::ZERO, move || {
                    window.unwrap().invoke_file_chosen(1, path.display().to_string().into());
                });
            }
            return EventResult::PreventDefault;
        }
        let lost = matches!(event, WindowEvent::Focused(false));
        if !lost && !matches!(event, WindowEvent::KeyboardInput { .. }) {
            return EventResult::Propagate;
        }
        let (Some(app), Ok(mut me)) = (window.upgrade(), state.try_borrow_mut()) else { return EventResult::Propagate };
        if me.shortcuts.records() && (lost || app.get_page() != 4) {
            me.shortcuts.stop_recording(&app);
        }
        let WindowEvent::KeyboardInput { event, .. } = event else { return EventResult::Propagate };
        if me.shortcuts.records() {
            if let (ElementState::Pressed, false, PhysicalKey::Code(key)) = (event.state, event.repeat, event.physical_key) {
                me.shortcuts.captured(&app, key);
            }
            return EventResult::PreventDefault;
        }
        if me.capture.is_none() || event.state != ElementState::Pressed {
            return EventResult::Propagate;
        }
        if !event.repeat {
            me.captured(&app, event.physical_key);
        }
        EventResult::PreventDefault
    });
    on!(on_load_profile, |app, me, n| {
        let look = me.looks().nth(n as usize).map(|(_, look, _)| look.into_owned());
        me.editor.chosen = paint::group(-1);
        if look.is_some_and(|look| me.editor.put(look)) {
            me.edited(app);
        }
    });
    on!(on_remove_profile, |app, me, n| {
        let (name, _) = me.editor.profiles.remove(n as usize);
        me.config.rules.retain(|(_, profile)| *profile != name);
        me.show_editor(app);
        me.saving.restart();
    });
    on!(on_save_profile, |app, me, name| {
        let text = name.trim();
        match Editor::name(text) {
            _ if text.is_empty() => {}
            None => warn(app, "Профиль", "Выбери собственное название до 48 символов."),
            Some(name) if me.editor.profiles.iter().any(|(n, _)| *n == name) => {
                app.set_question_text(slint::format!("{} «{name}»?", tr("Заменить")));
                me.naming = name;
                app.set_question(3);
            }
            Some(name) => me.keep_profile(app, name),
        }
    });
    on!(on_replace_profile, |app, me| {
        let name = std::mem::take(&mut me.naming);
        me.keep_profile(app, name);
    });
    app.on_hex(|c| config::hex([c.red(), c.green(), c.blue()]).to_uppercase().into());
    app.on_known(|text| config::colour(&text).is_some());
    app.on_parse(|text| paint(config::colour(&text).unwrap_or_default()));
}

/// LEDs look brighter than the same numbers on a screen, so dim colours are lifted.
fn lifted(value: u8) -> u8 {
    (255.0 * (f32::from(value) / 255.0).sqrt()).round() as u8
}

/// White words must stay readable on the accent, so bright ones get darker.
fn readable(mut accent: Rgb) -> Rgb {
    let light = |colour: Rgb| {
        let parts = colour.map(|v| ((f32::from(v) / 255.0 + 0.055) / 1.055).powf(2.4));
        parts[0] * 0.2126 + parts[1] * 0.7152 + parts[2] * 0.0722
    };
    while light(accent) > 0.18 {
        accent = accent.map(|v| (f32::from(v) * 0.95) as u8);
    }
    accent
}

fn dress(theme: &Theme, look: u8, accent: Rgb) {
    let light = if look == 2 { system::light() } else { look == 1 };
    let accent = readable(accent);
    let darker = |by: f32| paint(accent.map(|v| (f32::from(v) / by) as u8));
    theme.set_icons(system::icon_font().into());
    theme.set_light(light);
    theme.set_accent(paint(accent));
    theme.set_tint(if light { darker(1.18) } else { lighter(accent, 1.35) });
    theme.set_on_soft(if light { darker(1.5) } else { Color::from_rgb_u8(255, 255, 255) });
}

/// Brighter, and paler once it can not get any brighter
fn lighter(colour: Rgb, by: f32) -> Color {
    let mut hsv = paint(colour).to_hsva();
    hsv.value *= by;
    if hsv.value > 1.0 {
        (hsv.saturation, hsv.value) = ((hsv.saturation - (hsv.value - 1.0)).max(0.0), 1.0);
    }
    Color::from_hsva(hsv.hue, hsv.saturation, hsv.value, 1.0)
}

/// Brings the window to the front, also out of the tray. Nothing of `Studio` may be borrowed.
fn reveal(app: &App) {
    let window = app.window();
    if !window.is_visible() && app.show().is_err() {
        return;
    }
    if window.is_minimized() {
        window.set_minimized(false);
    }
    polish(app);
}

/// None as long as Windows has no window yet, which is so until the event loop runs
fn handle(window: &slint::Window) -> Option<system::HWND> {
    let window = window.window_handle();
    let Ok(RawWindowHandle::Win32(handle)) = window.window_handle().map(|handle| handle.as_raw()) else { return None };
    Some(handle.hwnd.get() as *mut _)
}

/// False while there is no window
fn polish(app: &App) -> bool {
    let Some(handle) = handle(app.window()) else { return false };
    system::round_corners(handle);
    if !cfg!(feature = "shot") {
        system::to_front(handle);
    }
    true
}

fn main() -> Result<(), slint::PlatformError> {
    if !cfg!(feature = "shot") && system::already_running(TITLE) {
        return Ok(());
    }
    // Somebody new is led through the first steps.
    let fresh = !cfg!(feature = "shot") && config::is_new();
    journal::start(VERSION);
    let summons = system::Summons::new();
    // Pictures are taken beside the screen, and the window never gets the keyboard.
    #[cfg(feature = "shot")]
    slint::BackendSelector::new()
        .with_winit_window_attributes_hook(|window| {
            use slint::winit_030::winit::{dpi::PhysicalPosition, platform::windows::WindowAttributesExtWindows};
            window.with_position(PhysicalPosition::new(-20000, -20000)).with_active(false).with_skip_taskbar(true)
        })
        .select()?;
    let app = App::new()?;
    let shot = cfg!(feature = "shot").then(|| std::env::var("RAINY_SHOT").ok()).flatten();
    let settings = if shot.is_some() { Config::default() } else { Config::load() };
    // Before the first word: whatever Rust says is in the language of that moment.
    let shown = std::env::var("RAINY_LANG").ok().and_then(|n| n.parse().ok()).unwrap_or(0);
    lang::choose(if cfg!(feature = "shot") { shown } else { settings.language.or_else(config::python_language).unwrap_or_else(lang::usual) });
    app.set_languages(list(lang::NAMES.map(Into::into)));
    app.set_language(lang::index() as i32);
    app.set_heading(TITLE.into());
    app.set_program_version(VERSION.into());
    app.set_page(if fresh { 6 } else { 0 });
    app.set_port(tr("Проверяю связь…").into());
    app.set_status(tr("Редактор доступен без подключения").into());
    app.set_caps(list(fx::KEYS.iter().map(|k| Cap { label: k.label.into(), x: k.x, y: k.y, w: k.w, side: side(k.label) })));
    app.set_rows(rows("", (false, false)));
    let lights = Rc::new(VecModel::from(vec![Color::default(); N]));
    app.set_lights(lights.clone().into());

    let (orders, inbox) = channel();
    let (speaker, words) = channel();
    let senses = pc::Senses::default();
    // A build for pictures leaves the keyboard alone, so it can run beside the real program.
    let worker = (!cfg!(feature = "shot")).then(|| {
        let senses = senses.clone();
        thread::spawn(move || {
            // An error means that the window is gone already.
            link::run(inbox, || senses.levels(), |word| drop(speaker.send(word)));
        })
    });

    let studio = Rc::new(RefCell::new(Studio {
        config: settings,
        light: Light { mode: 1, level: 7, speed: 2, hue: 0, saturation: 255 },
        touched: None,
        glass: Glass::new(),
        watching: false,
        words,
        editor: if shot.is_some() { Editor::default() } else { Editor::load() },
        paints: Rc::new(VecModel::from(vec![Color::default(); N])),
        marks: Rc::new(VecModel::from(vec![false; N])),
        engine: Engine::new(),
        presses: pc::Presses::new(),
        senses,
        orders,
        saving: Timer::default(),
        battery: None,
        warner: Warner::default(),
        factor: 100,
        guest: None,
        looked: Instant::now(),
        news: News::default(),
        released: [1.0; N],
        deep: Rc::new(VecModel::from(vec![0.0; N])),
        unlit: false,
        naming: String::new(),
        builder: if shot.is_some() { Builder::default() } else { Builder::load() },
        zone: Rc::new(VecModel::from(vec![false; N])),
        stored: None,
        gallery: Vec::new(),
        turn: 0,
        choosing: false,
        keymap: if shot.is_some() { Keymap::new() } else { Keymap::load() },
        key_lights: Rc::new(VecModel::from(vec![Color::default(); N])),
        key_legends: Rc::new(VecModel::from(vec![SharedString::default(); N])),
        key_marks: Rc::new(VecModel::from(vec![false; N])),
        actions: Vec::new(),
        shortcuts: if shot.is_some() { shortcuts::Shortcuts::new(shortcuts::ear(&app)) } else { shortcuts::Shortcuts::load(shortcuts::ear(&app)) },
        macros: macro_page::Page::new(&app, if shot.is_some() { macros::Store::default() } else { macros::Store::load() }),
        trade: None,
        giving: None,
        bench: device::Bench::new(),
        updater: updater::Updater::new(),
        leaving: false,
        capture: None,
        barred: (false, false),
        parked: None,
        told: None,
    }));
    #[cfg(feature = "shot")]
    if let Ok(id) = std::env::var("RAINY_FX") {
        let config = &mut studio.borrow_mut().config;
        config.stock = id == "stock";
        config.mix = id == "stack";
        app.set_building(id == "stack");
        config.current = EFFECTS.iter().position(|e| e.id == id).unwrap_or(config.current);
    }
    connect(&app, &studio);
    macro_page::connect(&app, &studio);
    shortcuts::connect(&app, &studio);
    device::connect(&app, &studio);
    updater::connect(&app, &studio);
    {
        let me = &mut *studio.borrow_mut();
        me.show_accent(&app);
        app.set_startup(system::startup());
        app.set_bring_back(me.config.back);
        let _ = me.orders.send(Order::Every(me.config.power.interval));
        let _ = me.orders.send(Order::Return(me.config.back));
        app.set_presses(me.deep.clone().into());
        app.set_paints(me.paints.clone().into());
        app.set_marks(me.marks.clone().into());
        app.set_layer_marks(me.zone.clone().into());
        app.set_building(app.get_building() || me.config.mix);
        app.set_key_lights(me.key_lights.clone().into());
        app.set_key_legends(me.key_legends.clone().into());
        app.set_key_marks(me.key_marks.clone().into());
        app.set_action_groups(list(codes::CATALOG.iter().map(|(name, _)| tr(name).into()).chain([tr("Макросы").into()])));
        me.find_actions(&app, "");
        me.show_places(&app, false);
        me.show_mix_menus(&app);
        app.set_ready_inks(list(INKS.map(paint)));
        me.show_editor(&app);
        me.show_power(&app);
        me.show_rules(&app);
        me.show_inks(&app);
        me.show(&app);
        me.engine.set(&me.blob());
        if shot.is_none() {
            me.save_shortcuts(&app, false);
            // Started anew by every change, so a dragged slider writes the file once.
            let (config, window) = (Rc::downgrade(&studio), app.as_weak());
            me.saving.start(TimerMode::SingleShot, Duration::from_millis(600), move || {
                if let (Some(studio), Some(app)) = (config.upgrade(), window.upgrade()) {
                    let me = &mut *studio.borrow_mut();
                    me.builder.note();
                    me.show_layers(&app);
                    me.save();
                }
            });
            me.saving.stop();
        }
        if me.config.playing && !me.config.stock && !(me.config.mix && me.builder.layers.is_empty()) {
            app.set_wanted(true);
            me.play(); // waits for the keyboard by itself
        }
    }
    let broken = config::broken();
    if !broken.is_empty() {
        warn(&app, "Не удалось прочитать настройки", &broken);
    }
    let tray = if shot.is_none() { Some(tray::Sign::hang(&app)?) } else { None };
    let (window, hinted) = (app.as_weak(), Cell::new(false));
    app.window().on_close_requested(move || {
        if window.unwrap().global::<Machine>().get_busy() {
            return slint::CloseRequestResponse::KeepWindowShown; // the firmware is being written
        }
        // While the sign is there, the program goes on without its window: some macros play from
        // here, and the effects of the PC are computed here.
        let playing = window.unwrap().get_wanted();
        if !playing && !window.unwrap().get_macros_wait() {
            let _ = slint::quit_event_loop();
        } else if !hinted.replace(true) {
            let text = if playing {
                "Анимация с ПК продолжает играть. Чтобы выйти совсем, нажми «Выход» в меню значка."
            } else {
                "Макросы продолжают работать. Чтобы выйти совсем, нажми «Выход» в меню значка."
            };
            system::message(tr("Rainy Studio работает в трее"), tr(text), system::NIIF_INFO);
        }
        slint::CloseRequestResponse::HideWindow
    });

    let (window, state, last) = (app.as_weak(), studio.clone(), RefCell::new(Instant::now()));
    let preview = Timer::default();
    let glance = RefCell::new(Instant::now());
    let polished = Cell::new(false);
    preview.start(TimerMode::Repeated, Duration::from_millis(33), move || {
        let app = window.unwrap();
        let passed = last.replace(Instant::now()).elapsed().as_secs_f32();
        if summons.came() {
            reveal(&app);
        }
        let visible = app.window().is_visible();
        polished.set(visible && (polished.get() || polish(&app)));
        let me = &mut *state.borrow_mut();
        me.hear(&app);
        me.follow_updates(&app);
        me.look_around();
        if me.capture.is_some_and(|esc| esc.is_some_and(|at| at.elapsed() > Duration::from_millis(600))) {
            me.stop_capture(&app);
            me.assign_held(&app, 0x29);
        }
        if me.config.playing != app.get_wanted() {
            me.config.playing = app.get_wanted();
            me.saving.restart();
        }
        if let Some(tray) = &tray {
            tray.tick(&app, me);
        }
        if me.config.look == 2 && glance.borrow().elapsed() > Duration::from_secs(1) {
            glance.replace(Instant::now());
            if app.global::<Theme>().get_light() != system::light() {
                me.show_accent(&app);
                me.show_cards(&app, true);
            }
        }
        app.set_wide(app.window().is_maximized());
        let open = visible && !app.window().is_minimized();
        me.follow_macros(&app, open && app.get_page() == 3);
        let seen = open && app.get_page() == 0;
        let watch = seen && me.config.stock;
        if std::mem::replace(&mut me.watching, watch) != watch {
            let _ = me.orders.send(Order::Watch(watch));
        }
        let mut pressed = Vec::new();
        app.set_macros_wait(me.macros.player.bound());
        let testing = app.global::<Machine>().get_testing() && device::in_front(&app);
        if open && (app.get_page() < 4 || testing) {
            pressed = me.presses.take();
            me.released.iter_mut().for_each(|t| *t += passed / 0.28);
            for key in me.presses.held() {
                me.released[key as usize] = 0.0;
            }
            for (i, t) in me.released.iter().enumerate() {
                let k = (1.0 - t).max(0.0);
                update(&me.deep, i, k * k * (3.0 - 2.0 * k));
            }
        } else {
            me.presses.rest();
        }
        me.stir(&app, passed);
        me.tend(&app, open, passed, &pressed);
        if !seen {
            return;
        }
        let trouble = if me.config.stock { String::new() } else { me.senses.trouble() };
        let silent = format!("{} · {trouble}", tr("Нет звука"));
        app.set_board_note(tr(match () {
            _ if !trouble.is_empty() => &silent,
            _ if me.config.mix && !me.config.stock && me.builder.layers.is_empty() => "Слоёв пока нет. Нажми «+» слева.",
            _ if !me.config.stock => "",
            _ if !app.get_linked() => "Нет связи с клавиатурой · превью идёт с неё",
            _ if !app.get_online() => "Заводская прошивка не показывает превью",
            _ if me.unlit => "Подсветка выключена",
            _ => "",
        }).into());
        let white = app.global::<Theme>().get_light();
        if me.config.stock {
            let frame = if app.get_online() { me.glass.now() } else { [[0; 3]; N] };
            for (i, light) in frame.into_iter().enumerate() {
                update(&lights, i, on_screen(light.map(lifted), white));
            }
            return;
        }
        let fed = if me.config.mix { me.builder.layers.iter().any(|l| l.effect.fed()) } else { me.effect().fed() };
        let levels = if fed { me.senses.levels() } else { [0; fx::LEVELS] };
        let frame = me.engine.frame(passed, &pressed, &levels);
        let level = app.get_level() as u32;
        for (i, light) in frame.into_iter().enumerate() {
            update(&lights, i, on_screen(light.map(|v| lifted(((u32::from(v) * level * 57) >> 9) as u8)), white));
        }
    });

    #[cfg(feature = "shot")]
    if let Some(path) = shot {
        // The same state as in the reference pictures of the Python version
        if std::env::var_os("RAINY_OFFLINE").is_none() {
            let me = &mut *studio.borrow_mut();
            let battery = Some(Battery { level: 76, powered: std::env::var_os("RAINY_CHARGING").is_some(), full: false });
            me.learn(&app, News { port: Some("USB"), version: 10, battery, idle: Some(1), light: Light { level: 7, ..me.light }, ..News::default() });
        }
        if std::env::var_os("RAINY_LIGHT").is_some() {
            app.invoke_set_look(1);
        }
        // RAINY_STAGE=0..3: the step of the assistant
        if let Some(stage) = std::env::var("RAINY_STAGE").ok().and_then(|n| n.parse::<i32>().ok()) {
            let news = [
                News::default(),
                News { port: Some("USB"), stock: true, ..News::default() },
                News { port: Some("USB"), stock: true, ..News::default() },
                News { port: Some("USB"), version: 10, ..News::default() },
            ];
            studio.borrow_mut().learn(&app, news[stage as usize].clone());
        }
        if let Some(n) = std::env::var("RAINY_MIX").ok().and_then(|n| n.parse().ok()) {
            app.invoke_take_ready(n);
        }
        // RAINY_KEYS=file.json: {"backup": two layers, "codes": two layers}
        if let Ok(path) = std::env::var("RAINY_KEYS") {
            let data: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(path).expect("the file")).expect("JSON");
            let me = &mut *studio.borrow_mut();
            let read = |name: &str| ["0", "1"].map(|layer| std::array::from_fn(|i| data[name][layer][i].as_u64().expect("a code") as u16));
            me.keymap.backup = Some(read("backup"));
            me.learn_keys(&app, read("codes"), Deed::Read);
            me.keymap.layer = std::env::var("RAINY_LAYER").map_or(0, |n| n.parse().expect("a number"));
            me.show_keymap(&app);
        }
        // RAINY_MACROS=file.json: a copy of macros.json
        if let Ok(path) = std::env::var("RAINY_MACROS") {
            let me = &mut *studio.borrow_mut();
            me.macros.store = macros::Store::open(path.into());
            me.learn_macros(&app, me.macros.store.seen(), None);
            app.global::<Macros>().set_view(std::env::var("RAINY_VIEW").map_or(0, |n| n.parse().expect("a number")));
            app.global::<Macros>().set_step(i32::MAX);
            me.show_macros(&app);
        }
        notify(&app, "Готово");
        if let Ok(path) = std::env::var("RAINY_SHORTCUTS") {
            studio.borrow_mut().shortcut_file(&app, shortcuts::IMPORT, std::path::Path::new(&path));
        }
        match std::env::var("RAINY_OPEN").unwrap_or_default().as_str() {
            "" => {}
            "colour" => app.invoke_pick(1, paint([0, 195, 255])),
            "name" => app.set_naming(true),
            "gallery" => app.invoke_open_gallery(),
            "parts" => app.invoke_export_look(),
            "storage" => {
                app.invoke_keep_mix();
                let me = &mut *studio.borrow_mut();
                let blob = |n: usize| ready_mixes().nth(n).and_then(|(_, layers)| mix::pack(&layers, &[[0; 3]; N], false));
                let slot = |n: usize| {
                    let mut slot = Slot::default();
                    (slot.filled, slot.chosen, slot.blob) = (n < 2, n == 0, blob(2 * n).filter(|_| n < 2));
                    slot
                };
                me.answer(&app, Word::Slots((0..5).map(slot).collect()));
            }
            open => match open.split_once(':') {
                Some(("page", n)) => app.set_page(n.parse().expect("a number")),
                Some(("section", n)) => {
                    app.set_page(5);
                    app.set_section(n.parse().expect("a number"));
                }
                Some(("menu", which)) => {
                    app.set_menu_x(900.0);
                    app.set_menu_y(60.0);
                    app.set_menu(which.into());
                }
                _ => panic!("unknown RAINY_OPEN"),
            },
        }
        // RAINY_SWITCH=n: the user chooses another language
        if let Some(n) = std::env::var("RAINY_SWITCH").ok().and_then(|n| n.parse().ok()) {
            app.invoke_set_language(n);
        }
        // RAINY_DRAG=x,y,x,y;x,y: strokes and clicks of the left button, in pixels, one after another
        for (n, path) in std::env::var("RAINY_DRAG").unwrap_or_default().split_terminator(';').enumerate() {
            use slint::platform::{PointerEventButton::Left, WindowEvent as Event};
            let window = app.as_weak();
            let at: Vec<f32> = path.split(',').map(|v| v.parse().expect("a number")).collect();
            let (from, to) = (slint::LogicalPosition::new(at[0], at[1]), slint::LogicalPosition::new(at[at.len() - 2], at[at.len() - 1]));
            let press = window.clone();
            Timer::single_shot(Duration::from_millis(700 + 250 * n as u64), move || {
                let app = press.unwrap();
                app.window().dispatch_event(Event::PointerMoved { position: from });
                app.window().dispatch_event(Event::PointerPressed { position: from, button: Left });
                app.window().dispatch_event(Event::PointerMoved { position: to });
            });
            Timer::single_shot(Duration::from_millis(820 + 250 * n as u64), move || {
                window.unwrap().window().dispatch_event(Event::PointerReleased { position: to, button: Left });
            });
        }
        let window = app.as_weak();
        let mut menus = if std::env::var_os("RAINY_TRAY").is_some() { tray::picture(&app, &studio.borrow()) } else { Vec::new() };
        Timer::single_shot(Duration::from_millis(2500), move || {
            let app = window.unwrap();
            let menu = menus.pop().filter(|_| std::env::var_os("RAINY_TRAY").is_some_and(|which| which == "2")).or_else(|| menus.pop());
            let picture = menu.as_ref().map_or(app.window(), |menu| menu.window()).take_snapshot().expect("a picture");
            let mut data = format!("P6 {} {} 255\n", picture.width(), picture.height()).into_bytes();
            data.extend(picture.as_slice().iter().flat_map(|p| [p.r, p.g, p.b]));
            std::fs::write(path, data).expect("the file");
            slint::quit_event_loop().expect("the end");
        });
    }

    if !std::env::args().any(|arg| arg == system::TRAY) {
        reveal(&app);
    }
    slint::run_event_loop()?;
    let me = &mut *studio.borrow_mut();
    me.finish_recording(&app);
    me.macros.player.close();
    if me.saving.running() {
        me.save();
    }
    me.senses.listen(false);
    let _ = me.orders.send(Order::Quit); // gives the keyboard its own light back
    if let Some(worker) = worker {
        let _ = worker.join();
    }
    if let Some((path, value)) = me.updater.take_installer().filter(|_| me.leaving) {
        updater::launch(&path, &value);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn white_words_stay_readable() {
        assert_eq!(readable(SEEDS[1].1), SEEDS[1].1);
        assert_eq!(readable([0; 3]), [0; 3]);
        let [r, g, b] = readable([255, 255, 0]);
        assert!(r == g && b == 0 && (90..130).contains(&r), "{r}");
    }
}
