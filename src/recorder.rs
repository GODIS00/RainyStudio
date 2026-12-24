//! Records keys for a macro. Windows does not see them meanwhile, so Win or Alt+Tab end up in
//! the macro instead of switching away from the window.
use std::cell::RefCell;
use std::ptr::{null, null_mut};
use std::time::Instant;

use windows_sys::Win32::Foundation::{LPARAM, LRESULT, WPARAM};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::WindowsAndMessaging::{CallNextHookEx, HHOOK, KBDLLHOOKSTRUCT, SetWindowsHookExW, UnhookWindowsHookEx, WH_KEYBOARD_LL};

use crate::macros::{MODS, PAUSE, Step, TRIGGERS, combine, usable};
use crate::player::{is_down, scan};

/// ms. A key held for less is just a press,
const SHORT: u32 = 200;
/// and nobody waits this long inside Ctrl+C.
const STICKY: u32 = 500;
/// A pause worth a step
const LEAST: u32 = 20;
const LIMIT: usize = 300;

/// Keys by the virtual key, for those without a scan code
const BY_VK: [(u16, u8); 7] = [(0xAD, 0xA8), (0xAF, 0xA9), (0xAE, 0xAA), (0xB0, 0xAB), (0xB1, 0xAC), (0xB2, 0xAD), (0xB3, 0xAE)];

