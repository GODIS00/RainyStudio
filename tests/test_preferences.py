"""Run update and reset checks against simulated USB and temporary files."""
import tempfile
import unittest
import zlib
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

import preferences
from firmware import update


try:
    update.factory()
except update.Missing as error:
    raise unittest.SkipTest(str(error))


class SettingsTests(unittest.TestCase):
    def test_both_images_and_unknown_device(self):
        crc = {name: bytes.fromhex(value)[::-1] for value, name in update.KNOWN.items()}
        for name in update.IMAGES:
            self.assertEqual(update.image(name)[-4:], crc[name])
        for source, target in (("studio", "stock"), ("v6", "v10"), ("v7", "v10"), ("v8a", "v10"), ("v8", "v10"), ("stock", "v10"),
                               ("v9-original", "v10"), ("v9-2", "v10"), ("v10", "stock")):
            dev = Mock()
            dev.write.return_value = 64
            dev.read.return_value = bytes.fromhex("05020000")
            progress = []
            with patch.object(update, "wired", return_value=nullcontext(dev)), patch.object(
                update, "query", side_effect=[crc[source], crc[target], b"????", crc[target]]
            ), patch.object(update.time, "sleep"), patch("builtins.print"):
                update.update(target, progress.append, crc[source])
                self.assertEqual(dev.write.call_count, len(update.packets(update.image(target))))
                self.assertGreater(progress[-1], 90)
                dev.write.reset_mock()
                with self.assertRaises(ValueError):
                    update.update(target)
                with self.assertRaises(ValueError):
                    update.update(target, expected_current=crc[source])
                dev.write.assert_not_called()

    def test_invalid_firmware(self):
        """A damaged patch or factory image never becomes an image to install."""
        stock, made = update.image("stock"), update.image("v10")
        bad = bytearray(stock)
        bad[500] ^= 1
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source = (update.HERE / update.PATCH).read_bytes()
            (base / update.STOCK).write_bytes(stock)
            with patch.object(update, "HERE", base), patch.object(update, "STORE", base):
                for damaged in (source[:-9] + b"?" + source[-8:], source[:60] + b"?" + source[61:], b""):
                    (base / update.PATCH).write_bytes(damaged)
                    with self.assertRaises((ValueError, zlib.error)):
                        update.image("v10")
                (base / update.PATCH).write_bytes(source)
                self.assertEqual(update.image("v10"), made)
                (base / update.STOCK).write_bytes(bad)
                with self.assertRaises(update.Missing):
                    update.image("v10")

    def test_factory_image_from_the_updater(self):
        stock = update.image("stock")
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            official = base / "RGB Firmware.exe"
            with patch.object(update, "HERE", base), patch.object(update, "STORE", base / "store"):
                official.write_bytes(b"MZ" + bytes(700) + b"KNLT" + bytes(90) + stock[:-1])
                with self.assertRaises(update.Missing):
                    update.adopt(official)
                with self.assertRaises(update.Missing):
                    update.factory()
                official.write_bytes(b"MZ" + bytes(700) + b"KNLT" + bytes(90) + stock + b"tail")
                update.adopt(official)
                self.assertEqual(update.factory(), stock)

    def test_reset(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(preferences, "QProcess"):
            base = Path(directory)
            files = ("studio.json", "shortcuts.json", "editor.json", "language.json")
            for name in (*files, "keymap-backup.json"):
                (base / name).write_text(name)
            with patch.object(preferences, "PROFILE", base / "editor.json"):
                preferences.finish_restart("reset", Mock(), Mock())
            backup, = base.glob("backup-*")
            for name in files:
                self.assertFalse((base / name).exists())
                self.assertEqual((backup / name).read_text(), name)
            self.assertTrue((base / "keymap-backup.json").exists())


if __name__ == "__main__":
    unittest.main()
