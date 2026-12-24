//! New versions from GitHub Releases. Nothing goes online unless the user presses the button or
//! switches the daily check on. A file is used only if its hash stands in SHA256SUMS.txt and that
//! list carries a signature made with the release key.
use std::ffi::c_void;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::os::windows::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use ed25519_dalek::{Signature, VerifyingKey};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use slint::{ComponentHandle, Global};
use windows_sys::Win32::Networking::WinHttp::*;

use crate::lang::{self, tr};
use crate::{App, Shared, Studio, Updates, VERSION, config, journal, notify, system};

const API: &str = "https://api.github.com/repos/GODIS00/RainyStudio/releases?per_page=10";
const PAGE: &str = "https://github.com/GODIS00/RainyStudio/releases";
const KEY: [u8; 32] = [
    0xa7, 0x04, 0x17, 0xd0, 0x30, 0x4b, 0x89, 0x47, 0x4c, 0x32, 0x25, 0x7c, 0x11, 0x0b, 0x94, 0x78, 0x49, 0x4a, 0x47, 0x00,
    0x3b, 0x72, 0x4e, 0x5f, 0xb9, 0x52, 0xae, 0x1b, 0xef, 0x1f, 0x0d, 0x19,
];
const SUMS: &str = "SHA256SUMS.txt";
const SIGNATURE: &str = "SHA256SUMS.txt.sig";
const DAY: u64 = 24 * 3600;
const LIMIT: usize = 200 << 20;
/// The question whether to start the installer
pub const INSTALL: i32 = 14;

/// What is remembered between two starts
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Memory {
    pub auto: bool,
    /// Seconds since 1970
    pub last: u64,
    /// The version the user has heard of
    pub told: String,
}

impl Memory {
    pub fn read(data: &Value) -> Self {
        let told = data["told"].as_str().unwrap_or_default().into();
        Self { auto: data["auto"] == true, last: data["last"].as_u64().unwrap_or(0), told }
    }

    pub fn json(&self) -> Value {
        json!({ "auto": self.auto, "last": self.last, "told": self.told })
    }
}

#[derive(Clone, Debug, PartialEq)]
struct Release {
    version: String,
    /// Names and addresses
    files: Vec<(String, String)>,
    notes: String,
}

#[derive(Debug, PartialEq)]
enum Failure {
    /// There is no signature, or the file itself is missing.
    Unsigned,
    /// The signature or the hash is wrong.
    Forged,
    Other(String),
}

impl From<String> for Failure {
    fn from(text: String) -> Self {
        Self::Other(text)
    }
}

impl From<std::io::Error> for Failure {
    fn from(error: std::io::Error) -> Self {
        Self::Other(error.to_string())
    }
}

enum News {
    Checked(Result<Option<Release>, String>),
    Moved(u8),
    Loaded(Result<(PathBuf, String), Failure>),
}

