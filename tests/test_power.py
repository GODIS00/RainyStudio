"""Power cuts and damaged flash. The firmware runs in the emulator, no USB access.

A cut may come at any moment of a flash operation: the first bytes are in place, the
next one half programmed, an erase leaves something between the old and the blank."""
import random
import struct
import unittest
import zlib

import layers
import mix
import protocol
from firmware import update

try:
    import verify as emu
except (update.Missing, ImportError) as error:
    raise unittest.SkipTest(str(error))

SECOND = 16000000
CONFIG = emu.SECTOR + 5 * 4096
COLOURS = ("#c80000", "#00c800", "#0000c8")
BLOBS = [mix.pack([layers.layer("solid", 100, 0, stops=[colour])]) for colour in COLOURS]


class PowerCut(Exception):
    pass


class Board(emu.Board):
    """Counts the flash operations. Number cut_at ends half done."""
    cut_at = None
    torn_bits = True
    lose = 0  # writes that silently do nothing

    def __init__(self, flash=None):
        super().__init__()
        self.done = []
        self.chance = random.Random(1)
        self.cpu.mem_write(emu.SETTINGS, bytes([0, 10, 9]))
        if flash is not None:
            self.flash[:] = flash
        self.dispatch()
        self.done.clear()

    def cut(self, what):
        self.done.append(what)
        return self.cut_at == len(self.done) - 1

    def flash_write(self, cpu, *args):
        address, length, data = self.args()
        if self.lose:
            self.lose -= 1
            return self.back()
        if self.cut("write"):
            data = bytes(cpu.mem_read(data, length))
            whole = self.chance.randrange(length)
            for i in range(whole):
                self.flash[address + i] &= data[i]
            if self.torn_bits:
                self.flash[address + whole] &= data[whole] | self.chance.randrange(256)
            raise PowerCut
        return super().flash_write(cpu, *args)

    def flash_erase(self, cpu, *args):
        address = self.args()[0]
        if self.cut("erase"):
            if self.torn_bits:
                share = self.chance.random()
                for i in range(4096):
                    for bit in range(8):
                        self.flash[address + i] |= (self.chance.random() < share) << bit
            else:
                whole = self.chance.randrange(4096)
                self.flash[address:address + whole] = b"\xff" * whole
            raise PowerCut
        return super().flash_erase(cpu, *args)

    def reboot(self):
        return Board(self.flash)

    def store(self, slot, blob):
        for i in range(0, len(blob), 20):
            emu.ask(self, 32 + i // 20, blob[i:i + 20])
        tail = zlib.crc32(blob).to_bytes(4, "little") + len(blob).to_bytes(2, "little")
        return emu.ask(self, 60, tail + bytes([slot]))[4]

    def play(self, blob):
        for i in range(0, len(blob), 20):
            emu.ask(self, 32 + i // 20, blob[i:i + 20])
        tail = zlib.crc32(blob).to_bytes(4, "little") + len(blob).to_bytes(2, "little")
        return emu.ask(self, 62, tail + bytes([8, 100, 0, 1]))[4]

    def choose(self, slot):
        return emu.ask(self, 65, bytes([slot]))[4]

    def set_idle(self, minutes):
        return emu.ask(self, 67, bytes([minutes]))[4]

    def key(self, wish):
        self.cpu.mem_write(emu.STATE + 503, bytes([wish]))
        self.dispatch()

    def wait(self, seconds):
        for _ in range(seconds):
            self.tick(SECOND)
            self.dispatch()

    @property
    def slot(self):
        return emu.ask(self, 31)[27]

    @property
    def idle(self):
        return emu.ask(self, 31)[28]

    def holds(self, slot, blob):
        at = emu.SECTOR + slot * 4096 + 256
        return bool(emu.ask(self, 64, bytes([slot]))[13] & 1) and self.flash[at:at + len(blob)] == blob


def record(slot, idle):
    head = bytes([0xA5, slot, 10, idle])
    return head + struct.pack("<I", zlib.crc32(head) ^ 0x374D5952)


def keyboard(records=3):
    """Mixes in the slots 1 and 2, the second one is chosen."""
    board = Board()
    for slot in (0, 1):
        board.store(slot, BLOBS[slot])
        board.wait(7)
    board.flash[CONFIG:CONFIG + 4096] = b"".join(record(1, 5 + i % 2) for i in range(records)).ljust(4096, b"\xff")
    return board.reboot()


class PowerCuts(unittest.TestCase):
    ACTIONS = {
        "store over a mix": lambda board: board.store(1, BLOBS[2]),
        "store in a free slot": lambda board: board.store(3, BLOBS[2]),
        "choose": lambda board: board.choose(0),
        "idle light": lambda board: board.set_idle(9),
    }

    def check(self, name, records):
        action, flash = self.ACTIONS[name], bytes(keyboard(records).flash)
        whole = Board(flash)
        action(whole)
        for at, what in enumerate(whole.done):
            for torn_bits in (True, False):
                for seed in range(6):
                    with self.subTest(name, operation=f"{at} {what}", torn_bits=torn_bits, seed=seed):
                        board = Board(flash)
                        board.cut_at, board.torn_bits, board.chance = at, torn_bits, random.Random(seed)
                        with self.assertRaises(PowerCut):
                            action(board)
                        board = board.reboot()
                        self.assertEqual(board.set_idle(7), 0x10)
                        board = board.reboot()
                        self.assertEqual(board.idle, 7)
                        slot = 3 if "free" in name else 1
                        board.store(slot, BLOBS[0])
                        self.assertTrue(board.reboot().holds(slot, BLOBS[0]))

    def test_store_over_a_mix(self):
        self.check("store over a mix", 3)

    def test_store_in_a_free_slot(self):
        self.check("store in a free slot", 3)

    def test_settings(self):
        self.check("choose", 3)
        self.check("idle light", 3)

    def test_full_journal(self):
        for name in self.ACTIONS:
            self.check(name, 512)

    def test_very_first_record(self):
        for torn_bits in (True, False):
            for seed in range(12):
                with self.subTest(torn_bits=torn_bits, seed=seed):
                    board = Board()
                    board.cut_at, board.torn_bits, board.chance = 0, torn_bits, random.Random(seed)
                    with self.assertRaises(PowerCut):
                        board.set_idle(9)
                    board = board.reboot()
                    self.assertEqual(board.set_idle(7), 0x10)
                    self.assertEqual(board.reboot().idle, 7)

    def test_choice_survives_a_store_elsewhere(self):
        """Nothing but the slot being written may suffer."""
        flash = bytes(keyboard().flash)
        whole = Board(flash)
        whole.store(3, BLOBS[2])
        for at in range(len(whole.done) - 1):
            board = Board(flash)
            board.cut_at = at
            with self.assertRaises(PowerCut):
                board.store(3, BLOBS[2])
            self.assertEqual(board.reboot().slot, 1)

    def test_wear(self):
        """The claims for the slots are written once, not with every mix."""
        board = keyboard()
        board.store(1, BLOBS[0])
        board.done.clear()
        board.store(1, BLOBS[2])
        self.assertEqual(board.done, ["erase", "write", "write"])


class Damage(unittest.TestCase):
    def damaged(self, slot=0):
        board = keyboard()
        board.flash[emu.SECTOR + slot * 4096 + 256 + 10] ^= 0x40
        return board.reboot()

    def test_key_of_a_damaged_mix_changes_nothing(self):
        board = self.damaged()
        board.key(1)
        board.wait(5)
        self.assertEqual(board.slot, 1)
        board = board.reboot()
        self.assertEqual(board.slot, 1)
        self.assertEqual(emu.frame_of(board), emu.scale(bytes.fromhex(COLOURS[1][1:]) * 81, 9))

    def test_packet_for_a_damaged_mix_changes_nothing(self):
        board = self.damaged()
        self.assertEqual(board.choose(0), 0xEE)
        self.assertEqual(board.slot, 1)
        self.assertEqual(board.reboot().slot, 1)

    def test_damaged_mix_is_refused_under_a_live_one(self):
        board = self.damaged()
        self.assertEqual(board.play(BLOBS[2]), 0x11)
        self.assertEqual(board.choose(0), 0xEE)
        self.assertEqual(board.reboot().slot, 1)

    def test_next_key_skips_a_damaged_mix(self):
        board = keyboard()
        board.store(2, BLOBS[2])
        board.wait(7)
        board.choose(1)
        board.flash[emu.SECTOR + 2 * 4096 + 256 + 10] ^= 0x40
        board = board.reboot()
        board.key(6)
        self.assertEqual(board.slot, 0)

    def test_choice_by_key_is_written_again_after_a_failure(self):
        board = keyboard()
        board.lose = 1
        board.key(1)
        board.wait(12)
        self.assertEqual(board.lose, 0)
        self.assertEqual(board.reboot().slot, 0)

    def test_a_dead_flash_is_not_worn_out(self):
        board = keyboard()
        board.lose = 1000
        board.key(1)
        board.wait(120)
        self.assertGreaterEqual(board.lose, 990)


class Turns(unittest.TestCase):
    def longest(self, board):
        """Timer ticks of the longest turn, with a clock that runs with the code."""
        steps = [0]

        def count(cpu, *_):
            steps[0] += 1
            if steps[0] % 16 == 0:
                board.tick(11)

        hook = board.cpu.hook_add(emu.UC_HOOK_CODE, count, begin=emu.BASE + 0x1CCF0, end=emu.BASE + len(emu.IMAGE))
        longest = 0
        for _ in range(400):
            steps[0] = 0
            board.dispatch()
            longest = max(longest, steps[0])
            board.tick(2600)
        board.cpu.hook_del(hook)
        return longest

    def test_the_stored_mix_does_not_keep_the_turns_of_a_live_one(self):
        board = keyboard()
        board.store(1, mix.pack([layers.layer(name, 60, 2) for name in ("plasma", "aurora", "helix")]))
        board.wait(7)
        before = self.longest(board)
        blob = BLOBS[2]
        for i in range(0, len(blob), 20):
            emu.ask(board, 32 + i // 20, blob[i:i + 20])
        tail = zlib.crc32(blob).to_bytes(4, "little") + len(blob).to_bytes(2, "little")
        self.assertEqual(emu.ask(board, 62, tail + bytes([1, 100, 200, 1]))[4], 0x11)
        board.wait(4)
        self.assertFalse(protocol.mix_status(board)["live"])
        self.assertLess(self.longest(board), before * 1.5)


class Build(unittest.TestCase):
    def test_tells_its_revision(self):
        """V9 and V9.1 answer 0 here, so the app can offer the update."""
        reply = emu.ask(Board(), 31)
        self.assertEqual((reply[20], reply[30]), (10, 0))


if __name__ == "__main__":
    unittest.main()
