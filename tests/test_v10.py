"""The effects that came with firmware V10, and a keyboard that does not have it yet."""
import re
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox

import languages

languages.select_language(0)

import fx
import layer_panel
import layers
import mix
import protocol
import studio

TIP = "Нужна прошивка V10. Она есть в настройках."


class CatalogTests(unittest.TestCase):
    def test_the_list(self):
        self.assertEqual(len(mix.V10), 13)
        self.assertEqual([e.id for e in fx.EFFECTS[-13:]], list(mix.V10))  # new ones go to the end
        self.assertEqual({e.id for e in fx.EFFECTS}, set(mix.EFFECTS) - {"solid"})
        self.assertEqual(len({e.name for e in fx.EFFECTS}), len(fx.EFFECTS))
        for effect in fx.EFFECTS:
            self.assertLessEqual(len(effect.params), 7, effect.id)
            self.assertLessEqual(len(effect.palette or ()), 6, effect.id)
            self.assertEqual(effect.audio, effect.id in mix.SOUND, effect.id)

    def test_every_text_has_eight_languages(self):
        source = Path(languages.__file__).read_text(encoding="utf-8")
        known = {}
        for block in re.findall(r'group\("""(.*?)"""\)', source, re.S):
            rows = [row.strip().split("|") for row in block.strip().splitlines()]
            self.assertEqual((len(rows), len({len(row) for row in rows})), (8, 1), rows[0][:3])
            known.update((words[0], words) for words in zip(*rows))
        for effect in fx.EFFECTS:
            for text in (effect.id, effect.name, *(p.label for p in effect.params),
                         *(o for p in effect.params for o in p.options or ())):
                self.assertIn(text, known, effect.id)
                self.assertTrue(all(known[text]), text)

    def test_colours_stay_in_range_at_every_limit(self):
        class Ears:
            bass = level = 0.0

            def read(self):
                return [self.bass] * 16

        for name in mix.V10:
            effect = fx.BY_ID[name]
            for limit in ("lo", "hi"):
                values = {p.key: getattr(p, limit) if p.kind == "slider" else len(p.options) - 1 if p.kind == "choice"
                          else limit == "hi" for p in effect.params}
                for stops in (["#ff0000"], effect.palette):
                    with self.subTest(effect=name, limit=limit, stops=len(stops)):
                        c = fx.Ctx()
                        c.p, c.stops, c.audio, c.dt, c.t, c.u = values, [fx.rgb(s) for s in stops], Ears(), 0.1, 0.0, 0.0
                        effect.reset()
                        frames = set()
                        for n in range(200):
                            c.u += c.dt * values.get("speed", 5) / 5
                            c.presses = [n % 81] if effect.reactive and n % 20 == 0 else []
                            c.audio.bass = float(n % 9 < 2)
                            frame = effect.render(c)
                            self.assertEqual(len(frame), 81)
                            # Sums may pass 255, the mixer cuts them. Nothing goes below zero.
                            self.assertGreaterEqual(min(min(colour) for colour in frame), -1e-6)
                            frames.add(tuple(int(v) for colour in frame for v in colour))
                        self.assertGreater(len(frames), 5)
                effect.reset()

    def test_colours_may_go_while_it_plays(self):
        """A palette of two instead of six in the middle of an effect."""
        ears = Mock(bass=0.5, level=0.5, read=lambda: [0.5] * 16)
        for effect in fx.EFFECTS:
            with self.subTest(effect=effect.id):
                c = fx.Ctx()
                c.p, c.audio, c.dt, c.t, c.u = {p.key: p.default for p in effect.params}, ears, 0.1, 0.0, 0.0
                c.drawing, c.stats = [(90, 90, 90)] * 81, Mock(read=lambda: (0.5, 0.5))
                effect.reset()
                self.addCleanup(effect.reset)
                for n in range(240):
                    c.stops = [fx.rgb("#%02x8040" % (40 * k)) for k in range(6 if n % 80 < 40 else 1)]
                    c.t += c.dt
                    c.u += c.dt
                    c.presses = [n % 81] if n % 9 == 0 else []
                    self.assertEqual(len(effect.render(c)), 81)

    def test_what_a_mix_needs(self):
        old, new = layers.layer("fire", 100, 0), layers.layer("garland", 100, 0)
        self.assertEqual((mix.needs([old]), mix.needs([old, new])), (8, 10))
        self.assertEqual(mix.needs([old, {**new, "enabled": False}]), 8)


class OldFirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(protocol.LINK.streamer, "version", 0, create=True))
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.addCleanup(self.w.close)
        self.e = self.w.effects
        self.e.engine.audio.start = Mock()

    def answer(self, version, active=False):
        protocol.LINK.streamer.version = version
        self.w.received("probe", None, ("USB", active, False), None)

    def enabled(self, name):
        row = self.e.list.item(self.e.rows["pc", fx.EFFECTS.index(fx.BY_ID[name])])
        return bool(row.flags() & Qt.ItemIsEnabled), row.toolTip()

    def pick(self, name):
        self.e.select_mode(("pc", fx.EFFECTS.index(fx.BY_ID[name])))

    def test_new_effects_are_grey_until_v10(self):
        self.assertEqual(self.enabled("garland"), (True, ""))       # no keyboard yet: look around
        for version in (8, 9):
            self.answer(version)
            self.assertEqual({self.enabled(name) for name in mix.V10}, {(False, TIP)})
            self.assertEqual(self.enabled("fire"), (True, ""))
            self.assertTrue(self.e.builder.isEnabled())
            self.assertFalse(self.e.get.isVisible())
        self.w.change_language(1)
        self.assertEqual(self.enabled("garland"), (False, "Firmware V10 is needed. You find it in the settings."))
        self.assertEqual(self.enabled("fire"), (True, ""))
        self.w.change_language(0)
        self.w.received("probe", None, None, "gone")                # a lost cable changes nothing
        self.assertEqual(self.enabled("garland"), (False, TIP))
        self.answer(10)
        self.assertEqual({self.enabled(name) for name in mix.V10}, {(True, "")})

    def test_factory_firmware_and_back(self):
        self.answer(0, None)
        self.assertEqual({self.enabled(n)[0] for n in ("garland", "fire")}, {False})
        self.answer(9)
        self.assertEqual([self.enabled(n)[0] for n in ("garland", "fire")], [False, True])
        self.answer(10)
        self.assertEqual([self.enabled(n)[0] for n in ("garland", "fire")], [True, True])

    def test_a_running_new_effect_waits_for_v10(self):
        self.answer(10)
        self.pick("garland")
        self.e.send()
        self.assertTrue(self.e.streaming)
        self.answer(9)
        self.assertFalse(self.e.streaming)
        self.assertIsNone(self.e.pc_kind())
        self.w.resume()
        self.assertFalse(self.e.streaming)
        self.assertEqual(self.w.resume_effect, "garland")
        self.answer(10)
        QApplication.processEvents()
        self.assertTrue(self.e.streaming)
        self.assertEqual(self.e.pc_kind(), fx.EFFECTS.index(fx.BY_ID["garland"]))
        self.e.stop()

    def test_a_link_that_drops_behind_an_answer(self):
        """The answer arrives when the link is gone already: version 0 says nothing about the firmware."""
        self.answer(9)
        self.w.resume_effect = "garland"
        self.answer(0)
        QApplication.processEvents()
        self.assertEqual(self.enabled("garland"), (False, TIP))
        self.assertFalse(self.e.streaming)

    def test_an_old_effect_goes_on(self):
        self.answer(10)
        self.pick("fire")
        self.e.send()
        self.answer(9)
        self.assertTrue(self.e.streaming)
        self.assertIsNotNone(self.e.onboard())
        self.e.stop()

    def test_a_mix_with_new_effects_is_streamed_as_frames(self):
        self.answer(9)
        self.w.play_mix([layers.layer("snowfall", 100, 0)])
        self.assertTrue(self.e.streaming)
        self.assertIsNone(self.e.onboard())
        protocol.LINK.streamer.version = 10
        self.assertIsNotNone(self.e.onboard())
        self.e.stop()

    def test_the_constructor(self):
        self.answer(9)
        panel = self.e.layers
        panel.show_items([layers.layer("fire", 100, 0)])

        def states():
            return {panel.effect.itemData(n): panel.effect.model().item(n).isEnabled() for n in range(panel.effect.count())}

        self.assertEqual({name for name, on in states().items() if not on}, set(mix.V10))
        rows = {}

        class Menu(QMenu):
            def exec(self, *_):
                rows.update((a.text(), a.isEnabled()) for part in self.findChildren(QMenu) for a in part.actions())

        with patch.object(layer_panel, "QMenu", Menu):
            panel.add_menu()
        self.assertEqual((rows["Гирлянда"], rows["Огонь"]), (False, True))
        self.assertIsNotNone(panel.packed())
        with patch.object(QMessageBox, "information") as told:
            panel.show_items([layers.layer("garland", 100, 0)])
            self.assertIsNone(panel.packed())
        self.assertEqual(told.call_args.args[-1], TIP)
        self.answer(10)
        self.assertTrue(all(states().values()))
        self.assertIsNotNone(panel.packed())


if __name__ == "__main__":
    unittest.main()
