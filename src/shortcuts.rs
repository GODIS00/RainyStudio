//! Shortcuts of Windows that work while the program runs, also from beside the clock: eight of
//! them, each with an action. The keys go through RegisterHotKey, nothing watches the keyboard.
use std::path::{Path, PathBuf};
use std::ptr::null_mut;
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::Duration;
use std::{fs, io};

use serde_json::{Value, json};
use slint::winit_030::winit::keyboard::KeyCode;
use slint::winit_030::winit::platform::scancode::PhysicalKeyExtScancode;
use slint::ComponentHandle;
use windows_sys::Win32::System::Threading::GetCurrentThreadId;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{MAPVK_VSC_TO_VK, MapVirtualKeyW, RegisterHotKey, UnregisterHotKey};
use windows_sys::Win32::UI::WindowsAndMessaging::{GetMessageW, MSG, PM_NOREMOVE, PeekMessageW, PostThreadMessageW, WM_APP, WM_HOTKEY, WM_QUIT};

use crate::effects::STOCK;
use crate::keys::MODEL;
use crate::lang::{say, tr};
use crate::player::is_down;
use crate::{App, Bind, Binds, OWN, Shared, Studio, ask, config, list, notify, reveal, warn};

pub const ROWS: usize = 8;
/// The kinds of files this page asks for
pub const IMPORT: i32 = 10;
pub const EXPORT: i32 = 11;

const EDITOR: &str = "Показать редактор";
const LIGHT: &str = "Штатные эффекты";
const DRAWING: &str = "Применить рисунок";
const EFFECT: &str = "Эффект · ";
const PROFILE: &str = "Профиль · ";
/// The bits of Windows, in the order of the words
const HELD: [(u32, &str); 3] = [(2, "Ctrl+"), (1, "Alt+"), (4, "Shift+")];

/// Keys Windows can listen to: what is held, as RegisterHotKey wants it, and the virtual key
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Combo {
    held: u32,
    vk: u32,
}

impl Combo {
    /// The words are those of Qt, as the files of the Python version have them.
    fn read(text: &str) -> Option<Self> {
        let (mut held, mut rest) = (0, text);
        for (bit, word) in HELD {
            if let Some(tail) = rest.strip_prefix(word) {
                (held, rest) = (held | bit, tail);
            }
        }
        let one = |text: &str| text.bytes().next().filter(|_| text.len() == 1);
        let vk = if let Some(digit) = rest.strip_prefix("Num+") {
            0x60 + u32::from(one(digit).filter(u8::is_ascii_digit)? - b'0')
        } else if let Some(sign) = one(rest) {
            Some(sign).filter(|c| c.is_ascii_digit() || c.is_ascii_uppercase())?.into()
        } else {
            let n: u32 = rest.strip_prefix('F').filter(|n| !n.starts_with(['0', '+']))?.parse().ok()?;
            0x6F + Some(n).filter(|n| (1..=12).contains(n))?
        };
        (held & 3 != 0).then_some(Self { held, vk })
    }

    fn text(self) -> String {
        let key = match self.vk {
            0x60..0x6A => format!("Num+{}", self.vk - 0x60),
            0x70..0x7C => format!("F{}", self.vk - 0x6F),
            vk => char::from(vk as u8).into(),
        };
        words(self.held) + &key
    }
}

fn words(held: u32) -> String {
    HELD.iter().filter(|(bit, _)| held & bit != 0).map(|(_, word)| *word).collect()
}

/// What a key on the keyboard is called here. None: it is only held together with others.
fn called(key: KeyCode) -> Option<String> {
    use KeyCode::*;
    if matches!(key, ControlLeft | ControlRight | AltLeft | AltRight | ShiftLeft | ShiftRight | SuperLeft | SuperRight) {
        return None;
    }
    let name = format!("{key:?}");
    if let Some(digit) = name.strip_prefix("Numpad").filter(|rest| rest.len() == 1) {
        return Some(format!("Num+{digit}"));
    }
    // The letter Windows sees there, whatever language is on
    // SAFETY: only numbers.
    let vk = key.to_scancode().map_or(0, |scan| unsafe { MapVirtualKeyW(scan, MAPVK_VSC_TO_VK) });
    let sign = u8::try_from(vk).ok().filter(|c| c.is_ascii_digit() || c.is_ascii_uppercase());
    Some(sign.map_or(name, |c| char::from(c).into()))
}

