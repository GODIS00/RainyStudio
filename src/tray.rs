//! The sign beside the clock and its menu. The menu is a window of ours: that of Windows
//! knows neither the colours nor the letters of the program.
use std::cell::{Cell, RefCell};
use std::rc::Rc;
use std::sync::atomic::{AtomicBool, Ordering};

use slint::winit_030::WinitWindowAccessor;
use slint::{ComponentHandle, LogicalSize, PhysicalPosition, Weak};
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, RECT, WPARAM};
use windows_sys::Win32::UI::WindowsAndMessaging::{WM_APP, WM_CONTEXTMENU, WM_RBUTTONUP};

use crate::effects::MIXES;
use crate::lang::tr;
use crate::{App, Studio, Theme, Tray, TrayLine, TrayMenu, dress, handle, list, mix, reveal, system};

const OPEN: i32 = 0;
const APPLY: i32 = 1;
const LIGHT: i32 = 2;
const MACROS: i32 = 3;
const LEAVE: i32 = 4;
/// These lines open a menu.
const MIXES_MENU: i32 = 5;
const PLACES_MENU: i32 = 6;
/// A mix: this times its kind, plus its number
const MIX: i32 = 1000;

const LINE: f32 = 34.0;
const EDGE: f32 = 6.0;

/// The right button was pressed on the sign.
static ASKED: AtomicBool = AtomicBool::new(false);

/// Listens to the hidden window Slint makes for the sign. Everything goes on to it.
unsafe extern "system" fn listen(window: HWND, message: u32, w: WPARAM, l: LPARAM, _: usize, _: usize) -> LRESULT {
    if message == WM_APP + 1 && w == 1 && [WM_RBUTTONUP, WM_CONTEXTMENU].contains(&(l as u32 & 0xFFFF)) {
        ASKED.store(true, Ordering::Relaxed);
    }
    // SAFETY: what came from Windows goes on as it is.
    unsafe { windows_sys::Win32::UI::Shell::DefSubclassProc(window, message, w, l) }
}

struct Menus {
    main: TrayMenu,
    side: TrayMenu,
    /// What the side menus hold: mixes, and those in the keyboard
    mixes: Vec<TrayLine>,
    places: Vec<TrayLine>,
}

pub struct Sign {
    tray: Tray,
    app: Weak<App>,
    menus: RefCell<Option<Rc<Menus>>>,
    /// The menu was in front already, so it goes when something else comes there.
    fronted: Cell<bool>,
    listens: Cell<bool>,
}

fn line(text: &str, id: i32) -> TrayLine {
    TrayLine { text: tr(text).into(), id, ..Default::default() }
}

fn height(lines: &[TrayLine]) -> f32 {
    2.0 * EDGE + lines.iter().map(|l| if l.line { LINE + 9.0 } else { LINE }).sum::<f32>()
}

/// Keeps a stretch inside the screen. start: where it wants to begin
fn fit(start: i32, size: i32, low: i32, high: i32) -> i32 {
    start.min(high - size).max(low)
}

/// Where a menu begins: above the mouse, as Windows does it, or below when there is no room
fn above(mouse: POINT, (width, height): (i32, i32), screen: RECT) -> (i32, i32) {
    let y = if mouse.y - height >= screen.top { mouse.y - height } else { mouse.y };
    (fit(mouse.x, width, screen.left, screen.right), fit(y, height, screen.top, screen.bottom))
}

/// Where a side menu begins: right of the main one, or left of it
fn beside(main: RECT, top: i32, (width, height): (i32, i32), screen: RECT) -> (i32, i32) {
    let x = if main.right + width <= screen.right { main.right } else { main.left - width };
    (fit(x, width, screen.left, screen.right), fit(top, height, screen.top, screen.bottom))
}

/// Fills a menu and gives it its size, in pixels of the screen.
fn fill(menu: &TrayMenu, lines: &[TrayLine], screen: RECT) -> (i32, i32) {
    menu.set_lines(list(lines.iter().cloned()));
    menu.set_open(-1);
    let total = height(lines);
    menu.set_total(total);
    menu.invoke_top();
    let scale = menu.window().scale_factor();
    let tall = total.min((screen.bottom - screen.top) as f32 / scale);
    let widths = lines.iter().map(|l| menu.invoke_measure(l.text.clone()) + if l.more { 58.0 } else { 40.0 });
    let wide = 2.0 * EDGE + widths.fold(120.0, f32::max).ceil();
    menu.window().set_size(LogicalSize::new(wide, tall));
    ((wide * scale).ceil() as i32, (tall * scale).ceil() as i32)
}

