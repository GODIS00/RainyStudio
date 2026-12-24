//! Plays the macros of the program. F13 to F24 start them: the keyboard sends these keys,
//! nobody else uses them, and Windows reports them without any keyboard hook.
use std::path::Path;
use std::ptr::null_mut;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::channel;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::thread::{self, JoinHandle, sleep};
use std::time::{Duration, Instant};

use windows_sys::Win32::System::Threading::GetCurrentThreadId;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, INPUT, INPUT_0, INPUT_KEYBOARD, INPUT_MOUSE, KEYBDINPUT, MOUSEINPUT, RegisterHotKey, SendInput, UnregisterHotKey,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{GetMessageW, MSG, PM_NOREMOVE, PeekMessageW, PostThreadMessageW, WM_APP, WM_HOTKEY, WM_QUIT};

use crate::macros::{Act, Button, MEDIA, MODS, Macro, Repeat, Step, TRIGGERS};
use crate::system;

/// The virtual key of F13
const FIRST_VK: u16 = 0x7C;
/// A key goes down for this long, then a breath before the next.
const HOLD: Duration = Duration::from_millis(15);
const REST: Duration = Duration::from_millis(10);

/// The virtual key, the scan code and "extended" of a key. Scan codes, as games read those; a
/// virtual key only where Windows gives the scan code two meanings.
pub fn scan(code: u8) -> Option<(u16, u16, bool)> {
    const MAIN: [u8; 66] = [
        0x1e, 0x30, 0x2e, 0x20, 0x12, 0x21, 0x22, 0x23, 0x17, 0x24, 0x25, 0x26, 0x32, 0x31, 0x18, 0x19, 0x10, 0x13, 0x1f, 0x14, 0x16, 0x2f,
        0x11, 0x2d, 0x15, 0x2c, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x0b, 0x1c, 0x01, 0x0e, 0x0f, 0x39, 0x0c, 0x0d, 0x1a,
        0x1b, 0x2b, 0x2b, 0x27, 0x28, 0x29, 0x33, 0x34, 0x35, 0x3a, 0x3b, 0x3c, 0x3d, 0x3e, 0x3f, 0x40, 0x41, 0x42, 0x43, 0x44, 0x57, 0x58,
    ];
    const MOVES: [u8; 10] = [0x52, 0x47, 0x49, 0x53, 0x4f, 0x51, 0x4d, 0x4b, 0x50, 0x48];
    const DIGITS: [u8; 11] = [0x4f, 0x50, 0x51, 0x4b, 0x4c, 0x4d, 0x47, 0x48, 0x49, 0x52, 0x53];
    const FAR: [u8; 12] = [0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6a, 0x6b, 0x6c, 0x6d, 0x6e, 0x76];
    const HELD: [(u8, bool); 8] =
        [(0x1D, false), (0x2A, false), (0x38, false), (0x5B, true), (0x1D, true), (0x36, false), (0x38, true), (0x5C, true)];
    const SOUND: [u16; 7] = [0xAD, 0xAF, 0xAE, 0xB0, 0xB1, 0xB2, 0xB3];
    let from = |list: &[u8], first: u8, extended: bool| (0, u16::from(list[usize::from(code - first)]), extended);
    Some(match code {
        0x04..=0x45 => from(&MAIN, 0x04, false),
        0x46 => (0x2C, 0x37, true),
        0x47 => (0, 0x46, false),
        0x48 => (0x13, 0x45, false),
        0x49..=0x52 => from(&MOVES, 0x49, true),
        0x53 => (0x90, 0x45, true),
        0x54 => (0, 0x35, true),
        0x55 => (0, 0x37, false),
        0x56 => (0, 0x4a, false),
        0x57 => (0, 0x4e, false),
        0x58 => (0, 0x1C, true),
        0x59..=0x63 => from(&DIGITS, 0x59, false),
        0x64 => (0, 0x56, false),
        0x65 => (0, 0x5D, true),
        0x67 => (0, 0x59, false),
        0x68..=0x73 => from(&FAR, 0x68, false),
        0xA8..=0xAE => (SOUND[usize::from(code - MEDIA.start)], 0, true),
        0xE0..=0xE7 => {
            let (scan, extended) = HELD[usize::from(code - MODS.start)];
            (0, scan.into(), extended)
        }
        _ => return None,
    })
}

/// What goes to Windows
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Event {
    Key(u8, bool),
    /// A piece of a sign, as UTF-16
    Sign(u16, bool),
    Button(Button, bool),
    Wheel(bool),
}

