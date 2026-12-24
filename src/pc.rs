//! What effects take from the PC: pressed keys, the sound and the load.
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};
use std::time::{Duration, Instant};

use windows_sys::Win32::Foundation::FILETIME;
use windows_sys::Win32::System::SystemInformation::{GlobalMemoryStatusEx, MEMORYSTATUSEX};
use windows_sys::Win32::System::Threading::GetSystemTimes;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::GetAsyncKeyState;

use crate::fx::{KEYS, LEVELS};
use crate::sound;

/// Key presses for the drawn keyboard. Asked only while it is on the screen; nothing but the
/// place of the key is kept, and only as long as it is down.
pub struct Presses {
    keys: Vec<(i32, u8, bool)>,
    primed: bool,
}

impl Presses {
    pub fn new() -> Self {
        let mut keys = Vec::new();
        for (i, key) in KEYS.iter().enumerate() {
            let second = i > 60; // the right one of two
            let codes: &[i32] = match key.label {
                "Esc" => &[0x1B],
                "Del" => &[0x2E],
                "Home" => &[0x24],
                "`" => &[0xC0],
                "-" => &[0xBD],
                "=" => &[0xBB],
                "Backspace" => &[0x08],
                "End" => &[0x23],
                "Tab" => &[0x09],
                "[" => &[0xDB],
                "]" => &[0xDD],
                "\\" => &[0xDC],
                "PgUp" => &[0x21],
                "Caps" => &[0x14],
                ";" => &[0xBA],
                "'" => &[0xDE],
                "Enter" => &[0x0D],
                "PgDn" => &[0x22],
                "," => &[0xBC],
                "." => &[0xBE],
                "/" => &[0xBF],
                "↑" => &[0x26],
                "←" => &[0x25],
                "↓" => &[0x28],
                "→" => &[0x27],
                "Win" => &[0x5B, 0x5C],
                "Alt" => &[0xA4, 0xA5],
                "Space" => &[0x20],
                "Shift" => if second { &[0xA1] } else { &[0xA0] },
                "Ctrl" => if i > 75 { &[0xA3] } else { &[0xA2] },
                "Fn" => &[], // Windows never hears of it
                label => {
                    let bytes = label.as_bytes();
                    let code = if bytes.len() > 1 { 0x6F + label[1..].parse().unwrap_or(0) } else { bytes[0].into() };
                    keys.push((code, i as u8, false));
                    continue;
                }
            };
            keys.extend(codes.iter().map(|code| (*code, i as u8, false)));
        }
        Self { keys, primed: false }
    }

    pub fn rest(&mut self) {
        self.primed = false;
    }

    /// How many keys Windows can tell apart
    pub fn count(&self) -> usize {
        self.keys.iter().map(|(_, key, _)| *key).collect::<std::collections::HashSet<_>>().len()
    }

    /// The keys that are down, as `take` saw them last
    pub fn held(&self) -> impl Iterator<Item = u8> {
        self.keys.iter().filter(|(_, _, down)| *down).map(|(_, key, _)| *key)
    }

    pub fn take(&mut self) -> Vec<u8> {
        let mut pressed = Vec::new();
        for (code, key, down) in &mut self.keys {
            // SAFETY: takes a number, returns a number.
            let state = unsafe { GetAsyncKeyState(*code) };
            let now = state < 0;
            if now && !*down || !now && !*down && state & 1 != 0 {
                pressed.push(*key); // the second case is a tap shorter than one frame
            }
            *down = now;
        }
        if !std::mem::replace(&mut self.primed, true) {
            pressed.clear(); // whatever was typed before
        }
        pressed
    }
}

#[derive(Default)]
struct Load {
    at: Option<Instant>,
    times: (u64, u64),
    cpu: u8,
    memory: u8,
}

