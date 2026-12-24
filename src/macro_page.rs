//! The page for macros: record or build the steps, choose a key, write them.
use std::path::Path;
use std::rc::Rc;

use slint::winit_030::WinitWindowAccessor;
use slint::{Color, ComponentHandle, Model, SharedString, VecModel};

use crate::codes::{CATALOG, SYSTEM};
use crate::fx::{KEYS, N};
use crate::keys::{FN, Keymap, Layers, SURE, basic, name};
use crate::lang::tr;
use crate::link::Order;
use crate::macros::{self, Act, BUTTONS, MODS, Macro, NAME, PAUSE, Place, Plan, REPEATS, Repeat, Step, Store, TRIGGERS, Wish, length, place_of, usable};
use crate::player::{Player, Windows};
use crate::recorder::{Pauses, Recorder, tidy};
use crate::{App, Cluster, Entry, Facts, Item, Macros, NOBODY_THERE, Shared, Studio, TALKING, Theme, ask, list, notify, update};

const BUTTON_NAMES: [&str; 5] =
    ["Левая кнопка мыши", "Правая кнопка мыши", "Средняя кнопка мыши", "Кнопка мыши «Назад»", "Кнопка мыши «Вперёд»"];
const HELD: [&str; 4] = ["Ctrl", "Shift", "Alt", "Win"];
/// Seconds without a key, and the recording ends by itself
const QUIET: f32 = 60.0;
/// The kinds of files this page asks for
pub const PROGRAM: i32 = 7;
pub const IMPORT: i32 = 8;
pub const EXPORT: i32 = 9;

struct Tape {
    recorder: Recorder,
    /// Just one key or combination
    single: bool,
    /// The number of events that are on the screen
    seen: usize,
    /// The step the recording goes below
    below: usize,
}

pub struct Page {
    pub store: Store,
    pub player: Player,
    /// The memory of the keyboard, once it was read
    raw: Option<Vec<u8>>,
    /// It differs from what was written last.
    conflict: bool,
    /// A write is on its way.
    working: bool,
    /// The macro the last write takes away
    removing: Option<i64>,
    /// The next answer of the keyboard brings no words: an error is still to be read.
    hush: bool,
    /// The chosen macro
    current: Option<i64>,
    /// For undo: how macros were before a change
    past: Vec<Macro>,
    tape: Option<Tape>,
    /// The steps while one of them is dragged
    order: Option<Vec<Step>>,
    /// What waits for a yes
    asked: Option<Wish>,
    items: Rc<VecModel<Item>>,
    steps: Rc<VecModel<Item>>,
    lights: Rc<VecModel<Color>>,
    legends: Rc<VecModel<SharedString>>,
    marks: Rc<VecModel<bool>>,
}

/// The keys a macro can press, by their groups. free: F13 to F24 that start nothing
fn catalog(free: impl Fn(u16) -> bool) -> Vec<(&'static str, Vec<(u16, &'static str)>)> {
    let fits = |code: u16| usable(code) && (!TRIGGERS.contains(&code) || free(code));
    let groups = CATALOG.iter().map(|(group, entries)| (*group, entries.iter().copied().filter(|(code, _)| fits(*code)).collect::<Vec<_>>()));
    groups.filter(|(_, entries)| !entries.is_empty()).collect()
}

fn describe(step: &Step) -> (char, String) {
    let button = |button: &macros::Button| BUTTONS.iter().position(|(b, _)| b == button).map_or("", |n| tr(BUTTON_NAMES[n]));
    match step {
        Step::Key(code, mods) => {
            let held = HELD.iter().enumerate().filter(|(bit, _)| mods >> bit & 1 != 0).map(|(_, name)| (*name).to_owned());
            ('\u{e765}', held.chain([name((*code).into())]).collect::<Vec<_>>().join(" + "))
        }
        Step::Down(code) => ('\u{e74b}', format!("{}   {}", tr("Держать"), name((*code).into()))),
        Step::Up(code) => ('\u{e74a}', format!("{}   {}", tr("Отпустить"), name((*code).into()))),
        Step::Pause(ms) => ('\u{e916}', format!("{}   {ms} {}", tr("Пауза"), tr("мс"))),
        Step::Text(text) => ('\u{e8d2}', format!("{}   {}", tr("Текст"), text.split('\n').collect::<Vec<_>>().join(" ⏎ "))),
        Step::Wheel(by) => ('\u{e962}', format!("{} {}   × {}", tr("Колесо"), if *by > 0 { '↑' } else { '↓' }, by.abs())),
        Step::Mouse(which, act) => {
            let act = match act {
                Act::Click => String::new(),
                Act::Down => format!("{}   ", tr("Держать")),
                Act::Up => format!("{}   ", tr("Отпустить")),
            };
            ('\u{e962}', format!("{act}{}", button(which)))
        }
        // The whole path: a file from somebody else may name anything.
        Step::Run(target) => ('\u{e8a7}', format!("{}   {target}", tr("Открыть"))),
    }
}