/// The computer, or a made up one in the tests
pub trait World: Send + Sync {
    /// All of them at once, so nothing gets in between. False: Windows refused.
    fn send(&self, events: &[Event]) -> bool;
    fn is_down(&self, vk: u16) -> bool;
    /// Opens a page or starts a program. Returns what went wrong.
    fn open(&self, target: &str) -> Option<String>;
    fn tell(&self, note: &str);
}

pub fn is_down(vk: u16) -> bool {
    // SAFETY: it only takes a number.
    unsafe { GetAsyncKeyState(vk.into()) < 0 }
}

/// The real one. It is told where notes go.
pub struct Windows<T>(pub T);

impl<T: Fn(&str) + Send + Sync> World for Windows<T> {
    fn send(&self, events: &[Event]) -> bool {
        const EXTENDED: u32 = 1;
        const UP: u32 = 2;
        const UNICODE: u32 = 4;
        const SCAN: u32 = 8;
        let up = |pressed: bool| if pressed { 0 } else { UP };
        let key = |vk: u16, scan: u16, flags: u32| INPUT {
            r#type: INPUT_KEYBOARD,
            Anonymous: INPUT_0 { ki: KEYBDINPUT { wVk: vk, wScan: scan, dwFlags: flags, time: 0, dwExtraInfo: 0 } },
        };
        let mouse = |flags: u32, data: i32| INPUT {
            r#type: INPUT_MOUSE,
            Anonymous: INPUT_0 { mi: MOUSEINPUT { dx: 0, dy: 0, mouseData: data as _, dwFlags: flags, time: 0, dwExtraInfo: 0 } },
        };
        let items: Vec<INPUT> = events
            .iter()
            .filter_map(|event| {
                Some(match *event {
                    Event::Key(code, pressed) => {
                        let (vk, scan, extended) = scan(code)?;
                        key(vk, scan, up(pressed) | if extended { EXTENDED } else { 0 } | if vk == 0 { SCAN } else { 0 })
                    }
                    Event::Sign(unit, pressed) => key(0, unit, UNICODE | up(pressed)),
                    Event::Button(button, pressed) => {
                        let (on, data) = match button {
                            Button::Left => (2, 0),
                            Button::Right => (8, 0),
                            Button::Middle => (32, 0),
                            Button::Back => (128, 1),
                            Button::Forward => (128, 2),
                        };
                        mouse(if pressed { on } else { on * 2 }, data)
                    }
                    Event::Wheel(away) => mouse(0x800, if away { 120 } else { -120 }),
                })
            })
            .collect();
        // SAFETY: Windows gets the number and the size of the items, which outlive the call.
        unsafe { SendInput(items.len() as u32, items.as_ptr(), size_of::<INPUT>() as i32) == items.len() as u32 }
    }

    fn is_down(&self, vk: u16) -> bool {
        is_down(vk)
    }

    fn open(&self, target: &str) -> Option<String> {
        let page = target.get(..4).is_some_and(|start| start.eq_ignore_ascii_case("http"));
        if !page && !Path::new(target).is_file() {
            return Some("Программа из макроса не найдена".into());
        }
        system::start(target).err().map(|error| error.to_string())
    }

    fn tell(&self, note: &str) {
        self.0(note);
    }
}

/// Windows let nothing through: the lock screen, or a window of the administrator.
struct Refused;

struct Run {
    item: Macro,
    /// A trial from the window: a moment to go to another one, then once
    trial: bool,
    halt: AtomicBool,
}

#[derive(Default)]
struct State {
    macros: Vec<Macro>,
    runs: Vec<Arc<Run>>,
    threads: Vec<JoinHandle<()>>,
}

struct Shared {
    world: Box<dyn World>,
    state: Mutex<State>,
    /// The program ends.
    closed: AtomicBool,
}

impl Shared {
    fn open(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }
}

/// One macro at work. Whatever happens, it leaves no key and no button down.
struct Hand {
    shared: Arc<Shared>,
    run: Arc<Run>,
    down: Vec<Event>,
    passes: u32,
}

impl Hand {
    fn halted(&self) -> bool {
        self.run.halt.load(Ordering::Relaxed)
    }

    fn over(&self) -> bool {
        let m = &self.run.item;
        let held = |code: u16| self.shared.world.is_down(FIRST_VK + code - TRIGGERS.start);
        self.halted() || !self.run.trial && m.repeat == Repeat::Hold && !m.code.is_some_and(held)
    }

