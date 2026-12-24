//! What the program asks of Windows: the look, the start with Windows, one window at a time.
use std::ffi::c_void;
use std::path::{Path, PathBuf};
use std::ptr::{null, null_mut};

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_ALREADY_EXISTS, ERROR_FILE_NOT_FOUND, GetLastError, HANDLE, LPARAM, LRESULT, POINT, RECT, SYSTEMTIME, WAIT_OBJECT_0, WPARAM,
};
pub use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::Globalization::{GetUserPreferredUILanguages, MUI_LANGUAGE_NAME};
use windows_sys::Win32::Graphics::Dwm::{DWMWA_WINDOW_CORNER_PREFERENCE, DWMWCP_ROUND, DwmSetWindowAttribute};
use windows_sys::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint};
use windows_sys::Win32::System::DataExchange::{CloseClipboard, EmptyClipboard, OpenClipboard, SetClipboardData};
use windows_sys::Win32::System::Memory::{GMEM_MOVEABLE, GlobalAlloc, GlobalLock, GlobalUnlock};
use windows_sys::Win32::System::Ole::CF_UNICODETEXT;
use windows_sys::Win32::System::Registry::{
    HKEY_CURRENT_USER, REG_SZ, RRF_RT_REG_DWORD, RRF_RT_REG_SZ, RegDeleteKeyValueW, RegGetValueW, RegSetKeyValueW,
};
use windows_sys::Wdk::System::SystemServices::RtlGetVersion;
use windows_sys::Win32::System::SystemInformation::{GetLocalTime, OSVERSIONINFOW};
use windows_sys::Win32::System::Threading::{
    CreateEventW, CreateMutexW, EVENT_MODIFY_STATE, GetCurrentProcessId, OpenEventW, OpenProcess,
    PROCESS_QUERY_LIMITED_INFORMATION, QueryFullProcessImageNameW, SetEvent, WaitForSingleObject,
};
use windows_sys::Win32::UI::Controls::Dialogs::{
    GetOpenFileNameW, GetSaveFileNameW, OFN_FILEMUSTEXIST, OFN_HIDEREADONLY, OFN_NOCHANGEDIR, OFN_OVERWRITEPROMPT,
    OPENFILENAMEW,
};
pub use windows_sys::Win32::UI::Shell::{NIIF_INFO, NIIF_WARNING};
use windows_sys::Win32::UI::Shell::{NIF_INFO, NIM_MODIFY, NOTIFYICONDATAW, SetWindowSubclass, ShellExecuteW, Shell_NotifyIconW};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    ASFW_ANY, AllowSetForegroundWindow, FindWindowExW, FindWindowW, GetCursorPos, GetForegroundWindow, GetWindowRect,
    GetWindowThreadProcessId,
    SW_RESTORE, SW_SHOWNORMAL, SetForegroundWindow, ShowWindow,
};

const NAME: &str = "RainyStudio";
const SUMMONS: &str = "RainyStudio.show";
const RUN: &str = r"Software\Microsoft\Windows\CurrentVersion\Run";
const LOOK: &str = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize";
/// Starts without the window.
pub const TRAY: &str = "--tray";

fn wide(text: &str) -> Vec<u16> {
    text.encode_utf16().chain([0]).collect()
}

/// Two windows would talk to the keyboard at once. The first one comes to the front instead.
pub fn already_running(title: &str) -> bool {
    let (name, summons, title) = (wide(NAME), wide(SUMMONS), wide(title));
    // SAFETY: the texts end with a zero and outlive the calls. The mutex is held until the
    // program ends, Windows closes it then.
    unsafe {
        CreateMutexW(null(), 0, name.as_ptr());
        if GetLastError() != ERROR_ALREADY_EXISTS {
            return false;
        }
        AllowSetForegroundWindow(ASFW_ANY);
        let event = OpenEventW(EVENT_MODIFY_STATE, 0, summons.as_ptr());
        if !event.is_null() {
            SetEvent(event); // it may sit in the tray, so it shows the window itself
            return true;
        }
        let window = FindWindowW(null(), title.as_ptr());
        if !window.is_null() {
            ShowWindow(window, SW_RESTORE);
            SetForegroundWindow(window);
        }
    }
    true
}

/// Another start of the program asks for the window through this.
pub struct Summons(HANDLE);

impl Summons {
    pub fn new() -> Self {
        // SAFETY: the name ends with a zero. The event lives as long as the program.
        Self(unsafe { CreateEventW(null(), 0, 0, wide(SUMMONS).as_ptr()) })
    }

