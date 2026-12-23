"""Records keys for a macro. Windows does not see them meanwhile, so Win or Alt+Tab
end up in the macro instead of switching away from the window."""

import ctypes
import time
from ctypes import wintypes

from macro_player import CODES, is_down
from macros import KEYS, MODS, PAUSE, TRIGGERS, combine
from pages import VK_TO_HID

_SCANS = {(scan, extended): code for code, (vk, scan, extended) in CODES.items() if not vk and code != 0x32}
_NAMED = {0x13: 0x48, 0x90: 0x53, 0x2C: 0x46}  # keys that share their scan code


def code_of(vk, scan, extended):
    """The HID code by the place of the key, whatever the layout says it types."""
    if vk in _NAMED:
        return _NAMED[vk]
    if scan == 0x22A or vk in (0xFF, 0xE7):  # the Shift the numeric keypad makes up, and no key at all
        return None
    code = _SCANS.get((scan, extended)) or VK_TO_HID.get(vk)
    return code if code in KEYS else None


SHORT = 200   # ms. A key held for less is just a press
STICKY = 500  # and nobody waits this long inside Ctrl+C
LEAST = 20    # a pause worth a step


def tidy(events, pauses="kept"):
    """Steps from [(ms, code, pressed)]. pauses: "kept", 0 or one length in ms for all."""
    open_, items = {}, []  # items: [start, step, end]
    for at, code, pressed in events:
        if pressed:
            open_[code] = [at, {"do": "down", "code": code}, None]
            items.append(open_[code])
        elif code in open_:
            start = open_.pop(code)
            if code not in MODS and at - start[0] < SHORT:
                start[1] = {"do": "key", "code": code, "mods": 0}
            else:
                items.append([at, {"do": "up", "code": code}, None])
    for code, item in open_.items():  # recording ended before it came up
        if code not in MODS:
            item[1] = {"do": "key", "code": code, "mods": 0}
        else:
            items.remove(item)
    steps = []
    for n, (at, step, _) in enumerate(items):
        if n:
            before = items[n - 1]
            gap = at - before[0]
            inside = before[1]["do"] == "down" and before[1]["code"] in MODS or step["do"] == "up" and step["code"] in MODS
            if pauses == "kept":
                if gap >= (STICKY if inside else LEAST):
                    steps.append({"do": "pause", "ms": min(round(gap, -1) or 10, PAUSE)})
            elif pauses and not inside:
                steps.append({"do": "pause", "ms": pauses})
        if step["do"] == "up" and steps and steps[-1] == {"do": "down", "code": step["code"]}:
            steps[-1] = {"do": "key", "code": step["code"], "mods": 0}
        else:
            steps.append(step)
    return combine(steps)


class _Event(ctypes.Structure):
    _fields_ = [("vk", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class Recorder:
    LIMIT = 300

    def __init__(self):
        self.events, self.down = [], {}
        self.before = set()  # keys that were down when the recording began
        self.active = False
        self.last = 0.0  # when something came last
        self.hook = None
        self.proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, ctypes.c_size_t, ctypes.c_void_p)(self.called)

    @property
    def full(self):
        return len(self.events) >= self.LIMIT

    def begin(self):
        self.events, self.down, self.before = [], {}, set()
        self.last = time.monotonic()
        self.active = True

    def end(self):
        self.active = False

    def feed(self, vk, scan, extended, pressed, at):
        """One event. True: it was ours, Windows does not get it."""
        if not self.active:
            return False
        ident = (vk, scan, extended)
        if vk in self.before:  # held since then, it still repeats itself
            if not pressed:
                self.before.discard(vk)
            return False
        if not pressed and ident not in self.down:
            return False  # it went down before the recording: let Windows see the end of it
        self.last = time.monotonic()
        if pressed and ident in self.down:
            return True  # repeats itself
        code = code_of(*ident) if pressed else self.down.pop(ident)
        if pressed:
            self.down[ident] = code
        if code is not None and code not in TRIGGERS and not self.full:
            self.events.append((at, code, pressed))
        return True

    # -- the hook, only while recording
    def start(self):
        user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
        user.SetWindowsHookExW.restype = ctypes.c_void_p
        user.SetWindowsHookExW.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD]
        user.CallNextHookEx.restype = ctypes.c_ssize_t
        user.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t, ctypes.c_void_p]
        user.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
        kernel.GetModuleHandleW.restype = ctypes.c_void_p
        self.begin()
        self.hook = user.SetWindowsHookExW(13, self.proc, kernel.GetModuleHandleW(None), 0)
        self.before = {vk for vk in range(8, 256) if is_down(vk)}
        if not self.hook:
            self.end()
        return bool(self.hook)

    def stop(self):
        self.end()
        if self.hook:
            ctypes.windll.user32.UnhookWindowsHookEx(self.hook)
            self.hook = None

    def called(self, code, message, data):
        if code >= 0:
            event = _Event.from_address(data)
            if self.feed(event.vk, event.scan, bool(event.flags & 1), not event.flags & 0x80, event.time):
                return 1
        return ctypes.windll.user32.CallNextHookEx(self.hook, code, message, data)
