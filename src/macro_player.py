"""Plays the macros of the program. F13 to F24 start them: the keyboard sends these
keys, nobody else uses them, and Windows reports them without any keyboard hook."""

import ctypes
import os
import threading
import time
from collections import deque
from copy import deepcopy
from ctypes import wintypes

import journal
from macros import MEDIA, MODS, TRIGGERS

# HID usage -> (virtual key, scan code, extended). Scan codes, as games read those;
# a virtual key only where Windows gives the scan code two meanings.
CODES = {4 + i: (0, scan, False) for i, scan in enumerate(
    bytes.fromhex("1e302e20122122231724252632311819" "10131f14162f112d152c" "02030405060708090a0b" "1c010e0f39" "0c0d1a1b2b"
                  "2b" "2728" "29" "333435" "3a" "3b3c3d3e3f4041424344" "5758"))}
CODES |= {0x47: (0, 0x46, False), 0x46: (0x2C, 0x37, True), 0x48: (0x13, 0x45, False), 0x53: (0x90, 0x45, True)}
CODES |= {0x49 + i: (0, scan, True) for i, scan in enumerate(bytes.fromhex("524749534f514d4b5048"))}
CODES |= {0x54: (0, 0x35, True), 0x58: (0, 0x1C, True), 0x65: (0, 0x5D, True)}
CODES |= {code: (0, scan, False) for code, scan in zip(
    (0x55, 0x56, 0x57, *range(0x59, 0x65), 0x67), bytes.fromhex("374a4e" "4f50514b4c4d474849" "5253" "56" "59"))}
CODES |= {0x68 + i: (0, scan, False) for i, scan in enumerate(bytes.fromhex("6465666768696a6b6c6d6e76"))}
CODES |= {0xE0 + i: (0, scan, extended) for i, (scan, extended) in enumerate(
    ((0x1D, False), (0x2A, False), (0x38, False), (0x5B, True), (0x1D, True), (0x36, False), (0x38, True), (0x5C, True)))}
CODES |= {code: (vk, 0, True) for code, vk in zip(MEDIA, (0xAD, 0xAF, 0xAE, 0xB0, 0xB1, 0xB2, 0xB3))}
FIRST_VK = 0x7C  # F13
BUTTONS = {"left": (2, 4, 0), "right": (8, 16, 0), "middle": (32, 64, 0), "back": (128, 256, 1), "forward": (128, 256, 2)}
WHEEL = 0x800
HOLD, REST = .015, .010  # a key goes down for this long, then a breath before the next


# -- Windows ---------------------------------------------------------------------
class _Key(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]


class _Any(ctypes.Union):
    _fields_ = [("key", _Key), ("mouse", _Mouse)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Any)]


def send(events):
    """One call for all of them, so nothing gets in between. False: Windows refused."""
    items = (_Input * len(events))()
    for item, event in zip(items, events):
        if event[0] == "mouse":
            item.type = 0
            item.u.mouse = _Mouse(0, 0, event[2] & 0xFFFFFFFF, event[1], 0, 0)
            continue
        item.type = 1
        if event[0] == "char":
            _, unit, pressed = event
            item.u.key = _Key(0, unit, 4 | (0 if pressed else 2), 0, 0)
        else:
            _, vk, scan, extended, pressed = event
            item.u.key = _Key(vk, scan, extended | (0 if pressed else 2) | (0 if vk else 8), 0, 0)
    return ctypes.windll.user32.SendInput(len(items), items, ctypes.sizeof(_Input)) == len(items)


def is_down(vk):
    return bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)


def launch(target):
    """Opens a page or starts a program. Returns what went wrong."""
    try:
        if target.lower().startswith(("http://", "https://")):
            os.startfile(target)
        elif os.path.isfile(target):
            os.startfile(target, cwd=os.path.dirname(target))
        else:
            return "Программа из макроса не найдена"
    except OSError as error:
        return str(error)
    return None