    pub fn came(&self) -> bool {
        // SAFETY: the handle is ours and never closed. No waiting: the time is zero.
        !self.0.is_null() && unsafe { WaitForSingleObject(self.0, 0) } == WAIT_OBJECT_0
    }
}

/// Windows 11 rounds the corners of windows without a frame only when asked. 10 says no.
pub fn round_corners(window: HWND) {
    let round = DWMWCP_ROUND;
    // SAFETY: the pointer and the size belong to `round`.
    unsafe {
        DwmSetWindowAttribute(window, DWMWA_WINDOW_CORNER_PREFERENCE as u32, (&raw const round).cast(), size_of_val(&round) as u32);
    }
}

pub fn to_front(window: HWND) {
    // SAFETY: a dead window only makes the call fail.
    unsafe { SetForegroundWindow(window) };
}

/// The hidden window that Slint makes for our sign beside the clock
pub fn sign() -> Option<HWND> {
    let class = wide("SlintSystemTrayWindow");
    // SAFETY: the name ends with a zero, dead windows only make the calls fail.
    unsafe {
        let mut window = FindWindowExW(null_mut(), null_mut(), class.as_ptr(), null());
        while !window.is_null() && owner(window) != GetCurrentProcessId() {
            window = FindWindowExW(null_mut(), window, class.as_ptr(), null());
        }
        (!window.is_null()).then_some(window)
    }
}

/// `listener` hears what Windows tells the window first. Only for windows of this thread.
pub fn listen(window: HWND, listener: unsafe extern "system" fn(HWND, u32, WPARAM, LPARAM, usize, usize) -> LRESULT) -> bool {
    // SAFETY: the function lives as long as the program and passes everything on.
    unsafe { SetWindowSubclass(window, Some(listener), 1, 0) != 0 }
}

pub fn is_in_front(window: HWND) -> bool {
    // SAFETY: nothing is passed.
    unsafe { GetForegroundWindow() == window }
}

pub fn frame(window: HWND) -> RECT {
    let mut frame = RECT::default();
    // SAFETY: the pointer belongs to `frame`, a dead window leaves it at zero.
    unsafe { GetWindowRect(window, &mut frame) };
    frame
}

/// Where the mouse is, and the part of its screen that is free of the task bar
pub fn mouse() -> (POINT, RECT) {
    let mut at = POINT::default();
    let mut screen = MONITORINFO { cbSize: size_of::<MONITORINFO>() as u32, ..Default::default() };
    // SAFETY: the pointers belong to the two values above.
    unsafe {
        GetCursorPos(&mut at);
        GetMonitorInfoW(MonitorFromPoint(at, MONITOR_DEFAULTTONEAREST), &mut screen);
    }
    (at, screen.rcWork)
}

/// The time for the name of a file: 20261224-153000
pub fn stamp() -> String {
    let mut now = SYSTEMTIME::default();
    // SAFETY: the pointer belongs to `now`.
    unsafe { GetLocalTime(&mut now) };
    format!("{:04}{:02}{:02}-{:02}{:02}{:02}", now.wYear, now.wMonth, now.wDay, now.wHour, now.wMinute, now.wSecond)
}

/// The same for the journal: 2026-12-24 15:30:00
pub fn now() -> String {
    let stamp = stamp();
    let part = |from: usize, to: usize| &stamp[from..to];
    format!("{}-{}-{} {}:{}:{}", part(0, 4), part(4, 6), part(6, 8), part(9, 11), part(11, 13), part(13, 15))
}

/// The version of Windows: 10.0.26100
pub fn windows() -> String {
    let mut info = OSVERSIONINFOW { dwOSVersionInfoSize: size_of::<OSVERSIONINFOW>() as u32, ..Default::default() };
    // SAFETY: the size of `info` is set, as Windows asks for.
    unsafe { RtlGetVersion(&mut info) };
    format!("{}.{}.{}", info.dwMajorVersion, info.dwMinorVersion, info.dwBuildNumber)
}

/// Whether programs shall be light
pub fn light() -> bool {
    let (mut value, mut size) = (0u32, 4u32);
    // SAFETY: the pointers belong to the two numbers above.
    let error = unsafe {
        RegGetValueW(
            HKEY_CURRENT_USER,
            wide(LOOK).as_ptr(),
            wide("AppsUseLightTheme").as_ptr(),
            RRF_RT_REG_DWORD,
            null_mut(),
            (&raw mut value).cast::<c_void>(),
            &mut size,
        )
    };
    error == 0 && value != 0
}

