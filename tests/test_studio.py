"""Offline tests. No keyboard access, system hotkey changes or user profile writes."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QWidget

import languages

languages.select_language(0)  # the tests read the Russian interface

import fx
import pages
import protocol
import studio
from firmware import update

try:
    from verify import Board, scale
except update.Missing as error:
    raise unittest.SkipTest(str(error))


class StreamingTests(unittest.TestCase):
    def test_steered_effect(self):
        """Firmware V8 draws the effect: a few packets instead of whole frames."""
        import fx
        import layers
        import mix
        link = protocol.Link()
        link.device = board = Board()
        link.pid = protocol.DONGLE
        effect = fx.BY_ID["cross"]
        item = layers.layer("cross", 100, 0, **fx.defaults(effect))
        still = [layers.layer("solid", 100, 0, stops=["#0a141e"])]
        sent = []
        write = board.write
        board.write = lambda data: sent.append(data[10]) or write(data)

        def shown():
            for _ in range(30):
                board.tick(16000000 // 83)
                board.render()
            return board.render()

        with patch("native.settings", return_value=(10, 7, 2)), patch("native.save"), patch(
            "native.color", return_value=(6, 255)
        ), patch("native.command"):
            link.streamer.version = 7
            self.assertEqual(link.run("play", (mix.pack([item]), None, 100))[2], False)
            link.streamer.version = 8
            sent.clear()
            self.assertEqual(link.run("play", (mix.pack([item]), None, 100)), ("2,4 ГГц", True, True))
            self.assertEqual(sent, [32, 33, 34, 62])
            sent.clear()
            link.run("play", (mix.pack([item]), None, 100))
            self.assertEqual(sent, [])
            # Sound: one packet for each set of levels.
            item["effect"], item["params"] = "equalizer", {}
            blob = mix.pack([item], fed=True)
            link.run("play", (blob, bytes(20), 100))
            sent.clear()
            for n in range(5):
                link.run("play", (blob, bytes([50 * n]) * 20, 100))
            self.assertEqual(sent, [63] * 5)
            # A profile covers the effect, then the effect returns.
            frame = bytes(range(243))
            with patch("protocol.confirm_output"):
                link.run("send", frame)
            self.assertEqual(shown(), scale(frame, 9))
            link.run("play", (mix.pack(still), None, 100))
            self.assertEqual(shown(), scale(bytes([10, 20, 30]) * 81, 9))
            # Lost answers cost a repeat, not the link.
            board.drop = {32, 62}
            link.run("play", (mix.pack([layers.layer("solid", 100, 0, stops=["#1e140a"])]), None, 100))
            self.assertEqual(shown(), scale(bytes([30, 20, 10]) * 81, 9))
            # Woken up with empty memory.
            board.cold()
            link.stage.at -= 10
            link.run("play", (mix.pack(still), None, 100))
            self.assertEqual(shown(), scale(bytes([10, 20, 30]) * 81, 9))
            link.run("reset", None)
            self.assertIsNone(shown())
        self.assertEqual(board.erased, 0)

    def test_rest(self):
        """The light goes out over anything the keyboard shows, and only for a while."""
        import automation
        import layers
        import mix
        link = protocol.Link()
        link.device = board = Board()
        link.pid = protocol.DONGLE
        link.streamer.version = 8
        frame = bytes(range(243))
        dark = bytes(243)

        def shown():
            for _ in range(30):
                board.tick(16000000 // 83)
                board.render()
            return board.render()

        with patch("native.settings", return_value=(10, 7, 2)) as settings, patch("native.save"), patch(
            "native.color", return_value=(6, 255)
        ), patch("native.command") as command:
            # The stock effect.
            self.assertEqual(link.run("rest", automation.DARK)[2], True)
            self.assertEqual(shown(), dark)
            board.tick(9 * 16000000)                    # the program is gone
            self.assertIsNone(shown())
            link.stage.at -= 9
            link.run("rest", automation.DARK)
            self.assertEqual(shown(), dark)
            link.run("reset", None)
            self.assertIsNone(shown())
            # A drawing.
            with patch("protocol.confirm_output"):
                link.run("send", frame)
                link.run("rest", automation.DARK)
                self.assertEqual(shown(), dark)
                link.run("send", frame)
            self.assertEqual(shown(), scale(frame, 9))
            link.run("reset", None)
            # The stored mix.
            link.run("keep_mix", mix.pack([layers.layer("solid", stops=["#0a141e"])]))
            still = shown()
            link.run("rest", automation.DARK)
            self.assertEqual(shown(), dark)
            link.run("reset", None)
            self.assertEqual(shown(), still)
            # Switched off on the keyboard itself: it is not switched on for this.
            command.reset_mock()
            settings.return_value = (0, 7, 2)
            self.assertEqual(link.run("rest", automation.DARK)[2], False)
            command.assert_not_called()

    def test_mix_in_keyboard(self):
        import layers
        import mix
        link = protocol.Link()
        link.device = board = Board()
        link.pid = protocol.DONGLE
        blob = mix.pack([layers.layer("solid", stops=["#0a141e"])])
        still = scale(bytes([10, 20, 30]) * 81, 9)

        def shown():
            for _ in range(30):
                board.tick(16000000 // 83)
                board.render()
            return board.render()

        link.streamer.version = 6
        with patch("native.settings", return_value=(10, 7, 2)), patch("native.save"), patch(
            "native.color", return_value=(6, 255)
        ), patch("native.command"):
            with self.assertRaises(protocol.LinkError):
                link.run("keep_mix", blob)
            link.streamer.version = protocol.version(board)
            self.assertEqual(link.streamer.version, 10)
            frame = bytes(range(243))
            link.run("animate", frame)
            self.assertEqual(shown(), scale(frame, 9))
            self.assertEqual(link.run("keep_mix", blob)[1:], (False, True))
            self.assertEqual(shown(), still)
            self.assertTrue(link.mix)
            # The program plays something else and disappears.
            link.run("animate", frame)
            self.assertEqual(shown(), scale(frame, 9))
            board.tick(6 * 16000000)
            self.assertEqual(shown(), still)
            # A still picture stays as long as the program is there.
            link.run("animate", frame)
            for _ in range(4):
                board.tick(3 * 16000000)
                link.streamer.last_commit -= 3
                link.run("animate", frame)
                self.assertEqual(shown(), scale(frame, 9))
            link.run("reset", None)
            self.assertEqual(shown(), still)
            link.run("effects", (10, 7, 2))
            self.assertEqual(shown(), still)
            link.run("reset", "stock")
            self.assertIsNone(shown())
            self.assertFalse(link.mix)

    def test_return_to_same_frame(self):
        for pid in (protocol.USB, protocol.DONGLE):
            with self.subTest(pid=pid):
                link = protocol.Link()
                link.device = board = Board()
                link.pid = pid
                link.streamer.version = 5
                frame = bytes(range(243))
                with patch("native.settings", return_value=(1, 7, 2)), patch(
                    "native.save"
                ), patch("native.color", return_value=(6, 255)):
                    self.assertEqual(link.run("animate", frame)[2], frame)
                    self.assertEqual(board.render(), scale(frame, 9))
                    self.assertFalse(link.run("effects", (1, 7, 2))[1])
                    self.assertIsNone(board.render())
                    self.assertEqual(link.run("animate", frame)[2], frame)
                    self.assertEqual(board.render(), scale(frame, 9))
                    # A difference below the per-channel tolerance is not sent.
                    almost = bytes([1]) + frame[1:]
                    self.assertEqual(link.run("animate", almost)[2], frame)

    def test_render(self):
        engine = fx.Engine()
        engine.keys = Mock()
        engine.audio.start = Mock()
        drawing = ["#00bbee"] * fx.N
        self.assertEqual(len(fx.EFFECTS), len(fx.BY_ID))
        for effect in fx.EFFECTS:
            with self.subTest(effect=effect.id):
                values = fx.defaults(effect)
                frames = set()
                for step in range(12):
                    engine.keys.take.return_value = [32] if step == 1 else []
                    engine.last = 0
                    frame = engine.frame(effect, values, drawing)
                    self.assertEqual(len(frame), protocol.SIZE)
                    frames.add(frame)
                if effect.id in ("helix", "shallows", "bounce", "split_beam"):
                    self.assertGreater(len(frames), 8)
                    for limit in ("lo", "hi"):
                        values = {p.key: getattr(p, limit) for p in effect.params}
                        values["stops"] = ["#ff0000"]
                        effect.reset()
                        engine.keys.take.return_value = [32]
                        frame = engine.frame(effect, values, drawing)
                        self.assertTrue(any(frame[::3]))
                        self.assertFalse(any(frame[1::3]) or any(frame[2::3]))


class KeyPollTests(unittest.TestCase):
    def test_scans_only_after_input(self):
        keys = fx.KeyPoll()
        vk, led = next(iter(fx.VK_LED.items()))
        down = set()
        keys.get = Mock(side_effect=lambda code: -0x8000 if code in down else 0)
        with patch.object(fx.ctypes, "windll", create=True) as windll, patch.object(fx.time, "monotonic") as clock:
            windll.user32.GetLastInputInfo.return_value = 1
            clock.return_value = 1.0
            keys.info[1] = 100
            keys.poll()  # the first scan only learns the state
            clock.return_value = 2.0
            keys.get.reset_mock()
            self.assertEqual(keys.poll(), [])
            keys.get.assert_not_called()
            down.add(vk)
            keys.info[1] = 200
            self.assertEqual(keys.poll(), [led])
            self.assertEqual(keys.held(), {led})
            down.clear()
            clock.return_value = 2.03  # released within the same system tick
            keys.poll()
            self.assertEqual(keys.held(), set())


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "editor.json"
        self.enterContext(patch.object(pages, "PROFILE", path))
        self.enterContext(patch.object(studio, "PROFILE", path))
        self.enterContext(patch.object(studio, "STATE", path.with_name("studio.json")))

    def test_layers(self):
        import json
        import layers
        with patch.object(studio.Connection, "submit") as submit, patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            w = studio.Studio()
            try:
                e = w.effects
                e.builder.click()
                panel = e.layers
                self.assertEqual(e.pc_kind(), -1)
                panel.show_items(layers.demo())
                panel.insert(True)
                e.set_stops(["#aabbcc"])
                self.assertNotEqual(panel.item["params"], panel.mix.items[1]["params"])
                panel.move(1)
                panel.key(3)
                self.assertEqual(panel.item["keys"], [3])
                with patch("layer_panel.QInputDialog.getText", return_value=("Night", True)):
                    panel.save()
                panel.delete()
                panel.load("Night")
                self.assertEqual(len(panel.mix.items), 4)
                cfg = json.loads(json.dumps(e.export_cfg()))
                e.set_cfg(cfg)
                self.assertEqual(panel.mix.items, cfg["stack"])
                self.assertFalse(e.builder.property("current"))
                e.builder.click()
                self.assertTrue(e.builder.property("current"))
                e.send()
                e.tick()
                self.assertEqual(submit.call_args.args[0], "animate")
                self.assertEqual(len(submit.call_args.args[1]), 243)
                e.stop()
                e.select_mode(("pc", 0))
                self.assertFalse(e.builder.property("current"))
                w.resume_effect = "stack"
                w.resume()
                self.assertTrue(e.streaming)
                self.assertEqual(e.pc_kind(), -1)
                self.assertTrue(e.layers.isHidden())
                self.assertFalse(e.list.isHidden())
                e.builder.click()
                self.assertFalse(e.layers.isHidden())
                e.stop()
            finally:
                w.close()

    def test_empty_constructor(self):
        import json
        import layers
        with patch.object(studio.Connection, "submit") as submit, patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            w = studio.Studio()
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.show()
            self.addCleanup(w.close)
            e, panel = w.effects, w.effects.layers
            e.builder.click()
            self.assertEqual(panel.mix.items, [])
            e.tick()
            self.assertIn("Слоёв пока нет", e.board.note)
            self.assertEqual(e.board.overlay.height(), e.board.overlay.sizeHint().height())
            self.assertTrue(panel.examples.isVisible())
            self.assertFalse(panel.effect.isVisible() or e.custom.isVisible() or e.apply.isEnabled())
            # Nothing to act on, and nothing breaks.
            panel.key(3), panel.sweep(4), panel.delete(), panel.save(), e.reset_effect(), w.undo(), w.redo()
            w.change_language(1), w.change_language(0)
            submit.reset_mock()
            e.send()
            self.assertFalse(e.streaming)
            submit.assert_not_called()
            panel.insert(False, "aurora")
            panel.note()
            self.assertEqual(panel.item["opacity"], 100)
            self.assertTrue(e.apply.isEnabled() and e.custom.isVisible() and panel.effect.isVisible())
            self.assertEqual(panel.opacity.shown, 100)
            e.tick()
            self.assertEqual(e.board.note, "")
            e.send()
            panel.delete()
            panel.note()
            self.assertEqual(panel.mix.items, [])
            e.tick()
            self.assertTrue(e.apply.isEnabled())  # it can be stopped
            e.send()
            w.undo()
            self.assertEqual([i["effect"] for i in panel.mix.items], ["aurora"])
            # The three layers of the old versions go, the user's own stay.
            old = json.loads(json.dumps(dict(stack=layers.demo())))
            e.set_cfg(old)
            self.assertEqual(panel.mix.items, [])
            e.set_cfg({**old, "blank": True})
            self.assertEqual(len(panel.mix.items), 3)
            e.set_cfg(json.loads(json.dumps(e.export_cfg())))
            self.assertEqual(len(panel.mix.items), 3)

    def test_locked_without_firmware(self):
        import ready
        with patch.object(studio.Connection, "submit") as submit, patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ), patch.object(protocol.LINK.streamer, "version", 0):
            w = studio.Studio()
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.show()
            self.addCleanup(w.close)
            e = w.effects
            row = e.list.item(e.rows["pc", 3])
            self.assertTrue(row.flags() & Qt.ItemIsEnabled)  # no keyboard yet: look around
            e.select_mode(("pc", 3))
            e.send()
            w.received("probe", None, ("USB", None, False), None)
            self.assertTrue(e.locked)
            self.assertFalse(e.streaming)
            self.assertIsNone(e.pc_kind())
            self.assertFalse(row.flags() & Qt.ItemIsEnabled or e.builder.isEnabled())
            self.assertTrue(e.list.item(e.rows[3]).flags() & Qt.ItemIsEnabled)
            self.assertFalse(e.push.isActive())  # nothing was changed on the keyboard
            submit.reset_mock()
            mix = next(iter(ready.MIXES.values()))
            w.play_mix(mix), w.open_mix(mix), w.resume()
            self.assertFalse(e.streaming)
            self.assertIsNone(e.pc_kind())
            self.assertLessEqual({c.args[0] for c in submit.call_args_list}, {"settings"})
            w.change_language(1)
            self.assertEqual(row.toolTip(), studio.tr("Нужна прошивка Rainy Studio"))
            w.change_language(0)
            e.get.click()
            self.assertEqual(w.pages.currentIndex(), w.ASSISTANT)
            # A lost cable changes nothing, our firmware opens everything and goes on.
            w.received("probe", None, None, "gone")
            self.assertTrue(e.locked)
            w.received("probe", None, ("USB", False, False), None)
            self.assertFalse(e.locked or e.get.isVisible())
            self.assertTrue(row.flags() & Qt.ItemIsEnabled and e.builder.isEnabled())
            QApplication.processEvents()
            self.assertTrue(e.streaming)
            self.assertEqual(e.pc_kind(), 3)
            e.stop()

    def test_keyboard_draws(self):
        import fx
        import mix
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(protocol.LINK.streamer, "version", 10, create=True))
        with patch.object(studio.Connection, "submit") as submit:
            w = studio.Studio()
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.show()
            e = w.effects
            e.engine.audio.start = Mock()

            def jobs():
                e.tick()
                out = [c.args for c in submit.call_args_list if c.args[0] in ("play", "animate")]
                submit.reset_mock()
                return out

            try:
                for index, effect in enumerate(fx.EFFECTS):
                    e.stop()
                    e.select_mode(("pc", index))
                    e.send()
                    (action, (blob, levels, dim)), *_ = jobs()
                    self.assertEqual(action, "play", effect.id)
                    self.assertEqual(blob[4], mix.EFFECTS.index(effect.id))
                    self.assertEqual((levels is not None, dim), (effect.id in mix.FED, 100))
                e.select_mode(("pc", fx.EFFECTS.index(fx.BY_ID["cross"])))
                job = jobs()[-1]
                w.received("play", job[1], ("2,4 ГГц", True, True), None)
                self.assertEqual(jobs(), [])            # the keyboard knows it all
                self.assertIn("Играет в клавиатуре", w.status.text())
                self.assertIn("играет", e.source.text())
                e.set_stops(["#123456"])
                self.assertEqual(len(jobs()), 1)        # new colours
                w.received("play", job[1], ("2,4 ГГц", True, True), None)
                w.switch(1)                             # another page: only a sign of life
                e.running()
                self.assertEqual(e.timer.interval(), 1000)
                with patch.object(e.engine, "frame") as frame:
                    e.steered_at -= 5
                    self.assertEqual(len(jobs()), 1)
                    frame.assert_not_called()
                w.received("play", job[1], None, "нет связи")
                self.assertTrue(w.retrying)
                self.assertIsNone(e.steered)
            finally:
                e.stop()
                w.close()

    def test_idle_light(self):
        import automation
        submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(automation, "foreground", return_value="other.exe"))
        self.enterContext(patch.object(protocol.LINK.streamer, "version", 8))
        w = studio.Studio()
        a, e = w.automation, w.effects
        a.used = Mock(return_value=False)
        try:
            w.received("probe", None, ("2,4 ГГц", False, False), None)
            a.consume((80, 1, 1))                       # on the cable
            self.assertFalse(a.rest_timer.isActive())
            a.consume((80, 0, 1))
            self.assertTrue(a.rest_timer.isActive())
            submit.reset_mock()
            a.watch()
            submit.assert_not_called()
            # The stock effect.
            a.used_at -= 61
            a.watch()
            self.assertTrue(a.resting)
            submit.assert_called_once_with("rest", automation.DARK)
            a.watch()
            submit.assert_called_once()
            a.hushed_at -= 3
            a.watch()
            self.assertEqual(submit.call_count, 2)
            w.received("rest", automation.DARK, ("2,4 ГГц", True, True), None)
            self.assertFalse(w.active)
            self.assertTrue(a.resting)
            submit.reset_mock()
            w.probe()
            e.tick()
            submit.assert_not_called()
            a.used.return_value = True
            a.watch()
            self.assertFalse(a.resting)
            submit.assert_called_once_with("reset")
            # A drawing returns as it was.
            a.used.return_value = False
            w.last_frame = bytes(range(243))
            a.used_at -= 61
            a.watch()
            a.consume((80, 1, 1))                       # the cable is back
            self.assertFalse(a.resting)
            self.assertEqual(submit.call_args.args, ("send", w.last_frame))
            # An effect goes dark by its brightness and goes on from there.
            w.last_frame = None
            a.consume((80, 0, 1))
            e.select_mode(("pc", fx.EFFECTS.index(fx.BY_ID["bass"])))
            e.engine.audio.start = Mock()
            e.streaming = True
            e.tick()
            plays = [c.args[1] for c in submit.call_args_list if c.args[0] == "play"]
            self.assertEqual((len(plays[-1][1]), plays[-1][2]), (20, 100))
            a.used_at -= 61
            a.watch()
            plays = [c.args[1] for c in submit.call_args_list if c.args[0] == "play"]
            self.assertEqual(plays[-1][1:], (None, 0))
            e.played(plays[-1])
            submit.reset_mock()
            e.tick()
            submit.assert_not_called()                  # no sound levels meanwhile
            a.used.return_value = True
            a.watch()
            self.assertEqual(submit.call_args.args[1][2], 100)
            # Lost: nothing is sent into the void.
            a.used.return_value = False
            e.stop()
            a.used_at -= 61
            a.watch()
            self.assertTrue(a.resting)
            submit.reset_mock()
            w.received("rest", automation.DARK, None, "нет связи")
            self.assertFalse(a.resting or a.rest_timer.isActive())
            submit.assert_not_called()
            # Switched off in the settings.
            w.received("probe", None, ("2,4 ГГц", False, False), None)
            w.power["rest"] = False
            a.consume((80, 0, 1))
            self.assertFalse(a.rest_timer.isActive())
        finally:
            e.stop()
            w.close()

    def test_activity(self):
        import automation
        used = automation.Activity()
        user = Mock()
        user.GetAsyncKeyState.return_value = 0
        tick = [100]
        user.GetLastInputInfo.side_effect = lambda info: info._obj.__setitem__(1, tick[0]) or 1
        spot = QPoint(5, 5)
        with patch.object(automation.ctypes.windll, "user32", user), patch.object(
            automation.QCursor, "pos", side_effect=lambda: spot), patch.object(
            automation.QApplication, "widgetAt", return_value=None) as over, patch.object(
            automation.fx.PRESSES, "poll"), patch.object(automation.fx.PRESSES, "at", 0.0):
            used()
            self.assertFalse(used())                    # silence
            tick[0], spot = 101, QPoint(9, 5)
            self.assertFalse(used())                    # the mouse moved
            tick[0] = 102
            self.assertTrue(used())                     # input without the mouse
            tick[0], spot = 103, QPoint(1, 1)
            automation.fx.PRESSES.at = 1e12
            self.assertTrue(used())                     # typing while the mouse moves
            automation.fx.PRESSES.at = 0.0
            tick[0] = 104
            user.GetAsyncKeyState.side_effect = lambda key: -32768 if key == 1 else 0
            self.assertFalse(used())                    # a click
            tick[0] = 105
            over.return_value = Mock()
            self.assertTrue(used())                     # the mouse over the program

    def test_remove_rule(self):
        import automation
        self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(automation, "foreground", return_value="other.exe"))
        w = studio.Studio()
        try:
            page = w.settings_page
            w.rules.update({"one.exe": "Закат", "two.exe": "Закат"})
            page.refresh_rules()
            buttons = [b for b in page.rules_view.findChildren(studio.QPushButton)
                       if b.accessibleName().endswith("one.exe")]
            self.assertEqual(len(buttons), 1)
            buttons[0].click()
            self.assertEqual(w.rules, {"two.exe": "Закат"})
            self.assertEqual(studio.read_json(studio.STATE)["rules"], {"two.exe": "Закат"})
            self.app.processEvents()
            self.assertFalse([b for b in page.rules_view.findChildren(studio.QPushButton)
                              if b.accessibleName().endswith("one.exe")])
            with patch.object(automation.QInputDialog, "getItem", return_value=("Закат", True)) as ask:
                w.automation.edit("C:/x/New.exe")
            self.assertNotIn("Отключить", ask.call_args.args[3])
            self.assertEqual(w.rules["new.exe"], "Закат")
        finally:
            w.close()

    def test_keep_mix(self):
        import layers
        import mix
        with patch.object(studio.Connection, "submit") as submit, patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            w = studio.Studio()
            try:
                e = w.effects
                e.builder.click()
                e.layers.mix = layers.Stack([layers.layer("bass"), layers.layer("aurora", 65, 0)])
                e.layers.changed()
                e.send()
                with patch("layer_panel.QMessageBox.question",
                           return_value=studio.QMessageBox.Yes) as ask:
                    e.layers.keep()
                self.assertIn("Бас", ask.call_args.args[2])
                self.assertFalse(e.streaming)
                action, blob = submit.call_args.args
                self.assertEqual(action, "keep_mix")
                self.assertEqual((blob[1], blob[4]), (1, mix.EFFECTS.index("aurora")))
                w.received("keep_mix", blob, ("USB", False, True), None)
                self.assertIn("сам", w.status.text())
                w.stock()
                self.assertEqual(submit.call_args.args, ("reset", "stock"))
            finally:
                w.close()

    def test_composite(self):
        import layers
        a = layers.layer("solid", opacity=50, blend=0, keys=[0], stops=["#ff0000"])
        b = layers.layer("solid", blend=0, stops=["#0000ff"])
        stack = layers.Stack([a,b])
        engine = fx.Engine()
        engine.keys = Mock()
        engine.keys.take.return_value = [1]
        engine.audio.start = Mock()
        def render():
            return engine.frame(stack, {}, ["#111111"]*81)
        self.assertEqual(list(render()[:6]), [127,0,127,0,0,255])
        a["enabled"] = False
        self.assertEqual(list(render()[:3]), [0,0,255])
        a["keys"] = [81]
        self.assertEqual(layers.checked([a]), [])
        for effect in layers.OPTIONS:
            stack.items = [layers.layer(effect.id, blend=i) for i in range(len(layers.MODES))]
            self.assertEqual(len(render()), 243)

    def test_bindings(self):
        host = QWidget()
        host.entries = {}
        api = self.enterContext(patch("pages.ctypes.windll.user32"))
        keys = pages.Hotkeys(host)
        first, second = [row[0] for row in keys.rows[:2]]
        first.setKeySequence(QKeySequence("Ctrl+1"))
        second.setKeySequence(QKeySequence("Ctrl+Num+1"))
        keys.save()
        self.assertEqual(set(keys.registered), {(2, 0x31), (2, 0x61)})
        old = keys.registered.copy()
        saved = keys.path.read_bytes()
        first.setKeySequence(QKeySequence("Ctrl+2"))
        with patch("pages.write_profile", side_effect=OSError("disk full")):
            keys.save()
        self.assertEqual(keys.registered, old)
        self.assertEqual(keys.path.read_bytes(), saved)
        self.assertEqual(api.UnregisterHotKey.call_count, 1)
        self.assertNotIn(api.UnregisterHotKey.call_args.args[1], old.values())
        api.RegisterHotKey.return_value = False
        keys.save()
        self.assertEqual(keys.registered, old)
        keys.unbind()
        api.RegisterHotKey.return_value = True
        restored = pages.Hotkeys(host)
        self.assertEqual(restored.registered, old)
        restored.unbind()

    def test_clear_shortcut_after_profile_deletion(self):
        host = QWidget()
        host.entries = {"My profile": None}
        self.enterContext(patch("pages.ctypes.windll.user32"))
        keys = pages.Hotkeys(host)
        edit, action = keys.rows[0]
        action.setCurrentIndex(action.findData("Профиль · My profile"))
        edit.setKeySequence(QKeySequence("Ctrl+1"))
        keys.save()
        self.assertTrue(keys.registered)
        host.entries.clear()
        keys.refresh()
        edit.clear()
        keys.save()
        self.assertFalse(keys.registered)
        self.assertNotIn("My profile", keys.path.read_text("utf8"))
        keys.unbind()

    def test_settings_sections(self):
        self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        w = studio.Studio()
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.resize(980,630)
        w.show()
        w.switch(w.SETTINGS)
        d = w.settings_page
        w.rules["example.exe"] = "Закат"
        for index in range(7):
            d.sections.button(index).click()
            self.app.processEvents()
            self.assertEqual(d.stack.currentIndex(),index)
            self.assertEqual(d.sections.checkedId(),index)
            self.assertLessEqual(d.stack.currentWidget().minimumSizeHint().width(),d.stack.width())
        d.risk.setChecked(True)
        w.open_battery()
        self.assertEqual(d.sections.checkedId(),1)
        self.assertFalse(d.risk.isChecked())
        self.assertFalse(any(b.isEnabled() for b in d.buttons))
        d.reject()
        self.assertEqual(w.pages.currentIndex(),0)
        w.close()

    def test_priority(self):
        import automation
        import configs
        submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        w = studio.Studio()
        w.effects.select_mode(("pc",0))
        w.effects.send()
        self.assertEqual(studio.read_json(studio.STATE)["pc_running"], "gradient")
        w.received("animate", b"", None, "offline")
        self.assertTrue(w.retrying)
        w.retry()
        self.assertEqual(submit.call_args.args[0], "animate")
        w.rules = {"game.exe": "Закат"}
        original = w.current()
        with patch.object(automation, "foreground", side_effect=["game.exe","other.exe"]):
            w.automation.tick()
            self.assertIsInstance(submit.call_args.args[1], automation.RuleFrame)
            self.assertFalse(w.effects.timer.isActive())
            w.automation.tick()
            self.assertTrue(w.effects.timer.isActive())
            self.assertEqual(w.current(),original)
        w.effects.stop()
        w.last_port = "2,4 ГГц"
        w.online = True
        with patch.object(automation,"receiver_level",return_value=15), patch.object(w.tray,"showMessage") as warn:
            w.automation.battery()
            self.assertEqual(w.battery_badge.text(),"15%")
            self.assertNotIn("%",w.port.text())
            w.automation.next_check = 0
            w.automation.battery()
            warn.assert_called_once()
        with patch.object(w.tray, "showMessage") as warn:
            w.power["save"] = True
            for value in (100,20,19,10,7,5,4):
                w.automation.consume((value,0,1))
                self.assertFalse(w.battery_badge.charging)
                self.assertEqual(w.automation.status(),f"{value}%")
            self.assertEqual(warn.call_count,3)
            self.assertEqual(w.automation.scale(bytes([255])),bytes([102]))
            w.automation.consume((4,1,1))
            self.assertEqual(w.automation.scale(bytes([255])),bytes([255]))
            self.assertTrue(w.battery_badge.charging)
            # The charger lifts the voltage, the percentage means nothing then.
            self.assertEqual(w.automation.status(),"Заряжается")
            self.assertEqual(w.battery_badge.text(),"Заряжается")
            self.assertGreater(w.battery_badge.width(),84)
            w.battery_badge.grab()
            w.power["charging"] = False
            w.automation.present()
            self.assertEqual(w.battery_badge.text(),"4%")
            w.power["charging"] = True
            w.automation.consume((100,1,0))
            self.assertEqual(w.battery_badge.text(),"100%")
            self.assertEqual(w.battery_badge.width(),84)
            self.assertFalse(w.battery_badge.charging)
            w.power["indicator"] = False
            w.automation.present()
            self.assertTrue(w.battery_badge.isHidden())
            self.assertNotIn("%",w.port.text())
        snapshot = ((4,)*81,(5,)*81)
        w.fn.load(snapshot)
        changed = (snapshot[0],(6,)+snapshot[1][1:])
        w.fn.committed(changed,"assign",(0,0,5,6,5))
        w.fn.undo_layout()
        op,payload = submit.call_args.args
        self.assertEqual(op,"restore_keys")
        self.assertEqual(payload["expected"],changed)
        self.assertEqual(payload["layers"][0][0],5)
        w.fn.committed(snapshot,op,payload)
        self.assertFalse(w.fn.undo_stack)
        path = studio.PROFILE.with_name("all.json")
        w.transfer.backup(path,configs.pack(snapshot))
        self.assertEqual(configs.read_config(path,"layout"),configs.pack(snapshot))
        self.assertEqual(len(configs.read_config(path,"shortcuts")),8)
        self.assertEqual(studio.read_json(path)["backup"]["settings"]["rules"],w.rules)
        w.close()

    def test_live_language(self):
        import languages
        import preferences
        old = languages.LANG
        self.enterContext(patch.object(preferences, "PREF", studio.PROFILE.with_name("language.json")))
        self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        window = studio.Studio()
        window.brand.hide()  # as in the smallest window
        try:
            window.effects.list.setCurrentRow(window.effects.rows[("pc", 0)])
            effect = window.effects.current_effect()
            window.switch(window.SETTINGS)
            window.hotkeys.rows[0][0].setKeySequence("Ctrl+T")
            window.effects.streaming = True
            window.last_port, window.online = "2,4 ГГц", True
            window.automation.consume((90, 1, 1))
            for index in [*range(1, len(languages.LANGS)), 0, old]:
                window.settings_page.language.setCurrentIndex(index)
                self.assertEqual(window.battery_badge.text(), languages.tr("Заряжается"))
                self.assertLessEqual(window.layout().minimumSize().width(), window.minimumWidth())
                self.assertEqual(languages.LANG, index)
                self.assertEqual(window.tabs.button(0).text(), languages.tr("Анимации"))
                self.assertEqual(window.pages.currentIndex(), window.SETTINGS)
                self.assertTrue(window.effects.streaming)
                self.assertIs(window.effects.current_effect(), effect)
                self.assertEqual(window.hotkeys.rows[0][0].keySequence().toString(), "Ctrl+T")
                self.assertIsNone(window.restart)
        finally:
            window.effects.streaming = False
            window.settings_page.language.setCurrentIndex(old)
            window.close()

    def test_startup_modes(self):
        import uuid
        import winreg
        key = "Software\\RainyStudioTest-" + uuid.uuid4().hex
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, key).Close()
        try:
            with patch.object(studio, "RUN_KEY", key), patch.object(studio.sys, "frozen", True, create=True):
                for mode in (2, 1, 0):
                    studio.set_startup(mode != 0, mode == 2)
                    self.assertEqual(studio.startup_mode(), mode)
                    if mode:
                        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                            command = winreg.QueryValueEx(handle, "RainyStudio")[0]
                        self.assertEqual(command, f'"{studio.sys.executable}"' + (" --tray" if mode == 2 else ""))
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)

    def test_wheel_moves_the_profiles(self):
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        with patch.object(studio.Connection, "submit"), patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            w = studio.Studio()
            w.setAttribute(Qt.WA_DontShowOnScreen)
            w.resize(980, 630)
            w.show()
            self.addCleanup(w.close)
            w.switch(1)
            QTest.qWait(200)
            bar = w.scroll.horizontalScrollBar()
            self.assertGreater(bar.maximum(), 2 * w.scroll.step)
            bar.setValue(0)

            card = w.scroll.viewport().childAt(40, 30)
            self.assertIsInstance(card, studio.Thumbnail)
            spot = QPointF(w.scroll.viewport().mapTo(w, QPoint(40, 30)))

            def turn(angle):
                # Through the window, as from Windows: the card under the mouse passes it on.
                QTest.wheelEvent(w.windowHandle(), spot, angle)

            turn(QPoint(0, -120))
            turn(QPoint(0, -120))
            QTest.qWait(350)
            self.assertEqual(bar.value(), 2 * w.scroll.step)
            cards = w.scroll.widget().findChildren(studio.Thumbnail)
            self.assertEqual(cards[1].x() - cards[0].x(), w.scroll.step)
            turn(QPoint(0, 120))
            QTest.qWait(350)
            self.assertEqual(bar.value(), w.scroll.step)
            QApplication.sendEvent(w.scroll.viewport(), QWheelEvent(
                QPointF(40, 30), QPointF(w.mapToGlobal(spot)), QPoint(0, -10), QPoint(0, -10), Qt.NoButton,
                Qt.NoModifier, Qt.NoScrollPhase, False))
            self.assertEqual(bar.value(), w.scroll.step + 10)
            for _ in range(40):
                turn(QPoint(0, -120))
            QTest.qWait(350)
            self.assertEqual(bar.value(), bar.maximum())
            w.scroll_by(-1)
            QTest.qWait(350)
            self.assertEqual(bar.value(), bar.maximum() - w.scroll.step)

    def test_window_controls(self):
        with patch.object(studio.Connection, "submit"), patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            window = studio.Studio()
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show()
            self.assertTrue(window.windowFlags() & Qt.FramelessWindowHint)
            self.assertEqual(window.effects.title.fontInfo().family(), "Nunito ExtraBlack")
            self.assertEqual(window.effects.list.fontInfo().family(), "Nunito ExtraBlack")
            # What the system resolves this to depends on Windows (10 has only the second).
            self.assertEqual(window.close_button.font().families(), [studio.theme.icon_font()])
            self.assertFalse(window.hasHeightForWidth())
            self.assertEqual(window.frame_hit(QPoint(2, 2)), 13)
            self.assertEqual(window.frame_hit(QPoint(50, 8)), 2)
            for control in (window.minimize_button, window.maximize_button, window.close_button):
                self.assertEqual(window.frame_hit(control.geometry().center()), 1)
            window.maximize_button.click()
            self.assertTrue(window.isMaximized())
            self.assertEqual(window.maximize_button.toolTip(), studio.tr("Восстановить"))
            window.maximize_button.click()
            self.assertFalse(window.isMaximized())
            window.minimize_button.click()
            self.assertTrue(window.isMinimized())
            window.showNormal()
            window.close_button.click()
            self.assertFalse(window.isVisible())

    def test_compact_layout(self):
        with patch.object(studio.Connection, "submit"), patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            window = studio.Studio()
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.press_timer.stop()
            window.show()
            effects = window.effects
            effects.engine.audio.start = Mock()
            for size in (window.size(), window.minimumSize()):
                window.resize(size)
                window.switch(0)
                for index, effect in enumerate(fx.EFFECTS):
                    with self.subTest(size=size.toTuple(), effect=effect.id):
                        effects.select_mode(("pc", index))
                        effects.timer.stop()
                        self.app.processEvents()
                        window.layout().activate()
                        self.app.processEvents()
                        board = effects.board
                        for stop in effects.settings.findChildren(pages.ColorStop):
                            self.assertEqual(stop.width(), stop.height())
                            self.assertTrue(stop.parentWidget().rect().contains(stop.geometry()))
                            pixel = stop.grab().toImage()
                            center = pixel.pixelColor(pixel.width() // 2, pixel.height() // 2)
                            self.assertEqual(center.name(), stop.colour.name())
                        self.assertLess(board.case.bottom(), board.overlay.y())
                        self.assertTrue(effects.rect().contains(effects.custom.geometry()))
                        self.assertGreaterEqual(effects.custom.width(), effects.custom.minimumSizeHint().width())
                        self.assertGreaterEqual(effects.custom.height(), effects.custom.minimumSizeHint().height())
                for page in (window.PAINT, window.KEYS, window.MACROS, window.HOTKEYS):
                    window.switch(page)
                    self.app.processEvents()
                    panel = window.pages.currentWidget()
                    self.assertGreaterEqual(panel.width(), panel.minimumSizeHint().width())
                    self.assertGreaterEqual(panel.height(), panel.minimumSizeHint().height())
            window.close()

    def test_preview_waits_for_confirmation(self):
        with patch.object(studio.Connection, "submit") as submit, patch.object(
            studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False
        ):
            window = studio.Studio()
            effects = window.effects
            for name in ("helix", "shallows", "bounce", "split_beam"):
                effect = fx.BY_ID[name]
                effects.select_mode(("pc", fx.EFFECTS.index(effect)))
                self.assertIs(effects.current_effect(), effect)
                effects.tick()
            effects.send()
            previous = effects.board.colors.copy()
            effects.tick()
            action, proposed = submit.call_args.args
            self.assertEqual(action, "animate")
            self.assertEqual(effects.board.colors, previous)
            confirmed = bytes(range(243))
            submit.reset_mock()
            window.received(action, proposed, ("USB", True, confirmed), None)
            self.assertEqual(effects.board.colors, previous)
            self.assertEqual(submit.call_args.args[0], "animate")
            window.setAttribute(Qt.WA_DontShowOnScreen)
            window.show()
            window.received(action, proposed, ("USB", True, confirmed), None)
            expected = pages.shown(pages.scaled(confirmed, effects.sliders[0].value()))
            self.assertEqual(effects.board.colors, expected)
            effects.stop()
            window.close()


if __name__ == "__main__":
    unittest.main()