/// Who listens to the keys: Windows, or a test
pub trait Ear {
    /// False: another program has these keys.
    fn hold(&mut self, id: i32, combo: Combo) -> bool;
    fn release(&mut self, id: i32);
}

const WAKE: u32 = WM_APP + 1;

enum Order {
    Hold(i32, Combo, Sender<bool>),
    Release(i32),
}

/// A thread that waits for the keys. There is none before the first shortcut.
pub struct Windows {
    fire: Option<Box<dyn Fn(i32) + Send>>,
    line: Option<(u32, Sender<Order>)>,
}

impl Windows {
    pub fn new(fire: impl Fn(i32) + Send + 'static) -> Self {
        Self { fire: Some(Box::new(fire)), line: None }
    }

    fn tell(&self, order: Order) {
        if let Some((thread, orders)) = &self.line {
            let _ = orders.send(order);
            // SAFETY: only numbers.
            unsafe { PostThreadMessageW(*thread, WAKE, 0, 0) };
        }
    }
}

impl Ear for Windows {
    fn hold(&mut self, id: i32, combo: Combo) -> bool {
        if let Some(fire) = self.fire.take() {
            let (orders, inbox) = channel();
            let (ready, started) = channel();
            thread::spawn(move || listen(&ready, &inbox, &fire));
            self.line = started.recv_timeout(Duration::from_secs(2)).ok().map(|thread| (thread, orders));
        }
        let (reply, answer) = channel();
        self.tell(Order::Hold(id, combo, reply));
        answer.recv_timeout(Duration::from_secs(2)).unwrap_or(false)
    }

    fn release(&mut self, id: i32) {
        self.tell(Order::Release(id));
    }
}

impl Drop for Windows {
    fn drop(&mut self) {
        if let Some((thread, _)) = self.line {
            // SAFETY: only numbers. Windows forgets the keys together with the thread.
            unsafe { PostThreadMessageW(thread, WM_QUIT, 0, 0) };
        }
    }
}

fn listen(ready: &Sender<u32>, inbox: &Receiver<Order>, fire: &dyn Fn(i32)) {
    let mut message = MSG::default();
    // SAFETY: the message belongs to this thread, and so do the hotkeys below. The first call makes the queue.
    unsafe { PeekMessageW(&mut message, null_mut(), 0x400, 0x400, PM_NOREMOVE) };
    let _ = ready.send(unsafe { GetCurrentThreadId() });
    while unsafe { GetMessageW(&mut message, null_mut(), 0, 0) } > 0 {
        if message.message == WM_HOTKEY {
            fire(message.wParam as i32);
        }
        for order in inbox.try_iter() {
            match order {
                // Bit 14: no repeats while the keys are held.
                Order::Hold(id, combo, reply) => {
                    let _ = reply.send(unsafe { RegisterHotKey(null_mut(), id, combo.held | 0x4000, combo.vk) } != 0);
                }
                Order::Release(id) => {
                    unsafe { UnregisterHotKey(null_mut(), id) };
                }
            }
        }
    }
}

struct Bound {
    id: i32,
    combo: Combo,
    action: String,
}

pub struct Shortcuts {
    path: Option<PathBuf>,
    /// What the page shows: the keys and the action
    pub rows: Vec<(String, String)>,
    /// What works now
    bound: Vec<Bound>,
    ear: Box<dyn Ear>,
    /// The row that waits for keys
    recording: Option<usize>,
}

fn valid(action: &str, profiles: &[String]) -> bool {
    [EDITOR, LIGHT, DRAWING].contains(&action)
        || action.strip_prefix(EFFECT).is_some_and(|name| STOCK.iter().any(|(other, _)| *other == name))
        || action.strip_prefix(PROFILE).is_some_and(|name| profiles.iter().any(|other| other == name))
}

