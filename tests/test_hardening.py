"""Regression tests for the 0.9.1 maintenance release. No physical USB access."""
from contextlib import nullcontext
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch
import zlib

import automation
import protocol
from firmware import patch as delta, update


class Transport(unittest.TestCase):
    def test_rest_reaches_link(self):
        with patch.object(protocol, "LINK") as link:
            protocol.connect("rest", automation.DARK)
            link.run.assert_called_once_with("rest", automation.DARK)

    def test_persistent_writes_are_not_replayed(self):
        for action, data in (("keep_mix", b"x"), ("reset", "stock"), ("idle", 3), ("choose", 1)):
            with patch.object(protocol, "LINK") as link:
                link.run.side_effect = protocol.LinkError("lost")
                with self.assertRaises(protocol.LinkError):
                    protocol.connect(action, data)
                link.run.assert_called_once_with(action, data)
                link.close.assert_called_once()

    def test_short_version_reply(self):
        packet = protocol.request(29, b"RS")
        whole = packet[:3] + bytes([167, 16]) + packet[5:12]
        dev = Mock()
        dev.write.return_value = 33
        dev.read.side_effect = [whole, b"", whole + bytes([9]) + bytes(19)]
        with patch("protocol.drain"), patch("protocol.secrets.token_bytes", return_value=b"RS"):
            self.assertEqual(protocol.version(dev), 9)

    def test_bad_backup_preserved(self):
        from pages import KeysPage
        with tempfile.TemporaryDirectory() as folder:
            page = Mock()
            page.backup_path = Path(folder) / "keys.json"
            page.backup_path.write_bytes(b"{")
            self.assertIsNone(KeysPage.read_backup(page))
            page.backup = {}
            KeysPage.save_backup(page)
            page.host.notify.assert_called_once()
            self.assertEqual(page.backup_path.read_bytes(), b"{")


class Updater(unittest.TestCase):
    def test_patch_limits(self):
        good = delta.make(b"abc", b"abcd")
        self.assertEqual(delta.apply(b"abc", good), b"abcd")
        head = good[:len(delta.MAGIC) + 64]
        for bad in (good[:-1], good + b"x", head + b"invalid",
                    head + zlib.compress(bytes(delta.MAX_PATCH + 1)),
                    head + zlib.compress(struct.pack("<II", delta.MAX_IMAGE + 1, 0)),
                    head + zlib.compress(struct.pack("<IIII", 4, 1, 4, 1) + b"d")):
            with self.assertRaises(ValueError):
                delta.apply(b"abc", bad)

    def test_rollback_needs_only_stock(self):
        crc = bytes.fromhex("004be485")
        with patch.object(update, "image", return_value=bytes(16) + crc) as image, \
                patch.object(update, "wired", return_value=nullcontext(Mock())), \
                patch.object(update, "query", return_value=crc):
            update.update("stock")
            image.assert_called_once_with("stock")

    def test_bad_ack_stops_immediately(self):
        for ack in ("0502", "05020300"):
            dev = Mock()
            dev.write.return_value = 64
            dev.read.return_value = bytes.fromhex(ack)
            with patch.object(update, "image", return_value=bytes(20)), \
                    patch.object(update, "wired", return_value=nullcontext(dev)), \
                    patch.object(update, "query", return_value=bytes.fromhex("004be485")):
                with self.assertRaises(OSError):
                    update.update("v10")
                dev.write.assert_called_once()


class Flash(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import verify
        except (update.Missing, ImportError) as exc:
            raise unittest.SkipTest(str(exc))
        cls.emu = verify

    def test_interrupted_payload_and_retry(self):
        import layers
        emu = self.emu

        class LostPage(emu.Board):
            lost = False

            def flash_write(self, cpu, *args):
                if self.args()[0] == emu.SECTOR + 512 and not self.lost:
                    self.lost = True
                    self.back()
                    return
                super().flash_write(cpu, *args)

        board = LostPage()
        items = [layers.layer("breath", 100, 0)]
        emu.Player(items, board, drawing=["#112233"] * 81)
        self.assertTrue(board.lost)
        self.assertFalse(protocol.mix_status(board)["saved"])
        board.cold()
        board.dispatch()
        self.assertFalse(protocol.mix_status(board)["enabled"])
        emu.Player(items, board, drawing=["#112233"] * 81)
        self.assertTrue(protocol.mix_status(board)["saved"])

    def test_config_ignores_foreign_tag(self):
        board = self.emu.Board()
        start = self.emu.SECTOR + 5 * 4096
        board.flash[start + 4088:start + 4096] = bytes([165]) + b"foreign"
        before = bytes(board.flash)
        with self.assertRaises(protocol.WriteFailed):
            protocol.ask(board, protocol.MIX_IDLE, bytes([5]))
        self.assertEqual(bytes(board.flash), before)
        self.assertEqual(board.erased, 0)
        self.assertEqual(protocol.mix_status(board)["idle"], 0)

    def test_lost_config_write_can_be_retried(self):
        emu = self.emu

        class Lost(emu.Board):
            fail = True

            def flash_write(self, cpu, *args):
                if self.fail and self.args()[0] >= emu.SECTOR + 5 * 4096:
                    self.fail = False
                    self.back()
                    return
                super().flash_write(cpu, *args)

        board = Lost()
        with self.assertRaises(protocol.WriteFailed):
            protocol.ask(board, protocol.MIX_IDLE, bytes([7]))
        self.assertEqual(protocol.mix_status(board)["idle"], 0)
        protocol.ask(board, protocol.MIX_IDLE, bytes([7]))
        board.cold()
        self.assertEqual(protocol.mix_status(board)["idle"], 7)

    def test_invalid_mix_does_not_erase(self):
        import layers
        import mix
        board = self.emu.Board()
        blob = mix.pack([layers.layer("gradient", 100, 0)])
        for at, value in ((3, 1), (50, 128), (10, 0)):
            bad = bytearray(blob)
            self.assertNotEqual(bad[at], value)
            bad[at] = value
            with self.assertRaises(protocol.LinkError):
                protocol.upload(board, bytes(bad))
        self.assertEqual(board.erased, 0)
