"""Macros in the real factory firmware, emulated: written, read back and played."""
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import macros
import native
import protocol
from firmware import update
from test_macros import down, key, pause, text, up

try:
    import verify
    from unicorn import UC_HOOK_CODE
    from unicorn.riscv_const import (UC_RISCV_REG_A0, UC_RISCV_REG_A1, UC_RISCV_REG_GP, UC_RISCV_REG_PC,
                                     UC_RISCV_REG_RA, UC_RISCV_REG_S0, UC_RISCV_REG_S1, UC_RISCV_REG_SP)
    from verify import BASE, PACKET, SETTINGS, STACK, Andes, Board
except update.Missing as error:
    raise unittest.SkipTest(str(error))

END = BASE + 0x40000 - 64
SECTOR = 0x89000
FLAGS, WAIT, WIRELESS = 0x80B09, 0x80988, 0x80953


class Keyboard(Board):
    """The stock VIA commands, the stock key handler and the stock player."""

    def __init__(self, image=verify.IMAGE):
        super().__init__()
        cpu = self.cpu
        cpu.mem_write(BASE, bytes(image))
        self.table = struct.unpack_from("<16I", image, 0x1A438)
        self.an = Andes(self, [(0xC900, 0xD330), (0x119E8, 0x12D00)])
        cpu.reg_write(UC_RISCV_REG_GP, self.an.gp)
        cpu.mem_write(0x80000, bytes(0x2460))
        cpu.mem_write(0x80B7D, b"\x08")
        self.keys, self.log, self.layers = [], [], [bytearray(192), bytearray(192)]
        self.answer = b""
        cpu.hook_add(UC_HOOK_CODE, lambda m, *_: m.emu_stop(), begin=END, end=END)
        for low, high in ((0xC900, 0xD330), (0x12620, 0x12D00)):
            at = low
            while at < high:
                half = struct.unpack_from("<H", image, at)[0]
                if half & 0x7F == 0x7F:
                    cpu.hook_add(UC_HOOK_CODE, self.dsp, begin=BASE + at, end=BASE + at)
                at += 4 if half & 3 == 3 else 2
        self.stub(0x8C20, lambda: self.keys.append((self.args()[0] & 255, self.args()[1] & 255, self.byte(0x80A2A) != 0)))
        for at in (0x19CC4, 0x19CF4, 0xF5AC, 0x10EF8, 0x11474):
            self.stub(at, lambda: None)
        self.stub(0x19F9A, lambda: self.cpu.mem_write(self.args()[0], bytes(self.args()[2])))

    def byte(self, at):
        return self.cpu.mem_read(at, 1)[0]

    def stub(self, at, action):
        def hook(cpu, *_):
            action()
            cpu.reg_write(UC_RISCV_REG_PC, cpu.reg_read(UC_RISCV_REG_RA))
        self.cpu.hook_add(UC_HOOK_CODE, hook, begin=BASE + at, end=BASE + at)

    def dsp(self, cpu, at, *_):
        word = struct.unpack("<I", cpu.mem_read(at, 4))[0]
        rd, one, two = word >> 7 & 31, self.an.get(word >> 15 & 31), self.an.get(word >> 20 & 31)
        if word >> 20 == 0xAD8:  # swap8
            self.an.put(rd, (one & 0xFF00FF) << 8 | one >> 8 & 0xFF00FF)
        else:  # maddr32
            assert word >> 25 == 0x62, hex(word)
            self.an.put(rd, self.an.get(rd) + one * two)
        cpu.reg_write(UC_RISCV_REG_PC, at + 4)

    def flash_write(self, cpu, *_):
        at, size, source = self.args()
        assert SECTOR <= at and at + size <= SECTOR + 4096, hex(at)
        self.log.append(("write", at))
        for i, value in enumerate(cpu.mem_read(source, size)):
            self.flash[at + i] &= value
        self.back()

    def flash_erase(self, cpu, *_):
        at = self.args()[0]
        assert at == SECTOR, hex(at)
        self.log.append(("erase", at))
        self.flash[at:at + 4096] = b"\xff" * 4096
        self.back()

    def call(self, at, a0=0):
        for reg, value in ((UC_RISCV_REG_A0, a0), (UC_RISCV_REG_SP, STACK), (UC_RISCV_REG_RA, END),
                           (UC_RISCV_REG_S0, SETTINGS), (UC_RISCV_REG_S1, PACKET)):
            self.cpu.reg_write(reg, value)
        self.cpu.emu_start(at, END, count=400000)

    # -- the USB side; the layout is a plain table
    def write(self, data):
        data = bytes(data[1:])
        if data[0] == 18:
            layer, at, size = data[1], data[2], data[3]
            self.answer = (data[:4] + self.layers[layer][at:at + size]).ljust(32, b"\0")
        elif data[0] == 5:
            at = 2 * (data[2] * 16 + data[3])
            self.layers[data[1]][at:at + 2] = data[4:6]
            self.answer = data
        else:
            self.cpu.mem_write(PACKET, data)
            self.call(self.table[data[0] + 0 - 8] if data[0] >= 8 else 0)
            self.answer = bytes(self.cpu.mem_read(PACKET, 32))
        return 33

    def read(self, size, timeout_ms=0):
        answer, self.answer = self.answer, b""
        return answer

    # -- the keys and the clock
    def key(self, code, pressed):
        cpu, gp = self.cpu, self.an.gp
        for base in (0x600, 0x500, 0x400, 0x300):
            cpu.mem_write(gp - base + 2 * 17, code.to_bytes(2, "big"))
        cpu.mem_write(gp + 0x1394 + 1, bytes([pressed << 1]))
        cpu.mem_write(gp + 0x177, b"\0")
        self.call(BASE + 0x119E8, 1)

    def run(self, ms=5000):
        """[(ms, modifiers, key, pressed)] until the macro ends."""
        out = []
        for now in range(ms):
            self.keys.clear()
            self.call(BASE + 0x12620)
            out += [(now, *k) for k in self.keys]
            left = struct.unpack("<H", self.cpu.mem_read(WAIT, 2))[0]
            if left:
                self.cpu.mem_write(WAIT, struct.pack("<H", left - 1))
            if not self.byte(FLAGS) & 12:
                break
        return out

    def play(self, n, ms=5000):
        self.key(macros.FIRST + n, 1)
        out = self.run(ms)
        self.key(macros.FIRST + n, 0)
        return out