    /// False: the macro has to end now.
    fn wait(&self, time: Duration, over: impl Fn(&Self) -> bool) -> bool {
        let end = Instant::now() + time;
        while let Some(left) = end.checked_duration_since(Instant::now()).filter(|left| !left.is_zero()) {
            if over(self) {
                return false;
            }
            sleep(left.min(REST));
        }
        !over(self)
    }

    fn send(&self, events: &[Event]) -> Result<(), Refused> {
        if self.shared.world.send(events) { Ok(()) } else { Err(Refused) }
    }

    /// Presses a key or a button, or lets it go.
    fn press(&mut self, what: Event, pressed: bool) -> Result<(), Refused> {
        let turned = |pressed: bool| match what {
            Event::Key(code, _) => Event::Key(code, pressed),
            Event::Button(button, _) => Event::Button(button, pressed),
            other => other,
        };
        self.send(&[turned(pressed)])?;
        if pressed {
            self.down.push(turned(true));
        } else if let Some(n) = self.down.iter().position(|d| *d == turned(true)) {
            self.down.remove(n);
        }
        Ok(())
    }

    fn work(&mut self) -> Result<(), Refused> {
        let run = self.run.clone();
        let m = &run.item;
        if run.trial && !self.wait(Duration::from_secs(3), Self::halted) {
            return Ok(());
        }
        loop {
            for (n, step) in m.steps.iter().enumerate() {
                if (self.passes > 0 || n > 0) && self.over() {
                    return Ok(());
                }
                self.step(step)?;
            }
            self.passes += 1;
            let enough = run.trial || m.repeat == Repeat::Once || m.repeat == Repeat::Times && self.passes >= m.count;
            if enough || !self.wait(Duration::from_millis(m.gap.max(10).into()), Self::over) {
                return Ok(());
            }
        }
    }

    fn step(&mut self, step: &Step) -> Result<(), Refused> {
        let key = |code: u8| Event::Key(code, true);
        match step {
            Step::Key(code, mods) => {
                let mods: Vec<u8> = MODS.enumerate().filter(|(bit, c)| *bit < 4 && mods >> bit & 1 != 0 && !self.down.contains(&key(*c))).map(|(_, c)| c).collect();
                for code in &mods {
                    self.press(key(*code), true)?;
                }
                self.press(key(*code), true)?;
                sleep(HOLD);
                self.press(key(*code), false)?;
                for code in mods.iter().rev() {
                    self.press(key(*code), false)?;
                }
                sleep(REST);
            }
            Step::Down(code) => {
                if !self.down.contains(&key(*code)) {
                    self.press(key(*code), true)?;
                }
            }
            Step::Up(code) => self.press(key(*code), false)?,
            Step::Pause(ms) => {
                self.wait(Duration::from_millis((*ms).into()), Self::over);
            }
            Step::Text(text) => self.write(text)?,
            Step::Mouse(button, act) => {
                let button = Event::Button(*button, true);
                if *act != Act::Up {
                    self.press(button, true)?;
                }
                if *act == Act::Click {
                    sleep(HOLD);
                }
                if *act != Act::Down {
                    self.press(button, false)?;
                }
                sleep(REST);
            }
            Step::Wheel(by) => {
                for _ in 0..by.unsigned_abs() {
                    if self.halted() {
                        break;
                    }
                    self.send(&[Event::Wheel(*by > 0)])?;
                    sleep(REST);
                }
            }
            Step::Run(target) => {
                if let Some(trouble) = self.shared.world.open(target) {
                    self.shared.world.tell(&trouble);
                }
            }
        }
        Ok(())
    }

    fn write(&mut self, text: &str) -> Result<(), Refused> {
        // With Ctrl or Alt held by hand the letters would be commands.
        let end = Instant::now() + Duration::from_secs(2);
        while [0x11, 0x12, 0x5B, 0x5C].into_iter().any(|vk| self.shared.world.is_down(vk)) && Instant::now() < end {
            if self.halted() {
                return Ok(());
            }
            sleep(REST);
        }
        for sign in text.chars() {
            if self.halted() || self.passes > 0 && self.over() {
                return Ok(());
            }
            match sign {
                '\n' | '\t' => {
                    let code = if sign == '\n' { 0x28 } else { 0x2B };
                    self.press(Event::Key(code, true), true)?;
                    self.press(Event::Key(code, true), false)?;
                }
                _ => {
                    let mut units = [0; 2];
                    let units = sign.encode_utf16(&mut units).iter();
                    let events: Vec<Event> = units.clone().map(|u| Event::Sign(*u, true)).chain(units.map(|u| Event::Sign(*u, false))).collect();
                    self.send(&events)?;
                }
            }
            sleep(Duration::from_millis(2));
        }
        Ok(())
    }