pub struct Updater {
    speaker: Sender<News>,
    words: Receiver<News>,
    release: Option<Release>,
    asked: bool,
    started: Instant,
    /// When the daily check looked at the clock last
    glance: Option<Instant>,
    /// A checked installer, and its hash
    ready: Option<(PathBuf, String)>,
    /// The words in the page, before the translation, and what follows them
    said: (&'static str, String),
}

// -- releases -----------------------------------------------------------------------------
/// "v0.9.2-beta" as something to compare. A final version beats its beta.
fn number(text: &str) -> Option<[u32; 5]> {
    let digits = |part: &str| {
        let good = (1..=9).contains(&part.len()) && part.bytes().all(|byte| byte.is_ascii_digit());
        part.parse().ok().filter(|_| good)
    };
    let text = text.strip_prefix('v').unwrap_or(text);
    let (version, stage) = text.split_once('-').map_or((text, None), |(version, stage)| (version, Some(stage)));
    let mut parts = version.split('.').map(digits);
    let (major, minor, fix) = (parts.next()??, parts.next()??, parts.next()??);
    if parts.next().is_some() {
        return None;
    }
    let (rank, revision) = match stage {
        None => (2, 1),
        Some(stage) => {
            let (name, revision) = stage.split_once('.').map_or((stage, Some(1)), |(name, n)| (name, digits(n)));
            (match name { "rc" => 1, "beta" => 0, _ => return None }, revision?)
        }
    };
    Some([major, minor, fix, rank, revision])
}

/// Stable builds stay on the stable channel. Beta builds may advance to RC and stable.
fn newest(releases: &Value, current: &str) -> Result<Option<Release>, String> {
    let strange = || "Invalid release metadata".to_owned();
    let installed = number(current).ok_or_else(strange)?;
    let mut best: Option<([u32; 5], Release)> = None;
    for item in releases.as_array().ok_or_else(strange)? {
        let Some((tag, rank)) = item["tag_name"].as_str().and_then(|tag| Some((tag, number(tag)?))) else { continue };
        let early = item["prerelease"] == true;
        let known = rank <= installed || best.as_ref().is_some_and(|(best, _)| rank <= *best);
        if item["draft"] == true || known || (installed[3] == 2 && (early || rank[3] != 2)) || (early && rank[3] == 2) {
            continue;
        }
        let assets = item["assets"].as_array().into_iter().flatten();
        let files = assets.filter_map(|a| Some((a["name"].as_str()?.to_owned(), a["browser_download_url"].as_str()?.to_owned())));
        let version = tag.strip_prefix('v').unwrap_or(tag).to_owned();
        let notes = item["body"].as_str().unwrap_or_default().to_owned();
        best = Some((rank, Release { version, files: files.collect(), notes }));
    }
    Ok(best.map(|(_, release)| release))
}

/// Release notes hold Russian, a line of dashes, English.
fn notes(text: &str, russian: bool) -> String {
    let text = text.replace("\r\n", "\n");
    let mut at = 0;
    for line in text.split_inclusive('\n') {
        let bare = line.trim_end_matches('\n');
        if at > 0 && bare.len() >= 3 && bare.bytes().all(|byte| byte == b'-') && line.ends_with('\n') {
            return if russian { &text[..at] } else { &text[at + line.len()..] }.trim().into();
        }
        at += line.len();
    }
    text.trim().into()
}

/// The hash of the file from the signed list. The name holds the version, so an old list with
/// its good signature does not pass for a new release.
fn expected(sums: &[u8], signature: &[u8], name: &str, key: &[u8; 32]) -> Result<String, Failure> {
    let text = std::str::from_utf8(signature).map_err(|_| Failure::Forged)?.trim();
    let bytes: Option<Vec<u8>> = (0..text.len()).step_by(2).map(|i| u8::from_str_radix(text.get(i..i + 2)?, 16).ok()).collect();
    let signature = bytes.and_then(|bytes| Signature::from_slice(&bytes).ok()).ok_or(Failure::Forged)?;
    let key = VerifyingKey::from_bytes(key).map_err(|_| Failure::Forged)?;
    key.verify_strict(sums, &signature).map_err(|_| Failure::Forged)?;
    let lines = std::str::from_utf8(sums).map_err(|_| Failure::Forged)?.lines();
    let good = |hash: &&str| hash.len() == 64 && hash.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f'));
    let mut hashes = lines.filter_map(|line| line.split_once("  ")).filter(|(_, file)| *file == name).map(|(hash, _)| hash);
    hashes.find(good).map(Into::into).ok_or(Failure::Forged)
}

fn installed() -> bool {
    std::env::current_exe().is_ok_and(|exe| exe.with_file_name("unins000.exe").exists())
}

fn wanted(version: &str) -> String {
    format!("RainyStudio-{version}-{}", if installed() { "setup.exe" } else { "portable.zip" })
}

/// What earlier updates left, nothing else
fn is_ours(name: &str) -> bool {
    name.starts_with("RainyStudio-") && ["-setup.exe", "-portable.zip", ".part"].iter().any(|end| name.ends_with(end))
}

fn hash(file: &mut impl Read) -> std::io::Result<String> {
    let (mut sum, mut part) = (Sha256::new(), vec![0; 1 << 16]);
    loop {
        match file.read(&mut part)? {
            0 => return Ok(sum.finalize().iter().map(|byte| format!("{byte:02x}")).collect()),
            long => sum.update(&part[..long]),
        }
    }
}

/// Returns the checked file and its hash.
fn download(release: &Release, folder: &Path, progress: &dyn Fn(u8)) -> Result<(PathBuf, String), Failure> {
    number(&release.version).ok_or_else(|| "Invalid version".to_owned())?;
    let name = wanted(&release.version);
    let find = |name: &str| release.files.iter().find(|(file, _)| file == name).map(|(_, url)| url.as_str());
    let (Some(file), Some(sums), Some(signature)) = (find(&name), find(SUMS), find(SIGNATURE)) else { return Err(Failure::Unsigned) };
    let value = expected(&fetch(sums, 65536)?, &fetch(signature, 1024)?, &name, &KEY)?;
    fs::create_dir_all(folder)?;
    let fresh = folder.join(format!("{name}.{}.part", std::process::id()));
    let done = (|| {
        let mut target = File::create(&fresh)?;
        load(file, LIMIT, progress, &mut target)?;
        target.sync_all()?;
        drop(target);
        if hash(&mut File::open(&fresh)?)? != value {
            return Err(Failure::Forged);
        }
        Ok(fs::rename(&fresh, folder.join(&name))?)
    })();
    if done.is_err() {
        let _ = fs::remove_file(&fresh);
    }
    done?;
    for old in fs::read_dir(folder)?.flatten() {
        let old_name = old.file_name().to_string_lossy().into_owned();
        if old_name != name && is_ours(&old_name) {
            let _ = fs::remove_file(old.path()); // an installer that still runs stays
        }
    }
    Ok((folder.join(name), value))
}

// -- the network --------------------------------------------------------------------------
struct Handle(*mut c_void);

impl Drop for Handle {
    fn drop(&mut self) {
        // SAFETY: the handle came from WinHTTP and is closed once.
        unsafe { WinHttpCloseHandle(self.0) };
    }
}

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

fn fetch(url: &str, limit: usize) -> Result<Vec<u8>, String> {
    let mut data = Vec::new();
    load(url, limit, &|_| (), &mut data)?;
    Ok(data)
}

/// Windows follows redirects, but never from https to http.
fn load(url: &str, limit: usize, progress: &dyn Fn(u8), target: &mut dyn Write) -> Result<(), String> {
    let rest = url.strip_prefix("https://").ok_or("Not https")?;
    let (host, path) = rest.split_at(rest.find('/').unwrap_or(rest.len()));
    if host.is_empty() || !host.bytes().all(|byte| byte.is_ascii_alphanumeric() || b".-".contains(&byte)) {
        return Err("Strange address".into());
    }
    let failed = |step: &str| format!("{step}: {}", std::io::Error::last_os_error());
    let open = |handle: *mut c_void, step: &str| if handle.is_null() { Err(failed(step)) } else { Ok(Handle(handle)) };
    // SAFETY: all texts end with a zero and outlive the calls, every handle is checked before it
    // is used, and WinHTTP gets the true sizes of the buffers.
    unsafe {
        let session = open(WinHttpOpen(wide("RainyStudio").as_ptr(), WINHTTP_ACCESS_TYPE_AUTOMATIC_PROXY, null(), null(), 0), "open")?;
        WinHttpSetTimeouts(session.0, 20_000, 20_000, 20_000, 20_000);
        let server = open(WinHttpConnect(session.0, wide(host).as_ptr(), 443, 0), "connect")?;
        let request = WinHttpOpenRequest(
            server.0, wide("GET").as_ptr(), wide(path).as_ptr(), null(), null(), null(), WINHTTP_FLAG_SECURE,
        );
        let request = open(request, "request")?;
        if WinHttpSendRequest(request.0, null(), 0, null(), 0, 0, 0) == 0 || WinHttpReceiveResponse(request.0, null_mut()) == 0 {
            return Err(failed("answer"));
        }
        let header = |which: u32| {
            let (mut value, mut size) = (0u32, 4u32);
            let there = WinHttpQueryHeaders(
                request.0, which | WINHTTP_QUERY_FLAG_NUMBER, null(), (&raw mut value).cast(), &mut size, null_mut(),
            );
            (there != 0).then_some(value as usize)
        };
        let status = header(WINHTTP_QUERY_STATUS_CODE).unwrap_or(0);
        if status != 200 {
            return Err(format!("HTTP {status}"));
        }
        let size = header(WINHTTP_QUERY_CONTENT_LENGTH).unwrap_or(0);
        let (mut got, mut part) = (0, vec![0u8; 1 << 16]);
        loop {
            let mut long = 0;
            if WinHttpReadData(request.0, part.as_mut_ptr().cast(), part.len() as u32, &mut long) == 0 {
                return Err(failed("read"));
            }
            if long == 0 {
                break;
            }
            got += long as usize;
            if got > limit {
                return Err("Too large".into());
            }
            target.write_all(&part[..long as usize]).map_err(|error| error.to_string())?;
            if size > 0 {
                progress((got as u64 * 100 / size as u64).min(99) as u8);
            }
        }
        if size > 0 && got != size { Err("Incomplete download".into()) } else { Ok(()) }
    }
}

// -- after the end ------------------------------------------------------------------------
/// The files with the settings, beside each other
fn keep_settings() -> std::io::Result<()> {
    let Some(home) = config::folder() else { return Ok(()) };
    let folder = home.join("backups").join(format!("before-update-from-{VERSION}"));
    fs::create_dir_all(&folder)?;
    for file in fs::read_dir(&home)?.flatten() {
        if file.path().extension().is_some_and(|end| end == "json") {
            fs::copy(file.path(), folder.join(file.file_name()))?;
        }
    }
    Ok(())
}

/// Starts the installer after the program has finished. Checked once more: the file has been
/// lying in a folder anybody may write to. Nobody can change it until it runs.
pub fn launch(path: &Path, value: &str) {
    const READ_ONLY: u32 = 1; // others may only read it
    let started = OpenOptions::new().read(true).share_mode(READ_ONLY).open(path).and_then(|mut file| {
        if hash(&mut file)? != value {
            return Err(std::io::Error::other("the installer changed after the download"));
        }
        std::process::Command::new(path).spawn().map(drop)
    });
    if let Err(error) = started {
        journal::error(&format!("Installer unavailable: {error}"));
    }
}

// -- the page -----------------------------------------------------------------------------
fn now() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |time| time.as_secs())
}

