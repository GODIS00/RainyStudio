//! The page about the keyboard, its firmware, and the assistant that gets it ready.
use std::path::Path;
use std::rc::Rc;
use std::time::{Duration, Instant};

use slint::{Color, ComponentHandle, Global, VecModel};

use crate::effects::{EFFECTS, SOLID};
use crate::firmware::{self, Crc, Target, Trouble};
use crate::fx::{Engine, KEYS, LEVELS, N, Rgb};
use crate::lang::tr;
use crate::link::{Facts, News};
use crate::mix::{self, Layer};
use crate::{App, Machine, Order, Shared, Studio, Theme, VERSION, ask, handle, journal, list, lifted, notify, on_screen, system, update};

const LAMPS: [Rgb; 4] = [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]];
const SEEN: Rgb = [0x2E, 0xE6, 0xA6];
/// What switches the keyboard to the cable
const HINT: [&str; 3] = ["Esc", "Tab", "Fn"];
const NOTHING: &str = "—";
/// Kinds of files, see `ask`
pub const FACTORY_FILE: i32 = 13;
pub const REPORT_FILE: i32 = 14;
/// The question whether to install
pub const INSTALL: i32 = 13;

#[derive(Clone, Copy, PartialEq)]
enum View {
    None,
    Firmware,
    Device,
    Assistant,
}

pub struct Bench {
    view: View,
    facts: Facts,
    /// Keys that were pressed during the test
    seen: [bool; N],
    lamp: Option<usize>,
    /// What the user may agree to: the image, and the firmware that was there
    wish: Option<(Target, Crc)>,
    lights: Rc<VecModel<Color>>,
    /// How much of the board is alight in the assistant, 0 to 1
    lit: f32,
    phase: f32,
    show: Option<Engine>,
    looked: Instant,
    probed: Instant,
}

impl Bench {
    pub fn new() -> Self {
        Self {
            view: View::None,
            facts: Facts::default(),
            seen: [false; N],
            lamp: None,
            wish: None,
            lights: Rc::new(VecModel::from(vec![Color::default(); N])),
            lit: 0.0,
            phase: 0.0,
            show: None,
            looked: Instant::now(),
            probed: Instant::now(),
        }
    }
}

/// 0: absent, 1: wireless (it answers, but an update needs the cable), 2: factory, 3: old, 4: ready
fn state(news: &News) -> i32 {
    match news.port {
        None => 0,
        Some(_) if news.ready() => 4,
        Some(port) if port != "USB" => 1,
        Some(_) if news.stock => 2,
        Some(_) => 3,
    }
}

fn firmware_name(crc: Option<Crc>, news: &News) -> String {
    match crc.and_then(firmware::known) {
        Some("") => tr("Заводская V0111").into(),
        Some(name) => format!("Rainy Studio {name}"),
        None if news.stock => tr("Заводская V0111").into(),
        None if news.version == 0 => "Rainy Studio".into(),
        None if news.minor > 0 => format!("Rainy Studio V{}.{}", news.version, news.minor),
        None => format!("Rainy Studio V{}", news.version),
    }
}

fn median(times: &[f32]) -> f32 {
    let mut sorted = times.to_vec();
    sorted.sort_by(f32::total_cmp);
    let half = sorted.len() / 2;
    match sorted.len() {
        0 => 0.0,
        n if n % 2 == 1 => sorted[half],
        _ => (sorted[half - 1] + sorted[half]) / 2.0,
    }
}

fn longest(times: &[f32]) -> f32 {
    times.iter().copied().fold(0.0, f32::max)
}

fn words(trouble: &Trouble) -> String {
    format!("{}{}", tr(trouble.label), trouble.rest)
}

impl Studio {
    pub fn inspect(&mut self, app: &App) {
        let page = Machine::get(app);
        if page.get_asking() || page.get_busy() {
            return;
        }
        if self.news.port.is_some() {
            page.set_asking(true);
            let _ = self.orders.send(Order::Inspect);
        } else {
            self.bench.facts = Facts::default();
            let _ = self.orders.send(Order::Probe);
        }
        self.show_device(app);
    }