fn command(tray: bool) -> Option<String> {
    let exe = std::env::current_exe().ok()?;
    Some(format!("\"{}\"{}{}", exe.display(), if tray { " " } else { "" }, if tray { TRAY } else { "" }))
}

/// 0: not started with Windows, 1: with the window, 2: in the tray
pub fn startup() -> i32 {
    let mut text = [0u16; 1024];
    let mut size = size_of_val(&text) as u32;
    // SAFETY: Windows writes at most `size` bytes into `text`.
    let error = unsafe {
        RegGetValueW(
            HKEY_CURRENT_USER,
            wide(RUN).as_ptr(),
            wide(NAME).as_ptr(),
            RRF_RT_REG_SZ,
            null_mut(),
            text.as_mut_ptr().cast(),
            &mut size,
        )
    };
    if error != 0 {
        return 0;
    }
    let text = String::from_utf16_lossy(&text[..(size as usize / 2).saturating_sub(1)]).to_lowercase();
    let same = |tray| command(tray).is_some_and(|command| command.to_lowercase() == text);
    if same(false) { 1 } else { i32::from(same(true)) * 2 }
}

pub fn set_startup(mode: i32) -> std::io::Result<()> {
    let (key, name) = (wide(RUN), wide(NAME));
    // SAFETY: the texts end with a zero, the size is the one of `text` in bytes.
    let result = unsafe {
        if mode == 0 {
            match RegDeleteKeyValueW(HKEY_CURRENT_USER, key.as_ptr(), name.as_ptr()) {
                ERROR_FILE_NOT_FOUND => 0, // it was off already
                other => other,
            }
        } else if let Some(text) = command(mode == 2).map(|text| wide(&text)) {
            let size = size_of_val(&text[..]) as u32;
            RegSetKeyValueW(HKEY_CURRENT_USER, key.as_ptr(), name.as_ptr(), REG_SZ, text.as_ptr().cast(), size)
        } else {
            ERROR_FILE_NOT_FOUND
        }
    };
    if result == 0 { Ok(()) } else { Err(std::io::Error::from_raw_os_error(result as i32)) }
}

pub fn open_folder(path: &Path) {
    let path = wide(&path.display().to_string());
    // SAFETY: both texts end with a zero and outlive the call.
    unsafe { ShellExecuteW(null_mut(), wide("explore").as_ptr(), path.as_ptr(), null(), null(), SW_SHOWNORMAL) };
}

/// Opens a page, or starts a program in its own folder.
pub fn start(target: &str) -> std::io::Result<()> {
    let folder = Path::new(target).parent().filter(|folder| folder.is_dir()).map(|folder| wide(&folder.display().to_string()));
    let folder = folder.as_ref().map_or(null(), |folder| folder.as_ptr());
    // SAFETY: all texts end with a zero and outlive the call.
    let done = unsafe { ShellExecuteW(null_mut(), null(), wide(target).as_ptr(), null(), folder, SW_SHOWNORMAL) };
    if done as isize > 32 { Ok(()) } else { Err(std::io::Error::last_os_error()) }
}

fn owner(window: HWND) -> u32 {
    let mut process = 0;
    // SAFETY: the pointer belongs to `process`, a dead window leaves it at zero.
    unsafe { GetWindowThreadProcessId(window, &mut process) };
    process
}

/// The file name of the program in front, in small letters. None: Windows does not tell.
pub fn program_in_front() -> Option<String> {
    let mut path = [0u16; 1024];
    let mut size = path.len() as u32;
    // SAFETY: Windows writes at most `size` letters into `path`, the handle is closed once.
    unsafe {
        let process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, owner(GetForegroundWindow()));
        if process.is_null() {
            return None;
        }
        let known = QueryFullProcessImageNameW(process, 0, path.as_mut_ptr(), &mut size) != 0;
        CloseHandle(process);
        if !known {
            return None;
        }
    }
    file_name(Path::new(&String::from_utf16_lossy(&path[..size as usize])))
}

pub fn file_name(path: &Path) -> Option<String> {
    Some(path.file_name()?.to_string_lossy().to_lowercase())
}