def image(*parts):
    return (b"\0".join(parts) + b"\0").ljust(512, b"\0")


class Firmware(unittest.TestCase):
    def setUp(self):
        self.dev = Keyboard()

    def test_write_read(self):
        self.assertEqual(macros.split(native.read_macros(self.dev)), [b""] * 16)
        for n in range(20):
            data = image(b"%d" % n, b"\1\1\x04" * n)
            native.write_macros(self.dev, data)
            self.assertEqual(native.read_macros(self.dev), data)
        # One place of 512 bytes after the other: a sector lives eight times longer.
        self.assertEqual(self.dev.log.count(("erase", SECTOR)), 2)
        full = image(b"x" * macros.ROOM, *[b""] * 15)
        native.write_macros(self.dev, full)
        self.assertEqual(native.read_macros(self.dev), full)
        for bad in (full + b"\0", full[:-1] + b"x", b""):
            with self.assertRaises(ValueError):
                native.write_macros(self.dev, bad)

    def test_types_what_it_should(self):
        every = "".join(macros.SIGNS) + "azAZ 0189"
        steps = [[text(every)], [key(6, 5)], [down(0xE1), key(4), pause(100), key(5), up(0xE1)], [down(4)]]
        native.write_macros(self.dev, image(*map(macros.encode, steps), *[b""] * 12))
        signs = {v: k for k, v in macros.SIGNS.items()}
        for letter in "abcdefghijklmnopqrstuvwxyz":
            signs[ord(letter) - 93, 0], signs[ord(letter) - 93, 1] = letter, letter.upper()
        signs[0x2C, 0] = " "
        typed, shift = "", 0
        for _, mods, code, pressed in self.dev.play(0, 20000):
            shift = (shift | mods if pressed else shift & ~mods) & 0xFF
            if pressed and code:
                typed += signs[code, shift >> 1 & 1]
        self.assertEqual((typed, shift), (every, 0))
        self.assertEqual([k[1:] for k in self.dev.play(1)], [(1, 0, True), (4, 0, True), (0, 6, True), (0, 6, False), (4, 0, False), (1, 0, False)])
        played = self.dev.play(2)
        times = [k[0] for k in played]
        self.assertAlmostEqual(times[3] - times[2], 108, delta=12)  # the pause and a step
        self.assertEqual([k[1:] for k in self.dev.play(3)], [(0, 4, True), (0, 4, False)])

    def test_every_key(self):
        """All sixteen macro keys start their own macro, on the factory image as well."""
        for board in (self.dev, Keyboard(verify.STOCK.ljust(0x40000, b"\xff"))):
            native.write_macros(board, image(*(b"\1\1" + bytes([4 + n]) for n in range(16))))
            self.assertEqual([board.play(n)[0][2] for n in range(16)], [4 + n for n in range(16)])

    def test_cut_short(self):
        """A second macro stops the first. A key held over a pause is let go by the second."""
        store = macros.Store.__new__(macros.Store)
        store.items = []
        store.add("walk", steps=[down(0x1A), pause(500), up(0x1A)], code=macros.FIRST)
        store.add("hit", steps=[key(9)], code=macros.FIRST + 1)
        native.write_macros(self.dev, macros.join(store.parts({1: macros.FIRST, 2: macros.FIRST + 1})))
        self.dev.key(macros.FIRST, 1)
        self.assertEqual([k[1:] for k in self.dev.run(100)], [(0, 0x1A, True)])
        self.dev.key(macros.FIRST, 0)
        self.assertEqual([k[1:] for k in self.dev.play(1)], [(0, 0x1A, False), (0, 9, True), (0, 9, False)])

    def test_plan(self):
        """Through the program's own action: the memory and the keys in one go."""
        before = (native.mapping(self.dev, 1), native.mapping(self.dev, 0))
        raw, *layers = native.execute(self.dev, "macros", None, False)
        self.assertEqual(tuple(layers), before)
        plan = {"expected": raw, "image": image(b"abc"), "keys": [(1, 20, 0, macros.FIRST), (0, 5, 0, 0x68)]}
        got, fn, base = native.execute(self.dev, "macros_write", plan, False)
        self.assertEqual((got, fn[20], base[5]), (plan["image"], macros.FIRST, 0x68))
        self.assertEqual((sum(fn), sum(base)), (macros.FIRST, 0x68))
        writes = len(self.dev.log)
        with self.assertRaises(protocol.LinkError):  # somebody else wrote in the meantime
            native.execute(self.dev, "macros_write", {**plan, "keys": []}, False)
        plan["expected"] = got
        with self.assertRaises(protocol.LinkError):  # or changed one of the keys
            native.execute(self.dev, "macros_write", plan, False)
        with self.assertRaises(ValueError):  # Fn stays Fn
            native.execute(self.dev, "macros_write", {**plan, "keys": [(0, 76, 0, macros.FIRST)]}, False)
        self.assertEqual(len(self.dev.log), writes)
        # The same image again does not wear the memory.
        native.execute(self.dev, "macros_write", {**plan, "keys": [(0, 5, 0x68, 4)]}, False)
        self.assertEqual(len(self.dev.log), writes)

    def test_broken_write(self):
        """The link breaks after any of the blocks. The next write starts over and ends right."""
        for cut in range(1, 40):
            dev, count = Keyboard(), 0
            with tempfile.TemporaryDirectory() as folder:
                store = macros.Store(Path(folder) / "macros.json")
                a, b = store.add("a", steps=[text("first one")]), store.add("b", steps=[key(5)] * 40)

                def save(**what):
                    raw, fn, base = native.execute(dev, "macros", None, False)
                    self.assertFalse(store.adopt(raw), cut)
                    self.assertTrue(store.pending(raw), cut)
                    plan = store.plan({0: base, 1: fn}, raw, lambda *_: 0, **what)
                    native.execute(dev, "macros_write", plan, False)
                    store.done(plan)

                def broken(data, whole=dev.write):
                    nonlocal count
                    count += data[1] == 15
                    if count > cut:
                        raise protocol.LinkError("gone")
                    return whole(data)

                save(assign=(1, 1, 20))
                store.edit(a, [text("another one, much longer than it was before")])
                store.edit(b, [key(7)])
                with patch.object(dev, "write", broken):
                    try:
                        save()
                    except protocol.LinkError:
                        pass
                    else:
                        break
                kept = len(dev.log)
                save()
                self.assertGreater(len(dev.log), kept, cut)  # it is in the flash
                self.assertEqual([m["name"] for m in store.items], ["a", "b"], cut)
                raw = native.read_macros(dev)
                self.assertEqual((macros.split(raw)[:3], raw[-1]), ([macros.encode(a["steps"]), macros.encode(b["steps"]), b""], 0))
                self.assertFalse(store.pending(raw))
        self.assertGreater(cut, 4)

    def test_not_kept(self):
        """A keyboard that did not store the image must not pass for one that did."""
        with patch.object(self.dev, "flash_write", lambda *_: None), patch.object(native, "read_macros", return_value=bytes(512)):
            with self.assertRaises(protocol.LinkError):
                native.write_macros(self.dev, image(b"abc"))

    def test_link(self):
        """On the factory firmware too, and a broken write is not repeated blindly."""
        self.assertIn("macros", protocol.VIA_ACTIONS)
        self.assertIn("macros_write", protocol.VIA_ACTIONS)
        with patch.object(protocol.LINK, "run", side_effect=protocol.LinkError("x")) as run, patch.object(protocol.LINK, "close"):
            for action, times in (("macros", 2), ("macros_write", 1)):
                run.reset_mock()
                with self.assertRaises(protocol.LinkError):
                    protocol.connect(action, {})
                self.assertEqual(run.call_count, times)


if __name__ == "__main__":
    unittest.main()
