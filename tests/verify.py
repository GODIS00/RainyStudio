"""Run the linked extension with Unicorn RV32. No device I/O."""
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from unicorn import Uc, UC_ARCH_RISCV, UC_MODE_RISCV32, UC_HOOK_CODE
from unicorn.riscv_const import (UC_RISCV_REG_PC, UC_RISCV_REG_A0, UC_RISCV_REG_A1, UC_RISCV_REG_A2,
                                 UC_RISCV_REG_S0, UC_RISCV_REG_S1, UC_RISCV_REG_MSTATUS)

from firmware import update
from firmware.build import BASE, build, crc
from unicorn.riscv_const import UC_RISCV_REG_A5, UC_RISCV_REG_RA, UC_RISCV_REG_SP
from protocol import request, transaction, transfer

STOCK = update.image('stock')
IMAGE = update.image('v10') if (update.HERE / update.PATCH).exists() else build(STOCK)
STATE = 0x82468
EXTRA = 768
LED = 0x81bdc
PACKET = 0x80b80
SETTINGS = 0x80874
SITES = (BASE + 0xca28, BASE + 0xcc98, BASE + 0x140e4, BASE + 0xa020, BASE + 0xa04c)
STACK = 0x9f000
GUARD = 0x88000        # RAM_END in build.py: mix.c must stay below
TIMER = 0x80140200
PRESSED = 0x81bac
SECTOR = 0x90000
FRAME = 533334         # 1/30 s in timer ticks


class Board:
    def __init__(self):
        self.cpu = cpu = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        cpu.mem_map(BASE, 0x40000)
        cpu.mem_map(0x80140000, 4096)
        cpu.mem_map(0x80000, 0x20000)
        cpu.mem_write(BASE, IMAGE)
        cpu.mem_write(STATE - 4, b'!' * (0x9e000 - STATE))   # RAM starts as garbage
        cpu.reg_write(UC_RISCV_REG_MSTATUS, 0x6000)
        self.flash = bytearray(b'\xff' * 0x100000)
        self.erased = 0
        for site, call in ((0xc360, self.flash_read), (0xc3dc, self.flash_write), (0x8944, self.flash_erase)):
            cpu.hook_add(UC_HOOK_CODE, call, begin=BASE + site, end=BASE + site)
        # Simulate the modified zero-fill limit with a guard above the new BSS.
        end = 0x8213e + (struct.unpack_from('<I', IMAGE, 0x142)[0] >> 20)
        assert end == STATE + EXTRA
        cpu.mem_write(STATE, bytes(EXTRA))
        cpu.reg_write(UC_RISCV_REG_S1, PACKET)
        cpu.reg_write(UC_RISCV_REG_S0, SETTINGS)
        cpu.reg_write(UC_RISCV_REG_SP, STACK)
        for site in SITES:
            cpu.hook_add(UC_HOOK_CODE, lambda machine, *_: machine.emu_stop(), begin=site, end=site)
        # Model the two Andes ADDIGP pointer loads using their stock encodings.
        for offset in range(len(STOCK)-4,0x20000,4):
            if IMAGE[offset:offset+4] in (STOCK[0x1009c:0x100a0],STOCK[0x9c04:0x9c08],STOCK[0xcc98:0xcc9c]):
                cpu.hook_add(UC_HOOK_CODE,self.load_pointer,begin=BASE+offset,end=BASE+offset)
        self.drop = set()
        self.pending = b''

    def load_pointer(self, cpu, address, *_):
        if cpu.mem_read(address,4) == STOCK[0x1009c:0x100a0]:
            cpu.reg_write(UC_RISCV_REG_A5, 0x8090c)
        elif cpu.mem_read(address,4) == STOCK[0xcc98:0xcc9c]:
            cpu.reg_write(UC_RISCV_REG_A5,SETTINGS)
        else:
            cpu.reg_write(UC_RISCV_REG_A0, LED)
        cpu.reg_write(UC_RISCV_REG_PC, address+4)

    def args(self):
        return [self.cpu.reg_read(r) for r in (UC_RISCV_REG_A0, UC_RISCV_REG_A1, UC_RISCV_REG_A2)]

    def back(self):
        # The driver may clobber every caller-saved register.
        for reg in (UC_RISCV_REG_A0, UC_RISCV_REG_A1, UC_RISCV_REG_A2, UC_RISCV_REG_A5):
            self.cpu.reg_write(reg, 0xdeadbeef)
        self.cpu.reg_write(UC_RISCV_REG_PC, self.cpu.reg_read(UC_RISCV_REG_RA))

    def flash_read(self, cpu, *_):
        address, length, data = self.args()
        cpu.mem_write(data, bytes(self.flash[address:address+length]))
        self.back()

    def flash_write(self, cpu, *_):
        address, length, data = self.args()
        assert SECTOR <= address and address + length <= SECTOR + 6 * 4096
        assert address // 4096 == (address + length - 1) // 4096
        assert 0x80000 <= data < 0xa0000, 'the flash is busy, data must be in RAM'
        for i, x in enumerate(cpu.mem_read(data, length)):
            # A page program wraps inside its 256 bytes, as the chip does.
            assert address % 256 + length <= 256
            self.flash[address+i] &= x
        self.back()

    def flash_erase(self, cpu, *_):
        address = self.args()[0]
        assert address in range(SECTOR, SECTOR + 6 * 4096, 4096)
        self.flash[address:address+4096] = b'\xff' * 4096
        self.erased += 1
        self.back()

    def cold(self):
        """Power cycle: RAM is garbage, the startup code clears its part."""
        self.cpu.mem_write(STATE, b'\x5a' * (GUARD - STATE))
        self.cpu.mem_write(STATE, bytes(EXTRA))

    def tick(self, ticks=FRAME):
        now = struct.unpack('<I', self.cpu.mem_read(TIMER, 4))[0]
        self.cpu.mem_write(TIMER, struct.pack('<I', now + ticks & 0xffffffff))

    def run(self, start):
        self.cpu.emu_start(start, BASE + 0x40000 - 4, count=20000000)
        assert self.cpu.mem_read(STATE-4, 4) == self.cpu.mem_read(GUARD, 4) == b'!!!!'
        return self.cpu.reg_read(UC_RISCV_REG_PC)

    def write(self, data):
        assert len(data) == 33 and data[0] == 0
        self.cpu.mem_write(PACKET, data[1:])
        target = struct.unpack_from('<I', IMAGE, 0x1a438)[0]
        result = self.run(target)
        assert result in SITES[:2]
        self.pending = bytes(self.cpu.mem_read(PACKET, 32))
        if data[10] in self.drop:
            self.drop.remove(data[10])
            self.pending = b''
        return 33

    def read(self, *_):
        return self.pending

    def render(self, brightness=9, mode=10, keep=False):
        """One LED frame: the effect dispatcher draws, then the hook before
        the LED encoder runs. That hook must leave the LED buffer alone, so
        indicators drawn instead of the effect stay visible."""
        frame = self.dispatch(brightness, mode)
        before = bytes(self.cpu.mem_read(LED-1, 245))
        assert self.run(BASE+0xbb20) == BASE+0x140e4
        assert self.cpu.reg_read(UC_RISCV_REG_RA) == BASE+0xbb24
        assert bytes(self.cpu.mem_read(LED-1, 245)) == before
        return frame

    def dispatch(self, brightness=9, mode=10):
        """Enter the patched effect dispatcher. Returns the LED frame when the
        stock effect is skipped, or None when it runs normally."""
        self.cpu.mem_write(SETTINGS, bytes([0,mode,brightness]))
        self.cpu.mem_write(LED-1, bytes([255])*245)
        self.cpu.reg_write(UC_RISCV_REG_S0, SETTINGS)
        self.cpu.reg_write(UC_RISCV_REG_SP, STACK)
        stop = self.run(BASE+0xa048)
        self.cpu.reg_write(UC_RISCV_REG_S0, SETTINGS)
        if stop == BASE+0xa04c:
            assert self.cpu.reg_read(UC_RISCV_REG_A5) == mode
            assert self.cpu.mem_read(LED,243) == b'\xff'*243
            return None
        assert stop == BASE+0xa020, hex(stop)
        assert self.cpu.reg_read(UC_RISCV_REG_SP) == STACK
        return bytes(self.cpu.mem_read(LED,243))


