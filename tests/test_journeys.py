"""Whole journeys with a keyboard that is only software: factory firmware, cables that
come and go, sleep. The device thread, the link and the window are the real ones."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import languages

languages.select_language(0)

import layers
import native
import protocol
import studio
from firmware import update

try:
    from verify import Board
except update.Missing as error:
    raise unittest.SkipTest(str(error))


class Via:
    """The factory half: lighting, key layers and the knob, as VIA asks for them."""

    def __init__(self):
        self.light = {1: [7], 2: [10], 3: [2], 4: [6, 255]}
        self.keys = {0: bytearray(192), 1: bytearray(192)}
        for layer in self.keys:
            for idx in range(81):
                pos = native.MATRIX.index(idx) * 2
                self.keys[layer][pos:pos + 2] = (0x04 + idx % 90).to_bytes(2, "big")
        self.knob = {(layer, way): (0xAA, 0xA9)[way] for layer in (0, 1) for way in (0, 1)}
        self.saved = 0

    def answer(self, data):
        out = bytearray(data)
        if data[0] == 8 and data[1] == 3 and data[2] in self.light:
            out[3:3 + len(self.light[data[2]])] = bytes(self.light[data[2]])
        elif data[0] == 7 and data[1] == 3 and data[2] in self.light:
            self.light[data[2]] = list(data[3:3 + len(self.light[data[2]])])
        elif data[0] == 9:
            self.saved += 1
        elif data[0] == 18:
            out[4:28] = self.keys[data[1]][data[2]:data[2] + 24]
        elif data[0] == 5:
            pos = (data[2] * 16 + data[3]) * 2
            self.keys[data[1]][pos:pos + 2] = data[4:6]
        elif data[0] == 0x14:
            out[4:6] = self.knob[data[1], data[3]].to_bytes(2, "big")
        elif data[0] == 0x15:
            self.knob[data[1], data[3]] = int.from_bytes(data[4:6], "big")
        return bytes(out)


class Stock:
    """A keyboard with the factory firmware."""

    def __init__(self):
        self.via, self.replies = Via(), []

    def write(self, data):
        self.replies.append(self.via.answer(bytes(data[1:])))
        return 33

    def read(self, *_):
        return self.replies.pop(0) if self.replies else b""


class Ours(Stock):
    """The same with our firmware: tagged packets run in the emulator."""

    plays = 0  # live mixes it has taken

    def __init__(self):
        super().__init__()
        self.board = Board()
        self.board.dispatch()

    def write(self, data):
        if bytes(data[6:10]) != protocol.TAG:
            return super().write(data)
        self.board.cpu.mem_write(0x80874, bytes([0, self.via.light[2][0], self.via.light[1][0]]))
        self.board.tick(16000000 // 50)
        self.board.dispatch()
        self.board.write(data)
        if self.board.pending:
            self.plays += data[10] == protocol.MIX_PLAY and self.board.pending[4] != 0xEE
            self.replies.append(self.board.pending)
        return 33


class Desk:
    """What is plugged in: {product id: keyboard}. A dead one is a receiver whose keyboard is away."""

    def __init__(self):
        self.ports, self.dead = {}, set()

    def enumerate(self, vendor):
        return [dict(product_id=pid, usage_page=0xFF60, usage=0x61, product_string=protocol.PORTS[pid][0],
                     path=pid) for pid in self.ports]

    def device(desk):
        class Handle:
            def open_path(self, pid):
                if pid not in desk.ports:
                    raise OSError("open failed")
                self.pid, self.board = pid, desk.ports[pid]

            def write(self, data):
                if desk.ports.get(self.pid) is not self.board:
                    raise OSError("unplugged")
                return 33 if self.pid in desk.dead else self.board.write(data)

            def read(self, *args):
                if desk.ports.get(self.pid) is not self.board:
                    raise OSError("unplugged")
                return b"" if self.pid in desk.dead else self.board.read(*args)

            def close(self):
                pass

        return Handle()


class Journey(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(studio, "PROFILE", folder / "profile.json"))
        self.enterContext(patch.object(studio, "STATE", folder / "studio.json"))
        self.enterContext(patch.object(studio.QSystemTrayIcon, "isSystemTrayAvailable", return_value=False))
        self.enterContext(patch.object(protocol, "TIMEOUTS", dict.fromkeys(protocol.TIMEOUTS, 0.02)))
        self.enterContext(patch.object(protocol, "LINK", protocol.Link()))
        self.desk = Desk()
        self.enterContext(patch.object(protocol.hid, "enumerate", self.desk.enumerate))
        self.enterContext(patch.object(protocol, "Device", self.desk.device))

    def window(self):
        self.w = w = studio.Studio()
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()

        def end():
            w.exiting = True
            self.until(lambda: not w.connection.running)
            w.close()

        self.addCleanup(end)
        return w

    def until(self, done, seconds=8):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            self.app.processEvents()
            if done():
                return
            time.sleep(0.005)
        self.fail("it never happened; the status says: " + self.w.status.text())

    def test_factory_firmware(self):
        board = self.desk.ports[protocol.USB] = Stock()
        w = self.window()
        w.probe()
        self.until(lambda: "Штатный режим" in w.status.text())
        self.assertEqual((w.active, w.online, w.last_port), (None, False, "USB"))
        self.assertEqual(w.effects.mode(), 10)
        # An effect, its brightness and colour.
        w.effects.select_mode(3)
        self.until(lambda: board.via.light[2] == [3] and board.via.saved)
        w.effects.hue.setValue(99)
        self.until(lambda: board.via.light[4][0] == 99)
        # The layout.
        w.switch(2)
        self.until(lambda: w.fn.codes)
        w.fn.pick(30)
        w.fn.assign(0x04)
        pos = native.MATRIX.index(30) * 2
        layer = w.fn.layer
        self.until(lambda: board.via.keys[layer][pos:pos + 2] == b"\0\x04" and not w.connection.running)
        self.until(lambda: "проверено" in w.status.text())
        w.fn.undo_layout()
        self.until(lambda: board.via.keys[layer][pos:pos + 2] != b"\0\x04")
        # Ours only: a clear word instead of silence.
        w.send()
        self.until(lambda: "нужна прошивка" in w.status.text())
        w.switch(0)
        w.effects.select_mode(("pc", 3))
        w.effects.send()
        self.until(lambda: "нужна прошивка" in w.status.text() and not w.effects.streaming)
        # The firmware is installed: everything else wakes up without a restart.
        self.desk.ports[protocol.USB] = Ours()
        w.probe(True)
        self.until(lambda: w.online)
        self.assertEqual(protocol.LINK.streamer.version, 9)
        self.assertFalse(protocol.LINK.stock)

    def test_the_effect_follows_the_keyboard(self):
        keyboard = self.desk.ports[protocol.USB] = Ours()
        w = self.window()
        w.probe()
        self.until(lambda: w.online)
        w.effects.select_mode(("pc", 3))
        w.effects.send()
        self.until(lambda: "Играет" in w.status.text())
        # From the cable to the receiver and back.
        for pid, label in ((protocol.DONGLE, "2,4 ГГц"), (protocol.USB, "USB"), (protocol.DONGLE, "2,4 ГГц")):
            self.desk.ports.clear()
            self.until(lambda: w.port.property("offline"))
            self.assertTrue(w.effects.streaming)
            self.desk.ports[pid] = keyboard
            self.until(lambda: w.last_port == label and w.online and "Играет" in w.status.text())
            self.assertTrue(w.effects.streaming)
        # Windows sleeps and wakes, the keyboard has lost its memory meanwhile.
        self.until(lambda: not w.connection.running)
        keyboard.board.cold()
        keyboard.plays = 0
        w.retry_timer.start(1)
        self.until(lambda: keyboard.plays > 0)
        self.assertTrue(w.effects.streaming)
        # The keyboard goes out of reach of its receiver.
        self.desk.dead.add(protocol.DONGLE)
        self.until(lambda: w.port.property("offline"))
        self.desk.dead.clear()
        self.until(lambda: w.online and "Играет" in w.status.text())

    def test_both_ports_at_once(self):
        """The receiver stays plugged in while the keyboard is on the cable."""
        self.desk.ports = {protocol.DONGLE: Ours(), protocol.USB: Ours()}
        self.desk.dead.add(protocol.DONGLE)
        w = self.window()
        w.probe()
        self.until(lambda: w.online)
        self.assertEqual(w.last_port, "USB")

    def test_window_fits(self):
        for area, dpi, factor in (((1920, 1040), 96, 1), ((1920, 1032), 144, 1), ((1366, 728), 96, 1),
                                  ((1920, 1020), 192, 0.8), ((1366, 718), 120, 0.91), ((800, 500), 192, 0.5)):
            self.assertEqual(studio.fit(area, dpi), factor, (area, dpi))
            if factor > 0.5:
                self.assertLessEqual(980 * dpi / 96 * factor, area[0])
                self.assertLessEqual(630 * dpi / 96 * factor, area[1])


if __name__ == "__main__":
    unittest.main()