fn actions(profiles: &[String]) -> Vec<String> {
    let first = [EDITOR, LIGHT, DRAWING].map(str::to_owned).into_iter();
    first.chain(STOCK.iter().map(|(name, _)| format!("{EFFECT}{name}"))).chain(profiles.iter().map(|name| format!("{PROFILE}{name}"))).collect()
}

fn pairs(data: &Value) -> Option<Vec<(String, String)>> {
    let pair = |row: &Value| match row.as_array()?.as_slice() {
        [keys, action] => Some((keys.as_str()?.to_owned(), action.as_str()?.to_owned())),
        _ => None,
    };
    data.as_array()?.iter().map(pair).collect()
}

/// A file of the program itself. Damaged ones count as empty, as in Python.
fn stored(path: &Path) -> Option<Vec<(String, String)>> {
    let text = fs::read_to_string(path).ok().filter(|text| text.len() <= 65536)?;
    let rows = pairs(&serde_json::from_str(&text).ok()?)?;
    let short = |text: &String| text.chars().count() <= 100;
    (rows.len() <= ROWS && rows.iter().all(|(keys, action)| short(keys) && short(action))).then_some(rows)
}

/// The shortcuts of an exported file. They only go to the page: saving is up to the user.
fn check(rows: Vec<(String, String)>, profiles: &[String]) -> Result<Vec<(String, String)>, &'static str> {
    const WRONG: &str = "Неверные сочетания";
    if rows.len() != ROWS {
        return Err(WRONG);
    }
    for (n, (keys, action)) in rows.iter().enumerate() {
        if keys.chars().count() > 60 || !valid(action, profiles) {
            return Err("Недоступное действие или профиль");
        }
        if !keys.is_empty() && (Combo::read(keys).is_none() || rows[..n].iter().any(|(other, _)| other == keys)) {
            return Err(WRONG);
        }
    }
    Ok(rows)
}

fn import(text: &str, profiles: &[String]) -> Result<Vec<(String, String)>, &'static str> {
    let data: Value = serde_json::from_str(text).map_err(|_| "Некорректный JSON")?;
    let rows = data.get("shortcuts").unwrap_or(&data["backup"]["shortcuts"]);
    if data["model"] != MODEL || data["version"] != 1 || rows.is_null() {
        return Err("Неверная раскладка или модель");
    }
    check(pairs(rows).ok_or("Неверные сочетания")?, profiles)
}

impl Shortcuts {
    pub fn new(ear: Box<dyn Ear>) -> Self {
        Self { path: None, rows: vec![(String::new(), EDITOR.into()); ROWS], bound: Vec::new(), ear, recording: None }
    }

    /// On the first start those of the Python version are copied.
    pub fn load(ear: Box<dyn Ear>) -> Self {
        let mut all = Self::new(ear);
        all.path = config::folder().map(|folder| folder.join("shortcuts.json"));
        if let Some(own) = &all.path {
            let python = own.parent().and_then(Path::parent).map(|p| p.to_path_buf().join("shortcuts.json"));
            let source = if own.exists() { Some(own.clone()) } else { python };
            for (row, saved) in all.rows.iter_mut().zip(source.and_then(|path| stored(&path)).unwrap_or_default()) {
                *row = saved;
            }
        }
        all
    }

    pub fn forget(&mut self) {
        self.rows = vec![(String::new(), EDITOR.into()); ROWS];
    }

    fn write(&self, rows: &[(String, String)]) -> io::Result<()> {
        self.path.as_ref().map_or(Ok(()), |path| config::put(path, &json!(rows).to_string()))
    }