    /// Everything up. The lock screen lets nothing through, so that waits for its end.
    fn let_go(&mut self) {
        loop {
            for what in self.down.clone().into_iter().rev() {
                let _ = self.press(what, false); // try the others all the same
            }
            if self.down.is_empty() || self.shared.closed.load(Ordering::Relaxed) {
                return;
            }
            sleep(Duration::from_millis(200));
        }
    }
}

fn begin(shared: &Arc<Shared>, state: &mut State, item: Macro, trial: bool) {
    let run = Arc::new(Run { item, trial, halt: AtomicBool::new(false) });
    let mut hand = Hand { shared: shared.clone(), run: run.clone(), down: Vec::new(), passes: 0 };
    state.runs.push(run.clone());
    state.threads.retain(|thread| !thread.is_finished());
    state.threads.push(thread::spawn(move || {
        if hand.work().is_err() {
            hand.shared.world.tell("Windows не пропустила нажатия макроса");
        }
        hand.let_go();
        hand.shared.open().runs.retain(|other| !Arc::ptr_eq(other, &run));
    }));
}

fn fire(shared: &Arc<Shared>, code: u16) {
    let state = &mut *shared.open();
    let Some(item) = state.macros.iter().find(|m| m.code == Some(code)).cloned() else { return };
    if let Some(run) = state.runs.iter().find(|run| run.item.id == item.id) {
        if matches!(item.repeat, Repeat::Times | Repeat::Toggle) {
            run.halt.store(true, Ordering::Relaxed);
        }
        return;
    }
    begin(shared, state, item, false);
}

/// Knows which key plays what, and what is playing.
pub struct Player {
    shared: Arc<Shared>,
    /// No thread before there is a macro
    keys: Option<Hotkeys>,
    /// Does it listen to the keys at all?
    listens: bool,
}

impl Player {
    pub fn new(world: impl World + 'static, listens: bool) -> Self {
        let shared = Shared { world: Box::new(world), state: Mutex::default(), closed: AtomicBool::new(false) };
        Self { shared: Arc::new(shared), keys: None, listens }
    }

    /// The macros of the program as they are now. One that was changed or removed stops.
    pub fn bind(&mut self, macros: &[Macro]) {
        let plays = |m: &&Macro| m.code.is_some_and(|code| TRIGGERS.contains(&code)) && !m.steps.is_empty();
        let mine: Vec<Macro> = macros.iter().filter(plays).cloned().collect();
        let codes: u32 = mine.iter().filter_map(|m| m.code).map(|code| 1 << (code - TRIGGERS.start)).sum();
        {
            let state = &mut *self.shared.open();
            for run in &state.runs {
                if !run.trial && !mine.contains(&run.item) {
                    run.halt.store(true, Ordering::Relaxed);
                }
            }
            state.macros = mine;
        }
        if self.listens && codes != 0 && self.keys.is_none() {
            self.keys = Hotkeys::new(self.shared.clone());
        }
        if let Some(keys) = &self.keys {
            keys.want(codes);
        }
    }

    /// Some of them wait for their keys.
    pub fn bound(&self) -> bool {
        !self.shared.open().macros.is_empty()
    }

    pub fn plays(&self, id: i64) -> bool {
        self.shared.open().runs.iter().any(|run| run.item.id == id)
    }

    pub fn busy(&self) -> bool {
        !self.shared.open().runs.is_empty()
    }

    /// A trial from the window: once, after a moment to go to another one
    pub fn play(&self, item: &Macro) {
        if !self.plays(item.id) {
            begin(&self.shared, &mut self.shared.open(), item.clone(), true);
        }
    }

    pub fn stop_all(&self) {
        self.shared.open().runs.iter().for_each(|run| run.halt.store(true, Ordering::Relaxed));
    }

    /// Before the program ends: its threads would end with the keys still down.
    pub fn close(&mut self) {
        self.listens = false;
        self.shared.closed.store(true, Ordering::Relaxed);
        self.keys = None;
        self.stop_all();
        let threads = std::mem::take(&mut self.shared.open().threads);
        let end = Instant::now() + Duration::from_secs(1);
        while threads.iter().any(|thread| !thread.is_finished()) && Instant::now() < end {
            sleep(REST);
        }
    }
}