/// Windows 10 has no Segoe Fluent Icons; the older font has the same signs.
pub fn icon_font() -> &'static str {
    let fonts = std::env::var_os("WINDIR").map(|folder| Path::new(&folder).join("Fonts")).unwrap_or_default();
    if fonts.join("SegoeIcons.ttf").exists() { "Segoe Fluent Icons" } else { "Segoe MDL2 Assets" }
}

/// Puts the words onto the clipboard.
pub fn copy(text: &str) {
    let text = wide(text);
    // SAFETY: the memory is as long as the words, and belongs to Windows once it was taken.
    unsafe {
        if OpenClipboard(null_mut()) == 0 {
            return;
        }
        EmptyClipboard();
        let memory = GlobalAlloc(GMEM_MOVEABLE, 2 * text.len());
        let place = GlobalLock(memory).cast::<u16>();
        if !place.is_null() {
            place.copy_from_nonoverlapping(text.as_ptr(), text.len());
            GlobalUnlock(memory);
            SetClipboardData(CF_UNICODETEXT.into(), memory);
        }
        CloseClipboard();
    }
}

/// The languages of Windows, the wanted one first: "en-US"
pub fn languages() -> Vec<String> {
    let (mut count, mut size, mut text) = (0, 512, [0u16; 512]);
    // SAFETY: Windows gets the size of the text and writes no more.
    let fine = unsafe { GetUserPreferredUILanguages(MUI_LANGUAGE_NAME, &raw mut count, text.as_mut_ptr(), &raw mut size) } != 0;
    let names = text.split(|c| *c == 0).take_while(|name| fine && !name.is_empty());
    names.map(String::from_utf16_lossy).collect()
}

/// A message of Windows from our sign beside the clock. sign_of: NIIF_INFO or NIIF_WARNING
pub fn message(title: &str, text: &str, sign_of: u32) {
    // SAFETY: plain data for Windows: zeros are fine for all that is not set.
    unsafe {
        let Some(window) = sign() else { return }; // Slint gives the sign the number 1
        let mut data: NOTIFYICONDATAW = std::mem::zeroed();
        data.cbSize = size_of::<NOTIFYICONDATAW>() as u32;
        (data.hWnd, data.uID, data.uFlags, data.dwInfoFlags) = (window, 1, NIF_INFO, sign_of);
        let put = |to: &mut [u16], text: &str| {
            let room = to.len() - 1;
            to.iter_mut().zip(text.encode_utf16().take(room)).for_each(|(to, letter)| *to = letter);
        };
        let (mut head, mut info) = (data.szInfoTitle, data.szInfo);
        put(&mut head, title);
        put(&mut info, text);
        (data.szInfoTitle, data.szInfo) = (head, info);
        Shell_NotifyIconW(NIM_MODIFY, &data);
    }
}

/// Asks for a file and waits for the answer, so not on the thread of the window. `save`: the
/// name to begin with.
pub fn ask_file(filter: &str, save: Option<&str>) -> Option<PathBuf> {
    let mut path = [0u16; 2048];
    let clean = |c: char| if c.is_control() || "<>:\"/\\|?*".contains(c) { '_' } else { c };
    let start: Vec<u16> = save.unwrap_or("").chars().map(clean).collect::<String>().encode_utf16().take(200).collect();
    path[..start.len()].copy_from_slice(&start);
    // "Name\0*.ext\0\0", and the ending that is added when none is typed
    let filter: Vec<u16> = filter.split('|').flat_map(wide).chain([0]).collect();
    let ending = wide("rainy");
    // SAFETY: all texts end with a zero and outlive the call, Windows gets the size of `path`.
    let chosen = unsafe {
        let mut ask: OPENFILENAMEW = std::mem::zeroed();
        ask.lStructSize = size_of::<OPENFILENAMEW>() as u32;
        ask.lpstrFilter = filter.as_ptr();
        ask.lpstrFile = path.as_mut_ptr();
        ask.nMaxFile = path.len() as u32;
        ask.Flags = OFN_NOCHANGEDIR | OFN_HIDEREADONLY;
        if save.is_some() {
            ask.lpstrDefExt = ending.as_ptr();
            ask.Flags |= OFN_OVERWRITEPROMPT;
            GetSaveFileNameW(&mut ask)
        } else {
            ask.Flags |= OFN_FILEMUSTEXIST;
            GetOpenFileNameW(&mut ask)
        }
    };
    let end = path.iter().position(|letter| *letter == 0)?;
    (chosen != 0).then(|| PathBuf::from(String::from_utf16_lossy(&path[..end])))
}
