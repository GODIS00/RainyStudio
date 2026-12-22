"""Rainy 75 ANSI geometry and local, backwards-compatible profile storage."""

import json
import math
import os
import re
import tempfile
from pathlib import Path

COLORS = [
    "#ff5768",
    "#ff9156",
    "#ffdb71",
    "#67efa9",
    "#44e0de",
    "#54caff",
    "#5987ff",
    "#9372ff",
    "#d082ff",
    "#ff74c5",
    "#ffffff",
    "#000000",
]
PROFILE = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RainyStudio" / "editor.json"

# Logical LED order from the 0x0111 ANSI matrix. Gaps are in key units.
ROWS = [
    "Esc F1 F2 F3 F4 F5 F6 F7 F8 F9 F10 F11 F12 Del Home",
    "` 1 2 3 4 5 6 7 8 9 0 - = Backspace End",
    "Tab Q W E R T Y U I O P [ ] \\ PgUp",
    "Caps A S D F G H J K L ; ' Enter PgDn",
    "Shift Z X C V B N M , . / Shift ↑",
    "Ctrl Win Alt Space Fn Ctrl ← ↓ →",
]
WIDTHS = {
    28: 2,
    30: 1.5,
    43: 1.5,
    45: 1.75,
    57: 2.25,
    59: 2.25,
    70: 1.75,
    72: 1.25,
    73: 1.25,
    74: 1.25,
    75: 6.25,
}
GAPS = {1: 0.5, 5: 0.3, 9: 0.3, 13: 0.3, 29: 0.4, 44: 0.4, 58: 0.4, 71: 0.25, 78: 1.25}


def layout():
    index = 0
    for row, keys in enumerate(ROWS):
        x = 0
        y = row + (0.27 if row else 0)
        for label in keys.split():
            x += GAPS.get(index, 0)
            width = WIDTHS.get(index, 1)
            yield label, x, y, width
            index += 1
            x += width


KEYS = list(layout())


def initial():
    return [
        (
            "#68e8ef"
            if i in (32, 46, 47, 48, 71, 78, 79, 80)
            else "#ff91bf"
            if i in (0, 57)
            else "#a89aff"
            if y == 0
            else "#657fee"
        )
        for i, (_, x, y, w) in enumerate(KEYS)
    ]


def validate(data):
    if (
        not isinstance(data, list)
        or len(data) != 81
        or not all(isinstance(c, str) and re.fullmatch("#[0-9a-fA-F]{6}", c) for c in data)
    ):
        raise ValueError("Нужны 81 цвет в формате #RRGGBB")
    return [c.lower() for c in data]


def read_json(path, limit=4 * 1024 * 1024):
    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ValueError("Invalid JSON")
        return result

    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("JSON > " + str(limit))
    try:
        data = raw.decode("utf-8-sig")
        def number(text):
            val = float(text)
            if not math.isfinite(val):
                raise ValueError("Invalid JSON")
            return val

        result = json.loads(data, object_pairs_hook=pairs, parse_constant=number, parse_float=number)
        def check(value, depth=0):
            if depth > 32:
                raise ValueError("Invalid JSON")
            if isinstance(value, dict):
                for key, child in value.items():
                    key.encode("utf-8")
                    check(child, depth + 1)
            elif isinstance(value, list):
                for child in value:
                    check(child, depth + 1)
            elif isinstance(value, str):
                value.encode("utf-8")

        check(result)
        return result
    except (RecursionError, ValueError) as exc:
        raise ValueError("Invalid JSON") from exc


def read_profile(path):
    return validate(read_json(path, 65536))


def write_profile(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as f:
            temp = Path(f.name)
            json.dump(data, f, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def rgb(col):
    return tuple(bytes.fromhex(col[1:]))


def fade(colors, brightness):
    return bytes(round(channel * brightness / 100) for color in colors for channel in rgb(color))


def mix(first, last, ratio):
    ratio = max(0, min(1, ratio))
    return "#" + bytes(round(a + (b - a) * ratio) for a, b in zip(rgb(first), rgb(last))).hex()


def spectrum(stops):
    def sample(x):
        at = x * (len(stops) - 1)
        idx = min(int(at), len(stops) - 2)
        return mix(stops[idx], stops[idx + 1], at - idx)

    return [sample((x + w / 2 - 0.5 + y * 0.6) / 19.6) for _, x, y, w in KEYS]


PRESETS = {
    "Северное сияние": spectrum(["#4affbb", "#2ca8ff", "#5c47fc", "#f49dff"]),
    "Закат": spectrum(["#ffc857", "#ff5534", "#ef307e", "#8735fb"]),
    "Лагуна": spectrum(["#0860ff", "#00e6ff", "#2bf5a5"]),
    "Сакура": spectrum(["#ff6081", "#ffb9cf", "#ae80ff"]),
    "Аркада": initial(),
    "Спектр": spectrum(["#ff405f", "#ffb833", "#cdff41", "#14efcd", "#4774ff", "#c548ff"]),
    "Лёд": ["#ccedff"] * 81,
    "Тишина": ["#000000"] * 81,
}
GROUPS = {
    "WASD": {32, 46, 47, 48},
    "Стрелки": {71, 78, 79, 80},
    "F1–F12": set(range(1, 13)),
    "Цифры": set(range(16, 26)),
    "Все": set(range(81)),
}
