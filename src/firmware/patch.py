"""The Rainy Studio image as a patch over the factory one.

The patch holds only the bytes this project wrote. The factory image belongs to
the keyboard's maker and is not distributed here: it is taken from the official
updater, which the user downloads from the maker's site."""
import hashlib
import struct
import zlib

STOCK_SIZE = 118004
MAX_IMAGE = 0x3f000
MAX_PATCH = 3 * MAX_IMAGE
MAGIC = b'RainyPatch1\n'
STOCK_SHA = '1c50213601fb1520eead96d8d3a841fd6cfe006ef5d7da35463e5073ce9d7c41'


def make(stock, image):
    """Every run of bytes that differ, however short, so that no factory byte
    gets into the patch."""
    runs, start = [], None
    for i in range(len(image) + 1):
        same = i == len(image) or (i < len(stock) and stock[i] == image[i])
        if not same and start is None:
            start = i
        elif same and start is not None:
            runs.append((start, image[start:i]))
            start = None
    body = struct.pack('<II', len(image), len(runs))
    body += b''.join(struct.pack('<II', at, len(data)) + data for at, data in runs)
    return MAGIC + hashlib.sha256(stock).digest() + hashlib.sha256(image).digest() + zlib.compress(body, 9)


def apply(stock, patch):
    head = len(MAGIC)
    if patch[:head] != MAGIC or patch[head:head + 32] != hashlib.sha256(stock).digest():
        raise ValueError('Invalid image: the patch is for another file')
    if len(patch) > MAX_PATCH:
        raise ValueError('Oversize firmware patch')
    decoder = zlib.decompressobj()
    try:
        body = decoder.decompress(patch[head + 64:], MAX_PATCH + 1)
    except zlib.error as exc:
        raise ValueError('Invalid compressed patch') from exc
    if not decoder.eof or decoder.unused_data or not 8 <= len(body) <= MAX_PATCH:
        raise ValueError('Invalid patch length')
    length, count = struct.unpack_from('<II', body)
    if not 0 < length <= MAX_IMAGE or count > (len(body) - 8) // 9:
        raise ValueError('Invalid firmware size')
    image = bytearray(stock[:length].ljust(length, b'\0'))
    at, end = 8, 0
    for _ in range(count):
        if at + 8 > len(body):
            raise ValueError('Truncated patch')
        offset, size = struct.unpack_from('<II', body, at)
        at += 8
        if not size or offset < end or offset + size > length or at + size > len(body):
            raise ValueError('Invalid patch range')
        end = offset + size
        image[offset:end] = body[at:at + size]
        at += size
    if at != len(body):
        raise ValueError('Unexpected trailing data')
    if hashlib.sha256(image).digest() != patch[head + 32:head + 64]:
        raise ValueError('Invalid image: the patch is damaged')
    return bytes(image)


def find(data):
    """The factory image inside a file: the official updater carries it as is."""
    at = data.find(b'KNLT')
    while at >= 0:
        start = at - 32
        if start >= 0:
            length = struct.unpack_from('<I', data, start + 24)[0]
            if length == STOCK_SIZE and start + length <= len(data):
                image = data[start:start + length]
                if hashlib.sha256(image).hexdigest() == STOCK_SHA:
                    return image
        at = data.find(b'KNLT', at + 1)
    return None