impl Updater {
    pub fn new() -> Self {
        let (speaker, words) = channel();
        let said = ("Rainy Studio", format!(" {VERSION}"));
        Self { speaker, words, release: None, asked: false, started: Instant::now(), glance: None, ready: None, said }
    }

    fn say(&mut self, app: &App, text: &'static str, tail: String) {
        self.said = (text, tail);
        self.show(app);
    }

    /// Also after the language has changed
    pub fn show(&self, app: &App) {
        let page = Updates::get(app);
        page.set_status(format!("{}{}", tr(self.said.0), self.said.1).into());
        page.set_notes(self.release.as_ref().map_or(String::new(), |release| notes(&release.notes, lang::index() == 0)).into());
        page.set_found(self.release.is_some());
    }

    pub fn take_installer(&mut self) -> Option<(PathBuf, String)> {
        self.ready.take()
    }
}

impl Studio {
    fn check_updates(&mut self, app: &App, asked: bool) {
        let page = Updates::get(app);
        if page.get_busy() {
            return;
        }
        page.set_busy(true);
        self.updater.asked = asked;
        if asked {
            self.updater.say(app, "Проверяю обновления…", String::new());
        }
        let speaker = self.updater.speaker.clone();
        thread::spawn(move || {
            let found = fetch(API, 4 << 20)
                .and_then(|data| serde_json::from_slice(&data).map_err(|error| error.to_string()))
                .and_then(|data| newest(&data, VERSION));
            let _ = speaker.send(News::Checked(found));
        });
    }