fn row(step: &Step) -> Item {
    let (sign, text) = describe(step);
    Item { sign: sign.into(), text: text.into(), note: SharedString::default() }
}

/// Shows other rows, and leaves those alone that are the same.
fn fill(model: &VecModel<Item>, rows: Vec<Item>) {
    if model.row_count() == rows.len() {
        rows.into_iter().enumerate().for_each(|(n, row)| update(model, n, row));
    } else {
        model.set_vec(rows);
    }
}

/// What a key goes back to when its macro leaves it
fn home(keymap: &Keymap, titles: &[u16], layer: usize, key: usize) -> u16 {
    let code = keymap.default_code(layer, key);
    let ours = place_of(code) == Some(Place::Board) || titles.contains(&code);
    if ours { basic(layer, key) } else { code }
}

impl Page {
    pub fn new(app: &App, store: Store) -> Self {
        let window = app.as_weak();
        let tell = move |note: &str| {
            let note = note.to_owned();
            // An error means that the window is gone already.
            let _ = window.upgrade_in_event_loop(move |app| notify(&app, &note));
        };
        let mut page = Self {
            player: Player::new(Windows(tell), !cfg!(feature = "shot")),
            raw: None,
            conflict: false,
            working: false,
            removing: None,
            hush: false,
            current: store.items.first().map(|m| m.id),
            past: Vec::new(),
            tape: None,
            order: None,
            asked: None,
            items: Rc::default(),
            steps: Rc::default(),
            lights: Rc::new(VecModel::from(vec![Color::default(); N])),
            legends: Rc::new(VecModel::from(vec![SharedString::default(); N])),
            marks: Rc::new(VecModel::from(vec![false; N])),
            store,
        };
        page.player.bind(&page.store.items);
        page
    }

    fn chosen(&self) -> Option<&Macro> {
        self.store.get(self.current?)
    }

    /// The keyboard is just forgetting this one.
    fn leaving(&self) -> bool {
        self.working && self.current.is_some() && self.current == self.removing
    }

    fn locked(&self) -> bool {
        self.leaving() || self.chosen().is_some_and(Macro::sealed)
    }

    /// "Fn + 3", or what is missing
    fn keys(&self, m: &Macro, codes: Option<&Layers>) -> String {
        let found = self.store.keys(m, codes).into_iter();
        let found: Vec<String> = found.map(|(layer, key)| format!("{}{}", if layer == 1 { "Fn + " } else { "" }, KEYS[key].label)).collect();
        match codes {
            None => tr("Клавиатура не подключена").into(),
            Some(_) if found.is_empty() => tr("Клавиша не выбрана").into(),
            Some(_) => found.join(", "),
        }
    }

    /// One or two sentences about the macro on screen, the most useful ones
    fn advice(&self) -> String {
        let mut words = Vec::new();
        match self.chosen() {
            None => {}
            Some(m) if m.sealed() => words.push(tr("Этот макрос записан другой программой. Он работает, но шаги показать нельзя.")),
            Some(m) if m.place == Place::Board => {
                if m.steps.iter().any(|s| matches!(s, Step::Text(_))) {
                    words.push(tr("Клавиатура печатает текст в той раскладке, которая включена в Windows. Любой язык печатает вариант «Через программу»."));
                }
                if length(&m.steps) > 300 {
                    words.push(tr("Пока макрос играет, не запускай другой: клавиша может остаться нажатой, пока её не нажмёшь снова."));
                }
                if words.is_empty() && !m.steps.is_empty() {
                    words.push(tr("Макрос живёт в клавиатуре и работает без программы на любом компьютере."));
                }
            }
            Some(m) => {
                words.push(tr("Макрос работает, пока Rainy Studio открыта, в том числе в трее. В окна, запущенные от администратора, Windows его не пускает."));
                if matches!(m.repeat, Repeat::Times | Repeat::Toggle) {
                    words.push(tr("Второе нажатие клавиши останавливает его."));
                }
            }
        }
        words.push(tr("Не храни в макросах пароли. В сетевых играх макросы могут быть запрещены."));
        words[..words.len().min(2)].join(" ")
    }

    /// Numbers of removed macros are used again, so their past has to go.
    fn forget(&mut self) {
        let store = &self.store;
        self.past.retain(|before| store.get(before.id).is_some());
    }

    /// Chooses the neighbour of a macro that is gone.
    fn neighbour(&mut self, row: usize) {
        if self.chosen().is_none() {
            self.current = self.store.items.get(row.min(self.store.items.len().saturating_sub(1))).map(|m| m.id);
        }
    }

    fn row(&self) -> usize {
        self.store.items.iter().position(|m| Some(m.id) == self.current).unwrap_or(0)
    }
}

