"""Rainy Studio desktop RGB editor."""

import ctypes
import os
import re
import sys
import time
from ctypes import wintypes
from pathlib import Path
from collections import deque
from threading import Condition, Thread

from PySide6.QtCore import QEvent, QLockFile, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

import journal
import looks
import protocol
from automation import Automation, RuleFrame, POWER_DEFAULTS
from version import VERSION
from configs import Transfer
from profiles import read_json
from languages import tr, localize, install_locale
from preferences import Preferences, finish_restart
from device import OFFLINE, Assistant
from native import EFFECTS
from macro_page import MacroPage
from pages import Effects, Hotkeys, KeysPage, segmented
from profiles import (
    COLORS,
    GROUPS,
    PRESETS,
    PROFILE,
    fade,
    initial,
    read_profile,
    validate,
    write_profile,
)
import theme
from glass import paint_shadows, shadow_shapes
from widgets import Keyboard, Picker, SmoothSlider, Strip, Thumbnail, logo, mark

STATE = PROFILE.with_name("studio.json")
HINTS = {
    "brush": "Проведи по клавишам, чтобы покрасить. Правая кнопка берёт цвет.",
    "select": "Выдели рамкой или удерживай Ctrl для отдельных клавиш. Esc снимает выделение.",
    "gradient": "Выбери два цвета справа. Проведи от начала к концу градиента.",
    "erase": "Проведи по клавишам, чтобы выключить их подсветку.",
}


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def windows_scheme():
    return QApplication.styleHints().colorScheme()


def startup_command(tray=True):
    suffix = " --tray" if tray else ""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"' + suffix
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pythonw if pythonw.exists() else sys.executable}" "{Path(__file__).resolve()}"' + suffix


def startup_mode():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command = winreg.QueryValueEx(key, "RainyStudio")[0].casefold()
    except OSError:
        return 0
    for mode in (1, 2):
        if command == startup_command(mode == 2).casefold():
            return mode
    return 0


def set_startup(enabled, tray=True):
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, "RainyStudio", 0, winreg.REG_SZ, startup_command(tray))
        else:
            try:
                winreg.DeleteValue(key, "RainyStudio")
            except FileNotFoundError:
                pass


def label(text, kind=""):
    view = QLabel(text)
    view.setObjectName(kind)
    return view


def button(text, slot, tip="", kind=""):
    view = QPushButton(text)
    view.setObjectName(kind)
    view.setCursor(Qt.CursorShape.PointingHandCursor)
    view.clicked.connect(lambda: slot())
    if tip:
        view.setToolTip(tip)
        view.setAccessibleName(tip)
    return view


def row(parent, spacing=8):
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    parent.addLayout(layout)
    return layout


class Connection(QObject):
    """Runs device jobs one by one on a worker thread.

    Reads are deduplicated, frames coalesce to the newest one, and writes that
    change keyboard memory (Fn, effects) are never dropped."""

    finished = Signal(str, object, object, object)
    FRAMES = ("send", "restore", "reset", "animate", "play")
    PERIOD = 1 / 30  # the keyboard glides between frames, more is wasted work

    def __init__(self, parent):
        super().__init__(parent)
        self.queue = deque()
        self.busy = False
        self.wake = Condition()
        Thread(target=self.worker, daemon=True).start()

    @property
    def running(self):
        return self.busy or bool(self.queue)

    def pictures(self):
        """Is there a picture on its way to the keyboard?"""
        with self.wake:
            return any(action in self.FRAMES for action, _ in self.queue)

    paused = False

    def submit(self, action, frame=None):
        with self.wake:
            if self.paused:
                return
            queued = [job[0] for job in self.queue]
            if action in ("probe", "settings", "fn", "macros") and action in queued:
                return
            if action == "rest" and (self.queue or self.busy):
                return
            if action in ("animate", "mirror", "play") and (self.queue or (action == "mirror" and self.busy)):
                return
            if action == "restore" and any(job in self.FRAMES for job in queued):
                return
            if action in self.FRAMES:
                # Only the newest picture matters. A probe is redundant next to it.
                self.queue = deque(
                    job for job in self.queue if job[0] not in (*self.FRAMES, "probe", "rest")
                )
            if action == "probe" and any(job in self.FRAMES for job in queued):
                return
            self.queue.append((action, frame))
            self.wake.notify()

    def worker(self):
        while True:
            with self.wake:
                while not self.queue:
                    self.wake.wait()
                action, frame = self.queue.popleft()
                self.busy = True
            started = time.monotonic()
            try:
                result = protocol.connect(action, frame)
                error = protocol.LINK.note or None
            except protocol.WriteFailed as exc:
                result = None
                error = str(exc)
                journal.LOG.warning("Configuration write failed: %s", action)
            except protocol.DisplayWarning as exc:
                result = (exc.label, True, True)
                error = str(exc)
            except (protocol.LinkError, OSError) as exc:
                result = None
                error = str(exc)
            except Exception as exc:
                # Keep the queue alive and release the UI after unexpected device errors.
                journal.LOG.exception("%s failed", action)
                result = None
                error = str(exc) or type(exc).__name__
            if action in ("animate", "mirror"):
                time.sleep(max(0.0, started + self.PERIOD - time.monotonic()))
            with self.wake:
                self.busy = False
            self.finished.emit(action, frame, result, error)


