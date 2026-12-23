"""The macros page from a click to the memory of the (emulated) keyboard."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

import languages

languages.select_language(0)

import configs
import looks
import macro_page
import macro_player
import macros
import native
import pages
import protocol
import studio
import theme
import updater
from macros import BOARD, FIRST, PC
from test_macros import down, key, pause, text, up

try:
    from test_macros_firmware import Keyboard
except unittest.SkipTest as error:
    raise error

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


class Page(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.sent, self.jobs, self.dev, self.breaks = [], [], Keyboard(), None
        for layer in (0, 1):
            for idx in range(81):
                native.write_key(self.dev, layer, idx, macro_page.factory(layer, idx) or 0x5221)
        for patcher in (patch.object(studio, "STATE", self.folder / "studio.json"),
                        patch.object(studio, "PROFILE", self.folder / "editor.json"),
                        patch.object(pages, "PROFILE", self.folder / "editor.json"),
                        patch.object(macro_page, "PROFILE", self.folder / "editor.json"),
                        patch.object(studio.Connection, "submit", lambda _, action, frame=None: self.submit(action, frame)),
                        patch.object(studio.QSystemTrayIcon, "show"), patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False),
                        patch.object(macro_page, "Hotkeys", None),
                        patch.object(QMessageBox, "question", side_effect=AssertionError("a question nobody expected")),
                        patch.object(QMessageBox, "warning", side_effect=AssertionError("a warning nobody expected")),
                        patch.object(macro_page.QMenu, "exec", side_effect=AssertionError("an open menu")),
                        patch.object(macro_page.Recorder, "start", lambda r: r.begin() or True),
                        patch.object(studio.Studio, "isActiveWindow", return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.w = None
        self.open()

    def open(self):
        if self.w:
            self.w.close()
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.resize(1000, 640)
        self.w.show()
        self.addCleanup(self.w.close)
        self.p = self.w.macros
        self.p.player.send = lambda events: self.sent.extend(events) or True
        self.said = []
        self.w.status.setText("")

    active = False  # None: the factory firmware

    def submit(self, action, frame=None):
        """The worker, at once and without threads."""
        if action not in ("macros", "macros_write", "fn", "assign", "probe"):
            return
        self.jobs.append(action)
        if self.breaks == action:
            self.breaks = None
            self.w.received(action, frame, None, "gone")
            return
        try:
            result = False if action == "probe" else native.execute(self.dev, action, frame, False)
        except (protocol.LinkError, ValueError) as error:
            self.w.received(action, frame, None, str(error))
        else:
            self.w.received(action, frame, ("USB", self.active, result), None)

    def make(self, *steps, layer=1, idx=20, **more):
        self.p.create()
        self.assertTrue(self.p.edit(list(steps), **more))
        self.p.set_layer(layer)
        if idx is not None:
            self.p.pick(idx)
        return self.p.macro

    def layout(self, layer):
        return native.mapping(self.dev, layer)

    def memory(self):
        return macros.split(native.read_macros(self.dev))

    def test_factory_layout(self):
        codes = [macro_page.factory(0, i) for i in range(81)]
        self.assertEqual([i for i, c in enumerate(codes) if not c], [76])
        self.assertEqual((codes[0], codes[16], codes[57], codes[75]), (0x29, 0x1E, 0x28, 0x2C))
        self.assertEqual(len(set(codes)), 81)

    def test_from_nothing_to_a_key(self):
        w, p = self.w, self.p
        w.switch(w.MACROS)
        self.assertEqual(p.middle.currentIndex(), 0)
        self.assertFalse(p.write_button.isEnabled())
        m = self.make(key(6, 1), pause(50), key(0x28))
        self.assertEqual(self.layout(1)[20], FIRST)
        self.assertEqual(self.memory()[0], macros.encode(m["steps"]))
        self.assertIn("Fn + 5", p.keys.text())
        self.assertFalse(p.write_button.isEnabled())
        self.assertEqual([k[2] for k in self.dev.play(0) if k[3] and k[2]], [6, 0x28])
        # Changed steps wait for the button.
        p.edit([key(7)])
        self.assertTrue(p.write_button.isEnabled())
        self.assertNotEqual(self.memory()[0], macros.encode([key(7)]))
        p.write_button.click()
        self.assertEqual(self.memory()[0], macros.encode([key(7)]))
        # A second click on the key gives it back.
        before = macro_page.factory(1, 20)
        p.pick(20)
        self.assertEqual(self.layout(1)[20], before)
        self.open()
        self.assertEqual(self.p.macro["steps"], [key(7)])

    def test_keys_page_knows_it(self):
        self.w.switch(self.w.MACROS)
        m = self.make(key(4))
        self.p.edit(name="Копия строки")
        self.w.switch(self.w.KEYS)
        fn = self.w.fn
        fn.set_layer(1)
        fn.pick(20)
        self.assertIn("Копия строки", fn.title.text())
        self.assertEqual(fn.board.legends[20], "Копия")
        fn.show_category("Макросы")
        self.assertEqual(list(fn.chips), [m["code"]])
        fn.pick(21)
        fn.chips[m["code"]].click()
        self.assertEqual(self.layout(1)[21], m["code"])
        self.w.switch(self.w.MACROS)
        self.assertIn("Fn + 6", self.p.keys.text())

    def test_moves_into_the_program(self):
        self.w.switch(self.w.MACROS)
        m = self.make(key(4))
        self.p.insert(text("привет"))
        self.assertEqual(m["place"], PC)
        self.assertIn("программу", self.w.status.text())
        self.assertTrue(self.p.write_button.isEnabled())
        self.p.commit()
        self.assertEqual((self.layout(1)[20], m["code"], self.memory()[0]), (0x68, 0x68, b""))
        self.assertIn(0x68, self.p.player.macros)
        self.p.player.fire(0x68)
        for run in list(self.p.player.runs.values()):
            run.join(2)
        self.assertEqual(sum(e[0] == "char" for e in self.sent), 12)
        self.p.places[BOARD].click()  # refused, and the button says the truth
        self.assertEqual(m["place"], PC)
        self.assertTrue(self.p.places[PC].isChecked())

    def test_made_in_via(self):
        native.write_macros(self.dev, (b"abc\0" + b"\1\x09\0").ljust(512, b"\0"))
        self.w.switch(self.w.MACROS)
        self.assertEqual([m["name"] for m in self.p.store.items], ["VIA 1", "VIA 2"])
        self.assertFalse(self.p.conflict)
        self.make(key(4))
        self.assertEqual(self.memory()[:3], [b"abc", b"\1\x09", macros.encode([key(4)])])
        self.p.list.setCurrentRow(1)
        self.assertIn("другой программой", self.p.hint.text())

    def test_conflict(self):
        self.w.switch(self.w.MACROS)
        m = self.make(key(4))
        mine = self.memory()[0]
        native.write_macros(self.dev, b"zz\0".ljust(512, b"\0"))
        self.p.reload.click()
        self.assertTrue(self.p.banner.isVisibleTo(self.w))
        self.p.pick(35)  # not before somebody has decided
        self.assertEqual(self.memory()[0], b"zz")
        self.p.commit(settle=True)
        self.assertEqual(self.memory()[0], mine)
        self.assertFalse(self.p.banner.isVisibleTo(self.w))
        native.write_macros(self.dev, b"zz\0".ljust(512, b"\0"))
        self.p.reload.click()
        self.p.take()
        self.assertEqual(m["steps"], [text("zz")])
        self.assertFalse(self.p.banner.isVisibleTo(self.w))
        self.assertFalse(self.p.write_button.isEnabled())

    def test_link_breaks(self):
        self.w.switch(self.w.MACROS)
        self.breaks = "macros_write"
        m = self.make(key(4))
        self.assertIsNone(self.p.raw)
        self.assertIsNone(m["code"])
        self.assertFalse(self.p.write_button.isEnabled())
        self.p.pick(20)  # nothing to talk to
        self.assertEqual(self.jobs[-1], "macros_write")
        self.submit("probe")  # it is back, and the page reads it by itself
        self.assertEqual(self.jobs[-1], "macros")
        self.p.pick(20)
        self.assertEqual((self.layout(1)[20], m["code"]), (FIRST, FIRST))

    def test_lost_keyboard_stops_everything(self):
        self.w.switch(self.w.MACROS)
        self.make(down(4), pause(20000), place=PC, repeat="toggle")
        self.p.player.fire(0x68)
        run = next(iter(self.p.player.runs.values()))
        self.breaks = "probe"
        self.submit("probe")
        run.join(1)
        self.assertFalse(run.is_alive())
        self.assertFalse(self.sent[-1][-1])  # let go

    def test_factory_firmware(self):
        self.active = None
        self.w.switch(self.w.MACROS)
        self.make(key(4))
        self.assertEqual(self.layout(1)[20], FIRST)
        self.assertEqual(self.memory()[0], macros.encode([key(4)]))

    def test_recording(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.insert(key(9))
        self.p.record()
        self.assertFalse(self.p.adders[0].isEnabled())
        a, ctrl = (0x41, 0x1E, False), (0xA2, 0x1D, False)
        for ident, pressed, at in ((ctrl, 1, 0), (a, 1, 50), (a, 0, 90), (ctrl, 0, 120)):
            self.assertTrue(self.p.recorder.feed(*ident, bool(pressed), at))
            self.p.tick()
        self.assertEqual(self.p.steps.count(), 2)
        self.assertEqual(self.p.macro["steps"], [key(9)])
        self.p.record()
        self.assertEqual(self.p.macro["steps"], [key(9), key(4, 1)])
        self.p.undo()
        self.assertEqual(self.p.macro["steps"], [key(9)])
        self.p.record(True)  # just one key: it ends by itself
        self.p.recorder.feed(*a, True, 200)
        self.p.tick()
        self.assertTrue(self.p.recorder.active)
        self.p.recorder.feed(*a, False, 900)
        self.p.tick()
        self.assertFalse(self.p.recorder.active)
        self.assertEqual(self.p.macro["steps"], [key(9), key(4)])
        for leave in (lambda: studio.Studio.isActiveWindow.configure_mock(return_value=False), lambda: self.w.switch(self.w.KEYS)):
            self.p.record()
            self.assertTrue(self.p.recorder.active)
            leave()
            self.p.tick()
            self.assertFalse(self.p.recorder.active)
            studio.Studio.isActiveWindow.configure_mock(return_value=True)
            self.w.switch(self.w.MACROS)

    def test_steps_by_hand(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.insert(key(4), pause(10), key(5), pause(300))
        with patch.object(macro_page.QInputDialog, "getInt", return_value=(70, True)):
            self.p.add_pause()
        with patch.object(macro_page.QInputDialog, "getMultiLineText", return_value=("a\nb", True)):
            self.p.add_text()
            self.p.edit_step()
        self.assertEqual(self.p.macro["steps"][-2:], [pause(70), text("a\nb")])
        self.p.steps.setCurrentRow(0)
        self.p.double_step()
        self.w.delete()
        self.p.carry(0, 2)
        self.p.carry(2, 1)
        self.p.dropped()
        self.assertEqual(self.p.macro["steps"][:3], [pause(10), key(4), key(5)])
        self.p.pauses.setCurrentIndex(self.p.pauses.findData("same"))
        self.p.level.click()
        self.assertEqual([s["ms"] for s in self.p.macro["steps"] if s["do"] == "pause"], [50, 50, 50])
        self.p.pauses.setCurrentIndex(self.p.pauses.findData("none"))
        self.p.level.click()
        self.assertEqual([s["do"] for s in self.p.macro["steps"]], ["key", "key", "text"])
        for _ in range(30):
            self.p.undo()
        self.assertEqual(self.p.macro["steps"], [])
        self.p.undo()

    def test_menus(self):
        """Every entry of every menu makes a valid step."""
        self.w.switch(self.w.MACROS)
        self.p.create()
        seen = []

        def walk(menu):
            for action in menu.actions():
                if action.menu():
                    walk(action.menu())
                elif action.text() in {f"F{n}" for n in range(13, 25)}:
                    continue  # these start the macros of the program
                elif action.text() and "…" not in action.text() and action.text() != "Нажать на клавиатуре":
                    seen.append(action.text())
                    action.trigger()

        def run(fill):
            menu = macro_page.QMenu(self.p)
            fill(menu)
            walk(menu)
            menu.deleteLater()

        with patch.object(self.p, "menu", run), patch.object(self.p, "refresh"), patch.object(self.p, "show_steps"):
            self.p.key_menu()
            self.p.mouse_menu()
        self.assertGreater(len(seen), 100)
        self.assertEqual(len(self.p.macro["steps"]), len(seen))
        self.assertNotIn("Выключение", seen)
        self.p.edit([key(4)])
        self.p.steps.setCurrentRow(0)
        with patch.object(self.p, "menu", lambda fill: (lambda m: (fill(m), m.actions()[5].trigger()))(macro_page.QMenu(self.p))):
            self.p.edit_step()
        self.assertEqual(self.p.macro["steps"], [key(4, 2)])

    def test_remove(self):
        self.w.switch(self.w.MACROS)
        self.make(key(4))
        self.make(key(5), idx=21)
        self.p.create()
        self.p.remove()  # an empty one goes without a question
        self.assertEqual(len(self.p.store.items), 2)
        with patch.object(QMessageBox, "question", return_value=NO):
            self.p.remove()
        self.assertEqual(len(self.p.store.items), 2)
        with patch.object(QMessageBox, "question", return_value=YES):
            self.p.remove()
            self.assertEqual(self.layout(1)[21], macro_page.factory(1, 21))
            self.p.lost()
            self.p.remove()  # it is in the keyboard, and there is none
            self.assertEqual(len(self.p.store.items), 1)
            self.p.reload.click()
            self.p.remove()
        self.assertEqual((self.p.store.items, self.memory()[0], self.p.middle.currentIndex()), ([], b"", 0))

    def test_nothing_changes_a_macro_that_is_leaving(self):
        """Removing takes the keyboard a moment. What is done meanwhile must not hit the next macro."""
        p = self.p
        self.w.switch(self.w.MACROS)
        a, b = self.make(key(4)), self.make(key(5), idx=21)
        p.list.setCurrentRow(0)
        jobs, self.submit = [], lambda *job: jobs.append(job)
        with patch.object(QMessageBox, "question", return_value=YES):
            p.remove()
        self.assertFalse(p.record_button.isEnabled() or any(adder.isEnabled() for adder in p.adders))
        p.record()
        self.assertFalse(p.recorder.active or p.edit([key(9)]) or p.insert(key(9)))
        p.list.setCurrentRow(1)  # the other one is free
        self.assertTrue(p.record_button.isEnabled())
        p.list.setCurrentRow(0)
        p.lost()  # it did not work: the macro is still ours
        self.assertTrue(p.edit([key(6)]))
        del self.submit
        self.submit("macros")
        with patch.object(QMessageBox, "question", return_value=YES):
            p.remove()
        self.assertEqual((p.store.items, p.macro, b["steps"]), ([b], b, [key(5)]))
        self.assertNotIn(a, p.store.items)

    def test_nothing_is_lost_while_the_link_is_searched(self):
        """Without a cable the page is filled again every few seconds."""
        p = self.p
        self.w.switch(self.w.MACROS)
        self.make(key(4), key(5), key(6), key(7), place=PC, repeat="toggle")
        gap = p.gap[1]
        gap.hasFocus = lambda: True
        gap.lineEdit().setText("700")
        self.breaks = "probe"
        self.submit("probe")
        self.assertIn("700", gap.lineEdit().text())
        del gap.hasFocus
        p.steps.setCurrentRow(0)
        p.steps.carried.emit(0, 1)
        self.breaks = "probe"
        self.submit("probe")
        p.steps.carried.emit(1, 2)
        p.steps.dropped.emit()
        self.assertEqual([s["code"] for s in p.macro["steps"]], [5, 6, 4, 7])

    def test_keys_of_the_program_are_not_offered(self):
        p = self.p
        self.w.switch(self.w.MACROS)
        taken = self.make(text("ж"))["code"]
        p.create()
        menu = macro_page.QMenu()
        p.catalog(menu, None)
        names = {a.text() for part in menu.findChildren(macro_page.QMenu) for a in part.actions()}
        self.assertEqual((native.name(taken) in names, native.name(taken + 1) in names), (False, True))

    def test_long_text(self):
        """A step holds 2000 signs. More of them make more steps, and signs nobody can type are left out."""
        p = self.p
        self.w.switch(self.w.MACROS)
        p.create()
        with patch.object(macro_page.QInputDialog, "getMultiLineText", return_value=("x" * 4000 + "\x0by", True)):
            p.adders[2].click()
        self.assertEqual([len(s["text"]) for s in p.macro["steps"]], [2000, 2000, 1])
        p.steps.setCurrentRow(2)
        with patch.object(macro_page.QInputDialog, "getMultiLineText", return_value=("z" * 2001, True)):
            p.edit_step()
        self.assertEqual([len(s["text"]) for s in p.macro["steps"]], [2000, 2000, 2000, 1])

    def test_system_key(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.edit([key(4)])
        with patch.object(QMessageBox, "question", return_value=NO) as ask:
            self.p.pick(1)  # Fn + F1: Bluetooth
        ask.assert_called_once()
        self.assertEqual(self.layout(1)[1], 0x7F02)
        self.p.pick(76)
        self.assertEqual(self.layout(1)[76], macro_page.factory(1, 76))

    def test_a_key_that_was_a_macro_before(self):
        """The first backup already has a VIA macro on the key: removing it must not bring it back."""
        native.write_macros(self.dev, b"abc\0".ljust(512, b"\0"))
        native.write_key(self.dev, 0, 40, FIRST)
        self.w.switch(self.w.MACROS)
        self.assertEqual(self.w.fn.default(0, 40), FIRST)
        with patch.object(QMessageBox, "question", return_value=YES):
            self.p.remove()
        self.assertEqual(self.layout(0)[40], macro_page.factory(0, 40))

    def test_trial(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.insert(key(4))
        with patch.object(macro_player.Player, "play", autospec=True) as play:
            self.p.trial.click()
        self.assertEqual(play.call_args.args[1]["steps"], [key(4)])
        self.p.player.play(self.p.macro, 30)
        self.p.tick()
        self.assertEqual(self.p.trial.text(), "Остановить")
        self.p.trial.click()
        for run in list(self.p.player.runs.values()):
            run.join(1)
        self.p.tick()
        self.assertEqual((self.p.trial.text(), self.sent), ("Проверить", []))

    def test_file_problems(self):
        self.p.create()
        path = self.folder / "macros.json"
        self.assertEqual(json.loads(path.read_text("utf-8"))["version"], 1)
        path.write_text("{", "utf-8")
        self.open()
        self.assertEqual(self.p.store.items, [])
        self.assertTrue((self.folder / "macros-broken.json").exists())
        with patch("macros.write_profile", side_effect=OSError("disk full")):
            self.p.create()
        self.assertIn("disk full", self.w.status.text())

    def test_undo_after_removing(self):
        """The number of a removed macro may come back. Its past may not."""
        self.w.switch(self.w.MACROS)
        self.make(key(4))
        for written in (False, True):
            m = self.make(key(5), key(6), name="B", idx=21 if written else None)
            ident = m["id"]
            self.p.edit([key(7)])
            with patch.object(QMessageBox, "question", return_value=YES):
                self.p.remove()
            self.p.create()
            self.assertEqual(self.p.macro["id"], ident)
            new = self.p.macro
            for _ in range(9):
                self.p.undo()
                self.assertEqual((new["name"] == "B", new["steps"]), (False, []))
            self.p.macro = new
            self.p.remove()

    def test_the_tray_keeps_macros_alive(self):
        self.w.switch(self.w.MACROS)
        self.make(key(4), place=PC)
        with patch.object(self.w.tray, "isVisible", return_value=True), patch.object(self.w.tray, "showMessage") as told:
            self.w.close()
            self.assertFalse(self.w.exiting)
            self.assertIn("акросы", told.call_args.args[1])
            self.w.show()
            self.p.commit(clear=(1, 20))
            with patch.object(QMessageBox, "question", return_value=YES):
                self.p.remove()
            self.w.close()  # nothing to keep alive any more
            self.assertTrue(self.w.exiting)

    def test_bluetooth(self):
        """The keys arrive, the link does not: every probe fails, the macros go on."""
        self.w.switch(self.w.MACROS)
        self.make(key(4), pause(20000), place=PC, repeat="toggle")
        self.breaks = "probe"
        self.submit("probe")
        self.p.player.fire(0x68)
        run = next(iter(self.p.player.runs.values()))
        for _ in range(3):
            self.breaks = "probe"
            self.submit("probe")
        self.assertFalse(run.halt.is_set())
        self.p.player.stop_all()
        run.join(1)

    def test_taking_leaves_the_others(self):
        """Only what differs in the keyboard is taken. Unwritten work on the others stays."""
        self.w.switch(self.w.MACROS)
        a, b = self.make(key(4)), self.make(key(5), idx=21)
        self.p.macro = a
        self.p.edit([key(6), text("привет")])
        parts = self.memory()
        parts[1] = b"zz"
        native.write_macros(self.dev, (b"\0".join(parts) + b"\0").ljust(512, b"\0"))
        self.p.reload.click()
        self.assertTrue(self.p.conflict)
        self.p.take()
        self.assertEqual((a["steps"], a["place"], b["steps"]), ([key(6), text("привет")], PC, [text("zz")]))
        self.assertTrue(self.p.write_button.isEnabled())
        self.p.undo()  # taking can be undone too
        self.assertEqual(b["steps"], [key(5)])

    def test_files_that_would_not_open_again(self):
        good = {"name": "a", "place": PC, "steps": [text("щ" * 2000)] * 10, "repeat": "once", "count": 2, "gap": 50}
        self.p.store.bring([good])
        with self.assertRaises(ValueError):
            self.p.store.bring([good] * 150)
        with self.assertRaises(ValueError):
            self.p.store.bring([{**good, "name": "\ud83d"}])
        with self.assertRaises(ValueError):
            self.p.store.bring([{**good, "steps": [text("\ud83d")]}])
        self.p.macro = self.p.store.items[0]
        with patch.object(macros, "FILE", 1000):
            self.assertFalse(self.p.edit([text("щ" * 1999)]))
        self.assertEqual(len(self.p.macro["steps"]), 10)
        again = macros.Store(self.p.store.path)
        self.assertEqual((again.broken, again.items), (False, self.p.store.items))

    def test_unknown_steps(self):
        """A macro from elsewhere that cannot be read: it gets a key, and nothing overwrites it."""
        native.write_macros(self.dev, b"\1\x09\0".ljust(512, b"\0"))
        self.w.switch(self.w.MACROS)
        self.assertFalse(any(b.isEnabled() for b in (*self.p.adders, self.p.record_button)))
        self.p.record()
        self.assertFalse(self.p.recorder.active)
        self.p.show_view(1)
        self.assertTrue(self.p.board.isEnabled())
        self.p.pick(20)
        self.assertEqual((self.layout(1)[20], self.memory()[0]), (FIRST, b"\1\x09"))

    def test_a_recording_that_does_not_fit(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.edit([key(4)] * macros.STEPS)
        self.p.record()
        for pressed in (True, False):
            self.p.recorder.feed(0x41, 0x1E, False, pressed, 10)
        self.p.record()
        self.assertEqual(len(self.p.macro["steps"]), macros.STEPS)
        self.assertIn("500", self.w.status.text())

    def test_names_and_paths_are_shown_as_they_are(self):
        self.w.switch(self.w.MACROS)
        path = r"C:\Users\Public\notepad.exe"
        self.make({"do": "run", "target": path}, text("<b>x</b>"), place=PC, name="<h1>Имя")
        self.assertIn(path, self.p.steps.item(0).text())
        self.assertEqual(self.p.steps.item(0).toolTip(), path)
        self.assertNotIn("<", self.p.steps.item(1).toolTip())
        with patch.object(QMessageBox, "question", return_value=NO) as ask:
            self.p.remove()
        self.assertNotIn("<h1>", ask.call_args.args[2])
        self.assertEqual(self.w.fn.title.textFormat(), Qt.PlainText)

    def test_reading_during_a_write(self):
        self.w.switch(self.w.MACROS)
        self.p.create()
        self.p.busy(True)
        self.p.loaded(self.p.raw)
        self.assertFalse(self.p.ready())

    def test_export_and_import(self):
        w, p = self.w, self.p
        w.switch(w.MACROS)
        self.make(key(6, 1), pause(50), name="Копия")
        self.make({"do": "run", "target": "https://a.example"}, idx=21, place=PC, repeat="times", count=5, name="Сайт")
        native.write_macros(self.dev, native.read_macros(self.dev)[:-4] + b"\0\0\0\0")
        path = self.folder / "out" / "macros.json"
        path.parent.mkdir()
        with patch.object(configs.QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            w.transfer.start("macros", False)
        both = path.parent / "all.json"
        w.transfer.backup(both, None)
        for file in (path, both):
            with patch.object(configs.QFileDialog, "getOpenFileName", return_value=(str(file), "")):
                w.switch(w.SETTINGS)
                w.transfer.start("macros", True)
            self.assertEqual(w.pages.currentIndex(), w.MACROS)
        self.assertEqual([m["name"] for m in p.store.items], ["Копия", "Сайт", "Копия 2", "Сайт 2", "Копия 3", "Сайт 3"])
        old, new = p.store.items[1], p.store.items[3]
        self.assertEqual({k: v for k, v in old.items() if k not in ("id", "code", "name")},
                         {k: v for k, v in new.items() if k not in ("id", "code", "name")})
        self.assertIsNone(new["code"])  # it plays only after somebody has given it a key
        self.assertIs(p.macro, p.store.items[4])
        self.open()
        self.assertEqual(len(self.p.store.items), 6)

    def test_bad_imports(self):
        good = {"name": "a", "place": BOARD, "steps": [key(4)], "repeat": "once", "count": 2, "gap": 50}
        self.assertEqual(len(self.p.store.bring([good])), 1)
        # The bytes may not differ from the steps on screen.
        self.assertNotIn("raw", self.p.store.bring([{**good, "raw": b"zz".hex()}])[0])
        for bad in ({}, [], [5], [{**good, "steps": [{"do": "run", "target": "calc"}]}], [{**good, "name": ""}],
                    [{**good, "count": True}], [good, {**good, "gap": 0}], [{**good, "steps": [], "raw": "00"}],
                    [{k: v for k, v in good.items() if k != "gap"}], [good] * 300):
            with self.assertRaises(ValueError):
                self.p.store.bring(bad)
        self.assertEqual(len(self.p.store.items), 2)

    def test_too_many(self):
        for n in range(macros.LIMIT):
            self.p.store.add(str(n))
        self.p.create()
        self.assertEqual(len(self.p.store.items), macros.LIMIT)
        self.assertIn("200", self.w.status.text())
        self.p.store.save()
        self.assertFalse(macros.Store(self.p.store.path).broken)

    def test_a_layout_for_others(self):
        """The number of a macro means nothing on another keyboard."""
        self.w.switch(self.w.MACROS)
        self.make(key(4))
        self.make(key(5), idx=21, place=PC)
        path = self.folder / "a.rainy"
        with patch.object(looks.Parts, "exec", return_value=looks.QDialog.Accepted), patch.object(
                looks.Parts, "chosen", return_value=["layout"]), patch.object(
                looks.QFileDialog, "getSaveFileName", return_value=(str(path), "")), patch.object(looks, "PROFILE", self.folder / "x" / "y"):
            looks.save(self.w)
        fn = looks.read(path)[1]["layout"]["fn"]
        self.assertEqual((fn[20], fn[21], fn[1]), (macro_page.factory(1, 20), macro_page.factory(1, 21), 0x7F02))

    def test_update_keeps_a_copy(self):
        self.p.create()
        with patch.object(updater, "PROFILE", self.folder / "editor.json"):
            updater.keep_settings("1")
        self.assertTrue((self.folder / "backups" / "before-update-from-1" / "macros.json").exists())

    def test_translated(self):
        """Every Russian line of the macros is in the table of all languages."""
        words = set()
        for module in (macro_page, macro_player, macros, theme):
            tree = ast.parse(Path(module.__file__).read_text("utf-8"))
            words |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                      and any("а" <= c <= "я" for c in n.value.casefold())}
        words |= {"Макросы", "Тема", "Остановить макросы", "Макросы записаны в клавиатуру и проверены", "Макросы прочитаны с клавиатуры",
                  "Клавиатура не сообщила о памяти для макросов", "Макросы не записались. Нажми «Записать» ещё раз.",
                  "Макросы в клавиатуре изменились. Обнови и повтори."}
        self.addCleanup(languages.select_language, 0)
        for index in range(1, len(languages.LANGS)):
            languages.select_language(index)
            self.assertEqual({w for w in words if languages.tr(w) == w}, set(), languages.LANGS[index])

    def test_fits_the_smallest_window(self):
        self.w.resize(980, 630)
        self.w.switch(self.w.MACROS)
        self.make(key(6, 1), pause(50), text("hello " * 30), place=PC, repeat="times")
        self.addCleanup(languages.select_language, 0)
        for index in range(len(languages.LANGS)):
            self.w.change_language(index)
            for box in (self.p.repeat, self.p.pauses):
                for i in range(box.count()):
                    self.assertLessEqual(box.fontMetrics().horizontalAdvance(box.itemText(i)), box.width() - 48, box.itemText(i))
            for view in (0, 1):
                self.p.show_view(view)
                self.app.processEvents()
                self.assertLessEqual(self.p.minimumSizeHint().width(), self.p.width(), (index, view))
                self.assertLessEqual(self.p.minimumSizeHint().height(), self.p.height(), (index, view))
        self.w.change_language(0)


if __name__ == "__main__":
    unittest.main()