    fn load_update(&mut self, app: &App) {
        let page = Updates::get(app);
        let Some(release) = self.updater.release.clone().filter(|_| !page.get_busy()) else { return };
        page.set_busy(true);
        page.set_percent(0);
        page.set_loading(true);
        self.updater.say(app, "Скачиваю…", String::new());
        let speaker = self.updater.speaker.clone();
        thread::spawn(move || {
            let folder = config::folder().map(|folder| folder.join("updates")).ok_or(Failure::Other("no folder".into()));
            let done = folder.and_then(|folder| download(&release, &folder, &|percent| drop(speaker.send(News::Moved(percent)))));
            let _ = speaker.send(News::Loaded(done));
        });
    }

    fn learn_release(&mut self, app: &App, found: Result<Option<Release>, String>) {
        let release = match found {
            Ok(release) => release,
            Err(error) => {
                journal::info(&format!("No answer about updates: {error}"));
                if self.updater.asked {
                    self.updater.say(app, "Не удалось проверить обновления", String::new());
                }
                return;
            }
        };
        self.config.updates.last = now();
        self.updater.release = release;
        let Some(version) = self.updater.release.as_ref().map(|release| release.version.clone()) else {
            self.saving.restart();
            return self.updater.say(app, "Установлена последняя версия", format!(" · {VERSION}"));
        };
        self.updater.say(app, "Доступна версия", format!(" {version}"));
        if !self.updater.asked && self.config.updates.told != version {
            let message = format!("{} {version}", tr("Доступна версия"));
            notify(app, &message);
            system::message("Rainy Studio", &message, system::NIIF_INFO);
            self.config.updates.told = version;
        }
        self.saving.restart();
    }

