//! Talks to the keyboard on a thread of its own. Protocol: src/protocol.py of the Python version.
//!
//! An effect is played by the keyboard itself (op 62, firmware V8 and newer) and lives in its
//! RAM. The flash gets what the user asks to keep: mixes, keys, the settings of the light.
use std::collections::VecDeque;
use std::ffi::CString;
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use hidapi::{HidApi, HidDevice};
use crate::effects::MATRIX;
use crate::firmware::{self, Crc, Target, Trouble};
use crate::fx::{Frame, LEVELS};
use crate::keys::{Deed, FN, LOCKED, Layers, Request};
use crate::macros::{self, Plan};
use crate::mix::LONGEST;
use windows_sys::Win32::Foundation::CloseHandle;
use windows_sys::Win32::System::Threading::OpenMutexW;

const VENDOR: u16 = 0x320F;
const MODELS: [(u16, &str, &str, Duration); 2] = [
    (0x5055, "Rainy 75", "USB", Duration::from_millis(350)),
    (0x5088, "Wireless Gaming Keyboard", "2,4 ГГц", Duration::from_millis(1200)),
];
const PREFIX: [u8; 9] = *b"\x08\x03\x01\0\0R751";
const COMMIT: u8 = 14;
const DISABLE: u8 = 15;
const VERSION: u8 = 29;
const BATTERY: u8 = 30;
const STATUS: u8 = 31;
const BLOCK: u8 = 32;
const MIX_COMMIT: u8 = 60;
const MIX_OFF: u8 = 61;
const SLOT: u8 = 64;
const CHOOSE: u8 = 65;
const SLOT_READ: u8 = 66;
const IDLE: u8 = 67;
/// Mixes the keyboard can keep, and "none of them"
pub const SLOTS: u8 = 5;
pub const NOBODY: u8 = 255;
/// Erasing a sector of the flash holds the answer back.
const ERASE_WAIT: Duration = Duration::from_millis(1500);
const MIRROR: std::ops::RangeInclusive<u8> = 16..=28;
const PLAY: u8 = 62;
const FEED: u8 = 63;
/// Seconds the effect goes on without a word from the program, and how often it hears one.
const HOLD: u8 = 8;
const TOUCH: Duration = Duration::from_secs(2);
const FIRST: Duration = Duration::from_millis(200);
/// Levels grow old at once: one short try each, and so many may get lost in a row.
const FEED_WAIT: Duration = Duration::from_millis(120);
const LOST: u8 = 6;
const VIA_WAIT: Duration = Duration::from_millis(if cfg!(test) { 20 } else { 1200 });

/// The keys 1 to 5, and the first code of "play this mix"
const DIGIT: usize = 16;
const MIX_KEY: u16 = 0x7E40;

type Packet = [u8; 32];

#[derive(Debug, PartialEq)]
pub enum Fault {
    /// No answer, or the cable is gone
    Lost,
    /// The keyboard has forgotten the blocks, or shows something else
    Rejected,
    /// An answer of the factory firmware
    Stock,
    /// The flash of the keyboard did not take it.
    Unwritten,
}