impl Studio {
    /// Everything on the page from the macros as they are
    pub fn show_macros(&self, app: &App) {
        let (page, ui) = (&self.macros, app.global::<Macros>());
        let codes = self.keymap.codes.as_ref();
        let items = page.store.items.iter().map(|m| Item {
            sign: if m.place == Place::Board { "\u{e765}" } else { "\u{e7f4}" }.into(),
            text: m.name.as_str().into(),
            note: page.keys(m, codes).into(),
        });
        fill(&page.items, items.collect());
        ui.set_current(if page.chosen().is_some() { page.row() as i32 } else { -1 });
        let m = page.chosen();
        if page.tape.is_none() && page.order.is_none() {
            self.show_steps(app, m.map_or(&[], |m| &m.steps), ui.get_step());
        }
        let ready = page.raw.is_some() && codes.is_some() && !page.working;
        let recording = page.tape.is_some();
        let mut facts = Facts {
            used: page.store.used() as i32,
            room: macros::ROOM as i32,
            hint: page.advice().into(),
            ready,
            working: page.working,
            pending: ready && !recording && !page.conflict && page.raw.as_ref().is_some_and(|raw| page.store.pending(raw)),
            conflict: page.conflict && !page.working,
            recording,
            can_undo: !page.past.is_empty(),
            locked: page.locked(),
            note: if ready || page.working { "" } else { tr("Клавиатура не подключена") }.into(),
            ..Facts::default()
        };
        if let Some(m) = m {
            (facts.any, facts.name, facts.keys) = (true, m.name.as_str().into(), page.keys(m, codes).into());
            facts.place = i32::from(m.place == Place::Pc);
            facts.repeat = REPEATS.iter().position(|(repeat, _)| *repeat == m.repeat).unwrap_or(0) as i32;
            (facts.count, facts.gap) = (m.count as i32, m.gap as i32);
            facts.playing = page.player.plays(m.id);
            facts.pauses = m.steps.iter().any(|s| matches!(s, Step::Pause(_)));
            facts.filled = !m.steps.is_empty();
        }
        ui.set_facts(facts);
        // the drawn keyboard: this macro's keys, those of the others, and the Fn key
        let (theme, layer) = (app.global::<Theme>(), ui.get_layer() as usize);
        for key in 0..N {
            let code = codes.map(|codes| codes[layer][key]);
            let title = code.and_then(|code| page.store.title(code));
            let own = title.is_some() && code == m.and_then(|m| m.code);
            let light = if title.is_some() {
                theme.get_role_fn()
            } else if codes.is_some() && (key == FN || layer == 1 && SYSTEM.contains(&key)) {
                theme.get_role_system()
            } else {
                Color::default()
            };
            update(&page.lights, key, light);
            update(&page.marks, key, own);
            update(&page.legends, key, title.unwrap_or("").chars().take(5).collect::<String>().into());
        }
    }

    fn show_steps(&self, app: &App, steps: &[Step], chosen: i32) {
        fill(&self.macros.steps, steps.iter().map(row).collect());
        app.global::<Macros>().set_step(if steps.is_empty() { -1 } else { chosen.clamp(0, steps.len() as i32 - 1) });
    }

    /// After something that writes the file. True when it did.
    fn saved<T>(&self, app: &App, result: Result<T, String>) -> Option<T> {
        result.map_err(|note| notify(app, &note)).ok()
    }

    /// Every change of a macro goes through here: undo, the file, the player.
    fn edit_macro(&mut self, app: &App, change: impl FnOnce(&mut Macro)) -> bool {
        let page = &mut self.macros;
        let Some(before) = page.chosen().cloned().filter(|_| page.tape.is_none() && !page.leaving()) else { return false };
        let mut new = before.clone();
        change(&mut new);
        if new == before {
            return true;
        }
        let edited = page.store.edit(new);
        let done = match edited {
            Err(note) => {
                notify(app, &note);
                false
            }
            Ok(moved) => {
                page.past.push(before);
                let extra = page.past.len().saturating_sub(60);
                page.past.drain(..extra);
                page.player.bind(&page.store.items);
                if let Some(why) = moved {
                    notify(app, &format!("{} · {}", tr("Макрос переведён в программу"), tr(why)));
                }
                true
            }
        };
        self.show_macros(app);
        done
    }

    fn edit_steps(&mut self, app: &App, steps: Vec<Step>, chosen: usize) -> bool {
        let done = self.edit_macro(app, |m| m.steps = steps);
        if done {
            let count = self.macros.chosen().map_or(0, |m| m.steps.len()) as i32;
            app.global::<Macros>().set_step((chosen as i32).min(count - 1));
        }
        done
    }

    fn chosen_step(&self, app: &App) -> Option<(usize, &Step)> {
        let n = usize::try_from(app.global::<Macros>().get_step()).ok()?;
        Some((n, self.macros.chosen()?.steps.get(n)?))
    }

