"""The player and the recorder. Nothing reaches Windows: what would be sent is collected."""
import ctypes
import time
import unittest
from unittest.mock import Mock, patch

import macro_player
import macro_recorder
import macros
from macro_player import CODES, Player
from macro_recorder import Recorder, code_of, tidy
from test_macros import down, key, pause, text, up

F13, F14 = 0x68, 0x69


def macro(*steps, ident=1, code=F13, **more):
    return {"id": ident, "name": "m", "place": "pc", "code": code, "steps": list(steps),
            "repeat": "once", "count": 3, "gap": 10, **more}


class Fake:
    """Collects what the player presses, in plain words."""

    def __init__(self):
        self.out, self.held, self.fails, self.opened, self.told = [], set(), False, [], []
        self.names = {pair: code for code, pair in CODES.items()}
        self.player = Player(self.send, lambda vk: vk in self.held, self.opened.append, self.told.append)

    def send(self, events):
        if self.fails:
            return False
        for event in events:
            if event[0] == "key":
                _, vk, scan, extended, pressed = event
                self.out.append(("+" if pressed else "-", self.names[vk, scan, extended]))
            else:
                self.out.append(event)
        return True

    def settle(self, seconds=3):
        end = time.monotonic() + seconds
        while self.player.runs and time.monotonic() < end:
            time.sleep(.002)
        assert not self.player.runs

    def after(self, count, seconds=3):
        """Waits until that many events went out."""
        end = time.monotonic() + seconds
        while len(self.out) < count and time.monotonic() < end:
            time.sleep(.001)
        assert len(self.out) >= count, self.out

    def down(self):
        """What is down now, by everything that was sent."""
        keys = set()
        for sign, code in (e for e in self.out if e[0] in "+-"):
            keys.add(code) if sign == "+" else keys.discard(code)
        return keys