/// An effect of the keyboard itself (VIA lighting values 2, 1, 3 and 4)
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Light {
    /// 0: off
    pub mode: u8,
    /// 0..9
    pub level: u8,
    /// 0..4
    pub speed: u8,
    pub hue: u8,
    pub saturation: u8,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Battery {
    /// Percent
    pub level: u8,
    /// The cable feeds it.
    pub powered: bool,
    pub full: bool,
}

/// What the LEDs show at this moment
#[derive(Clone, Debug, PartialEq)]
pub struct Mirror {
    pub frame: Frame,
    pub level: u8,
    pub mode: u8,
}

/// A place for a mix in the memory of the keyboard
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Slot {
    pub filled: bool,
    pub chosen: bool,
    /// None also when it is damaged
    pub blob: Option<Vec<u8>>,
    /// How long it is, and its checksum
    mark: (u16, u32),
}

pub trait Port {
    fn write(&mut self, packet: &Packet) -> Result<(), Fault>;
    fn read(&mut self, wait: Duration) -> Result<Option<Packet>, Fault>;
}

impl Port for HidDevice {
    fn write(&mut self, packet: &Packet) -> Result<(), Fault> {
        let mut data = [0; 33]; // the first byte is the number of the report
        data[1..].copy_from_slice(packet);
        match HidDevice::write(self, &data) {
            Ok(33) => Ok(()),
            _ => Err(Fault::Lost),
        }
    }

    fn read(&mut self, wait: Duration) -> Result<Option<Packet>, Fault> {
        let mut data = [0; 32];
        match self.read_timeout(&mut data, wait.as_millis().max(1) as i32) {
            Ok(32) => Ok(Some(data)),
            Ok(_) => Ok(None),
            Err(_) => Err(Fault::Lost),
        }
    }
}

fn request(op: u8, token: [u8; 2], body: &[u8]) -> Packet {
    let mut packet = [0; 32];
    packet[..9].copy_from_slice(&PREFIX);
    packet[9] = op;
    packet[10..12].copy_from_slice(&token);
    packet[12..12 + body.len()].copy_from_slice(body);
    packet
}

pub struct Keyboard<P> {
    port: P,
    timeout: Duration,
    token: u16,
    /// The effect the keyboard has: its session, bytes and brightness
    stage: Option<([u8; 2], Vec<u8>, u8)>,
    told: Instant,
    lost: u8,
}

impl<P: Port> Keyboard<P> {
    pub fn new(port: P, timeout: Duration) -> Self {
        let seed = SystemTime::now().duration_since(UNIX_EPOCH).map_or(1, |t| t.subsec_nanos());
        Self { port, timeout, token: seed as u16, stage: None, told: Instant::now(), lost: 0 }
    }

    fn token(&mut self) -> [u8; 2] {
        self.token = self.token.wrapping_add(0x9E37);
        self.token.to_le_bytes()
    }

    /// Sends a packet until its answer comes. `same`: the part of the answer that repeats the
    /// packet. Answers to earlier packets are skipped.
    fn talk(&mut self, packet: &Packet, same: usize) -> Result<Packet, Fault> {
        self.wait(packet, same, [FIRST.min(self.timeout), self.timeout, self.timeout, self.timeout])
    }

    fn wait(&mut self, packet: &Packet, same: usize, waits: [Duration; 4]) -> Result<Packet, Fault> {
        for wait in waits {
            if let Some(reply) = self.attempt(packet, same, wait)? {
                return Ok(reply);
            }
        }
        Err(Fault::Lost)
    }

    fn attempt(&mut self, packet: &Packet, same: usize, wait: Duration) -> Result<Option<Packet>, Fault> {
        self.port.write(packet)?;
        let end = Instant::now() + wait;
        loop {
            let left = end.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return Ok(None);
            }
            let Some(reply) = self.port.read(left)? else { return Ok(None) };
            if reply[..3] != packet[..3] || reply[5..same] != packet[5..same] {
                continue;
            }
            return match (reply[3], reply[4]) {
                (0xA7, 0x10 | 0x11) => Ok(Some(reply)),
                (0xA7, 0xED) => Err(Fault::Unwritten),
                (0xA7, _) => Err(Fault::Rejected),
                _ => Err(Fault::Stock),
            };
        }
    }

    fn tell(&mut self, op: u8, token: [u8; 2], body: &[u8]) -> Result<(), Fault> {
        self.talk(&request(op, token, body), 32).map(|_| ())
    }

    fn ask(&mut self, op: u8) -> Result<Packet, Fault> {
        self.ask_about(op, &[])
    }

    fn ask_about(&mut self, op: u8, body: &[u8]) -> Result<Packet, Fault> {
        let token = self.token();
        self.talk(&request(op, token, body), 12)
    }

    /// The version of our extension. 0: older than V3.
    pub fn version(&mut self) -> Result<u8, Fault> {
        match self.ask(VERSION) {
            Ok(reply) => Ok(reply[12]),
            Err(Fault::Rejected) => Ok(0),
            Err(fault) => Err(fault),
        }
    }

    pub fn battery(&mut self) -> Result<Option<Battery>, Fault> {
        let reply = self.ask(BATTERY)?;
        // Without power the last one says nothing.
        let battery = Battery { level: reply[12], powered: reply[13] == 1, full: reply[13] == 1 && reply[14] == 0 };
        Ok((reply[15] == 0xB6 && reply[12] <= 100).then_some(battery))
    }

    /// Minutes without a key until the light goes out, 0: never. None before firmware V9.
    /// The second one is the number behind the point: V9.2 says 2.
    pub fn idle(&mut self) -> Result<Option<(u8, u8)>, Fault> {
        let reply = self.ask(STATUS)?;
        Ok((reply[20] >= 9).then_some((reply[28], reply[30])))
    }

    /// Milliseconds that short questions take, and how many got no answer
    fn pulse(&mut self) -> (Vec<f32>, u32) {
        let (mut times, mut lost, mut missed) = (Vec::new(), 0, 0);
        for _ in 0..20 {
            let (token, start) = (self.token(), Instant::now());
            if let Ok(Some(_)) = self.attempt(&request(0, token, &[]), 12, self.timeout) {
                times.push(start.elapsed().as_secs_f32() * 1000.0);
                missed = 0;
            } else {
                lost += 1;
                missed += 1;
                if missed == 3 {
                    break;
                }
            }
        }
        (times, lost)
    }

    /// Does a mix of its own play when no program is there?
    pub fn has_mix(&mut self) -> Result<bool, Fault> {
        Ok(self.ask(STATUS)?[12] & 1 == 1)
    }

    /// One of the stored mixes. `known`: as it was read before.
    fn slot(&mut self, n: u8, known: Option<&Slot>) -> Result<Slot, Fault> {
        let r = self.ask_about(SLOT, &[n])?;
        let mark = (u16::from_le_bytes([r[14], r[15]]), u32::from_le_bytes([r[16], r[17], r[18], r[19]]));
        let mut slot = Slot { filled: r[13] & 1 != 0, chosen: r[13] & 4 != 0, blob: None, mark };
        let long = usize::from(mark.0);
        if !slot.filled || !matches!(long, 52 | 100 | 148 | 196 | 244 | 292 | LONGEST) {
            return Ok(slot);
        }
        slot.blob = known.filter(|old| old.mark == mark).and_then(|old| old.blob.clone());
        if slot.blob.is_none() {
            let mut blob = Vec::with_capacity(long + 20);
            for i in 0..long.div_ceil(20) as u8 {
                blob.extend_from_slice(&self.ask_about(SLOT_READ, &[n, i])?[12..]);
            }
            blob.truncate(long);
            slot.blob = Some(blob).filter(|blob| crc32fast::hash(blob) == mark.1);
        }
        Ok(slot)
    }

    /// Writes a mix into the flash and lets it play. False: it plays, but the keyboard could
    /// not note the choice.
    fn store(&mut self, blob: &[u8], slot: u8) -> Result<bool, Fault> {
        let token = self.token();
        for (i, block) in blob.chunks(20).enumerate() {
            self.tell(BLOCK + i as u8, token, block)?;
        }
        let crc = crc32fast::hash(blob);
        let mut tail = crc.to_le_bytes().to_vec();
        tail.extend((blob.len() as u16).to_le_bytes());
        tail.extend((slot > 0).then_some(slot));
        let wait = if cfg!(test) { self.timeout } else { ERASE_WAIT.max(self.timeout) };
        match self.wait(&request(MIX_COMMIT, token, &tail), 32, [wait; 4]) {
            Err(Fault::Unwritten) => return Ok(false),
            done => done?,
        };
        let r = self.ask(STATUS)?;
        let same = r[12] & 1 != 0 && r[16..20] == crc.to_le_bytes() && (r[20] < 9 || r[27] == slot);
        if same { Ok(r[12] & 8 != 0) } else { Err(Fault::Rejected) }
    }

    /// Goes into the flash.
    fn set_idle(&mut self, minutes: u8) -> Result<(), Fault> {
        let token = self.token();
        self.tell(IDLE, token, &[minutes])
    }

    /// A key on the keyboard has chosen one of its own mixes.
    fn taken(&mut self) -> Result<bool, Fault> {
        let reply = self.ask(STATUS)?;
        Ok(reply[20] >= 9 && reply[29] & 1 == 1)
    }

    /// Shows the effect, sends only what is new. False: the keyboard's own mix goes first.
    pub fn play(&mut self, blob: &[u8], dim: u8) -> Result<bool, Fault> {
        match self.show(blob, dim) {
            Err(Fault::Rejected) => {}
            done => return done.map(|()| true),
        }
        if self.taken()? {
            return Ok(false);
        }
        self.show(blob, dim).map(|()| true) // it slept and forgot: once more in full
    }

    fn show(&mut self, blob: &[u8], dim: u8) -> Result<(), Fault> {
        let old = self.stage.take(); // stays empty when something goes wrong
        let same_size = old.as_ref().is_some_and(|(_, had, _)| had.len() == blob.len());
        let (token, had, dimmed) = match old {
            Some(stage) if same_size => stage,
            _ => (self.token(), Vec::new(), 0),
        };
        if had != blob || dimmed != dim || self.told.elapsed() >= TOUCH {
            for (i, block) in blob.chunks(20).enumerate() {
                if had.get(i * 20..i * 20 + block.len()) != Some(block) {
                    self.tell(BLOCK + i as u8, token, block)?;
                }
            }
            let mut tail = crc32fast::hash(blob).to_le_bytes().to_vec();
            tail.extend((blob.len() as u16).to_le_bytes());
            tail.extend([HOLD, dim, 0, u8::from(had.is_empty())]);
            self.tell(PLAY, token, &tail)?;
            self.told = Instant::now();
        }
        self.stage = Some((token, blob.to_vec(), dim));
        Ok(())
    }

    /// Levels of sound and load for the effect that plays. False: see `play`.
    pub fn feed(&mut self, levels: &[u8; LEVELS]) -> Result<bool, Fault> {
        let Some((token, ..)) = self.stage else { return Ok(true) };
        match self.attempt(&request(FEED, token, levels), 32, FEED_WAIT) {
            Ok(Some(_)) => {
                self.lost = 0;
                self.told = Instant::now();
            }
            Ok(None) => {
                self.lost += 1;
                if self.lost >= LOST {
                    self.lost = 0;
                    return Err(Fault::Lost);
                }
            }
            Err(Fault::Rejected) => {
                if self.taken()? {
                    return Ok(false);
                }
                self.stage = None; // it slept and forgot: the next `play` sends everything
            }
            Err(fault) => return Err(fault),
        }
        Ok(true)
    }

    /// Shows one still picture. It stays without the program, until the keyboard is switched off.
    pub fn paint(&mut self, frame: &Frame) -> Result<(), Fault> {
        self.stage = None;
        match self.picture(frame) {
            Err(Fault::Rejected) => self.picture(frame), // a block was lost: all of it once more
            done => done,
        }
    }

    fn picture(&mut self, frame: &Frame) -> Result<(), Fault> {
        let (token, bytes) = (self.token(), frame.as_flattened());
        for (op, block) in (1..).zip(bytes.chunks(20)) {
            self.tell(op, token, block)?;
        }
        self.tell(COMMIT, token, &crc32fast::hash(bytes).to_le_bytes())
    }

    // -- the keyboard's own light: plain VIA packets ----------------------------------
    /// `same`: how many first bytes the answer repeats
    fn via(&mut self, command: &[u8], same: usize) -> Result<Packet, Fault> {
        let mut packet = [0; 32];
        packet[..command.len()].copy_from_slice(command);
        for _ in 0..2 {
            self.port.write(&packet)?;
            let end = Instant::now() + VIA_WAIT.max(self.timeout);
            loop {
                let left = end.saturating_duration_since(Instant::now());
                if left.is_zero() {
                    break;
                }
                let Some(reply) = self.port.read(left)? else { break };
                // Late answers to our own packets begin like a question for the brightness.
                if reply[..same] == packet[..same] && reply[5..9] != PREFIX[5..] {
                    return Ok(reply);
                }
            }
        }
        Err(Fault::Lost)
    }

    /// What the 81 keys do. layer 1: together with Fn
    fn keys(&mut self, layer: u8) -> Result<[u16; 81], Fault> {
        let mut raw = Vec::with_capacity(192);
        for at in (0..192).step_by(24) {
            raw.extend_from_slice(&self.via(&[18, layer, at, 24], 4)?[4..28]);
        }
        let mut codes = [0; 81];
        for (place, led) in MATRIX.iter().enumerate().filter(|(_, led)| **led != 255) {
            codes[usize::from(*led)] = u16::from_be_bytes([raw[2 * place], raw[2 * place + 1]]);
        }
        Ok(codes)
    }

    fn set_key(&mut self, layer: u8, led: usize, code: u16) -> Result<(), Fault> {
        let place = MATRIX.iter().position(|n| usize::from(*n) == led).unwrap_or(0) as u8;
        let [high, low] = code.to_be_bytes();
        self.via(&[5, layer, place / 16, place % 16, high, low], 4).map(|_| ())
    }

    fn layout(&mut self) -> Result<Layers, Fault> {
        Ok([self.keys(0)?, self.keys(1)?])
    }

    /// Writes one key, or all that are different, and reads everything again. The inner error is
    /// for the user: the link is fine, but the keyboard was not as expected.
    #[allow(clippy::type_complexity)]
    fn change(&mut self, request: Request) -> Result<Result<(Layers, Deed), &'static str>, Fault> {
        const CHANGED: &str = "Назначение изменилось. Сначала обнови раскладку.";
        let before = self.layout()?;
        let (wanted, deed, unsure) = match request {
            Request::Assign { layer, key, old, new } => {
                let mut wanted = before;
                if std::mem::replace(&mut wanted[usize::from(layer)][key], new) != old {
                    return Ok(Err(CHANGED));
                }
                (wanted, Deed::Assigned(layer, key, old), UNSURE)
            }
            Request::Restore { layers, expected } => {
                if before != *expected {
                    return Ok(Err(CHANGED));
                }
                (*layers, Deed::Restored(expected), "Раскладка восстановлена не полностью. Повтори.")
            }
        };
        if (0..2).any(|layer| wanted[layer][FN] != before[layer][FN]) {
            return Ok(Err(LOCKED));
        }
        for (layer, key) in (0..2).flat_map(|layer| (0..81).map(move |key| (layer, key))) {
            if wanted[layer][key] != before[layer][key] {
                self.set_key(layer as u8, key, wanted[layer][key])?;
            }
        }
        let after = self.layout()?;
        Ok(if after == wanted { Ok((after, deed)) } else { Err(unsure) })
    }

    /// The memory for macros, all 512 bytes of it. The inner error is for the user.
    fn macros(&mut self) -> Result<Result<Vec<u8>, &'static str>, Fault> {
        let size = self.via(&[13], 1)?;
        if usize::from(u16::from_be_bytes([size[1], size[2]])) != macros::SIZE {
            return Ok(Err("Клавиатура не сообщила о памяти для макросов"));
        }
        let mut raw = Vec::with_capacity(macros::SIZE);
        while raw.len() < macros::SIZE {
            let ([high, low], part) = ((raw.len() as u16).to_be_bytes(), (macros::SIZE - raw.len()).min(28));
            raw.extend_from_slice(&self.via(&[14, high, low, part as u8], 4)?[4..4 + part]);
        }
        Ok(Ok(raw))
    }

    /// The way VIA does it: a mark in the last byte, the blocks, and a zero in the last byte,
    /// which makes the keyboard put everything into its flash at once.
    fn set_macros(&mut self, image: &[u8]) -> Result<(), Fault> {
        let last = macros::SIZE - 1;
        let [high, low] = (last as u16).to_be_bytes();
        self.via(&[15, high, low, 1, 0xFF], 4)?;
        for (n, part) in image[..last].chunks(28).enumerate() {
            let [high, low] = (28 * n as u16).to_be_bytes();
            self.via(&[&[15, high, low, part.len() as u8], part].concat(), 4)?;
        }
        self.via(&[15, high, low, 1, 0], 4).map(|_| ())
    }

    /// Writes macros and the keys that start them, if the keyboard still is as expected.
    fn write_macros(&mut self, plan: &Plan) -> Result<Result<Layers, &'static str>, Fault> {
        if plan.image.len() != macros::SIZE || plan.image.last() != Some(&0) || plan.keys.iter().any(|(_, key, ..)| *key == FN) {
            return Ok(Err(LOCKED));
        }
        match self.macros()? {
            Err(note) => return Ok(Err(note)),
            Ok(raw) if raw != plan.expected => return Ok(Err("Макросы в клавиатуре изменились. Обнови и повтори.")),
            Ok(_) => {}
        }
        let mut wanted = self.layout()?;
        for (layer, key, old, new) in &plan.keys {
            if std::mem::replace(&mut wanted[usize::from(*layer)][*key], *new) != *old {
                return Ok(Err("Назначение изменилось. Сначала обнови раскладку."));
            }
        }
        // The macros first: a key must never start one that is not there yet.
        if plan.image != plan.expected {
            self.set_macros(&plan.image)?;
            if self.macros()?.as_ref() != Ok(&plan.image) {
                return Ok(Err("Макросы не записались. Нажми «Записать» ещё раз."));
            }
        }
        for (layer, key, _, new) in &plan.keys {
            self.set_key(*layer, *key, *new)?;
        }
        Ok(if self.layout()? == wanted { Ok(wanted) } else { Err(UNSURE) })
    }

    /// Fn + 1 to 5 choose a mix. They typed their digit before; a key that got another job
    /// meanwhile keeps it. Returns those.
    fn mix_keys(&mut self) -> Result<Vec<u8>, Fault> {
        let (mut wanted, mut busy) = (self.keys(1)?, Vec::new());
        for n in 0..SLOTS {
            let (led, code) = (DIGIT + usize::from(n), MIX_KEY + u16::from(n));
            if wanted[led] == 0x1E + u16::from(n) || wanted[led] <= 1 {
                self.set_key(1, led, code)?;
                wanted[led] = code;
            } else if wanted[led] != code {
                busy.push(n + 1);
            }
        }
        if self.keys(1)? == wanted { Ok(busy) } else { Err(Fault::Rejected) }
    }

    pub fn light(&mut self) -> Result<Light, Fault> {
        let [level, mode, speed] = [1, 2, 3].map(|n| self.via(&[8, 3, n], 3).map(|reply| reply[3]));
        let colour = self.via(&[8, 3, 4], 3)?;
        Ok(Light { mode: mode?, level: level?, speed: speed?, hue: colour[3], saturation: colour[4] })
    }

    /// Sends what is different and returns how it was. Kept only until the keyboard is
    /// switched off, see `keep_light`.
    pub fn set_light(&mut self, new: Light) -> Result<Light, Fault> {
        let old = self.light()?;
        for (n, was, is) in [(2, old.mode, new.mode), (1, old.level, new.level), (3, old.speed, new.speed)] {
            if was != is {
                self.via(&[7, 3, n, is], 3)?;
            }
        }
        if (old.hue, old.saturation) != (new.hue, new.saturation) {
            self.via(&[7, 3, 4, new.hue, new.saturation], 3)?;
        }
        Ok(old)
    }

    /// Writes the light to the flash, as VIA does.
    pub fn keep_light(&mut self) -> Result<(), Fault> {
        self.via(&[9, 3], 2).map(|_| ())
    }

    /// Nothing of ours is visible while the light is off. Turns it on and returns how it was.
    pub fn light_up(&mut self) -> Result<Option<Light>, Fault> {
        let old = self.light()?;
        if old.mode != 0 && old.level != 0 {
            return Ok(None);
        }
        let mode = if old.mode == 0 { 1 } else { old.mode };
        let level = if old.level == 0 { 9 } else { old.level };
        self.set_light(Light { mode, level, ..old }).map(Some)
    }

    /// The keyboard's mix gives way when one of its effects is chosen.
    fn forget_mix(&mut self) -> Result<(), Fault> {
        let reply = self.ask(STATUS)?;
        if reply[12] & 1 == 0 && reply[13] == 0 {
            return Ok(());
        }
        let token = self.token();
        self.tell(MIX_OFF, token, &[])
    }

    pub fn mirror(&mut self) -> Result<Mirror, Fault> {
        let (token, mut data) = (self.token(), Vec::with_capacity(260));
        for op in MIRROR {
            data.extend_from_slice(&self.talk(&request(op, token, &[]), 12)?[12..]);
        }
        let frame = std::array::from_fn(|i| [data[3 * i], data[3 * i + 1], data[3 * i + 2]]);
        Ok(Mirror { frame, level: data[245], mode: data[246] })
    }

    /// Back to what the keyboard shows without the program
    pub fn stop(&mut self) -> Result<(), Fault> {
        self.stage = None;
        let token = self.token();
        self.tell(DISABLE, token, &[])
    }
}

