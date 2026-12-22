"""A layer mix as the keyboard plays it: stored there for good (firmware V7), or
only while the program steers it (V8)."""
import struct
import zlib

import fx
import layers

# Position = effect number in firmware/mix.c
EFFECTS = ("solid", "gradient", "helix", "shallows", "rainbow", "breath", "aurora", "plasma", "spiral",
           "radar", "scanner", "heart", "strobe", "police", "fire", "matrix", "ripples", "stars", "confetti",
           "comets", "fireworks", "lava", "bounce", "snake", "life", "glitch", "split_beam", "splash",
           "trail", "cross", "heatmap", "typing", "equalizer", "bass", "loudness", "load")
SOUND = ("equalizer", "bass", "loudness")
FED = (*SOUND, "load")  # the keyboard draws them from levels the PC sends


def catalog(name):
    return layers.CATALOG[name]


def live(items):
    return [i for i in items if i["enabled"] and i["opacity"] and i["keys"]]


def missing(items):
    """Names of visible layers that need the PC: sound and system load."""
    return [catalog(i["effect"]).name for i in live(items) if i["effect"] in FED]


def pace(items):
    """Seconds between two packets of levels, None when no layer needs them."""
    names = {i["effect"] for i in live(items)}
    return 0 if names & set(SOUND) else 0.5 if "load" in names else None


def levels(engine):
    """What the PC hears and does, for firmware V8: 16 bands, bass, loudness,
    processor, memory. One packet instead of a whole frame."""
    bands = engine.audio.read()
    engine.stats.refresh()
    values = (*bands, engine.audio.bass, engine.audio.level, engine.stats.cpu, engine.stats.ram)
    return bytes(round(255 * max(0.0, min(1.0, v))) for v in values)


def pack(items, drawing=None, fed=False):
    """The mix as bytes, bottom layer first. None when no layer can run there.
    fed: the program stays and sends levels, so every effect can."""
    chosen = [i for i in live(items) if fed or i["effect"] not in FED]
    if not chosen:
        return None
    flags = 0
    body = bytearray()
    for item in reversed(chosen):
        effect = catalog(item["effect"])
        values = {**fx.defaults(effect), **item["params"]}
        numbers = [int(values[p.key]) for p in effect.params]
        stops = [fx.rgb(s) for s in values.get("stops") or ["#ffffff"]][:6]
        mask = bytearray(11)
        for key in item["keys"]:
            mask[key >> 3] |= 1 << (key & 7)
        body += struct.pack("<4B7H", EFFECTS.index(item["effect"]), item["blend"], item["opacity"], len(stops),
                            *numbers, *[0] * (7 - len(numbers)))
        body += b"".join(map(bytes, stops)).ljust(18, b"\0") + mask + bytes([values.get("speed", 5)])
        flags |= effect.sharp | (item["effect"] == "breath") << 1
    if flags & 2:
        body = body.ljust(layers.LIMIT * 48, b"\0")
        body += b"".join(bytes(fx.rgb(c)) for c in drawing or ["#ffffff"] * fx.N)
    return bytes([1, len(chosen), flags, 0]) + bytes(body)


def crc(blob):
    return zlib.crc32(blob)