    fn finish_update(&mut self, app: &App, done: Result<(PathBuf, String), Failure>) {
        let (path, value) = match done {
            Ok(done) => done,
            Err(failure) => {
                journal::error(&format!("Update not downloaded: {failure:?}"));
                let text = match failure {
                    Failure::Unsigned => "У этого выпуска нет подписи. Скачай его со страницы выпусков.",
                    Failure::Forged => "Подпись файла не совпала. Установка отменена.",
                    Failure::Other(_) => "Не удалось скачать обновление",
                };
                return self.updater.say(app, text, String::new());
            }
        };
        self.updater.say(app, "Файл скачан и проверен", String::new());
        if !installed() {
            if let Some(folder) = path.parent() {
                system::open_folder(folder);
            }
            return;
        }
        self.updater.ready = Some((path, value));
        let text = "Программа закроется и откроется установщик. Настройки сохранятся, их копия ляжет в папку backups.";
        app.set_question_text(tr(text).into());
        app.set_question(INSTALL);
    }

    /// The user has agreed to the installer. It starts when the program has ended.
    pub fn leave_for_update(&mut self, app: &App) {
        self.save();
        if let Err(problem) = keep_settings() {
            self.updater.ready = None;
            return self.updater.say(app, "Ошибка записи", format!(" · {problem}"));
        }
        self.updater.asked = true;
        self.leaving = true;
        let _ = slint::quit_event_loop();
    }

    /// Thirty times a second
    pub fn follow_updates(&mut self, app: &App) {
        while let Ok(news) = self.updater.words.try_recv() {
            let page = Updates::get(app);
            match news {
                News::Moved(percent) => page.set_percent(percent.into()),
                News::Checked(found) => {
                    page.set_busy(false);
                    self.learn_release(app, found);
                }
                News::Loaded(done) => {
                    page.set_busy(false);
                    page.set_loading(false);
                    self.finish_update(app, done);
                }
            }
        }
        let memory = &self.config.updates;
        let hour = self.updater.glance.is_none_or(|at| at.elapsed() > Duration::from_secs(3600));
        if memory.auto && hour && self.updater.started.elapsed() > Duration::from_secs(15) {
            self.updater.glance = Some(Instant::now());
            if now().checked_sub(memory.last).is_none_or(|passed| passed >= DAY) {
                self.check_updates(app, false);
            }
        }
    }
}

pub fn connect(app: &App, studio: &Shared) {
    let page = Updates::get(app);
    page.set_auto(studio.borrow().config.updates.auto);
    page.set_installed(installed());
    studio.borrow().updater.show(app);
    macro_rules! on {
        ($event:ident, |$app:ident, $me:ident $(, $arg:ident)*| $body:expr) => {{
            let (window, studio) = (app.as_weak(), studio.clone());
            page.$event(move |$($arg),*| {
                let ($app, $me) = (&window.unwrap(), &mut *studio.borrow_mut());
                $body
            });
        }};
    }
    on!(on_check, |app, me| me.check_updates(app, true));
    on!(on_load, |app, me| me.load_update(app));
    on!(on_switch, |app, me, on| {
        Updates::get(app).set_auto(on);
        me.config.updates.auto = on;
        me.updater.glance = None;
        me.saving.restart();
    });
    page.on_open_page(|| drop(system::start(PAGE)));
}

#[cfg(test)]
mod tests {
    use super::*;
    use ed25519_dalek::{Signer, SigningKey};

    #[test]
    fn versions_have_an_order() {
        let order = ["0.9.2-beta", "0.9.2-beta.2", "0.9.2-rc", "0.9.2", "v0.10.0", "1.2.0-beta", "1.2.0-beta.3", "1.2.0"];
        let numbers: Vec<_> = order.iter().map(|text| number(text).unwrap()).collect();
        assert!(numbers.is_sorted_by(|a, b| a < b));
        for bad in ["", "1.2", "1.2.3.4", "1.2.x", "1.2.3-alpha", "1.2.3-beta.", "1.2.3-", "+1.2.3", "1234567890.1.1", "vv1.2.3"] {
            assert_eq!(number(bad), None, "{bad}");
        }
    }

