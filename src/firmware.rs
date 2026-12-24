//! The firmware of the keyboard, over the cable only. Two images can be installed: the factory
//! V0111 and Rainy Studio V10, which is made from it with a patch. The factory image belongs to
//! the maker of the keyboard and is not given away here: it is taken out of the official updater.
//! The same steps and checks as in src/firmware/update.py of the Python version.
use std::io::Write;
use std::path::{Path, PathBuf};
use std::time::Duration;

use hidapi::{HidApi, HidDevice};
use sha2::{Digest, Sha256};

const PATCH: &[u8] = include_bytes!("../firmware/V0111-RainyStudio-v10.patch");
const MAGIC: &[u8] = b"RainyPatch1\n";
const STOCK_FILE: &str = "V0111-stock.bin";
const STOCK_SIZE: usize = 118_004;
const MAX_IMAGE: usize = 0x3F000;
const MAX_PATCH: usize = 3 * MAX_IMAGE;
const STOCK_SHA: &str = "1c50213601fb1520eead96d8d3a841fd6cfe006ef5d7da35463e5073ce9d7c41";
const V10_SHA: &str = "970d8648c74ac0915f00c5387152df6d3e326fc2bbb5afd7c76ceb8ed9ae29cb";
/// The factory image has not been given yet.
pub const MISSING: &str = "Сначала выбери файл с сайта Wobkey";
pub const SITE: &str = "https://www.wobkey.com/pages/rainy_75_support";
/// Checksums a keyboard may report, and what they are called. Anything else is left alone.
const KNOWN: [(&str, &str); 17] = [
    ("85e44b00", ""),
    ("6659f778", "V1"),
    ("60caba45", "V2"),
    ("4a4b7169", "V3"),
    ("3104f082", "V3"),
    ("1dfad194", "V4"),
    ("47422954", "V4"),
    ("57843a59", "V6"),
    ("d8615b09", "V7"),
    ("c9c6c46e", "V8"),
    ("2f71aaf1", "V8"),
    ("1f947630", "V8.1"),
    ("913041d0", "V9"),
    ("63c4a95c", "V9.1"),
    ("2ecb03ff", "V9.2"),
    ("2a239230", "V10"),
    ("db411892", "V5"),
];

type Report = [u8; 64];
pub type Crc = [u8; 4];

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Target {
    Ours,
    Stock,
}

/// What went wrong, for the user: words that have a translation, and details that need none
#[derive(Clone, Debug, PartialEq)]
pub struct Trouble {
    pub label: &'static str,
    pub rest: String,
}

fn trouble(label: &'static str, rest: impl Into<String>) -> Trouble {
    Trouble { label, rest: rest.into() }
}

fn usb() -> Trouble {
    trouble("Ошибка USB", " · Rainy 75 V0111 × 1")
}

fn damaged(rest: &str) -> Trouble {
    trouble("Повреждён образ прошивки", rest)
}

/// As the keyboard and the program show it: the last byte first
pub fn hex(crc: Crc) -> String {
    crc.iter().rev().map(|byte| format!("{byte:02x}")).collect()
}

fn sha(data: &[u8]) -> String {
    Sha256::digest(data).iter().map(|byte| format!("{byte:02x}")).collect()
}

/// The name of a known firmware. Empty: the factory one
pub fn known(crc: Crc) -> Option<&'static str> {
    let crc = hex(crc);
    KNOWN.iter().find(|(known, _)| *known == crc).map(|(_, name)| *name)
}

// -- images -------------------------------------------------------------------------------
fn store() -> Option<PathBuf> {
    std::env::var_os("LOCALAPPDATA").map(|folder| PathBuf::from(folder).join("RainyStudio").join("firmware"))
}

/// The factory image, if the user has given it
pub fn factory() -> Option<Vec<u8>> {
    let program = std::env::current_exe().ok().and_then(|exe| exe.parent().map(Path::to_owned));
    let own = program.into_iter().flat_map(|folder| [folder.clone(), folder.join("firmware")]);
    store().into_iter().chain(own).find_map(|folder| {
        let path = folder.join(STOCK_FILE);
        let fits = std::fs::metadata(&path).is_ok_and(|data| data.len() == STOCK_SIZE as u64);
        std::fs::read(path).ok().filter(|data| fits && sha(data) == STOCK_SHA)
    })
}

