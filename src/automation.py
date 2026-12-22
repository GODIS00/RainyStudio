"""Foreground application lighting rules. Never launch the selected executable."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import time
import uuid

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog
import fx
import layers
import mix
import protocol
from profiles import PRESETS, fade
from languages import tr


def foreground():
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid.value)
    if not handle:
        return None
    try:
        path = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(path))
        if kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)):
            return Path(path.value).name.casefold()
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))


def receiver_level():
    """Only accept an explicit percentage property on this receiver's device nodes."""
    cm = ctypes.windll.cfgmgr32
    key = (ctypes.c_ubyte * 20).from_buffer_copy(
        uuid.UUID("104EA319-6EE2-4701-BD47-8DDBF425BBE5").bytes_le + (2).to_bytes(4, "little"))
    length = wintypes.ULONG()
    if cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(length), None, 0x100) or not length.value:
        return None
    ids = ctypes.create_unicode_buffer(length.value)
    if cm.CM_Get_Device_ID_ListW(None, ids, length.value, 0x100):
        return None
    for name in ids[:].split("\0"):
        if not name.upper().startswith(("HID\\VID_320F&PID_5088", "USB\\VID_320F&PID_5088")):
            continue
        node, kind, value, size = (wintypes.ULONG(i) for i in (0, 0, 0, 4))
        if cm.CM_Locate_DevNodeW(ctypes.byref(node), name, 0):
            continue
        if not cm.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(kind),
                                          ctypes.byref(value), ctypes.byref(size), 0):
            if kind.value in (3, 5, 7) and value.value <= 100:
                return value.value


class RuleFrame(bytes):
    pass


POWER_DEFAULTS = dict(indicator=True, tray=True, charging=True, alerts=True,
                      alert1=20, alert2=10, alert3=5, interval=30, save=False, threshold=20, limit=40,
                      rest=True, rest_after=1)
DARK = mix.pack([layers.layer("solid", 100, 0, stops=["#000000"])])


class Activity:
    """Tells whether the keyboard was used since the last question. Windows only
    says that there was some input, so the mouse has to be ruled out."""

    def __init__(self):
        self.info = (ctypes.c_uint * 2)(8, 0)  # LASTINPUTINFO: size, tick
        self.tick = None
        self.spot = None
        self.asked = 0.0

    def __call__(self):
        user = ctypes.windll.user32
        if not user.GetLastInputInfo(ctypes.byref(self.info)):
            return True
        if self.info[1] == self.tick:
            return False
        self.tick = self.info[1]
        fx.PRESSES.poll()
        typed, self.asked = fx.PRESSES.at >= self.asked, time.monotonic()
        clicked = any([user.GetAsyncKeyState(button) & 0x8001 for button in (1, 2, 4, 5, 6)])
        spot = QCursor.pos()
        moved, self.spot = spot != self.spot, spot
        # Keys outside the layout, and windows that hide their keys from other
        # programs: input without any trace of the mouse is typing. The mouse
        # over this program counts as well, its user wants to see the colours.
        return typed or not (moved or clicked) or QApplication.widgetAt(spot) is not None