// -- the thread -------------------------------------------------------------------
pub struct Scene {
    pub blob: Vec<u8>,
    /// Brightness in percent
    pub dim: u8,
    /// How often the effect wants to hear the levels of the PC
    pub pace: Option<Duration>,
}

pub enum Order {
    Play(Scene),
    Paint(Box<Frame>),
    /// An effect of the keyboard itself, with its settings. It plays without the program.
    Light(Light),
    /// The profile of the program in front, over everything else. None: as it was before.
    Guest(Option<Box<Frame>>),
    /// Brightness of the keyboard, 0 to 9. Whatever plays goes on.
    Level(u8),
    /// Seconds between two looks at the battery
    Every(u8),
    /// The colouring comes back after a lost link.
    Return(bool),
    /// Look at once whether the keyboard answers.
    Probe,
    /// Minutes until the light goes out
    Idle(u8),
    /// The window wants to see what the LEDs show.
    Watch(bool),
    /// Read the stored mixes.
    Slots,
    /// Write a mix into a place of the memory and let it play.
    Keep(Vec<u8>, u8),
    /// Play a stored mix. NOBODY: the keyboard's own effects
    Choose(u8),
    /// Fn + 1 to 5 choose the stored mixes.
    MixKeys,
    /// Read what the keys do.
    Layout,
    /// Change what they do, after a look whether they still are as the window thinks.
    Change(Request),
    /// Read the macros.
    Macros,
    /// Write macros and the keys that start them.
    KeepMacros(Box<Plan>),
    /// One colour over everything, to look at the LEDs. None: as it was before.
    Lamp(Option<Vec<u8>>),
    /// Facts for the page about the keyboard
    Inspect,
    /// Is this firmware fine, and what does the keyboard have now?
    Board(Target),
    /// Write it. The checksum is the one the user has seen.
    Flash(Target, Crc),
    /// The program lets go: the keyboard shows its own again.
    Stop,
    /// The same, and its stored mix goes off as well.
    Stock,
    Quit,
}

