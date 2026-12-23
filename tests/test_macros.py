"""Macros: the bytes for the keyboard, the copy on the PC, what moves when they are written."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import macros
from macros import BOARD, FIRST, PC, Store, decode, encode, split

TAP, DOWN, UP = b"\1\1", b"\1\2", b"\1\3"


def key(code, mods=0):
    return {"do": "key", "code": code, "mods": mods}


def pause(ms):
    return {"do": "pause", "ms": ms}


def down(code):
    return {"do": "down", "code": code}


def up(code):
    return {"do": "up", "code": code}


def text(value):
    return {"do": "text", "text": value}


class Bytes(unittest.TestCase):
    def test_steps(self):
        for steps, data in (
            ([key(4)], TAP + b"\x04"),
            ([key(6, 1)], DOWN + b"\xe0" + TAP + b"\x06" + UP + b"\xe0"),
            ([key(0x4C, 1 | 4)], DOWN + b"\xe0" + DOWN + b"\xe2" + TAP + b"\x4c" + UP + b"\xe2" + UP + b"\xe0"),
            ([down(0xE1), pause(120), up(0xE1)], DOWN + b"\xe1\1\x04120|" + UP + b"\xe1"),
            ([pause(1), pause(60000)], b"\1\x041|\1\x0460000|"),
            ([text("Ab 10")], b"Ab 10"),
            ([text("a!?b")], b"a" + DOWN + b"\xe1" + TAP + b"\x1e" + TAP + b"\x38" + UP + b"\xe1b"),
            ([text("a-\n\t")], b"a" + TAP + b"\x2d" + TAP + b"\x28" + TAP + b"\x2b"),
            ([], b""),
        ):
            self.assertEqual(encode(steps), data, steps)
            self.assertNotIn(0, encode(steps))

    def test_nothing_stays_down(self):
        self.assertEqual(encode([down(0xE1), down(4)]), DOWN + b"\xe1" + DOWN + b"\x04" + UP + b"\x04" + UP + b"\xe1")
        # Ctrl is held already: the combination must not let go of it.
        self.assertEqual(encode([down(0xE0), key(6, 1), key(4), up(0xE0)]),
                         DOWN + b"\xe0" + TAP + b"\x06" + TAP + b"\x04" + UP + b"\xe0")

    def test_back(self):
        for steps in ([key(4), key(6, 1), key(0x4C, 5)], [down(0xE1), pause(120), key(5), up(0xE1)],
                      [text("Hello 2 you"), key(0x28)], [key(4), pause(50), key(5)], [],
                      [down(0xE2), key(0x2B), key(0x2B), up(0xE2)]):
            self.assertEqual(decode(encode(steps)), steps)
        self.assertEqual(decode(b"Hi!"), [text("Hi!")])  # typed into VIA, which sends it as it is
        for bad in (b"\1", b"\1\1", b"\1\x04", b"\1\x0412", b"\1\x04|", b"\1\x04x|", b"\1\x09a", b"\x80", b"\1\1\x01"):
            with self.assertRaises(ValueError, msg=bad):
                decode(bad)

    def test_split(self):
        self.assertEqual(split(b"\xff" * 512), [b""] * 16)
        self.assertEqual(split(bytes(512)), [b""] * 16)
        self.assertEqual(split((b"a\0\0b\0").ljust(512, b"\0"))[:4], [b"a", b"", b"b", b""])
        self.assertEqual(len(split((b"a\0" * 40).ljust(512, b"\0"))), 16)

    def test_clean(self):
        good = [key(4), key(6, 15), down(0xE7), up(0xE7), pause(1), text("Привет, 😀"), key(0xA9),
                {"do": "mouse", "button": "left", "act": "click"}, {"do": "wheel", "by": -3},
                {"do": "run", "target": "https://example.com"}]
        self.assertEqual([macros.clean(s) for s in good], good)
        for bad in (None, {}, {"do": "jump"}, key(0), key(3), key(0xA5), key(0x66), key(4, 16), key(True), key("4"), pause(0), pause(60001),
                    pause(1.5), text(""), text("x" * 2001), text(5), text("a\0b"), {"do": "mouse", "button": "left", "act": "drag"},
                    {"do": "wheel", "by": 0}, {"do": "run", "target": "file:///c:/x.exe"}, {"do": "run", "target": "x.exe"},
                    {"do": "run", "target": "javascript:alert(1)"}, {"do": "run", "target": ""}):
            with self.assertRaises(ValueError, msg=bad):
                macros.clean(bad)


class Places(unittest.TestCase):
    def macro(self, *steps, **more):
        return {"id": 1, "name": "x", "place": BOARD, "code": None, "steps": list(steps),
                "repeat": "once", "count": 2, "gap": 50, **more}

    def test_what_the_keyboard_cannot(self):
        for fine in (self.macro(key(4)), self.macro(text("Hello, world!\n")), self.macro(key(0x68))):
            self.assertIsNone(macros.obstacle(fine, BOARD))
        for bad in (self.macro(text("привет")), self.macro(key(0xA9)), self.macro(key(4), repeat="hold"),
                    self.macro({"do": "wheel", "by": 1}), self.macro({"do": "run", "target": "https://a.b"})):
            self.assertTrue(macros.obstacle(bad, BOARD))
            self.assertIsNone(macros.obstacle(bad, PC))
        # F13-F24 start these macros. One that presses them would start itself.
        self.assertTrue(macros.obstacle(self.macro(key(0x68)), PC))
        self.assertTrue(macros.obstacle(self.macro(down(0x73)), PC))

    def test_length(self):
        self.assertEqual(macros.length([key(4), pause(100), text("ab")]), 16 + 100 + 32)


class Copy(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "macros.json"
        self.store = Store(self.path)
        self.codes = {0: (4,) * 81, 1: (5,) * 81}
        self.home = lambda layer, idx: self.codes[layer][idx]
        self.raw = b"\xff" * 512
        self.assertFalse(self.store.adopt(self.raw))

    def add(self, *steps, place=BOARD, name="m", **more):
        macro = self.store.add(name)
        macro.update(steps=list(steps), place=place, **more)
        self.store.save()
        return macro

    def write(self, waits=False, **more):
        """What the keyboard does with a plan. waits: one of the macros found no room."""
        plan = self.store.plan(self.codes, self.raw, self.home, **more)
        self.assertEqual(plan["expected"], self.raw)
        layers = {n: list(codes) for n, codes in self.codes.items()}
        for layer, idx, old, new in plan["keys"]:
            self.assertEqual(layers[layer][idx], old)
            layers[layer][idx] = new
        self.codes = {n: tuple(codes) for n, codes in layers.items()}
        self.raw = plan["image"]
        self.store.done(plan)
        self.assertEqual(self.store.pending(self.raw), waits)
        return plan

    def test_write_and_reload(self):
        a, b = self.add(key(4)), self.add(text("hi"))
        self.assertTrue(self.store.pending(self.raw))
        self.write(assign=(b["id"], 1, 20))
        self.assertEqual(split(self.raw)[:3], [TAP + b"\x04", b"hi", b""])
        self.assertEqual((a["code"], b["code"], self.codes[1][20]), (FIRST, FIRST + 1, FIRST + 1))
        again = Store(self.path)
        self.assertEqual(again.items, self.store.items)
        self.assertFalse(again.adopt(self.raw))
        self.assertFalse(again.pending(self.raw))
        self.assertEqual(again.title(FIRST + 1), "m")
        self.assertIsNone(again.title(FIRST + 9))

    def test_made_in_via(self):
        """They come into the list, and writing another macro leaves their bytes alone."""
        odd = DOWN + b"\xe0" + UP + b"\xe0"
        self.raw = (b"\0Hi!\0\0" + odd + b"\0\1\x09\0").ljust(512, b"\0")
        self.assertFalse(self.store.adopt(self.raw))
        self.assertFalse(self.store.adopt(self.raw))
        self.assertEqual([m["code"] - FIRST for m in self.store.items], [1, 3, 4])
        self.assertEqual(self.store.items[0]["steps"], [text("Hi!")])
        self.assertEqual(self.store.items[2]["steps"], [])
        self.assertFalse(self.store.pending(self.raw))
        self.add(key(4))
        self.write()
        self.assertEqual(split(self.raw)[:5], [TAP + b"\x04", b"Hi!", b"", odd, b"\1\x09"])
        # Changed here, it is ours: now the sign gets typed.
        self.store.edit(self.store.items[0], [text("Hi!")])
        self.write()
        self.assertEqual(split(self.raw)[1], b"Hi" + DOWN + b"\xe1" + TAP + b"\x1e" + UP + b"\xe1")

    def test_moves_with_its_keys(self):
        m = self.add(key(4))
        self.write(assign=(m["id"], 0, 7))
        self.write(assign=(m["id"], 1, 9))
        m["place"] = PC
        self.assertTrue(self.store.pending(self.raw))
        plan = self.write()
        self.assertEqual(split(self.raw)[0], b"")
        self.assertEqual((self.codes[0][7], self.codes[1][9], m["code"]), (0x68, 0x68, 0x68))
        self.assertEqual(len(plan["keys"]), 2)
        self.assertEqual(self.store.keys(m, self.codes), [(0, 7), (1, 9)])

    def test_interrupted_write(self):
        """The keyboard took the image and one of two keys, then the link broke."""
        m = self.add(key(4))
        self.write(assign=(m["id"], 0, 7))
        self.write(assign=(m["id"], 0, 8))
        m["place"] = PC
        plan = self.store.plan(self.codes, self.raw, self.home)
        self.raw = plan["image"]
        layer, idx, old, new = plan["keys"][0]
        self.codes[layer] = self.codes[layer][:idx] + (new,) + self.codes[layer][idx + 1:]
        self.store = Store(self.path)  # and the program was started again
        self.assertTrue(Store(self.path).adopt(b"zz\0".ljust(512, b"\0")))  # that was somebody else
        self.assertFalse(self.store.adopt(self.raw))  # and this was us
        self.write()
        self.assertEqual((self.codes[0][7], self.codes[0][8]), (new, new))
        self.assertEqual(self.store.items[0]["code"], new)
        self.assertNotIn("next", self.store.items[0])

    def test_remove(self):
        a, b = self.add(key(4)), self.add(key(5))
        self.write(assign=(a["id"], 0, 7))
        self.home = lambda layer, idx: 0x29
        self.write(remove=a["id"])
        self.assertEqual(self.codes[0][7], 0x29)
        self.assertEqual(split(self.raw)[:2], [b"", TAP + b"\x05"])
        self.assertEqual([m["id"] for m in self.store.items], [b["id"]])

    def test_foreign_keys_are_not_taken(self):
        """F13 has another job on this keyboard, and so has the key of an empty macro."""
        self.codes[0] = (0x68, 0x0169, FIRST) + self.codes[0][3:]
        m, n = self.add(key(4), place=PC), self.add(key(4))
        self.write(assign=(m["id"], 0, 7))
        self.assertEqual((m["code"], n["code"]), (0x6A, FIRST + 1))

    def test_keys_held_over_a_pause(self):
        """Another macro cuts this one short: it lets go of the key first."""
        walk, other, short = self.add(down(0x1A), pause(500), up(0x1A)), self.add(key(4)), self.add(down(0xE0), key(6), up(0xE0))
        parts = split(self.store.plan(self.codes, self.raw, self.home)["image"])
        self.assertEqual(parts[0], encode(walk["steps"]))
        self.assertEqual(parts[1], UP + b"\x1a" + TAP + b"\x04")
        self.assertEqual(parts[2], UP + b"\x1a" + encode(short["steps"]))
        self.assertEqual(self.store.used(), sum(map(len, parts)))

    def test_too_much(self):
        self.add(text("x" * 400))
        self.write()
        big = self.add(text("y" * 97))
        self.assertEqual(self.store.used(), 497)
        with self.assertRaises(ValueError):
            self.store.plan(self.codes, self.raw, self.home)
        self.store.edit(big, [text("y" * 96)])
        self.write()
        self.assertEqual(len(self.raw), 512)
        for _ in range(14):
            self.add(key(4))
        with self.assertRaises(ValueError):
            self.store.plan(self.codes, self.raw, self.home)
        for m in self.store.items[2:]:
            m["place"] = PC
        for m in self.store.items[2:14]:
            self.write(assign=(m["id"], 0, m["id"]))
        with self.assertRaises(ValueError):
            self.store.plan(self.codes, self.raw, self.home, assign=(self.store.items[14]["id"], 0, 60))

    def test_a_seventeenth_waits(self):
        """There is no room for it. The others can be written and removed all the same."""
        self.home = lambda layer, idx: 0x29
        for n in range(16):
            self.add(key(4 + n))
        self.write()
        late, (first, second) = self.add(key(30)), self.store.items[:2]
        for more in ({}, {"assign": (late["id"], 0, 5)}):
            with self.assertRaises(ValueError):
                self.store.plan(self.codes, self.raw, self.home, **more)
        self.write(waits=True, assign=(second["id"], 0, 7))
        self.assertEqual((self.codes[0][7], late["code"]), (FIRST + 1, None))
        self.write(waits=True, remove=first["id"])
        self.assertEqual((split(self.raw)[0], late["code"]), (b"", None))
        self.write()
        self.assertEqual((split(self.raw)[0], late["code"]), (TAP + b"\x1e", FIRST))

    def test_no_key_left_in_the_program(self):
        """F13 to F24 are all taken: a macro that should move there stays as it was."""
        self.home = lambda layer, idx: 0x29
        for n in range(12):
            self.write(assign=(self.add(text("ж"), place=PC)["id"], 0, n))
        m = self.add(key(4))
        self.write(assign=(m["id"], 0, 20))
        m.update(place=PC, steps=[text("ж")])
        with self.assertRaises(ValueError):
            self.store.plan(self.codes, self.raw, self.home)
        self.write(waits=True, remove=self.store.items[0]["id"])
        self.assertEqual((m["code"], self.codes[0][20], split(self.raw)[0]), (FIRST, FIRST, TAP + b"\x04"))
        self.write()
        self.assertEqual((m["code"], self.codes[0][20], split(self.raw)[0]), (0x68, 0x68, b""))

    def test_the_keyboard_starts_no_macro_of_the_program(self):
        """A macro in the keyboard may press F13. Then F13 is no key for the program."""
        self.add(key(0x68))
        m = self.add(text("ж"), place=PC)
        self.write(assign=(m["id"], 0, 7))
        self.assertEqual((m["code"], self.codes[0][7]), (0x69, 0x69))
        self.add(key(0x69))  # this one came later, from a file
        self.write()
        self.assertEqual((m["code"], self.codes[0][7]), (0x6A, 0x6A))

    def test_a_change_that_was_not_saved(self):
        m = self.add(key(4))
        with patch("macros.write_profile", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.store.edit(m, [key(5)])
        self.assertEqual(m["steps"], [key(4)])

    def test_changed_elsewhere(self):
        a, b = self.add(key(4)), self.add(key(5))
        self.write()
        mine = self.raw
        self.raw = (b"zzz\0").ljust(512, b"\0")
        self.assertTrue(self.store.adopt(self.raw))
        self.assertTrue(self.store.adopt(self.raw))  # until somebody decides
        self.assertEqual(a["steps"], [key(4)])
        self.store.take(self.raw)
        self.assertEqual((a["steps"], b["code"]), ([text("zzz")], None))
        self.assertFalse(self.store.adopt(self.raw))
        # The other way: the copy goes back into a keyboard that was reset.
        self.write()
        self.raw = b"\xff" * 512
        self.assertFalse(self.store.adopt(self.raw))  # nothing there to choose
        self.assertTrue(self.store.pending(self.raw))
        self.write()
        self.assertEqual(split(self.raw)[0], b"zzz")
        self.assertNotEqual(self.raw, mine)

    def test_edit_finds_its_place(self):
        m = self.add(key(4))
        self.assertIsNone(self.store.edit(m, [key(5)]))
        self.assertTrue(self.store.edit(m, [text("привет")]))  # and says why
        self.assertEqual(m["place"], PC)
        with self.assertRaises(ValueError):
            self.store.edit(m, place=BOARD)
        self.assertEqual((m["place"], m["steps"]), (PC, [text("привет")]))
        self.assertIsNone(self.store.edit(m, [key(5)]))
        self.assertEqual(m["place"], PC)  # it does not go back by itself
        self.store.edit(m, place=BOARD)
        self.assertTrue(self.store.edit(m, repeat="hold"))
        self.assertEqual(m["place"], PC)
        for steps in ([key(0x68)], [key(4)] * 501, [key(3)]):
            with self.assertRaises(ValueError):
                self.store.edit(m, steps)
        self.assertEqual(m["steps"], [key(5)])
        self.assertEqual(Store(self.path).items, [m])
        self.raw = b"\1\x09\0".ljust(512, b"\0")
        self.store.adopt(self.raw)
        odd = self.store.items[-1]
        for change in ({"place": PC}, {"repeat": "hold"}):
            with self.assertRaises(ValueError):
                self.store.edit(odd, **change)
        self.store.edit(odd, name="new")
        self.assertEqual((odd["name"], odd["raw"]), ("new", "0109"))

    def test_damaged_file(self):
        self.add(key(4))
        good = json.loads(self.path.read_text("utf-8"))
        self.path.write_text(json.dumps({k: v for k, v in good.items() if k != "planned"}), "utf-8")  # from 1.1.0
        self.assertEqual(Store(self.path).items, good["macros"])
        for change in ({"macros": 5}, {"macros": [{}]}, {"version": 2}, {"macros": good["macros"] * 2},
                       {"macros": [{**good["macros"][0], "code": 5}]}, {"macros": [{**good["macros"][0], "steps": [pause(0)]}]},
                       {"macros": [{**good["macros"][0], "raw": "zz"}]},
                       {"macros": [{**good["macros"][0], "steps": [text("ж")]}]}, {"sent": "00"}, {"planned": "00"}):
            self.path.write_text(json.dumps({**good, **change}), "utf-8")
            store = Store(self.path)
            self.assertEqual(store.items, [], change)
            self.assertTrue(store.broken)
            self.assertTrue(self.path.with_name("macros-broken.json").exists())  # nothing is thrown away
            self.assertFalse(self.path.exists())
        self.path.write_text(json.dumps(good), "utf-8")
        self.assertEqual(len(Store(self.path).items), 1)


if __name__ == "__main__":
    unittest.main()
