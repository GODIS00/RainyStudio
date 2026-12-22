"""Build the ANSI V0111 extension locally. Does not access USB devices."""
from pathlib import Path
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

from elftools.elf.elffile import ELFFile

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from firmware import patch, update

HERE = Path(__file__).resolve().parent
BASE = 0x20000000
RAM_END = 0x88000  # the stack comes down from 0xa0000


def crc(body):
    return struct.pack('<I', zlib.crc32(body) ^ 0xffffffff)


def checksum(data):
    """The sum that 'checked' in rainy.S compares."""
    total = 0
    for (word,) in struct.iter_unpack('<I', data):
        total = ((total << 5 | total >> 27) + word) & 0xffffffff
    if total in (0, 0xffffffff):
        raise ValueError('Ambiguous checksum')
    return total


def jump(distance):
    if distance & 1 or not -(1 << 20) <= distance < 1 << 20:
        raise ValueError('JAL range')
    return struct.pack('<I', 0x6f | ((distance >> 20 & 1) << 31)
                       | ((distance >> 1 & 1023) << 21)
                       | ((distance >> 11 & 1) << 20) | (distance & 0xff000))


def build(stock):
    if hashlib.sha256(stock).hexdigest() != patch.STOCK_SHA or crc(stock[:-4]) != stock[-4:]:
        raise ValueError('Only the original Rainy 75 RGB ANSI V0111 is supported')
    zig = shutil.which('zig')
    if not zig:
        import ziglang
        zig = Path(ziglang.__file__).parent / ('zig.exe' if sys.platform == 'win32' else 'zig')
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / 'rainy.elf'
        subprocess.run([zig, 'cc', '-target', 'riscv32-freestanding-none',
                        '-mcpu=generic_rv32+m+f+c', '-mabi=ilp32f', '-nostdlib', '-g', '-Oz', '-ffast-math',
                        '-ffreestanding', '-fno-stack-protector', '-fno-unwind-tables', '-fno-sanitize=all',
                        '-ffunction-sections', '-fdata-sections', '-Wall', '-Wno-unused-function',
                        '-Wl,--gc-sections', '-Wl,-T,rainy.ld', '-Wl,-e,via_entry',
                        'rainy.S', 'mix.c', '-o', target], cwd=HERE, check=True)
        with target.open('rb') as stream:
            elf = ELFFile(stream)
            code = elf.get_section_by_name('.text')
            symbols = elf.get_section_by_name('.symtab')
            render = symbols.get_symbol_by_name('render_entry')[0]['st_value']
            via = symbols.get_symbol_by_name('via_entry')[0]['st_value']
            dispatch = symbols.get_symbol_by_name('dispatch_entry')[0]['st_value']
            keys = symbols.get_symbol_by_name('key_entry')[0]['st_value']
            if code['sh_addr'] != BASE + len(stock) - 4 or via != code['sh_addr']:
                raise ValueError('Unexpected extension location')
            loaded = [s.name for s in elf.iter_sections() if s['sh_flags'] & 2 and s['sh_type'] != 'SHT_NOBITS']
            if loaded != ['.text']:
                raise ValueError(f'Unexpected sections {loaded}')
            end = symbols.get_symbol_by_name('mix_end')[0]['st_value']
            if end > RAM_END:
                raise ValueError(f'Too much RAM: {end:#x}')
            place = {name: symbols.get_symbol_by_name(name)[0]['st_value'] - code['sh_addr']
                     for name in ('mix_sum', 'mix_start', 'mix_stop')}
            if code['sh_addr'] + place['mix_start'] > BASE + 0x20000:
                raise ValueError('The entry code must stay in the first 128 KB')
            text = bytearray(code.data())
            struct.pack_into('<I', text, place['mix_sum'], checksum(text[place['mix_start']:place['mix_stop']]))
            body = bytearray(stock[:-4]) + text
    # Startup zero-fill upper bound 0x82468 -> 0x82768. SP starts at 0xa0000.
    struct.pack_into('<I', body, 0x142, 0x62ae0e13)
    struct.pack_into('<I', body, 0x1a438, via)
    call = bytearray(jump(render - (BASE + 0xbb20)))
    call[0] |= 0x80  # jal ra, render_entry
    body[0xbb20:0xbb24] = call
    # Effect dispatcher: "lbu a5, 1(s0)" -> "j dispatch_entry".
    if body[0xa048:0xa04c] != bytes.fromhex('83471400'):
        raise ValueError('Unexpected effect dispatcher')
    body[0xa048:0xa04c] = jump(dispatch - (BASE + 0xa048))
    # Unknown keycodes: "bgeu a4, a0, done" -> "j key_entry".
    if body[0x124f2:0x124f6] != bytes.fromhex('6373a7e8'):
        raise ValueError('Unexpected key handler')
    body[0x124f2:0x124f6] = jump(keys - (BASE + 0x124f2))
    body.extend(b'\xff' * (-len(body) % 16))
    # The stock updater erases and accepts 0x3f000 bytes per slot.
    if len(body) + 4 > 0x3f000:
        raise ValueError('Oversized OTA')
    struct.pack_into('<I', body, 0x18, len(body) + 4)
    return bytes(body) + crc(body)


if __name__ == '__main__':
    stock = update.factory()
    image = build(stock)
    (HERE / update.PATCH).write_bytes(patch.make(stock, image))
    print(len(image), image[-4:][::-1].hex(), hashlib.sha256(image).hexdigest())