fn word(data: &[u8], at: usize) -> Option<usize> {
    let bytes = data.get(at..at.checked_add(4)?)?;
    Some(u32::from_le_bytes(bytes.try_into().ok()?) as usize)
}

/// The factory image inside a file: the official updater carries it as it is.
fn find(data: &[u8]) -> Option<&[u8]> {
    let starts = data.windows(4).enumerate().filter(|(at, sign)| *at >= 32 && *sign == b"KNLT").map(|(at, _)| at - 32);
    starts
        .filter(|start| word(data, start + 24) == Some(STOCK_SIZE))
        .filter_map(|start| data.get(start..start + STOCK_SIZE))
        .find(|image| sha(image) == STOCK_SHA)
}

/// Takes the factory image out of the official updater and keeps a copy.
pub fn adopt(path: &Path) -> Result<(), Trouble> {
    let failed = |error: std::io::Error| trouble("Не получилось прочитать файл", format!(" · {error}"));
    let small = std::fs::metadata(path).map_err(failed)?.len() < 1 << 26;
    let raw = if small { std::fs::read(path).map_err(failed)? } else { Vec::new() };
    let image = find(&raw).ok_or_else(|| trouble("В этом файле нет заводской V0111", ""))?;
    let unwritten = |error: std::io::Error| trouble("Ошибка записи", format!(" · {error}"));
    let folder = store().ok_or_else(|| trouble("Ошибка записи", ""))?;
    std::fs::create_dir_all(&folder).map_err(unwritten)?;
    let fresh = folder.join(format!("{STOCK_FILE}.{}", std::process::id()));
    let done = std::fs::File::create(&fresh)
        .and_then(|mut file| file.write_all(image).and_then(|()| file.sync_all()))
        .and_then(|()| std::fs::rename(&fresh, folder.join(STOCK_FILE)));
    if done.is_err() {
        let _ = std::fs::remove_file(&fresh);
    }
    done.map_err(unwritten)
}

/// The patch holds only the bytes this project wrote.
fn apply(stock: &[u8], patch: &[u8]) -> Result<Vec<u8>, Trouble> {
    let bad = || damaged("");
    let head = MAGIC.len();
    if !patch.starts_with(MAGIC) || patch.len() > MAX_PATCH || patch.get(head..head + 32) != Some(&Sha256::digest(stock)[..]) {
        return Err(bad());
    }
    let sum = patch.get(head + 32..head + 64).ok_or_else(bad)?;
    let body = miniz_oxide::inflate::decompress_to_vec_zlib_with_limit(&patch[head + 64..], MAX_PATCH).map_err(|_| bad())?;
    let (length, count) = word(&body, 0).zip(word(&body, 4)).ok_or_else(bad)?;
    if length == 0 || length > MAX_IMAGE {
        return Err(bad());
    }
    let mut image = stock.to_vec();
    image.resize(length, 0);
    let (mut at, mut end) = (8, 0);
    for _ in 0..count {
        let (offset, size) = word(&body, at).zip(word(&body, at + 4)).ok_or_else(bad)?;
        at += 8;
        if size == 0 || offset < end || size > length || offset > length - size {
            return Err(bad());
        }
        end = offset + size;
        image[offset..end].copy_from_slice(body.get(at..at + size).ok_or_else(bad)?);
        at += size;
    }
    if at == body.len() && Sha256::digest(&image)[..] == *sum { Ok(image) } else { Err(bad()) }
}

pub fn sum(data: &[u8]) -> Crc {
    [data[data.len() - 4], data[data.len() - 3], data[data.len() - 2], data[data.len() - 1]]
}

/// The whole image, checked in every way there is
pub fn image(target: Target) -> Result<Vec<u8>, Trouble> {
    let stock = factory().ok_or_else(|| trouble(MISSING, ""))?;
    let (data, wanted) = match target {
        Target::Stock => (stock, STOCK_SHA),
        Target::Ours => (apply(&stock, PATCH)?, V10_SHA),
    };
    let sound = sha(&data) == wanted
        && data.get(32..36) == Some(b"KNLT")
        && word(&data, 24) == Some(data.len())
        && data.len() % 16 == 4
        && !crc32fast::hash(&data[..data.len() - 4]) == u32::from_le_bytes(sum(&data));
    if sound { Ok(data) } else { Err(damaged("")) }
}