/// The code of a key by its place, whatever the layout says it types
fn code_of(vk: u16, place: u16, extended: bool) -> Option<u8> {
    match vk {
        0x13 => return Some(0x48), // these share their scan code with others
        0x90 => return Some(0x53),
        0x2C => return Some(0x46),
        0xFF | 0xE7 => return None, // no key at all
        _ if place == 0x22A => return None, // the Shift the numeric keypad makes up
        _ => {}
    }
    let same = |code: &u8| *code != 0x32 && scan(*code) == Some((0, place, extended));
    let code = (4..=0xE7).find(same).or_else(|| BY_VK.iter().find(|(key, _)| *key == vk).map(|(_, code)| *code));
    code.filter(|code| usable((*code).into()))
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Pauses {
    Kept,
    None,
    Same(u32),
}

/// (ms, code, pressed)
pub type Press = (u32, u8, bool);

/// Steps from what was pressed
pub fn tidy(events: &[Press], pauses: Pauses) -> Vec<Step> {
    let mut items: Vec<(u32, Step)> = Vec::new();
    let mut open: Vec<(u8, usize)> = Vec::new(); // the last press of a key: where it is in the items
    for &(at, code, pressed) in events {
        if pressed {
            open.retain(|(c, _)| *c != code);
            open.push((code, items.len()));
            items.push((at, Step::Down(code)));
        } else if let Some(n) = open.iter().position(|(c, _)| *c == code) {
            let (_, start) = open.remove(n);
            if !MODS.contains(&code) && at.wrapping_sub(items[start].0) < SHORT {
                items[start].1 = Step::Key(code, 0);
            } else {
                items.push((at, Step::Up(code)));
            }
        }
    }
    open.sort_by_key(|(_, n)| std::cmp::Reverse(*n));
    for (code, n) in open {
        // the recording ended before it came up
        if MODS.contains(&code) {
            items.remove(n);
        } else {
            items[n].1 = Step::Key(code, 0);
        }
    }
    let mut steps: Vec<Step> = Vec::new();
    for (n, (at, step)) in items.iter().enumerate() {
        if let Some((before, last)) = n.checked_sub(1).map(|n| &items[n]) {
            let gap = at.wrapping_sub(*before);
            let inside = matches!(last, Step::Down(c) if MODS.contains(c)) || matches!(step, Step::Up(c) if MODS.contains(c));
            match pauses {
                Pauses::Kept if gap >= if inside { STICKY } else { LEAST } => {
                    // to tens, and the half to the even one
                    let tens = gap / 10 + u32::from(gap % 10 > 5 || gap % 10 == 5 && gap / 10 % 2 == 1);
                    steps.push(Step::Pause((tens * 10).clamp(10, PAUSE)));
                }
                Pauses::Same(ms) if !inside => steps.push(Step::Pause(ms)),
                _ => {}
            }
        }
        match step {
            Step::Up(code) if steps.last() == Some(&Step::Down(*code)) => {
                steps.pop();
                steps.push(Step::Key(*code, 0));
            }
            _ => steps.push(step.clone()),
        }
    }
    combine(steps)
}

#[derive(Default)]
struct Tape {
    events: Vec<Press>,
    /// Keys that are down: how Windows calls them, and their code
    down: Vec<((u16, u16, bool), Option<u8>)>,
    /// Keys that were down when the recording began
    before: Vec<u16>,
    active: bool,
    last: Option<Instant>,
}

impl Tape {
    /// One event. True: it was ours, Windows does not get it.
    fn feed(&mut self, ident: (u16, u16, bool), pressed: bool, at: u32) -> bool {
        if !self.active {
            return false;
        }
        if self.before.contains(&ident.0) {
            if !pressed {
                self.before.retain(|vk| *vk != ident.0);
            }
            return false; // held since then, it still repeats itself
        }
        let known = self.down.iter().position(|(i, _)| *i == ident);
        if !pressed && known.is_none() {
            return false; // it went down before the recording: let Windows see the end of it
        }
        self.last = Some(Instant::now());
        let code = match known {
            Some(_) if pressed => return true, // repeats itself
            Some(n) => self.down.remove(n).1,
            None => {
                let code = code_of(ident.0, ident.1, ident.2);
                self.down.push((ident, code));
                code
            }
        };
        if let Some(code) = code.filter(|code| !TRIGGERS.contains(&(*code).into()) && self.events.len() < LIMIT) {
            self.events.push((at, code, pressed));
        }
        true
    }
}

thread_local! {
    // Windows calls the hook on the thread that has set it.
    static TAPE: RefCell<Tape> = RefCell::default();
}

unsafe extern "system" fn called(code: i32, message: WPARAM, data: LPARAM) -> LRESULT {
    if code >= 0 {
        // SAFETY: Windows passes a pointer to such a structure for this kind of hook.
        let event = unsafe { &*(data as *const KBDLLHOOKSTRUCT) };
        let ident = (event.vkCode as u16, event.scanCode as u16, event.flags & 1 != 0);
        let ours = TAPE.with(|tape| tape.try_borrow_mut().is_ok_and(|mut tape| tape.feed(ident, event.flags & 0x80 == 0, event.time)));
        if ours {
            return 1;
        }
    }
    // SAFETY: what came from Windows goes on as it is.
    unsafe { CallNextHookEx(null_mut(), code, message, data) }
}

/// The hook is there only while it records.
pub struct Recorder(HHOOK);

impl Recorder {
    pub fn start() -> Option<Self> {
        TAPE.set(Tape { active: true, last: Some(Instant::now()), ..Tape::default() });
        // SAFETY: the function lives as long as the program.
        let hook = unsafe { SetWindowsHookExW(WH_KEYBOARD_LL, Some(called), GetModuleHandleW(null()), 0) };
        TAPE.with_borrow_mut(|tape| tape.before = (8..256).filter(|vk| is_down(*vk)).collect());
        (!hook.is_null()).then_some(Self(hook))
    }

    pub fn events(&self) -> Vec<Press> {
        TAPE.with_borrow(|tape| tape.events.clone())
    }

    pub fn full(&self) -> bool {
        TAPE.with_borrow(|tape| tape.events.len() >= LIMIT)
    }

    /// Something was pressed, and nothing is down any more.
    pub fn still(&self) -> bool {
        TAPE.with_borrow(|tape| !tape.events.is_empty() && tape.down.is_empty())
    }

    /// How long nothing has come
    pub fn quiet(&self) -> f32 {
        TAPE.with_borrow(|tape| tape.last.map_or(0.0, |at| at.elapsed().as_secs_f32()))
    }
}

impl Drop for Recorder {
    fn drop(&mut self) {
        // SAFETY: the hook was set by `start` and is removed once.
        unsafe { UnhookWindowsHookEx(self.0) };
        TAPE.with_borrow_mut(|tape| tape.active = false);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::macros::tests::{fixture, steps};

    #[test]
    fn steps_are_those_of_the_python_version() {
        for case in fixture("tapes") {
            let events = case["events"].as_array().unwrap().iter();
            let number = |v: &serde_json::Value| v.as_u64().unwrap() as u32;
            let events: Vec<Press> = events.map(|e| (number(&e[0]), number(&e[1]) as u8, e[2].as_bool().unwrap())).collect();
            let pauses = match case["pauses"].as_u64() {
                None => Pauses::Kept,
                Some(0) => Pauses::None,
                Some(ms) => Pauses::Same(ms as u32),
            };
            assert_eq!(tidy(&events, pauses), steps(&case["steps"]), "{case}");
        }
    }

    #[test]
    fn a_tape_takes_what_belongs_to_it() {
        let mut tape = Tape { active: true, before: vec![0x10], ..Tape::default() };
        let c = (0x43, 0x2E, false);
        assert!(!tape.feed((0x10, 0x2A, false), false, 0)); // held since before
        assert!(!tape.feed(c, false, 1)); // went down before the recording
        assert!(tape.feed((0xA2, 0x1D, false), true, 5));
        assert!(tape.feed(c, true, 10) && tape.feed(c, true, 40) && tape.feed(c, false, 60));
        assert!(tape.feed((0x7C, 0x64, false), true, 70)); // F13 starts macros
        assert!(tape.feed((0xAF, 0, true), true, 80)); // louder
        assert_eq!(tape.events, [(5, 0xE0, true), (10, 6, true), (60, 6, false), (80, 0xA9, true)]);
    }

    /// The key Pause does nothing by itself, and the hook keeps it from the other programs.
    #[test]
    #[ignore = "presses Pause on this computer"]
    fn the_hook_hears_a_key() {
        use crate::player::{Event, Windows, World};
        use windows_sys::Win32::UI::WindowsAndMessaging::{MSG, PM_REMOVE, PeekMessageW};
        let recorder = Recorder::start().unwrap();
        let sender = std::thread::spawn(|| {
            for pressed in [true, false] {
                std::thread::sleep(std::time::Duration::from_millis(80));
                assert!(Windows(|_: &str| {}).send(&[Event::Key(0x48, pressed)]));
            }
        });
        let begun = Instant::now();
        while begun.elapsed().as_millis() < 500 {
            let mut message = MSG::default();
            // SAFETY: the message belongs to this function.
            unsafe { PeekMessageW(&mut message, null_mut(), 0, 0, PM_REMOVE) };
            std::thread::sleep(std::time::Duration::from_millis(5));
        }
        sender.join().unwrap();
        assert!(recorder.still());
        assert_eq!(tidy(&recorder.events(), Pauses::Kept), [Step::Key(0x48, 0)]);
    }
}
