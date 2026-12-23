"""What the second audit found in the program. No USB access."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMenu

import languages

languages.select_language(0)

import configs
import device
import fx
import journal
import layers
import native
import pages
import preferences
import protocol
import studio
import updater
from firmware import update

MACRO, STRANGE = 0x7700, 0x6A6A  # a macro of VIA; a code nobody knows


def layout():
    """(Fn layer, base layer) as the keyboard gives them, the Fn key in place."""
    base, fn = [4] * 81, [4] * 81
    base[76] = 0x5221
    return fn, base


class Keyboard:
    """Answers every tagged packet, but some answers get lost on the way."""

    def __init__(self, lost=0, version=9):
        self.lost, self.version, self.replies = lost, version, []

    def write(self, data):
        reply = bytearray(data[1:])
        reply[3:5] = b"\xa7\x10"
        reply[12] = self.version
        if self.lost:
            self.lost -= 1
        else:
            self.replies.append(bytes(reply))
        return 33

    def read(self, *_):
        return self.replies.pop(0) if self.replies else b""


class VersionTests(unittest.TestCase):
    def test_a_lost_answer_is_asked_again(self):
        self.assertEqual(protocol.version(Keyboard(lost=1), 0.01), 9)

    def test_silence_is_not_an_old_firmware(self):
        with self.assertRaises(protocol.LinkError):
            protocol.version(Keyboard(lost=99), 0.01)

    def test_link_does_not_stay_open_without_a_version(self):
        link = protocol.Link()
        board = Keyboard()
        board.open_path = board.close = Mock()
        with patch.object(link, "candidates", return_value=[(protocol.USB, b"x")]), \
                patch.object(protocol, "Device", return_value=board), \
                patch.object(protocol, "version", side_effect=protocol.LinkError("silence")):
            with self.assertRaises(protocol.LinkError):
                link.open()
        self.assertIsNone(link.device)


class KeycodeTests(unittest.TestCase):
    def test_a_layout_with_unknown_codes_can_be_saved(self):
        fn, base = layout()
        base[40], fn[41] = MACRO, STRANGE
        saved = configs.unpack(configs.pack((fn, base)))["layers"]
        self.assertEqual((saved[0][40], saved[1][41]), (MACRO, STRANGE))

    def test_the_original_layout_is_read_back(self):
        fn, base = layout()
        base[40] = STRANGE
        with tempfile.TemporaryDirectory() as folder:
            page = types.SimpleNamespace(backup_path=Path(folder) / "keys.json", backup_error=None, host=Mock(),
                                         backup={0: tuple(base), 1: tuple(fn)})
            pages.KeysPage.save_backup(page)
            self.assertEqual(pages.KeysPage.read_backup(page), page.backup)
            self.assertIsNone(page.backup_error)

    def test_a_file_cannot_bring_a_new_unknown_code(self):
        fn, base = layout()
        target = configs.unpack(configs.pack((fn, base)))
        target["layers"][0][40] = STRANGE
        with self.assertRaises(ValueError):
            configs.changes((fn, base), target)
        # The key had it at first, so it may have it again.
        self.assertEqual(len(configs.changes((fn, base), target, {0: target["layers"][0], 1: fn})), 1)
        target["layers"][0][40] = MACRO
        self.assertEqual(len(configs.changes((fn, base), target)), 1)

    def restore(self, target, own=None):
        fn, base = layout()
        keys = {0: list(base), 1: list(fn)}
        payload = {"layers": target, "expected": (tuple(fn), tuple(base))}
        if own:
            payload["own"] = own
        with patch.object(native, "mapping", side_effect=lambda dev, layer: tuple(keys[layer])), \
                patch.object(native, "write_key", side_effect=lambda dev, layer, i, code: keys[layer].__setitem__(i, code)):
            native.execute(None, "restore_keys", payload, False)
        return keys

    def test_only_the_own_layout_brings_unknown_codes_back(self):
        fn, base = layout()
        base[40] = STRANGE
        target = {0: base, 1: fn}
        with self.assertRaises(ValueError):
            self.restore(target)
        self.assertEqual(self.restore(target, own=target)[0][40], STRANGE)

    def test_one_key_gets_its_unknown_default_back(self):
        fn, base = layout()
        keys = {0: list(base), 1: list(fn)}
        with patch.object(native, "mapping", side_effect=lambda dev, layer: tuple(keys[layer])), \
                patch.object(native, "write_key", side_effect=lambda dev, layer, i, code: keys[layer].__setitem__(i, code)):
            native.execute(None, "assign", (0, 40, 4, STRANGE, STRANGE), False)
            self.assertEqual(keys[0][40], STRANGE)
            with self.assertRaises(ValueError):
                native.execute(None, "assign", (0, 41, 4, STRANGE, 4), False)


class WriteFailedTests(unittest.TestCase):
    """The keyboard plays what was asked for, only its memory did not take the choice."""

    def setUp(self):
        self.link = protocol.Link()
        self.link.device, self.link.pid = Mock(), protocol.USB
        self.link.streamer.version = 9
        self.link.cached = True
        for name in ("carrier", "state"):
            self.enterContext(patch.object(self.link, name, return_value=(True, None)))
        self.transfer = self.enterContext(patch.object(protocol, "transfer"))

    def test_choose(self):
        with patch.object(protocol, "ask", side_effect=protocol.WriteFailed("Ошибка записи")):
            self.assertEqual(self.link.run("choose", 2)[1:], (False, True))
        self.transfer.assert_called_once()  # the colouring leaves the stage
        self.assertTrue(self.link.mix)
        self.assertIn("не записался", self.link.note)

    def test_stock_effects(self):
        with patch.object(protocol, "ask", side_effect=protocol.WriteFailed("Ошибка записи")):
            self.link.run("choose", protocol.NOBODY)
        self.assertFalse(self.link.mix)
        self.assertEqual(self.link.note, "Ошибка записи")

    def test_keep_mix(self):
        with patch.object(protocol, "upload", side_effect=protocol.WriteFailed("Ошибка записи")):
            self.assertEqual(self.link.run("keep_mix", (b"x", 1))[1:], (False, True))
        self.transfer.assert_called_once()
        self.assertTrue(self.link.mix)
        self.assertIn("не записался", self.link.note)


class AudioTests(unittest.TestCase):
    def test_follows_the_default_device(self):
        import numpy as np
        np.fft.rfft(np.zeros(8))
        heard, now = [], ["speakers"]

        class Recorder:
            def __init__(self, name):
                self.name = name

            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def record(self, numframes):
                time.sleep(0.005)
                heard.append(self.name)
                return np.zeros((numframes, 2))

        card = types.ModuleType("soundcard")
        card.mediafoundation = types.ModuleType("soundcard.mediafoundation")
        card.mediafoundation._Recorder = type("_Recorder", (), {})
        card.default_speaker = lambda: types.SimpleNamespace(name=now[0], id=now[0])
        card.get_microphone = lambda id, include_loopback: types.SimpleNamespace(recorder=lambda **_: Recorder(id))
        audio = fx.Audio()
        with patch.dict(sys.modules, {"soundcard": card, "soundcard.mediafoundation": card.mediafoundation}), \
                patch.object(fx.Audio, "RECHECK", 0.05, create=True):
            audio.start()
            try:
                self.wait(lambda: "speakers" in heard)
                now[0] = "headphones"
                self.wait(lambda: "headphones" in heard)
                self.assertEqual(heard[-1], "headphones")
            finally:
                audio.stop()
                audio.thread.join(5)

    def wait(self, done):
        limit = time.monotonic() + 3
        while not done() and time.monotonic() < limit:
            time.sleep(0.01)


class UpdateFolderTests(unittest.TestCase):
    def test_old_installers_go_once_the_new_one_is_there(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            old = folder / "RainyStudio-1.0.0-beta-portable.zip"
            other = folder / "notes.txt"
            part = folder / "tmpabc.part"
            for path in (old, other, part):
                path.write_bytes(b"x")
            name = updater.wanted("9.9.9")
            data = b"new"
            import hashlib
            answers = {"sums": b"", "sig": b"", "file": data}

            def fetch(url, limit, progress=None, target=None):
                if target:
                    target.write(answers[url])
                return answers[url]

            release = {"version": "9.9.9", "files": {name: "file", updater.SUMS: "sums", updater.SIGNATURE: "sig"}}
            with patch.object(updater, "fetch", fetch), \
                    patch.object(updater, "expected", return_value=hashlib.sha256(b"other").hexdigest()):
                with self.assertRaises(updater.Forged):
                    updater.download(release, folder=folder)
            self.assertTrue(old.exists())
            with patch.object(updater, "fetch", fetch), \
                    patch.object(updater, "expected", return_value=hashlib.sha256(data).hexdigest()):
                path, _ = updater.download(release, folder=folder)
            self.assertEqual({p.name for p in folder.iterdir()}, {path.name, "notes.txt"})


class LaunchTests(unittest.TestCase):
    def test_nobody_can_swap_the_installer_between_check_and_start(self):
        """The file is held from the check to the start, and Windows can still run it."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "setup.exe"
            shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "whoami.exe", path)
            other = Path(folder) / "other.exe"
            other.write_bytes(b"evil")
            tried = []

            def start(program, arguments):
                for swap in (lambda: path.write_bytes(b"evil"), lambda: other.replace(path), path.unlink):
                    with self.assertRaises(OSError):
                        swap()
                    tried.append(swap)
                run = subprocess.run([program], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
                return run.returncode == 0, 1

            with patch.object(updater.QProcess, "startDetached", side_effect=start):
                self.assertTrue(updater.launch(path, updater.digest(path)))
            self.assertEqual(len(tried), 3)
            path.unlink()  # and it is free again afterwards


class JournalTests(unittest.TestCase):
    def test_the_log_tells_the_firmwares_apart(self):
        job = preferences.Flash(None, "v10", b"")
        with patch.object(update, "update"), patch.object(update, "image", return_value=bytes.fromhex("ff03cb2e")), \
                self.assertLogs(journal.LOG, "INFO") as log:
            job.run()
        self.assertIn("2ecb03ff", log.output[0])


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "PROFILE", folder / "profile.json"))
        self.enterContext(patch.object(studio, "STATE", folder / "studio.json"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.submit = self.enterContext(patch.object(studio.Connection, "submit"))
        self.w = w = studio.Studio()
        w.resize(1240, 744)
        w.show()

        def end():
            w.exiting = True
            w.close()
            w.deleteLater()
            self.settle()

        self.addCleanup(end)

    def settle(self):
        for _ in range(3):
            self.app.processEvents()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)

    def dismiss(self):
        """Closes whatever window or menu is open, like Esc."""
        view = self.app.activePopupWidget() or self.app.activeModalWidget()
        if view:
            view.close()

    def test_windows_and_menus_are_gone_once_closed(self):
        from PySide6.QtWidgets import QFileDialog
        import looks
        w = self.w
        panel = w.effects.layers
        panel.show_items([layers.layer("aurora", 100, 0)])
        w.effects.select_mode(("pc", 3))
        protocol.LINK.streamer.version = 9
        self.addCleanup(setattr, protocol.LINK.streamer, "version", 0)
        snapshot = tuple(tuple(x) for x in layout())
        changed = configs.unpack(configs.pack(snapshot))
        changed["layers"][0][40] = 5

        def confirm():
            w.transfer.pending = (None, changed)
            w.transfer.ready(snapshot)

        for name, show in (("gallery", panel.gallery), ("slots", panel.keep), ("mixes", panel.open_menu),
                           ("layers", panel.add_menu), ("palettes", w.effects.palette_menu), ("accent", w.theme_menu),
                           ("profiles", w.profile_menu), ("export", lambda: looks.save(w)),
                           ("question", lambda: w.settings_page.ask("Установить", "x")), ("layout", confirm)):
            with self.subTest(name):
                self.settle()
                before = len(w.findChildren(QDialog)) + len(w.findChildren(QMenu))
                closer = QTimer(interval=30)
                closer.timeout.connect(self.dismiss)
                closer.start()
                with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
                    show()
                closer.stop()
                self.settle()
                self.assertEqual(len(w.findChildren(QDialog)) + len(w.findChildren(QMenu)), before)

    def test_mix_keys_from_a_file_need_the_firmware(self):
        fn, base = layout()
        target = configs.unpack(configs.pack((fn, base)))
        target["layers"][1][16] = 0x7E40
        protocol.LINK.streamer.version = 8
        self.addCleanup(setattr, protocol.LINK.streamer, "version", 0)
        self.w.transfer.pending = (None, target)
        with patch.object(self.w.transfer, "warn") as warn, patch.object(configs.QMessageBox, "exec") as ask:
            self.w.transfer.ready((tuple(fn), tuple(base)))
        ask.assert_not_called()
        self.assertIn("V10", str(warn.call_args.args[0]))
        self.assertFalse(self.w.transfer.writing)

    def test_v9_is_told_about_the_update(self):
        page = self.w.settings_page.device
        self.w.received("probe", None, ("USB", False, False), None)
        link = protocol.LINK
        self.addCleanup(setattr, link.streamer, "version", 0)
        self.addCleanup(setattr, link, "minor", 0)
        for version, minor, text in ((9, 0, "Rainy Studio V9  ·  в настройках есть V10"),
                                     (9, 2, "Rainy Studio V9.2  ·  в настройках есть V10"), (10, 0, "Rainy Studio V10")):
            link.streamer.version, link.minor = version, minor
            page.refresh()
            self.assertEqual(page.values["firmware"].text(), text)

    def test_events_are_watched_only_while_a_search_field_is_in_use(self):
        """A filter in Python over all events of the program costs a lot on every one."""
        seen = []
        real = pages._ClickOnly.eventFilter
        self.w.switch(2)
        field = self.w.fn.search
        with patch.object(pages._ClickOnly, "eventFilter", lambda me, obj, event: seen.append(1) or real(me, obj, event)):
            self.settle()
            self.w.setStyleSheet(self.w.styleSheet() + " ")
            self.settle()
            self.assertEqual(len(seen), 0)
            with patch.object(QApplication, "focusWidget", return_value=field):
                self.app.focusChanged.emit(None, field)
                QTest.mouseClick(self.w.fn.title, Qt.LeftButton)
                self.assertGreater(len(seen), 0)
                with patch.object(field, "clearFocus") as clear:
                    QTest.keyClick(field, Qt.Key_Escape)
                clear.assert_called()
            self.app.focusChanged.emit(field, None)
            seen.clear()
            self.settle()
            self.assertEqual(len(seen), 0)


class ImageTests(unittest.TestCase):
    def test_every_published_image_may_be_updated(self):
        for crc in ("85e44b00", "913041d0", "63c4a95c"):
            self.assertIn(crc, update.KNOWN)
        self.assertEqual(update.KNOWN["2ecb03ff"], "v9-2")
        self.assertEqual(sum(name == "v10" for name in update.KNOWN.values()), 1)
        self.assertEqual({device.firmware_name(crc) for crc, name in update.KNOWN.items() if name in ("v10", "v9-2")},
                         {"Rainy Studio V10", "Rainy Studio V9.2"})


if __name__ == "__main__":
    unittest.main()