    /// New steps go below the chosen one. True when they did.
    fn insert_steps(&mut self, app: &App, fresh: Vec<Step>) -> bool {
        let Some(m) = self.macros.chosen().filter(|m| !fresh.is_empty() && !m.sealed()) else { return false };
        let at = self.chosen_step(app).map_or(0, |(n, _)| n + 1);
        let mut steps = m.steps.clone();
        let last = at + fresh.len() - 1;
        steps.splice(at..at, fresh);
        self.edit_steps(app, steps, last)
    }

    /// Something from a menu or a question: a new step, or the chosen one becomes it.
    fn put_steps(&mut self, app: &App, fresh: Vec<Step>) {
        if !app.global::<Macros>().get_replaces() {
            self.insert_steps(app, fresh);
        } else if let Some((n, _)) = self.chosen_step(app).filter(|_| !fresh.is_empty()) {
            let mut steps = self.macros.chosen().map_or_else(Vec::new, |m| m.steps.clone());
            steps.splice(n..=n, fresh);
            self.edit_steps(app, steps, n);
        }
    }

    fn edit_step(&mut self, app: &App) {
        let ui = app.global::<Macros>();
        let Some((_, step)) = self.chosen_step(app).filter(|_| self.macros.tape.is_none()) else { return };
        ui.set_replaces(true);
        ui.set_answer(SharedString::default());
        match step {
            Step::Pause(ms) => ui.invoke_ask(1, slint::format!("{ms}")),
            Step::Text(text) => ui.invoke_ask(2, text.into()),
            Step::Wheel(by) => ui.invoke_ask(3, slint::format!("{by}")),
            Step::Mouse(..) => ui.set_menu("mouse".into()),
            Step::Run(target) => {
                ui.set_answer(if target.starts_with("http") { target.into() } else { SharedString::default() });
                ui.set_menu("run".into());
            }
            Step::Key(..) | Step::Down(_) | Step::Up(_) => {
                let mark = |on: bool| if on { 2 } else { 1 };
                let line = |text: &str, on: bool| Entry { text: tr(text).into(), mark: mark(on), ..Entry::default() };
                let mut lines = vec![
                    line("Нажать", matches!(step, Step::Key(..))),
                    line("Держать", matches!(step, Step::Down(_))),
                    line("Отпустить", matches!(step, Step::Up(_))),
                ];
                if let Step::Key(code, mods) = step
                    && !MODS.contains(code)
                {
                    let held = HELD.iter().enumerate();
                    lines.extend(held.map(|(bit, name)| Entry { line: bit == 0, ..line(&format!("{} {name}", tr("Вместе с")), mods >> bit & 1 != 0) }));
                }
                lines.push(Entry { line: true, ..line(&format!("{}…", tr("Другая клавиша")), false) });
                ui.set_key_menu(list(lines));
                self.offer_keys(app);
                ui.set_menu("change".into());
            }
        }
    }

    /// The language is another one.
    pub fn translate_macros(&mut self, app: &App) {
        name_buttons(app);
        self.offer_keys(app);
        self.show_macros(app);
    }

    /// The menu with all the keys
    pub fn offer_keys(&self, app: &App) {
        let ui = app.global::<Macros>();
        let groups = self.key_groups();
        let entries = groups.iter().map(|(_, keys)| Cluster {
            entries: list(keys.iter().map(|(_, name)| Entry { text: tr(name).into(), ..Entry::default() })),
        });
        ui.set_groups(list([Cluster::default()].into_iter().chain(entries)));
        let first = Entry { text: tr("Нажать на клавиатуре").into(), off: ui.get_replaces(), ..Entry::default() };
        let names = groups.iter().enumerate().map(|(n, (name, _))| Entry { text: tr(name).into(), more: true, line: n == 0, ..Entry::default() });
        ui.set_group_menu(list([first].into_iter().chain(names)));
    }

