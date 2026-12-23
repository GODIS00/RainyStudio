"""Wired-only updater for the Rainy 75 Pro ANSI. Installs two images: the
factory V0111 and Rainy Studio V10, which is built from it with a patch."""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
import zlib

import hid

try:
    from firmware import patch
except ImportError:  # started as a script
    import patch

HERE = Path(__file__).resolve().parent
PATCH = 'V0111-RainyStudio-v10.patch'
STOCK = 'V0111-stock.bin'
STORE = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'RainyStudio' / 'firmware'
SITE = 'https://www.wobkey.com/pages/rainy_75_support'
IMAGES = {
    'stock': patch.STOCK_SHA,
    'v10': '970d8648c74ac0915f00c5387152df6d3e326fc2bbb5afd7c76ceb8ed9ae29cb',
}
# Checksums a keyboard may report. Anything else is left alone.
KNOWN = {
    '85e44b00': 'stock',
    '6659f778': 'v1',
    '60caba45': 'v2',
    '4a4b7169': 'v3',
    '3104f082': 'v3glide',
    '1dfad194': 'v4a',
    '47422954': 'v4',
    '57843a59': 'v6',
    'd8615b09': 'v7',
    'c9c6c46e': 'v8a',
    '2f71aaf1': 'v8-original',
    '1f947630': 'v8',
    '913041d0': 'v9-original',
    '63c4a95c': 'v9-first',
    '2ecb03ff': 'v9-2',
    '2a239230': 'v10',
    'db411892': 'studio',
}


class Missing(ValueError):
    """The factory image has not been given yet."""


def places():
    program = Path(sys.executable).parent
    own = [program / STOCK, program / 'firmware' / STOCK] if getattr(sys, 'frozen', False) else []
    return [STORE / STOCK, HERE / STOCK, *own]


def factory():
    for path in places():
        try:
            with path.open('rb') as src:
                data = src.read(patch.STOCK_SIZE + 1)
        except OSError:
            continue
        if hashlib.sha256(data).hexdigest() == patch.STOCK_SHA:
            return data
    raise Missing('Factory image needed')


def adopt(path):
    """Takes the factory image out of the official updater and keeps a copy."""
    path = Path(path)
    with path.open('rb') as src:
        raw = src.read(1 << 26)
    data = patch.find(raw) if len(raw) < 1 << 26 else None
    if data is None:
        raise Missing('No factory V0111 in this file')
    STORE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STORE, delete=False) as f:
        fresh = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except OSError:
            f.close()
            fresh.unlink(missing_ok=True)
            raise
    try:
        fresh.replace(STORE / STOCK)
    finally:
        fresh.unlink(missing_ok=True)


def image(key):
    data = factory()
    if key != 'stock':
        with (HERE / PATCH).open('rb') as src:
            data = patch.apply(data, src.read(patch.MAX_PATCH + 1))
    if (hashlib.sha256(data).hexdigest() != IMAGES[key] or data[32:36] != b'KNLT'
        or len(data) != struct.unpack_from('<I',data,24)[0] or len(data)%16 != 4
        or (zlib.crc32(data[:-4]) ^ 0xffffffff) != int.from_bytes(data[-4:],'little')):
        raise ValueError(f'Invalid image {key}')
    return data


@contextmanager
def wired():
    boards = [d for d in hid.enumerate(0x320f,0x5055)
              if d['usage_page']==0xffef and d['usage']==0 and d['release_number']==0x111
              and d['product_string']=='Rainy 75']
    if len(boards)!=1:
        raise OSError('Expected exactly one Rainy 75 V0111 in USB mode')
    handle = hid.device()
    handle.open_path(boards[0]['path'])
    try:
        yield handle
    finally:
        handle.close()


def query(handle):
    if handle.write(bytes.fromhex('05 01 00 00').ljust(64,b'\xff')) != 64:
        raise OSError('Unexpected version response')
    reply = bytes(handle.read(64,2000))
    if len(reply)<12 or reply[:8] != bytes.fromhex('05 01 08 00 00 00 00 00'):
        raise OSError('Unexpected version response')
    return reply[8:12]


def segment(number, block):
    data = struct.pack('<H',number) + block.ljust(16,b'\xff')
    crc = 65535
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xa001 if crc & 1 else 0)
    return data + struct.pack('<H',crc)


def packets(data):
    chunks = [segment(i//16,data[i:i+16]) for i in range(0,len(data),16)]
    last = len(chunks)-1
    return [b'\x01\xff'] + [b''.join(chunks[i:i+3]) for i in range(0,len(chunks),3)] + [
        b'\x02\xff'+struct.pack('<HH',last,(-last)&65535)]


def update(target, progress=None, expected_current=None):
    target_image = image(target)
    stream = packets(target_image)
    expected = target_image[-4:]
    with wired() as handle:
        current = query(handle)
        print('Current CRC:',current[::-1].hex(),'Target:',expected[::-1].hex(),flush=True)
        if expected_current is not None and current != expected_current:
            raise ValueError('USB device changed')
        if current == expected:
            return
        if current[::-1].hex() not in KNOWN:
            raise ValueError('Unrecognized firmware, stopping')
        for index,payload in enumerate(stream):
            report = (bytes([5,2,len(payload),0])+payload).ljust(64,b'\xff')
            if handle.write(report)!=64:
                raise OSError(f'Write failed at packet {index}')
            try:
                reply = bytes(handle.read(64,5000))
            except OSError:
                if index!=len(stream)-1:
                    raise
                break
            if progress and index % 25 == 0:
                progress(index * 98 // len(stream))
            if index<2 or index%300==0 or index==len(stream)-1:
                print(index,'/',len(stream)-1,reply[:10].hex(),flush=True)
            if not reply and index==len(stream)-1:
                break
            if len(reply) < 4 or reply[:2] != b'\x05\x02' or int.from_bytes(reply[2:4], 'little') > len(reply) - 4:
                raise OSError(f'Unexpected ACK {index}: {reply[:12].hex()}')
            if reply[2:4]==b'\x03\0' and reply[5:6]==b'\xff' and reply[6:7]!=b'\0':
                raise OSError(f'OTA error at {index}: {reply[:12].hex()}')
    for _ in range(25):
        time.sleep(1)
        try:
            with wired() as handle:
                if query(handle)==expected:
                    print('Verified after reboot:',expected[::-1].hex())
                    return
        except OSError:
            continue
    raise OSError('Post-update CRC not confirmed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', metavar='FILE', help='the official updater from ' + SITE)
    parser.add_argument('--install', choices=tuple(IMAGES))
    args = parser.parse_args()
    try:
        if args.source:
            adopt(args.source)
            print('Factory image found')
        if args.install:
            update(args.install)
        elif not args.source:
            with wired() as device:
                crc = query(device)[::-1].hex()
            print('Current CRC:', crc, KNOWN.get(crc, 'unknown'))
    except Missing as error:
        sys.exit(f'{error}. Download the RGB firmware for Standard/Pro from {SITE} and pass it with --source.')