    /// The old shortcuts go on working until Windows and the file have both taken the new ones.
    /// write false: at the start, when whatever is possible should work. Returns the words for the page.
    pub fn save(&mut self, profiles: &[String], write: bool) -> Option<String> {
        let taken: Vec<i32> = self.bound.iter().map(|b| b.id).collect();
        let mut free = (0..2 * ROWS as i32).filter(|id| !taken.contains(id));
        let (mut next, mut staged, mut bad, mut data) = (Vec::<Bound>::new(), Vec::new(), Vec::new(), self.rows.clone());
        for (n, (keys, action)) in self.rows.iter().enumerate() {
            let fine = valid(action, profiles);
            if keys.is_empty() {
                if !fine {
                    data[n].1 = EDITOR.into();
                }
                continue;
            }
            let combo = Combo::read(keys).filter(|combo| fine && next.iter().all(|b| b.combo != *combo));
            let held = combo.and_then(|combo| {
                if let Some(old) = self.bound.iter().find(|b| b.combo == combo) {
                    return Some((old.id, combo));
                }
                let id = free.next()?;
                self.ear.hold(id, combo).then(|| {
                    staged.push(id);
                    (id, combo)
                })
            });
            match held {
                Some((id, combo)) => next.push(Bound { id, combo, action: action.clone() }),
                None => bad.push((n + 1).to_string()),
            }
        }
        let mut problem = (!bad.is_empty()).then(|| format!("{} · {}", tr("Занятые или неподдерживаемые сочетания"), bad.join(", ")));
        if write && problem.is_none() {
            problem = self.write(&data).err().map(|error| error.to_string());
        }
        if let (true, Some(problem)) = (write, &problem) {
            staged.into_iter().for_each(|id| self.ear.release(id));
            return Some(format!("{} {problem}", tr("Изменения не применены.")));
        }
        for old in &self.bound {
            if next.iter().all(|b| b.id != old.id) {
                self.ear.release(old.id);
            }
        }
        self.bound = next;
        if write { Some(tr("Сочетания сохранены").into()) } else { problem }
    }

    pub fn stop_recording(&mut self, app: &App) {
        if self.recording.take().is_some() {
            app.global::<Binds>().set_recording(-1);
        }
    }

    pub fn records(&self) -> bool {
        self.recording.is_some()
    }

    fn put(&mut self, app: &App, keys: String) {
        if let Some(row) = self.recording {
            self.rows[row].0 = keys;
            self.stop_recording(app);
            self.show(app);
        }
    }

    /// A key was pressed while a row waits for one.
    pub fn captured(&mut self, app: &App, key: KeyCode) {
        const SUPER: [u16; 2] = [0x5B, 0x5C];
        if key == KeyCode::Escape {
            return self.stop_recording(app);
        }
        if SUPER.into_iter().any(is_down) {
            return; // these belong to Windows
        }
        if let Some(name) = called(key) {
            let held = [(2, 0x11), (1, 0x12), (4, 0x10)].into_iter().filter(|(_, vk)| is_down(*vk)).map(|(bit, _)| bit).sum();
            self.put(app, words(held) + &name);
        }
    }

    pub fn show(&self, app: &App) {
        let rows = self.rows.iter().map(|(keys, action)| Bind { keys: keys.into(), action: say(action).into() });
        app.global::<Binds>().set_rows(list(rows));
    }
}

impl Studio {
    fn profile_names(&self) -> Vec<String> {
        self.looks().map(|(name, ..)| name.to_owned()).collect()
    }

    pub fn save_shortcuts(&mut self, app: &App, write: bool) {
        self.shortcuts.stop_recording(app);
        let names = self.profile_names();
        if let Some(note) = self.shortcuts.save(&names, write) {
            app.global::<Binds>().set_note(note.into());
        }
        self.shortcuts.show(app);
    }

    pub fn shortcut_file(&mut self, app: &App, kind: i32, path: &Path) {
        let names = self.profile_names();
        let result = if kind == EXPORT {
            check(self.shortcuts.rows.clone(), &names).map_err(str::to_owned).and_then(|rows| {
                let data = json!({ "model": MODEL, "version": 1, "shortcuts": rows });
                fs::write(path, data.to_string()).map_err(|error| error.to_string())?;
                notify(app, "Файл сохранён");
                Ok(())
            })
        } else {
            let small = fs::metadata(path).is_ok_and(|data| data.len() <= 8 << 20);
            let text = fs::read_to_string(path).ok().filter(|_| small).ok_or("Ошибка чтения");
            text.and_then(|text| import(&text, &names)).map_err(str::to_owned).map(|rows| {
                self.shortcuts.rows = rows;
                self.shortcuts.show(app);
                app.invoke_go(4);
                app.global::<Binds>().set_note(tr("Проверь сочетания и нажми «Сохранить сочетания»").into());
            })
        };
        if let Err(note) = result {
            warn(app, "Конфигурации", &note);
        }
    }
}