def scale(frame, level):
    return bytes(x*level*57 >> 9 for x in frame)


class Ears:
    """Stands in for the PC's sound and load on both sides."""

    def __init__(self):
        self.hear(bytes(20))

    def hear(self, levels):
        self.levels = levels
        values = [x / 255 for x in levels]
        self.bands, self.bass, self.level, self.cpu, self.ram = values[:16], *values[16:]

    def read(self):
        return self.bands


class Meter:
    """fx.Stats with the numbers of Ears."""

    def __init__(self, ears):
        self.ears = ears
        self.shown = 0.0

    def read(self):
        self.shown += (self.ears.cpu - self.shown) * 0.15
        return self.shown, self.ears.ram


class Player:
    """Uploads a mix and compares the keyboard's frames with fx.py.
    live: it is steered by the program and stays out of the flash."""

    def __init__(self, items, board=None, drawing=None, mode=10, live=False):
        import layers
        import mix
        import protocol
        self.board = board or Board()
        self.stack = layers.Stack(items)
        self.drawing = drawing
        self.board.cpu.mem_write(SETTINGS, bytes([0, mode, 9]))
        self.blob = mix.pack(items, drawing, fed=live)
        self.ears = Ears()
        self.meter = Meter(self.ears)
        self.stage = protocol.Stage() if live else None
        if live:
            self.stage.play(self.board, self.blob, self.ears.levels)
        else:
            protocol.upload(self.board, self.blob)
        self.step()     # the first call starts the effects and draws at once

    def press(self, keys):
        rows = bytearray(16)
        for key in keys:
            index = STOCK.index(bytes(range(15)) + b'\xff', 0x1aa00)
            place = STOCK.index(bytes([key]), index, index + 96) - index
            rows[place % 16] |= 1 << place // 16
        self.board.cpu.mem_write(PRESSED, bytes(rows))

    def step(self, keys=(), mode=10):
        """One frame of both. The timer stands still inside a call, so a
        single dispatcher call computes the whole frame."""
        import fx
        if keys:
            self.press(keys)
            self.board.dispatch(mode=mode)
        self.press(())
        self.board.tick()
        self.board.dispatch(mode=mode)
        c = fx.Ctx()
        c.t, c.dt, c.presses, c.audio, c.stats = 0, FRAME / 16e6, list(keys), self.ears, self.meter
        c.drawing = [fx.rgb(x) for x in self.drawing or ['#ffffff'] * 81]
        want = bytes(int(v) for colour in self.stack.render(c) for v in colour)
        return bytes(self.board.cpu.mem_read(STATE + 8, 243)), want