/// What the window hears
pub enum Word {
    News(News),
    Mirror(Mirror),
    Slots(Vec<Slot>),
    /// A mix was kept or chosen, or the keys were set. The words are empty when all went well.
    Kept(&'static str),
    Chosen(&'static str),
    /// Keys that had another job already, and what all keys do now
    Keys(Vec<u8>, Box<Layers>),
    Layout(Box<Layers>, Deed),
    /// The memory for macros and what the keys do, perhaps after a write
    Macros(Vec<u8>, Box<Layers>, Option<Box<Plan>>),
    /// Something of that went wrong.
    Failed(&'static str),
    /// The test colour is off again, and why.
    Unlit(&'static str),
    Facts(Facts),
    /// The checksum of the keyboard and the one of the firmware
    Board(Target, Result<(Crc, Crc), Trouble>),
    /// Percent of the firmware that are written
    Flashing(u8),
    Flashed(Result<(), Trouble>),
}

/// How well the keyboard answers
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Facts {
    /// Only over the cable
    pub crc: Option<Crc>,
    /// Milliseconds
    pub times: Vec<f32>,
    pub lost: u32,
}

/// The oldest version of our firmware that this program can work with
pub const NEEDED: u8 = 8;

#[derive(Clone, Debug, Default, PartialEq)]
pub struct News {
    pub port: Option<&'static str>,
    pub version: u8,
    pub minor: u8,
    /// The factory firmware: its effects, keys and macros work, nothing else.
    pub stock: bool,
    pub battery: Option<Battery>,
    /// Minutes until the light goes out, if the keyboard can do that
    pub idle: Option<u8>,
    /// The profile of a program covers the rest.
    pub guest: bool,
    pub playing: bool,
    /// The colouring is on the keyboard.
    pub painted: bool,
    /// How many pictures the user has sent. One more of them is news, though `painted` was true before.
    pub paints: u32,
    /// A mix from its memory goes before its own effects.
    pub mix: bool,
    pub light: Light,
    pub note: &'static str,
}

impl News {
    /// Can it show what this program draws?
    pub fn ready(&self) -> bool {
        self.port.is_some() && !self.stock && self.version >= NEEDED
    }
}

const SILENT: &str = "Клавиатура не отвечает. Нажми на ней любую клавишу.";
const OTHER: &str = "Закрой обычную Rainy Studio: клавиатурой управляет она";
const TAKEN: &str = "Микс выбран на клавиатуре";
const UNSAVED: &str = "Микс играет, но не записался в память и пропадёт после выключения";
const UNWRITTEN: &str = "Ошибка записи";
const UNSURE: &str = "Запись не подтвердилась. Обнови раскладку и проверь.";
/// Settings are written to the flash once, after the last change.
const REST: Duration = Duration::from_millis(1500);
const FRAME: Duration = Duration::from_millis(33);

/// The standalone Rust preview holds this name while it runs. Two programs would mix up the answers.
fn other_program() -> bool {
    let name: Vec<u16> = "RainyStudioRust\0".encode_utf16().collect();
    // SAFETY: the name ends with a zero and outlives the call, the handle is closed once.
    unsafe {
        let handle = OpenMutexW(0x0010_0000, 0, name.as_ptr());
        !handle.is_null() && CloseHandle(handle) != 0
    }
}

/// What the window wants from the keyboard, and what has come of it
#[derive(Default)]
struct Desk {
    scene: Option<Scene>,
    picture: Option<Box<Frame>>,
    /// The picture was just asked for, so it goes before a mix of the keyboard.
    fresh: bool,
    light: Option<Light>,
    guest: Option<Box<Frame>>,
    /// The guest that is on the keyboard
    shown: Option<Box<Frame>>,
    /// Some guest was there and has to be cleared away, also after a lost link.
    covered: bool,
    /// The test colour, and whether the light was found on for it
    lamp: Option<Vec<u8>>,
    seen_on: bool,
    inspect: bool,
    board: Option<(Target, Option<Crc>)>,
    idle: Option<(u8, Instant)>,
    watch: bool,
    quit: bool,
    news: News,
    /// The light was off and we turned it on: how it was
    dark: Option<Light>,
    fed: Option<Instant>,
    seen: Option<Instant>,
    /// When to write the settings of the light to the flash
    keep: Option<Instant>,
    /// When the battery was looked at
    look: Option<Instant>,
    every: Option<Duration>,
    level: Option<u8>,
    /// The colouring comes back after a lost link.
    back: bool,
    /// The stored mix has to go off.
    forget: bool,
    /// Work on the memory of the keyboard, in this order
    jobs: VecDeque<Order>,
    /// The stored mixes that were read last, and those of the round that is under way
    slots: Vec<Slot>,
    reading: Option<Vec<Slot>>,
}

fn due(at: Option<Instant>, pace: Duration) -> bool {
    at.is_none_or(|at| at.elapsed() >= pace)
}

impl Desk {
    fn take(&mut self, order: Order) {
        match order {
            Order::Play(scene) => (self.scene, self.picture, self.light) = (Some(scene), None, None),
            Order::Paint(frame) => {
                (self.scene, self.picture, self.light) = (None, Some(frame), None);
                (self.news.painted, self.fresh) = (false, true);
            }
            Order::Light(light) => (self.scene, self.picture, self.light) = (None, None, Some(light)),
            Order::Guest(frame) => self.guest = frame,
            Order::Level(level) => self.level = Some(level),
            Order::Every(seconds) => self.every = Some(Duration::from_secs(seconds.into())),
            Order::Return(back) => self.back = back,
            Order::Probe => self.look = None,
            Order::Idle(minutes) => self.idle = Some((minutes, Instant::now())),
            Order::Watch(on) => self.watch = on,
            Order::Slots => self.reading = Some(Vec::new()),
            Order::Keep(..) | Order::Choose(_) => {
                (self.scene, self.picture, self.light) = (None, None, None);
                self.jobs.push_back(order);
            }
            Order::MixKeys | Order::Layout | Order::Change(_) | Order::Macros | Order::KeepMacros(_) => self.jobs.push_back(order),
            Order::Lamp(blob) => (self.lamp, self.seen_on) = (blob, false),
            Order::Inspect => self.inspect = true,
            Order::Board(target) => self.board = Some((target, None)),
            Order::Flash(target, now) => self.board = Some((target, Some(now))),
            Order::Stop => (self.scene, self.picture) = (None, None),
            Order::Stock => (self.scene, self.picture, self.forget) = (None, None, true),
            Order::Quit => (self.scene, self.guest, self.quit) = (None, None, true),
        }
    }

    /// How long to wait for the next order
    fn patience(&self) -> Duration {
        let left = |at: Option<Instant>, pace: Duration| pace.saturating_sub(at.map_or(pace, |at| at.elapsed()));
        let mut wait = Duration::from_millis(250);
        if self.news.port.is_some() && self.reading.is_some() {
            wait = Duration::ZERO;
        }
        if let Some(pace) = self.scene.as_ref().filter(|_| self.news.playing).and_then(|scene| scene.pace) {
            wait = wait.min(left(self.fed, pace));
        }
        if self.watch && self.news.ready() {
            wait = wait.min(left(self.seen, FRAME));
        }
        wait
    }

    /// The link is gone. What was wished stays and is done again on the next one.
    fn lost(&mut self, note: &'static str) {
        self.news = News { note, light: self.news.light, ..News::default() };
        (self.keep, self.look, self.shown) = (None, None, None);
        // Work on the memory is not repeated blindly.
        self.jobs.clear();
        (self.forget, self.reading, self.lamp) = (false, None, None);
        if !self.back && !self.fresh {
            self.picture = None; // it was there already
        }
    }

    fn step<P: Port>(
        &mut self,
        keyboard: &mut Keyboard<P>,
        levels: &impl Fn() -> [u8; LEVELS],
        say: &impl Fn(Word),
    ) -> Result<(), Fault> {
        let ready = self.news.ready();
        if !ready {
            // VIA is all there is: the keyboard's own effects, keys and macros.
            (self.scene, self.picture, self.lamp, self.reading, self.forget) = (None, None, None, None, false);
        }
        if let Some(blob) = self.lamp.as_ref().filter(|_| !self.quit) {
            let on = self.seen_on || {
                let light = keyboard.light()?;
                light.mode != 0 && light.level != 0
            };
            self.seen_on = on;
            if on && keyboard.play(blob, 100)? {
                (self.covered, self.shown) = (true, None);
            } else {
                self.lamp = None;
                say(Word::Unlit(if on { TAKEN } else { "Подсветка выключена на самой клавиатуре" }));
            }
        }
        let lamp = self.lamp.is_some() && !self.quit;
        let guest = self.guest.is_some() && ready;
        if !guest && !lamp && std::mem::take(&mut self.covered) {
            self.shown = None;
            // What was there before is sent once more.
            (self.news.playing, self.news.painted, self.fresh) = (false, false, true);
            if self.scene.is_none() && self.picture.is_none() {
                keyboard.stop()?;
                if let Some(old) = self.dark.take().filter(|_| self.light.is_none()) {
                    keyboard.set_light(old)?;
                }
            }
        }
        self.news.guest = guest;
        let busy = self.news.playing || self.news.painted;
        if lamp {
            // Everything else waits until the test is over.
        } else if let Some(guest) = self.guest.as_ref().filter(|_| ready) {
            if self.shown.as_ref() != Some(guest) {
                if !busy && !self.covered {
                    self.dark = keyboard.light_up()?.or(self.dark);
                }
                self.covered = true;
                keyboard.paint(guest)?;
                self.shown = Some(guest.clone());
            }
        } else if let Some(scene) = &self.scene {
            if !busy {
                self.dark = keyboard.light_up()?.or(self.dark);
            }
            self.news.playing = keyboard.play(&scene.blob, scene.dim)?;
            if self.news.playing && scene.pace.is_some_and(|pace| due(self.fed, pace)) {
                self.fed = Some(Instant::now());
                self.news.playing = keyboard.feed(&levels())?;
            }
            (self.news.painted, self.news.note) = (false, "");
            if !self.news.playing {
                (self.scene, self.news.note, self.news.mix) = (None, TAKEN, true);
            }
        } else if let Some(frame) = &self.picture {
            if !self.news.painted {
                self.news.playing = false;
                if !self.fresh && keyboard.taken()? {
                    (self.picture, self.news.note, self.news.mix) = (None, TAKEN, true);
                } else {
                    if !busy {
                        self.dark = keyboard.light_up()?.or(self.dark);
                    }
                    keyboard.paint(frame)?;
                    self.news.paints += u32::from(self.fresh);
                    (self.news.painted, self.fresh, self.news.note) = (true, false, "");
                }
            }
        } else if busy {
            keyboard.stop()?;
            (self.news.playing, self.news.painted) = (false, false);
            if let Some(old) = self.dark.take().filter(|_| self.light.is_none()) {
                keyboard.set_light(old)?;
            }
        }
        if std::mem::take(&mut self.forget) {
            keyboard.forget_mix()?;
            self.news.mix = false;
        }
        while let Some(job) = self.jobs.pop_front() {
            let mixes = !matches!(job, Order::Layout | Order::Change(_) | Order::Macros | Order::KeepMacros(_));
            say(match self.work(keyboard, job) {
                Err(Fault::Unwritten) => Word::Failed(UNWRITTEN),
                Err(Fault::Rejected) => Word::Failed("Клавиатура не приняла микс. Повтори."),
                Err(fault) => {
                    say(Word::Failed("Нет связи. Подключи клавиатуру."));
                    return Err(fault);
                }
                Ok(word) => word,
            });
            if mixes {
                self.reading = Some(Vec::new()); // how it is now
            }
        }
        if let Some(mut found) = self.reading.take().filter(|_| self.news.version >= 9 && !self.quit) {
            // One at a time: over the receiver a mix takes a moment, and the picture has to go on.
            let n = found.len();
            found.push(keyboard.slot(n as u8, self.slots.get(n))?);
            if n + 1 == usize::from(SLOTS) {
                self.slots.clone_from(&found);
                say(Word::Slots(found));
            } else {
                self.reading = Some(found);
            }
        }
        if let Some(light) = self.light.take() {
            let old = keyboard.set_light(light)?;
            if ready && old.mode != light.mode {
                keyboard.forget_mix()?;
                self.news.mix = false;
            }
            (self.news.light, self.news.note, self.dark) = (light, "", None);
            self.keep = Some(Instant::now());
        }
        if let Some(level) = self.level.take() {
            let old = keyboard.light()?;
            keyboard.set_light(Light { level, ..old })?;
            self.dark = self.dark.map(|dark| Light { level, ..dark });
            self.news.light.level = level;
            self.keep = Some(Instant::now());
        }
        if self.keep.is_some_and(|at| self.quit || at.elapsed() >= REST) {
            keyboard.keep_light()?;
            self.keep = None;
        }
        if let Some((minutes, at)) = self.idle {
            if self.news.idle.is_some_and(|now| now != minutes) && (self.quit || at.elapsed() >= REST) {
                match keyboard.set_idle(minutes) {
                    Err(Fault::Unwritten) => {
                        say(Word::Failed(UNWRITTEN));
                        self.idle = None; // not again and again on a protected sector
                    }
                    done => {
                        done?;
                        self.news.idle = Some(minutes);
                    }
                }
            }
            if self.news.idle.is_none_or(|now| now == minutes) {
                self.idle = None;
            }
        }
        if self.quit {
            return Ok(());
        }
        if ready && self.watch && due(self.seen, FRAME) {
            self.seen = Some(Instant::now());
            let picture = keyboard.mirror()?;
            // Keys of the keyboard change these two as well.
            (self.news.light.level, self.news.light.mode) = (picture.level, picture.mode);
            say(Word::Mirror(picture));
        }
        if due(self.look, self.every.unwrap_or(Duration::from_secs(30))) {
            if ready {
                self.news.battery = keyboard.battery()?;
            }
            self.look = Some(Instant::now());
        }
        if !ready && due(self.seen, Duration::from_secs(3)) {
            self.news.light = keyboard.light()?; // also shows that it still answers
            self.seen = Some(Instant::now());
        }
        Ok(())
    }
}

impl Desk {
    fn work<P: Port>(&mut self, keyboard: &mut Keyboard<P>, job: Order) -> Result<Word, Fault> {
        // Nothing of ours is visible in the dark. It stays on after the program has gone.
        let light = |desk: &mut Self, keyboard: &mut Keyboard<P>| {
            if keyboard.light_up()?.is_some() {
                keyboard.keep_light()?;
                desk.news.light = keyboard.light()?;
            }
            desk.dark = None;
            Ok(())
        };
        if !self.news.ready() && matches!(job, Order::Keep(..) | Order::Choose(_) | Order::MixKeys) {
            return Ok(Word::Failed("Нужна прошивка Rainy Studio"));
        }
        match job {
            Order::Keep(blob, slot) => {
                light(self, keyboard)?;
                let saved = keyboard.store(&blob, slot)?;
                keyboard.stop()?; // the last picture of the program would cover the mix
                self.news.mix = true;
                Ok(Word::Kept(if saved { "" } else { UNSAVED }))
            }
            Order::Choose(n) => {
                if n != NOBODY {
                    light(self, keyboard)?;
                }
                let note = match keyboard.ask_about(CHOOSE, &[n]) {
                    Err(Fault::Unwritten) if n == NOBODY => UNWRITTEN, // chosen all the same
                    Err(Fault::Unwritten) => UNSAVED,
                    done => done.map(|_| "")?,
                };
                keyboard.stop()?;
                self.news.mix = n != NOBODY;
                Ok(Word::Chosen(note))
            }
            Order::Layout => Ok(Word::Layout(Box::new(keyboard.layout()?), Deed::Read)),
            Order::Change(request) => Ok(match keyboard.change(request)? {
                Ok((layers, deed)) => Word::Layout(Box::new(layers), deed),
                Err(note) => Word::Failed(note),
            }),
            Order::Macros => Ok(match keyboard.macros()? {
                Ok(raw) => Word::Macros(raw, Box::new(keyboard.layout()?), None),
                Err(note) => Word::Failed(note),
            }),
            Order::KeepMacros(plan) => Ok(match keyboard.write_macros(&plan)? {
                Ok(layers) => Word::Macros(plan.image.clone(), Box::new(layers), Some(plan)),
                Err(note) => Word::Failed(note),
            }),
            _ => match keyboard.mix_keys() {
                Err(Fault::Rejected) => Ok(Word::Failed(UNSURE)),
                busy => Ok(Word::Keys(busy?, Box::new(keyboard.layout()?))),
            },
        }
    }
}

/// The version is None for the factory firmware.
type Found = (Keyboard<HidDevice>, &'static str, Option<u8>);

fn find(api: &mut HidApi) -> Result<Found, &'static str> {
    const NOBODY: &str = "Клавиатура не найдена. Подключи её по USB или через приёмник.";
    api.refresh_devices().map_err(|_| NOBODY)?;
    let mut note = NOBODY;
    let mut plain = None; // no firmware that can do everything, but one that answers
    for (id, product, label, timeout) in MODELS {
        let paths: Vec<CString> = api
            .device_list()
            .filter(|d| {
                (d.vendor_id(), d.product_id(), d.usage_page(), d.usage()) == (VENDOR, id, 0xFF60, 0x61)
                    && d.product_string() == Some(product)
            })
            .map(|d| d.path().to_owned())
            .collect();
        let path = match paths.as_slice() {
            [] => continue,
            [path] => path,
            _ => return Err("Подключи только одну Rainy 75"),
        };
        let Ok(device) = api.open_path(path) else { continue };
        let mut keyboard = Keyboard::new(device, timeout);
        match keyboard.version() {
            Ok(version @ NEEDED..) => return Ok((keyboard, label, Some(version))),
            Ok(version) => plain = plain.or(Some((keyboard, label, Some(version)))),
            Err(Fault::Stock) => plain = plain.or(Some((keyboard, label, None))),
            Err(_) => note = SILENT,
        }
    }
    plain.ok_or(note)
}

/// Runs until `Order::Quit`. `say` gets the news when something has changed, and the light of
/// the keys while somebody watches it.
pub fn run(
    orders: Receiver<Order>,
    levels: impl Fn() -> [u8; LEVELS],
    say: impl Fn(Word),
) {
    let mut api = HidApi::new().ok();
    let mut open: Option<Keyboard<HidDevice>> = None;
    let mut desk = Desk::default();
    let mut told = None;
    let mut next = Instant::now(); // when to look for the keyboard again
    loop {
        let first = match orders.recv_timeout(desk.patience()) {
            Err(RecvTimeoutError::Disconnected) => Some(Order::Quit),
            order => order.ok(),
        };
        for order in first.into_iter().chain(orders.try_iter()) {
            desk.take(order);
        }
        if other_program() {
            open = None; // not a word more, the other one is talking
            desk.lost(OTHER);
        } else if open.is_none() && !desk.quit && Instant::now() >= next {
            let found = api.as_mut().ok_or("Windows не даёт доступ к клавиатуре").and_then(find);
            match found.and_then(|(mut keyboard, port, version)| {
                let light = keyboard.light().map_err(|_| SILENT)?;
                let (stock, version) = (version.is_none(), version.unwrap_or(0));
                let state = if version >= 9 { keyboard.idle().map_err(|_| SILENT)? } else { None };
                let mix = version >= NEEDED && keyboard.has_mix().map_err(|_| SILENT)?;
                let (idle, minor) = (state.map(|(idle, _)| idle), state.map_or(0, |(_, minor)| minor));
                Ok((keyboard, News { port: Some(port), version, minor, stock, light, idle, mix, ..News::default() }))
            }) {
                Ok((keyboard, news)) => {
                    (open, desk.news) = (Some(keyboard), news);
                    desk.reading = Some(Vec::new()); // the menu beside the clock names the mixes
                }
                Err(note) => {
                    desk.lost(note);
                    next = Instant::now() + Duration::from_secs(2);
                }
            }
        }
        if let Some(keyboard) = &mut open
            && desk.step(keyboard, &levels, &say).is_err()
        {
            open = None;
            desk.lost("Связь с клавиатурой прервалась, подключаюсь снова");
            next = Instant::now() + Duration::from_secs(1);
        }
        if std::mem::take(&mut desk.inspect) {
            let cable = desk.news.port == Some(MODELS[0].2);
            let mut facts = Facts::default();
            if let Some(keyboard) = open.as_mut().filter(|_| !desk.news.stock) {
                (facts.times, facts.lost) = keyboard.pulse();
            }
            if let (true, Some(api)) = (cable, &mut api) {
                facts.crc = firmware::wired(api).and_then(|mut board| firmware::query(&mut board)).ok();
            }
            say(Word::Facts(facts));
        }
        if desk.quit {
            return;
        }
        if let (Some((target, agreed)), Some(api)) = (desk.board.take(), &mut api) {
            let image = firmware::image(target);
            let other = Trouble { label: OTHER, rest: String::new() };
            let image = if other_program() { Err(other) } else { image };
            if let Some(now) = agreed {
                if let Some(mut keyboard) = open.take() {
                    let _ = keyboard.stop();
                }
                desk.lost("");
                // From here to the end nobody may say a word to the keyboard. An order to quit waits.
                let progress = |percent| say(Word::Flashing(percent));
                let done = image.and_then(|data| {
                    firmware::update(&data, now, || firmware::wired(api), progress, Duration::from_secs(1))
                });
                say(Word::Flashed(done));
                next = Instant::now();
            } else {
                let found = image.and_then(|data| {
                    let current = firmware::query(&mut firmware::wired(api)?)?;
                    if firmware::known(current).is_none() {
                        return Err(Trouble { label: "Неизвестная прошивка", rest: format!(" {}", firmware::hex(current)) });
                    }
                    Ok((current, firmware::sum(&data)))
                });
                say(Word::Board(target, found));
            }
        }
        if told.as_ref() != Some(&desk.news) {
            say(Word::News(desk.news.clone()));
            told = Some(desk.news.clone());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::VecDeque;

    /// Answers like firmware V10. `lose`: packets that get no answer, by their number.
    #[derive(Default)]
    struct Fake {
        seen: Vec<Packet>,
        answers: VecDeque<Packet>,
        lose: Vec<usize>,
        reject: Vec<usize>,
        taken: bool,
        /// The factory firmware sends our packets back as they are.
        stock: bool,
        light: [u8; 6],
        mix: bool,
        /// Mixes in the memory, the chosen one, and blocks on their way there
        slots: [Vec<u8>; 5],
        chosen: u8,
        blocks: Vec<u8>,
        /// The flash is protected.
        locked: bool,
        /// The matrix of both layers
        keys: Vec<u8>,
        macros: Vec<u8>,
    }

    /// Linked to a keyboard with our firmware
    fn desk() -> Desk {
        let news = News { port: Some("USB"), version: 10, ..News::default() };
        Desk { news, ..Desk::default() }
    }

    impl Port for Fake {
        fn write(&mut self, packet: &Packet) -> Result<(), Fault> {
            let n = self.seen.len();
            self.seen.push(*packet);
            if self.lose.contains(&n) {
                return Ok(());
            }
            let mut reply = *packet;
            if self.stock && packet[5..9] == PREFIX[5..] {
                self.answers.push_back(reply);
                return Ok(());
            }
            if packet[5..9] != PREFIX[5..] {
                match (packet[0], packet[2] as usize) {
                    (18, at) => {
                        let at = at + 192 * usize::from(packet[1]);
                        reply[4..28].copy_from_slice(&self.keys[at..at + 24]);
                    }
                    (5, row) => {
                        let at = 192 * usize::from(packet[1]) + 2 * (16 * row + usize::from(packet[3]));
                        self.keys[at..at + 2].copy_from_slice(&packet[4..6]);
                    }
                    (13, _) => reply[1..3].copy_from_slice(&[2, 0]),
                    (14 | 15, low) => {
                        let (at, part) = (usize::from(packet[1]) * 256 + low, usize::from(packet[3]));
                        if packet[0] == 14 {
                            reply[4..4 + part].copy_from_slice(&self.macros[at..at + part]);
                        } else {
                            self.macros[at..at + part].copy_from_slice(&packet[4..4 + part]);
                        }
                    }
                    (8, 4) => reply[3..5].copy_from_slice(&self.light[4..]),
                    (8, n) => reply[3] = self.light[n],
                    (7, 4) => self.light[4..].copy_from_slice(&packet[3..5]),
                    (7, n) => self.light[n] = packet[3],
                    _ => {}
                }
                self.answers.push_back(reply);
                return Ok(());
            }
            reply[3] = 0xA7;
            reply[4] = if self.reject.contains(&n) { 0xEE } else { 0x11 };
            match packet[9] {
                VERSION => reply[12] = 10,
                BATTERY => reply[12..16].copy_from_slice(&[87, 1, 0, 0xB6]),
                STATUS => {
                    (reply[12], reply[20], reply[29]) = (9 * u8::from(self.mix), 10, u8::from(self.taken));
                    reply[27] = self.chosen;
                    if let Some(blob) = self.slots.get(usize::from(self.chosen)) {
                        reply[16..20].copy_from_slice(&crc32fast::hash(blob).to_le_bytes());
                    }
                }
                op @ BLOCK..MIX_COMMIT => {
                    let at = usize::from(op - BLOCK) * 20;
                    self.blocks.resize(at + 20, 0);
                    self.blocks[at..].copy_from_slice(&packet[12..]);
                }
                MIX_COMMIT => {
                    let long = usize::from(u16::from_le_bytes([packet[16], packet[17]]));
                    self.slots[usize::from(packet[18])] = self.blocks[..long].to_vec();
                    (self.chosen, self.mix) = (packet[18], true);
                    reply[4] = if self.locked { 0xED } else { 0x11 };
                }
                CHOOSE => {
                    (self.chosen, self.mix) = (packet[12], packet[12] != NOBODY);
                    reply[4] = if self.locked { 0xED } else { 0x11 };
                }
                SLOT => {
                    let blob = &self.slots[usize::from(packet[12])];
                    reply[13] = u8::from(!blob.is_empty()) | (4 * u8::from(self.mix && self.chosen == packet[12]));
                    reply[14..16].copy_from_slice(&(blob.len() as u16).to_le_bytes());
                    reply[16..20].copy_from_slice(&crc32fast::hash(blob).to_le_bytes());
                }
                SLOT_READ => {
                    let part = self.slots[usize::from(packet[12])].chunks(20).nth(packet[13].into()).unwrap();
                    reply[12..12 + part.len()].copy_from_slice(part);
                }
                op if MIRROR.contains(&op) => reply[12..].fill(op),
                _ => {}
            }
            self.answers.push_back(reply);
            Ok(())
        }

        fn read(&mut self, _: Duration) -> Result<Option<Packet>, Fault> {
            Ok(self.answers.pop_front())
        }
    }

    fn keyboard(fake: Fake) -> Keyboard<Fake> {
        Keyboard::new(fake, Duration::from_millis(20))
    }

    fn ops(k: &Keyboard<Fake>) -> Vec<u8> {
        k.port.seen.iter().map(|p| p[9]).collect()
    }

    #[test]
    fn version_and_battery() {
        let mut k = keyboard(Fake { lose: vec![0], ..Fake::default() });
        assert_eq!(k.version(), Ok(10)); // the lost packet was sent again
        assert_eq!(k.battery(), Ok(Some(Battery { level: 87, powered: true, full: true })));
        assert_eq!(ops(&k), [VERSION, VERSION, BATTERY]);
    }

    #[test]
    fn a_late_answer_is_not_taken_for_a_new_one() {
        let mut k = keyboard(Fake::default());
        let mut late = request(VERSION, [1, 2], &[]);
        (late[3], late[4], late[12]) = (0xA7, 0x11, 3);
        k.port.answers.push_back(late);
        assert_eq!(k.version(), Ok(10));
    }

    #[test]
    fn only_changes_travel() {
        let mut k = keyboard(Fake::default());
        let mut blob = vec![7; 52];
        assert_eq!(k.play(&blob, 100), Ok(true));
        assert_eq!(ops(&k), [32, 33, 34, PLAY]);
        let commit = k.port.seen[3];
        assert_eq!(commit[12..16], crc32fast::hash(&blob).to_le_bytes());
        assert_eq!(commit[16..22], [52, 0, HOLD, 100, 0, 1]);
        k.play(&blob, 100).unwrap();
        assert_eq!(k.port.seen.len(), 4); // nothing new
        blob[30] = 1;
        k.play(&blob, 60).unwrap();
        assert_eq!(ops(&k)[4..], [33, PLAY]);
        assert_eq!(k.port.seen[5][19..22], [60, 0, 0]);
    }

    #[test]
    fn a_keyboard_that_forgot_gets_everything_again() {
        let mut k = keyboard(Fake { reject: vec![3], ..Fake::default() });
        assert_eq!(k.play(&[7; 52], 100), Ok(true));
        assert_eq!(ops(&k), [32, 33, 34, PLAY, STATUS, 32, 33, 34, PLAY]);
        assert_ne!(k.port.seen[0][10..12], k.port.seen[5][10..12]);
    }

    #[test]
    fn its_own_mix_goes_first() {
        let mut k = keyboard(Fake { reject: vec![3], taken: true, ..Fake::default() });
        assert_eq!(k.play(&[7; 52], 100), Ok(false));
    }

    #[test]
    fn levels_may_get_lost_but_not_all_of_them() {
        let blob = [7; 52];
        let mut k = keyboard(Fake { lose: (4..9).chain(10..16).collect(), ..Fake::default() });
        assert_eq!(k.feed(&[1; LEVELS]), Ok(true)); // nothing plays, nothing is sent
        assert_eq!(k.play(&blob, 100), Ok(true));
        assert_eq!(ops(&k), [32, 33, 34, PLAY]);
        for _ in 0..6 {
            assert_eq!(k.feed(&[1; LEVELS]), Ok(true)); // five lost ones, then an answer
        }
        assert_eq!(k.port.seen[9][12..], [1; LEVELS]);
        for _ in 0..5 {
            assert_eq!(k.feed(&[1; LEVELS]), Ok(true));
        }
        assert_eq!(k.feed(&[1; LEVELS]), Err(Fault::Lost));
    }

    #[test]
    fn a_picture_goes_whole() {
        let frame: Frame = std::array::from_fn(|i| [i as u8, 1, 2]);
        let mut k = keyboard(Fake { reject: vec![13], ..Fake::default() });
        assert_eq!(k.paint(&frame), Ok(()));
        let once: Vec<u8> = (1..=COMMIT).collect();
        assert_eq!(ops(&k), [once.clone(), once].concat());
        let sent: Vec<u8> = k.port.seen[14..27].iter().flat_map(|p| p[12..].to_vec()).collect();
        assert_eq!(&sent[..243], frame.as_flattened());
        assert_ne!(k.port.seen[0][10..12], k.port.seen[14][10..12]);
    }

    #[test]
    fn levels_for_a_keyboard_that_forgot() {
        for taken in [false, true] {
            let mut k = keyboard(Fake { reject: vec![4], taken, ..Fake::default() });
            assert_eq!(k.play(&[7; 52], 100), Ok(true));
            assert_eq!(k.feed(&[1; LEVELS]), Ok(!taken));
            assert_eq!(k.stage.is_some(), taken);
        }
    }

    #[test]
    fn silence_and_the_factory_firmware() {
        let mut k = keyboard(Fake { lose: (0..9).collect(), ..Fake::default() });
        assert_eq!(k.version(), Err(Fault::Lost));
        let mut k = keyboard(Fake { lose: vec![0], ..Fake::default() });
        let mut stock = request(VERSION, k.token.wrapping_add(0x9E37).to_le_bytes(), &[]);
        stock[3] = 5; // the brightness, as VIA asks for it
        k.port.answers.push_back(stock);
        assert_eq!(k.version(), Err(Fault::Stock));
    }

    fn step(desk: &mut Desk, k: &mut Keyboard<Fake>) -> Vec<Vec<u8>> {
        k.port.seen.clear();
        desk.look = Some(Instant::now());
        (desk.news.port, desk.news.version) = (Some("USB"), 10); // after a lost link it was found again
        desk.step(k, &|| [0; LEVELS], &|_| {}).unwrap();
        let ours = |p: &Packet| p[5..9] == PREFIX[5..];
        k.port.seen.iter().map(|p| if ours(p) { vec![p[9]] } else { p[..5].to_vec() }).collect()
    }

    const DARK: [u8; 6] = [0, 0, 7, 2, 30, 200];

    #[test]
    fn an_effect_turns_the_light_on_and_off_again() {
        let mut k = keyboard(Fake { light: DARK, ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Play(Scene { blob: vec![7; 52], dim: 100, pace: None }));
        step(&mut desk, &mut k);
        assert!(desk.news.playing);
        assert_eq!(k.port.light, [0, 9, 7, 2, 30, 200]);
        step(&mut desk, &mut k);
        desk.take(Order::Stop);
        assert_eq!(step(&mut desk, &mut k)[0], [DISABLE]);
        assert!(!desk.news.playing);
        assert_eq!(k.port.light, DARK);
        assert!(step(&mut desk, &mut k).is_empty());
    }

    #[test]
    fn a_stock_effect_takes_over_and_is_written_once() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 30, 200], mix: true, ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Paint(Box::new([[9; 3]; 81])));
        step(&mut desk, &mut k);
        assert!(desk.news.painted);
        let before = desk.news.clone();
        desk.take(Order::Paint(Box::new([[7; 3]; 81])));
        step(&mut desk, &mut k);
        assert_ne!(desk.news, before, "the window waits for a word about the second picture too");
        let light = Light { mode: 3, level: 5, speed: 4, hue: 30, saturation: 10 };
        desk.take(Order::Light(light));
        let sent = step(&mut desk, &mut k);
        assert_eq!(sent[0], [DISABLE]);
        assert_eq!(sent[5..], [vec![7, 3, 2, 3, 0], vec![7, 3, 3, 4, 0], vec![7, 3, 4, 30, 10], vec![STATUS], vec![MIX_OFF]]);
        assert_eq!((desk.news.light, desk.news.painted), (light, false));
        assert!(step(&mut desk, &mut k).is_empty(), "too early for the flash");
        desk.take(Order::Quit);
        assert_eq!(step(&mut desk, &mut k), [[9, 3, 0, 0, 0]]);
        assert!(step(&mut desk, &mut k).is_empty());
    }

    #[test]
    fn the_factory_firmware_gets_nothing_it_does_not_know() {
        let mut k = keyboard(Fake { stock: true, light: [0, 5, 7, 2, 30, 200], keys: vec![0; 384], ..Fake::default() });
        assert_eq!(k.version(), Err(Fault::Stock));
        let mut desk = desk();
        (desk.news.version, desk.news.stock) = (0, true);
        let picture = || Box::new([[9; 3]; 81]);
        let wishes = [
            Order::Paint(picture()), Order::Guest(Some(picture())), Order::Watch(true), Order::Slots, Order::Idle(3), Order::Stock,
            Order::Lamp(Some(vec![1; 52])), Order::Keep(vec![1; 52], 1), Order::Choose(2), Order::MixKeys, Order::Layout, Order::Level(4),
        ];
        wishes.into_iter().for_each(|order| desk.take(order));
        let light = Light { mode: 3, level: 5, speed: 4, hue: 30, saturation: 10 };
        desk.take(Order::Light(light));
        k.port.seen.clear();
        let heard = std::cell::RefCell::new(Vec::new());
        for _ in 0..4 {
            desk.step(&mut k, &|| [0; LEVELS], &|word| heard.borrow_mut().push(word)).unwrap();
        }
        assert!(!k.port.seen.is_empty() && k.port.seen.iter().all(|packet| packet[5..9] != PREFIX[5..]));
        assert_eq!((k.port.light[2], k.port.light[1]), (3, 4));
        assert_eq!((desk.news.painted, desk.news.playing, desk.news.guest), (false, false, false));
        let heard = heard.into_inner();
        assert_eq!(heard.iter().filter(|word| matches!(word, Word::Failed(_))).count(), 3);
        assert_eq!(heard.iter().filter(|word| matches!(word, Word::Layout(..))).count(), 1);
    }

    #[test]
    fn a_test_colour_covers_everything_for_a_while() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 30, 200], ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Paint(Box::new([[9; 3]; 81])));
        step(&mut desk, &mut k);
        desk.take(Order::Lamp(Some(vec![1; 52])));
        let sent = step(&mut desk, &mut k);
        assert_eq!(sent.last().unwrap()[0], PLAY, "{sent:?}");
        assert!(step(&mut desk, &mut k).is_empty(), "it is there already");
        desk.take(Order::Lamp(None));
        let sent = step(&mut desk, &mut k);
        assert_eq!(sent.last().unwrap()[0], COMMIT, "the colouring is back: {sent:?}");
        assert!(desk.news.painted);
        let mut k = keyboard(Fake { light: [0, 0, 0, 2, 30, 200], ..Fake::default() });
        desk.take(Order::Stop);
        desk.take(Order::Lamp(Some(vec![1; 52])));
        let heard = std::cell::RefCell::new(Vec::new());
        desk.look = Some(Instant::now());
        desk.step(&mut k, &|| [0; LEVELS], &|word| heard.borrow_mut().push(word)).unwrap();
        assert!(heard.borrow().iter().any(|word| matches!(word, Word::Unlit(note) if note.contains("выключена"))));
        assert!(desk.lamp.is_none());
    }

    /// All that the window hears until the memory is read
    fn hear(desk: &mut Desk, k: &mut Keyboard<Fake>) -> Vec<Word> {
        let heard = std::cell::RefCell::new(Vec::new());
        k.port.seen.clear();
        desk.news.version = 10;
        for _ in 0..6 {
            desk.look = Some(Instant::now());
            desk.step(k, &|| [0; LEVELS], &|word| heard.borrow_mut().push(word)).unwrap();
        }
        heard.into_inner()
    }

    #[test]
    fn mixes_are_kept_chosen_and_read() {
        let mut k = keyboard(Fake { light: DARK, ..Fake::default() });
        let mut desk = desk();
        let blob: Vec<u8> = (0..LONGEST).map(|i| (i * 7) as u8).collect();
        desk.take(Order::Play(Scene { blob: vec![7; 52], dim: 100, pace: None }));
        step(&mut desk, &mut k);
        desk.take(Order::Keep(blob.clone(), 3));
        let heard = hear(&mut desk, &mut k);
        let [Word::Kept(""), Word::Slots(slots)] = &heard[..] else { panic!("{}", heard.len()) };
        assert_eq!((slots[3].filled, slots[3].chosen, slots[3].blob.as_ref()), (true, true, Some(&blob)));
        assert_eq!(slots[0], Slot::default());
        assert_eq!((k.port.light[1], desk.news.playing, desk.news.mix), (9, false, true));
        assert_eq!(ops(&k).iter().filter(|op| **op == SLOT_READ).count(), 27);

        desk.take(Order::Choose(NOBODY));
        let heard = hear(&mut desk, &mut k);
        assert!(matches!(&heard[..], [Word::Chosen(""), Word::Slots(slots)] if !slots[3].chosen && slots[3].blob.is_some()));
        assert!(!ops(&k).contains(&SLOT_READ), "it is known already");
        assert!(!desk.news.mix);

        k.port.locked = true;
        desk.take(Order::Choose(3));
        assert!(matches!(hear(&mut desk, &mut k)[..], [Word::Chosen(UNSAVED), Word::Slots(_)]));
        desk.take(Order::Keep(vec![1; 52], 0));
        assert!(matches!(hear(&mut desk, &mut k)[..], [Word::Kept(UNSAVED), Word::Slots(_)]));
        desk.take(Order::Stock);
        assert!(step(&mut desk, &mut k).contains(&vec![MIX_OFF]));
        assert!(!desk.news.mix);
    }

    #[test]
    fn keys_with_another_job_keep_it() {
        let mut keys = vec![0; 384];
        for (n, code) in [0x1E, 1, 0x7E42, 0x4F, 0].into_iter().enumerate() {
            keys[192 + 2 * (16 + 1 + n) + 1] = code as u8;
            keys[192 + 2 * (16 + 1 + n)] = (code >> 8) as u8;
        }
        let mut k = keyboard(Fake { keys, ..Fake::default() });
        assert_eq!(k.mix_keys(), Ok(vec![4]));
        assert_eq!(k.keys(1).unwrap()[15..22], [0, 0x7E40, 0x7E41, 0x7E42, 0x4F, 0x7E44, 0]);
        assert_eq!(k.mix_keys(), Ok(vec![4]));
        let mut leds: Vec<u8> = MATRIX.into_iter().filter(|n| *n != 255).collect();
        leds.sort_unstable();
        assert!(leds.into_iter().eq(0..81));
    }

    #[test]
    fn a_key_is_written_only_when_it_is_as_expected() {
        let mut k = keyboard(Fake { keys: vec![0; 384], ..Fake::default() });
        let first = k.layout().unwrap();
        let writes = |k: &Keyboard<Fake>| k.port.seen.iter().filter(|p| p[0] == 5).count();
        let assign = |old, new, key| Request::Assign { layer: 1, key, old, new };
        assert!(k.change(assign(7, 8, 3)).unwrap().is_err());
        assert!(matches!(k.change(assign(0, 8, FN)).unwrap(), Err(LOCKED)));
        assert_eq!(writes(&k), 0);
        let Ok((after, Deed::Assigned(1, 3, 0))) = k.change(assign(0, 0x0106, 3)).unwrap() else { panic!("not written") };
        assert_eq!((after[1][3], after[0], writes(&k)), (0x0106, first[0], 1));
        let back = |expected| Request::Restore { layers: Box::new(first), expected: Box::new(expected) };
        assert!(k.change(back(first)).unwrap().is_err());
        assert!(k.change(back(after)).unwrap().is_ok_and(|(now, _)| now == first));
        assert_eq!(writes(&k), 2);
        // In the memory for the mixes nothing has changed, so they are not read again.
        let mut desk = desk();
        desk.news.version = 10;
        desk.take(Order::Layout);
        assert!(matches!(hear(&mut desk, &mut k)[..], [Word::Layout(..)]));
    }

    #[test]
    fn macros_go_before_their_keys() {
        let mut k = keyboard(Fake { keys: vec![0; 384], macros: vec![0; 512], ..Fake::default() });
        let mut store = macros::Store::default();
        store.items = vec![macros::Macro { steps: vec![macros::Step::Text("hi!".repeat(20))], ..macros::Macro::new(1, "a".into()) }];
        let (raw, codes) = (k.macros().unwrap().unwrap(), k.layout().unwrap());
        let plan = store.plan(&codes, &raw, |_, _| 0, macros::Wish::Assign(1, 0, 5)).unwrap();
        let after = k.write_macros(&plan).unwrap().unwrap();
        assert_eq!((after[0][5], k.macros().unwrap().unwrap()), (0x7702, plan.image.clone()));
        let writes: Vec<u8> = k.port.seen.iter().map(|p| p[0]).filter(|op| [5, 15].contains(op)).collect();
        assert_eq!((writes.len(), writes.last()), (22, Some(&5)));
        // Now the memory is another one than the plan has seen.
        assert!(k.write_macros(&plan).unwrap().is_err());
        assert_eq!(k.port.seen.iter().filter(|p| [5, 15].contains(&p[0])).count(), 22);
        store.done(plan).unwrap();
        assert!(!store.pending(&k.port.macros));
        let mut desk = desk();
        desk.news.version = 10;
        desk.take(Order::Macros);
        assert!(matches!(&hear(&mut desk, &mut k)[..], [Word::Macros(raw, _, None)] if *raw == k.port.macros));
    }

    #[test]
    fn a_picture_stays_when_the_program_ends() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 0, 0], ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Return(true));
        desk.take(Order::Paint(Box::new([[9; 3]; 81])));
        step(&mut desk, &mut k);
        desk.lost("gone"); // and back again: once more, unless a key has chosen something else
        assert_eq!(step(&mut desk, &mut k)[0], [STATUS]);
        assert!(desk.news.painted);
        desk.take(Order::Quit);
        assert!(step(&mut desk, &mut k).is_empty());
        desk.lost("gone");
        k.port.taken = true;
        step(&mut desk, &mut k);
        assert_eq!((desk.news.painted, desk.news.note), (false, TAKEN));
    }

    #[test]
    fn a_picture_comes_back_only_if_it_is_wished() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 0, 0], ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Paint(Box::new([[9; 3]; 81])));
        desk.lost("nobody there yet");
        step(&mut desk, &mut k);
        assert!(desk.news.painted, "it was never on the keyboard, so it still has to go there");
        desk.lost("gone");
        assert!(step(&mut desk, &mut k).is_empty());
        assert!(!desk.news.painted);
    }

    #[test]
    fn the_brightness_changes_while_an_effect_plays() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 0, 0], ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Play(Scene { blob: vec![7; 52], dim: 100, pace: None }));
        step(&mut desk, &mut k);
        desk.take(Order::Level(3));
        let sent = step(&mut desk, &mut k);
        assert!(sent.ends_with(&[vec![7, 3, 1, 3, 0]]), "{sent:?}");
        assert_eq!((desk.news.playing, desk.news.light.level, k.port.light), (true, 3, [0, 3, 7, 2, 0, 0]));
    }

    #[test]
    fn the_mirror_shows_the_leds() {
        let mut k = keyboard(Fake::default());
        let picture = k.mirror().unwrap();
        assert_eq!((picture.frame[0], picture.frame[80], picture.level, picture.mode), ([16; 3], [28; 3], 28, 28));
        assert_eq!(k.port.seen.len(), 13);
    }

    #[test]
    fn a_guest_leaves_everything_as_it_was() {
        let mut k = keyboard(Fake { light: DARK, ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Guest(Some(Box::new([[5; 3]; 81]))));
        step(&mut desk, &mut k);
        assert!(desk.news.guest && !desk.news.painted);
        assert_eq!(k.port.light[1], 9, "nobody sees a guest in the dark");
        assert!(step(&mut desk, &mut k).is_empty());
        desk.take(Order::Guest(None));
        assert_eq!(step(&mut desk, &mut k)[0], [DISABLE]);
        assert_eq!((k.port.light, desk.news.guest), (DARK, false));
        assert!(step(&mut desk, &mut k).is_empty());

        desk.take(Order::Paint(Box::new([[9; 3]; 81])));
        step(&mut desk, &mut k);
        desk.take(Order::Return(true));
        desk.take(Order::Guest(Some(Box::new([[5; 3]; 81]))));
        step(&mut desk, &mut k);
        desk.lost("gone"); // the guest goes while the keyboard is away
        desk.take(Order::Quit);
        let sent = step(&mut desk, &mut k);
        assert_eq!(sent.iter().filter(|packet| packet.len() == 1).count(), 14, "the whole picture");
        assert!(desk.news.painted);
    }

    #[test]
    fn an_effect_plays_on_after_a_guest() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 0, 0], ..Fake::default() });
        let mut desk = desk();
        desk.take(Order::Play(Scene { blob: vec![7; 52], dim: 100, pace: None }));
        step(&mut desk, &mut k);
        desk.take(Order::Guest(Some(Box::new([[5; 3]; 81]))));
        step(&mut desk, &mut k);
        assert!(desk.news.guest);
        desk.take(Order::Guest(None));
        assert!(!step(&mut desk, &mut k).is_empty() && desk.news.playing);
    }

    #[test]
    fn the_idle_time_is_written_once_and_only_when_new() {
        let mut k = keyboard(Fake { light: [0, 5, 7, 2, 0, 0], ..Fake::default() });
        let mut desk = desk();
        desk.news.idle = Some(1);
        for minutes in [2, 3, 4] {
            desk.take(Order::Idle(minutes));
            assert!(step(&mut desk, &mut k).is_empty());
        }
        desk.take(Order::Quit);
        assert_eq!(step(&mut desk, &mut k), [[IDLE]]);
        assert_eq!((k.port.seen[0][12], desk.news.idle), (4, Some(4)));
        desk.take(Order::Idle(4));
        assert!(step(&mut desk, &mut k).is_empty() && desk.idle.is_none());
    }

    /// Shows a guest for a moment and reads it back from the LEDs. Close Rainy Studio first.
    #[test]
    #[ignore = "needs the keyboard"]
    fn real_keyboard() {
        let mut api = HidApi::new().unwrap();
        let (mut k, port, version) = find(&mut api).unwrap();
        let before = k.light().unwrap();
        println!("{port} V{version:?} {before:?} {:?} idle {:?}", k.battery().unwrap(), k.idle().unwrap());
        let guest: Frame = std::array::from_fn(|i| if i % 2 == 0 { [200, 0, 0] } else { [0, 0, 200] });
        let mut desk = Desk { look: Some(Instant::now()), ..desk() };
        let mut go = |desk: &mut Desk| {
            desk.step(&mut k, &|| [0; LEVELS], &|_| {}).unwrap();
            std::thread::sleep(Duration::from_millis(300));
            k.mirror().unwrap().frame
        };
        desk.take(Order::Guest(Some(Box::new(guest))));
        let seen = go(&mut desk);
        desk.take(Order::Guest(None));
        let after = go(&mut desk);
        let same = |frame: &Frame| (0..81).filter(|i| frame[*i] == guest[*i]).count();
        println!("with the guest {} keys, after it {}; {:?} {:?}", same(&seen), same(&after), seen[0], after[0]);
        assert_eq!(k.light().unwrap(), before);
        assert!(same(&seen) > 75 && same(&after) < 40);

        // A mix of three layers, played from the RAM, against the same one in the preview.
        let red = crate::mix::Layer::alone(&crate::effects::SOLID, &crate::fx::Values { numbers: vec![], stops: vec![[250, 0, 0]] });
        let mut layers = vec![red.clone(), red.clone(), red];
        layers[0].keys = crate::paint::group(0);
        (layers[0].values.stops[0], layers[1].values.stops[0]) = ([0, 0, 250], [0, 250, 0]);
        layers[1].keys = crate::paint::group(1);
        let blob = crate::mix::pack(&layers, &[[0; 3]; 81], true).unwrap();
        let mut engine = crate::fx::Engine::new();
        engine.set(&blob);
        let wanted = engine.frame(0.03, &[], &[0; LEVELS]);
        desk.take(Order::Play(Scene { blob, dim: 100, pace: None }));
        let mut go = |desk: &mut Desk| {
            desk.step(&mut k, &|| [0; LEVELS], &|_| {}).unwrap();
            std::thread::sleep(Duration::from_millis(300));
            k.mirror().unwrap().frame
        };
        let seen = go(&mut desk);
        desk.take(Order::Stop);
        let after = go(&mut desk);
        let strongest = |c: &[u8; 3]| (0..3).max_by_key(|n| c[*n]).filter(|n| c[*n] > 20);
        let same = |frame: &Frame| (0..81).filter(|i| strongest(&frame[*i]) == strongest(&wanted[*i])).count();
        println!("the mix {} keys, after it {}; W {:?} left {:?} A1 {:?}", same(&seen), same(&after), seen[32], seen[78], seen[16]);
        assert!(same(&seen) == 81 && same(&after) < 60);
        assert_eq!(k.light().unwrap(), before);

        // Only read: what is stored there stays as it is.
        let started = Instant::now();
        for n in 0..SLOTS {
            let slot = k.slot(n, None).unwrap();
            println!("slot {n}: filled {} chosen {} {}", slot.filled, slot.chosen, slot.blob.map_or("-".into(), |b| crate::mix::title(&b)));
        }
        println!("read in {:?}", started.elapsed());
        let layout = k.layout().unwrap();
        assert_eq!(layout[0][FN], 0x5221);
        let mut keymap = crate::keys::Keymap::load();
        keymap.learn(layout, Deed::Read);
        for layer in 0..2 {
            keymap.layer = layer;
            for (key, (_, label)) in keymap.picture().into_iter().enumerate().filter(|(_, (_, label))| !label.is_empty()) {
                keymap.target = key;
                println!("{} [{label}]", keymap.heading().unwrap());
            }
        }
    }

    /// Only reads. The copy of the Python version tells what should be there.
    #[test]
    #[ignore = "needs the keyboard"]
    fn real_macros() {
        let mut api = HidApi::new().unwrap();
        let (mut k, port, _) = find(&mut api).unwrap();
        let started = Instant::now();
        let (raw, codes) = (k.macros().unwrap().unwrap(), k.layout().unwrap());
        println!("{port}, read in {:?}, last byte {}", started.elapsed(), raw[511]);
        let path = std::path::Path::new(&std::env::var("LOCALAPPDATA").unwrap()).join("RainyStudio").join("macros.json");
        let copy = std::env::temp_dir().join("rainy-macros-copy.json");
        std::fs::copy(path, &copy).unwrap();
        let mut store = macros::Store::open(copy);
        println!("conflict {:?}, pending {}, used {}", store.adopt(&raw), store.pending(&raw), store.used());
        for m in &store.items {
            println!("code {:?}, {} steps, keys {:?}", m.code, m.steps.len(), store.keys(m, Some(&codes)));
        }
    }
}