class Playing(unittest.TestCase):
    def setUp(self):
        self.f = Fake()
        self.addCleanup(self.f.player.close)

    def start(self, *steps, **more):
        self.f.player.bind([macro(*steps, **more)])
        self.f.player.fire(more.get("code", F13))

    def test_steps(self):
        self.start(key(6, 5), down(4), pause(1), up(4), {"do": "mouse", "button": "right", "act": "click"},
                   {"do": "wheel", "by": -2}, text("я\n"), {"do": "run", "target": "https://example.com"})
        self.f.settle()
        self.assertEqual(self.f.out, [
            ("+", 0xE0), ("+", 0xE2), ("+", 6), ("-", 6), ("-", 0xE2), ("-", 0xE0), ("+", 4), ("-", 4),
            ("mouse", 8, 0), ("mouse", 16, 0), ("mouse", 0x800, -120), ("mouse", 0x800, -120),
            ("char", 0x44F, True), ("char", 0x44F, False), ("+", 0x28), ("-", 0x28)])
        self.assertEqual(self.f.opened, ["https://example.com"])

    def test_emoji(self):
        self.start(text("😀"))
        self.f.settle()
        self.assertEqual([e[1] for e in self.f.out], [0xD83D, 0xDE00, 0xD83D, 0xDE00])

    def test_repeats(self):
        self.start(key(4), repeat="times")
        self.f.settle()
        self.assertEqual(self.f.out, [("+", 4), ("-", 4)] * 3)
        self.f.out.clear()
        self.f.held.add(0x7C)
        self.start(key(4), repeat="hold")
        self.f.after(7)
        self.f.held.clear()
        self.f.settle()
        self.assertEqual(self.f.down(), set())
        self.f.out.clear()
        self.start(key(4), repeat="hold")  # let go before it began: one press all the same
        self.f.settle()
        self.assertEqual(self.f.out, [("+", 4), ("-", 4)])
        self.f.out.clear()
        self.start(key(4), repeat="toggle")
        self.f.after(7)
        self.f.player.fire(F13)
        self.f.settle()
        self.assertEqual(self.f.down(), set())

    def test_second_press(self):
        self.start(key(4), pause(80), key(5))
        self.f.after(2)
        self.f.player.fire(F13)  # still at work: not again from the start
        self.f.settle()
        self.assertEqual([e[1] for e in self.f.out], [4, 4, 5, 5])
        self.f.out.clear()
        self.start(key(4), pause(5000), repeat="times")
        self.f.after(2)
        self.f.player.fire(F13)
        self.f.settle(.5)
        self.assertEqual(len(self.f.out), 2)

    def test_hold_a_key_until_pressed_again(self):
        self.start(down(0x1A), repeat="toggle")
        self.f.after(1)
        time.sleep(.06)
        self.assertEqual(self.f.out, [("+", 0x1A)])  # held without a break
        self.f.player.fire(F13)
        self.f.settle()
        self.assertEqual(self.f.out, [("+", 0x1A), ("-", 0x1A)])

    def test_always_let_go(self):
        """Stopped from outside, edited, removed or shut down in the middle."""
        for end in (lambda p: p.stop_all(), lambda p: p.bind([]), lambda p: p.close(),
                    lambda p: p.bind([macro(key(9))])):
            self.f = Fake()
            self.start(down(0xE1), {"do": "mouse", "button": "left", "act": "down"}, down(4), pause(30000))
            self.f.after(3)
            end(self.f.player)
            self.f.settle(.5)
            self.assertEqual(self.f.down(), set())
            self.assertEqual(self.f.out[-3:], [("-", 4), ("mouse", 4, 0), ("-", 0xE1)])

    def test_unchanged_goes_on(self):
        self.start(key(4), pause(100), key(5))
        self.f.after(2)
        self.f.player.bind([macro(key(4), pause(100), key(5)), macro(key(7), ident=2, code=F14)])
        self.f.settle()
        self.assertEqual(self.f.out[-1], ("-", 5))

    def test_lock_screen_in_the_middle(self):
        """What is down when the lock screen comes is let go as soon as it is gone."""
        self.start(down(0x1A), pause(200), up(0x1A), key(5))
        self.f.after(1)
        self.f.fails = True
        time.sleep(.6)
        self.assertEqual(self.f.down(), {0x1A})
        self.f.fails = False
        self.f.settle()
        self.assertEqual(self.f.out, [("+", 0x1A), ("-", 0x1A)])

    def test_closing_on_the_lock_screen(self):
        self.start(down(0x1A), pause(100))
        self.f.after(1)
        self.f.fails = True
        time.sleep(.3)
        start = time.monotonic()
        self.f.player.close()
        self.assertLess(time.monotonic() - start, .8)
        self.assertFalse(self.f.player.runs)

    def test_refused_by_windows(self):
        """The lock screen or a window of the administrator: stop, do not hammer on."""
        self.f.fails = True
        self.start(key(4), repeat="toggle")
        self.f.settle()
        self.assertEqual(len(self.f.told), 1)

    def test_text_waits_for_ctrl(self):
        self.f.held.add(0x11)
        self.start(text("a"))
        time.sleep(.05)
        self.assertEqual(self.f.out, [])
        self.f.held.clear()
        self.f.settle()
        self.assertEqual(len(self.f.out), 2)

    def test_the_wheel_stops_too(self):
        f = Fake()
        f.player.bind([macro(down(0xE0), {"do": "wheel", "by": 100}, up(0xE0))])
        f.player.fire(F13)
        f.after(4)
        f.player.close()
        self.assertEqual((f.player.runs, f.down()), ({}, set()))
        self.assertLess(len(f.out), 50)

    def test_side_by_side(self):
        self.f.player.bind([macro(down(4), pause(60), up(4)), macro(key(5), ident=2, code=F14)])
        self.f.player.fire(F13)
        self.f.player.fire(F14)
        self.f.player.fire(0x6A)  # nobody's key
        self.f.settle()
        self.assertEqual(self.f.down(), set())
        self.assertEqual({e[1] for e in self.f.out}, {4, 5})

    def test_trial(self):
        """The test button: once, whatever the macro does, and without its key."""
        self.f.player.play(macro(key(4), repeat="toggle", code=None), wait=.01)
        self.f.settle()
        self.assertEqual(self.f.out, [("+", 4), ("-", 4)])

    def test_nothing_unsafe_is_opened(self):
        with patch("os.startfile") as start:
            for bad in ("C:\\missing-program.exe", "C:\\Windows"):
                self.assertTrue(macro_player.launch(bad))
            start.assert_not_called()
            self.assertIsNone(macro_player.launch("https://example.com"))
            start.assert_called_once()


class Tables(unittest.TestCase):
    def test_every_key_has_a_way(self):
        """The scan codes, checked against Windows itself."""
        from pages import VK_TO_HID
        names = {code: vk for vk, code in VK_TO_HID.items()}
        table = ctypes.windll.user32.MapVirtualKeyExW
        us = ctypes.windll.user32.GetKeyboardLayout(0)
        for code in macros.KEYS:
            vk, scan, extended = CODES[code]
            self.assertTrue(vk or scan, code)
            if vk or code not in names or names[code] in range(0xBA, 0xE0):
                continue  # signs lie elsewhere on other layouts
            found = table(scan | (0xE000 if extended else 0), 3, ctypes.c_void_p(us))
            pad = {0x21: 0x69, 0x22: 0x63, 0x23: 0x61, 0x24: 0x67, 0x25: 0x64, 0x26: 0x68, 0x27: 0x66, 0x28: 0x62,
                   0x2D: 0x60, 0x2E: 0x6E, 0x0C: 0x65}
            if 0x59 <= code <= 0x63:
                found = pad.get(found, found)
            if chr(names[code]).isalnum() and names[code] < 0x60:
                self.assertTrue(found, code)
            else:
                self.assertEqual(found, names[code], hex(code))
        self.assertEqual(len(set(CODES.values())), len(CODES) - 1)  # ISO # and \\ are one key to Windows

    def test_back(self):
        for code, (vk, scan, extended) in CODES.items():
            if code not in macros.MEDIA and code != 0x32 and not vk:
                self.assertEqual(code_of(0, scan, extended), code)
        for vk, code in ((0x13, 0x48), (0x90, 0x53), (0x2C, 0x46), (0xAF, 0xA9)):
            self.assertEqual(code_of(vk, 0, False), code)
        self.assertIsNone(code_of(0x07, 0, False))