    pub fn learn_facts(&mut self, app: &App, facts: Facts) {
        Machine::get(app).set_asking(false);
        self.bench.facts = facts;
        self.show_device(app);
    }

    fn shows(&self) -> String {
        if self.news.playing {
            let name = if self.config.mix { "Конструктор" } else { self.effect().name };
            format!("{} · {}", tr("Анимации"), tr(name))
        } else if self.news.painted {
            tr("Раскраска").into()
        } else {
            tr(if self.news.mix { "Микс из памяти клавиатуры" } else { "Штатные эффекты" }).into()
        }
    }

    pub fn show_device(&mut self, app: &App) {
        let page = Machine::get(app);
        let (news, now) = (&self.news, state(&self.news));
        if now == 0 {
            self.bench.facts = Facts::default();
            page.set_asking(false);
        }
        let facts = &self.bench.facts;
        let answers = |text: String| if now == 0 { NOTHING.to_owned() } else { text };
        let mut firmware = firmware_name(facts.crc, news);
        if (1..10).contains(&news.version) {
            firmware += &format!("  ·  {}", tr("в настройках есть V10"));
        }
        let status = app.get_battery_status().to_string();
        let measured = |text: String| if facts.times.is_empty() { NOTHING.to_owned() } else { text };
        let rows = [
            answers("Wobkey Rainy 75 Pro".into()),
            answers(firmware),
            tr(news.port.unwrap_or("Нет связи")).to_owned(),
            if status.is_empty() { NOTHING.into() } else { status },
            if now == 0 || news.stock { NOTHING.into() } else { self.shows() },
            measured(format!("{:.0} / {:.0} ms", median(&facts.times), longest(&facts.times))),
            VERSION.into(),
            measured(format!("{} / {}", facts.lost, facts.lost as usize + facts.times.len())),
        ];
        page.set_facts(list(rows.into_iter().map(Into::into)));
        page.set_state(now);
        if now != 4 {
            self.stop_lamp(app);
        }
        // The steps of the assistant
        let found = page.get_found();
        page.set_stage(match now {
            _ if page.get_busy() => 2,
            4 => 3,
            0 | 1 => 0,
            _ if found => 2,
            _ => 1,
        });
    }

    fn show_factory(&self, app: &App) {
        Machine::get(app).set_found(firmware::factory().is_some());
    }

    fn darken(&self) {
        for i in 0..N {
            update(&self.bench.lights, i, Color::default());
        }
    }

    // -- the tests ---------------------------------------------------------------------------
    fn stop_keys(&mut self, app: &App) {
        let page = Machine::get(app);
        if page.get_testing() {
            page.set_testing(false);
            page.set_note(Default::default());
            self.darken();
        }
    }

    fn test_keys(&mut self, app: &App) {
        if Machine::get(app).get_testing() {
            return self.stop_keys(app);
        }
        self.bench.seen = [false; N];
        self.presses.rest();
        Machine::get(app).set_testing(true);
        self.show_keys_seen(app);
    }

    fn show_keys_seen(&self, app: &App) {
        let white = app.global::<Theme>().get_light();
        for (i, seen) in self.bench.seen.iter().enumerate() {
            update(&self.bench.lights, i, if *seen { on_screen(SEEN, white) } else { Color::default() });
        }
        let count = self.bench.seen.iter().filter(|seen| **seen).count();
        let note = format!(
            "{} {count} / {}   ·   {}",
            tr("Проверено"),
            self.presses.count(),
            tr("Нажимай клавиши по одной. Fn не видна Windows."),
        );
        Machine::get(app).set_note(note.into());
    }

    fn shine(&mut self, app: &App, lamp: usize) {
        let page = Machine::get(app);
        if self.bench.lamp == Some(lamp) || page.get_busy() {
            return self.stop_lamp(app);
        }
        let mut layer = Layer::new(&SOLID, 100);
        layer.values.stops = vec![LAMPS[lamp]];
        self.bench.lamp = Some(lamp);
        page.set_lamp(lamp as i32);
        let _ = self.orders.send(Order::Lamp(mix::pack(&[layer], &[[0; 3]; N], false)));
    }