// -- the keyboard -------------------------------------------------------------------------
/// The part of the keyboard that takes firmware
pub trait Wire {
    fn send(&mut self, report: &Report) -> bool;
    /// Empty: no answer in time. None: the keyboard is gone.
    fn hear(&mut self, wait: Duration) -> Option<Vec<u8>>;
}

impl Wire for HidDevice {
    fn send(&mut self, report: &Report) -> bool {
        // The library says 0 when Windows was done at once.
        self.write(report).is_ok_and(|long| long == 0 || long >= report.len())
    }

    fn hear(&mut self, wait: Duration) -> Option<Vec<u8>> {
        let mut data = [0; 64];
        let long = self.read_timeout(&mut data, wait.as_millis() as i32).ok()?;
        Some(data[..long].to_vec())
    }
}

pub fn wired(api: &mut HidApi) -> Result<HidDevice, Trouble> {
    api.refresh_devices().map_err(|_| usb())?;
    let boards: Vec<_> = api
        .device_list()
        .filter(|d| {
            (d.vendor_id(), d.product_id(), d.usage_page(), d.usage()) == (0x320F, 0x5055, 0xFFEF, 0)
                && d.release_number() == 0x111
                && d.product_string() == Some("Rainy 75")
        })
        .collect();
    match boards.as_slice() {
        [board] => board.open_device(api).map_err(|_| usb()),
        _ => Err(usb()),
    }
}

fn report(head: &[&[u8]]) -> Report {
    let mut report = [0xFF; 64];
    let mut at = 0;
    for part in head {
        report[at..at + part.len()].copy_from_slice(part);
        at += part.len();
    }
    report
}

/// The checksum of the firmware that runs now
pub fn query(board: &mut impl Wire) -> Result<Crc, Trouble> {
    if !board.send(&report(&[&[5, 1, 0, 0]])) {
        return Err(usb());
    }
    let reply = board.hear(Duration::from_secs(2)).ok_or_else(usb)?;
    if reply.len() < 12 || reply[..8] != [5, 1, 8, 0, 0, 0, 0, 0] {
        return Err(usb());
    }
    Ok([reply[8], reply[9], reply[10], reply[11]])
}

fn segment(number: usize, block: &[u8]) -> [u8; 20] {
    let mut data = [0xFF; 20];
    data[..2].copy_from_slice(&(number as u16).to_le_bytes());
    data[2..2 + block.len()].copy_from_slice(block);
    let mut crc = 0xFFFF_u16;
    for byte in &data[..18] {
        crc ^= u16::from(*byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ if crc & 1 == 1 { 0xA001 } else { 0 };
        }
    }
    data[18..].copy_from_slice(&crc.to_le_bytes());
    data
}

/// "Begin", three segments at a time, "that was the last one"
fn packets(data: &[u8]) -> Vec<Vec<u8>> {
    let segments: Vec<_> = data.chunks(16).enumerate().map(|(n, block)| segment(n, block)).collect();
    let last = (segments.len() - 1) as u16;
    let end = [[2, 0xFF], last.to_le_bytes(), last.wrapping_neg().to_le_bytes()].concat();
    let middle = segments.chunks(3).map(|three| three.concat());
    std::iter::once(vec![1, 0xFF]).chain(middle).chain([end]).collect()
}

