"""Updates without the network: signatures, choice of a release, download, window."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import languages

languages.select_language(0)

import studio
import updater

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
except ImportError as error:
    raise unittest.SkipTest(str(error))


def release(tag, **more):
    return {"tag_name": tag, "assets": [], "body": "", **more}


class SignatureTests(unittest.TestCase):
    def test_rfc_8032(self):
        key = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
        good = bytes.fromhex("92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
                             "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")
        self.assertTrue(updater.signed(b"\x72", good, key))
        self.assertFalse(updater.signed(b"\x73", good, key))

    def test_against_library(self):
        for n in range(12):
            private = Ed25519PrivateKey.generate()
            key = private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
            text = bytes([n]) * n
            good = private.sign(text)
            self.assertTrue(updater.signed(text, good, key))
            for at in (0, 31, 32, 63):
                bad = bytearray(good)
                bad[at] ^= 1
                self.assertFalse(updater.signed(text, bytes(bad), key))
            # The same signature with S + Q must not pass as another one.
            s = int.from_bytes(good[32:], "little") + updater.Q
            self.assertFalse(updater.signed(text, good[:32] + s.to_bytes(32, "little"), key))
        self.assertFalse(updater.signed(b"", b"", updater.KEY))
        self.assertIsNotNone(updater._point(updater.KEY))


class ReleaseTests(unittest.TestCase):
    def test_numbered_beta(self):
        order = ["1.0.0-beta", "1.0.0-beta.2", "1.0.0-beta.10", "1.0.0-rc.1", "1.0.0"]
        for a, b in zip(order, order[1:]):
            self.assertLess(updater.number(a), updater.number(b))
        releases = [{"tag_name": "v1.0.0-beta.2", "prerelease": True}]
        self.assertEqual(updater.newest(releases, order[0])["version"], order[1])
        self.assertIsNone(updater.newest(releases, "0.9.9"))
        self.assertIsNone(updater.newest([{"tag_name": "v1.1.0-beta"}], "1.0.0"))

    def test_choice(self):
        found = updater.newest([release("v0.9.1-beta"), release("v0.10.0-beta"), release("v0.9.9-beta"),
                                release("v2.0.0", draft=True), release("v3.0.0", prerelease=True),
                                release("nightly"), "junk"], "0.9.3-beta")
        self.assertEqual(found["version"], "0.10.0-beta")
        self.assertEqual(updater.newest([release("v1.0.0")], "1.0.0-beta")["version"], "1.0.0")
        for same in ("0.9.3-beta", "0.9.2-beta"):
            self.assertIsNone(updater.newest([release("v" + same)], "0.9.3-beta"))
        self.assertIsNotNone(updater.number(updater.VERSION))

    def test_notes(self):
        text = "Привет\r\n\r\n---\r\n\r\nHello"
        self.assertEqual((updater.notes(text, 0), updater.notes(text, 3)), ("Привет", "Hello"))
        self.assertEqual(updater.notes("One", 0), "One")

    def test_plain_http_is_refused(self):
        with self.assertRaises(ValueError):
            updater.fetch("http://github.com/x", 10)

    def test_download(self):
        private = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(updater, "KEY", private.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)))
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / "updates"
        name, content = "RainyStudio-1.2.3-portable.zip", b"new program"

        def attempt(sums, signature=None, got=content, files=(name, updater.SUMS, updater.SIGNATURE)):
            sums = sums.encode()
            web = {name: got, updater.SUMS: sums, updater.SIGNATURE: (signature or private.sign(sums)).hex().encode()}

            def fetch(url, limit, progress=None, target=None):
                return target.write(web[url]) if target else web[url]

            with patch.object(updater, "fetch", fetch):
                return updater.download({"version": "1.2.3", "files": {n: n for n in files}}, folder=folder)

        line = hashlib.sha256(content).hexdigest() + "  " + name + "\n"
        folder.mkdir(parents=True, exist_ok=True)
        other = folder / "unrelated.txt"
        other.write_bytes(b"keep")
        path, value = attempt(line)
        self.assertEqual(other.read_bytes(), b"keep")
        self.assertEqual(path.read_bytes(), content)
        with patch.object(updater.QProcess, "startDetached", return_value=(True, 1)) as start:
            path.write_bytes(b"swapped")
            self.assertFalse(updater.launch(path, value))
            start.assert_not_called()
            path.write_bytes(content)
            self.assertTrue(updater.launch(path, value))
        with self.assertRaises(updater.Forged):
            attempt(line, got=b"other program")
        self.assertEqual(set(folder.iterdir()), {path, other})
        self.assertEqual(path.read_bytes(), content)
        with self.assertRaises(updater.Forged):
            attempt(line, signature=bytes(64))
        with self.assertRaises(updater.Forged):
            attempt(line.replace("1.2.3", "1.2.2"))  # a good old list for a new release
        with self.assertRaises(updater.Unsigned):
            attempt(line, files=(name, updater.SUMS))


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module, name, file in ((studio, "PROFILE", "profile.json"), (studio, "STATE", "studio.json"),
                                   (updater, "PROFILE", "profile.json")):
            self.enterContext(patch.object(module, name, folder / file))
        self.folder = folder
        self.enterContext(patch.object(studio.Connection, "submit"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.threads = self.enterContext(patch.object(updater.threading, "Thread"))
        self.w = studio.Studio()
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.addCleanup(self.w.close)
        self.page = self.w.settings_page.updates

    def test_quiet_until_asked(self):
        self.page.daily_check()
        self.assertFalse(self.page.timer.isActive())
        self.threads.assert_not_called()
        self.page.daily.setChecked(True)
        self.assertEqual(self.threads.call_count, 1)
        self.page.show_result(None, None)
        self.page.daily_check()
        self.assertEqual(self.threads.call_count, 1)  # once a day
        self.assertTrue(studio.read_json(studio.STATE)["updates"]["auto"])
        self.page.daily.setChecked(False)
        self.assertFalse(self.page.timer.isActive())

    def test_result(self):
        found = {"version": "9.9.9", "files": {}, "notes": "Новое"}
        self.page.show_result(found, None)
        self.assertEqual(self.page.status.text(), "Доступна версия 9.9.9")
        self.assertFalse(self.page.get.isHidden())
        self.page.finish(None, updater.Unsigned("x"))
        self.assertIn("нет подписи", self.page.status.text())
        self.page.asked = True
        self.page.show_result(None, OSError("offline"))
        self.assertEqual(self.page.status.text(), "Не удалось проверить обновления")
        self.page.show_result(None, None)
        self.assertTrue(self.page.get.isHidden())

    def test_install(self):
        self.w.persist()
        ready = (self.folder / "setup.exe", "hash")
        with patch.object(updater, "installed", return_value=True), \
                patch.object(self.w.settings_page, "ask", side_effect=[False, True]), \
                patch.object(self.w, "quit_app") as leave:
            self.page.finish(ready, None)
            self.assertIsNone(self.w.after_exit)
            leave.assert_not_called()
            self.page.finish(ready, None)
            self.assertEqual(self.w.after_exit, ready)
            leave.assert_called_once()
        self.assertTrue(list((self.folder / "backups").glob("*/studio.json")))


if __name__ == "__main__":
    unittest.main()