    fn stop_lamp(&mut self, app: &App) {
        if self.bench.lamp.take().is_some() {
            let _ = self.orders.send(Order::Lamp(None));
        }
        Machine::get(app).set_lamp(-1);
    }

    /// The keyboard has ended the test of its light.
    pub fn unlit(&mut self, app: &App, note: &str) {
        self.bench.lamp = None;
        Machine::get(app).set_lamp(-1);
        notify(app, note);
    }

    /// Plain text for a complaint. No key presses, no names of programs or profiles.
    fn report(&self, app: &App) -> String {
        let (news, facts, size) = (&self.news, &self.bench.facts, app.window().size());
        let times = &facts.times;
        let speed = if times.is_empty() {
            String::new()
        } else {
            format!(", median {:.1} ms, longest {:.1} ms", median(times), longest(times))
        };
        let battery = self.battery.map_or("Battery -".into(), |b| {
            format!("Battery {}, external power {}, charging {}", b.level, b.powered, b.powered && !b.full)
        });
        let power = &self.config.power;
        [
            format!("Rainy Studio {VERSION} (Rust)"),
            format!("Windows {}", system::windows()),
            format!("Window {}x{}, scale {}", size.width, size.height, app.window().scale_factor()),
            format!("Language {}", crate::lang::name()),
            String::new(),
            format!("State {}, port {}", ["absent", "wireless", "factory", "old", "ready"][state(news) as usize], news.port.unwrap_or("-")),
            format!("Extension V{}.{}, CRC {}", news.version, news.minor, facts.crc.map_or("-".into(), firmware::hex)),
            format!("Answers {}, lost {}{speed}", times.len(), facts.lost),
            battery,
            String::new(),
            format!(
                "Profiles {}, program rules {}, effect running {}",
                self.editor.profiles.len(),
                self.config.rules.len(),
                news.playing,
            ),
            format!("Power interval={}, alerts={}, save={}, threshold={}, limit={}", power.interval, power.alerts, power.save, power.threshold, power.limit),
            String::new(),
            format!("--- {}", journal::NAME),
            journal::clean(&journal::tail(200)),
            String::new(),
        ]
        .join("\n")
    }

    pub fn save_report(&self, app: &App, path: &Path) {
        match std::fs::write(path, self.report(app)) {
            Ok(()) => notify(app, "Файл сохранён"),
            Err(error) => notify(app, &format!("{} · {error}", tr("Ошибка записи"))),
        }
    }

    // -- the firmware ------------------------------------------------------------------------
    pub fn adopt(&mut self, app: &App, path: &Path) {
        let done = firmware::adopt(path);
        Machine::get(app).set_info(done.err().map_or(String::new(), |trouble| words(&trouble)).into());
        self.show_factory(app);
        self.show_device(app);
    }

    /// Looks at the image and at the keyboard. Nothing is written before the user has agreed.
    fn prepare(&mut self, app: &App, target: Target) {
        let page = Machine::get(app);
        if page.get_busy() || !page.get_risk() || self.keymap.busy {
            return;
        }
        page.set_risk(false);
        page.set_progress(false);
        page.set_info(tr("Проверяю подключение…").into());
        let _ = self.orders.send(Order::Board(target));
    }