/// The keys of a shortcut were pressed somewhere. The state is free again before the action starts.
fn fired(app: &App, studio: &Shared, id: i32) {
    let action = {
        let me = &mut *studio.borrow_mut();
        let Some(bound) = me.shortcuts.bound.iter().find(|b| b.id == id) else { return };
        if me.shortcuts.records() {
            let keys = bound.combo.text(); // Windows keeps them from the page, which waits for them.
            return me.shortcuts.put(app, keys);
        }
        bound.action.clone()
    };
    match action.as_str() {
        EDITOR => reveal(app),
        DRAWING => app.invoke_apply(),
        LIGHT => app.invoke_own_light(),
        _ => {
            if let Some(name) = action.strip_prefix(EFFECT) {
                match STOCK.iter().position(|(other, _)| *other == name) {
                    Some(mode) => app.invoke_choose(OWN + mode as i32),
                    None => notify(app, "Эффект недоступен"),
                }
            } else if let Some(name) = action.strip_prefix(PROFILE) {
                let place = studio.borrow().looks().position(|(other, ..)| other == name);
                match place {
                    Some(n) => {
                        app.invoke_load_profile(n as i32);
                        app.invoke_apply();
                    }
                    None => notify(app, "Этот профиль удалён"),
                }
            }
        }
    }
}

/// What Windows calls from its own thread
pub fn ear(app: &App) -> Box<dyn Ear> {
    let window = app.as_weak();
    Box::new(Windows::new(move |id| {
        // An error means that the window is gone already.
        let _ = window.upgrade_in_event_loop(move |app| app.global::<Binds>().invoke_fired(id));
    }))
}