/// Writes the image. `now`: what the keyboard said before the user agreed. Ends well only when
/// the keyboard has started again and reports the new checksum.
pub fn update<W: Wire>(
    data: &[u8],
    now: Crc,
    mut open: impl FnMut() -> Result<W, Trouble>,
    progress: impl Fn(u8),
    pause: Duration,
) -> Result<(), Trouble> {
    let wanted = sum(data);
    let mut board = open()?;
    let current = query(&mut board)?;
    if current != now {
        return Err(usb());
    }
    if current == wanted {
        return Ok(());
    }
    if known(current).is_none() {
        return Err(trouble("Неизвестная прошивка", format!(" {}", hex(current))));
    }
    let stream = packets(data);
    let last = stream.len() - 1;
    for (n, packet) in stream.iter().enumerate() {
        let failed = |rest: &str| Err(trouble("Ошибка записи пакета", format!(" {n}{rest}")));
        if !board.send(&report(&[&[5, 2, packet.len() as u8, 0], packet])) {
            return failed("");
        }
        // After the last packet the keyboard may restart before it answers.
        let reply = match board.hear(Duration::from_secs(5)) {
            Some(reply) if !reply.is_empty() => reply,
            _ if n == last => break,
            _ => return failed(""),
        };
        if n % 25 == 0 {
            progress((n * 98 / stream.len()) as u8);
        }
        let words = || format!(": {}", reply.iter().take(12).map(|byte| format!("{byte:02x}")).collect::<String>());
        if reply.len() < 4 || reply[..2] != [5, 2] || usize::from(u16::from_le_bytes([reply[2], reply[3]])) > reply.len() - 4 {
            return failed(&words());
        }
        if reply[2..4] == [3, 0] && reply.get(5) == Some(&0xFF) && reply.get(6) != Some(&0) {
            return failed(&words());
        }
    }
    drop(board);
    for _ in 0..25 {
        std::thread::sleep(pause);
        if open().and_then(|mut board| query(&mut board)) == Ok(wanted) {
            return Ok(());
        }
    }
    Err(trouble("Не удалось подтвердить CRC", ""))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::rc::Rc;

    /// A keyboard that puts the image together from the packets
    #[derive(Default)]
    struct Board {
        crc: Crc,
        got: Vec<u8>,
        answer: Vec<u8>,
        packets: usize,
        /// Refuses this packet, or falls silent at it.
        refuse: Option<usize>,
        silent: Option<usize>,
        /// Keeps the old firmware after all.
        stubborn: bool,
        gone: bool,
    }

    #[derive(Clone)]
    struct Cable(Rc<RefCell<Board>>);

    impl Wire for Cable {
        fn send(&mut self, report: &Report) -> bool {
            let board = &mut *self.0.borrow_mut();
            assert_eq!(report[0], 5);
            if report[1] == 1 {
                board.answer = [&[5, 1, 8, 0, 0, 0, 0, 0][..], &board.crc, &[0; 52]].concat();
                return true;
            }
            let packet = &report[4..4 + usize::from(report[2])];
            let n = board.packets;
            board.packets += 1;
            board.answer = vec![5, 2, 3, 0, 2, 0xFF, u8::from(board.refuse == Some(n))];
            if board.silent == Some(n) {
                board.answer.clear();
            }
            match packet {
                [1, 0xFF] => board.got.clear(),
                [2, 0xFF, low, high, ..] if packet.len() == 6 => {
                    assert_eq!(usize::from(u16::from_le_bytes([*low, *high])) + 1, board.got.len() / 16);
                    board.gone = true;
                    if !board.stubborn {
                        // Its own length is the 25th to 28th byte.
                        let long = word(&board.got, 24).unwrap();
                        board.crc = sum(&board.got[..long]);
                    }
                }
                _ => {
                    for part in packet.chunks(20) {
                        let number = board.got.len() / 16;
                        assert_eq!(*part, segment(number, &part[2..18]));
                        board.got.extend_from_slice(&part[2..18]);
                    }
                }
            }
            true
        }

        fn hear(&mut self, _: Duration) -> Option<Vec<u8>> {
            let board = &mut *self.0.borrow_mut();
            (!std::mem::take(&mut board.gone)).then(|| std::mem::take(&mut board.answer))
        }
    }

    fn picture() -> Vec<u8> {
        let mut data: Vec<u8> = (0..1000_u32).map(|n| (n * 7) as u8).collect();
        data.resize(1012, 9);
        data[24..28].copy_from_slice(&1012_u32.to_le_bytes());
        data
    }

    const FACTORY: Crc = [0x00, 0x4B, 0xE4, 0x85];

    fn flash(board: Board) -> (Result<(), Trouble>, Rc<RefCell<Board>>, Vec<u8>) {
        let board = Rc::new(RefCell::new(board));
        let told = RefCell::new(Vec::new());
        let cable = board.clone();
        let done = update(&picture(), FACTORY, || Ok(Cable(cable.clone())), |n| told.borrow_mut().push(n), Duration::ZERO);
        (done, board, told.into_inner())
    }

    #[test]
    fn an_image_arrives_whole_and_is_checked() {
        let (done, board, told) = flash(Board { crc: FACTORY, ..Board::default() });
        assert_eq!(done, Ok(()));
        let board = board.borrow();
        assert_eq!(board.got[..1012], picture());
        assert!(board.got[1012..].iter().all(|byte| *byte == 0xFF));
        assert_eq!(told, [0]);
    }

    #[test]
    fn nothing_is_written_to_a_strange_keyboard() {
        let (done, board, _) = flash(Board { crc: [1, 2, 3, 4], ..Board::default() });
        assert_eq!((done, board.borrow().packets), (Err(usb()), 0), "another one than the user agreed to");
        let strange = Rc::new(RefCell::new(Board { crc: [1, 2, 3, 4], ..Board::default() }));
        let done = update(&picture(), [1, 2, 3, 4], || Ok(Cable(strange.clone())), |_| (), Duration::ZERO);
        assert_eq!(done.unwrap_err(), trouble("Неизвестная прошивка", " 04030201"));
        assert_eq!(strange.borrow().packets, 0);
        let ready = Rc::new(RefCell::new(Board { crc: FACTORY, ..Board::default() }));
        let mut same = picture();
        same[1008..].copy_from_slice(&FACTORY);
        assert_eq!(update(&same, FACTORY, || Ok(Cable(ready.clone())), |_| (), Duration::ZERO), Ok(()));
        assert_eq!(ready.borrow().packets, 0, "it is there already");
    }

    #[test]
    fn trouble_on_the_way_is_told() {
        let label = |board: Board| flash(Board { crc: FACTORY, ..board }).0.unwrap_err();
        assert_eq!(label(Board { refuse: Some(3), ..Board::default() }), trouble("Ошибка записи пакета", " 3: 0502030002ff01"));
        assert_eq!(label(Board { silent: Some(5), ..Board::default() }), trouble("Ошибка записи пакета", " 5"));
        assert_eq!(label(Board { stubborn: true, ..Board::default() }).label, "Не удалось подтвердить CRC");
    }

    #[test]
    fn damaged_patches_are_refused() {
        let stock = [7; 64];
        let body = |runs: &[(u32, &[u8])], long: u32| {
            let mut body = [long.to_le_bytes(), (runs.len() as u32).to_le_bytes()].concat();
            for (at, data) in runs {
                body.extend([at.to_le_bytes(), (data.len() as u32).to_le_bytes()].concat());
                body.extend_from_slice(data);
            }
            body
        };
        let pack = |body: &[u8], result: &[u8]| {
            let squeezed = miniz_oxide::deflate::compress_to_vec_zlib(body, 9);
            [MAGIC, &Sha256::digest(stock), &Sha256::digest(result), &squeezed].concat()
        };
        let mut wanted = stock.to_vec();
        wanted.resize(70, 0);
        wanted[2..4].copy_from_slice(&[1, 2]);
        wanted[68] = 5;
        let good = body(&[(2, &[1, 2]), (68, &[5])], 70);
        assert_eq!(apply(&stock, &pack(&good, &wanted)).unwrap(), wanted);
        assert!(apply(&[8; 64], &pack(&good, &wanted)).is_err(), "made for another file");
        assert!(apply(&stock, &pack(&good, &stock)).is_err());
        assert!(apply(&stock, &pack(&good[..good.len() - 1], &wanted)).is_err());
        assert!(apply(&stock, &pack(&[&good[..], &[0]].concat(), &wanted)).is_err());
        for runs in [&[(68, &[5][..]), (2, &[1, 2])][..], &[(69, &[5, 5])], &[(u32::MAX, &[5])], &[(2, &[])]] {
            assert!(apply(&stock, &pack(&body(runs, 70), &wanted)).is_err());
        }
        assert!(apply(&stock, &pack(&good, &wanted)[..90]).is_err());
        assert!(apply(&stock, b"").is_err());
    }

    /// The image of the maker is not in this folder, so this runs where the user has given it.
    #[test]
    fn our_image_is_the_one_python_makes() {
        let Some(stock) = factory() else { return };
        assert_eq!(known(sum(&stock)), Some(""));
        let ours = image(Target::Ours).unwrap();
        assert_eq!(hex(sum(&ours)), "2a239230");
        assert_eq!(known(sum(&ours)), Some("V10"));
        let updater = [&[1; 77][..], b"KNLT", &stock, &[2; 9]].concat();
        assert_eq!(find(&updater), Some(&stock[..]));
        assert_eq!(find(&updater[..5000]), None);
        if let Some(path) = std::env::var_os("RAINY_PACKETS") {
            let all: Vec<u8> = packets(&ours).concat();
            std::fs::write(path, all).unwrap();
        }
    }
}