    pub fn learn_board(&mut self, app: &App, target: Target, found: Result<(Crc, Crc), Trouble>) {
        let page = Machine::get(app);
        let (now, new) = match found {
            Ok(sums) => sums,
            Err(trouble) => {
                journal::error(&format!("Firmware update not started: {}{}", trouble.label, trouble.rest));
                let missing = trouble.label == firmware::MISSING;
                let start = if missing { "" } else { tr("Запись не начата. Проверь USB и режим Esc.") };
                return page.set_info(format!("{start} {}", words(&trouble)).trim().into());
            }
        };
        if now == new {
            return page.set_info(format!("{} · CRC {}", tr("Уже установлено"), firmware::hex(now)).into());
        }
        page.set_info(Default::default());
        self.bench.wish = Some((target, now));
        let name = match target {
            Target::Ours => "Rainy Studio V10",
            Target::Stock => tr("Заводская V0111"),
        };
        let (now, new) = (firmware::hex(now), firmware::hex(new));
        app.set_question_text(format!("{name}\nCRC {now} → {new}\n{}", tr("Не отключай USB. Дождись проверки CRC.")).into());
        app.set_question(INSTALL);
    }

    /// The user has agreed.
    pub fn flash(&mut self, app: &App) {
        let Some((target, now)) = self.bench.wish.take() else { return };
        self.stop_keys(app);
        self.stop_lamp(app);
        app.set_wanted(false);
        app.set_live(false);
        let page = Machine::get(app);
        page.set_busy(true);
        page.set_percent(0);
        page.set_progress(true);
        page.set_info(tr("Не отключай USB. Дождись проверки CRC.").into());
        let _ = self.orders.send(Order::Stop);
        let _ = self.orders.send(Order::Flash(target, now));
        self.show_device(app);
    }

    pub fn flashed(&mut self, app: &App, done: Result<(), Trouble>) {
        let page = Machine::get(app);
        page.set_busy(false);
        self.stored = None;
        match done {
            Ok(()) => {
                journal::info("Firmware installed");
                page.set_percent(100);
                page.set_info(tr("Установлено. CRC проверена.").into());
            }
            Err(trouble) => {
                journal::error(&format!("Firmware update failed: {}{}", trouble.label, trouble.rest));
                page.set_progress(false);
                page.set_info(format!("{} · {}", tr("Запись не подтверждена"), words(&trouble)).into());
            }
        }
        self.bench.facts = Facts::default();
        self.show_factory(app);
        self.show_device(app);
    }

    // -- the clock ---------------------------------------------------------------------------
    /// Thirty times a second. `open`: the window can be seen. `pressed`: keys since the last time
    pub fn tend(&mut self, app: &App, open: bool, passed: f32, pressed: &[u8]) {
        let page = Machine::get(app);
        let view = match (app.get_page(), app.get_section()) {
            _ if !open => View::None,
            (5, 4) => View::Firmware,
            (5, 5) => View::Device,
            (6, _) => View::Assistant,
            _ => View::None,
        };
        if view != self.bench.view {
            self.stop_keys(app);
            self.stop_lamp(app);
            self.darken();
            if !page.get_busy() {
                page.set_risk(false);
                page.set_progress(false);
                page.set_info(Default::default());
            }
            (self.bench.view, self.bench.show, self.bench.lit) = (view, None, 0.0);
            if view != View::None {
                self.show_factory(app);
                self.show_device(app);
            }
            if view == View::Device {
                self.inspect(app);
            }
        }
        if view == View::None {
            return;
        }
        if self.bench.looked.elapsed() > Duration::from_millis(500) {
            self.bench.looked = Instant::now();
            self.show_device(app);
        }
        if page.get_testing() && !pressed.is_empty() {
            for key in pressed {
                self.bench.seen[usize::from(*key)] = true;
            }
            self.show_keys_seen(app);
        }
        if view == View::Assistant {
            // The usual look for the keyboard is too slow for somebody plugging a cable.
            if page.get_state() != 4 && !page.get_busy() && self.bench.probed.elapsed() > Duration::from_millis(2500) {
                self.bench.probed = Instant::now();
                let _ = self.orders.send(Order::Probe);
            }
            self.light_up(app, passed);
        }
    }