    #[test]
    fn the_right_release_is_chosen() {
        let release = |tag: &str, early: bool| json!({ "tag_name": tag, "prerelease": early, "assets": [{ "name": "a", "browser_download_url": "https://x/a" }, 5] });
        let all = json!([release("v1.1.0", false), release("v1.3.0-beta", true), release("v1.2.1", false), release("nonsense", false), 7]);
        let version = |current: &str| newest(&all, current).unwrap().map(|release| release.version);
        assert_eq!(version("1.2.0-beta").as_deref(), Some("1.3.0-beta"));
        assert_eq!(version("1.1.0").as_deref(), Some("1.2.1"), "stable stays stable");
        assert_eq!(version("1.3.0"), None);
        assert_eq!(newest(&all, "1.1.0").unwrap().unwrap().files, [("a".to_owned(), "https://x/a".to_owned())]);
        let mut draft = release("v9.0.0", false);
        draft["draft"] = true.into();
        assert_eq!(newest(&json!([draft]), "1.0.0"), Ok(None));
        assert!(newest(&json!({}), "1.0.0").is_err());
    }

    #[test]
    fn notes_come_in_two_languages() {
        let text = "Русский\r\n- раз\r\n\r\n-----\r\nEnglish\r\n";
        assert_eq!(notes(text, true), "Русский\n- раз");
        assert_eq!(notes(text, false), "English");
        assert_eq!(notes(" One ", true), "One");
    }

    #[test]
    fn only_the_signed_list_counts() {
        let key = SigningKey::from_bytes(&[7; 32]);
        let public = key.verifying_key().to_bytes();
        let value = "ab".repeat(32);
        let sums = format!("{}  other.zip\n{value}  mine.zip\nshort  bad.zip\n", "cd".repeat(32));
        let sign = |text: &str| key.sign(text.as_bytes()).to_bytes().iter().map(|byte| format!("{byte:02x}")).collect::<String>() + "\n";
        let good = sign(&sums);
        assert_eq!(expected(sums.as_bytes(), good.as_bytes(), "mine.zip", &public), Ok(value.clone()));
        for (sums, signature, name) in [
            (sums.as_str(), good.as_str(), "missing.zip"),
            (&sums, &good, "bad.zip"),
            (&sums.replace("ab", "ba"), &good, "mine.zip"),
            (&sums, &sign("else"), "mine.zip"),
            (&sums, "", "mine.zip"),
            (&sums, "zz", "mine.zip"),
            (&sums, "жж", "mine.zip"),
        ] {
            assert_eq!(expected(sums.as_bytes(), signature.as_bytes(), name, &public), Err(Failure::Forged));
        }
        assert_eq!(expected(sums.as_bytes(), good.as_bytes(), "mine.zip", &KEY), Err(Failure::Forged), "another key");
    }

    #[test]
    fn only_old_updates_are_cleared_away() {
        assert!(is_ours("RainyStudio-1.0.0-setup.exe") && is_ours("RainyStudio-1.0.0-portable.zip.77.part"));
        assert!(!is_ours("RainyStudio.exe") && !is_ours("photo.part") && !is_ours("notes.zip"));
        assert_eq!(hash(&mut &b"abc"[..]).unwrap(), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        for url in ["http://github.com/a", "https:///a", "https://a b/c", "ftp://x"] {
            assert!(fetch(url, 10).is_err());
        }
    }

    /// Goes online: cargo test real_releases -- --ignored --nocapture
    #[test]
    #[ignore = "needs the network"]
    fn real_releases() {
        let data: Value = serde_json::from_slice(&fetch(API, 4 << 20).unwrap()).unwrap();
        assert_eq!(newest(&data, "99.0.0"), Ok(None));
        let release = newest(&data, "0.0.1-beta").unwrap().unwrap();
        println!("{} {:?}", release.version, release.files.iter().map(|(name, _)| name).collect::<Vec<_>>());
        let find = |name: &str| release.files.iter().find(|(file, _)| file == name).map(|(_, url)| url.as_str());
        if let (Some(sums), Some(signature)) = (find(SUMS), find(SIGNATURE)) {
            let name = format!("RainyStudio-{}-portable.zip", release.version);
            let value = expected(&fetch(sums, 65536).unwrap(), &fetch(signature, 1024).unwrap(), &name, &KEY).unwrap();
            println!("{name} {value}");
        }
    }
}
