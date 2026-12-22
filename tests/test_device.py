"""The assistant and the device page, without a keyboard."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import languages

languages.select_language(0)

import device
import fx
import layers
import mix
from profiles import KEYS
import protocol
import studio
from firmware import update

try:
    from verify import Board, scale
except update.Missing as error:
    raise unittest.SkipTest(str(error))


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.link = protocol.Link()
        self.link.device = self.board = Board()
        self.link.pid = protocol.DONGLE
        self.link.streamer.version = 8

    def test_inspect(self):
        port, active, info = self.link.run("inspect", None)
        self.assertEqual((port, active), ("2,4 ГГц", False))
        self.assertEqual((info["version"], info["lost"], info["crc"]), (8, 0, None))
        self.assertEqual(len(info["times"]), self.link.ROUNDS)

    def test_inspect_gives_up_on_silence(self):
        with patch("protocol.exchange", side_effect=protocol.LinkError("silence")) as asked:
            info = self.link.inspect(None)
        self.assertEqual((asked.call_count, info["lost"], info["times"]), (3, 3, []))

    def test_lamp_covers_and_leaves(self):
        def shown():
            for _ in range(30):
                self.board.tick(16000000 // 83)
                self.board.render()
            return self.board.render()

        red = mix.pack([layers.layer("solid", 100, 0, stops=["#ff0000"])])
        with patch("native.settings", return_value=(10, 7, 2)) as settings:
            self.assertTrue(self.link.run("lamp", red)[2])
            self.assertEqual(shown(), scale(bytes([255, 0, 0]) * 81, 9))
            self.board.tick(9 * 16000000)  # the program is gone
            self.assertIsNone(shown())
            self.link.stage.reset()
            settings.return_value = (0, 7, 2)
            self.assertFalse(self.link.run("lamp", red)[2])
        self.assertEqual(self.board.erased, 0)


    def test_pulse_tells_a_restart_from_a_lost_link(self):
        clock = self.enterContext(patch("protocol.time.monotonic", return_value=1000.0))
        count = self.enterContext(patch("protocol.status", return_value=(9, 1, (65000).to_bytes(2, "little"))))

        def look(seconds, value):
            clock.return_value += seconds
            count.return_value = (9, 1, value.to_bytes(2, "little"))
            return self.link.pulse()

        self.assertIsNone(self.link.pulse())
        self.assertFalse(look(10, 65000 + 830 - 65536))  # wrapped around
        self.assertFalse(look(10, 294))                  # nothing drawn meanwhile
        self.assertTrue(look(10, 0))
        self.assertIsNone(look(700, 5))

    def test_quiet_dropout_is_noted(self):
        link = self.enterContext(patch("protocol.LINK", self.link))
        link.beat = (protocol.time.monotonic(), 5000)

        def reopen():
            link.device, link.pid, link.streamer.version = self.board, protocol.DONGLE, 8
            link.reopened()
            return False

        self.board.close = lambda: None
        self.board.cold()
        with patch.object(link, "open", side_effect=reopen), \
                patch.object(link, "hello", side_effect=protocol.LinkError("silence")):
            self.assertEqual(protocol.connect("probe")[0], "2,4 ГГц")
        self.assertEqual(len(link.news), 1)
        self.assertIn("it had restarted. Before that the check failed: silence", link.news[0])
        link.reopened()
        self.assertEqual(len(link.news), 1)  # told once


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module, name, file in ((studio, "PROFILE", "profile.json"), (studio, "STATE", "studio.json"),
                                   (device, "PROFILE", "profile.json")):
            self.enterContext(patch.object(module, name, folder / file))
        self.folder = folder
        self.submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(protocol.LINK.streamer, "version", 0))
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.addCleanup(self.w.close)

    def answer(self, port, active, version):
        protocol.LINK.streamer.version = version
        self.w.received("probe", None, (port, active, False), None)

    def test_states(self):
        self.assertEqual(device.state(self.w), "absent")
        for port, active, version, expected in (
                ("2,4 ГГц", None, 0, "wireless"), ("USB", None, 0, "factory"), ("USB", False, 7, "old"),
                ("2,4 ГГц", False, 7, "wireless"), ("2,4 ГГц", False, 8, "ready"), ("USB", True, 8, "ready")):
            with self.subTest(expected=expected, port=port):
                self.answer(port, active, version)
                self.assertEqual(device.state(self.w), expected)
        self.w.received("probe", None, None, "gone")
        self.assertEqual(device.state(self.w), "absent")

    def test_assistant(self):
        a = self.w.assistant
        self.w.switch(5)
        self.assertFalse(a.install.isEnabled())
        self.assertEqual(a.stage, 0)
        a.play()
        lit = {KEYS[i][0] for i, colour in enumerate(a.board.colors) if colour != "#000000"}
        self.assertEqual(lit, set(a.HINT))
        self.answer("USB", None, 0)
        with patch.object(update, "factory", side_effect=update.Missing("no")):
            a.refresh()
            a.risk.setChecked(True)
            self.assertTrue(a.sources[1].isVisible())
            self.assertTrue(a.file.text.isVisible())
            self.assertFalse(a.flash.text.isVisible())
            self.assertFalse(a.install.isEnabled())
        with patch.object(update, "factory", return_value=b"x"):
            a.refresh()
            self.assertTrue(a.install.isEnabled())
            with patch.object(a.settings, "prepare") as prepare:
                a.install.click()
            prepare.assert_called_once_with("v9")
            self.assertFalse(a.risk.isChecked())
            self.assertTrue(a.settings.risk.isChecked())
            self.answer("USB", False, 8)
            a.refresh()
            self.assertTrue(a.begin.isVisible())
            self.assertFalse(a.install.isVisible())
            self.assertFalse(a.steps.isVisible())
            a.play()
            self.assertGreater(len(set(a.board.colors)), 10)
            a.begin.click()
        self.assertEqual(self.w.pages.currentIndex(), 0)
        self.assertFalse(a.player.isActive())
        for page, tile in enumerate(a.tiles.findChildren(device.Tile)):
            tile.click()
            self.assertEqual(self.w.pages.currentIndex(), page)

    def test_badge(self):
        self.w.open_device()
        self.assertEqual(self.w.pages.currentIndex(), 5)
        self.answer("USB", False, 8)
        self.w.open_device()
        self.assertEqual((self.w.pages.currentIndex(), self.w.settings_page.stack.currentIndex()), (4, 5))
        self.w.settings_page.reject()
        self.assertEqual(self.w.pages.currentIndex(), 0)

    def test_facts(self):
        self.answer("USB", False, 8)
        self.w.open_device()
        page = self.w.settings_page.device
        self.assertIn("inspect", [c.args[0] for c in self.submit.call_args_list])
        info = dict(port="USB", version=8, crc="1f947630", times=[1.0, 2.0, 9.0], lost=1)
        self.w.received("inspect", None, ("USB", False, info), None)
        shown = {key: value.text() for key, value in page.values.items()}
        self.assertEqual(shown["firmware"], "Rainy Studio V8.1  ·  в настройках есть V9")
        self.assertEqual((shown["delay"], shown["lost"]), ("2 / 9 ms", "1 / 4"))
        self.w.received("probe", None, None, "gone")
        page.refresh()
        self.assertEqual(page.values["firmware"].text(), "—")
        self.assertFalse(any(b.isEnabled() for b, _ in page.lamps))

    def test_lamp_puts_the_light_back(self):
        self.answer("USB", False, 8)
        self.w.open_device()
        page = self.w.settings_page.device
        page.toggle_lamp("#ff0000")
        self.assertEqual(self.submit.call_args.args[0], "lamp")
        self.assertTrue(page.lamps[0][0].isChecked())
        self.w.switch(0)
        self.assertIn("reset", [c.args[0] for c in self.submit.call_args_list])
        self.assertFalse(page.lamp_timer.isActive())
        # A running effect stops for the test and plays again after it.
        self.w.effects.select_mode(("pc", 0))
        self.w.effects.send()
        self.w.open_device()
        page.toggle_lamp("#ffffff")
        self.assertFalse(self.w.effects.streaming)
        page.toggle_lamp("#ffffff")
        self.assertTrue(self.w.effects.streaming)
        self.w.effects.stop()
        # The light is off on the keyboard: say so and stop asking.
        page.toggle_lamp("#0000ff")
        self.w.received("lamp", None, ("USB", False, False), None)
        self.assertIsNone(page.lamp)

    def test_keys(self):
        self.w.switch(4)
        self.w.settings_page.stack.setCurrentIndex(5)
        page = self.w.settings_page.device
        with patch.object(fx.PRESSES, "poll"), patch.object(fx.PRESSES, "held", return_value={3}), \
                patch.object(self.w, "isActiveWindow", return_value=True) as front:
            page.toggle_keys()
            fx.PRESSES.seen.update({3, 4})
            page.watch_keys()
            self.assertEqual(page.seen, {3, 4})
            front.return_value = False
            fx.PRESSES.seen.add(5)
            page.watch_keys()
            self.assertEqual(page.seen, {3, 4})
            self.w.switch(0)
        self.assertFalse(page.testing)
        self.assertFalse(page.key_timer.isActive())

    def test_keys_page_says_why_it_is_empty(self):
        self.w.switch(2)
        self.w.received("fn", None, None, "gone")
        self.assertEqual(self.w.fn.title.text(), device.OFFLINE)
        self.assertFalse(self.w.fn.capture_button.isEnabled())
        self.submit.reset_mock()
        self.answer("USB", False, 8)
        self.assertIn("fn", [c.args[0] for c in self.submit.call_args_list])
        self.w.fn.backup = {0: (5,) * 81, 1: (4,) * 81, "knobs": {0: (170, 169), 1: (170, 169)}}
        self.w.received("fn", None, ("USB", False, ((4,) * 81, (5,) * 81, {0: (170, 169), 1: (170, 169)})), None)
        self.assertTrue(self.w.fn.capture_button.isEnabled())
        self.assertTrue(all(b.isEnabled() for b in self.w.fn.knob_buttons))

    def test_report_keeps_secrets(self):
        self.w.library["Secret name"] = (["#000000"] * 81, 100)
        self.w.rules["secret.exe"] = "Secret name"
        (self.folder / "errors.log").write_text(f"line {Path.home()}\\x", "utf-8")
        text = device.report(self.w, dict(port="USB", version=8, crc="1f947630", times=[1.0], lost=0))
        self.assertNotIn("secret", text.casefold())
        self.assertNotIn(str(Path.home()), text)
        self.assertIn("1f947630", text)
        self.assertIn("line ~", text)

    def test_translated(self):
        """Every Russian line of the new pages is in the table of all languages."""
        tree = ast.parse(Path(device.__file__).read_text("utf-8"))
        words = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                 and any("а" <= c <= "я" for c in n.value.casefold())}
        self.addCleanup(languages.select_language, languages.LANG)
        for index in range(1, len(languages.LANGS)):
            languages.select_language(index)
            self.assertEqual({w for w in words if languages.tr(w) == w}, set(), languages.LANGS[index])


if __name__ == "__main__":
    unittest.main()