class Recording(unittest.TestCase):
    def take(self, *events, pauses="kept"):
        return tidy([(at, code, pressed) for at, code, pressed in events], pauses)

    def test_typing(self):
        """Fast typing overlaps. It still becomes one press after another."""
        events = ((0, 4, 1), (60, 5, 1), (90, 4, 0), (140, 5, 0), (700, 6, 1), (760, 6, 0))
        self.assertEqual(self.take(*events), [key(4), pause(60), key(5), pause(640), key(6)])
        self.assertEqual(self.take(*events, pauses=0), [key(4), key(5), key(6)])
        self.assertEqual(self.take(*events, pauses=25), [key(4), pause(25), key(5), pause(25), key(6)])

    def test_combination(self):
        events = ((0, 0xE0, 1), (120, 6, 1), (190, 6, 0), (260, 0xE0, 0), (900, 0x28, 1), (950, 0x28, 0))
        self.assertEqual(self.take(*events), [key(6, 1), pause(640), key(0x28)])
        self.assertEqual(self.take((0, 0xE1, 1), (30, 0xE0, 1), (60, 0x29, 1), (90, 0xE1, 0), (99, 0x29, 0), (120, 0xE0, 0), pauses=0),
                         [down(0xE1), down(0xE0), key(0x29), up(0xE1), up(0xE0)])

    def test_alt_tab_twice(self):
        self.assertEqual(self.take((0, 0xE2, 1), (50, 0x2B, 1), (90, 0x2B, 0), (300, 0x2B, 1), (340, 0x2B, 0), (400, 0xE2, 0)),
                         [down(0xE2), key(0x2B), pause(250), key(0x2B), up(0xE2)])

    def test_held(self):
        self.assertEqual(self.take((0, 0x1A, 1), (400, 0x2C, 1), (450, 0x2C, 0), (900, 0x1A, 0)),
                         [down(0x1A), pause(400), key(0x2C), pause(500), up(0x1A)])
        self.assertEqual(self.take((0, 0x1A, 1), (900, 0x1A, 0), pauses=0), [key(0x1A)])
        self.assertEqual(self.take((0, 0xE3, 1), (80, 0xE3, 0)), [key(0xE3)])
        self.assertEqual(self.take((0, 4, 1)), [key(4)])  # stopped before it came up
        self.assertEqual(self.take(), [])

    def test_steps_are_valid(self):
        import random
        rng = random.Random(5)
        for _ in range(300):
            now, state, events = 0, set(), []
            for _ in range(rng.randrange(40)):
                now += rng.choice((1, 30, 150, 700, 90000))
                code = rng.choice((4, 5, 0xE0, 0xE1, 0xE4, 0x68 - 1))
                events.append((now, code, code not in state))
                state ^= {code}
            for pauses in ("kept", 0, 30):
                steps = [macros.clean(s) for s in tidy(events, pauses)]
                left = []
                for step in macros.decode(macros.encode(steps)):
                    if step["do"] == "down":
                        left.append(step["code"])
                    elif step["do"] == "up":
                        left.remove(step["code"])
                self.assertEqual(left, [])

    def test_held_before_the_recording(self):
        """Ctrl was down when the button was clicked, and it repeats itself. Windows has to see its end."""
        r, ctrl = Recorder(), (0xA2, 0x1D, False)
        with patch.object(macro_recorder.ctypes, "windll", Mock()), patch.object(macro_recorder, "is_down", lambda vk: vk == 0xA2, create=True):
            self.assertTrue(r.start())
        self.assertFalse(r.feed(*ctrl, True, 10))
        self.assertFalse(r.feed(*ctrl, False, 40))
        self.assertTrue(r.feed(*ctrl, True, 50))  # pressed again it is a step
        self.assertTrue(r.feed(*ctrl, False, 60))
        self.assertEqual(r.events, [(50, 0xE0, True), (60, 0xE0, False)])

    def test_feed(self):
        r = Recorder()
        r.begin()
        a = (0x41, 0x1E, False)
        self.assertFalse(r.feed(0x0D, 0x1C, False, False, 5))  # Enter was down before: Windows gets its end
        self.assertTrue(r.feed(*a, True, 10))
        self.assertTrue(r.feed(*a, True, 500))  # repeats itself while held
        self.assertTrue(r.feed(*a, False, 520))
        self.assertTrue(r.feed(0x7C, 0x64, False, True, 600))  # F13 is the key of a macro, not a step
        self.assertTrue(r.feed(0xA0, 0x22A, False, True, 610))  # the keypad's own Shift
        self.assertEqual(r.events, [(10, 4, True), (520, 4, False)])
        for n in range(400):
            r.feed(*a, n % 2 == 0, 1000 + n)
        self.assertEqual(len(r.events), Recorder.LIMIT)
        self.assertTrue(r.full)
        r.end()
        self.assertFalse(r.feed(*a, True, 5000))


if __name__ == "__main__":
    unittest.main()