    fn key_groups(&self) -> Vec<(&'static str, Vec<(u16, &'static str)>)> {
        let page = &self.macros;
        let board = page.chosen().is_some_and(|m| m.place == Place::Board);
        catalog(|code| board && page.store.title(code).is_none())
    }

    /// A line of the menu for a key step
    fn change_key(&mut self, app: &App, line: i32) {
        let Some((_, step)) = self.chosen_step(app) else { return };
        let (code, mods) = match step {
            Step::Key(code, mods) => (*code, *mods),
            Step::Down(code) | Step::Up(code) => (*code, 0),
            _ => return,
        };
        let new = match line {
            0 => Step::Key(code, mods),
            1 => Step::Down(code),
            2 => Step::Up(code),
            bit => Step::Key(code, mods ^ 1 << (bit - 3)),
        };
        self.put_steps(app, vec![new]);
    }

    /// Another key for the step, or a new step
    fn put_key(&mut self, app: &App, code: u8) {
        let kept = self.chosen_step(app).filter(|_| app.global::<Macros>().get_replaces()).map(|(_, step)| step.clone());
        let new = match kept {
            Some(Step::Down(_)) => Step::Down(code),
            Some(Step::Up(_)) => Step::Up(code),
            Some(Step::Key(_, mods)) => Step::Key(code, mods),
            _ => Step::Key(code, 0),
        };
        self.put_steps(app, vec![new]);
    }

    fn answered(&mut self, app: &App, what: i32, text: &str) {
        let number = text.trim().replace('−', "-").parse::<i64>().ok();
        let steps = match what {
            1 => number.map(|ms| vec![Step::Pause(ms.clamp(1, PAUSE.into()) as u32)]),
            2 => {
                // A long text needs more than one step.
                let signs: Vec<char> = text.replace("\r\n", "\n").chars().filter(|c| *c >= ' ' || matches!(c, '\n' | '\t')).collect();
                Some(signs.chunks(macros::LETTERS).map(|part| Step::Text(part.iter().collect())).collect())
            }
            3 => number.map(|by| by.clamp(-100, 100) as i32).filter(|by| *by != 0).map(|by| vec![Step::Wheel(by)]),
            _ => {
                let page = text.trim();
                let page = if page.contains("://") || page.is_empty() { page.into() } else { format!("https://{page}") };
                (!matches!(text.trim(), "" | "https://")).then(|| vec![Step::Run(page)])
            }
        };
        if let Some(steps) = steps {
            self.put_steps(app, steps);
        }
    }

    // -- recording ------------------------------------------------------------------------
    fn pauses(app: &App) -> Pauses {
        let ui = app.global::<Macros>();
        match ui.get_pauses() {
            0 => Pauses::Kept,
            1 => Pauses::Same(ui.get_long().max(1) as u32),
            _ => Pauses::None,
        }
    }

    fn record(&mut self, app: &App, single: bool) {
        if self.macros.tape.is_some() {
            return self.finish_recording(app);
        }
        if self.macros.chosen().is_none() || self.macros.locked() || !focused(app) {
            return;
        }
        self.macros.player.stop_all();
        let Some(recorder) = Recorder::start() else { return notify(app, "Windows не разрешила запись клавиш") };
        let below = self.chosen_step(app).map_or(0, |(n, _)| n);
        self.macros.tape = Some(Tape { recorder, single, seen: 0, below });
        notify(app, if single { "Нажми клавишу или сочетание" } else { "Идёт запись. Нажимай клавиши, потом останови её кнопкой" });
        self.show_macros(app);
    }

    fn recorded(&self, app: &App) -> Vec<Step> {
        let Some(tape) = &self.macros.tape else { return Vec::new() };
        tidy(&tape.recorder.events(), if tape.single { Pauses::None } else { Self::pauses(app) })
    }

    pub fn finish_recording(&mut self, app: &App) {
        let steps = self.recorded(app);
        let Some(tape) = self.macros.tape.take() else { return };
        drop(tape.recorder);
        app.global::<Macros>().set_step(tape.below as i32);
        self.show_macros(app); // without the preview
        let count = steps.len();
        if steps.is_empty() {
            notify(app, "Ничего не записано");
        } else if self.insert_steps(app, steps) {
            notify(app, &format!("{}: {count}", tr("Записано шагов"))); // otherwise it has said why not
        }
        self.show_macros(app);
    }

    /// Follows the recording and what is playing, while the page is open.
    pub fn follow_macros(&mut self, app: &App, open: bool) {
        let ui = app.global::<Macros>();
        let Some(tape) = &mut self.macros.tape else {
            if open && self.macros.current.is_some_and(|id| self.macros.player.plays(id) != ui.get_facts().playing) {
                self.show_macros(app);
            }
            return;
        };
        let count = tape.recorder.events().len();
        let (below, single) = (tape.below, tape.single);
        let news = std::mem::replace(&mut tape.seen, count) != count;
        let ends = tape.recorder.full() || single && tape.recorder.still() || tape.recorder.quiet() > QUIET;
        if news {
            let fresh = self.recorded(app);
            let mut steps = self.macros.chosen().map_or_else(Vec::new, |m| m.steps.clone());
            let at = if steps.is_empty() { 0 } else { below + 1 };
            let last = (at + fresh.len()) as i32 - 1;
            steps.splice(at..at, fresh);
            self.show_steps(app, &steps, last);
        }
        if ends || !open || !focused(app) {
            self.finish_recording(app);
        }
    }

    // -- the keyboard ---------------------------------------------------------------------
    pub fn read_macros(&mut self, app: &App) {
        if !app.get_linked() {
            return notify(app, NOBODY_THERE);
        }
        if !self.macros.hush {
            notify(app, TALKING);
        }
        let _ = self.orders.send(Order::Macros);
    }

    pub fn home(&self, layer: usize, key: usize) -> u16 {
        home(&self.keymap, &self.macros.store.codes(), layer, key)
    }

    /// Writes the memory and the keys in one go.
    fn commit(&mut self, app: &App, settle: bool, wish: Wish) {
        let Studio { macros: page, keymap, .. } = self;
        let (Some(raw), Some(codes), false) = (&page.raw, &keymap.codes, page.working) else {
            return notify(app, "Подключи клавиатуру, чтобы записать макросы");
        };
        if page.conflict && !settle {
            return notify(app, "Сначала выбери, какие макросы оставить");
        }
        let titles = page.store.codes();
        match page.store.plan(codes, raw, |layer, key| home(keymap, &titles, layer, key), wish) {
            Err(note) => notify(app, &note),
            Ok(plan) => {
                page.removing = if let Wish::Remove(id) = wish { Some(id) } else { None };
                (page.working, keymap.busy) = (true, true);
                notify(app, TALKING);
                let _ = self.orders.send(Order::KeepMacros(Box::new(plan)));
            }
        }
        self.show_macros(app);
    }

    /// The memory was read, perhaps after a write.
    pub fn learn_macros(&mut self, app: &App, raw: Vec<u8>, plan: Option<Plan>) {
        let page = &mut self.macros;
        page.working = false;
        let written = plan.is_some();
        let result = match plan {
            Some(plan) => {
                let row = page.row();
                page.conflict = false;
                let result = page.store.done(plan);
                page.forget();
                page.neighbour(row);
                result
            }
            None => page.store.adopt(&raw).map(|conflict| page.conflict = conflict),
        };
        page.raw = Some(raw);
        page.neighbour(0);
        page.player.bind(&page.store.items);
        if !std::mem::take(&mut page.hush) {
            notify(app, if written { "Макросы записаны в клавиатуру и проверены" } else { "Макросы прочитаны с клавиатуры" });
        }
        self.saved(app, result);
        self.name_macros(app);
        self.show_macros(app);
    }

    /// Something went wrong. What the keyboard holds has to be read again.
    pub fn macros_failed(&mut self, app: &App) {
        if std::mem::take(&mut self.macros.working) {
            (self.macros.raw, self.macros.hush) = (None, true);
            self.read_macros(app);
        }
        self.show_macros(app);
    }

    /// No keyboard: nothing may go on repeating, the key that stops it is gone too.
    pub fn macros_lost(&mut self, app: &App) {
        self.macros.player.stop_all();
        (self.macros.raw, self.macros.working, self.macros.hush) = (None, false, false);
        self.show_macros(app);
    }

    pub fn wants_macros(&self) -> bool {
        self.macros.raw.is_none()
    }

    /// The page with the keys knows macros by their names.
    pub fn name_macros(&mut self, app: &App) {
        self.keymap.names = self.macros.store.entries();
        self.show_keymap(app);
    }

    fn pick_macro_key(&mut self, app: &App, key: usize) {
        let (page, layer) = (&self.macros, app.global::<Macros>().get_layer() as usize);
        let (Some(m), Some(codes)) = (page.chosen(), &self.keymap.codes) else { return };
        if page.raw.is_none() || page.working {
            return;
        }
        if key == FN {
            return notify(app, "Клавишу Fn переназначить нельзя: без неё пропадёт слой Fn");
        }
        if page.store.keys(m, Some(codes)).contains(&(layer, key)) {
            return self.commit(app, false, Wish::Clear(layer, key));
        }
        if !m.filled() {
            return notify(app, "Сначала добавь в макрос шаги");
        }
        let (code, wish) = (codes[layer][key], Wish::Assign(m.id, layer, key));
        if layer == 1 && SYSTEM.contains(&key) && page.store.title(code).is_none() {
            app.set_question_text(slint::format!(
                "Fn + {}   ·   {} → {}\n\n{}",
                KEYS[key].label, name(code), m.name, tr(SURE),
            ));
            app.set_question(12);
            self.macros.asked = Some(wish);
            return;
        }
        self.commit(app, false, wish);
    }

    fn remove_macro(&mut self, app: &App) {
        let page = &mut self.macros;
        let Some(m) = page.chosen().cloned() else { return };
        if m.rooted() && (page.raw.is_none() || page.working || self.keymap.codes.is_none()) {
            return notify(app, "Подключи клавиатуру: макрос нужно убрать и из неё");
        }
        page.asked = Some(Wish::Remove(m.id));
        if m.filled() {
            app.set_question_text(slint::format!("«{}»\n\n{}", m.name, tr("Удалить макрос? Его клавиши снова станут обычными.")));
            return app.set_question(11);
        }
        self.agree(app);
    }

    /// The question was answered with a yes.
    pub fn agree(&mut self, app: &App) {
        let page = &mut self.macros;
        match page.asked.take() {
            Some(Wish::Remove(id)) if page.store.get(id).is_some_and(|m| !m.rooted()) => {
                let row = page.row();
                let result = page.store.drop(id);
                page.forget();
                page.neighbour(row);
                page.player.bind(&page.store.items);
                self.saved(app, result);
                self.show_macros(app);
            }
            Some(wish) => self.commit(app, false, wish),
            None => {}
        }
    }

    /// A file was chosen that is for this page.
    pub fn macro_file(&mut self, app: &App, kind: i32, path: &Path) {
        match kind {
            PROGRAM => self.put_steps(app, vec![Step::Run(path.display().to_string())]),
            EXPORT => {
                let data = serde_json::json!({ "model": crate::keys::MODEL, "version": 1, "macros": self.macros.store.portable() });
                match std::fs::write(path, data.to_string()) {
                    Ok(()) => notify(app, "Файл сохранён"),
                    Err(error) => crate::warn(app, "Конфигурации", &error.to_string()),
                }
            }
            _ => match self.bring(path) {
                Ok(id) => {
                    self.macros.current = Some(id);
                    app.global::<Macros>().set_view(0);
                    self.show_macros(app);
                    app.invoke_go(3);
                    notify(app, "Макросы добавлены. Проверь шаги и назначь клавиши.");
                }
                Err(note) => crate::warn(app, "Конфигурации", &note),
            },
        }
    }

    fn bring(&mut self, path: &Path) -> Result<i64, String> {
        let small = std::fs::metadata(path).is_ok_and(|data| data.len() <= 8 << 20);
        let text = std::fs::read_to_string(path).ok().filter(|_| small).ok_or("Ошибка чтения")?;
        let data: serde_json::Value = serde_json::from_str(&text).map_err(|_| "Некорректный JSON")?;
        let macros = data.get("macros").unwrap_or(&data["backup"]["macros"]);
        self.macros.store.bring(macros)
    }
}