def verify_mix():
    import random
    import layers
    import mix
    import protocol
    # Effects without chance: every frame must match the program's.
    exact = {'solid': [{}], 'gradient': [dict(pattern=n, angle=37, size=5, reverse=n % 2) for n in range(6)],
             'helix': [{}, dict(reverse=True, size=9)], 'shallows': [{}],
             'rainbow': [dict(style=n, angle=250, sat=70, reverse=n % 2) for n in range(4)],
             'breath': [dict(shape=n) for n in range(3)], 'aurora': [{}, dict(size=9, bg=20)],
             'plasma': [{}, dict(size=9)], 'spiral': [{}, dict(arms=6, twist=9, reverse=True)],
             'radar': [dict(targets=False)], 'scanner': [{}, dict(dir=1)], 'heart': [{}, dict(wave=False)],
             'strobe': [{}, dict(cycle=True, hz=9)], 'police': [dict(style=n) for n in range(3)],
             'bounce': [{}, dict(count=8)],
             'split_beam': [{}], 'splash': [dict(mode=n) for n in (0, 2, 3)], 'trail': [dict(mode=n) for n in (0, 2, 3)],
             'cross': [dict(mode=n) for n in (0, 2, 3)], 'heatmap': [{}, dict(cold=False, memory=1)],
             'typing': [{}, dict(flash=False, sat=60)],
             'equalizer': [dict(style=n, bg=10 * n, peaks=n != 2) for n in range(3)] + [dict(style=2, bg=20)],
             'bass': [{}, dict(wave=False, bg=0), dict(gain=9)], 'loudness': [{}, dict(speed=9, gain=8)],
             'load': [{}, dict(style=1, bg=20)],
             'garland': [dict(pattern=n, gap=1 + n % 3, bg=8 * n) for n in range(4)],
             'stained_glass': [{}, dict(count=12, edge=0, speed=9)],
             'pendulums': [{}, dict(size=9, trail=1, spread=10, speed=9)],
             'fireflies': [{}, dict(count=16, size=9, bg=20, speed=10)],
             'muncher': [{}, dict(ghosts=4, dots=30, speed=10)],
             'gravity': [{}, dict(count=20, hold=1, size=9, bg=20, speed=9)],
             'lightshow': [{}, dict(gain=9, size=9, fade=9, bg=20)],
             'kaleidoscope': [{}, dict(rays=7, size=1, spin=False, speed=9)]}
    drawing = ['#%02x%02x%02x' % (i * 3, 255 - i, i * 7 % 256) for i in range(81)]
    colours = ['#ff2040', '#20ff90', '#4060ff', '#ffe010']
    chance = random.Random(7)
    worst = {}
    for name, variants in exact.items():
        for params in variants:
            effect = mix.catalog(name)
            extra = {'stops': colours} if effect.palette else {}
            player = Player([layers.layer(name, 100, 0, **params, **extra)], drawing=drawing, live=name in mix.FED)
            hard, steps = 0, 420 if name == 'muncher' else 120  # there and back again
            for n in range(steps):
                if name in mix.FED:
                    beat = 255 if n % 13 < 2 else 60
                    player.ears.hear(bytes([chance.randrange(256) for _ in range(16)]
                                           + [beat, chance.randrange(beat + 1), 30 + 220 * (n > 40), 140]))
                    player.stage.play(player.board, player.blob, player.ears.levels)
                keys = {chance.randrange(81) for _ in range(2)} if n % 9 == 0 else ()
                got, want = player.step(sorted(keys, key=order))
                off = [abs(a - b) for a, b in zip(got, want)]
                # A step edge may fall on the other side for a few keys.
                hard += sum(x > 6 for x in off)
            worst[name] = max(worst.get(name, 0), hard / (steps * 243))
    print('share of channels off by more than 6:', {k: round(v, 5) for k, v in worst.items()})
    assert max(worst.values()) < 0.01, worst
    # Effects with chance: same overall brightness, moving, nothing stuck.
    for name in mix.EFFECTS:
        if name in exact:
            continue
        random.seed(3)
        board = Board()
        board.tick(123456789)   # seeds the keyboard's chance
        player = Player([layers.layer(name, 100, 0, speed=8, stops=colours, bg=0)], board)
        got, want, frames = 0, 0, set()
        for n in range(1500):
            a, b = player.step()
            got += sum(a)
            want += sum(b)
            frames.add(a)
        ratio = got / max(1, want)
        print(f'{name}: brightness ratio {ratio:.2f}, {len(frames)} different frames')
        # Rare events, so even the program differs this much from run to run.
        assert 0.6 < ratio < 1.6 and len(frames) > 60, name
    # Blend modes, opacity, key masks, order.
    for blend in range(5):
        items = [layers.layer('rainbow', 60, blend, range(0, 81, 2), style=0, speed=9),
                 layers.layer('gradient', 80, 1, range(10, 70), stops=colours),
                 layers.layer('solid', 90, 0, stops=['#406080'])]
        player = Player(items)
        for _ in range(20):
            a, b = player.step()
            assert max(abs(x - y) for x, y in zip(a, b)) <= 5, blend
    # Six layers.
    player = Player([layers.layer(n, 50, 2) for n in ('trail', 'plasma', 'aurora', 'helix', 'shallows', 'solid')])
    for n in range(20):
        a, b = player.step([5] if n == 3 else ())
        assert max(abs(x - y) for x, y in zip(a, b)) <= 6

    # A running clock: the work is cut into turns, whole frames still come out.
    for names, least in (('solid', 28), ('solid solid', 28), ('bass fire aurora', 25), ('solid ' * 6, 25),
                         ('hyperjump ink', 25), ('stained_glass gravity', 25), ('fireflies lightshow', 25),
                         ('city muncher snowfall', 25), ('black_hole kaleidoscope pendulums garland', 25),
                         ('fire splash fireworks life snake aurora', 12)):
        fps, turns, longest = speed([layers.layer(n, 60, 2) for n in names.split()])
        print(f'{names}: {fps:.0f} frames a second, {turns:.0f} turns, longest {longest:.0f} us')
        assert fps >= least and longest < 2000

    verify_live(colours)

    # Life of a stored mix.
    items = [layers.layer('solid', 100, 0, stops=['#102030'])]
    player = Player(items)
    board = player.board
    state = protocol.mix_status(board)
    assert state['shown'] and state['enabled'] and state['saved'] and not state['error'] and not state['proved']
    assert state['crc'] == mix.crc(player.blob) and board.erased == 1
    colour = scale(bytes([0x10, 0x20, 0x30]) * 81, 9)
    board.tick(); assert board.dispatch() == colour and board.render() == colour
    # The same upload again does not wear the flash.
    protocol.upload(board, player.blob)
    assert board.erased == 1
    # Another stock effect hides it, the one it was saved with brings it back.
    assert board.dispatch(mode=5) is None and board.dispatch(0) is None
    board.dispatch(); board.tick(); assert board.dispatch() == colour
    # Not proved yet: a power cycle keeps it off.
    board.cold(); board.dispatch(); board.tick(); assert board.dispatch() is None
    assert protocol.mix_status(board)['error'] == 3
    protocol.upload(board, player.blob)
    for _ in range(200):
        board.tick(); board.dispatch()
    assert protocol.mix_status(board)['proved']
    for _ in range(3):
        board.cold(); board.dispatch(); board.tick(); assert board.dispatch() == colour
    # Woken from sleep with RAM intact or lost, before the dispatcher ran.
    board.cpu.mem_write(STATE, b'\xa5' * (GUARD - STATE))
    assert board.run(BASE+0xbb20) == BASE+0x140e4
    board.dispatch(); board.tick(); assert board.dispatch() == colour
    # Frames of the program win; without them for the promised time the mix returns.
    frame = bytes(range(243))
    packets = list(transaction(frame, b'QQ'))
    for packet in packets[:-1] + [packets[-1][:18] + bytes([5]) + packets[-1][19:]]:
        board.write(b'\0' + packet)
        assert board.read()[4] in (0x10, 0x11)
    board.tick(); assert board.dispatch() == scale(frame, 9)
    board.tick(4 * 16000000); assert board.dispatch() == scale(frame, 9)
    board.tick(2 * 16000000); settle(board); assert board.dispatch() == colour
    # A plain drawing stays for good, "stock effects" brings the mix back.
    transfer(board, frame)
    board.tick(200 * 16000000); assert board.dispatch() == scale(frame, 9)
    transfer(board, None)
    settle(board); assert board.dispatch() == colour
    # Switched off for good.
    protocol.mix_off(board)
    assert board.dispatch() is None
    board.cold(); assert board.dispatch() is None and not protocol.mix_status(board)['enabled']
    # Bad data is refused and changes nothing.
    before = bytes(board.flash)
    for bad in (player.blob[:-1], b'\2' + player.blob[1:], player.blob[:1] + b'\7' + player.blob[2:],
                player.blob[:4] + b'\x63' + player.blob[5:]):
        try:
            protocol.upload(board, bad)
        except protocol.LinkError:
            pass
        else:
            raise AssertionError('bad mix accepted')
    assert bytes(board.flash) == before
    # A sector with somebody else's data is never erased.
    board = Board()
    board.flash[SECTOR:SECTOR+4] = b'DATA'
    Player(items, board)
    state = protocol.mix_status(board)
    assert state['enabled'] and not state['saved'] and state['error'] == 2
    assert board.flash[SECTOR:SECTOR+4] == b'DATA' and board.erased == 0
    # Empty header but a non-empty tail is not a free sector.
    board = Board()
    board.flash[SECTOR + 4095] = 42
    Player(items, board)
    assert board.flash[SECTOR + 4095] == 42 and not board.erased
    assert not protocol.mix_status(board)['saved']
    # Upper part of the image damaged: behaves as version 6.
    board = Board()
    board.cpu.mem_write(BASE + 0x21000, b'\0\0\0\0\1')
    assert protocol.version(board) == 6
    transfer(board, frame)
    assert board.dispatch() == scale(frame, 9)
    transfer(board, None)
    assert board.dispatch() is None
    board.write(b'\0' + request(31, b'AA'))
    assert board.read()[4] == 0xee
    print('PASS: mix effects, blending, storage, trial start, handover, damage fallback')