const WAKE: u32 = WM_APP + 1;

/// Registers the keys with Windows and waits for them, away from the window's thread: a macro
/// starts at once, also while the window is busy.
struct Hotkeys {
    thread: Option<JoinHandle<()>>,
    ident: u32,
    wanted: Arc<AtomicU32>,
}

impl Hotkeys {
    fn new(shared: Arc<Shared>) -> Option<Self> {
        let wanted = Arc::new(AtomicU32::new(0));
        let (ready, started) = channel();
        let wish = wanted.clone();
        let thread = thread::spawn(move || {
            let mut message = MSG::default();
            let mut active = 0;
            // SAFETY: the message belongs to this thread, and so do the hotkeys below.
            unsafe { PeekMessageW(&mut message, null_mut(), 0x400, 0x400, PM_NOREMOVE) }; // makes the queue
            let _ = ready.send(unsafe { GetCurrentThreadId() });
            while unsafe { GetMessageW(&mut message, null_mut(), 0, 0) } > 0 {
                match message.message {
                    WM_HOTKEY => fire(&shared, TRIGGERS.start + (message.wParam / 8) as u16),
                    WAKE => sync(&shared, &mut active, wish.load(Ordering::SeqCst)),
                    _ => {}
                }
            }
            sync(&shared, &mut active, 0);
        });
        let ident = started.recv_timeout(Duration::from_secs(2)).ok()?;
        Some(Self { thread: Some(thread), ident, wanted })
    }

    /// codes: a bit for each of the twelve keys
    fn want(&self, codes: u32) {
        self.wanted.store(codes, Ordering::SeqCst);
        // SAFETY: only numbers. A thread that has ended does not get the message.
        unsafe { PostThreadMessageW(self.ident, WAKE, 0, 0) };
    }
}

