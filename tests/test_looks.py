"""The .rainy files, the ready mixes, undo and order of the layers, the tray menu."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

import languages

languages.select_language(0)

import configs
import fx
import layers
import looks
import mix
import protocol
import ready
import studio

SNAP = ((4,) * 81, (5,) * 81)
MIX = [layers.layer("stars", 60, 1), layers.layer("aurora", 90, 0, speed=7)]


class FileTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "a.rainy"
        self.parts = {"colors": [["#102030"] * 81, 70], "mix": MIX, "layout": configs.pack(SNAP)}

    def test_round_trip(self):
        looks.write(self.path, "Моё", self.parts)
        name, parts = looks.read(self.path)
        self.assertEqual((name, parts["mix"], parts["layout"]), ("Моё", MIX, self.parts["layout"]))
        self.assertEqual(parts["colors"], (["#102030"] * 81, 70))
        for key in self.parts:
            looks.write(self.path, "x", {key: self.parts[key]})
            self.assertEqual(list(looks.read(self.path)[1]), [key])

    def test_import_legacy_rainy_layout(self):
        layout = dict(self.parts["layout"], knobs=[[170, 169], [170, 169]])
        looks.write(self.path, "old", {"layout": layout})
        _, parts = looks.read(self.path)
        self.assertEqual(configs.unpack(parts["layout"]), {"layers": {0: list(SNAP[1]), 1: list(SNAP[0])}})

    def test_only_what_was_chosen_is_inside(self):
        looks.write(self.path, "x", {"mix": MIX})
        self.assertEqual(set(json.loads(self.path.read_text("utf-8"))["rainy"]), {"name", "mix"})

    def test_strangers(self):
        good = {"model": configs.MODEL, "version": 1, "rainy": {"name": "x", "mix": MIX}}

        def change(**new):
            return {**good, "rainy": {**good["rainy"], **new}}

        bad_layout = configs.pack(SNAP)
        bad_layout["fn"] = bad_layout["fn"][:-1]
        for data in ([], {}, {**good, "model": "other"}, {**good, "extra": 1}, {**good, "version": True},
                     {**good, "version": 0}, {**good, "rainy": {"name": "x"}}, change(name=5), change(command="x"),
                     change(mix=[]), change(mix=[{"effect": "nope"}]), change(mix=MIX * 4), change(colors=5),
                     change(colors=[["#102030"] * 80, 70]), change(colors=[["#102030"] * 81, 700]),
                     change(colors=[["#102030"] * 81, 7, 7]), change(layout=bad_layout), change(layout=None)):
            self.path.write_text(json.dumps(data), "utf-8")
            with self.assertRaises(ValueError, msg=str(data)[:80]) as caught:
                looks.read(self.path)
            self.assertIn("не профиль", str(caught.exception))
        self.path.write_text(json.dumps({**good, "version": 2, "new": 1}), "utf-8")
        with self.assertRaisesRegex(ValueError, "новой версии"):
            looks.read(self.path)

    def test_names(self):
        self.assertEqual(looks.clean("  a\n\u202eb  " + "x" * 90), ("a b " + "x" * 90)[:40])
        self.assertEqual(looks.free("a", {"a", "a 2"}), "a 3")
        with self.assertRaises(ValueError):
            looks.write(self.path.with_suffix(".json"), "x", {"mix": MIX})
        with self.assertRaises(ValueError):
            looks.write(looks.PROFILE.parent / "a.rainy", "x", {"mix": MIX})


class ReadyTests(unittest.TestCase):
    def test_every_mix(self):
        self.assertEqual(len(ready.MIXES), 15)
        for name, items in ready.MIXES.items():
            self.assertEqual(layers.strict(deepcopy(items)), items, name)
            for item in items:
                allowed = {p.key for p in layers.CATALOG[item["effect"]].params} | {"stops"}
                self.assertLessEqual(set(item["params"]), allowed, name)
            self.assertIsNotNone(mix.pack(items, fed=True), name)
            moving, best = ready.Moving(items), 0
            for _ in range(60):
                frame = moving.colors(0.05)
                best = max(best, sum(c != "#000000" for c in frame))
            self.assertGreater(best, 40, name)
        self.assertEqual([n for n, i in ready.MIXES.items() if mix.missing(i)], ["Дискотека"])


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        home = self.folder / "home"
        self.enterContext(patch.object(studio, "PROFILE", home / "profile.json"))
        self.enterContext(patch.object(studio, "STATE", home / "studio.json"))
        self.submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(self.w.close)
        self.panel = self.w.effects.layers
        self.panel.show_items(layers.demo())
        self.panel.start_history()
        self.panel.arrows()

    def names(self):
        return [i["effect"] for i in self.panel.mix.items]

    def test_undo(self):
        p, w = self.panel, self.w
        w.effects.builder.click()
        start = self.names()
        self.assertFalse(p.back.isEnabled())
        p.insert(False)
        p.note()
        p.set_opacity(10)
        p.set_opacity(40)
        p.note()
        self.assertEqual(len(p.past), 2)
        kept = p.mix.items[2]
        w.undo()
        self.assertEqual(p.mix.items[0]["opacity"], 75)
        w.undo()
        self.assertEqual(self.names(), start)
        self.assertIn(kept, p.mix.items)
        self.assertTrue(any(i is kept for i in p.mix.items))  # its animation runs on
        w.undo()
        w.redo()
        w.redo()
        self.assertEqual(p.mix.items[0]["opacity"], 40)
        self.assertFalse(p.forward.isEnabled())
        w.undo()
        p.list.setCurrentRow(0)
        p.delete()
        w.redo()  # another change was made: nothing to repeat
        self.assertEqual(self.names(), start)
        # The colouring is left alone while the animations are on screen.
        before = w.current()
        w.history.append((["#000000"] * 81, 5))
        w.effects.toggle_layers()
        w.undo()
        self.assertEqual(w.current(), before)

    def mouse(self, widget, kind, at):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        kind = {"press": QEvent.MouseButtonPress, "move": QEvent.MouseMove, "release": QEvent.MouseButtonRelease}[kind]
        held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        at = QPointF(at)
        QApplication.sendEvent(widget, QMouseEvent(kind, at, widget.mapToGlobal(at), button, held, Qt.NoModifier))

    def test_drag(self):
        p = self.panel
        self.w.show()
        self.w.effects.builder.click()
        self.app.processEvents()
        start = self.names()
        view = p.list.viewport()

        def centre(n):
            return p.list.visualItemRect(p.list.item(n)).center()

        def drag(first, last):
            a, b = centre(first), centre(last)
            self.mouse(view, "press", a)
            step = 3 if b.y() > a.y() else -3
            for y in range(a.y(), b.y() + step * 30, step):
                at = type(a)(a.x(), y)
                self.mouse(view, "move", at)
            return at

        at = drag(0, 2)
        self.assertEqual(self.names(), start[1:] + start[:1])  # in place before it is let go
        self.assertEqual([p.list.item(n).text() for n in range(3)],
                         [languages.tr(layers.CATALOG[e].name) for e in self.names()])
        self.mouse(view, "release", at)
        self.assertEqual((p.index, p.list.currentRow(), p.item["effect"]), (2, 2, start[0]))
        p.note()
        p.undo()
        self.assertEqual(self.names(), start)
        self.assertEqual(p.item["effect"], start[0])  # the same layer stays chosen
        self.mouse(view, "release", drag(2, 0))
        self.assertEqual(self.names(), start[2:] + start[:2])
        self.assertTrue(all(i["enabled"] for i in p.mix.items))
        # A click chooses, a click on the tick switches off.
        for at in (centre(1), type(at)(centre(2).x() * 0 + 12, centre(2).y())):
            self.mouse(view, "press", at)
            self.mouse(view, "release", at)
        self.assertEqual([i["enabled"] for i in p.mix.items], [True, True, False])
        self.assertEqual(self.names(), start[2:] + start[:2])

    def test_a_layer_always_has_keys(self):
        p, w = self.panel, self.w
        w.show()
        w.effects.builder.click()
        self.app.processEvents()
        board = w.effects.board

        def sweep(*keys):
            points = [board.boxes[k].center() for k in keys]
            self.mouse(board, "press", points[0])
            for at in points:
                self.mouse(board, "move", at)
            self.mouse(board, "release", points[-1])
            return p.item["keys"]

        self.assertEqual(sweep(20, 21, 22, 21), [20, 21, 22])
        self.assertEqual(sweep(30), [20, 21, 22, 30])
        self.assertEqual(sweep(21, 22, 23), [20, 30])
        p.zone.activated.emit(p.zone.findData("Свои клавиши"))
        self.assertEqual(p.item["keys"], [20, 30])
        self.assertEqual(sweep(30, 20), [20])  # a sweep never takes the last one
        self.assertEqual(sweep(20, 21), list(range(81)))  # a click does, and fills the board
        self.assertEqual(p.zone.currentText(), "Все")
        # An older mix may still hold an empty layer: it is marked and can be mended.
        p.show_items([layers.layer("cross", keys=[]), layers.layer("aurora", 90, 0)])
        self.assertIn("· 0", p.list.item(0).text())
        self.assertIn("не виден", p.list.item(0).toolTip())
        sweep(5)
        self.assertNotIn("· 0", p.list.item(0).text())

    def test_the_card_belongs_to_what_is_shown(self):
        e = self.w.effects
        self.w.show()
        e.builder.click()
        self.assertTrue(e.custom.isVisible())
        self.assertIn(languages.tr(layers.CATALOG[self.panel.item["effect"]].name), e.title.text())
        e.builder.click()  # back to the list, the mix stays chosen
        self.assertFalse(e.custom.isVisible() or e.reset_button.isVisible())
        self.assertEqual(e.title.text(), "Конструктор")
        self.assertTrue(e.apply.isVisible())
        e.select_mode(("pc", 0))
        self.assertTrue(e.custom.isVisible())
        self.panel.insert(False, "solid")
        self.assertEqual(self.names()[0], "solid")

    def test_sliders_do_not_travel_when_built(self):
        from widgets import SmoothSlider
        e = self.w.effects
        self.w.show()
        e.select_mode(("pc", next(k for k, x in enumerate(fx.EFFECTS) if x.id == "stars")))
        self.app.processEvents()

        def sliders():
            return e.settings.findChildren(SmoothSlider)

        self.assertTrue(all(s.shown == s.value() and s.glide.state() == s.glide.State.Stopped for s in sliders()))
        before = sliders()
        e.set_stops(e.stops()[::-1])
        self.assertEqual([id(s) for s in before], [id(s) for s in sliders()])  # not even built anew
        self.assertEqual(len(e.stops()), 3)

    def test_drag_a_colour(self):
        from PySide6.QtCore import QEvent, QPointF
        from PySide6.QtGui import QMouseEvent
        from pages import ColorStop
        e = self.w.effects
        self.w.show()
        e.select_mode(("pc", next(k for k, x in enumerate(fx.EFFECTS) if x.id == "gradient")))
        e.set_stops(["#ff0000", "#00ff00", "#0000ff"])
        self.app.processEvents()

        def mouse(dot, kind, x, button=Qt.LeftButton):
            """x: where the pointer is in the row."""
            at = QPointF(x - dot.x(), 13)
            held = Qt.NoButton if kind == QEvent.MouseButtonRelease else button
            QApplication.sendEvent(dot, QMouseEvent(kind, at, dot.mapToGlobal(at), button, held, Qt.NoModifier))

        def dots():
            return e.palette.findChild(ColorStop).dots

        with patch.object(e, "edit_color") as clicked:
            first, second, third = dots()
            start, end = first.x() + 13, third.x() + 13
            mouse(first, QEvent.MouseButtonPress, start)
            for x in range(start, end + 200, 7):
                mouse(first, QEvent.MouseMove, x)
            self.assertEqual(first.x(), end - 13)  # it does not leave the row
            self.assertEqual(e.stops(), ["#00ff00", "#0000ff", "#ff0000"])  # seen before it is let go
            mouse(first, QEvent.MouseButtonRelease, end)
            self.app.processEvents()
            self.assertEqual([d.colour.name() for d in dots()], ["#00ff00", "#0000ff", "#ff0000"])
            clicked.assert_not_called()
            self.assertTrue(e.save_timer.isActive())
            # A shaky click is still a click.
            dot = dots()[1]
            mouse(dot, QEvent.MouseButtonPress, dot.x() + 13)
            mouse(dot, QEvent.MouseMove, dot.x() + 15)
            mouse(dot, QEvent.MouseButtonRelease, dot.x() + 15)
            clicked.assert_called_once_with(1)
        # In the constructor it is one step to undo.
        self.w.open_mix([layers.layer("gradient", stops=["#ff0000", "#00ff00"])])
        self.panel.note()
        self.app.processEvents()
        dot = dots()[1]
        start = dot.x() + 13
        mouse(dot, QEvent.MouseButtonPress, start)
        for x in range(start, start - 60, -5):
            mouse(dot, QEvent.MouseMove, x)
        mouse(dot, QEvent.MouseButtonRelease, start - 60)
        self.app.processEvents()
        self.assertEqual(e.stops(), ["#00ff00", "#ff0000"])
        self.w.undo()
        self.assertEqual(e.stops(), ["#ff0000", "#00ff00"])

    def test_import(self):
        path = self.folder / "a.rainy"
        colors = ["#102030"] * 81
        looks.write(path, "Друг", {"colors": [colors, 70], "mix": MIX, "layout": configs.pack(SNAP)})
        with patch.object(looks.Parts, "exec", return_value=QDialog.Accepted):
            looks.load(self.w, path)
        self.assertEqual(self.w.library["Друг"], (colors, 70))
        self.assertEqual(self.w.current(), (colors, 70))
        self.assertEqual(self.panel.presets["Друг"], MIX)
        self.assertEqual(self.names(), ["stars", "aurora"])
        self.assertIsNone(self.w.transfer.pending)  # the layout only when it is ticked
        with patch.object(looks.Parts, "exec", return_value=QDialog.Accepted):
            looks.load(self.w, path)
        self.assertEqual((len(self.w.library), len(self.panel.presets)), (1, 1))
        with patch.object(looks.Parts, "exec", return_value=QDialog.Accepted), patch.object(
                looks.Parts, "chosen", return_value=["layout"]):
            looks.load(self.w, path)
        self.assertEqual(self.submit.call_args.args[0], "fn")
        self.assertEqual(self.w.transfer.pending[1]["layers"][1], [4] * 81)

    def test_export_with_layout(self):
        path = self.folder / "b.rainy"
        with patch.object(looks.Parts, "exec", return_value=QDialog.Accepted), patch.object(
                looks.Parts, "chosen", return_value=["mix", "layout"]), patch.object(
                looks.QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            looks.save(self.w)
            self.assertFalse(path.exists())
            self.w.transfer.ready(SNAP)
            name, parts = looks.read(path)
            self.assertEqual((set(parts), parts["layout"]), ({"mix", "layout"}, configs.pack(SNAP)))
            path.unlink()
            looks.save(self.w)
            with patch.object(configs.QMessageBox, "warning") as warning:
                self.assertTrue(self.w.transfer.offline())
            warning.assert_called_once()
            self.assertFalse(path.exists())

    def test_tray(self):
        w = self.w
        self.panel.presets = {"A & B": MIX}
        w.stored = [{"filled": True, "blob": mix.pack(MIX)}] + [{"filled": False}] * 4
        w.online = True
        with patch.object(protocol.LINK.streamer, "version", 9, create=True):
            w.tray_menu()
            menus = {a.text(): a.menu() for a in w.tray.contextMenu().actions() if a.menu()}
            self.assertEqual(list(menus), ["Миксы", "Миксы в клавиатуре"])
            self.assertEqual(menus["Миксы"].actions()[0].text(), "A && B")
            self.assertEqual(len(menus["Миксы"].actions()), 17)
            menus["Миксы"].actions()[0].trigger()
            self.assertEqual(self.names(), ["stars", "aurora"])
            self.assertTrue(w.effects.streaming)
            menus["Миксы"].actions()[2].trigger()
            self.assertEqual(self.names(), ["trail", "stars", "aurora"])
            self.assertTrue(w.effects.streaming)
            menus["Миксы в клавиатуре"].actions()[0].trigger()
            self.assertEqual(self.submit.call_args.args, ("choose", 0))
            self.assertFalse(w.effects.streaming)

    def test_shadow_is_never_cut(self):
        from widgets import Keyboard
        board = Keyboard(["#000000"] * 81)
        for size in ((930, 385), (700, 380), (1500, 420), (700, 700), (500, 215)):
            board.resize(*size)
            board.layout_keys()
            board.build_layers()
            image = board.layers.toImage()
            right, bottom = image.width() - 1, image.height() - 1
            edge = [image.pixelColor(x, y).alpha() for x in range(0, right, 5) for y in (0, bottom)]
            edge += [image.pixelColor(x, y).alpha() for y in range(0, bottom, 5) for x in (0, right)]
            self.assertLessEqual(max(edge), 15, size)  # the faintest ring at most
            self.assertGreaterEqual(size[1] - board.case.bottom(), 9)

    def test_gallery(self):
        taken = []
        window = ready.Gallery(self.w, taken.append)
        window.step()
        window.thumbs[2].click()
        self.assertEqual(taken, [ready.MIXES["Костёр"]])
        self.assertFalse(window.timer.isActive())


if __name__ == "__main__":
    unittest.main()