fn name_buttons(app: &App) {
    app.global::<Macros>().set_button_names(list(BUTTON_NAMES.map(|name| tr(name).into())));
}

fn focused(app: &App) -> bool {
    app.window().with_winit_window(|window| window.has_focus()).unwrap_or(false)
}

/// Joins the page with the program.
pub fn connect(app: &App, studio: &Shared) {
    let ui = app.global::<Macros>();
    {
        let page = &studio.borrow().macros;
        ui.set_items(page.items.clone().into());
        ui.set_steps(page.steps.clone().into());
        ui.set_lights(page.lights.clone().into());
        ui.set_legends(page.legends.clone().into());
        ui.set_marks(page.marks.clone().into());
        name_buttons(app);
        if page.store.broken {
            notify(app, "Файл макросов был повреждён, он сохранён как macros-broken.json");
        }
    }
    macro_rules! on {
        ($event:ident, |$app:ident, $me:ident $(, $arg:ident)*| $body:expr) => {{
            let (window, studio) = (app.as_weak(), studio.clone());
            ui.$event(move |$($arg),*| {
                let ($app, $me) = (&window.unwrap(), &mut *studio.borrow_mut());
                $body
            });
        }};
    }
    on!(on_choose, |app, me, n| {
        let page = &mut me.macros;
        page.current = page.store.items.get(n as usize).map(|m| m.id);
        app.global::<Macros>().set_step(i32::MAX);
        me.show_macros(app);
    });
    on!(on_create, |app, me| {
        let page = &mut me.macros;
        let made = page.store.add();
        if let Some(id) = me.saved(app, made) {
            me.macros.current = Some(id);
            app.global::<Macros>().set_view(0);
        }
        me.show_macros(app);
    });
    on!(on_remove, |app, me| me.remove_macro(app));
    on!(on_rename, |app, me, text| {
        let name: String = text.trim().chars().take(NAME).collect();
        if !name.is_empty() {
            me.edit_macro(app, |m| m.name = name);
            me.name_macros(app);
        }
    });
    on!(on_set_place, |app, me, n| {
        me.edit_macro(app, |m| m.place = if n == 0 { Place::Board } else { Place::Pc });
    });
    on!(on_set_repeat, |app, me, n| {
        me.edit_macro(app, |m| m.repeat = REPEATS[n as usize].0);
    });
    on!(on_set_count, |app, me, n| {
        me.edit_macro(app, |m| m.count = n as u32);
    });
    on!(on_set_gap, |app, me, n| {
        me.edit_macro(app, |m| m.gap = n as u32);
    });
    on!(on_show_view, |app, me, n| {
        app.global::<Macros>().set_view(n);
        me.show_macros(app);
    });
    on!(on_show_layer, |app, me, n| {
        app.global::<Macros>().set_layer(n);
        me.show_macros(app);
    });
    on!(on_pick_key, |app, me, key| me.pick_macro_key(app, key as usize));
    let window = app.as_weak();
    ui.on_choose_step(move |n| window.unwrap().global::<Macros>().set_step(n));
    on!(on_carry, |app, me, from, to| {
        if let Some(steps) = me.macros.chosen().filter(|m| !m.sealed()).map(|m| m.steps.clone()) {
            let mut order = me.macros.order.take().unwrap_or(steps);
            let step = order.remove(from as usize);
            order.insert(to as usize, step);
            me.show_steps(app, &order, to);
            me.macros.order = Some(order);
        }
    });
    on!(on_dropped, |app, me| {
        if let Some(order) = me.macros.order.take() {
            let chosen = app.global::<Macros>().get_step();
            me.edit_steps(app, order, chosen as usize);
        }
    });
    on!(on_edit_step, |app, me| me.edit_step(app));
    on!(on_double_step, |app, me| {
        if let Some((_, step)) = me.chosen_step(app) {
            let step = step.clone();
            me.insert_steps(app, vec![step]);
        }
    });
    on!(on_remove_step, |app, me| {
        if let Some((n, _)) = me.chosen_step(app).filter(|_| me.macros.tape.is_none()) {
            let mut steps = me.macros.chosen().map_or_else(Vec::new, |m| m.steps.clone());
            steps.remove(n);
            me.edit_steps(app, steps, n);
        }
    });
    on!(on_undo, |app, me| {
        let page = &mut me.macros;
        if page.tape.is_none() && let Some(before) = page.past.pop() {
            page.current = Some(before.id);
            let result = page.store.back(before);
            page.player.bind(&page.store.items);
            me.saved(app, result);
            me.name_macros(app);
            me.show_macros(app);
        }
    });
    on!(on_record, |app, me, single| me.record(app, single));
    on!(on_offer, |app, me| me.offer_keys(app));
    on!(on_put_key, |app, me, group, n| {
        let code = me.key_groups().get(group as usize - 1).and_then(|(_, keys)| Some(keys.get(n as usize)?.0));
        if let Some(code) = code.and_then(|code| u8::try_from(code).ok()) {
            me.put_key(app, code);
        }
    });
    on!(on_change_key, |app, me, line| me.change_key(app, line));
    on!(on_put_mouse, |app, me, n, act| {
        let step = match act {
            0 => Step::Mouse(BUTTONS[n as usize].0, Act::Click),
            1 => Step::Mouse(BUTTONS[n as usize].0, Act::Down),
            2 => Step::Mouse(BUTTONS[n as usize].0, Act::Up),
            _ => Step::Wheel(n),
        };
        me.put_steps(app, vec![step]);
    });
    let window = app.as_weak();
    ui.on_choose_program(move || ask(&window.unwrap(), PROGRAM, "Программы (*.exe *.lnk *.bat *.cmd)|*.exe;*.lnk;*.bat;*.cmd", None));
    on!(on_answered, |app, me, what, text| me.answered(app, what, &text));
    on!(on_level_pauses, |app, me| {
        let same = if let Pauses::Same(ms) = Studio::pauses(app) { Some(ms) } else { None };
        let step = app.global::<Macros>().get_step().max(0) as usize;
        let steps = me.macros.chosen().map_or_else(Vec::new, |m| m.steps.clone()).into_iter();
        let steps = steps.filter_map(|s| if matches!(s, Step::Pause(_)) { same.map(Step::Pause) } else { Some(s) });
        me.edit_steps(app, steps.collect(), step);
    });
    on!(on_play, |app, me| {
        if let Some(m) = me.macros.chosen() {
            if me.macros.player.plays(m.id) {
                me.macros.player.stop_all();
            } else {
                me.macros.player.play(m);
                notify(app, "Макрос сыграет через 3 секунды. Перейди в нужное окно.");
            }
        }
        me.show_macros(app);
    });
    on!(on_commit, |app, me, settle| me.commit(app, settle, Wish::Nothing));
    on!(on_take, |app, me| {
        let page = &mut me.macros;
        let Some(raw) = page.raw.clone().filter(|_| !page.working) else { return };
        let before = page.store.items.clone();
        let result = page.store.take(&raw);
        if me.saved(app, result).is_some() {
            let page = &mut me.macros;
            page.conflict = false;
            page.past.extend(before.into_iter().filter(|old| page.store.get(old.id) != Some(old)));
            page.player.bind(&page.store.items);
        }
        me.name_macros(app);
        me.show_macros(app);
    });
    on!(on_read, |app, me| me.read_macros(app));
    let window = app.as_weak();
    app.on_import_macros(move || ask(&window.unwrap(), IMPORT, "JSON|*.json", None));
    let window = app.as_weak();
    app.on_export_macros(move || ask(&window.unwrap(), EXPORT, "JSON|*.json", Some("Rainy-macros".into())));
}