impl Drop for Hotkeys {
    fn drop(&mut self) {
        // SAFETY: only numbers.
        unsafe { PostThreadMessageW(self.ident, WM_QUIT, 0, 0) };
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

// SAFETY of the calls in it: only numbers, and the thread is the one that waits for the keys.
fn sync(shared: &Shared, active: &mut u32, wanted: u32) {
    for n in 0..12 {
        let idents = n * 8..n * 8 + 8;
        let forget = || idents.clone().for_each(|ident| { unsafe { UnregisterHotKey(null_mut(), ident) }; });
        let bit = 1 << n;
        if *active & bit != 0 && wanted & bit == 0 {
            forget();
            *active &= !bit;
        }
        if *active & bit == 0 && wanted & bit != 0 {
            // With Ctrl, Shift or Alt held as well, as in a game. Bit 14: no repeats.
            let vk = u32::from(FIRST_VK) + n as u32;
            let done = idents.clone().map(|ident| unsafe { RegisterHotKey(null_mut(), ident, 0x4000 | (ident % 8) as u32, vk) != 0 });
            if done.collect::<Vec<_>>()[0] {
                *active |= bit;
            } else {
                forget();
                shared.world.tell("Клавишу макроса уже использует другая программа");
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::macros::usable;

    /// Remembers what it was told to press.
    #[derive(Default)]
    struct Fake {
        sent: Mutex<Vec<Event>>,
        notes: Mutex<Vec<String>>,
        held: AtomicBool,
        /// The number of the event Windows refuses
        refuse: Option<usize>,
    }

    impl World for Arc<Fake> {
        fn send(&self, events: &[Event]) -> bool {
            let mut sent = self.sent.lock().unwrap();
            sent.extend(events);
            self.refuse != Some(sent.len())
        }
        fn is_down(&self, vk: u16) -> bool {
            vk == FIRST_VK && self.held.load(Ordering::Relaxed)
        }
        fn open(&self, target: &str) -> Option<String> {
            Some(target.into())
        }
        fn tell(&self, note: &str) {
            self.notes.lock().unwrap().push(note.into());
        }
    }

    fn player(fake: Fake, item: Macro) -> (Player, Arc<Fake>) {
        let fake = Arc::new(fake);
        let mut player = Player::new(fake.clone(), false);
        player.bind(&[Macro { code: Some(0x68), ..item }]);
        assert!(player.bound());
        (player, fake)
    }

    fn rest(player: &Player) {
        let end = Instant::now() + Duration::from_secs(5);
        while player.busy() {
            assert!(Instant::now() < end, "it does not end");
            sleep(REST);
        }
    }

    fn made(steps: Vec<Step>) -> Macro {
        Macro { steps, ..Macro::new(1, "a".into()) }
    }

    #[test]
    fn nothing_stays_down() {
        let steps = vec![Step::Down(0xE1), Step::Key(4, 3), Step::Mouse(Button::Left, Act::Down), Step::Text("я😀".into()), Step::Run("x".into())];
        let (player, fake) = player(Fake::default(), made(steps));
        fire(&player.shared, 0x68);
        rest(&player);
        let sent = fake.sent.lock().unwrap();
        let key = Event::Key;
        assert_eq!(sent[..6], [key(0xE1, true), key(0xE0, true), key(4, true), key(4, false), key(0xE0, false), Event::Button(Button::Left, true)]);
        assert_eq!(sent.iter().filter(|e| matches!(e, Event::Sign(..))).count(), 6);
        assert_eq!(sent[12..], [Event::Button(Button::Left, false), key(0xE1, false)]);
        assert_eq!(*fake.notes.lock().unwrap(), ["x"]);
    }

    #[test]
    fn the_second_press_stops_a_repeat() {
        let (mut player, fake) = player(Fake::default(), Macro { repeat: Repeat::Toggle, gap: 10, ..made(vec![Step::Key(4, 0), Step::Pause(20)]) });
        fire(&player.shared, 0x68);
        sleep(Duration::from_millis(250));
        assert!(player.busy() && fake.sent.lock().unwrap().len() > 4);
        fire(&player.shared, 0x68);
        rest(&player);
        fire(&player.shared, 0x68);
        assert!(player.plays(1));
        player.bind(&[]); // the macro was removed
        rest(&player);
        assert_eq!(fake.sent.lock().unwrap().len() % 2, 0);
        fire(&player.shared, 0x68);
        assert!(!player.busy());
        player.close();
    }

    #[test]
    fn it_plays_as_often_as_wished() {
        let (counted, fake) = player(Fake::default(), Macro { repeat: Repeat::Times, count: 3, gap: 10, ..made(vec![Step::Wheel(-2)]) });
        fire(&counted.shared, 0x68);
        rest(&counted);
        assert_eq!(*fake.sent.lock().unwrap(), [Event::Wheel(false); 6]);
        let (held, fake) = player(Fake { held: true.into(), ..Fake::default() }, Macro { repeat: Repeat::Hold, gap: 10, ..made(vec![Step::Wheel(1)]) });
        fire(&held.shared, 0x68);
        sleep(Duration::from_millis(200));
        assert!(held.busy());
        fake.held.store(false, Ordering::Relaxed);
        rest(&held);
    }

    #[test]
    fn a_refusal_is_told() {
        let (player, fake) = player(Fake { refuse: Some(3), ..Fake::default() }, made(vec![Step::Down(4), Step::Down(5), Step::Down(6)]));
        fire(&player.shared, 0x68);
        rest(&player);
        assert_eq!(fake.sent.lock().unwrap()[3..], [Event::Key(5, false), Event::Key(4, false)]);
        assert_eq!(fake.notes.lock().unwrap().len(), 1);
    }

    #[test]
    fn every_key_of_a_macro_can_be_sent() {
        assert!((0..=255).filter(|code| usable(*code)).all(|code| scan(code as u8).is_some()));
        assert_eq!([scan(0x04), scan(0x31), scan(0x38), scan(0x45)], [0x1e, 0x2b, 0x35, 0x58].map(|place| Some((0, place, false))));
        assert_eq!([scan(0x52), scan(0x63), scan(0x73)], [Some((0, 0x48, true)), Some((0, 0x53, false)), Some((0, 0x76, false))]);
    }

    /// Needs a desktop. F13 goes to Windows and comes back as a hotkey, so nobody else sees it.
    #[test]
    #[ignore = "presses F13 on this computer"]
    fn windows_brings_the_key() {
        let fake = Arc::new(Fake::default());
        let mut player = Player::new(fake.clone(), true);
        player.bind(&[Macro { code: Some(0x68), ..made(vec![Step::Wheel(1)]) }]);
        sleep(Duration::from_millis(200));
        assert!(fake.notes.lock().unwrap().is_empty(), "another program has the key");
        let real = Windows(|_: &str| {});
        assert!(real.send(&[Event::Key(0x68, true)]) && real.send(&[Event::Key(0x68, false)]));
        sleep(Duration::from_millis(200));
        rest(&player);
        assert_eq!(*fake.sent.lock().unwrap(), [Event::Wheel(true)]);
        player.close();
    }
}