class Hotkeys(threading.Thread):
    """Registers the keys with Windows and waits for them, away from the window's thread:
    a macro starts at once, also while the window is busy."""

    WAKE = 0x8001  # WM_APP + 1

    def __init__(self, fire, taken):
        super().__init__(daemon=True, name="macro keys")
        self.fire, self.taken = fire, taken
        self.wanted, self.active = frozenset(), {}
        self.ready = threading.Event()
        self.start()
        self.ready.wait(2)

    def want(self, codes):
        self.wanted = frozenset(codes)
        ctypes.windll.user32.PostThreadMessageW(self.native_id, self.WAKE, 0, 0)

    def close(self):
        self.want(())
        ctypes.windll.user32.PostThreadMessageW(self.native_id, 0x12, 0, 0)  # WM_QUIT
        self.join(1)

    def run(self):
        user, msg = ctypes.windll.user32, wintypes.MSG()
        user.PeekMessageW(ctypes.byref(msg), None, 0x400, 0x400, 0)  # makes the queue
        self.ready.set()
        while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x312:
                self.fire(TRIGGERS[0] + msg.wParam // 8)
            elif msg.message == self.WAKE:
                self.sync(user)
        self.wanted = frozenset()
        self.sync(user)

    def sync(self, user):
        wanted = self.wanted
        for code in list(self.active):
            if code not in wanted:
                for ident in self.active.pop(code):
                    user.UnregisterHotKey(None, ident)
        for code in sorted(wanted):
            if code in self.active:
                continue
            n = code - TRIGGERS[0]
            # With Ctrl, Shift or Alt held as well, as in a game. Bit 14: no repeats.
            idents = [n * 8 + mods for mods in range(8) if user.RegisterHotKey(None, n * 8 + mods, 0x4000 | mods, FIRST_VK + n)]
            if n * 8 in idents:
                self.active[code] = idents
            else:
                for ident in idents:
                    user.UnregisterHotKey(None, ident)
                self.taken(code)


# -- playing ---------------------------------------------------------------------
class Refused(Exception):
    """Windows let nothing through: the lock screen, or a window of the administrator."""


class Run(threading.Thread):
    """One macro at work. Whatever happens, it leaves no key and no button down."""

    def __init__(self, player, macro, wait=0.0):
        super().__init__(daemon=True, name="macro")
        self.player, self.macro, self.delay = player, macro, wait
        self.halt = threading.Event()
        self.down = []  # ("key", code) and ("mouse", button), in their order
        self.passes = 0

    def over(self):
        if self.halt.is_set():
            return True
        return self.macro["repeat"] == "hold" and not self.player.held(FIRST_VK + self.macro["code"] - TRIGGERS[0])

    def wait(self, seconds, over=None):
        """False: the macro has to end now."""
        over = over or self.over
        end = time.perf_counter() + seconds
        while (left := end - time.perf_counter()) > 0:
            if over():
                return False
            time.sleep(min(left, .01))
        return not over()

    def emit(self, *events):
        if not self.player.send(events):
            raise Refused

    def key(self, code, pressed):
        self.emit(("key", *CODES[code], pressed))
        if pressed:
            self.down.append(("key", code))
        elif ("key", code) in self.down:
            self.down.remove(("key", code))

    def button(self, name, pressed):
        on, off, data = BUTTONS[name]
        self.emit(("mouse", on if pressed else off, data))
        if pressed:
            self.down.append(("mouse", name))
        elif ("mouse", name) in self.down:
            self.down.remove(("mouse", name))

    def run(self):
        m = self.macro
        try:
            if self.delay and not self.wait(self.delay, self.halt.is_set):
                return
            while True:
                for n, step in enumerate(m["steps"]):
                    if (self.passes or n) and self.over():
                        return
                    self.step(step)
                self.passes += 1
                if m["repeat"] == "once" or m["repeat"] == "times" and self.passes >= m["count"]:
                    return
                if not self.wait(max(m["gap"], 10) / 1000):
                    return
        except Refused:
            self.player.tell("Windows не пропустила нажатия макроса")
        except Exception as error:
            journal.LOG.exception("Macro failed")
            self.player.tell(str(error) or type(error).__name__)
        finally:
            self.let_go()
            self.player.finished(self)

    def let_go(self):
        """Everything up. The lock screen lets nothing through, so that waits for its end."""
        while True:
            for kind, what in reversed(self.down.copy()):
                try:
                    self.key(what, False) if kind == "key" else self.button(what, False)
                except Refused:
                    pass  # try the others all the same
            if not self.down or self.player.closed.wait(.2):
                return

    def step(self, step):
        kind = step["do"]
        if kind == "key":
            mods = [code for bit, code in enumerate(MODS) if step["mods"] >> bit & 1 and ("key", code) not in self.down]
            for code in mods:
                self.key(code, True)
            self.key(step["code"], True)
            time.sleep(HOLD)
            self.key(step["code"], False)
            for code in reversed(mods):
                self.key(code, False)
            time.sleep(REST)
        elif kind == "down":
            if ("key", step["code"]) not in self.down:
                self.key(step["code"], True)
        elif kind == "up":
            self.key(step["code"], False)
        elif kind == "pause":
            self.wait(step["ms"] / 1000)
        elif kind == "text":
            self.type(step["text"])
        elif kind == "mouse":
            if step["act"] != "up":
                self.button(step["button"], True)
            if step["act"] == "click":
                time.sleep(HOLD)
            if step["act"] != "down":
                self.button(step["button"], False)
            time.sleep(REST)
        elif kind == "wheel":
            for _ in range(abs(step["by"])):
                if self.halt.is_set():
                    return
                self.emit(("mouse", WHEEL, 120 if step["by"] > 0 else -120))
                time.sleep(REST)
        elif kind == "run":
            if trouble := self.player.open(step["target"]):
                self.player.tell(trouble)

    def type(self, text):
        # With Ctrl or Alt held by hand the letters would be commands.
        end = time.monotonic() + 2
        while any(map(self.player.held, (0x11, 0x12, 0x5B, 0x5C))) and time.monotonic() < end:
            if self.halt.is_set():
                return
            time.sleep(.01)
        for sign in text:
            if self.over() and self.passes:
                return
            if self.halt.is_set():
                return
            if sign in "\n\t":
                code = 0x28 if sign == "\n" else 0x2B
                self.key(code, True)
                self.key(code, False)
            else:
                raw = sign.encode("utf-16-le")
                units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
                self.emit(*(("char", unit, True) for unit in units), *(("char", unit, False) for unit in units))
            time.sleep(.002)


class Player:
    """Knows which key plays what, and what is playing."""

    def __init__(self, send=send, held=is_down, open=launch, tell=lambda text: None, keys=None):
        self.send, self.held, self.open, self.tell = send, held, open, tell
        self.macros = {}  # by keycode
        self.runs = {}    # by the macro's number
        self.lock = threading.RLock()
        self.make, self.keys = keys, None  # no thread before there is a macro
        self.refused = set()  # keys another program has
        self.closed = threading.Event()

    def bind(self, macros):
        """The macros of the program as they are now. One that was changed or removed stops."""
        with self.lock:
            self.macros = {m["code"]: deepcopy(m) for m in macros if m["code"] in TRIGGERS and m["steps"]}
            alive = {m["id"]: m for m in self.macros.values()}
            for ident, run in self.runs.items():
                if run.macro != alive.get(ident) and not run.delay:
                    run.halt.set()
            self.refused &= set(self.macros)
        if self.make and self.macros and not self.keys:
            self.keys = self.make(self.fire, self.taken)
        if self.keys:
            self.keys.want(self.macros)

    def taken(self, code):
        self.refused.add(code)
        self.tell("Клавишу макроса уже использует другая программа")

    def fire(self, code):
        with self.lock:
            macro = self.macros.get(code)
            if macro is None:
                return
            run = self.runs.get(macro["id"])
            if run is not None:
                if macro["repeat"] in ("times", "toggle"):
                    run.halt.set()
                return
            self.begin(macro)

    def play(self, macro, wait=3.0):
        """A trial from the window: once, after a moment to go to another one."""
        with self.lock:
            if macro["id"] not in self.runs:
                self.begin({**deepcopy(macro), "repeat": "once"}, wait)

    def begin(self, macro, wait=0.0):
        run = self.runs[macro["id"]] = Run(self, macro, wait)
        run.start()

    def finished(self, run):
        with self.lock:
            if self.runs.get(run.macro["id"]) is run:
                del self.runs[run.macro["id"]]

    def stop_all(self):
        with self.lock:
            runs = list(self.runs.values())
            for run in runs:
                run.halt.set()
        return runs

    def close(self):
        """Before the program ends: its threads would end with the keys still down."""
        self.make = None
        self.closed.set()
        if self.keys:
            self.keys.close()
            self.keys = None
        for run in self.stop_all():
            run.join(1)