impl Load {
    fn refresh(&mut self) {
        if self.at.is_some_and(|at| at.elapsed() < Duration::from_millis(500)) {
            return;
        }
        self.at = Some(Instant::now());
        let [mut idle, mut kernel, mut user] = [FILETIME::default(); 3];
        let mut memory = MEMORYSTATUSEX { dwLength: size_of::<MEMORYSTATUSEX>() as u32, ..Default::default() };
        // SAFETY: every pointer leads to a local of the right type, dwLength is set.
        let fine = unsafe {
            GetSystemTimes(&mut idle, &mut kernel, &mut user) != 0 && GlobalMemoryStatusEx(&mut memory) != 0
        };
        if !fine {
            return;
        }
        let ticks = |t: FILETIME| u64::from(t.dwHighDateTime) << 32 | u64::from(t.dwLowDateTime);
        let now = (ticks(idle), ticks(kernel) + ticks(user)); // the kernel's time includes the idle one
        let (idle, all) = (now.0.wrapping_sub(self.times.0), now.1.wrapping_sub(self.times.1));
        if self.times.1 != 0 && all != 0 {
            self.cpu = (255.0 * (1.0 - idle as f64 / all as f64).clamp(0.0, 1.0)) as u8;
        }
        self.times = now;
        self.memory = (memory.dwMemoryLoad.min(100) * 255 / 100) as u8;
    }
}

/// Shared by the window and the thread of the keyboard.
#[derive(Clone, Default)]
pub struct Senses(Arc<Inner>);

#[derive(Default)]
struct Inner {
    /// The sound is wanted; a thread takes it
    ear: Mutex<(bool, bool)>,
    heard: Mutex<Option<(Instant, [u8; sound::OUT])>>,
    load: Mutex<Load>,
    /// Why there is no sound
    trouble: Mutex<String>,
}

fn open<T>(lock: &Mutex<T>) -> MutexGuard<'_, T> {
    lock.lock().unwrap_or_else(PoisonError::into_inner)
}

impl Senses {
    /// The sound is only taken while an effect needs it. It is never kept.
    pub fn listen(&self, wanted: bool) {
        let mut ear = open(&self.0.ear);
        ear.0 = wanted;
        if wanted && !ear.1 {
            ear.1 = true;
            let senses = self.clone();
            std::thread::spawn(move || sound::run(&senses));
        }
    }

    pub fn listening(&self) -> bool {
        open(&self.0.ear).0
    }

    /// The thread asks whether to go on. After a no it has to end.
    pub fn stay(&self) -> bool {
        let mut ear = open(&self.0.ear);
        ear.1 = ear.0;
        ear.1
    }

    pub fn hear(&self, levels: [u8; sound::OUT]) {
        *open(&self.0.heard) = Some((Instant::now(), levels));
        open(&self.0.trouble).clear();
    }

    pub fn fail(&self, why: String) {
        *open(&self.0.trouble) = why;
    }

    /// Why an effect that needs the sound gets none. Empty: all is well, or nobody listens.
    pub fn trouble(&self) -> String {
        if self.listening() { open(&self.0.trouble).clone() } else { String::new() }
    }

    #[cfg(test)]
    pub fn heard(&self) -> bool {
        open(&self.0.heard).is_some_and(|(at, _)| at.elapsed() < Duration::from_millis(250))
    }

    pub fn levels(&self) -> [u8; LEVELS] {
        let mut out = [0; LEVELS];
        if let Some((at, heard)) = *open(&self.0.heard)
            && at.elapsed() < Duration::from_millis(250)
        {
            out[..sound::OUT].copy_from_slice(&heard);
        }
        let mut load = open(&self.0.load);
        load.refresh();
        out[LEVELS - 2] = load.cpu;
        out[LEVELS - 1] = load.memory;
        out
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_key_but_fn_has_a_code() {
        let presses = Presses::new();
        let mut codes: Vec<i32> = presses.keys.iter().map(|k| k.0).collect();
        codes.sort_unstable();
        let count = codes.len();
        codes.dedup();
        assert_eq!((codes.len(), count), (82, 82)); // 80 keys, two of them with a second code
        let code = |label| presses.keys.iter().find(|k| KEYS[k.1 as usize].label == label).unwrap().0;
        assert_eq!((code("A"), code("7"), code("F12")), (0x41, 0x37, 0x7B));
    }
}