    /// The board above the steps: it lights up as they get done, then plays.
    fn light_up(&mut self, app: &App, passed: f32) {
        let (page, bench) = (Machine::get(app), &mut self.bench);
        let white = app.global::<Theme>().get_light();
        bench.phase += passed;
        if page.get_stage() == 3 {
            let engine = bench.show.get_or_insert_with(|| {
                let aurora = EFFECTS.iter().find(|effect| effect.id == "aurora").unwrap_or(&EFFECTS[0]);
                let mut engine = Engine::new();
                engine.set(&mix::pack(&[Layer::alone(aurora, &aurora.defaults())], &[[0; 3]; N], true).unwrap_or_default());
                engine
            });
            for (i, light) in engine.frame(passed, &[], &[0; LEVELS]).into_iter().enumerate() {
                update(&bench.lights, i, on_screen(light.map(lifted), white));
            }
            return;
        }
        let written = if page.get_busy() { page.get_percent() as f32 / 100.0 } else { 0.0 };
        bench.lit += ((page.get_stage() as f32 + written) / 3.0 - bench.lit) * 0.12;
        let accent = self.accent();
        let glow = 0.55 + 0.45 * (self.bench.phase * 3.6).sin();
        for (i, key) in KEYS.iter().enumerate() {
            let hint = page.get_stage() == 0 && HINT.contains(&key.label);
            let power = if hint { glow } else { ((self.bench.lit * 18.0 - key.x - key.w / 2.0) / 1.6).clamp(0.0, 1.0) };
            let light = accent.map(|v| (f32::from(v) * power).round() as u8);
            update(&self.bench.lights, i, if power > 0.02 { on_screen(light, white) } else { Color::default() });
        }
    }
}

pub fn connect(app: &App, studio: &Shared) {
    let page = Machine::get(app);
    page.set_lights(studio.borrow().bench.lights.clone().into());
    macro_rules! on {
        ($event:ident, |$app:ident, $me:ident $(, $arg:ident)*| $body:expr) => {{
            let (window, studio) = (app.as_weak(), studio.clone());
            page.$event(move |$($arg),*| {
                let ($app, $me) = (&window.unwrap(), &mut *studio.borrow_mut());
                $body
            });
        }};
    }
    on!(on_inspect, |app, me| me.inspect(app));
    on!(on_test_keys, |app, me| me.test_keys(app));
    on!(on_shine, |app, me, lamp| me.shine(app, lamp as usize));
    on!(on_install, |app, me, which| me.prepare(app, if which == 0 { Target::Ours } else { Target::Stock }));
    let window = app.as_weak();
    page.on_report(move || ask(&window.unwrap(), REPORT_FILE, "TXT|*.txt", Some("Rainy-report.txt".into())));
    let window = app.as_weak();
    page.on_pick_file(move || ask(&window.unwrap(), FACTORY_FILE, "Wobkey|*.exe;*.bin", None));
    page.on_site(|| drop(system::start(firmware::SITE)));
}

/// Typing in other programs is none of our business.
pub fn in_front(app: &App) -> bool {
    handle(app.window()).is_some_and(system::is_in_front)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_firmware_has_a_name() {
        let ours = News { port: Some("USB"), version: 9, minor: 2, ..News::default() };
        assert_eq!(firmware_name(None, &ours), "Rainy Studio V9.2");
        assert_eq!(firmware_name(Some([0x30, 0x92, 0x23, 0x2A]), &ours), "Rainy Studio V10");
        assert_eq!(firmware_name(None, &News { stock: true, ..ours.clone() }), "Заводская V0111");
        assert_eq!(firmware_name(Some([0x00, 0x4B, 0xE4, 0x85]), &ours), "Заводская V0111");
        assert_eq!(state(&ours), 4);
        assert_eq!(state(&News { version: 7, ..ours.clone() }), 3);
        assert_eq!(state(&News { version: 0, stock: true, ..ours.clone() }), 2);
        assert_eq!(state(&News { stock: true, port: Some("2,4 ГГц"), ..ours }), 1);
        assert_eq!(state(&News::default()), 0);
    }

    #[test]
    fn the_middle_of_the_times() {
        assert_eq!(median(&[3.0, 1.0, 2.0]), 2.0);
        assert_eq!(median(&[4.0, 1.0, 2.0, 3.0]), 2.5);
        assert_eq!(median(&[]), 0.0);
    }
}