fn place(menu: &TrayMenu, (x, y): (i32, i32)) {
    menu.window().set_position(PhysicalPosition::new(x, y));
    if menu.show().is_err() {
        return;
    }
    menu.window().set_position(PhysicalPosition::new(x, y));
    let _ = menu.window().with_winit_window(|window| {
        use slint::winit_030::winit::platform::windows::WindowExtWindows;
        window.set_skip_taskbar(true);
    });
    if let Some(window) = handle(menu.window()) {
        system::round_corners(window);
    }
}

impl Sign {
    pub fn hang(app: &App) -> Result<Self, slint::PlatformError> {
        let tray = Tray::new()?;
        let window = app.as_weak();
        tray.on_open(move || reveal(&window.unwrap()));
        tray.show()?;
        Ok(Self { tray, app: app.as_weak(), menus: RefCell::default(), fronted: Cell::new(false), listens: Cell::new(false) })
    }

    /// Again and again: the hint, and the menu once somebody asks for it
    pub fn tick(&self, app: &App, me: &Studio) {
        let battery = app.get_battery_status();
        let told = app.get_energy().tray && !battery.is_empty();
        self.tray.set_state(if told { slint::format!("Rainy Studio · {battery}") } else { "Rainy Studio".into() });
        if !self.listens.get() {
            self.listens.set(system::sign().is_some_and(|window| system::listen(window, listen)));
        }
        if ASKED.swap(false, Ordering::Relaxed)
            && let Err(error) = self.open(app, me)
        {
            eprintln!("{error}");
        }
        let menus = self.menus.borrow().clone();
        if let Some(menus) = menus.filter(|menus| menus.main.window().is_visible()) {
            let ours = [&menus.main, &menus.side].into_iter().filter_map(|menu| handle(menu.window())).any(system::is_in_front);
            if self.fronted.replace(ours || self.fronted.get()) && !ours {
                close(&menus);
            }
        }
    }

    fn open(&self, app: &App, me: &Studio) -> Result<(), slint::PlatformError> {
        let old = self.menus.borrow().clone();
        if let Some(menus) = old {
            close(&menus);
        }
        let menus = Rc::new(menus(app, me)?);
        *self.menus.borrow_mut() = Some(menus.clone());
        self.fronted.set(false);
        let window = self.app.clone();
        let own = Rc::downgrade(&menus);
        let choose = move |id: i32| {
            if let (Some(app), Some(menus)) = (window.upgrade(), own.upgrade()) {
                close(&menus);
                act(&app, id);
            }
        };
        menus.main.on_chosen(choose.clone());
        menus.side.on_chosen(choose);
        for menu in [&menus.main, &menus.side] {
            let own = Rc::downgrade(&menus);
            menu.on_closed(move || {
                if let Some(menus) = own.upgrade() {
                    close(&menus);
                }
            });
        }
        let own = Rc::downgrade(&menus);
        menus.main.on_over(move |n, y| {
            if let Some(menus) = own.upgrade() {
                unfold(&menus, n, y);
            }
        });
        let (mouse, screen) = system::mouse();
        let lines = main_lines(!menus.places.is_empty(), me.macros.player.busy(), me.barred.0);
        let size = fill(&menus.main, &lines, screen);
        place(&menus.main, above(mouse, size, screen));
        if let Some(window) = handle(menus.main.window()) {
            system::to_front(window);
        }
        Ok(())
    }
}

/// locked: the factory firmware plays no mixes
fn main_lines(places: bool, macros: bool, locked: bool) -> Vec<TrayLine> {
    let mut lines = vec![line("Открыть редактор", OPEN), line("Применить профиль", APPLY)];
    lines.push(TrayLine { line: true, more: !locked, off: locked, ..line("Миксы", if locked { -1 } else { MIXES_MENU }) });
    if places {
        lines.push(TrayLine { more: true, ..line("Миксы в клавиатуре", PLACES_MENU) });
    }
    lines.push(line("Штатные эффекты", LIGHT));
    if macros {
        lines.push(line("Остановить макросы", MACROS));
    }
    lines.push(TrayLine { line: true, ..line("Выход", LEAVE) });
    lines
}