pub fn connect(app: &App, studio: &Shared) {
    let ui = app.global::<Binds>();
    macro_rules! on {
        ($event:ident, |$app:ident, $me:ident $(, $arg:ident)*| $body:expr) => {{
            let (window, studio) = (app.as_weak(), studio.clone());
            ui.$event(move |$($arg),*| {
                let ($app, $me) = (&window.unwrap(), &mut *studio.borrow_mut());
                $body
            });
        }};
    }
    let (window, state) = (app.as_weak(), studio.clone());
    ui.on_fired(move |id| fired(&window.unwrap(), &state, id));
    on!(on_refresh, |app, me| {
        me.shortcuts.stop_recording(app);
        me.shortcuts.show(app);
    });
    on!(on_record, |app, me, row| {
        let again = me.shortcuts.recording == Some(row as usize);
        me.shortcuts.recording = (!again).then_some(row as usize);
        app.global::<Binds>().set_recording(if again { -1 } else { row });
    });
    on!(on_clear, |app, me, row| {
        me.shortcuts.stop_recording(app);
        me.shortcuts.rows[row as usize].0.clear();
        me.shortcuts.show(app);
    });
    on!(on_open, |app, me, row| {
        me.shortcuts.stop_recording(app);
        let (mut names, now) = (actions(&me.profile_names()), &me.shortcuts.rows[row as usize].1);
        if !names.contains(now) {
            names.push(now.clone()); // a profile that is gone
        }
        let ui = app.global::<Binds>();
        ui.set_current(names.iter().position(|name| name == now).map_or(-1, |n| n as i32));
        ui.set_options(list(names.iter().map(|name| crate::Entry { text: say(name).into(), ..Default::default() })));
        ui.set_menu(row);
    });
    on!(on_choose, |app, me, row, n| {
        // The names are kept in Russian. One beyond the list is the profile that is gone.
        if let Some(action) = actions(&me.profile_names()).get(n as usize) {
            me.shortcuts.rows[row as usize].1.clone_from(action);
        }
        me.shortcuts.show(app);
    });
    on!(on_save, |app, me| me.save_shortcuts(app, true));
    let window = app.as_weak();
    app.on_import_shortcuts(move || ask(&window.unwrap(), IMPORT, "JSON|*.json", None));
    let window = app.as_weak();
    app.on_export_shortcuts(move || ask(&window.unwrap(), EXPORT, "JSON|*.json", Some("Rainy-shortcuts".into())));
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::rc::Rc;

    /// Two programs: this one and another that has Ctrl+Alt+Q.
    #[derive(Clone, Default)]
    struct Fake(Rc<RefCell<Vec<(i32, Combo)>>>);

    impl Ear for Fake {
        fn hold(&mut self, id: i32, combo: Combo) -> bool {
            let mut held = self.0.borrow_mut();
            assert!(held.iter().all(|(other, _)| *other != id));
            let fine = combo.text() != "Ctrl+Alt+Q" && held.iter().all(|(_, other)| *other != combo);
            if fine {
                held.push((id, combo));
            }
            fine
        }
        fn release(&mut self, id: i32) {
            self.0.borrow_mut().retain(|(other, _)| *other != id);
        }
    }

    impl Fake {
        fn held(&self) -> Vec<String> {
            let mut all: Vec<_> = self.0.borrow().iter().map(|(_, combo)| combo.text()).collect();
            all.sort();
            all
        }
    }

    fn set(all: &mut Shortcuts, rows: &[(&str, &str)]) {
        all.forget();
        for (row, (keys, action)) in all.rows.iter_mut().zip(rows) {
            *row = ((*keys).into(), (*action).into());
        }
    }

    /// Made by tools/shortcuts.py: what Qt and the Python version make of the words
    #[test]
    fn the_words_mean_the_same_as_in_python() {
        let data: Value = serde_json::from_str(include_str!("../tests/shortcuts.json")).unwrap();
        let rows = data.as_array().unwrap();
        assert!(rows.len() > 500);
        for row in rows {
            let text = row[0].as_str().unwrap();
            let wanted = row[1].as_u64().map(|held| Combo { held: held as u32, vk: row[2].as_u64().unwrap() as u32 });
            assert_eq!(Combo::read(text), wanted, "{text}");
            if let Some(combo) = wanted {
                assert_eq!(combo.text(), text);
            }
        }
        for text in ["", "+", "Ctrl+", "Ctrl+F0", "Ctrl+F01", "Ctrl+F+1", "Ctrl+Num+", "Ctrl+Num+12", "Ctrl+я", "ctrl+A"] {
            assert_eq!(Combo::read(text), None, "{text}");
        }
    }

    #[test]
    fn a_failed_change_leaves_the_old_shortcuts() {
        let fake = Fake::default();
        let mut all = Shortcuts::new(Box::new(fake.clone()));
        let names = ["Море".to_owned()];
        set(&mut all, &[("Ctrl+Alt+1", EDITOR), ("Ctrl+Alt+2", "Профиль · Море")]);
        assert_eq!(all.save(&names, true).unwrap(), "Сочетания сохранены");
        assert_eq!(fake.held(), ["Ctrl+Alt+1", "Ctrl+Alt+2"]);
        // Taken by another program, twice the same, without Ctrl, a profile that is gone
        set(&mut all, &[("Ctrl+Alt+3", LIGHT), ("Ctrl+Alt+Q", EDITOR), ("Ctrl+Alt+3", EDITOR), ("F5", EDITOR), ("Ctrl+5", "Профиль · Лес")]);
        assert_eq!(all.save(&names, true).unwrap(), "Изменения не применены. Занятые или неподдерживаемые сочетания · 2, 3, 4, 5");
        assert_eq!(fake.held(), ["Ctrl+Alt+1", "Ctrl+Alt+2"]);
        assert_eq!(all.bound[1].action, "Профиль · Море");
        // At the start the good ones work anyway.
        assert_eq!(all.save(&names, false).unwrap(), "Занятые или неподдерживаемые сочетания · 2, 3, 4, 5");
        assert_eq!(fake.held(), ["Ctrl+Alt+3"]);
    }

    #[test]
    fn a_shortcut_moves_to_another_row() {
        let fake = Fake::default();
        let mut all = Shortcuts::new(Box::new(fake.clone()));
        set(&mut all, &[("Ctrl+Alt+1", EDITOR), ("Ctrl+Alt+2", LIGHT)]);
        all.save(&[], true);
        for _ in 0..20 {
            all.rows.swap(0, 1);
            all.rows[2] = (if all.rows[2].0.is_empty() { "Ctrl+Num+7" } else { "" }.into(), DRAWING.into());
            assert_eq!(all.save(&[], true).unwrap(), "Сочетания сохранены");
        }
        assert_eq!(fake.held(), ["Ctrl+Alt+1", "Ctrl+Alt+2"]);
        assert_eq!(all.bound.iter().find(|b| b.combo.text() == "Ctrl+Alt+2").unwrap().action, LIGHT);
    }

    #[test]
    fn files_are_checked() {
        let file = |rows: Value| json!({ "model": MODEL, "version": 1, "shortcuts": rows }).to_string();
        let mut rows = vec![json!(["", EDITOR]); ROWS];
        rows[3] = json!(["Ctrl+Alt+F12", "Эффект · Волна"]);
        assert_eq!(import(&file(json!(rows)), &[]).unwrap()[3].1, "Эффект · Волна");
        let whole = json!({ "model": MODEL, "version": 1, "backup": { "shortcuts": rows } }).to_string();
        assert!(import(&whole, &[]).is_ok());
        for (n, row, note) in [
            (0, json!(["Ctrl+Alt+F12", EDITOR]), "Неверные сочетания"),
            (0, json!(["F5", EDITOR]), "Неверные сочетания"),
            (0, json!(["", "Профиль · Лес"]), "Недоступное действие или профиль"),
            (0, json!([""]), "Неверные сочетания"),
        ] {
            let mut rows = rows.clone();
            rows[n] = row;
            assert_eq!(import(&file(json!(rows)), &[]), Err(note));
        }
        assert_eq!(import(&file(json!(rows[1..])), &[]), Err("Неверные сочетания"));
        assert_eq!(import("{}", &[]), Err("Неверная раскладка или модель"));
        assert_eq!(import("{", &[]), Err("Некорректный JSON"));
    }

    #[test]
    fn the_keys_have_names() {
        assert_eq!(called(KeyCode::ControlLeft), None);
        assert_eq!(called(KeyCode::Numpad7).unwrap(), "Num+7");
        assert_eq!(called(KeyCode::F11).unwrap(), "F11");
        assert_eq!(called(KeyCode::Digit4).unwrap(), "4");
        assert_eq!(called(KeyCode::Space).unwrap(), "Space");
        assert_eq!(called(KeyCode::NumpadEnter).unwrap(), "NumpadEnter");
    }

    #[test]
    #[ignore = "presses Ctrl+Alt+Shift+F12 on this computer"]
    fn windows_brings_a_shortcut() {
        use crate::player::{self, Event, World};
        let (heard, news) = channel();
        let mut ear = Windows::new(move |id| heard.send(id).unwrap());
        let combo = Combo::read("Ctrl+Alt+Shift+F12").unwrap();
        assert!(ear.hold(5, combo), "another program has the keys");
        assert!(!ear.hold(6, combo));
        let real = player::Windows(|_: &str| {});
        let keys = [0xE0, 0xE1, 0xE2, 0x45];
        for (key, down) in keys.iter().map(|k| (*k, true)).chain(keys.iter().rev().map(|k| (*k, false))) {
            assert!(real.send(&[Event::Key(key, down)]));
        }
        assert_eq!(news.recv_timeout(Duration::from_secs(1)), Ok(5));
        ear.release(5);
        assert!(ear.hold(6, combo));
    }
}