class Automation:
    def __init__(self, host):
        self.host = host
        self.active = None
        self.level = None
        self.warned = set()
        self.powered = None
        self.charging = False
        self.factor = 100
        self.next_check = 0
        self.timer = QTimer(host, interval=1100)
        self.timer.timeout.connect(self.tick)
        # Without the cable the light goes out while nobody types.
        self.resting = False
        self.used = Activity()
        self.used_at = self.hushed_at = 0.0
        self.rest_timer = QTimer(host)
        self.rest_timer.timeout.connect(self.watch)
        self.schedule()

    def schedule(self):
        if self.host.rules or self.active or self.host.online:
            if not self.timer.isActive():
                self.timer.start()
        else:
            self.timer.stop()

    def watch(self):
        h = self.host
        if h.updating or h.exiting or h.transfer.writing:
            return
        now = time.monotonic()
        if self.used():
            self.used_at = now
            if self.resting:
                self.wake()
        elif self.resting:
            self.hush(now)
        elif now - self.used_at >= 60 * h.power["rest_after"]:
            self.resting = True
            self.hushed_at = 0.0
            self.rest_timer.start(40)  # the light has to return at once
            self.hush(now)
            h.notify("Подсветка погашена до нажатия")

    def watching(self):
        """Starts or stops the watch: it needs a battery and a keyboard on it."""
        h = self.host
        wanted = h.power["rest"] and h.online and self.level is not None and not self.powered
        if wanted and not self.rest_timer.isActive():
            self.used_at = time.monotonic()
            self.rest_timer.start(250)
        elif not wanted:
            self.rest_timer.stop()
            if self.resting:
                self.wake()

    def hush(self, now):
        """The running effect goes dark by its own brightness. Anything else is
        covered with black for as long as the keyboard hears from the program."""
        h = self.host
        if h.effects.streaming and not self.active:
            if not self.hushed_at:
                self.hushed_at = now
                h.effects.tick()
        elif now - self.hushed_at >= protocol.Stage.TOUCH and protocol.LINK.streamer.version >= 8:
            self.hushed_at = now
            h.connection.submit("rest", DARK)

    def wake(self):
        h = self.host
        self.resting = False
        if self.rest_timer.isActive():
            self.rest_timer.start(250)
        if h.online and self.relight():
            h.notify("Подсветка включена")

    def relight(self):
        """Puts back what the keyboard showed before something covered it."""
        h = self.host
        if self.active in h.entries:
            h.connection.submit("send", RuleFrame(fade(*h.entries[self.active])))
        elif h.effects.streaming:
            h.effects.tick()
        elif protocol.LINK.streamer.version < 8 or h.connection.pictures():
            return False
        elif h.last_frame is not None:
            h.connection.submit("send", h.last_frame)
        else:
            h.connection.submit("reset")
        return True

    def shade(self):
        return 0 if self.resting else self.factor

    wanted = None

    def hand_over(self):
        """Firmware V9 puts the light out by itself, also without the program. It gets
        the setting once it has settled: every change is written to its memory."""
        h, link = self.host, protocol.LINK
        if not h.online or link.streamer.version < 9 or link.idle is None:
            return
        wanted = min(60, h.power["rest_after"]) if h.power["rest"] else 0
        if wanted != link.idle and wanted == self.wanted and not h.connection.running:
            h.connection.submit("idle", wanted)
        elif h.stored is None and not h.connection.running:
            h.stored = []  # asked once; the tray menu names the mixes
            h.connection.submit("slots")
        self.wanted = wanted

    def battery(self):
        h = self.host
        if not h.online:
            self.clear()
            return
        if time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + h.power["interval"]
        if protocol.LINK.streamer.version >= 6:
            h.connection.submit("battery")
        elif h.last_port == "2,4 ГГц":
            level = receiver_level()
            self.consume((level, 0, 1) if level is not None else None)

    def clear(self):
        self.level = self.powered = None
        self.charging = False
        self.next_check = 0
        self.factor = 100
        self.host.tray.setToolTip("Rainy Studio")
        self.host.battery_badge.hide()
        self.host.settings_page.readout.setText("—")
        self.resting = False  # out of reach: nothing to light up again
        self.watching()

    def consume(self, data):
        if not data:
            self.clear()
            self.next_check = time.monotonic() + 10
        else:
            # The stock battery task (0x10004): the first pin is high on external
            # power, the second one goes low once the charger is done. Without
            # power the second one stays high and means nothing.
            self.level, powered, not_full = data
            self.powered = bool(powered)
            self.charging = self.powered and bool(not_full)
        self.present()

    def present(self):
        h = self.host
        cfg = h.power
        h.update_port()
        status = self.status()
        h.tray.setToolTip("Rainy Studio" + (" · " + status if status and cfg["tray"] else ""))
        self.watching()
        if self.level is None:
            return
        low = not self.powered and self.level <= cfg["threshold"]
        self.factor = cfg["limit"] if cfg["save"] and low else 100
        self.lut = bytes(round(i*self.factor/100) for i in range(256))
        limits = {cfg[k] for k in ("alert1","alert2","alert3")} - {0}
        self.warned = {n for n in self.warned if self.level <= n+3}
        crossed = {n for n in limits if self.level <= n}
        if not self.powered and cfg["alerts"] and crossed - self.warned:
            self.warned.update(crossed)
            message = tr("Низкий заряд") + f" · {self.level}%"
            h.notify(message)
            h.tray.showMessage("Rainy Studio", message)

    def status(self):
        if self.level is None:
            return ""
        prefix = ""
        if self.host.power["charging"] and self.powered:
            if self.charging:
                # The keyboard derives the percentage from the voltage, which the
                # charger raises: it says 100 % long before the battery is full.
                return tr("Заряжается")
            prefix = tr("Заряжено") + " · "
        return prefix + str(self.level) + "%"

    def scale(self, frame):
        if self.resting:
            return bytes(len(frame))
        if self.factor == 100:
            return frame
        return bytes(frame).translate(self.lut)

    def edit(self, path=""):
        h = self.host
        if not path:
            path, _ = QFileDialog.getOpenFileName(h, tr("Приложение"), "", "Windows (*.exe)")
        if not path or Path(path).suffix.lower() != ".exe":
            return
        app = Path(path).name.casefold()
        names = list(h.entries)
        choices = [tr(n) if n in PRESETS else n for n in names]
        old = h.rules.get(app)
        index = names.index(old) if old in names else 0
        item, ok = QInputDialog.getItem(h, app, tr("Профиль"), choices, index, False)
        if ok:
            h.rules[app] = names[choices.index(item)]
            self.changed()

    def forget(self, app):
        """Removes the rule. Its profile leaves the keyboard on the next check."""
        self.host.rules.pop(app, None)
        self.changed()

    def changed(self):
        self.host.persist()
        self.schedule()
        self.tick()

    def tick(self):
        h = self.host
        if h.updating or h.exiting or h.transfer.writing:
            return
        self.battery()
        self.hand_over()
        if self.resting:
            return
        if not h.rules and not self.active:
            self.schedule()
            return
        exe = foreground()
        if exe is None:
            return
        profile = h.rules.get(exe)
        if profile not in h.entries:
            profile = None
        if profile == self.active:
            return
        self.active = profile
        h.retrying = False
        h.retry_timer.stop()
        if profile:
            h.effects.running()
            h.connection.submit("send", RuleFrame(fade(*h.entries[profile])))
        else:
            h.effects.running()
            if not h.effects.streaming:
                if h.last_frame is not None:
                    h.connection.submit("send", h.last_frame)
                else:
                    h.connection.submit("reset")
            self.schedule()