/// Made anew each time: mixes and the look change meanwhile.
fn menus(app: &App, me: &Studio) -> Result<Menus, slint::PlatformError> {
    let own = me.builder.presets.iter().enumerate().map(|(n, (name, _))| TrayLine { text: name.into(), ..line("", MIX + n as i32) });
    let mut mixes: Vec<TrayLine> = own.collect();
    let after = mixes.len();
    mixes.extend(MIXES.iter().enumerate().map(|(n, (name, _))| line(name, 2 * MIX + n as i32)));
    if after > 0 {
        mixes[after].line = true;
    }
    let slots = me.stored.iter().flatten().enumerate().filter(|_| app.get_online() && app.get_version() >= 9);
    let places = slots.filter_map(|(n, slot)| {
        Some(line(&format!("{}   {}", n + 1, mix::title(slot.blob.as_ref()?)), 3 * MIX + n as i32))
    });
    let menus = Menus { main: TrayMenu::new()?, side: TrayMenu::new()?, mixes, places: places.collect() };
    for menu in [&menus.main, &menus.side] {
        dress(&menu.global::<Theme>(), me.config.look, me.accent());
    }
    Ok(menus)
}

fn unfold(menus: &Menus, n: i32, y: f32) {
    use slint::Model;
    let Some(entry) = menus.main.get_lines().row_data(n as usize) else { return };
    let lines = match entry.id {
        MIXES_MENU => &menus.mixes,
        PLACES_MENU => &menus.places,
        _ => {
            menus.main.set_open(-1);
            let _ = menus.side.hide();
            return;
        }
    };
    if menus.main.get_open() == n {
        return;
    }
    menus.main.set_open(n);
    let Some(main) = handle(menus.main.window()).map(system::frame) else { return };
    let (_, screen) = system::mouse();
    let size = fill(&menus.side, lines, screen);
    let top = main.top + ((y - EDGE) * menus.main.window().scale_factor()) as i32;
    place(&menus.side, beside(main, top, size, screen));
}

fn close(menus: &Menus) {
    let _ = menus.side.hide();
    let _ = menus.main.hide();
}

fn act(app: &App, id: i32) {
    match id {
        OPEN => reveal(app),
        APPLY => app.invoke_apply(),
        LIGHT => app.invoke_own_light(),
        MACROS => app.invoke_stop_macros(),
        LEAVE if app.global::<crate::Machine>().get_busy() => {} // the firmware is being written
        LEAVE => drop(slint::quit_event_loop()),
        _ if id >= MIX => app.invoke_play_mix(id / MIX - 1, id % MIX),
        _ => {}
    }
}

/// For pictures: both menus as they look with everything in them
#[cfg(feature = "shot")]
pub fn picture(app: &App, me: &Studio) -> Vec<TrayMenu> {
    let menus = menus(app, me).expect("the menus");
    let screen = RECT { left: 0, top: 0, right: 2000, bottom: 1000 };
    fill(&menus.main, &main_lines(true, true, false), screen);
    menus.main.set_open(2);
    fill(&menus.side, &menus.mixes, screen);
    for menu in [&menus.main, &menus.side] {
        menu.show().expect("a window");
    }
    vec![menus.main, menus.side]
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: RECT = RECT { left: 0, top: 0, right: 1920, bottom: 1040 };

    #[test]
    fn the_menu_stays_on_the_screen() {
        assert_eq!(above(POINT { x: 1700, y: 1060 }, (190, 240), SCREEN), (1700, 800));
        assert_eq!(above(POINT { x: 1900, y: 1060 }, (190, 240), SCREEN), (1730, 800));
        // The bar of Windows is at the upper edge.
        assert_eq!(above(POINT { x: 1900, y: 20 }, (190, 240), SCREEN), (1730, 20));
        // Another screen, left of the first
        let left = RECT { left: -1280, top: 0, right: 0, bottom: 984 };
        assert_eq!(above(POINT { x: -30, y: 1000 }, (190, 240), left), (-190, 744));
    }

    #[test]
    fn the_side_menu_lies_beside_the_main_one() {
        let main = |left| RECT { left, top: 800, right: left + 190, bottom: 1040 };
        assert_eq!(beside(main(1200), 880, (200, 400), SCREEN), (1390, 640));
        assert_eq!(beside(main(1730), 880, (200, 100), SCREEN), (1530, 880));
    }

    #[test]
    fn numbers_name_the_kind_of_a_mix() {
        for (id, wanted) in [(MIX + 31, (0, 31)), (2 * MIX, (1, 0)), (3 * MIX + 4, (2, 4))] {
            assert_eq!((id / MIX - 1, id % MIX), wanted);
        }
    }
}
