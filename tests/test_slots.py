"""Firmware V9 behind the program: slots, mix keys, the idle time, the window."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import languages

languages.select_language(0)

import fx
import layers
import mix
import native
import protocol
import studio
from firmware import update

try:
    from verify import STATE, Board, frame_of, plain, scale
except update.Missing as error:
    raise unittest.SkipTest(str(error))


def colour(text):
    return scale(bytes.fromhex(text[1:]) * 81, 9)


class PackTests(unittest.TestCase):
    def test_every_effect_comes_back(self):
        for effect in layers.OPTIONS:
            params = {p.key: p.check(p.default if p.kind != "slider" else p.hi) for p in effect.params}
            if effect.palette:
                params["stops"] = ["#102030", "#ff00aa"]
            item = layers.layer(effect.id, 70, 3, [0, 7, 80], **params)
            back = mix.unpack(mix.pack([item], ["#123456"] * fx.N, fed=True))
            self.assertEqual(back, [item], effect.id)
            self.assertEqual(layers.checked(back), back)

    def test_order_and_damage(self):
        items = [layers.layer("stars", 60, 1), layers.layer("aurora", 90, 0)]
        blob = mix.pack(items)
        self.assertEqual([i["effect"] for i in mix.unpack(blob)], ["stars", "aurora"])
        self.assertIn(" + ", mix.title(blob))
        for bad in (b"", blob[:60], b"\2" + blob[1:], blob[:4] + b"\xff" + blob[5:]):
            self.assertIsNone(mix.unpack(bad))
        self.assertEqual(mix.title(None), "?")


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.link = protocol.Link()
        self.link.device = self.board = Board()
        self.link.pid = protocol.DONGLE
        self.board.dispatch()  # the keyboard has been drawing for long when a program asks
        self.link.streamer.version = protocol.version(self.board)
        self.board.cpu.mem_write(0x80874, bytes([0, 10, 9]))
        for name, value in (("settings", (10, 9, 2)), ("save", None), ("command", None), ("color", (1, 2))):
            self.enterContext(patch("native." + name, return_value=value))

    def wish(self, n):
        self.board.cpu.mem_write(STATE + 503, bytes([n]))
        self.board.dispatch()
        self.board.tick(16000000)

    def test_retry_after_bad_read(self):
        blob = mix.pack(plain("#123456"))
        self.link.run("keep_mix", (blob, 2))
        with patch("protocol.slot_read", return_value=None):
            self.assertIsNone(self.link.slots()[2]["blob"])
        self.assertEqual(self.link.slots()[2]["blob"], blob)
        with patch("protocol.ask") as ask:
            self.assertIsNone(protocol.slot_read(self.board, 0, 65535, 0))
            ask.assert_not_called()

    def test_slots(self):
        blobs = {n: mix.pack(plain(c)) for n, c in ((0, "#c80000"), (3, "#0000c8"))}
        for n, blob in blobs.items():
            self.link.run("keep_mix", (blob, n))
        states = self.link.run("slots", None)[2]
        self.assertEqual([s["filled"] for s in states], [True, False, False, True, False])
        self.assertEqual({n: states[n]["blob"] for n in blobs}, blobs)
        self.assertTrue(states[3]["chosen"])
        self.link.run("choose", 0)
        self.assertEqual(frame_of(self.board), colour("#c80000"))
        self.link.run("choose", protocol.NOBODY)
        self.assertIsNone(frame_of(self.board))
        self.assertFalse(self.link.mix)
        with self.assertRaises(protocol.Rejected):
            self.link.run("choose", 2)

    def test_old_firmware_is_told_apart(self):
        self.link.streamer.version = 8
        for action, data in (("slots", None), ("choose", 1), ("idle", 1), ("mix_keys", None), ("keep_mix", (b"x", 1))):
            with self.assertRaises(protocol.LinkError) as caught:
                self.link.run(action, data)
            self.assertIn("V10", str(caught.exception))

    def test_a_key_overrules_the_effect(self):
        self.link.run("keep_mix", mix.pack(plain("#c80000")))
        job = (mix.pack(plain("#0000c8")), None, 100)
        self.assertEqual(self.link.run("play", job)[1:], (True, True))
        self.assertEqual(frame_of(self.board), colour("#0000c8"))
        self.wish(1)
        self.link.stage.at -= 9
        self.assertEqual(self.link.run("play", job)[1:], (False, protocol.TAKEN))
        self.assertEqual(frame_of(self.board), colour("#c80000"))
        # Started anew by the user it plays again.
        self.assertEqual(self.link.run("play", job)[1:], (True, True))
        self.assertEqual(frame_of(self.board), colour("#0000c8"))

    def test_a_key_overrules_the_colouring(self):
        self.link.run("keep_mix", mix.pack(plain("#c80000")))
        frame = bytes([9, 9, 9]) * 81
        with patch("protocol.confirm_output"):
            self.link.run("send", frame)
            self.wish(1)
            self.assertEqual(self.link.run("restore", frame)[2], protocol.TAKEN)
            self.assertEqual(frame_of(self.board), colour("#c80000"))
            self.link.run("send", frame)
        self.assertEqual(frame_of(self.board), scale(frame, 9))

    def test_sleep_is_not_a_key(self):
        job = (mix.pack(plain("#0000c8")), None, 100)
        self.link.run("play", job)
        self.board.cold()
        self.link.stage.at -= 9
        self.assertEqual(self.link.run("play", job)[1:], (True, True))

    def test_idle(self):
        self.link.run("idle", 7)
        self.assertEqual((self.link.idle, protocol.mix_status(self.board)["idle"]), (7, 7))


class KeyTests(unittest.TestCase):
    def test_only_free_digits_change(self):
        codes = [0] * 81
        for n in range(5):
            codes[16 + n] = 0x1E + n
        codes[18] = 0x7F02
        with patch("native.mapping", side_effect=lambda dev, layer: tuple(codes)), patch("native.write_key", side_effect=lambda dev, layer, idx, code: codes.__setitem__(idx, code)) as write:
            (fn, _), busy = native.mix_keys(None)
            self.assertEqual(fn[16:21], (0x7E40, 0x7E41, 0x7F02, 0x7E43, 0x7E44))
            self.assertEqual((busy, write.call_count), ([3], 4))
            native.mix_keys(None)
            self.assertEqual(write.call_count, 4)
        self.assertTrue(all(native.known(code) for code in native.MIXES))


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "PROFILE", folder / "profile.json"))
        self.enterContext(patch.object(studio, "STATE", folder / "studio.json"))
        self.submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(protocol.LINK.streamer, "version", 9, create=True))
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(self.w.close)

    def test_open_drawing(self):
        from slots import Slots
        drawing = [f"#{k:06x}" for k in range(81)]
        panel = self.w.effects.layers
        window = Slots(panel)
        blob = mix.pack([layers.layer("breath", 100, 0)], drawing)
        self.assertIsNone(mix.unpack(blob[:-1]))
        window.states = [{"blob": blob}]
        window.open(0)
        self.assertEqual(self.w.board.colors, drawing)
        self.assertEqual(panel.packed(), blob)

    def test_window(self):
        from slots import Slots
        panel = self.w.effects.layers
        panel.show_items(layers.demo())
        window = self.w.slots = Slots(panel)
        self.assertFalse(window.keys.isEnabled())
        blob = mix.pack([layers.layer("stars", 60, 1), layers.layer("aurora", 90, 0)])
        empty = {"filled": False, "chosen": False}
        states = [dict(filled=True, chosen=True, blob=blob)] + [empty] * 4
        self.w.received("slots", None, ("USB", False, states), None)
        self.assertEqual(window.rows[0]["play"].text(), "Остановить")
        self.assertEqual(window.rows[1]["name"].text(), "Пусто")
        self.assertFalse(window.rows[1]["play"].isEnabled())
        window.play(0)
        self.assertEqual(self.submit.call_args.args, ("choose", protocol.NOBODY))
        self.w.received("choose", protocol.NOBODY, ("USB", False, True), None)
        self.assertEqual(self.submit.call_args.args, ("slots",))
        self.w.received("slots", None, ("USB", False, states), None)
        window.store(2)
        self.assertEqual(self.submit.call_args.args[1][1], 2)
        self.w.received("slots", None, ("USB", False, states), None)
        window.open(0)
        self.assertEqual([i["effect"] for i in panel.mix.items], ["stars", "aurora"])
        self.w.slots = None

    def test_key_stops_the_program(self):
        e = self.w.effects
        self.w.received("probe", None, ("USB", False, False), None)
        e.streaming = True
        self.w.received("play", (b"", None, 100), ("USB", False, protocol.TAKEN), None)
        self.assertFalse(e.streaming)
        self.assertIn("Микс выбран", self.w.status.text())
        self.assertFalse(self.w.port.property("offline"))

    def test_idle_is_handed_over_once_settled(self):
        self.w.received("probe", None, ("2,4 ГГц", False, False), None)
        with patch.object(protocol.LINK, "idle", 0):
            self.submit.reset_mock()
            self.w.automation.hand_over()
            self.submit.assert_called_once_with("slots")  # once, for the tray menu
            self.w.automation.wanted = None
            self.submit.reset_mock()
            self.w.automation.hand_over()
            self.submit.assert_not_called()
            self.w.automation.hand_over()
            self.assertEqual(self.submit.call_args.args, ("idle", self.w.power["rest_after"]))


if __name__ == "__main__":
    unittest.main()