class Studio(QWidget):
    # The pages by their place in the stack. The first five have a tab.
    ANIMATIONS, PAINT, KEYS, MACROS, HOTKEYS, SETTINGS, ASSISTANT = range(7)

    def __init__(self):
        super().__init__()
        theme.install_font(QApplication.instance())
        self.setWindowFlags(
            Qt.Window | Qt.FramelessWindowHint | Qt.WindowSystemMenuHint
            | Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint
        )
        self.updating = False
        self.restart = None
        self.setObjectName("main")
        # The window itself holds the keyboard focus, not a search field.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setWindowTitle("Rainy Studio  ·  Rainy 75 Pro")
        self.setWindowIcon(logo())
        self.setMinimumSize(980, 630)
        screen = self.screen().availableGeometry()
        self.resize(min(1240, screen.width() - 32), min(744, screen.height() - 32))
        self.seed = theme.DEFAULT_SEED
        self.seed_auto = False
        self.look = "dark"  # a key of theme.LOOKS
        self.roles = theme.scheme(self.seed)
        theme.activate(self.roles)
        self.setStyleSheet(theme.stylesheet(self.roles))
        self.history = []
        self.future = []
        self.last_frame = None
        self.library = {}
        self.storage_ok = True
        self.online = False
        self.active = None
        self.last_port = None
        self.exiting = False
        self.quitting = False  # "Выход" from the tray: really quit
        self.tray_hint = False
        self.rules = {}
        self.power = POWER_DEFAULTS.copy()
        self.updates = {"auto": False, "last": 0, "told": ""}
        self.after_exit = None  # an installer to start when the program has finished
        self.retrying = False
        self.retry_timer = QTimer(self, singleShot=True, interval=3500)
        self.retry_timer.timeout.connect(self.retry)
        self.resume_effect = None  # PC effect to start again on the next launch
        self.glass = []
        self.backdrop = None  # background with the cards' shadows, painted once
        self.shapes = None
        self.shown_at = 0.0
        self.ambient_timer = QTimer(self, singleShot=True, interval=140)
        self.ambient_timer.timeout.connect(self.ambient_flush)
        self.link = journal.Link()
        self.connection = Connection(self)
        self.connection.finished.connect(self.received)
        self.live_timer = QTimer(self, singleShot=True, interval=280)
        self.live_timer.timeout.connect(self.send)
        self.monitor = QTimer(self, interval=12000)
        self.monitor.timeout.connect(self.probe)
        self.board = Keyboard(initial())
        self.board.edited.connect(self.edit)
        self.board.sampled.connect(self.color)
        self.board.selected.connect(self.selection_changed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)
        self.header(outer)
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)
        self.effects = Effects(self)
        self.pages.addWidget(self.effects)
        editor = QWidget()
        self.pages.addWidget(editor)
        self.fn = KeysPage(self)
        self.pages.addWidget(self.fn)
        self.macros = MacroPage(self)
        self.pages.addWidget(self.macros)
        middle = QHBoxLayout(editor)
        middle.setSpacing(10)
        middle.setContentsMargins(0, 0, 0, 0)
        column = QVBoxLayout()
        column.setSpacing(5)
        middle.addLayout(column, 1)
        self.tools(column)
        column.addWidget(self.board, 1)
        self.hint = label(HINTS["brush"], "muted")
        column.addWidget(self.hint)
        self.profiles(column)
        self.color_panel(middle)
        self.footer(outer)
        self.tray_setup()
        self.restore_state()
        QApplication.styleHints().colorSchemeChanged.connect(self.scheme_changed)
        self.color(self.board.inks[0])
        self.rebuild_profiles()
        self.selection_changed(0)
        self.buttons()
        self.hotkeys = Hotkeys(self)
        self.pages.addWidget(self.hotkeys)
        self.previous_page = self.ANIMATIONS
        self.transfer = Transfer(self)
        self.automation = Automation(self)
        self.settings_page = Preferences(self)
        self.pages.addWidget(self.settings_page)
        self.assistant = Assistant(self)
        self.pages.addWidget(self.assistant)
        self.setup_frame()
        self.setAcceptDrops(True)
        self.monitor.start()
        self.switch(self.ANIMATIONS)
        # Keys pressed on the real keyboard press in on every board on screen.
        self.press_release = {}
        self.press_timer = QTimer(self, interval=33)
        self.press_ticks = 0
        self.press_timer.timeout.connect(self.animate_presses)
        if self.isVisible():
            self.press_timer.start()
        if self.resume_effect:
            # The PC effect that was playing when the app was quit plays again.
            QTimer.singleShot(1800, self.resume)
        for key, callback in [
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+S", self.save_any),
            ("Ctrl+O", self.open_any),
            ("Ctrl+Return", self.primary),
            ("Escape", lambda: self.board.select([])),
            ("Delete", self.delete),
        ]:
            QShortcut(QKeySequence(key), self, activated=callback)
        from pages import no_key_focus

        localize(self)
        no_key_focus(self.effects)
        for widget in self.findChildren(QPushButton):
            if widget.objectName() in ("tab", "glyph", "primary", "segbtn", "chip", "segment", "text", "quiet"):
                widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def header(self, outer):
        top = row(outer, 6)
        self.mark = label("")
        self.mark.setPixmap(mark(self.windowIcon(), 22))
        top.addWidget(self.mark)
        self.brand = label("Rainy Studio", "brand")
        top.addWidget(self.brand)
        top.addStretch()
        # The sections sit on a floating card; the open one glows with the accent gradient.
        capsule = QFrame()
        capsule.setObjectName("tabbar")
        capsule.setFixedHeight(38)
        strip = QHBoxLayout(capsule)
        strip.setContentsMargins(3, 3, 3, 3)
        strip.setSpacing(2)
        self.tabs = QButtonGroup(self)
        for i, name in enumerate(("Анимации", "Раскраска", "Клавиши", "Макросы", "Сочетания")):
            tab = button(name, lambda n=i: self.switch(n), kind="tab")
            tab.setCheckable(True)
            self.tabs.addButton(tab, i)
            strip.addWidget(tab)
        top.addWidget(capsule)
        top.addStretch()
        from widgets import ConnectionBadge, BatteryBadge
        self.port = ConnectionBadge(tr("Проверяю связь…"))
        self.port.setProperty("offline", True)
        self.port.setToolTip("Устройство")
        self.port.clicked.connect(self.open_device)
        top.addWidget(self.port)
        self.battery_badge = BatteryBadge()
        self.battery_badge.clicked.connect(self.open_battery)
        self.battery_badge.hide()
        top.addWidget(self.battery_badge)
        top.addWidget(button("\ue72c", lambda: self.probe(True), "Проверить подключение", "glyph"))
        top.addWidget(button("\ue790", self.theme_menu, tr("Цвет акцента"), "glyph"))
        top.addWidget(button("\ue713", self.preferences, tr("Настройки"), "glyph"))
        controls = row(top, 0)
        self.minimize_button = button("\ue921", self.showMinimized, "Свернуть", "caption")
        self.maximize_button = button("\ue922", self.toggle_maximized, "Развернуть", "caption")
        self.close_button = button("\ue8bb", self.close, "Закрыть", "captionClose")
        for control in (self.minimize_button, self.maximize_button, self.close_button):
            control.setFixedSize(34, 32)
            control.setFocusPolicy(Qt.NoFocus)
            control.setCursor(Qt.ArrowCursor)
            controls.addWidget(control)

    def hasHeightForWidth(self):
        # A wrapping layout on a hidden page must not enlarge the restored window.
        return False

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.ActivationChange and hasattr(self, "press_timer"):
            self.effects.running()
        if event.type() == QEvent.WindowStateChange and hasattr(self, "maximize_button"):
            self.background_timers()
            maximized = self.isMaximized()
            tip = "Восстановить" if maximized else "Развернуть"
            self.maximize_button.setText("\ue923" if maximized else "\ue922")
            self.maximize_button.setToolTip(tr(tip))
            self.maximize_button.setAccessibleName(tip)

    def setup_frame(self):
        # Keep the native sizing and snapping behavior without the caption bar.
        hwnd = wintypes.HWND(int(self.winId()))
        user = ctypes.windll.user32
        style = user.GetWindowLongW(hwnd, -16)
        user.SetWindowLongW(hwnd, -16, style | 0x40000)  # WS_THICKFRAME
        user.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)  # SWP_FRAMECHANGED
        rounded = ctypes.c_int(2)  # DWMWCP_ROUND on Windows 11
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(rounded), ctypes.sizeof(rounded))

    def frame_hit(self, point):
        x, y = point.x(), point.y()
        if not self.isMaximized():
            # WM_NCHITTEST resize codes, including the four corners.
            left, right = x < 6, x >= self.width() - 6
            if y < 6:
                return 13 if left else 14 if right else 12
            if y >= self.height() - 6:
                return 16 if left else 17 if right else 15
            if left or right:
                return 10 if left else 11
        if y < self.pages.y() and isinstance(self.childAt(point), (QLabel, type(None))) \
                and self.childAt(point) is not self.port:
            return 2  # HTCAPTION: move the window by its logo or empty header space
        return 1  # HTCLIENT

    def open_battery(self):
        if not self.updating:
            if self.pages.currentIndex() != self.SETTINGS:
                self.switch(self.SETTINGS)
            self.settings_page.stack.setCurrentIndex(1)

    def open_device(self):
        """The connection badge: help when there is no keyboard, facts when there is."""
        if self.updating:
            return
        if self.port.property("offline") or self.active is None:
            self.switch(self.ASSISTANT)
        else:
            self.switch(self.SETTINGS)
            self.settings_page.stack.setCurrentIndex(5)

    def preferences(self):
        self.switch(self.previous_page if self.pages.currentIndex() == self.SETTINGS else self.SETTINGS)

    def lock_controls(self, locked):
        for widget in self.findChildren(QPushButton):
            if not self.pages.isAncestorOf(widget) and widget not in (self.minimize_button, self.maximize_button):
                widget.setEnabled(not locked)
        for shortcut in self.findChildren(QShortcut):
            shortcut.setEnabled(not locked and self.pages.currentIndex() < self.SETTINGS)

    def theme_menu(self):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QIcon, QPixmap

        menu = QMenu(self)
        for name, seed in theme.SEEDS.items():
            swatch = QPixmap(32, 32)
            swatch.fill(Qt.GlobalColor.transparent)
            with QPainter(swatch) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(Qt.PenStyle.NoPen)
                box = QRectF(2, 2, 28, 28)
                p.setBrush(theme.qbrush_gradient(theme.scheme(seed), box))
                p.drawRoundedRect(box, 9, 9)
            action = menu.addAction(QIcon(swatch), tr(name), lambda s=seed: self.set_seed(s, False))
            action.setCheckable(True)
            action.setChecked(not self.seed_auto and seed == self.seed)
        menu.addSeparator()
        auto = menu.addAction(tr("Как подсветка клавиатуры"), lambda: self.set_seed(None, True))
        auto.setCheckable(True)
        auto.setChecked(self.seed_auto)
        menu.addAction(tr("Свой цвет…"), self.custom_seed)
        menu.addSeparator()
        for look, name in theme.LOOKS.items():
            action = menu.addAction(tr(name), lambda value=look: self.set_look(value))
            action.setCheckable(True)
            action.setChecked(look == self.look)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def custom_seed(self):
        from PySide6.QtWidgets import QColorDialog

        value = QColorDialog.getColor(QColor(self.seed), self, tr("Цвет акцента"))
        if value.isValid():
            self.set_seed(value.name(), False)

    def set_seed(self, seed, auto):
        self.seed_auto = auto
        self.apply_theme(theme.dominant(self.board.colors) if auto else seed)
        self.settings_page.sync_accent()
        self.persist()

    def dark(self):
        """Is the dark look the one to show now?"""
        return windows_scheme() != Qt.ColorScheme.Light if self.look == "system" else self.look != "light"

    def set_look(self, look):
        self.look = look
        self.apply_theme(self.seed)
        self.settings_page.sync_accent()
        self.persist()

    def scheme_changed(self, *_):
        if self.look == "system":
            self.apply_theme(self.seed)

    def apply_theme(self, seed):
        """Material You: every colour of the app follows one seed colour."""
        roles = theme.scheme(seed, self.dark())
        self.seed = seed
        if roles == self.roles:
            return
        turned = roles["surface"] != self.roles["surface"]
        self.roles = roles
        theme.activate(roles)
        self.backdrop = None
        self.setStyleSheet(theme.stylesheet(roles))
        if turned:
            # What carries its colours with it instead of asking for them.
            self.mark.setPixmap(mark(self.windowIcon(), 22))
            self.color(self.board.inks[self.board.ink], False)
            self.effects.restyle()
            self.macros.restyle()
            for board in self.findChildren(Keyboard):
                board.release()
            if hasattr(self, "settings_page"):
                self.settings_page.restyle()
        for widget in self.findChildren(QWidget):
            widget.update()

    def switch(self, index):
        if self.updating:
            return
        previous = self.pages.currentIndex()
        if index >= self.SETTINGS:
            if previous < self.SETTINGS:
                self.previous_page = previous
            if index == self.SETTINGS and previous != self.SETTINGS:
                self.settings_page.stack.setCurrentIndex(0)
            self.tabs.setExclusive(False)
            for tab in self.tabs.buttons():
                tab.setChecked(False)
            self.tabs.setExclusive(True)
        else:
            self.tabs.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        for shortcut in self.findChildren(QShortcut):
            shortcut.setEnabled(index < self.SETTINGS)
        if previous != index and self.isVisible():
            from PySide6.QtCore import QPropertyAnimation
            from PySide6.QtWidgets import QGraphicsOpacityEffect
            page = self.pages.currentWidget()
            opacity = QGraphicsOpacityEffect(page)
            page.setGraphicsEffect(opacity)
            fade_in = QPropertyAnimation(opacity, b"opacity", opacity)
            fade_in.setDuration(145)
            fade_in.setStartValue(.45)
            fade_in.setEndValue(1.)
            fade_in.finished.connect(lambda: QTimer.singleShot(0, lambda: self.end_fade(page, opacity)))
            fade_in.start()
        self.ambient_from(self.current_board())
        self.apply.setVisible(index == self.PAINT)
        self.reset.setVisible(index == self.PAINT)
        if index == self.ANIMATIONS and not self.effects.dirty:
            self.native("settings")
        if index == self.KEYS:
            self.fn.macros_changed()
            self.native("fn")
        if index == self.MACROS:
            self.macros.refresh()
            self.native("macros")
        if index == self.HOTKEYS:
            self.hotkeys.refresh()

    def end_fade(self, page, opacity):
        if page.graphicsEffect() is opacity:
            page.setGraphicsEffect(None)

    def primary(self):
        index = self.pages.currentIndex()
        if index == self.ANIMATIONS:
            self.effects.send()
        elif index == self.PAINT:
            self.send()
        elif index == self.MACROS:
            self.macros.commit()
        elif index == self.HOTKEYS:
            self.hotkeys.save()

    # The second copy sends this to the first one and leaves.
    SHOW = ctypes.windll.user32.RegisterWindowMessageW("RainyStudio.Show")

    def nativeEvent(self, kind, message):
        msg = wintypes.MSG.from_address(int(message))
        if self.SHOW and msg.message == self.SHOW and hasattr(self, "automation"):
            QTimer.singleShot(0, self.reveal)
            return True, 0
        if msg.message == 0x218 and msg.wParam in (7, 18) and hasattr(self, "automation"):
            self.retry_timer.start(1400)
        if msg.message == 0x83:  # WM_NCCALCSIZE: paint right up to the frame
            return True, 0
        if msg.message == 0x84 and hasattr(self, "pages"):  # WM_NCHITTEST
            point = wintypes.POINT(ctypes.c_short(msg.lParam).value, ctypes.c_short(msg.lParam >> 16).value)
            ctypes.windll.user32.ScreenToClient(wintypes.HWND(msg.hWnd), ctypes.byref(point))
            scale = self.devicePixelRatioF()
            return True, self.frame_hit(QPoint(int(point.x / scale), int(point.y / scale)))
        if msg.message == 0xA3 and msg.wParam == 2:  # WM_NCLBUTTONDBLCLK
            self.toggle_maximized()
            return True, 0
        if msg.message == 0x312 and not getattr(self,"updating",False) and hasattr(self, "hotkeys"):
            ident = msg.wParam
            QTimer.singleShot(0, lambda: self.hotkeys.trigger(ident))
            return True, 0
        return super().nativeEvent(kind, message)

    def native(self, action, payload=None):
        if self.updating:
            return
        if action == "effects":
            self.live.setChecked(False)
            self.live_timer.stop()
        if action in ("assign", "restore_keys", "macros_write"):
            self.fn.busy(True)
        self.notify("Обмен с клавиатурой…")
        self.connection.submit(action, payload)

    def tools(self, column):
        bar = row(column, 6)
        self.modes = QButtonGroup(self)
        seg, buttons = segmented(
            [("Кисть", lambda: self.set_tool("brush")), ("Выделение", lambda: self.set_tool("select")),
             ("Градиент", lambda: self.set_tool("gradient")), ("Ластик", lambda: self.set_tool("erase"))]
        )
        for view in buttons:
            self.modes.addButton(view)
        buttons[0].setChecked(True)
        bar.addWidget(seg)
        bar.addStretch()
        self.back = button("\ue7a7", self.undo, "Отменить   Ctrl+Z", "glyph")
        self.forward = button("\ue7a6", self.redo, "Повторить   Ctrl+Y", "glyph")
        bar.addWidget(self.back)
        bar.addWidget(self.forward)
        select = row(column, 6)
        self.group_buttons = {}
        for name, ids in GROUPS.items():
            control = button(name, lambda group=ids: self.board.select(group),
                             tr("Выделить") + " " + tr(name), "small")
            self.group_buttons[name] = control
            select.addWidget(control)
        self.clear_selection = button(
            "Снять", lambda: self.board.select([]), "Снять выделение   Esc", "quiet"
        )
        select.addWidget(self.clear_selection)
        select.addStretch()
        self.fill = button(
            "Залить всё", lambda: self.paint_group(self.board.inks[self.board.ink]), kind="small"
        )
        select.addWidget(self.fill)

    def profiles(self, column):
        line = row(column)
        line.addWidget(label("Профили", "heading"))
        line.addStretch()
        line.addWidget(
            button("+  Сохранить", self.save_named, "Сохранить профиль   Ctrl+S", "quiet")
        )
        line.addWidget(button("\ue712", self.profile_menu, "Импорт, экспорт и удаление", "glyph"))
        self.scroll = Strip(Thumbnail.WIDTH + 6)
        line.addWidget(button("\ue76b", lambda: self.scroll_by(-1), "Предыдущие профили", "glyph"))
        line.addWidget(button("\ue76c", lambda: self.scroll_by(1), "Следующие профили", "glyph"))
        self.scroll.setFixedHeight(90)
        self.scroll.setWidgetResizable(True)
        column.addWidget(self.scroll)

    def scroll_by(self, step):
        self.scroll.move_by(step * self.scroll.step)

    def color_panel(self, middle):
        panel = QFrame()
        panel.setObjectName("card")
        panel.setFixedWidth(282)
        middle.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)
        line = row(layout)
        line.addWidget(label("Цвет", "heading"))
        line.addStretch()
        self.chips = []
        for index in range(2):
            view = button(
                "", lambda i=index: self.choose(i), ["Начальный цвет", "Конечный цвет"][index]
            )
            view.setFixedSize(40, 30)
            self.chips.append(view)
            line.addWidget(view)
        self.picker = Picker()
        self.picker.changed.connect(lambda value: self.color(value, False))
        layout.addWidget(self.picker, 1)
        line = row(layout)
        self.hex = QLineEdit()
        self.hex.setMaxLength(7)
        self.hex.setAccessibleName("Цвет HEX")
        self.hex.editingFinished.connect(self.use_hex)
        line.addWidget(self.hex, 1)
        line.addWidget(
            button(
                "\ue8c8",
                lambda: QApplication.clipboard().setText(self.hex.text()),
                "Скопировать HEX",
                "glyph",
            )
        )
        line.addWidget(button("RGB", self.rgb_dialog, "Ввести точные значения RGB", "small"))
        for start in (0, 6):
            palette = row(layout, 7)
            for c in COLORS[start : start + 6]:
                item = button("", lambda col=c: self.color(col), c.upper())
                item.setObjectName("paint")
                item.setFixedSize(33, 27)
                item.setStyleSheet(f"background:{c};")
                palette.addWidget(item)
        line = row(layout)
        line.addWidget(label("Яркость"))
        self.percent = label("100%", "muted")
        self.brightness = SmoothSlider()
        self.brightness.setRange(0, 100)
        self.brightness.setValue(100)
        self.brightness.setAccessibleName("Яркость профиля")
        self.brightness.valueChanged.connect(self.light)
        self.brightness.sliderReleased.connect(self.commit_light)
        self.light_timer = QTimer(self, singleShot=True, interval=350)
        self.light_timer.timeout.connect(self.commit_light)
        line.addWidget(self.brightness, 1)
        line.addWidget(self.percent)
        self.live = QCheckBox("Применять при рисовании")
        self.live.toggled.connect(self.live_changed)
        layout.addWidget(self.live)
        self.auto = QCheckBox("Возвращать после подключения")
        self.auto.setToolTip(
            "Пока приложение запущено, восстанавливает последний отправленный профиль, если клавиатура его сбросила."
        )
        layout.addWidget(self.auto)


    def footer(self, outer):
        line = row(outer, 14)
        self.status = label("Редактор доступен без подключения", "muted")
        self.status.setObjectName("muted")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        line.addWidget(self.status, 1)
        self.reset = button("Штатные эффекты", self.stock, "Вернуть эффекты клавиатуры")
        line.addWidget(self.reset)
        self.apply = button("Применить", self.send, "Применить   Ctrl+Enter", "primary")
        line.addWidget(self.apply)

    def tray_setup(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Rainy Studio")
        menu = QMenu(self)
        menu.aboutToShow.connect(self.tray_menu)
        self.tray.setContextMenu(menu)
        self.tray_menu()
        self.tray.activated.connect(
            lambda reason: (
                self.reveal()
                if reason
                in (
                    QSystemTrayIcon.ActivationReason.Trigger,
                    QSystemTrayIcon.ActivationReason.DoubleClick,
                )
                else None
            )
        )
        if self.tray.isSystemTrayAvailable():
            self.tray.show()

    stored = None  # the mixes in the keyboard (firmware V9): not asked for yet

    def tray_menu(self):
        """Made anew each time it opens: mixes and the language change meanwhile."""
        import mix
        from ready import MIXES

        def entry(where, name, *call):
            where.addAction(name.replace("&", "&&"), lambda checked=False: call[0](*call[1:]))

        menu = self.tray.contextMenu()
        for old in menu.findChildren(QMenu, options=Qt.FindDirectChildrenOnly):
            old.deleteLater()
        menu.clear()
        entry(menu, tr("Открыть редактор"), self.reveal)
        entry(menu, tr("Применить профиль"), self.send)
        menu.addSeparator()
        own = self.effects.layers.presets
        mine = menu.addMenu(tr("Миксы"))
        mine.setEnabled(not self.effects.locked)
        for name, items in own.items():
            entry(mine, name, self.play_mix, items)
        if own:
            mine.addSeparator()
        for name, items in MIXES.items():
            entry(mine, tr(name), self.play_mix, items)
        filled = [n for n, state in enumerate(self.stored or []) if state.get("blob")]
        if filled and self.online and protocol.LINK.streamer.version >= 9:
            kept = menu.addMenu(tr("Миксы в клавиатуре"))
            for n in filled:
                entry(kept, f"{n + 1}   {mix.title(self.stored[n].get('blob'))}", self.choose_mix, n)
        entry(menu, tr("Штатные эффекты"), self.stock)
        if self.macros.player.runs:
            entry(menu, tr("Остановить макросы"), self.macros.player.stop_all)
        menu.addSeparator()
        entry(menu, tr("Выход"), self.quit_app)

    def change_language(self, index):
        import languages

        previous = languages.TABLE.copy()
        languages.select_language(index)
        install_locale(QApplication.instance())
        reverse = localize(self, previous)
        for name, control in self.group_buttons.items():
            tip = tr("Выделить") + " " + tr(name)
            control.setToolTip(tip)
            control.setAccessibleName(tip)
        page = self.settings_page
        for i, key in enumerate(("Не запускать", "Открывать главное окно", "Запускать в трее")):
            page.startup.setItemText(i, tr(key))
        self.tray_menu()
        note = getattr(self.effects.board, "note", "")
        self.effects.board.note = tr(reverse.get(note, note))
        self.effects.retranslate()
        self.hotkeys.refresh()
        self.macros.retranslate()
        page.updates.retranslate()
        self.fn.searched(self.fn.search.text())
        if self.fn.codes:
            self.fn.redraw()
            self.fn.retarget()
        self.hint.setText(tr(HINTS[self.board.mode]))
        n = len(self.board.selection)
        self.fill.setText(tr("Залить выбор") + f" ({n})" if n else tr("Залить всё"))
        if self.port.property("offline"):
            self.port.setText(tr("○  Нет связи").removeprefix("○  "))
        if self.online:
            self.automation.present()
        self.notify(tr("Язык") + " · " + languages.LANGS[index])
        self.update()

    def setup_startup(self, combo):
        combo.setCurrentIndex(startup_mode())

        def change(mode):
            try:
                set_startup(mode != 0, mode == 2)
                self.notify("Автозапуск включён" if mode else "Автозапуск выключен")
            except OSError as error:
                combo.setCurrentIndex(startup_mode())
                self.notify(tr("Не удалось изменить автозапуск") + f" · {error}")

        combo.activated.connect(change)

    def quit_app(self):
        self.quitting = True
        self.close()

    def hide_to_tray(self):
        if self.tray.isVisible():
            self.hide()
        else:
            self.showMinimized()

    def reveal(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.probe()

    def notify(self, text):
        text = tr(text)
        if self.status.text() == text:
            return
        self.status.setTextFormat(Qt.PlainText)
        self.status.setText(text)
        self.status.setToolTip(text.replace("<", "&lt;"))

    def set_tool(self, mode):
        self.board.mode = mode
        self.hint.setText(tr(HINTS[mode]))
        if mode != "gradient":
            self.choose(0)

    def selection_changed(self, n):
        self.clear_selection.setEnabled(bool(n))
        self.fill.setText(tr("Залить выбор") + f" ({n})" if n else tr("Залить всё"))
        if n:
            self.notify(tr("Выбрано клавиш") + f" {n}/81")
        else:
            self.notify("Изменения сохраняются на этом ПК")

    def clear_group(self):
        if self.board.selection and not self.hex.hasFocus():
            self.board.apply_to(self.board.selection, "#000000")

    def paint_group(self, ink):
        self.board.apply_to(self.board.selection or range(81), ink)

    def choose(self, index):
        self.board.ink = index
        self.color(self.board.inks[index])

    def color(self, value, update_picker=True):
        self.board.inks[self.board.ink] = value
        if update_picker:
            self.picker.set_color(value)
        self.hex.setText(value.upper())
        for i, chip in enumerate(self.chips):
            edge = f"2px solid {theme.now['onSurface']}" if i == self.board.ink else f"1px solid {theme.now['outline']}"
            chip.setStyleSheet(f"background:{self.board.inks[i]};border:{edge};border-radius:8px;padding:0;")

    def use_hex(self):
        value = self.hex.text().strip().lstrip("#")
        if re.fullmatch("[a-fA-F0-9]{6}", value):
            self.color("#" + value.lower())
        else:
            self.color(self.board.inks[self.board.ink])
            self.notify("Введи шесть шестнадцатеричных цифр, например #7F9DFF")

    def rgb_dialog(self):
        from PySide6.QtWidgets import QColorDialog

        value = QColorDialog.getColor(QColor(self.board.inks[self.board.ink]), self, tr("Цвет клавиш"))
        if value.isValid():
            self.color(value.name())

    def light(self, value):
        self.board.brightness = value
        self.percent.setText(f"{value}%")
        self.board.update()
        if not self.brightness.isSliderDown():
            self.light_timer.start()

    def commit_light(self):
        self.light_timer.stop()
        self.edit(self.board.colors, self.brightness.value())

    def current(self):
        return self.board.colors.copy(), self.level

    def edit(self, colors, level=None):
        level = self.level if level is None else level
        if (colors, level) == self.current():
            return
        self.history.append(self.current())
        self.history = self.history[-100:]
        self.future.clear()
        self.display(colors, level)

    def display(self, colors, level):
        self.level = level
        self.board.colors = colors.copy()
        self.brightness.setValue(level)
        self.board.update()
        self.ambient_from(self.board)
        self.buttons()
        self.notify("Изменения в редакторе")
        self.persist()
        if self.live.isChecked():
            self.live_timer.start()

    def undo(self):
        if self.pages.currentIndex() == self.KEYS:
            self.fn.undo_layout()
            return
        if self.pages.currentIndex() == self.MACROS:
            self.macros.undo()
            return
        if self.pages.currentIndex() == self.ANIMATIONS:
            if self.building():
                self.effects.layers.undo()
            return
        if self.history:
            self.future.append(self.current())
            self.display(*self.history.pop())

    def building(self):
        """The constructor is on screen: the shortcuts are about its layers."""
        return self.pages.currentIndex() == self.ANIMATIONS and not self.effects.layers.isHidden()

    def delete(self):
        self.macros.remove_step() if self.pages.currentIndex() == self.MACROS else self.clear_group()

    def save_any(self):
        if self.pages.currentIndex() == self.MACROS:
            self.macros.commit()
            return
        self.effects.layers.save() if self.building() else self.save_named()

    def open_any(self):
        if self.pages.currentIndex() == self.MACROS:
            return
        self.effects.layers.open_menu() if self.building() else self.load_file()

    def redo(self):
        if self.pages.currentIndex() == self.MACROS:
            return
        if self.pages.currentIndex() == self.ANIMATIONS:
            if self.building():
                self.effects.layers.redo()
            return
        if self.future:
            self.history.append(self.current())
            self.display(*self.future.pop())

    def buttons(self):
        self.back.setEnabled(bool(self.history))
        self.forward.setEnabled(bool(self.future))
        # Always clickable: a click connects by itself if the keyboard was asleep.
        self.apply.setEnabled(True)
        self.reset.setEnabled(True)
        found = False
        for thumb in self.thumbs:
            same = not found and self.current() == self.entries[thumb.name]
            thumb.setChecked(same)
            if same:
                found = True

    def restore_state(self):
        self.level = 100
        try:
            if PROFILE.exists():
                self.board.colors = read_profile(PROFILE)
            if STATE.exists():
                data = read_json(STATE)
                if not isinstance(data, dict):
                    raise ValueError("Invalid settings")
                for name, (colors, level) in data["profiles"].items():
                    if 0 < len(name) <= 48 and name not in PRESETS and type(level) == int and 0 <= level <= 100:
                        self.library[name] = (validate(colors), level)
                self.level = max(0, min(100, int(data["brightness"])))
                self.brightness.setValue(self.level)
                self.auto.setChecked(bool(data.get("auto")))
                effects = data.get("pc")
                if isinstance(effects, dict) and data.get("pc_running") == "stack":
                    effects = {**effects, "blank": True}  # it is playing: keep it, whatever it is
                self.effects.set_cfg(effects)
                if data.get("theme") in list(theme.LOOKS):
                    self.look = data["theme"]
                    self.apply_theme(self.seed)
                if isinstance(data.get("gradient"), str) and QColor(data["gradient"]).isValid():
                    self.seed_auto = bool(data.get("accent_auto"))
                    self.apply_theme(data["gradient"] if data.get("flat") else theme.DEFAULT_SEED)
                power = data.get("power")
                if isinstance(power, dict):
                    for key, default in POWER_DEFAULTS.items():
                        v = power.get(key)
                        if type(v) is type(default) and (type(v) is bool or
                            (10 if key=="interval" else 0 if key.startswith("alert") else 1) <= v <= 100):
                            self.power[key] = v
                updates = data.get("updates")
                if isinstance(updates, dict):
                    self.updates.update({k: v for k, v in updates.items()
                                         if k in self.updates and type(v) is type(self.updates[k])})
                rules = data.get("rules")
                if isinstance(rules, dict):
                    self.rules = {k:v for k,v in rules.items() if k.endswith(".exe") and isinstance(v,str)}
                running = data.get("pc_running")
                if isinstance(running, str):
                    self.resume_effect = running
                if data.get("last"):
                    restored = bytes.fromhex(data["last"])
                    if len(restored) == 243:
                        self.last_frame = restored
            elif PROFILE.exists():
                self.library["Мой профиль"] = self.current()
                self.board.inks[0] = next(
                    (c for c in self.board.colors if c != "#000000"), self.board.inks[0]
                )
        except (ValueError, TypeError, KeyError, OSError, AttributeError, OverflowError) as error:
            self.storage_ok = False
            QMessageBox.warning(
                self,
                tr("Не удалось прочитать настройки"),
                tr(str(error)).replace("<", "&lt;") + "\n" + tr("Автосохранение отключено. Используй экспорт JSON."),
            )
        self.auto.toggled.connect(self.persist)

    def state_data(self):
        return {
            "profiles": self.library, "brightness": self.brightness.value(),
            "auto": self.auto.isChecked(), "rules": self.rules, "power": self.power,
            "last": self.last_frame.hex() if self.last_frame else None,
            "pc": self.effects.export_cfg(), "gradient": self.seed, "flat": True,
            "pc_running": self.running_effect(), "accent_auto": self.seed_auto,
            "updates": self.updates, "theme": self.look,
        }

    def persist(self):
        if not self.storage_ok:
            self.notify("Автосохранение отключено. Используй экспорт JSON.")
            return
        try:
            write_profile(PROFILE, self.board.colors)
            write_profile(STATE, self.state_data())
        except OSError as error:
            self.notify(tr("Ошибка записи") + f" · {error}")

    def rebuild_profiles(self):
        self.entries = {**self.library, **{name: (cs, 100) for name, cs in PRESETS.items()}}
        body = QWidget()
        body.setStyleSheet("background:transparent")
        box = QHBoxLayout(body)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.thumbs = []
        for name, (colors, level) in self.entries.items():
            thumb = Thumbnail(name, colors)
            thumb.clicked.connect(lambda checked=False, key=name: self.load_named(key))
            self.thumbs.append(thumb)
            box.addWidget(thumb)
        box.addStretch()
        self.scroll.setWidget(body)
        self.buttons()

    def load_named(self, name):
        self.board.select([])
        self.edit(*self.entries[name])
        self.buttons()

    def save_named(self):
        name, ok = QInputDialog.getText(self, tr("Сохранить профиль"), tr("Название профиля"))
        name = name.strip()
        if not ok or not name:
            return
        if name in PRESETS or len(name) > 48:
            QMessageBox.information(self, tr("Профиль"), tr("Выбери собственное название до 48 символов."))
            return
        if (
            name in self.library
            and QMessageBox.question(self, tr("Профиль"), tr("Заменить") + " «" + name.replace("<", "&lt;") + "»?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.library = {
            name: self.current(),
            **{k: v for k, v in self.library.items() if k != name},
        }
        self.rebuild_profiles()
        self.notify(tr("Файл сохранён") + f" · {name}")
        self.persist()

    def profile_menu(self):
        menu = QMenu(self)
        menu.addAction(tr("Импорт из JSON…"), self.load_file)
        menu.addAction(tr("Экспорт в JSON…"), self.export_file)
        menu.addSeparator()
        menu.addAction(tr("Импорт") + "  .rainy…", lambda: looks.load(self))
        menu.addAction(tr("Экспорт") + "  .rainy…", lambda: looks.save(self))
        if self.library:
            remove = menu.addMenu(tr("Удалить профиль"))
            for name in self.library:
                remove.addAction(name.replace("&", "&&"), lambda checked=False, n=name: self.remove_profile(n))
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def remove_profile(self, name):
        if (
            QMessageBox.question(self, tr("Удалить профиль"), tr("Удалить") + " «" + name.replace("<", "&lt;") + "»?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            == QMessageBox.StandardButton.Yes
        ):
            self.library.pop(name)
            self.rules = {exe: profile for exe, profile in self.rules.items() if profile != name}
            self.rebuild_profiles()
            self.automation.schedule()
            self.persist()

    def load_file(self):
        name, _ = QFileDialog.getOpenFileName(self, tr("Импорт профиля"), "", "Rainy Studio (*.json)")
        if name:
            try:
                colors = read_profile(Path(name))
                self.board.select([])
                self.edit(colors, 100)
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, tr("Ошибка чтения"), tr(str(exc)).replace("<", "&lt;"))

    def export_file(self):
        name, _ = QFileDialog.getSaveFileName(
            self, tr("Экспорт цветов"), "Rainy.json", "Rainy Studio (*.json)"
        )
        if name:
            try:
                path = Path(name)
                if path.suffix.lower() != ".json" or path.resolve().parent == PROFILE.parent.resolve():
                    raise ValueError(tr("Выбери другую папку и файл JSON"))
                write_profile(path, self.board.colors)
                self.notify("Палитра экспортирована без регулировки яркости")
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, tr("Ошибка записи"), tr(str(exc)).replace("<", "&lt;"))

    def update_port(self):
        value = tr(self.last_port)
        if not value:
            return
        self.ambient_from()  # the badge moves the tabs, their shadow goes along
        if not self.online:
            # Factory firmware: it answers, there is just nothing to steer.
            if not self.port.property("offline"):
                self.port.setText(value)
            return
        status = self.automation.status()
        self.battery_badge.display(self.automation.level,
                                   self.power["charging"] and self.automation.charging, status)
        self.battery_badge.setVisible(bool(status) and self.power["indicator"])
        self.settings_page.readout.setText(status or "—")
        if value != self.port.text():
            self.port.setText(value)

    def retry(self):
        if self.updating or self.exiting:
            return
        self.retrying = False
        self.retry_timer.stop()
        if self.automation.active in self.entries:
            self.connection.submit("send", RuleFrame(fade(*self.entries[self.automation.active])))
        elif self.effects.streaming:
            self.effects.running()
            self.effects.tick()
        else:
            self.probe()

    def probe(self, manual=False):
        if self.updating or self.exiting:
            return
        if self.retrying or self.automation.active:
            if manual:
                self.retry()
            elif self.automation.active in self.entries and not self.automation.resting:
                self.connection.submit("restore", RuleFrame(fade(*self.entries[self.automation.active])))
            return
        if self.effects.streaming or (self.automation.resting and not manual):
            return
        if manual:
            self.notify("Проверяю подключение…")
        if self.auto.isChecked() and self.last_frame is not None:
            self.connection.submit("restore", self.last_frame)
        else:
            self.connection.submit(
                "settings" if self.pages.currentIndex() == self.ANIMATIONS and not self.effects.dirty else "probe"
            )

    def send(self):
        self.resume_effect = None
        self.retrying = False
        self.effects.stop()
        self.live_timer.stop()
        self.commit_light()
        self.live_timer.stop()
        self.notify("Передаю профиль…")
        self.connection.submit("send", fade(*self.current()))

    def live_changed(self, enabled):
        if enabled:
            self.send()
        else:
            self.live_timer.stop()

    def ambient_from(self, board=None):
        """Cards may have moved: check their shadows soon."""
        if not self.ambient_timer.isActive():
            self.ambient_timer.start()

    def ambient_flush(self):
        if self.isVisible() and not self.isMinimized() and shadow_shapes(self) != self.shapes:
            self.backdrop = None
            self.update()

    def paintEvent(self, event):
        if self.backdrop is None:
            dpr = self.devicePixelRatioF()
            self.backdrop = QPixmap(self.size() * dpr)
            self.backdrop.setDevicePixelRatio(dpr)
            self.backdrop.fill(QColor(self.roles["surface"]))
            self.shapes = shadow_shapes(self)
            with QPainter(self.backdrop) as p:
                paint_shadows(p, self.shapes)
        with QPainter(self) as p:
            p.drawPixmap(0, 0, self.backdrop)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.brand.setVisible(self.width() >= 1020)
        self.backdrop = None
        QTimer.singleShot(0, lambda: self.ambient_from(self.current_board()))

    def current_board(self):
        boards = {self.ANIMATIONS: self.effects.board, self.KEYS: self.fn.board, self.MACROS: self.macros.board}
        return boards.get(self.pages.currentIndex(), self.board)

    def stock(self, mix_too=True):
        """Back to the keyboard's own lighting. mix_too: a stored mix goes off as well."""
        self.resume_effect = None
        self.retrying = False
        self.effects.stop()
        self.live.setChecked(False)
        self.live_timer.stop()
        self.notify("Включаю штатные эффекты…")
        self.connection.submit("reset", "stock" if mix_too else None)

    slots = None  # the open window of the stored mixes

    def keep_mix(self, blob, slot=0):
        """The constructor's mix moves into the keyboard and plays without the program."""
        if self.updating or self.exiting or self.transfer.writing:
            return
        self.resume_effect = None
        self.retrying = False
        self.effects.stop()
        self.live.setChecked(False)
        self.live_timer.stop()
        self.notify("Записываю микс в клавиатуру…")
        self.connection.submit("keep_mix", (blob, slot) if slot else blob)

    def taken(self, rule=False):
        """A mix key was pressed: the keyboard's own mix goes before the program."""
        self.automation.resting = False
        if rule:
            return
        self.resume_effect = None
        self.retrying = False
        self.effects.stop()
        self.live.setChecked(False)
        self.live_timer.stop()
        self.last_frame = None
        self.persist()
        self.notify("Микс выбран на клавиатуре")

    def choose_mix(self, n):
        """Plays a mix from the keyboard's memory, protocol.NOBODY = the stock effects."""
        if self.updating or self.exiting or self.transfer.writing:
            return
        self.resume_effect = None
        self.retrying = False
        self.effects.stop()
        self.live.setChecked(False)
        self.live_timer.stop()
        self.connection.submit("choose", n)

    def open_mix(self, items):
        """A mix from a file or a menu goes into the constructor. Ctrl+Z brings back what was there."""
        self.switch(0)
        self.effects.layers.show_items(items)
        if self.effects.locked:
            self.notify("Для отправки нужна прошивка Rainy Studio")
            return
        self.effects.select_mode(("pc", -1))
        self.effects.layer_view(True)
        self.effects.refresh()

    def play_mix(self, items):
        """The same, and the keyboard plays it."""
        if self.updating or self.exiting or self.transfer.writing:
            return
        effects = self.effects
        if effects.locked:
            self.notify("Для отправки нужна прошивка Rainy Studio")
            return
        effects.layers.show_items(items)
        self.resume_effect = None
        effects.select_mode(("pc", -1))
        if not effects.streaming:
            effects.send()

    def dragEnterEvent(self, event):
        if self.dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        path = self.dropped(event)
        if path:
            event.acceptProposedAction()
            QTimer.singleShot(0, lambda: looks.load(self, path))  # Explorer waits for this call to end

    @staticmethod
    def dropped(event):
        paths = [url.toLocalFile() for url in event.mimeData().urls()]
        return paths[0] if len(paths) == 1 and paths[0].lower().endswith(looks.SUFFIX) else None

    def circumstances(self):
        """For the journal: what the keyboard and its user were doing."""
        import fx

        level, seen = self.automation.level, fx.PRESSES.at
        return ", ".join((
            f"battery {'?' if level is None else level}",
            "cable power" if self.automation.powered else "no cable power",
            "effect " + (self.running_effect() or "-" if self.effects.streaming else "-"),
            f"last key {time.monotonic() - seen:.0f} s ago" if seen else "no key seen",
        ))

    def received(self, action, frame, result, error):
        if self.updating:
            return
        if protocol.LINK.news:
            self.link.note(protocol.LINK.news, self.circumstances())
        if action == "battery":
            self.automation.consume(result[2] if result and result[1] is not None else None)
            if self.exiting and not self.connection.running:
                self.close()
            return
        if result is not None and isinstance(result[2], str) and result[2] == protocol.TAKEN:
            self.taken(isinstance(frame, RuleFrame))
            result = (result[0], result[1], False)
            if action in ("rest", "lamp"):
                return
        if result is None and error == "Ошибка записи":
            if action == "idle":
                protocol.LINK.idle = None  # avoid retrying every second on a protected sector
            if self.slots is not None:
                self.slots.received(action, result, error)
            self.notify(error)
            if self.exiting and not self.connection.running:
                self.close()
            return
        if action == "slots" and result is not None and result[1] is not None:
            self.stored = result[2]
        if self.slots is not None:
            self.slots.received(action, result, error)
        elif action == "keep_mix" and result is not None:
            self.stored = None  # read again in a quiet moment
        if action in ("slots", "idle") and result is not None and result[1] is not None:
            if self.exiting and not self.connection.running:
                self.close()
            return
        if action == "inspect" or (action == "lamp" and result is not None):
            device = self.settings_page.device
            device.inspected(result) if action == "inspect" else device.lit(result)
            if self.exiting and not self.connection.running:
                self.close()
            return
        if action == "rest" and result is not None:
            # The keyboard is dark for a while. That is not a new state of it.
            if self.exiting and not self.connection.running:
                self.close()
            return
        if action == "restore_keys":
            self.transfer.writing = False
        if action == "fn" and self.transfer.pending:
            if result is None or not result[2] or self.exiting:
                self.fn.busy(False)
                if self.transfer.offline() and not self.exiting:
                    return
            else:
                self.fn.load(result[2])
                self.transfer.ready(result[2])
                return
        changed = False
        if action == "mirror":
            if self.exiting:
                if not self.connection.running:
                    self.close()
                return
            if result is None or result[1] is None:
                self.effects.offline(error)
            else:
                self.effects.show_mirror(result[2])
                self.effects.chain()
            if self.exiting and not self.connection.running:
                self.close()
            return
        if result is None:
            if action in ("assign", "restore_keys", "fn", "macros_write"):
                self.fn.busy(False)
            self.macros.lost(not self.port.property("offline"))
            self.fn.absent(OFFLINE)
            if action in ("assign", "restore_keys"):
                self.fn.undo_pending = False
            if (action in ("animate", "play") and self.effects.streaming) or isinstance(frame, RuleFrame):
                self.retrying = True
                self.effects.steered = None
                self.effects.timer.stop()
                self.effects.engine.idle()
                self.retry_timer.start()
            idle = time.monotonic() - self.automation.used_at if self.automation.rest_timer.isActive() else None
            self.stored = None
            self.link.lost(error, idle)
            self.port.setProperty("offline", True)
            self.port.style().unpolish(self.port)
            self.port.style().polish(self.port)
            self.port.setText(tr("○  Нет связи").removeprefix("○  "))
            self.ambient_from()
            self.online = False
            self.automation.clear()
            self.notify(error)
        else:
            port, active, changed = result
            self.link.found(port, f"{protocol.LINK.streamer.version}.{protocol.LINK.minor}".removesuffix(".0"))
            if self.port.property("offline"):
                self.port.setProperty("offline", False)
                self.port.update()
            if self.last_port != port or active is None:
                self.stored = None
            had_change = self.active != active or self.last_port != port
            self.last_port = port
            self.active = active
            was_online = self.online
            self.online = active is not None
            version = protocol.LINK.streamer.version
            # 0: the link has dropped behind this answer, so nothing new is known about the firmware.
            self.effects.lock(not self.online, self.online and (version < 10 if version else self.effects.old))
            if had_change or not was_online:
                self.automation.clear()
                self.automation.schedule()
                self.update_port()
                if action != "fn" and self.pages.currentIndex() == self.KEYS and not self.fn.codes:
                    self.connection.submit("fn")
                if action != "macros" and self.pages.currentIndex() == self.MACROS and self.macros.raw is None:
                    self.connection.submit("macros")
            if not self.online and action not in protocol.VIA_ACTIONS:
                # Factory firmware: its own effects and the layout, nothing of ours.
                if action in ("animate", "play"):
                    self.effects.stop()
                if action in ("animate", "play", "send", "keep_mix"):
                    self.notify("Для отправки нужна прошивка Rainy Studio")
                elif had_change or self.status.text() == tr("Проверяю подключение…"):
                    self.notify("Заводская прошивка: доступны штатные эффекты и раскладка")
            elif isinstance(frame, RuleFrame):
                self.notify(tr("Профиль") + " · " + str(self.automation.active or ""))
            elif action == "animate":
                if self.effects.streaming:
                    if self.effects.isVisible() and not self.isMinimized():
                        # Behind other windows the picture may be less smooth.
                        now = time.monotonic()
                        if self.isActiveWindow() or now - self.shown_at > 0.095:
                            self.shown_at = now
                            self.effects.show_frame(changed)
                    self.effects.chain()
                    self.notify(
                        "Анимация с ПК   ·   " + self.effects.title.text()
                        if active
                        else "Нужна прошивка Rainy Studio"
                    )
                    if self.last_frame:
                        self.last_frame = None
                        self.persist()
            elif action == "play":
                if self.effects.streaming and changed:
                    self.effects.played(frame)
                    self.notify("Играет в клавиатуре   ·   " + self.effects.title.text())
                    if self.last_frame:
                        self.last_frame = None
                        self.persist()
            elif action == "keep_mix":
                self.last_frame = None
                self.persist()
                self.notify(error or "Микс играет сам. Программу можно закрыть.")
            elif action == "choose":
                self.last_frame = None
                self.persist()
                self.notify("Микс из памяти клавиатуры" if protocol.LINK.mix else "Штатные эффекты включены")
            elif action == "mix_keys":
                self.fn.load(changed[0])
                self.notify("Назначение записано в клавиатуру и проверено")
            elif action in ("settings", "effects"):
                if action == "effects" or not self.effects.dirty:
                    self.effects.load(changed)
                if action == "effects":
                    self.last_frame = None
                    self.persist()
                self.notify(
                    "Rainy 75 Pro   ·   "
                    + (
                        "Пользовательская раскраска активна"
                        if active
                        else "Микс из памяти клавиатуры"
                        if protocol.LINK.mix
                        else "Штатный режим   ·   " + EFFECTS[changed[0]]
                    )
                )
            elif action == "color":
                self.notify("Цвет эффекта записан в клавиатуру")
            elif action == "level":
                self.notify(tr("Яркость клавиатуры") + f" {changed[1]}")
            elif action in ("macros", "macros_write"):
                self.fn.load(changed[1:])
                if action == "macros":
                    self.macros.loaded(changed[0])
                else:
                    self.macros.written(changed[0], frame)
                self.notify("Макросы записаны в клавиатуру и проверены" if action == "macros_write"
                            else "Макросы прочитаны с клавиатуры")
            elif action in ("fn", "assign", "restore_keys"):
                if action == "fn":
                    self.fn.load(changed)
                else:
                    self.fn.committed(changed, action, frame)
                self.notify(
                    {
                        "assign": "Назначение записано в клавиатуру и проверено",
                        "restore_keys": "Раскладка восстановлена",
                    }.get(action, "Раскладка прочитана с клавиатуры")
                )
            elif changed:
                if action == "reset":
                    self.last_frame = None
                    self.notify("Микс из памяти клавиатуры" if protocol.LINK.mix else "Штатные эффекты включены")
                elif action == "restore":
                    self.notify("Связь восстановлена, последний профиль возвращён")
                else:
                    self.last_frame = frame
                    if self.seed_auto:
                        self.apply_theme(theme.dominant(self.board.colors))
                    self.notify(
                        "Цвета применены"
                        if frame == fade(*self.current())
                        else "В редакторе есть новые изменения"
                    )
                self.persist()
                if error:
                    self.notify(error)
            elif had_change or not was_online or self.status.text() == tr("Проверяю подключение…"):
                self.notify(
                    "Клавиатура подключена   ·   "
                    + ("Свой профиль" if active else "Штатные эффекты")
                )
        if action not in ("animate", "play"):
            self.buttons()
        if self.exiting and not self.connection.running:
            self.close()

    def background_timers(self):
        if hasattr(self, "press_timer"):
            if self.isVisible() and not self.isMinimized():
                self.press_timer.start()
            else:
                self.press_timer.stop()
                self.backdrop = None
                for board in (self.effects.board, self.board, self.fn.board, self.macros.board):
                    board.release()
            self.effects.running()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.background_timers()

    def showEvent(self, event):
        super().showEvent(event)
        self.background_timers()
        QTimer.singleShot(0, self.setFocus)

    def animate_presses(self):
        import fx

        if not self.isVisible() or self.isMinimized():
            return
        self.press_ticks += 1
        if self.press_ticks % 16 == 0:
            self.ambient_flush()
        fx.PRESSES.poll()
        now = time.monotonic()
        held = fx.PRESSES.held()
        if not held and not self.press_release and not self.press_timer.interval() == 16:
            return
        for i in held:
            self.press_release[i] = now
        strength = {}
        for i, last in list(self.press_release.items()):
            k = 1.0 if i in held else 1.0 - (now - last) / 0.28
            if k <= 0:
                del self.press_release[i]
            else:
                strength[i] = k * k * (3 - 2 * k)
        pace = 16 if strength else 33
        if self.press_timer.interval() != pace:
            self.press_timer.setInterval(pace)
        for board in (self.effects.board, self.board, self.fn.board):
            if not board.isVisible():
                continue
            if strength or getattr(board, "pressing", None):
                board.pressing = strength
                board.refresh()

    def running_effect(self):
        effect = self.effects.current_effect()
        if self.effects.streaming and self.effects.pc_kind() == -1:
            return "stack"
        if self.effects.streaming and effect is not None:
            return effect.id
        return self.resume_effect

    def resume(self):
        import fx

        if self.effects.locked:
            return  # it waits for our firmware
        if self.resume_effect == "stack" and not self.effects.streaming:
            self.resume_effect = None
            self.effects.select_mode(("pc",-1))
            self.effects.layer_view(False)  # play the mix, but open on the list
            self.effects.send()
            return
        effect = fx.BY_ID.get(self.resume_effect)
        row = effect and ("pc", fx.EFFECTS.index(effect))
        if self.effects.barred(row):
            return  # and this one for V10
        self.resume_effect = None
        if effect is None or self.effects.streaming:
            return
        self.effects.list.setCurrentRow(self.effects.rows[row])
        self.effects.send()

    def closeEvent(self, event):
        if self.updating or self.transfer.writing:
            event.ignore()
            return
        macros = bool(self.macros.player.macros)
        if not self.quitting and not self.exiting and (self.effects.streaming or macros) and self.tray.isVisible():
            # PC effects are computed here, and some macros play from here: closing the
            # window keeps both alive in the tray. "Выход" in the tray menu really quits.
            event.ignore()
            self.hide()
            if not self.tray_hint:
                self.tray_hint = True
                self.tray.showMessage(
                    tr("Rainy Studio работает в трее"),
                    tr("Анимация с ПК продолжает играть. Чтобы выйти совсем, нажми «Выход» в меню значка."
                       if self.effects.streaming else
                       "Макросы продолжают работать. Чтобы выйти совсем, нажми «Выход» в меню значка."),
                    self.windowIcon(),
                    5000,
                )
            return
        if not self.exiting:
            self.resume_effect = self.running_effect()
            self.exiting = True
        self.retry_timer.stop()
        self.automation.timer.stop()
        self.automation.rest_timer.stop()
        self.effects.stop()
        self.effects.timer.stop()
        self.monitor.stop()
        self.live_timer.stop()
        self.light_timer.stop()
        self.level = self.brightness.value()
        if self.connection.running:
            event.ignore()
            return
        self.hotkeys.unbind()
        self.macros.close_down()
        self.tray.hide()
        self.persist()
        event.accept()
        QApplication.quit()


def fit(area, dpi):
    """How much smaller everything must be so that the smallest window fits into the
    free part of the screen, given in pixels. 1.0 on nearly every PC."""
    room = min(area[0] / (980 * dpi / 96), area[1] / (630 * dpi / 96))
    return max(0.5, int(room * 100) / 100) if room < 1 else 1.0


def fit_screen():
    """A 15 inch Full HD screen at 200 % has room for 960 x 516 units only."""
    if "QT_SCALE_FACTOR" in os.environ:
        return
    user = ctypes.windll.user32
    user.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # what Qt does as well, a moment later
    area = wintypes.RECT()
    if user.SystemParametersInfoW(0x30, 0, ctypes.byref(area), 0):  # SPI_GETWORKAREA
        factor = fit((area.right - area.left, area.bottom - area.top), user.GetDpiForSystem())
        if factor < 1:
            os.environ["QT_SCALE_FACTOR"] = str(factor)


if __name__ == "__main__":
    fit_screen()
    app = QApplication(sys.argv)
    translator = install_locale(app)
    app.setApplicationName("Rainy Studio")
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    guard = QLockFile(str(PROFILE.with_name("studio.lock")))
    if not guard.tryLock(0):
        # Bring the running one to the front, wherever it hides.
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        ctypes.windll.user32.PostMessageW(wintypes.HWND(0xFFFF), Studio.SHOW, wintypes.WPARAM(0), wintypes.LPARAM(0))
        sys.exit()
    # The installer looks for this name and asks to close the program first.
    ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
    running = ctypes.windll.kernel32.CreateMutexW(None, False, "RainyStudio")
    journal.start()
    fresh = not STATE.exists() and not PROFILE.exists()
    window = Studio()
    if fresh:
        window.switch(Studio.ASSISTANT)
    if "--tray" in sys.argv and window.tray.isVisible():
        # Started with Windows: stay in the tray and put the colours back.
        QTimer.singleShot(2500, window.probe)
    else:
        window.show()
    code = app.exec()
    if window.restart:
        finish_restart(window.restart, guard, set_startup)
    elif window.after_exit:
        from updater import launch
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(running))  # or the installer finds us still here
        guard.unlock()
        launch(*window.after_exit)
    sys.exit(code)
