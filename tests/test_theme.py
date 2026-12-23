"""The light and the dark look. No keyboard, no profile writes."""
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

import languages

languages.select_language(0)

import studio
import theme

SRC = Path(studio.__file__).parent


def luminance(color):
    parts = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in QColor(color).getRgbF()[:3]]
    return .2126 * parts[0] + .7152 * parts[1] + .0722 * parts[2]


def contrast(a, b):
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + .05) / (low + .05)


class Colours(unittest.TestCase):
    def test_text_can_be_read(self):
        """Text on every surface it is written on, in both looks and with every accent."""
        for dark in (True, False):
            for seed in [*theme.SEEDS.values(), "#ffee00", "#101010", "#ffffff"]:
                c = theme.scheme(seed, dark)
                for surface in ("surface", "surfaceContainerLow", "surfaceContainer", "surfaceContainerHigh"):
                    for ink in ("onSurface", "onSurfaceVariant"):
                        self.assertGreaterEqual(contrast(c[ink], c[surface]), 4.5, (dark, ink, surface))
                self.assertGreaterEqual(contrast(c["onPrimary"], c["primary"]), 4.5, (dark, seed))
                soft = theme.mix(c["surfaceContainer"], c["primary"], .22)
                self.assertGreaterEqual(contrast(c["onSoft"], soft), 4.5, (dark, seed))
                for ink, back in (("good", "surfaceContainer"), ("danger", "surfaceContainer"), ("nav", "surfaceContainer"),
                                  ("onlineInk", "onlineBack"), ("offlineInk", "offlineBack"), ("batteryInk", "batteryBack")):
                    self.assertGreaterEqual(contrast(c[ink], c[back]), 4.5, (dark, ink))

    def test_same_roles(self):
        self.assertEqual(set(theme.scheme("#5475be", True)), set(theme.scheme("#5475be", False)))
        self.assertGreater(luminance(theme.scheme("#5475be", False)["surface"]), .7)
        self.assertLess(luminance(theme.scheme("#5475be")["surface"]), .05)

    def test_no_colours_outside(self):
        """An interface colour written into a widget would not follow the look."""
        light = re.compile(r"(QColor|setStyleSheet)\(.*(#[0-9a-fA-F]{6}\b|white)|color:\s*(#|white)|solid (#|white)")
        found = []
        for name in ("studio", "widgets", "pages", "preferences", "layer_panel", "device", "glass", "slots", "looks", "ready", "updater"):
            for n, line in enumerate((SRC / f"{name}.py").read_text(encoding="utf-8").splitlines(), 1):
                if light.search(line) and "# LED" not in line:
                    found.append(f"{name}.py:{n} {line.strip()}")
        self.assertEqual(found, [])


class Switch(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name) / "studio.json"
        for patcher in (patch.object(studio, "STATE", self.state),
                        patch.object(studio, "PROFILE", Path(folder.name) / "profile.json"),
                        patch("studio.Connection.submit"), patch("pages.Hotkeys.save"),
                        patch.object(studio.QSystemTrayIcon, "show")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def window(self):
        w = studio.Studio()
        self.addCleanup(w.deleteLater)
        self.addCleanup(theme.activate, theme.scheme(theme.DEFAULT_SEED))
        return w

    def test_round_trip(self):
        w = self.window()
        self.assertEqual((w.look, w.dark()), ("dark", True))
        before = w.styleSheet()
        w.set_look("light")
        self.assertFalse(w.dark())
        self.assertNotEqual(w.styleSheet(), before)
        self.assertEqual(theme.now["surface"], w.roles["surface"])
        self.assertEqual(json.loads(self.state.read_text("utf-8"))["theme"], "light")
        again = self.window()
        self.assertEqual((again.look, again.dark()), ("light", False))
        w.set_look("dark")
        self.assertEqual(w.styleSheet(), before)

    def test_unknown_value(self):
        w = self.window()
        w.persist()
        for value in ("neon", 5, None, ["light"]):
            self.state.write_text(json.dumps({**json.loads(self.state.read_text("utf-8")), "theme": value}), "utf-8")
            self.assertEqual(self.window().look, "dark")

    def test_follows_windows(self):
        w = self.window()
        with patch("studio.windows_scheme", return_value=Qt.ColorScheme.Light) as scheme:
            w.set_look("system")
            self.assertFalse(w.dark())
            scheme.return_value = Qt.ColorScheme.Dark
            w.scheme_changed()
            self.assertEqual(w.roles["surface"], theme.scheme(w.seed, True)["surface"])
            scheme.return_value = Qt.ColorScheme.Unknown
            w.scheme_changed()
            self.assertTrue(w.dark())
            w.set_look("light")
            w.scheme_changed()
            self.assertFalse(w.dark())

    def test_everything_follows(self):
        w = self.window()
        w.set_look("light")
        header = next(w.effects.list.item(i) for i in range(w.effects.list.count())
                      if not w.effects.list.item(i).flags())
        self.assertEqual(header.foreground().color(), theme.color("faint"))
        self.assertIn(theme.now["onSurface"], w.chips[w.board.ink].styleSheet())
        self.assertTrue(w.settings_page.looks["light"].isChecked())
        w.set_seed("#a45637", False)
        self.assertFalse(w.dark())
        self.assertEqual(w.roles["surface"], theme.scheme("#a45637", False)["surface"])


if __name__ == "__main__":
    unittest.main()