def speed(items, seconds=0.6):
    """Frames a second as on the keyboard. What counts there is the flash: the
    code runs from it through a cache that the rest of the main loop empties
    between two turns. The two numbers were fitted to frame rates measured on
    the first build of V8 (60 us turns: 15 for two plain layers, 8 for three heavy)."""
    MISS, LOOP = 30, 2600       # timer ticks per cache line, per rest of the loop
    player = Player(items, live=True)
    board = player.board
    lines, spent = set(), [0, 0]

    def count(cpu, address, *_):
        spent[0] += 1
        ticks = MISS if address >> 5 not in lines else 0
        lines.add(address >> 5)
        if spent[0] % 16 == 0:      # 24 million instructions a second
            ticks += 11
        if ticks:
            spent[1] += ticks
            board.tick(ticks)

    board.cpu.hook_add(UC_HOOK_CODE, count, begin=BASE + 0x1ccf0, end=BASE + len(IMAGE))
    total = turns = longest = frames = 0
    board.cpu.mem_write(STATE + 496, b'\1\0')
    while total < seconds * 16e6:
        player.press([turns // 200 % 81] if turns % 200 < 100 else ())
        lines.clear()
        before = spent[1]
        board.dispatch()
        longest = max(longest, spent[1] - before)
        board.tick(LOOP)
        total += spent[1] - before + LOOP
        turns += 1
        if turns % 400 == 0:
            player.stage.at = 0
            player.stage.play(board, player.blob)
        # A new frame resets the glide position.
        if board.cpu.mem_read(STATE + 496, 2) == b'\0\0':
            frames += 1
            board.cpu.mem_write(STATE + 496, b'\1\0')
    return frames / (total / 16e6), turns / (total / 16e6), longest / 16


def verify_live(colours):
    """A mix steered by the program: only in RAM, gone with the program."""
    import layers
    import mix
    import protocol
    second = 16000000
    # Settings change while it plays: a packet or two, and no jump.
    items = [layers.layer('helix', 80, 0, stops=colours), layers.layer('snake', 1, 3, stops=colours),
             layers.layer('aurora', 60, 0, stops=colours)]
    player = Player(items, live=True)
    board = player.board
    sent = []
    write = board.write
    board.write = lambda data: sent.append(data[10]) or write(data)
    for change in (dict(speed=9), dict(size=8), dict(reverse=True)):
        items[0]['params'].update(change)
        blob = mix.pack(items, fed=True)
        sent.clear()
        player.stage.play(board, blob)
        assert sent[-1] == protocol.MIX_PLAY and len(sent) <= 3, sent
        for n in range(15):
            a, b = player.step()
            assert max(abs(x - y) for x, y in zip(a, b)) <= 8, (change, n)
    sent.clear()
    player.stage.play(board, blob)
    assert not sent                 # nothing to say yet
    player.stage.at -= player.stage.TOUCH
    player.stage.play(board, blob)
    assert sent == [protocol.MIX_PLAY]
    board.write = write
    assert board.erased == 0 and bytes(board.flash) == b'\xff' * len(board.flash)
    # Without the program it ends after the promised time, not earlier.
    board.tick((protocol.Stage.HOLD - 1) * second); assert board.dispatch() is not None
    board.tick(2 * second); assert board.dispatch() is None
    assert not protocol.mix_status(board)['enabled']
    # The same mix comes back with one packet, at any stock effect but "off".
    player.stage.play(board, blob, dim=50)
    assert board.dispatch(mode=3) is not None and board.dispatch(mode=0) is None

    red, blue = (scale(bytes(c) * 81, 9) for c in ((200, 0, 0), (0, 0, 200)))
    plain = lambda c: [layers.layer('solid', 100, 0, stops=[c])]
    # A stored mix waits below, even one that has not proved itself yet.
    player = Player(plain('#c80000'))
    board = player.board
    kept = bytes(board.flash)
    assert board.dispatch() == red
    stage = protocol.Stage()
    stage.play(board, mix.pack(plain('#0000c8')))
    assert board.dispatch() == red              # no gap: the old picture stays
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == blue
    state = protocol.mix_status(board)
    assert state['live'] and state['enabled'] and state['saved']
    assert protocol.exchange(board, request(0, b'HI')) is True      # counts as a custom picture
    # Brightness of the battery saver.
    stage.play(board, mix.pack(plain('#0000c8')), dim=50)
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == scale(bytes((0, 0, 100)) * 81, 9)
    # A frame of the program covers it, then the effect starts again by itself.
    frame = bytes(range(243))
    transfer(board, frame); assert board.dispatch() == scale(frame, 9)
    stage.play(board, mix.pack(plain('#0000c8')), bytes(20))
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == blue
    # Stopped: the stored one returns, and nothing was written.
    transfer(board, None)
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == red
    assert protocol.exchange(board, request(0, b'HI')) is False
    assert bytes(board.flash) == kept and protocol.mix_status(board)['enabled']
    # Storing while a live one plays, and switching the stored one off below it.
    stage.play(board, mix.pack(plain('#0000c8')))
    protocol.upload(board, player.blob)
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == red
    stage = protocol.Stage()
    stage.play(board, mix.pack(plain('#0000c8')))
    protocol.mix_off(board)
    board.tick(); board.dispatch(); settle(board); assert board.dispatch() == blue
    transfer(board, None); assert board.dispatch() is None
    # Asleep, everything forgotten: the next word sends it again.
    stage.play(board, mix.pack(plain('#0000c8')))
    board.cold()
    stage.play(board, mix.pack(plain('#0000c8')), bytes(20))
    board.dispatch(); board.tick(); assert board.dispatch() == blue
    # No sound for half a second is silence, not a frozen picture.
    player = Player([layers.layer('equalizer', 100, 0, peaks=False)], live=True)
    player.stage.play(player.board, player.blob, b'\xff' * 20)
    player.board.tick(); player.board.dispatch()
    assert any(player.board.cpu.mem_read(STATE + 8, 243))
    for _ in range(60):
        player.board.tick(); player.board.dispatch()
    settle(player.board); assert not any(player.board.dispatch())
    # Unknown effects and levels for nobody are refused.
    board = Board()
    for packet in (request(63, b'AA', bytes(20)), request(62, b'AA', bytes(20))):
        board.write(b'\0' + packet)
        assert board.read()[4] == 0xee
    print('PASS: live mix, changes without a jump, levels, hold, handover to the stored mix, no flash wear')


def ask(board, op, body=b''):
    board.write(b'\0' + request(op, b'Q9', body))
    return board.read()


def plain(colour):
    import layers
    return [layers.layer('solid', 100, 0, stops=[colour])]


def frame_of(board, rounds=2):
    """What the LEDs show once glides have ended."""
    for _ in range(rounds):
        board.tick(); board.dispatch(); settle(board)
    return board.dispatch()


def verify_slots():
    import mix
    import protocol
    second = 16000000
    colours = ['#c80000', '#00c800', '#0000c8', '#c8c800', '#00c8c8']
    look = [scale(bytes.fromhex(c[1:]) * 81, 9) for c in colours]
    blobs = [mix.pack(plain(c)) for c in colours]

    def store(board, n, blob=None):
        blob = blob or blobs[n % 5]
        for i in range(0, len(blob), 20):
            assert ask(board, 32 + i // 20, blob[i:i+20])[4] in (0x10, 0x11)
        return ask(board, 60, zlib.crc32(blob).to_bytes(4, 'little') + len(blob).to_bytes(2, 'little') + bytes([n]))[4]

    def wish(board, n):
        board.cpu.mem_write(STATE + 503, bytes([n]))
        board.dispatch()

    def prove(board):
        board.tick(); board.dispatch()
        for _ in range(3):
            board.tick(2 * second); board.dispatch()
        assert protocol.mix_status(board)['proved']

    # Every slot keeps its own mix, also over a power cycle.
    board = Board()
    board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
    for n in (3, 0, 4, 1):
        assert store(board, n) in (0x10, 0x11)
        assert frame_of(board) == look[n]
        prove(board)
    assert store(board, 5) == 0xee
    for n in range(5):
        reply = ask(board, 64, bytes([n]))
        assert reply[13] == (0 if n == 2 else 7 if n == 1 else 3), (n, reply[13])
        if n != 2:
            blob, length = b'', int.from_bytes(reply[14:16], 'little')
            while len(blob) < length:
                blob += ask(board, 66, bytes([n, len(blob) // 20]))[12:32]
            assert blob[:length] == blobs[n] and not any(blob[length:])
            assert zlib.crc32(blob[:length]).to_bytes(4, 'little') == reply[16:20]
            assert ask(board, 66, bytes([n, (length + 19) // 20]))[4] == 0xee
    for op, body in ((64, b'\5'), (65, b'\2'), (65, b'\5'), (66, b'\2'), (66, b'\7'), (67, b'\x3d')):
        assert ask(board, op, body)[4] == 0xee, op
    board.cold(); assert frame_of(board) == look[1]
    # Choosing by packet and by key. The digit of the slot lights up for a second.
    ask(board, 65, b'\3'); assert frame_of(board) == look[3]
    board.cold(); assert frame_of(board) == look[3]
    before = board.erased
    wish(board, 5)
    board.tick(); board.dispatch(); settle(board)
    seen = board.dispatch()
    assert seen[60:63] == bytes(3) and seen[:60] == look[4][:60] and seen[63:] == look[4][63:]
    board.tick(second); assert frame_of(board) == look[4]
    wish(board, 3); assert frame_of(board) == look[4]           # an empty slot changes nothing
    wish(board, 6); board.tick(); board.dispatch(); settle(board)              # next, round the corner
    assert board.dispatch()[45:54] == look[0][:3] + b'\xff' * 3 + look[0][:3]   # white on dark, dark on light
    board.tick(second); assert frame_of(board) == look[0]
    wish(board, 6); board.tick(second); assert frame_of(board) == look[1]
    wish(board, 6); board.tick(second); assert frame_of(board) == look[3]     # over the empty one
    wish(board, 4); assert board.dispatch() is None             # the same key: stock effects
    wish(board, 7); board.tick(second); assert frame_of(board) == look[3]     # on again
    wish(board, 7); assert board.dispatch() is None
    wish(board, 2); board.tick(second); assert frame_of(board) == look[1]
    assert board.erased == before
    # The choice is written once, three seconds later.
    kept = bytes(board.flash)
    board.tick(second // 5); board.dispatch(); assert bytes(board.flash) == kept
    board.tick(3 * second); board.dispatch(); assert bytes(board.flash) != kept
    kept = bytes(board.flash)
    for _ in range(5):
        board.tick(4 * second); board.dispatch()
    assert bytes(board.flash) == kept
    board.cold(); assert frame_of(board) == look[1]
    # Another stock effect hides the mix. Its key brings it to that effect.
    assert board.dispatch(mode=4) is None
    wish_mode = lambda n: (board.cpu.mem_write(STATE + 503, bytes([n])), board.dispatch(mode=4))
    wish_mode(1); board.tick(second); board.dispatch(mode=4); settle(board)
    assert protocol.mix_status(board)['mode'] == 4 and protocol.mix_status(board)['enabled']
    board.cpu.mem_write(STATE + 503, b'\1'); assert board.dispatch(0) is None      # light off: ignored
    # The config sector wraps after 512 records and survives.
    board = Board()
    board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
    store(board, 0); prove(board); store(board, 1); prove(board)
    for n in range(1100):
        ask(board, 65, bytes([n & 1]))
    assert 4 <= board.erased <= 5, board.erased
    ask(board, 65, b'\0'); board.cold(); assert frame_of(board) == look[0]
    # A torn record is skipped.
    at = SECTOR + 5 * 4096
    free = next(i for i in range(at, at + 4096, 8) if board.flash[i:i+8] == b'\xff' * 8)
    board.flash[free:free+3] = bytes([0xa5, 1, 10])
    board.cold(); assert frame_of(board) == look[0]
    ask(board, 65, b'\1'); board.cold(); assert frame_of(board) == look[1]
    # Sectors with somebody else's data are never touched.
    for sector in (2, 5):
        board = Board()
        board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
        board.flash[SECTOR + sector * 4096 + 40:SECTOR + sector * 4096 + 48] = b'stranger'
        kept = bytes(board.flash[SECTOR + sector * 4096:SECTOR + (sector + 1) * 4096])
        store(board, 2)
        ask(board, 65, b'\xff'); ask(board, 67, b'\5')
        assert bytes(board.flash[SECTOR + sector * 4096:SECTOR + (sector + 1) * 4096]) == kept
    # A mix stored by V8 plays on after the update, one switched off there stays off.
    for off in (0xff, 0):
        board = Board()
        board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
        store(board, 0); prove(board)
        board.flash[SECTOR + 5 * 4096:SECTOR + 6 * 4096] = b'\xff' * 4096
        board.flash[SECTOR + 12] = off
        board.cold(); assert frame_of(board) == (look[0] if off else None)
        wish(board, 1) if not off else None
        board.tick(second); assert frame_of(board) == look[0]
    # A mix that never proved itself does not start after a power cycle.
    board = Board()
    board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
    store(board, 1); board.cold()
    assert board.dispatch() is None and protocol.mix_status(board)['error'] == 3

    # A key overrules the program: its effect, and its colouring.
    board = Board()
    board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
    store(board, 1); prove(board)
    def play(flag):
        blob = blobs[2]
        for i in range(0, len(blob), 20):
            ask(board, 32 + i // 20, blob[i:i+20])
        return ask(board, 62, zlib.crc32(blob).to_bytes(4, 'little') + len(blob).to_bytes(2, 'little') + bytes([8, 100, 0, flag]))[4]
    assert play(1) == 0x11 and frame_of(board) == look[2]
    wish(board, 2); board.tick(second); assert frame_of(board) == look[1]
    assert play(0) == 0xee and ask(board, 63, bytes(20))[4] == 0xee and ask(board, 31)[29] & 1
    assert frame_of(board) == look[1]
    assert play(1) == 0x11 and not ask(board, 31)[29] & 1 and frame_of(board) == look[2]
    transfer(board, None); assert frame_of(board) == look[1]
    transfer(board, bytes([9, 9, 9]) * 81); assert frame_of(board) == scale(bytes([9, 9, 9]) * 81, 9)
    wish(board, 2); board.tick(second); assert frame_of(board) == look[1] and ask(board, 31)[29] & 1

    # The idle light, without the program. Not on the cable, not under a live mix.
    black = bytes(243)
    def wait(seconds, show=None):
        for _ in range(seconds):
            board.tick(second); board.dispatch()
        settle(board)
        return board.dispatch()
    ask(board, 67, b'\2')
    assert wait(110) == look[1] and wait(15) == black and wait(300) == black
    board.cpu.mem_write(PRESSED, b'\0\4'); board.tick(); board.dispatch(); board.cpu.mem_write(PRESSED, bytes(16))
    assert frame_of(board) == look[1] and wait(110) == look[1] and wait(15) == black
    board.cpu.mem_write(0x80140320, b'\x08'); assert frame_of(board) == look[1] and wait(300) == look[1]
    board.cpu.mem_write(0x80140320, b'\0')
    assert wait(125) == black
    assert board.dispatch(0) is None and board.dispatch(mode=0) is None
    ask(board, 65, b'\xff'); ask(board, 67, b'\1')
    assert wait(50) is None and wait(15) == black       # stock effects go out as well
    transfer(board, bytes([9, 9, 9]) * 81)
    assert wait(50) == scale(bytes([9, 9, 9]) * 81, 9) and wait(15) == black
    board.cold(); board.dispatch(); assert ask(board, 31)[28] == 1
    ask(board, 67, b'\0'); assert wait(200) is None
    print('PASS: five slots, reading back, keys, wear, torn and foreign sectors, update from V8, idle light')


class Andes:
    """The custom instructions of the stock key handler, so that Unicorn can run it."""
    def __init__(self, board, ranges):
        from unicorn.riscv_const import UC_RISCV_REG_X0
        self.cpu, self.x = board.cpu, UC_RISCV_REG_X0
        def imm(w): return self.signed((w >> 31) << 17 | (w >> 15 & 3) << 15 | (w >> 17 & 7) << 12 | (w >> 20 & 1) << 11 | (w >> 21 & 0x3ff) << 1 | (w >> 14 & 1), 18)
        self.imm = imm
        self.gp = LED - imm(0x3dc2150b)
        assert self.gp + imm(0x0740178b) == SETTINGS
        for start, end in ranges:
            at = start
            while at < end:
                half = struct.unpack_from('<H', IMAGE, at)[0]
                if half & 3 == 3:
                    if half & 0x7f in (0x0b, 0x2b, 0x5b):
                        board.cpu.hook_add(UC_HOOK_CODE, self.step, begin=BASE + at, end=BASE + at)
                    at += 4
                else:
                    at += 2

    @staticmethod
    def signed(v, bits):
        return v - (1 << bits) if v >> bits - 1 else v

    def get(self, n):
        return self.cpu.reg_read(self.x + n) if n else 0

    def put(self, n, v):
        if n:
            self.cpu.reg_write(self.x + n, v & 0xffffffff)

    def step(self, cpu, at, *_):
        w = struct.unpack('<I', cpu.mem_read(at, 4))[0]
        op, f3, rd, rs1, rs2 = w & 0x7f, w >> 12 & 7, w >> 7 & 31, w >> 15 & 31, w >> 20 & 31
        after = at + 4
        load = lambda a, n: int.from_bytes(cpu.mem_read(a, n), 'little')
        if op == 0x0b:
            if f3 & 3 == 3:
                i = self.signed((w >> 31) << 17 | (w >> 15 & 3) << 15 | (w >> 17 & 7) << 12 | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1 | (w >> 14 & 1), 18)
                cpu.mem_write(self.gp + i, bytes([self.get(rs2) & 255]))
            else:
                a = self.gp + self.imm(w)
                self.put(rd, a if f3 & 3 == 1 else self.signed(load(a, 1), 8) if f3 & 3 == 0 else load(a, 1))
        elif op == 0x2b:
            high = (w >> 31), (w >> 15 & 3) << 15 | (w >> 17 & 7) << 12
            if f3 in (1, 5):
                a = self.gp + self.signed(high[0] << 17 | high[1] | (w >> 20 & 1) << 11 | (w >> 21 & 0x3ff) << 1, 18)
                self.put(rd, self.signed(load(a, 2), 16) if f3 == 1 else load(a, 2))
            elif f3 == 2:
                a = self.gp + self.signed(high[0] << 18 | (w >> 21 & 1) << 17 | high[1] | (w >> 20 & 1) << 11 | (w >> 22 & 0x1ff) << 2, 19)
                self.put(rd, load(a, 4))
            elif f3 == 0:
                a = self.gp + self.signed(high[0] << 17 | high[1] | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 8 & 15) << 1, 18)
                cpu.mem_write(a, struct.pack('<H', self.get(rs2) & 0xffff))
            elif f3 == 4:
                a = self.gp + self.signed(high[0] << 18 | (w >> 8 & 1) << 17 | high[1] | (w >> 7 & 1) << 11 | (w >> 25 & 63) << 5 | (w >> 9 & 7) << 2, 19)
                cpu.mem_write(a, struct.pack('<I', self.get(rs2)))
            else:
                raise AssertionError(hex(w))
        elif f3 in (5, 6, 7):
            jump = self.signed((w >> 31) << 10 | (w >> 25 & 31) << 5 | (w >> 8 & 15) << 1, 11)
            if f3 == 7:
                bit = self.get(rs1) >> ((w >> 7 & 1) << 5 | rs2) & 1
                taken = bit == (w >> 30 & 1)
            else:
                taken = (self.get(rs1) == ((w >> 30 & 1) << 6 | (w >> 7 & 1) << 5 | rs2)) == (f3 == 5)
            after = at + jump if taken else after
        elif f3 in (2, 3):
            msb, lsb, v = w >> 26 & 63, w >> 20 & 63, self.get(rs1)
            if msb >= lsb:
                n = msb - lsb + 1
                v = v >> lsb & (1 << n) - 1
                self.put(rd, self.signed(v, n) if f3 == 3 else v)
            else:
                assert msb, hex(w)
                n = lsb - msb + 1
                v = (v & (1 << n) - 1)
                self.put(rd, (self.signed(v, n) if f3 == 3 else v) << msb)
        elif f3 == 0 and w >> 25 in (5, 6, 7):
            self.put(rd, self.get(rs1) + (self.get(rs2) << (w >> 25) - 4))
        else:
            raise AssertionError(f'{at:#x}: {w:#x}')
        cpu.reg_write(UC_RISCV_REG_PC, after)


def verify_keys():
    """The real stock key handler with our hook in it: the new keycodes only leave a
    note, every other keycode does exactly what it did."""
    from unicorn.riscv_const import UC_RISCV_REG_GP
    global IMAGE
    ours = IMAGE
    stock = IMAGE[:0x124f2] + STOCK[0x124f2:0x124f6] + IMAGE[0x124f6:]     # without the hook
    end = BASE + 0x40000 - 64

    def press(image, code, layer_on=1, column=1, row=1):
        """Runs the handler for a press and a release. Returns calls and RAM."""
        global IMAGE
        IMAGE = image
        board = Board()
        andes = Andes(board, [(0x119e8, 0x1261c)])
        gp, cpu = andes.gp, board.cpu
        cpu.reg_write(UC_RISCV_REG_GP, gp)
        ram = bytearray(0x82700 - 0x80000)
        cpu.mem_write(0x80000, bytes(ram))
        for layer in range(4):          # high byte first, as VIA sends them
            for base in (0x600, 0x500, 0x400, 0x300):
                cpu.mem_write(gp - base + 2 * (row * 16 + column), code.to_bytes(2, 'big'))
        calls = []
        def call(machine, at, *_):
            if not 0x119e8 <= at - BASE < 0x1261c and at < BASE + len(STOCK) - 4:
                calls.append((at - BASE, machine.reg_read(UC_RISCV_REG_A0) & 0xffff))
                machine.reg_write(UC_RISCV_REG_PC, machine.reg_read(UC_RISCV_REG_RA))
        cpu.hook_add(UC_HOOK_CODE, call, begin=BASE + 0x100, end=BASE + len(STOCK) - 5)
        cpu.hook_add(UC_HOOK_CODE, lambda machine, *_: machine.emu_stop(), begin=end, end=end)
        out = []
        for state in (1, 0):
            assert gp + 0x13ac == PRESSED       # the handler itself updates it
            cpu.mem_write(gp + 0x1394 + column, bytes([state << row]))
            cpu.mem_write(gp + 0x177, bytes([layer_on]))
            cpu.reg_write(UC_RISCV_REG_A0, column)
            cpu.reg_write(UC_RISCV_REG_SP, STACK)
            cpu.reg_write(UC_RISCV_REG_RA, end)
            cpu.emu_start(BASE + 0x119e8, end, count=200000)
            assert cpu.reg_read(UC_RISCV_REG_PC) == end, hex(cpu.reg_read(UC_RISCV_REG_PC))
            assert cpu.reg_read(UC_RISCV_REG_SP) == STACK
            wish = cpu.mem_read(STATE + 503, 1)[0]
            cpu.mem_write(STATE + 503, b'\0')
            out.append((wish, list(calls), bytes(cpu.mem_read(0x80000, 0x2468))))
            calls.clear()
        return out

    try:
        silent = press(stock, 0x7e60)
        busy = press(stock, 0x04)
        assert busy[0][1] and not silent[0][1]
        print('stock: key A calls', [hex(a) for a, _ in busy[0][1]], 'unknown code calls', silent[0][1])
        codes = [*range(0x7e40, 0x7e4a), 0x7e60, 0x04, 0x1e, 0xe1, 0xa5, 0xa9, 0x101, 0x106, 0x5221, 0x5261, 0x5281, 0x7700,
                 0x7820, 0x7821, 0x7829, 0x7c00, 0x7f00, 0x7f05, 0x7f0a, 0xeeee, 0xeeef, 0xf000, 0xffff, 0x3000, 0]
        for code in codes:
          for place in ((1, 1, 1), (0, 4, 3), (1, 5, 1)):       # layer, column, row
            was, now = press(stock, code, *place), press(ours, code, *place)
            for (a, b, state) in zip(was, now, (1, 0)):
                want = code - 0x7e40 + 1 if state and code in range(0x7e40, 0x7e47) else 0
                assert b[0] == want, (hex(code), state, b[0])
                assert a[1:] == b[1:], (hex(code), state, a[1], b[1])
    finally:
        IMAGE = ours
    print(f'PASS: stock key handler, {len(codes)} keycodes, press and release')


def settle(board):
    """LED frames between two frames of the mix, so that the glide ends."""
    for _ in range(60):
        board.tick(16000000 // 83)
        board.render()


def order(key):
    """The keyboard reports simultaneous presses column by column."""
    index = STOCK.index(bytes(range(15)) + b'\xff', 0x1aa00)
    place = STOCK.index(bytes([key]), index, index + 96) - index
    return place % 16, place


def verify():
    assert build(STOCK) == IMAGE and IMAGE[-4:] == crc(IMAGE[:-4])
    assert len(IMAGE) == struct.unpack_from('<I',IMAGE,24)[0]
    assert len(IMAGE) % 16 == 4
    allowed = {0x18, 0x142, 0xa048, 0xbb20, 0x124f2, 0x1a438}
    assert all(x==y or any(i-start in range(4) for start in allowed)
               for i,(x,y) in enumerate(zip(STOCK[:-4], IMAGE)))
    board = Board()
    assert board.render() is None
    assert board.dispatch() is None
    ordinary = b'\x08\x03\x01'.ljust(32,b'\0')
    board.write(b'\0'+ordinary)
    assert board.read() == ordinary
    frame = bytes(range(243))
    board.drop = {1,6,13,14}
    transfer(board,frame)
    assert not board.drop
    for level in range(1,10):
        assert board.render(level) == scale(frame, level)
        assert board.dispatch(level) == scale(frame, level)
    assert max(scale(bytes([255]), 9)) == 255
    observed = bytearray()
    for op in range(16,29):
        board.write(b'\0'+request(op,b'AB'))
        observed.extend(board.read()[12:32])
    assert observed[:243] == scale(frame, 9)
    assert observed[243:247] == bytes([9,0,9,10])
    assert board.render(0) is None and board.render(mode=0) is None
    assert board.dispatch(0) is None and board.dispatch(mode=0) is None
    packets = list(transaction(frame[::-1], b'XY'))
    for packet in packets[:12]:
        board.write(b'\0'+packet)
    for packet in (packets[-1], request(13,b'ZZ'), request(99,b'XY')):
        board.write(b'\0'+packet)
        assert board.read()[4] == 0xee
    board.write(b'\0'+packets[12])
    board.write(b'\0'+packets[-1][:12]+bytes(20))
    assert board.read()[4] == 0xee
    assert board.render() == scale(frame, 9)
    for index in range(81):
        one = bytes(index*3)+b'\xff\x80\x01'+bytes((80-index)*3)
        transfer(board,one)
        assert board.render() == scale(one, 9)
        assert board.dispatch() == scale(one, 9)
    # Version query.
    board.write(b'\0'+request(29,b'VV'))
    reply = board.read()
    assert reply[3] == 0xa7 and reply[4] in (0x10, 0x11) and reply[12] == 10
    for level in (0,5,20,73,100,255):
        for power, pin in ((0,0),(1,0),(1,1)):
            board.cpu.mem_write(0x8090c,bytes([level]))
            board.cpu.mem_write(0x80140320,bytes([power<<3]))
            board.cpu.mem_write(0x80140310,bytes([pin<<7]))
            board.write(bytes(1)+request(30,b'BT'))
            assert board.read()[12:16] == bytes([level,power,pin,0xb6])
    # Same session: any subset of blocks, block 1 included, then a commit.
    base = bytes(range(243))
    transfer(board, base)
    session = b'S1'
    for packet in transaction(base, session):
        board.write(b'\0'+packet)
        assert board.read()[4] == 0x11
    changed = bytearray(base)
    changed[0:3] = b'\x01\x02\x03'
    changed[100:103] = b'\x09\x08\x07'
    for op in (1, 6):
        board.write(b'\0'+request(op, session, bytes(changed[(op-1)*20:op*20])))
        assert board.read()[4] == 0x11
    board.write(b'\0'+request(14, session, zlib.crc32(bytes(changed)).to_bytes(4,'little')))
    assert board.read()[4] == 0x11
    assert board.render() == scale(bytes(changed), 9)
    # A new session still needs every block.
    board.write(b'\0'+request(1, b'S2', bytes(changed[0:20])))
    board.write(b'\0'+request(14, b'S2', zlib.crc32(bytes(changed)).to_bytes(4,'little')))
    assert board.read()[4] == 0xee

    # Glide: a straight line from the colour on show to the new frame.
    def commit_glide(frame, token, span):
        packets = list(transaction(frame, token))
        for packet in packets[:-1]:
            board.write(b'\0'+packet)
            assert board.read()[4] in (0x10, 0x11)
        last = packets[-1]
        board.write(b'\0'+last[:16]+span.to_bytes(2,'little')+last[18:])
        assert board.read()[4] == 0x11

    black = bytes(243)
    transfer(board, black)
    assert board.render() == black
    target = bytes([200, 0, 100]) * 81
    commit_glide(target, b'G1', 4)
    for _ in range(5):  # the effect dispatcher draws but does not advance glides
        assert board.dispatch() == scale(black, 9)
    def expected(a, b, k, n):
        return bytes(x + ((y - x) * (k * 256 // n) >> 8) for x, y in zip(a, b))
    for k in range(4):
        assert board.render() == scale(expected(black, target, k, 4), 9), k
    assert board.render() == scale(target, 9)
    assert board.render() == scale(target, 9)
    # A new frame mid-glide starts from where the LEDs are, no jump back.
    second = bytes([0, 255, 0]) * 81
    commit_glide(black, b'G2', 4)
    board.render(); board.render()  # halfway to black
    halfway = expected(target, black, 2, 4)
    commit_glide(second, b'G3', 2)
    assert board.render() == scale(halfway, 9)
    assert board.render() == scale(expected(halfway, second, 1, 2), 9)
    assert board.render() == scale(second, 9)
    # Long glides keep their precision (span above 255).
    commit_glide(black, b'G4', 1000)
    for _ in range(500):
        mid = board.render()
    assert abs(mid[1] - scale(bytes([128]), 9)[0]) <= 2
    transfer(board, black)  # span 0: at once
    assert board.render() == black
    # After the stock effects the first frame is shown at once.
    transfer(board, None)
    commit_glide(target, b'G5', 50)
    assert board.render() == scale(target, 9)
    transfer(board, bytes([10, 20, 30]) * 81)
    indicator = bytes([0, 0, 255]) * 81
    board.cpu.mem_write(SETTINGS, bytes([0, 10, 9]))
    board.cpu.mem_write(LED, indicator)
    assert board.run(BASE+0xbb20) == BASE+0x140e4
    assert bytes(board.cpu.mem_read(LED, 243)) == indicator
    transfer(board,None)
    assert board.render() is None and board.dispatch() is None
    print('PASS: image, effect dispatcher bypass, untagged fallback, 81 pixels, 9 brightness levels, OFF, dropped ACKs, partial/wrong/invalid frames, disable, version, same-session deltas, linear glide, indicators not painted over')


if __name__ == '__main__':
    verify()
    verify_keys()
    verify_slots()
    verify_mix()
