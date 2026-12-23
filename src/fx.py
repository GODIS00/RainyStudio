"""PC lighting effects: computed here, streamed to the keyboard frame by frame.

Every effect is a small class with a list of parameters (what the settings
card shows) and render(ctx) -> 81 (r, g, b) colours. Effects may keep state
(fire, snake, ripples...) and get real time steps, key presses polled from
Windows and the loudness of the sound playing on the PC.
"""

import colorsys
import ctypes
import math
import os
import random
import threading
import time
import warnings
from collections import deque

from profiles import KEYS

TAU = math.tau
N = len(KEYS)
WIDTH = max(x + w for _, x, _, w in KEYS)
HEIGHT = max(y for _, _, y, _ in KEYS) + 1
CX = [x + w / 2 for _, x, _, w in KEYS]
CY = [y + 0.5 for _, _, y, _ in KEYS]
NX = [c / WIDTH for c in CX]
NY = [c / HEIGHT for c in CY]
ROW = [round(y) for _, _, y, _ in KEYS]
ROWS = max(ROW) + 1
MIDX, MIDY = WIDTH / 2, HEIGHT / 2
DX = [c - MIDX for c in CX]
DY = [(c - MIDY) * 1.25 for c in CY]
ANG = [math.atan2(dy, dx) for dx, dy in zip(DX, DY)]
RAD = [math.hypot(dx, dy) for dx, dy in zip(DX, DY)]
MAXR = max(RAD)
COLS = int(math.ceil(WIDTH))

# Grid cells (row, column) each key covers, for the grid games.
CELL_KEY = {}
KEY_CELLS = []
for _i, (_, _x, _y, _w) in enumerate(KEYS):
    cols = range(int(_x + 0.5), int(_x + _w - 0.5) + 1) if _w > 1.5 else [int(CX[_i])]
    cells = []
    for _c in cols:
        if (ROW[_i], _c) not in CELL_KEY:
            CELL_KEY[(ROW[_i], _c)] = _i
            cells.append((ROW[_i], _c))
    KEY_CELLS.append(cells)
CELLS = list(CELL_KEY)

BLACK = (0.0, 0.0, 0.0)


# -- colour helpers --------------------------------------------------------------
def rgb(hex_colour):
    h = hex_colour.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def pal(stops, p, cyclic=True):
    """Colour at p along the stops: cyclic wraps back to the first colour."""
    n = len(stops)
    if n == 1:
        return stops[0]
    if cyclic:
        pos = (p % 1.0) * n
        i = int(pos)
        a, b = stops[i % n], stops[(i + 1) % n]
    else:
        pos = min(1.0, max(0.0, p)) * (n - 1)
        i = min(int(pos), n - 2)
        a, b = stops[i], stops[i + 1]
    f = pos - i
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f)


def mul(c, k):
    return (c[0] * k, c[1] * k, c[2] * k)


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mix(a, b, f):
    return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f)


def brighter(a, b):
    return (max(a[0], b[0]), max(a[1], b[1]), max(a[2], b[2]))


def hsv(h, s=1.0, v=1.0):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return (r * 255, g * 255, b * 255)


def decay(dt, tau):
    return math.exp(-dt / max(1e-3, tau))


# -- parameters ------------------------------------------------------------------
class P:
    """One setting of an effect: slider (int lo..hi), toggle, or choice."""

    def __init__(self, key, label, kind, default, lo=0, hi=10, options=None, unit=""):
        self.key, self.label, self.kind, self.default = key, label, kind, default
        self.lo, self.hi, self.options, self.unit = lo, hi, options or [], unit

    def check(self, value):
        try:
            if self.kind == "slider":
                return max(self.lo, min(self.hi, int(value)))
            if self.kind == "toggle":
                return bool(value)
            if self.kind == "choice":
                return int(value) % len(self.options)
        except (TypeError, ValueError):
            pass
        return self.default


def speed(default=5):
    return P("speed", "Скорость", "slider", default, 1, 10)


def size(default=5, label="Размер"):
    return P("size", label, "slider", default, 1, 10)


def density(default=5):
    return P("density", "Плотность", "slider", default, 1, 10)


def trail(default=5):
    return P("trail", "Шлейф", "slider", default, 1, 10)


def background(default=0):
    return P("bg", "Фон", "slider", default, 0, 30, unit="%")


COLOR_MODES = ["Палитра по кругу", "Случайный", "Радуга", "По месту"]


class Ctx:
    __slots__ = ("t", "dt", "u", "p", "stops", "presses", "audio", "drawing", "stats")


# -- effects ---------------------------------------------------------------------
FLOW, LIVE, KEYS_GROUP, MUSIC, SYSTEM = (
    "С ПК · ПЕРЕЛИВЫ",
    "С ПК · ЖИВЫЕ",
    "С ПК · НА НАЖАТИЯ",
    "С ПК · МУЗЫКА",
    "С ПК · СИСТЕМА",
)
GROUPS = [FLOW, LIVE, KEYS_GROUP, MUSIC, SYSTEM]


class Effect:
    id = ""
    name = ""
    group = FLOW
    desc = ""
    palette = None  # default colours, or None when the effect picks its own
    params = []
    reactive = False  # needs key presses
    audio = False  # needs the PC sound
    sharp = False  # hard flashes: the keyboard must not glide between frames

    def __init__(self):
        self.reset()

    def reset(self):
        self.buf = [BLACK] * N

    def fade(self, k):
        self.buf = [mul(c, k) for c in self.buf]

    def render(self, c):
        return [BLACK] * N


def pick_colour(c, mode, i, counter):
    """Colour for a new light: palette in turn, random, rainbow or by place."""
    if mode == 0:
        return c.stops[counter % len(c.stops)]
    if mode == 1:
        return random.choice(c.stops)
    if mode == 2:
        return hsv(counter * 0.085)
    return pal(c.stops, NX[i], False)


# ---- flows ---------------------------------------------------------------------
class Gradient(Effect):
    id, name = "gradient", "Свой градиент"
    desc = "Твои цвета плывут полосами, волнами, кругами или мерцают."
    palette = ["#00c6ff", "#7b2fff", "#ff2bd6"]
    params = [
        P("pattern", "Рисунок", "choice", 0, options=["Полосы", "Волна", "Круги", "Перелив", "Мерцание", "Статично"]),
        speed(),
        P("angle", "Направление", "slider", 0, 0, 359, unit="°"),
        P("size", "Размер", "slider", 2, 1, 8),
        P("reverse", "В обратную сторону", "toggle", False),
    ]

    def render(self, c):
        p, stops = c.p, c.stops
        shift = c.u * 0.22 * (-1 if p["reverse"] else 1)
        a = math.radians(p["angle"])
        ca, sa = math.cos(a), math.sin(a)
        scale = p["size"] * 0.5
        pattern = p["pattern"]
        out = []
        for i in range(N):
            cx, cy = CX[i] - 8.2, CY[i] - 3.15
            proj = (cx * ca + cy * sa) / 16.4 + 0.5
            if pattern == 0:
                col = pal(stops, proj * scale - shift)
            elif pattern == 1:
                col = pal(stops, 0.5 + 0.5 * math.sin(TAU * (proj * scale - shift)), False)
            elif pattern == 2:
                col = pal(stops, math.hypot(cx, cy) / 9 * scale - shift)
            elif pattern == 3:
                col = pal(stops, shift * 0.6)
            elif pattern == 4:
                phase = (i * 0.6180339) % 1
                k = max(0.0, math.sin(TAU * (c.u * 0.35 + phase))) ** 6
                col = mul(pal(stops, phase + proj * 0.3), 0.12 + 0.88 * k)
            else:
                col = pal(stops, proj * scale, scale > 1)
            out.append(col)
        return out


class Helix(Effect):
    id, name = "helix", "Двойная спираль"
    desc = "Две световые нити переплетаются и меняются цветами на поворотах."
    palette = ["#00ffd0", "#368aff", "#ff308c", "#ffad54"]
    params = [
        speed(4), size(4, "Толщина"), P("turns", "Витки", "slider", 2, 1, 4),
        P("reverse", "В обратную сторону", "toggle", False),
    ]

    def render(self, c):
        turn = c.u * (0.32 if c.p["reverse"] else -0.32)
        width = 0.3 + c.p["size"] * 0.09
        out = []
        for x, y in zip(NX, CY):
            phase = TAU * (x * c.p["turns"] + turn)
            offset = (MIDY - 0.6) * math.sin(phase)
            depth = 0.23 * math.cos(phase)
            hue = x * 0.45 + c.u * 0.09
            a = math.exp(-((y - MIDY - offset) / width) ** 2)
            b = math.exp(-((y - MIDY + offset) / width) ** 2)
            out.append(brighter(mul(pal(c.stops, hue), a * (0.77 + depth)),
                                mul(pal(c.stops, hue + 0.5), b * (0.77 - depth))))
        return out


class Shallows(Effect):
    id, name = "shallows", "Блики воды"
    desc = "Тонкие полосы света пересекаются и вспыхивают, как на дне бассейна."
    palette = ["#03104c", "#0066ca", "#00eaca", "#dfffff"]
    params = [speed(4), size(5, "Масштаб"), P("light", "Блики", "slider", 6, 1, 10)]

    def render(self, c):
        scale = 2.6 / (1.3 + c.p["size"] * 0.5)
        t = c.u
        out = []
        for x, y in zip(CX, CY):
            x, y = x * scale, y * scale
            a = math.sin(x + 0.9 * t + 1.4 * math.cos(0.9 * y - t))
            b = math.sin(y - 0.7 * t + 1.2 * math.cos(x + 0.5 * t))
            ridge = math.exp(-5 * a * a) + math.exp(-5 * b * b)
            glow = min(1.0, 0.14 + (0.18 + c.p["light"] * 0.045) * ridge)
            out.append(mul(pal(c.stops, glow, False), 0.24 + 0.76 * glow))
        return out


class Rainbow(Effect):
    id, name = "rainbow", "Радуга"
    desc = "Все цвета радуги: полосами, кругами, вихрем или всей клавиатурой сразу."
    params = [
        P("style", "Рисунок", "choice", 0, options=["Полосы", "Круги", "Вихрь", "Вся сразу"]),
        speed(),
        P("angle", "Направление", "slider", 0, 0, 359, unit="°"),
        size(3),
        P("sat", "Насыщенность", "slider", 100, 20, 100, unit="%"),
        P("reverse", "В обратную сторону", "toggle", False),
    ]

    def render(self, c):
        p = c.p
        shift = c.u * 0.2 * (-1 if p["reverse"] else 1)
        a = math.radians(p["angle"])
        ca, sa = math.cos(a), math.sin(a)
        k = p["size"] / 5
        s = p["sat"] / 100
        out = []
        for i in range(N):
            if p["style"] == 0:
                v = ((DX[i] * ca + DY[i] * sa) / WIDTH) * k - shift
            elif p["style"] == 1:
                v = RAD[i] / MAXR * k - shift
            elif p["style"] == 2:
                v = ANG[i] / TAU + RAD[i] / MAXR * k * 0.5 - shift
            else:
                v = -shift * 0.5
            out.append(hsv(v, s))
        return out


class Breath(Effect):
    id, name = "breath", "Дыхание раскраски"
    desc = "Твоя раскраска со вкладки «Раскраска» плавно дышит или бьётся, как сердце."
    params = [
        P("shape", "Ритм", "choice", 0, options=["Плавно", "Сердцебиение", "Мигание"]),
        speed(4),
        P("depth", "Глубина", "slider", 75, 10, 100, unit="%"),
    ]

    def render(self, c):
        p = c.p
        ph = c.u * 0.35
        if p["shape"] == 0:
            k = 0.5 + 0.5 * math.sin(TAU * ph)
        elif p["shape"] == 1:
            k = heartbeat(ph)
        else:
            k = 1.0 if ph % 1 < 0.5 else 0.0
        level = 1 - p["depth"] / 100 * (1 - k)
        return [mul(col, level) for col in c.drawing]


def heartbeat(ph):
    f = ph % 1
    d1 = min(f, 1 - f)
    return min(1.0, math.exp(-((d1 / 0.06) ** 2)) + 0.65 * math.exp(-(((f - 0.24) / 0.07) ** 2)))


class Aurora(Effect):
    id, name = "aurora", "Северное сияние"
    desc = "Переливающиеся ленты сияния бегут по клавиатуре."
    palette = ["#00ff9d", "#00c3ff", "#6a3cff", "#ff3cac"]
    params = [speed(4), size(5, "Волнистость"), P("glow", "Ширина ленты", "slider", 5, 1, 10), background(6)]

    def render(self, c):
        u, p, stops = c.u, c.p, c.stops
        k = p["size"] / 5
        width = 0.012 * p["glow"]
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            x, y = NX[i], NY[i]
            line = 0.48 + 0.22 * math.sin(x * 3.1 * k + u * 0.7) + 0.12 * math.sin(x * 7.3 * k - u * 1.1 + 1.7)
            line2 = 0.55 + 0.25 * math.sin(x * 2.3 * k - u * 0.5 + 2.4)
            d1, d2 = y - line, y - line2
            b = math.exp(-(d1 * d1) / width) + 0.6 * math.exp(-(d2 * d2) / (width * 1.6))
            shimmer = 0.75 + 0.25 * math.sin(x * 23 + u * 3.1)
            col = pal(stops, x * 0.6 + u * 0.05 + 0.3 * math.sin(u * 0.3 + x * 2))
            out.append(add(mul(col, min(1.0, b) * shimmer), mul(stops[0], bg)))
        return out


class Plasma(Effect):
    id, name = "plasma", "Плазма"
    desc = "Классическая демосценовая плазма: цвета кипят и смешиваются."
    palette = ["#ff2bd6", "#7b2fff", "#00e5ff", "#00ff9c"]
    params = [speed(4), size(5, "Масштаб")]

    def render(self, c):
        u = c.u
        f = 1.6 / (c.p["size"] / 5)
        ox, oy = 4 * math.sin(u * 0.3), 1.5 * math.cos(u * 0.37)
        out = []
        for i in range(N):
            x, y = CX[i] / (2.2 * f), CY[i] / (1.4 * f)
            v = (
                math.sin(x + u)
                + math.sin(y * 1.3 - u * 1.2)
                + math.sin((x + y) * 0.7 + u * 0.7)
                + math.sin(math.hypot(CX[i] - MIDX - ox, CY[i] - MIDY - oy) / f + u)
            )
            out.append(pal(c.stops, v / 8 + u * 0.05))
        return out


class Spiral(Effect):
    id, name = "spiral", "Спираль"
    desc = "Закрученные рукава цвета вращаются вокруг центра."
    palette = ["#ff8a1f", "#ff3d7f", "#b23cff", "#3d7bff"]
    params = [
        speed(),
        P("arms", "Рукава", "slider", 2, 1, 6),
        P("twist", "Закрутка", "slider", 4, 0, 10),
        P("reverse", "Против часовой", "toggle", False),
    ]

    def render(self, c):
        p = c.p
        d = -1 if p["reverse"] else 1
        return [
            pal(c.stops, ANG[i] / TAU * p["arms"] + RAD[i] * p["twist"] * 0.04 - c.u * 0.25 * d)
            for i in range(N)
        ]


class Radar(Effect):
    id, name = "radar", "Радар"
    desc = "Луч радара обходит клавиатуру и подсвечивает цели."
    palette = ["#00ff9c", "#00e0ff"]
    params = [speed(4), trail(5), P("rings", "Сетка колец", "toggle", True), P("targets", "Цели", "toggle", True)]

    def reset(self):
        super().reset()
        self.targets = random.sample(range(N), 4)
        self.lap = 0

    def render(self, c):
        p = c.p
        beam = c.u * 1.6
        lap = int(beam / TAU)
        if lap != self.lap:
            self.lap = lap
            self.targets = random.sample(range(N), 4)
        beam %= TAU
        k = 6 / p["trail"]
        out = []
        for i in range(N):
            d = (beam - ANG[i]) % TAU
            b = math.exp(-d * k)
            col = mul(pal(c.stops, RAD[i] / MAXR, False), b)
            if p["rings"] and abs((RAD[i] % 2.6) - 1.3) < 0.3:
                col = add(col, mul(c.stops[0], 0.07))
            if p["targets"] and i in self.targets:
                col = brighter(col, mul((255, 255, 255), math.exp(-d * 0.9)))
            out.append(col)
        return out


class Scanner(Effect):
    id, name = "scanner", "Сканер"
    desc = "Полоса света мечется туда-обратно и оставляет шлейф."
    palette = ["#ff1744", "#ff7a1a"]
    params = [
        P("dir", "Направление", "choice", 0, options=["Горизонтально", "Вертикально"]),
        speed(),
        P("width", "Ширина", "slider", 3, 1, 10),
        P("trail", "Шлейф", "slider", 5, 0, 10),
    ]

    def render(self, c):
        p = c.p
        pos = 0.5 - 0.5 * math.cos(c.u * 1.4)
        coord = NX if p["dir"] == 0 else NY
        half = 0.02 + 0.025 * p["width"] * (1 if p["dir"] == 0 else 2.2)
        k = decay(c.dt, 0.02 + p["trail"] * 0.07)
        col = pal(c.stops, pos, False)
        out = []
        for i in range(N):
            head = max(0.0, 1 - abs(coord[i] - pos) / half)
            self.buf[i] = brighter(mul(self.buf[i], k), mul(col, head))
            out.append(self.buf[i])
        return out


class Heart(Effect):
    id, name = "heart", "Пульс"
    desc = "Сердцебиение: двойной удар расходится от центра."
    palette = ["#ff1e56", "#ff7aa2"]
    params = [
        P("bpm", "Ударов в минуту", "slider", 72, 40, 180),
        P("wave", "Волной от центра", "toggle", True),
        background(8),
    ]

    def reset(self):
        super().reset()
        self.ph = 0.0

    def render(self, c):
        p = c.p
        self.ph += c.dt * p["bpm"] / 60
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            delay = RAD[i] * 0.035 if p["wave"] else 0
            b = bg + (1 - bg) * heartbeat(self.ph - delay)
            out.append(mul(pal(c.stops, RAD[i] / MAXR, False), b))
        return out


class Strobe(Effect):
    id, name = "strobe", "Стробоскоп"
    sharp = True
    desc = "Вспышки всей клавиатурой. Осторожно: яркое мигание."
    palette = ["#ffffff"]
    params = [
        P("hz", "Частота", "slider", 4, 1, 15, unit=" Гц"),
        P("duty", "Длина вспышки", "slider", 20, 5, 60, unit="%"),
        P("cycle", "Цвета по кругу", "toggle", False),
    ]

    def reset(self):
        super().reset()
        self.ph = 0.0

    def render(self, c):
        p = c.p
        self.ph += c.dt * p["hz"]
        on = self.ph % 1 < p["duty"] / 100
        col = c.stops[int(self.ph) % len(c.stops)] if p["cycle"] else c.stops[0]
        return [col if on else BLACK] * N


class Police(Effect):
    id, name = "police", "Мигалка"
    sharp = True
    desc = "Спецсигнал: двойные вспышки двух цветов."
    palette = ["#ff0030", "#0050ff"]
    params = [
        P("style", "Рисунок", "choice", 0, options=["Половинки", "Ряды", "По кругу"]),
        speed(5),
    ]

    def render(self, c):
        f = (c.u * 0.6) % 1
        a_on = f < 0.1 or 0.15 <= f < 0.25
        b_on = 0.5 <= f < 0.6 or 0.65 <= f < 0.75
        stops = c.stops
        ca, cb = stops[0], stops[1 % len(stops)]
        out = []
        for i in range(N):
            if c.p["style"] == 0:
                side = NX[i] < 0.5
            elif c.p["style"] == 1:
                side = ROW[i] % 2 == 0
            else:
                side = ((ANG[i] + c.u * 2) % TAU) < math.pi
            out.append(ca if side and a_on else cb if not side and b_on else BLACK)
        return out


# ---- living ----------------------------------------------------------------------
class Fire(Effect):
    id, name, group = "fire", "Огонь", LIVE
    desc = "Языки пламени поднимаются от пробела вверх."
    palette = ["#ff0000", "#ff6a00", "#ffc800", "#fff3b0"]
    params = [speed(5), P("height", "Высота", "slider", 5, 1, 10)]
    GW, GH = 34, ROWS + 1

    def reset(self):
        super().reset()
        self.heat = [[0.0] * self.GW for _ in range(self.GH)]
        self.acc = 0.0

    def step(self, height):
        h, gw, gh = self.heat, self.GW, self.GH
        cool = 0.26 - height * 0.02
        for x in range(gw):
            h[gh - 1][x] = random.uniform(0.55, 1.0) if random.random() < 0.65 else h[gh - 1][x] * 0.6
        for y in range(gh - 1):
            below, row = h[y + 1], h[y]
            under = h[y + 2] if y + 2 < gh else below
            for x in range(gw):
                v = (below[x - 1] + below[x] * 2 + below[(x + 1) % gw] + under[x]) / 5
                row[x] = max(0.0, v - cool * random.uniform(0.4, 1.2))

    def render(self, c):
        self.acc += c.dt * 18 * c.p["speed"] / 5
        while self.acc >= 1:
            self.acc -= 1
            self.step(c.p["height"])
        out = []
        for i, (_, x, _, w) in enumerate(KEYS):
            row = self.heat[ROW[i]]
            a = int(x * 2)
            b = max(a + 1, int((x + w) * 2))
            v = max(row[a % self.GW : b] or [0.0])
            out.append(mul(pal(c.stops, v * 1.15, False), min(1.0, v * 2.2)))
        return out


class Matrix(Effect):
    id, name, group = "matrix", "Матрица", LIVE
    desc = "Цифровой дождь: светлые капли падают столбцами и тянут хвост."
    palette = ["#00ff41", "#d4ffd4"]
    params = [speed(5), density(5), trail(5)]

    def reset(self):
        super().reset()
        self.drops = [random.uniform(-12, 0) for _ in range(COLS)]
        self.speeds = [random.uniform(0.6, 1.4) for _ in range(COLS)]
        self.last = [None] * COLS

    def render(self, c):
        p = c.p
        trail_col = c.stops[0]
        head_col = c.stops[-1]
        self.fade(decay(c.dt, 0.08 + p["trail"] * 0.1))
        heads = set()
        for col in range(COLS):
            self.drops[col] += c.dt * self.speeds[col] * 7 * p["speed"] / 5
            y = self.drops[col]
            row = int(y)
            if 0 <= row < ROWS:
                key = CELL_KEY.get((row, col))
                if key is not None:
                    self.buf[key] = trail_col
                    heads.add(key)
            elif y > ROWS + 1:
                self.drops[col] = -random.uniform(0, 26 - 2.2 * p["density"])
                self.speeds[col] = random.uniform(0.6, 1.4)
        return [head_col if i in heads else self.buf[i] for i in range(N)]


class Ripples(Effect):
    id, name, group = "ripples", "Капли", LIVE
    desc = "Капли падают на клавиатуру, и от каждой расходятся круги."
    palette = ["#00c6ff", "#0072ff", "#00ffd5"]
    params = [speed(5), density(5), size(5, "Размер кругов"), background(4)]

    def reset(self):
        super().reset()
        self.drops = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        if random.random() < c.dt * p["density"] * 0.35 * s:
            self.drops.append([random.uniform(0, WIDTH), random.uniform(0, HEIGHT), 0.0, random.choice(c.stops)])
        maxr = 1.5 + p["size"] * 0.9
        alive = []
        for d in self.drops:
            d[2] += c.dt * 5 * s
            if d[2] < maxr:
                alive.append(d)
        self.drops = alive
        base = mul(c.stops[0], p["bg"] / 100)
        out = []
        for i in range(N):
            col = base
            for x, y, r, dc in self.drops:
                dist = math.hypot(CX[i] - x, (CY[i] - y) * 1.1)
                b = math.exp(-(((dist - r) / 0.6) ** 2)) * (1 - r / maxr)
                if b > 0.01:
                    col = add(col, mul(dc, b))
            out.append(col)
        return out


class Stars(Effect):
    id, name, group = "stars", "Звёздное небо", LIVE
    desc = "Звёзды тихо загораются и гаснут на тёмном небе."
    palette = ["#ffffff", "#9fe7ff", "#c3a6ff"]
    params = [speed(4), density(5), background(6)]

    def reset(self):
        super().reset()
        self.age = [None] * N
        self.col = [BLACK] * N

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        sky = mul(c.stops[-1], p["bg"] / 100)
        out = []
        for i in range(N):
            if self.age[i] is None:
                if random.random() < c.dt * p["density"] * 0.04 * s:
                    self.age[i] = 0.0
                    self.col[i] = random.choice(c.stops)
                out.append(sky)
                continue
            self.age[i] += c.dt * s * 0.6
            if self.age[i] >= 1:
                self.age[i] = None
                out.append(sky)
                continue
            b = math.sin(math.pi * self.age[i]) ** 2
            out.append(brighter(sky, mul(self.col[i], b)))
        return out


class Confetti(Effect):
    id, name, group = "confetti", "Конфетти", LIVE
    desc = "Клавиши вспыхивают случайными цветами и тают."
    palette = ["#ff9ad5", "#c3a6ff", "#9ae6ff", "#ffe08a"]
    params = [speed(5), density(6), P("rainbow", "Все цвета радуги", "toggle", False)]

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        self.fade(decay(c.dt, 0.9 / s))
        for _ in range(8):
            if random.random() < c.dt * p["density"] * 1.6 * s:
                i = random.randrange(N)
                self.buf[i] = hsv(random.random()) if p["rainbow"] else random.choice(c.stops)
        return list(self.buf)


class Comets(Effect):
    id, name, group = "comets", "Кометы", LIVE
    desc = "Кометы пролетают через клавиатуру и тянут за собой хвост."
    palette = ["#ffffff", "#00e5ff", "#7b2fff"]
    params = [speed(5), density(4), P("angle", "Направление", "slider", 20, 0, 359, unit="°"), trail(5)]

    def reset(self):
        super().reset()
        self.comets = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        a = math.radians(p["angle"])
        vx, vy = math.cos(a), math.sin(a)
        if random.random() < c.dt * p["density"] * 0.5 * s or not self.comets:
            lane = random.uniform(-9, 9)
            self.comets.append(
                [MIDX - vx * 11 - vy * lane, MIDY - vy * 11 + vx * lane, random.choice(c.stops)]
            )
        self.fade(decay(c.dt, 0.05 + p["trail"] * 0.06))
        alive = []
        for cm in self.comets:
            cm[0] += vx * c.dt * 11 * s
            cm[1] += vy * c.dt * 11 * s
            if abs(cm[0] - MIDX) < 13 and abs(cm[1] - MIDY) < 13:
                alive.append(cm)
                for i in range(N):
                    d = math.hypot(CX[i] - cm[0], CY[i] - cm[1])
                    if d < 0.9:
                        self.buf[i] = brighter(self.buf[i], mul(cm[2], 1 - d / 0.9))
        self.comets = alive
        return list(self.buf)


class Fireworks(Effect):
    id, name, group = "fireworks", "Фейерверк", LIVE
    desc = "Ракеты взлетают и рассыпаются искрами."
    palette = ["#ff3d7f", "#ffd23f", "#3d7bff", "#2ee6a6"]
    params = [speed(5), density(5), trail(4)]

    def reset(self):
        super().reset()
        self.rockets = []
        self.sparks = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        dt = c.dt * s
        if random.random() < c.dt * p["density"] * 0.22 * s or not (self.rockets or self.sparks):
            self.rockets.append([random.uniform(2, WIDTH - 2), HEIGHT + 0.5, random.uniform(0.3, 2.6), random.choice(c.stops)])
        self.fade(decay(c.dt, 0.04 + p["trail"] * 0.05))
        rockets = []
        for r in self.rockets:
            r[1] -= dt * 9
            if r[1] <= r[2]:
                for k in range(14):
                    ang = TAU * k / 14 + random.uniform(-0.1, 0.1)
                    v = random.uniform(3.5, 6)
                    self.sparks.append([r[0], r[1], math.cos(ang) * v, math.sin(ang) * v * 0.7, 1.0, r[3]])
            else:
                rockets.append(r)
                self.light(r[0], r[1], (255, 200, 140), 0.7)
        self.rockets = rockets
        sparks = []
        for sp in self.sparks:
            sp[0] += sp[2] * dt
            sp[1] += sp[3] * dt
            sp[3] += 6 * dt
            sp[4] -= dt * 0.9
            if sp[4] > 0:
                sparks.append(sp)
                self.light(sp[0], sp[1], mul(sp[5], sp[4]), 0.75)
        self.sparks = sparks
        return list(self.buf)

    def light(self, x, y, col, radius):
        for i in range(N):
            d = math.hypot(CX[i] - x, CY[i] - y)
            if d < radius:
                self.buf[i] = brighter(self.buf[i], mul(col, 1 - d / radius))


class Lava(Effect):
    id, name, group = "lava", "Лава-лампа", LIVE
    desc = "Мягкие капли лавы медленно плавают и сливаются."
    palette = ["#ff2200", "#ff8800", "#ffd000"]
    params = [speed(3), P("count", "Капель", "slider", 4, 2, 8), size(5), background(10)]

    def reset(self):
        super().reset()
        self.seeds = [(random.uniform(0.2, 0.6), random.uniform(0.25, 0.7), random.uniform(0, TAU), random.uniform(0, TAU)) for _ in range(8)]

    def render(self, c):
        p = c.p
        rr = (0.7 + p["size"] * 0.22) ** 2
        blobs = []
        for fx_, fy, px, py in self.seeds[: p["count"]]:
            blobs.append((MIDX + (WIDTH / 2 - 1) * math.sin(c.u * fx_ + px), MIDY + (HEIGHT / 2 - 0.5) * math.sin(c.u * fy + py)))
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            f = sum(rr / ((CX[i] - x) ** 2 + ((CY[i] - y) * 1.3) ** 2 + 0.05) for x, y in blobs)
            if f >= 1:
                out.append(pal(c.stops, min(1.0, (f - 1) * 0.4), False))
            else:
                out.append(mul(c.stops[0], max(bg, f ** 3 * 0.5)))
        return out


class Bounce(Effect):
    id, name = "bounce", "Прыгучие огни"
    group = LIVE
    desc = "Цветные огни скачут по клавишам. При каждом отскоке вспыхивает нижний ряд."
    palette = ["#ff415c", "#ffcb35", "#37ffc6", "#9d63ff"]
    params = [speed(4), P("count", "Огни", "slider", 4, 1, 8), size(5, "Свечение")]

    def render(self, c):
        count = c.p["count"]
        width = 0.42 + 0.09 * c.p["size"]
        out = [BLACK] * N
        for n in range(count):
            phase = (c.u * (0.82 + n * 0.049) + n * 0.37) % 1
            path = (c.u * (0.19 + n * 0.013) + 2 * n / count) % 2
            x = 0.6 + (WIDTH - 1.2) * (1 - abs(path - 1))
            y = HEIGHT - 0.5 - (HEIGHT - 1.2) * 4 * phase * (1 - phase)
            colour = pal(c.stops, n / count + c.u * 0.05)
            for i in range(N):
                dx = CX[i] - x
                glow = math.exp(-(dx * dx + (CY[i] - y) ** 2) / width ** 2)
                if ROW[i] == ROWS - 1:
                    glow = max(glow, math.exp(-phase * 11 - (dx / 2.5) ** 2))
                out[i] = brighter(out[i], mul(colour, glow))
        return out


class Snake(Effect):
    id, name, group = "snake", "Змейка", LIVE
    desc = "Змейка сама ползает по клавишам, ест еду и растёт."
    palette = ["#00ff9c", "#00b3ff"]
    params = [speed(5), P("food", "Цвет еды", "choice", 0, options=["Красная", "Жёлтая", "Белая"])]
    FOOD = [(255, 40, 70), (255, 210, 60), (255, 255, 255)]

    def reset(self):
        super().reset()
        start = random.choice(CELLS)
        self.body = deque([start])
        self.food = self.new_food()
        self.acc = 0.0
        self.dead = 0.0

    def new_food(self):
        free = [c for c in CELLS if c not in self.body]
        return random.choice(free) if free else None

    def neighbours(self, cell):
        r, c = cell
        for d in ((0, 1), (1, 0), (0, -1), (-1, 0)):
            n = (r + d[0], c + d[1])
            if n in CELL_KEY:
                yield n

    def move(self):
        body = set(self.body)
        head = self.body[0]
        # Breadth-first path to the food through free cells.
        prev = {head: None}
        queue = deque([head])
        while queue:
            cur = queue.popleft()
            if cur == self.food:
                break
            for n in self.neighbours(cur):
                if n not in prev and (n not in body or n == self.body[-1]):
                    prev[n] = cur
                    queue.append(n)
        step = None
        if self.food in prev:
            step = self.food
            while prev[step] != head:
                step = prev[step]
        else:
            options = [n for n in self.neighbours(head) if n not in body]
            step = random.choice(options) if options else None
        if step is None or len(self.body) > 36:
            self.dead = 1.0
            return
        self.body.appendleft(step)
        if step == self.food:
            self.food = self.new_food()
        else:
            self.body.pop()

    def render(self, c):
        if self.dead > 0:
            self.dead -= c.dt
            k = 1.0 if int(self.dead * 8) % 2 else 0.2
            if self.dead <= 0:
                self.reset()
            colours = {CELL_KEY[cell]: mul((255, 60, 60), k) for cell in self.body}
            return [colours.get(i, BLACK) for i in range(N)]
        self.acc += c.dt * 7 * c.p["speed"] / 5
        while self.acc >= 1 and self.dead <= 0:
            self.acc -= 1
            self.move()
        out = [BLACK] * N
        n = len(self.body)
        for k, cell in enumerate(reversed(self.body)):
            out[CELL_KEY[cell]] = pal(c.stops, 1 - k / max(1, n - 1), False) if n > 1 else c.stops[0]
        if self.food is not None:
            blink = 0.55 + 0.45 * math.sin(c.t * 9)
            out[CELL_KEY[self.food]] = mul(self.FOOD[c.p["food"]], blink)
        return out


class Life(Effect):
    id, name, group = "life", "Игра «Жизнь»", LIVE
    desc = "Клеточный автомат Конвея: клетки рождаются и умирают по правилам."
    palette = ["#00e5ff", "#7b2fff", "#ff2bd6"]
    params = [speed(4), density(4)]

    def reset(self, fill=0.35):
        super().reset()
        self.alive = {c: 0 for c in CELLS if random.random() < fill}
        self.acc = 0.0
        self.seen = deque(maxlen=8)
        self.gen = 0

    def step(self, fill):
        counts = {}
        for r, c in self.alive:
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if dr or dc:
                        n = (r + dr, c + dc)
                        if n in CELL_KEY:
                            counts[n] = counts.get(n, 0) + 1
        new = {}
        for cell, n in counts.items():
            if n == 3 or (n == 2 and cell in self.alive):
                new[cell] = self.alive.get(cell, -1) + 1
        state = frozenset(new)
        self.gen += 1
        if not new or state in self.seen or self.gen > 160:
            self.reset(fill)
            return
        self.seen.append(state)
        self.alive = new

    def render(self, c):
        fill = 0.15 + c.p["density"] * 0.045
        self.acc += c.dt * 3 * c.p["speed"] / 5
        while self.acc >= 1:
            self.acc -= 1
            self.step(fill)
        k = 1 - decay(c.dt, 0.12)
        out = []
        for i in range(N):
            ages = [self.alive[cell] for cell in KEY_CELLS[i] if cell in self.alive]
            target = pal(c.stops, min(1.0, max(ages) / 8), False) if ages else BLACK
            self.buf[i] = mix(self.buf[i], target, k)
            out.append(self.buf[i])
        return out


class Glitch(Effect):
    id, name, group = "glitch", "Глитч", LIVE
    sharp = True
    desc = "Цифровые помехи: блоки клавиш дёргаются и меняют цвет."
    palette = ["#00f0ff", "#ff00e6", "#fffb00"]
    params = [speed(6), P("power", "Сила помех", "slider", 5, 1, 10), background(12)]

    def reset(self):
        super().reset()
        self.blocks = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        if random.random() < c.dt * p["power"] * 2.2 * s:
            x0 = random.uniform(0, WIDTH - 2)
            r0 = random.randrange(ROWS)
            self.blocks.append([x0, x0 + random.uniform(1, 6), r0, r0 + random.randrange(1, 3), random.uniform(0.05, 0.25), random.choice(c.stops)])
        blocks = []
        for b in self.blocks:
            b[4] -= c.dt
            if b[4] > 0:
                blocks.append(b)
        self.blocks = blocks
        bg = p["bg"] / 100
        jitter = int(c.u * 9) % 7 == 0
        out = []
        for i in range(N):
            col = mul(pal(c.stops, NX[i] + (0.3 if jitter and ROW[i] % 2 else 0)), bg)
            for x0, x1, r0, r1, _, bc in self.blocks:
                if x0 <= CX[i] <= x1 and r0 <= ROW[i] < r1:
                    col = bc
            out.append(col)
        return out


# ---- reacting to key presses ---------------------------------------------------
class Reactive(Effect):
    group = KEYS_GROUP
    reactive = True

    def reset(self):
        super().reset()
        self.counter = 0


class SplitBeam(Reactive):
    id, name = "split_beam", "Разряд"
    desc = "От нажатой клавиши в обе стороны бегут два луча с цветным шлейфом."
    palette = ["#efffff", "#23ebff", "#7243ff", "#fb158a"]
    params = [speed(), trail(5), background(3)]

    def reset(self):
        super().reset()
        self.beams = deque(maxlen=24)

    def render(self, c):
        length = 1.5 + c.p["trail"] * 0.85
        self.beams.extend((i, c.u) for i in c.presses)
        while self.beams and (c.u - self.beams[0][1]) * 12 > WIDTH + length:
            self.beams.popleft()
        out = [mul(pal(c.stops, x, False), c.p["bg"] / 100) for x in NX]
        for origin, start in self.beams:
            distance = (c.u - start) * 12
            for i in range(N):
                if ROW[i] != ROW[origin]:
                    continue
                behind = distance - abs(CX[i] - CX[origin])
                if -1 < behind < length:
                    fade = max(0, behind / length)
                    light = min(1, 1 + behind) * (1 - fade)
                    out[i] = brighter(out[i], mul(pal(c.stops, fade, False), light))
        return out


class Splash(Reactive):
    id, name = "splash", "Всплеск"
    desc = "От каждой нажатой клавиши расходится цветная волна."
    palette = ["#ff8a1f", "#ff3d7f", "#b23cff"]
    params = [
        P("mode", "Цвет", "choice", 0, options=COLOR_MODES),
        speed(5),
        size(5, "Размер волны"),
        background(0),
    ]

    def reset(self):
        super().reset()
        self.waves = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        for i in c.presses:
            self.waves.append([CX[i], CY[i], 0.0, pick_colour(c, p["mode"], i, self.counter)])
            self.counter += 1
        maxr = 1.5 + p["size"] * 1.2
        waves = []
        for w in self.waves:
            w[2] += c.dt * 9 * s
            if w[2] < maxr:
                waves.append(w)
        self.waves = waves[-24:]
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            col = mul(pal(c.stops, NX[i] + c.u * 0.05), bg)
            for x, y, r, wc in self.waves:
                d = math.hypot(CX[i] - x, (CY[i] - y) * 1.1)
                b = math.exp(-(((d - r) / 0.7) ** 2)) * (1 - r / maxr)
                if b > 0.01:
                    col = brighter(col, mul(wc, b))
            out.append(col)
        return out


class Trail(Reactive):
    id, name = "trail", "След"
    desc = "Нажатая клавиша вспыхивает и медленно гаснет."
    palette = ["#00e5ff", "#7b2fff", "#ff2bd6"]
    params = [
        P("mode", "Цвет", "choice", 0, options=COLOR_MODES),
        P("fade", "Время затухания", "slider", 5, 1, 10),
        background(0),
    ]

    def render(self, c):
        p = c.p
        self.fade(decay(c.dt, 0.1 + p["fade"] * 0.3))
        for i in c.presses:
            self.buf[i] = pick_colour(c, p["mode"], i, self.counter)
            self.counter += 1
        base = p["bg"] / 100
        return [brighter(self.buf[i], mul(pal(c.stops, NX[i], False), base)) for i in range(N)]


class Cross(Reactive):
    id, name = "cross", "Крест"
    desc = "От нажатой клавиши разбегаются лучи по ряду и по столбцу."
    palette = ["#2ee6a6", "#00e5ff", "#ffd23f"]
    params = [P("mode", "Цвет", "choice", 0, options=COLOR_MODES), speed(5), background(0)]

    def reset(self):
        super().reset()
        self.rays = []

    def render(self, c):
        p = c.p
        s = p["speed"] / 5
        for i in c.presses:
            self.rays.append([CX[i], CY[i], ROW[i], 0.0, pick_colour(c, p["mode"], i, self.counter)])
            self.counter += 1
        rays = []
        for r in self.rays:
            r[3] += c.dt * 12 * s
            if r[3] < 18:
                rays.append(r)
        self.rays = rays[-20:]
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            col = mul(pal(c.stops, NX[i], False), bg)
            for x, y, row, d, rc in self.rays:
                life = 1 - d / 18
                if ROW[i] == row:
                    b = math.exp(-(((abs(CX[i] - x) - d) / 0.8) ** 2)) * life
                elif abs(CX[i] - x) < 0.65:
                    b = math.exp(-(((abs(CY[i] - y) - d * 0.6) / 0.6) ** 2)) * life
                else:
                    continue
                col = brighter(col, mul(rc, b))
            out.append(col)
        return out


class Heatmap(Reactive):
    id, name = "heatmap", "Тепловая карта"
    desc = "Чем чаще жмёшь клавишу, тем горячее её цвет."
    palette = ["#0018ff", "#00e5ff", "#2ee6a6", "#ffd23f", "#ff2d4a"]
    params = [P("memory", "Память", "slider", 5, 1, 10), P("cold", "Подсвечивать нетронутые", "toggle", True)]

    def reset(self):
        super().reset()
        self.heat = [0.0] * N

    def render(self, c):
        p = c.p
        k = decay(c.dt, 10 * 2 ** p["memory"] / 4)
        for i in c.presses:
            self.heat[i] += 1
        self.heat = [h * k for h in self.heat]
        top = max(4.0, max(self.heat))
        out = []
        for i in range(N):
            f = self.heat[i] / top
            if f > 0.02:
                out.append(mul(pal(c.stops, f, False), 0.35 + 0.65 * f))
            else:
                out.append(mul(c.stops[0], 0.18) if p["cold"] else BLACK)
        return out


class Typing(Reactive):
    id, name = "typing", "Радужный набор"
    desc = "Каждое нажатие сдвигает радугу, а нажатая клавиша вспыхивает белым."
    params = [size(4), P("flash", "Вспышка", "toggle", True), P("sat", "Насыщенность", "slider", 100, 20, 100, unit="%")]

    def reset(self):
        super().reset()
        self.offset = 0.0
        self.target = 0.0

    def render(self, c):
        p = c.p
        self.target += len(c.presses) * 0.04
        self.offset += (self.target - self.offset) * (1 - decay(c.dt, 0.15))
        self.fade(decay(c.dt, 0.35))
        if p["flash"]:
            for i in c.presses:
                self.buf[i] = (255, 255, 255)
        k = p["size"] / 5
        s = p["sat"] / 100
        return [brighter(hsv(NX[i] * k - self.offset, s, 0.85), self.buf[i]) for i in range(N)]


# ---- music -------------------------------------------------------------------------
class Music(Effect):
    group = MUSIC
    audio = True


class Equalizer(Music):
    id, name = "equalizer", "Эквалайзер"
    desc = "Столбики спектра звука, который сейчас играет на ПК."
    palette = ["#2ee6a6", "#ffd23f", "#ff2d4a"]
    params = [
        P("style", "Вид", "choice", 0, options=["Снизу", "Из центра", "Цвет по частоте"]),
        P("gain", "Чувствительность", "slider", 5, 1, 10),
        P("peaks", "Пики", "toggle", True),
        background(0),
    ]

    def reset(self):
        super().reset()
        self.level = [0.0] * COLS
        self.peak = [0.0] * COLS

    def render(self, c):
        p = c.p
        bands = c.audio.read()
        g = 0.5 + p["gain"] * 0.15
        for col in range(COLS):
            v = min(1.0, bands[min(len(bands) - 1, col * len(bands) // COLS)] * g)
            self.level[col] = v if v > self.level[col] else self.level[col] * decay(c.dt, 0.18)
            self.peak[col] = max(self.level[col], self.peak[col] - c.dt * 0.6)
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            col = min(COLS - 1, int(CX[i]))
            lv = self.level[col]
            if p["style"] == 1:
                h = abs(ROW[i] + 0.5 - ROWS / 2) / (ROWS / 2)
                lit = h < lv
                f = h
            else:
                h = (ROWS - ROW[i] - 0.5) / ROWS
                lit = h < lv
                f = h
            colour = pal(c.stops, col / (COLS - 1), False) if p["style"] == 2 else pal(c.stops, f, False)
            if lit:
                out.append(colour)
            elif p["peaks"] and p["style"] != 1 and abs(h - self.peak[col]) < 0.5 / ROWS and self.peak[col] > 0.05:
                out.append((255, 255, 255))
            else:
                out.append(mul(colour, bg))
        return out


class Bass(Music):
    id, name = "bass", "Басы"
    desc = "Вся клавиатура бьётся в такт басам и меняет цвет на ударах."
    palette = ["#ff2bd6", "#7b2fff", "#00e5ff", "#ff8a1f"]
    params = [P("gain", "Чувствительность", "slider", 5, 1, 10), P("wave", "Волна от центра", "toggle", True), background(6)]

    def reset(self):
        super().reset()
        self.avg = 0.0
        self.level = 0.0
        self.hue = 0
        self.waves = []
        self.armed = True

    def render(self, c):
        p = c.p
        c.audio.read()
        bass = min(1.0, c.audio.bass * (0.5 + p["gain"] * 0.15))
        self.avg += (bass - self.avg) * (1 - decay(c.dt, 0.6))
        if bass > self.avg * 1.35 + 0.08 and self.armed:
            self.hue += 1
            self.armed = False
            self.waves.append(0.0)
        if bass < self.avg * 1.1:
            self.armed = True
        self.level = bass if bass > self.level else self.level * decay(c.dt, 0.15)
        self.waves = [w + c.dt * 14 for w in self.waves if w < MAXR + 2]
        col = c.stops[self.hue % len(c.stops)]
        bg = p["bg"] / 100
        out = []
        for i in range(N):
            b = bg + (1 - bg) * self.level ** 1.5
            if p["wave"]:
                for w in self.waves:
                    b = max(b, math.exp(-(((RAD[i] - w) / 1.0) ** 2)))
            out.append(mul(col, min(1.0, b)))
        return out


class Loudness(Music):
    id, name = "loudness", "Бегущая громкость"
    desc = "Громкость звука бежит по клавиатуре столбиками справа налево."
    palette = ["#00e5ff", "#7b2fff", "#ff2bd6"]
    params = [speed(5), P("gain", "Чувствительность", "slider", 5, 1, 10)]

    def reset(self):
        super().reset()
        self.hist = deque([0.0] * COLS, maxlen=COLS)
        self.acc = 0.0
        self.peak = 0.0

    def render(self, c):
        p = c.p
        c.audio.read()
        lv = min(1.0, c.audio.level * (0.5 + p["gain"] * 0.15))
        self.peak = max(self.peak, lv)
        self.acc += c.dt * 12 * p["speed"] / 5
        while self.acc >= 1:
            self.acc -= 1
            self.hist.append(self.peak)
            self.peak = 0.0
        out = []
        for i in range(N):
            col = min(COLS - 1, int(CX[i]))
            v = self.hist[col]
            h = (ROWS - ROW[i] - 0.5) / ROWS
            out.append(pal(c.stops, h, False) if h < v else BLACK)
        return out


# ---- system --------------------------------------------------------------------------
class Load(Effect):
    id, name, group = "load", "Нагрузка ПК", SYSTEM
    desc = "Ряд F показывает загрузку процессора, цифровой ряд — занятую память."
    palette = ["#2ee6a6", "#ffd23f", "#ff2d4a"]
    params = [P("style", "Вид", "choice", 0, options=["Полоски", "Заливка процессором"]), background(8)]

    def render(self, c):
        cpu, ram = c.stats.read()
        bg = c.p["bg"] / 100
        out = []
        if c.p["style"] == 1:
            for i in range(N):
                h = (ROWS - ROW[i] - 0.5) / ROWS
                col = pal(c.stops, cpu, False)
                out.append(col if h < cpu else mul(col, bg))
            return out
        for i in range(N):
            if ROW[i] in (0, 1):
                k = (i - (0 if ROW[i] == 0 else 15)) / 15
                v = cpu if ROW[i] == 0 else ram
                lit = max(0.0, min(1.0, (v - k) * 15))
                out.append(add(mul(pal(c.stops, k, False), lit), mul(pal(c.stops, v, False), bg * (1 - lit))))
            else:
                out.append(mul(pal(c.stops, cpu, False), bg))
        return out


# ---- added with firmware V10 ---------------------------------------------------------
# Place of every key on one wire that runs to and fro through the rows.
WIRE = [0] * N
for _r in range(ROWS):
    _row = [i for i in range(N) if ROW[i] == _r]
    for _i, _k in zip(_row, reversed(_row) if _r % 2 else _row):
        WIRE[_i] = _k


def clamp(v):
    return 0.0 if v < 0 else 1.0 if v > 1 else v


def wave(turns):
    return math.sin(TAU * turns)


def wander(u, n):
    """Where light n strolls at the time u: slow loops that never quite repeat."""
    a, b, d = n * 0.618034 % 1, n * 0.754878 % 1, n * 0.56984 % 1
    return (MIDX + 5.2 * wave(u * (0.03 + 0.03 * a) + b) + 2.6 * wave(u * (0.07 + 0.04 * d) + a),
            MIDY + 1.8 * wave(u * (0.05 + 0.04 * b) + d) + wave(u * (0.11 + 0.05 * a) + b))


class Garland(Effect):
    id, name, group = "garland", "Гирлянда", LIVE
    desc = "Новогодние лампочки бегут, переливаются или мигают через одну."
    palette = ["#ff2020", "#ffb000", "#20e040", "#2070ff", "#ff30c0"]
    params = [
        P("pattern", "Рисунок", "choice", 0, options=["Бегущие огни", "Переливы", "Через одну", "По цветам"]),
        speed(), P("gap", "Шаг лампочек", "slider", 1, 1, 4), background(8),
    ]

    def render(self, c):
        pattern, gap, bg, n = c.p["pattern"], c.p["gap"], c.p["bg"] / 100, len(c.stops)
        swap = 2 * wave(c.u * 0.5)
        turn = c.u * 0.8 % n
        out = []
        for k in WIRE:
            if k % gap:
                out.append(BLACK)
                continue
            k //= gap
            if pattern == 0:
                b = (0.5 + 0.5 * wave(k % 3 / 3 - c.u * 0.9)) ** 2
            elif pattern == 1:
                b = 0.5 + 0.5 * wave(c.u * 0.3 + k * 0.6180339)
            elif pattern == 2:
                b = clamp(0.5 + (-swap if k % 2 else swap))
            else:
                d = (turn - k % n) % n
                b = max(0.0, 1 - min(d, n - d))
            out.append(mul(c.stops[k % n], bg + (1 - bg) * b))
        return out


class City(Effect):
    id, name, group = "city", "Ночной город", LIVE
    desc = "Клавиши как окна: загораются и гаснут, а по нижнему ряду едут машины."
    palette = ["#ffb347", "#ffe0a0", "#7fb8ff"]
    params = [speed(4), P("lit", "Окна", "slider", 6, 1, 10), P("cars", "Машины", "slider", 5, 0, 10), background(5)]
    # Floors of the houses, column by column. Above them is the sky, below runs the road.
    FLOORS = (3, 3, 5, 5, 4, 2, 2, 4, 4, 5, 3, 3, 1, 4, 4, 5, 5)
    SKY, FRONT, REAR = (40, 70, 255), (255, 240, 200), (255, 20, 10)

    def reset(self):
        super().reset()
        self.on = None
        self.shade = [0] * N
        self.cars = []

    def window(self, i):
        return 0 < ROWS - 1 - ROW[i] <= self.FLOORS[int(CX[i])]

    def render(self, c):
        p, s = c.p, c.p["speed"] / 5
        share = 0.15 + 0.075 * p["lit"]
        first = self.on is None
        if first:
            self.on = [False] * N
        k = 1 - decay(c.dt, 0.25)
        for i in range(N):
            if not self.window(i):
                continue
            if first or random.random() < c.dt * s * 0.15:
                self.on[i] = random.random() < share
                if self.on[i]:
                    self.shade[i] = random.randrange(len(c.stops))
            self.buf[i] = mix(self.buf[i], c.stops[self.shade[i] % len(c.stops)] if self.on[i] else BLACK, k)
        if random.random() < c.dt * s * p["cars"] * 0.14 and len(self.cars) < 8:
            d = random.choice((-1, 1))
            self.cars.append([-2.5 if d > 0 else WIDTH + 2.5, d, random.uniform(3.5, 6.5)])
        for car in self.cars:
            car[0] += c.dt * s * car[1] * car[2]
        self.cars = [car for car in self.cars if -3 < car[0] < WIDTH + 3]
        sky = mul(self.SKY, p["bg"] / 100)
        out = []
        for i in range(N):
            if self.window(i):
                out.append(self.buf[i])
                continue
            col = sky
            if ROW[i] == ROWS - 1:
                for x, d, _ in self.cars:
                    ahead = (CX[i] - x) * d
                    beam = max(0.0, 1 - ahead / 2.5) * 0.25 if ahead > 0 else 0.0
                    col = brighter(col, mul(self.FRONT, max(beam, math.exp(-((ahead / 0.7) ** 2)))))
                    col = brighter(col, mul(self.REAR, 0.8 * math.exp(-(((ahead + 1.4) / 0.6) ** 2))))
            out.append(col)
        return out


class Hyperjump(Effect):
    id, name, group = "hyperjump", "Гиперпрыжок", LIVE
    desc = "Звёзды летят из центра навстречу и вытягиваются в полосы."
    palette = ["#ffffff", "#9fd8ff", "#7d7bff"]
    params = [speed(), density(6), trail(5)]

    def reset(self):
        super().reset()
        self.stars = [self.star(random.random()) for _ in range(24)]

    @staticmethod
    def star(way):
        a = random.uniform(0, TAU)
        x, y = 2 * math.cos(a), math.sin(a)  # the keyboard is wide, so more of them fly sideways
        r = math.hypot(x, y)
        return [way, random.uniform(0.6, 1.4), x / r, y / r, random.randrange(720720)]

    def render(self, c):
        p, step = c.p, c.dt * c.p["speed"] / 5 * 0.45
        count, length = 4 + 2 * p["density"], 0.06 + 0.03 * p["trail"]
        out = [BLACK] * N
        for n in range(count):
            star = self.stars[n]
            star[0] += step * star[1]
            if star[0] >= 1:
                star = self.stars[n] = self.star(0.0)
            way, _, x, y, shade = star
            head = 10.5 * way * way
            tail = 10.5 * max(0.0, way - length) ** 2
            light, col = min(1.0, way * 2.5), c.stops[shade % len(c.stops)]
            for i in range(N):
                along = DX[i] * x + DY[i] * y
                off = abs(DX[i] * y - DY[i] * x)
                if off < 0.75 and tail - 0.5 < along < head + 0.5:
                    b = light * min(1.0, 1.6 * (1 - off / 0.75)) * min(1.0, head + 0.5 - along)
                    b *= 0.25 + 0.75 * clamp((along - tail) / (head - tail + 0.01))
                    out[i] = brighter(out[i], mul(col, b))
        return out


class StainedGlass(Effect):
    id, name = "stained_glass", "Витраж"
    desc = "Цветные стёкла медленно двигаются и меняют форму."
    palette = ["#ff1e3c", "#ffb400", "#00b45a", "#0064ff", "#a01eff"]
    params = [speed(4), P("count", "Стёкла", "slider", 7, 3, 12), P("edge", "Контур", "slider", 4, 0, 10)]

    def render(self, c):
        u, edge = c.u, c.p["edge"] * 0.13
        panes = []
        for n in range(c.p["count"]):
            a, b = n * 0.618034 % 1, n * 0.754878 % 1
            panes.append((MIDX + 7.6 * wave(u * (0.04 + 0.025 * a) + b), MIDY + 2.9 * wave(u * (0.06 + 0.03 * b) + a),
                          mul(c.stops[n % len(c.stops)], 0.72 + 0.28 * wave(u * 0.11 + n * 0.37))))
        out = []
        for i in range(N):
            near = far = 1e9
            col = BLACK
            for x, y, shade in panes:
                d = math.hypot(CX[i] - x, (CY[i] - y) * 1.2)
                if d < near:
                    near, far, col = d, near, shade
                elif d < far:
                    far = d
            out.append(mul(col, 0.08 + 0.92 * min(1.0, (far - near) / edge) if edge else 1.0))
        return out


class Ink(Effect):
    id, name, group = "ink", "Чернила в воде", LIVE
    desc = "Капли цвета расплываются, закручиваются и смешиваются."
    palette = ["#2b5cff", "#ff2b8a", "#8a2bff", "#00c8c8"]
    params = [speed(4), density(5), size(5, "Размер капель"), background(4)]

    def reset(self):
        super().reset()
        self.drops = []

    def render(self, c):
        p, s, u = c.p, c.p["speed"] / 5, c.u
        if (random.random() < c.dt * s * p["density"] * 0.2 or not self.drops) and len(self.drops) < 12:
            self.drops.append([random.uniform(0, WIDTH), random.uniform(0, HEIGHT), 0.0, random.choice(c.stops)])
        for d in self.drops:
            d[2] += c.dt * s * 0.14
        self.drops = [d for d in self.drops if d[2] < 1]
        spread = 0.9 + 0.35 * p["size"]
        drops = [(x, y, 1 / (0.5 + spread * math.sqrt(age)), min(1.0, age * 10) * (1 - age * age), col)
                 for x, y, age, col in self.drops]
        water = mul(c.stops[-1], p["bg"] / 100)
        out = []
        for i in range(N):
            x = CX[i] + 0.8 * math.sin(CY[i] * 0.9 + u * 0.7)
            y = CY[i] + 0.5 * math.sin(CX[i] * 0.55 - u * 0.5)
            col, total = BLACK, 0.0
            for dx, dy, k, light, shade in drops:
                b = light * math.exp(-(((x - dx) ** 2 + (y - dy) ** 2) * k * k))
                col, total = add(col, mul(shade, b)), total + b
            out.append(add(water, mul(col, 1 / max(1.0, total))))
        return out


class Pendulums(Effect):
    id, name = "pendulums", "Маятники"
    desc = "Столбцы качаются с разной скоростью: то складываются в узор, то рассыпаются."
    palette = ["#00e5ff", "#7b2fff", "#ff2bd6", "#ffb03a"]
    params = [speed(), size(4, "Толщина"), trail(4), P("spread", "Разбег", "slider", 5, 1, 10)]

    def render(self, c):
        p = c.p
        k, width = decay(c.dt, 0.02 + 0.05 * p["trail"]), 0.45 + 0.07 * p["size"]
        bobs = [MIDY + 2.6 * wave(c.u * (1 / 3 + n * p["spread"] / 300)) for n in range(COLS)]
        for i in range(N):
            n = int(CX[i])
            glow = math.exp(-(((CY[i] - bobs[n]) / width) ** 2))
            self.buf[i] = brighter(mul(self.buf[i], k), mul(pal(c.stops, n / (COLS - 1), False), glow))
        return list(self.buf)


class Fireflies(Effect):
    id, name, group = "fireflies", "Светлячки", LIVE
    desc = "Тёплые огоньки плавают в темноте и время от времени мигают вместе."
    palette = ["#d8ff3c", "#ffd23c", "#7dff6a"]
    params = [speed(4), P("count", "Светлячки", "slider", 9, 2, 16), size(4, "Свечение"), background(2)]

    def render(self, c):
        u, width = c.u, 0.55 + 0.09 * c.p["size"]
        apart = 1 - clamp(1.8 * wave(u * 0.03) - 0.4)
        flies = []
        for n in range(c.p["count"]):
            b = (0.5 + 0.5 * wave(u * 0.4 + (n * 0.618034 % 1) * apart)) ** 2
            flies.append((*wander(u, n), mul(c.stops[n % len(c.stops)], 0.08 + 0.92 * b)))
        night = mul(c.stops[-1], c.p["bg"] / 100)
        out = []
        for i in range(N):
            col = night
            for x, y, shade in flies:
                d = ((CX[i] - x) ** 2 + (CY[i] - y) ** 2) / width ** 2
                if d < 9:
                    col = brighter(col, mul(shade, math.exp(-d)))
            out.append(col)
        return out


class Muncher(Effect):
    id, name, group = "muncher", "Обжора", LIVE
    desc = "Обжора ест точки по рядам, за ним гонятся призраки. В конце он гонится за ними."
    palette = ["#ffe600", "#ffb9a0"]
    params = [speed(), P("ghosts", "Призраки", "slider", 3, 0, 4),
              P("dots", "Яркость точек", "slider", 12, 2, 40, unit="%")]
    GHOSTS = [(255, 30, 30), (255, 90, 200), (0, 220, 255), (255, 140, 20)]
    THERE, LAP = N + 2, 2 * N + 5  # steps to the end of the wire, there and back

    def reset(self):
        super().reset()
        self.at = 0.0

    def render(self, c):
        self.at += c.dt * 9 * c.p["speed"] / 5
        if self.at >= self.LAP:
            self.at -= self.LAP
        back = self.at - self.THERE
        chase = back >= 0  # the big dot is eaten, now he is the hunter
        me = N + 1 - back if chase else self.at - 1
        ghosts = []
        for g in range(c.p["ghosts"]):
            if not chase:
                ghosts.append((me - 4 - 2.5 * g, self.GHOSTS[g]))
            elif me > (at := N - 3 - 2.5 * g - 0.55 * back) + 0.5:
                ghosts.append((at, (40, 70, 255) if int(back) % 2 else (170, 190, 255)))
        dot = mul(c.stops[-1], c.p["dots"] / 100)
        big = mul(c.stops[-1], 0.6 + 0.4 * wave(self.at * 0.25))
        body = mul(c.stops[0], 0.75 + 0.25 * wave(self.at * 0.5))
        out = []
        for k in WIRE:
            col = (big if k == N - 1 and not chase else dot) if k > me + 0.5 else BLACK
            for at, shade in ghosts:
                col = brighter(col, mul(shade, max(0.0, 1 - abs(k - at))))
            out.append(brighter(col, mul(body, max(0.0, 1 - abs(k - me)))))
        return out


class BlackHole(Effect):
    id, name, group = "black_hole", "Чёрная дыра", LIVE
    desc = "Свет закручивается вокруг тёмного центра и падает в него."
    palette = ["#fff3c8", "#ff9a1f", "#ff2b5e", "#5a1eff"]
    params = [speed(4), size(4, "Размер дыры"), P("arms", "Рукава", "slider", 2, 1, 5),
              P("matter", "Вещество", "slider", 5, 0, 10)]

    def reset(self):
        super().reset()
        self.matter = [[random.uniform(2, MAXR + 2), random.random()] for _ in range(10)]

    def render(self, c):
        p, step = c.p, c.dt * c.p["speed"] / 5
        hole = 0.7 + 0.15 * p["size"]
        lumps = []
        for m in self.matter[: p["matter"]]:
            m[0] -= step * (0.8 + 4 / (m[0] + 0.5))
            m[1] -= step * 1.2 / (m[0] + 0.5)
            if m[0] < hole:
                m[:] = random.uniform(MAXR, MAXR + 3), random.random()
            lumps.append((m[0] * math.cos(TAU * m[1]), m[0] * math.sin(TAU * m[1])))
        out = []
        for i in range(N):
            r = RAD[i]
            arm = (0.5 + 0.5 * wave(ANG[i] / TAU * p["arms"] + 0.018 * r * r + c.u * 0.35)) ** 2
            b = max((0.12 + 0.88 * arm) * (1 - 0.75 * r / MAXR), math.exp(-(((r - hole - 0.5) / 0.45) ** 2)))
            edge = clamp((r - hole + 0.3) / 0.6)
            col = mul(pal(c.stops, (r - hole) / (MAXR - hole), False), b * edge)
            for x, y in lumps:
                d = ((DX[i] - x) ** 2 + (DY[i] - y) ** 2) / 0.36
                if d < 9:
                    col = brighter(col, mul((255, 255, 255), math.exp(-d) * edge))
            out.append(col)
        return out


class Kaleidoscope(Effect):
    id, name = "kaleidoscope", "Калейдоскоп"
    desc = "Симметричные узоры из твоих цветов складываются и рассыпаются."
    palette = ["#ff2b6a", "#ffd23f", "#19e3c2", "#5a3cff"]
    params = [speed(4), P("rays", "Лучи", "slider", 4, 2, 8), size(5, "Масштаб"), P("spin", "Вращение", "toggle", True)]

    def render(self, c):
        u, f = c.u, 1.1 / (0.6 + 0.28 * c.p["size"])
        spin = u * 0.15 if c.p["spin"] else 0.0
        out = []
        for i in range(N):
            a = (ANG[i] / TAU * c.p["rays"] + spin) % 1
            a = 2 * min(a, 1 - a)
            r = RAD[i] * f
            v = math.sin(1.6 * r - 0.9 * u) + math.sin(2.4 * a + 0.7 * r + 0.7 * u) + math.sin(3.6 * a - r - 0.5 * u)
            glow = 0.5 + 0.5 * math.sin(1.4 * v + 0.6 * u)
            out.append(mul(pal(c.stops, v / 7 + u * 0.04), 0.06 + 0.94 * glow))
        return out


class Snowfall(Effect):
    id, name, group = "snowfall", "Снегопад", LIVE
    desc = "Хлопья падают и кружатся, внизу растут сугробы и понемногу тают."
    palette = ["#ffffff", "#a8d4ff", "#1a3cff"]
    params = [speed(4), density(5), P("pile", "Сугробы", "slider", 5, 0, 10), P("wind", "Ветер", "slider", 2, 0, 10),
              background(6)]

    def reset(self):
        super().reset()
        self.flakes = []
        self.pile = [0.0] * COLS

    def render(self, c):
        p, step = c.p, c.dt * c.p["speed"] / 5
        if random.random() < step * p["density"] * 1.1 and len(self.flakes) < 28:
            self.flakes.append([random.uniform(0, WIDTH), -0.5, random.uniform(1.3, 2.4), random.random()])
        top, flying = 0.35 * p["pile"], []
        for f in self.flakes:
            f[0] = (f[0] + step * (0.22 * p["wind"] + 0.5 * wave(c.u * 0.4 + f[3]))) % WIDTH
            f[1] += step * f[2]
            col = int(f[0])
            if f[1] < HEIGHT - 0.3 - self.pile[col]:
                flying.append(f)
            else:
                self.pile[col] = min(top, self.pile[col] + 0.3)
        self.flakes = flying
        old = self.pile
        self.pile = [min(top, max(0.0, h + step * (0.25 * (old[max(0, n - 1)] + old[min(COLS - 1, n + 1)]) - 0.5 * h
                                                  - 0.045 * (0.3 + h)))) for n, h in enumerate(old)]
        sky, snow = mul(c.stops[-1], p["bg"] / 100), c.stops[1 % len(c.stops)]
        out = []
        for i in range(N):
            col = mix(sky, snow, clamp(self.pile[int(CX[i])] - (ROWS - 1 - ROW[i])))
            for x, y, _, _ in self.flakes:
                dx, dy = abs(CX[i] - x) / 0.75, abs(CY[i] - y) / 0.85
                if dx < 1 and dy < 1:
                    col = brighter(col, mul(c.stops[0], min(1.0, 1.4 * (1 - dx) * (1 - dy))))
            out.append(col)
        return out


class Gravity(Reactive):
    id, name = "gravity", "Притяжение"
    desc = "Огоньки слетаются к нажатой клавише и кружат вокруг неё."
    palette = ["#00e5ff", "#7b2fff", "#ff2bd6", "#ffd23f"]
    params = [speed(), P("count", "Огни", "slider", 10, 3, 20), P("hold", "Время притяжения", "slider", 4, 1, 10),
              size(4, "Свечение"), background(0)]

    def reset(self):
        super().reset()
        self.lights = None
        self.key, self.hold, self.pull = 0, 0.0, 0.0

    def render(self, c):
        p, u = c.p, c.u
        self.fade(decay(c.dt, 0.3))
        for i in c.presses:
            self.buf[i] = (255, 255, 255)
            self.key, self.hold = i, 0.4 + 0.25 * p["hold"]
        self.hold = max(0.0, self.hold - c.dt)
        if self.hold > 0:
            self.pull += (1 - self.pull) * (1 - decay(c.dt, 0.12))
        else:
            self.pull *= decay(c.dt, 0.6)
        if self.lights is None:
            self.lights = [list(wander(u, n)) for n in range(20)]
        shown = []
        for n in range(p["count"]):
            x, y = wander(u, n)
            turn, r = u * (0.5 + 0.12 * (n % 4)) + n * 0.618034, 0.9 + 0.55 * (n % 3)
            x += (CX[self.key] + r * wave(turn + 0.25) - x) * self.pull
            y += (CY[self.key] + 0.8 * r * wave(turn) - y) * self.pull
            at, k = self.lights[n], 1 - decay(c.dt, 0.1 + 0.04 * (n % 5))
            at[0] += (x - at[0]) * k
            at[1] += (y - at[1]) * k
            shown.append((*at, mul(c.stops[n % len(c.stops)], 0.55 + 0.45 * self.pull)))
        width = 0.5 + 0.08 * p["size"]
        out = []
        for i in range(N):
            col = brighter(self.buf[i], mul(pal(c.stops, NX[i], False), p["bg"] / 100))
            for x, y, shade in shown:
                d = ((CX[i] - x) ** 2 + (CY[i] - y) ** 2) / width ** 2
                if d < 9:
                    col = brighter(col, mul(shade, math.exp(-d)))
            out.append(col)
        return out


class LightShow(Music):
    id, name = "lightshow", "Цветомузыка"
    desc = "Вспышки под музыку: басы, середина и верха своими цветами."
    palette = ["#ff2040", "#20ff80", "#3060ff"]
    params = [P("gain", "Чувствительность", "slider", 5, 1, 10), size(5, "Размер вспышек"),
              P("fade", "Время затухания", "slider", 4, 1, 10), background(5)]
    REACH = (3.4, 2.1, 1.1)

    def reset(self):
        super().reset()
        self.mean = [0.0] * 3
        self.armed = [True] * 3
        self.spots = []
        self.counter = 0

    def render(self, c):
        p = c.p
        bands = c.audio.read()
        gain, k = 0.5 + p["gain"] * 0.15, 1 - decay(c.dt, 0.5)
        for spot in self.spots:
            spot[2] -= c.dt / (0.12 + 0.09 * p["fade"])
        self.spots = [spot for spot in self.spots if spot[2] > 0]
        for f, heard in enumerate((c.audio.bass, sum(bands[5:10]) / 5, sum(bands[11:16]) / 5)):
            heard = min(1.0, heard * gain)
            self.mean[f] += (heard - self.mean[f]) * k
            if self.armed[f] and heard > self.mean[f] * 1.25 + 0.06:
                self.armed[f] = False
                self.counter += 1
                if len(self.spots) < 24:
                    self.spots.append([WIDTH * (self.counter * 0.618034 % 1), HEIGHT * (self.counter * 0.754878 % 1), 1.0, f])
            elif heard < self.mean[f] * 1.05:
                self.armed[f] = True
        out = []
        for i in range(N):
            col = mul(pal(c.stops, NX[i], False), p["bg"] / 100)
            for x, y, life, f in self.spots:
                reach = self.REACH[f] * (0.5 + 0.1 * p["size"])
                d = ((CX[i] - x) ** 2 + (CY[i] - y) ** 2) / reach ** 2
                if d < 9:
                    col = add(col, mul(c.stops[f % len(c.stops)], life * math.exp(-d)))
            out.append(col)
        return out


EFFECTS = [
    Gradient(), Rainbow(), Breath(), Aurora(), Plasma(), Spiral(), Radar(), Scanner(), Heart(), Police(), Strobe(),
    Fire(), Matrix(), Ripples(), Stars(), Confetti(), Comets(), Fireworks(), Lava(), Snake(), Life(), Glitch(),
    Splash(), Trail(), Cross(), Heatmap(), Typing(),
    Equalizer(), Bass(), Loudness(),
    Load(),
    Helix(), Shallows(), Bounce(), SplitBeam(),
    Garland(), City(), Hyperjump(), StainedGlass(), Ink(), Pendulums(), Fireflies(), Muncher(), Gravity(), LightShow(),
    BlackHole(), Kaleidoscope(), Snowfall(),
]
BY_ID = {e.id: e for e in EFFECTS}


def defaults(effect):
    values = {p.key: p.default for p in effect.params}
    if effect.palette:
        values["stops"] = list(effect.palette)
    return values


# -- inputs ------------------------------------------------------------------------------
def _vk_table():
    names = {
        "Esc": 0x1B, "Del": 0x2E, "Home": 0x24, "`": 0xC0, "-": 0xBD, "=": 0xBB, "Backspace": 0x08,
        "End": 0x23, "Tab": 0x09, "[": 0xDB, "]": 0xDD, "\\": 0xDC, "PgUp": 0x21, "Caps": 0x14,
        ";": 0xBA, "'": 0xDE, "Enter": 0x0D, "PgDn": 0x22, ",": 0xBC, ".": 0xBE, "/": 0xBF,
        "↑": 0x26, "Win": 0x5B, "Alt": 0xA4, "Space": 0x20, "←": 0x25, "↓": 0x28, "→": 0x27,
    }
    names.update({f"F{n}": 0x6F + n for n in range(1, 13)})
    names.update({str(d): 0x30 + d for d in range(10)})
    names.update({chr(c): c for c in range(ord("A"), ord("Z") + 1)})
    table = {}
    seen = {}
    for i, (label, *_rest) in enumerate(KEYS):
        count = seen.get(label, 0)
        seen[label] = count + 1
        if label == "Shift":
            table[0xA1 if count else 0xA0] = i
        elif label == "Ctrl":
            table[0xA3 if count else 0xA2] = i
        elif label in names:
            table[names[label]] = i
    table[0xA5] = table.get(0xA4)  # right Alt shows on the only Alt
    table[0x5C] = table.get(0x5B)
    return {vk: i for vk, i in table.items() if i is not None}


VK_LED = _vk_table()


class KeyPoll:
    """Global key presses by polling GetAsyncKeyState: no hook, so typing in
    other programs is never slowed down."""

    def __init__(self):
        self.down = set()
        self.primed = False
        self.pending = []  # presses not yet taken by the effect engine
        self.seen = set()  # keys pressed since somebody cleared it, for the key test
        self.info = (ctypes.c_uint * 2)(8, 0)  # LASTINPUTINFO: size, tick
        self.tick = None
        self.until = 0.0
        self.at = 0.0  # when a key was last seen down
        try:
            self.get = ctypes.windll.user32.GetAsyncKeyState
            self.get.restype = ctypes.c_short
        except AttributeError:
            self.get = None

    def poll(self):
        if self.get is None:
            return []
        # One cheap call tells whether there was any input at all. The scan goes
        # on a little longer, as several events can share one 16 ms tick.
        now = time.monotonic()
        if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(self.info)):
            if self.info[1] != self.tick:
                self.tick = self.info[1]
                self.until = now + 0.06
            elif now > self.until:
                return []
        pressed = []
        for vk, i in VK_LED.items():
            state = self.get(vk)
            if state & 0x8000:
                if vk not in self.down:
                    self.down.add(vk)
                    pressed.append(i)
            elif vk in self.down:
                self.down.discard(vk)
            elif state & 1:
                pressed.append(i)  # a tap shorter than one poll
        if pressed or self.down:
            self.at = now
        if not self.primed:
            self.primed = True
            return []
        self.seen.update(pressed)
        self.pending.extend(pressed)
        del self.pending[:-64]
        return pressed

    def take(self):
        """Presses since the last take, including ones the window polled."""
        self.poll()
        out, self.pending = self.pending, []
        return out

    def held(self):
        return {VK_LED[vk] for vk in self.down}


# One poller for the whole app: GetAsyncKeyState's "pressed since the last
# call" bit is shared, so two pollers would steal short taps from each other.
PRESSES = KeyPoll()


class Stats:
    """Processor and memory load from Windows, refreshed twice a second."""

    def __init__(self):
        self.cpu = self.ram = 0.0
        self.shown_cpu = 0.0
        self.at = 0.0
        self.prev = None

    def refresh(self):
        now = time.monotonic()
        if now - self.at > 0.5:
            self.at = now
            try:
                idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
                ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
                cur = (idle.value, kernel.value + user.value)
                if self.prev:
                    di, dt = cur[0] - self.prev[0], cur[1] - self.prev[1]
                    self.cpu = max(0.0, min(1.0, 1 - di / dt)) if dt else self.cpu
                self.prev = cur

                class MEM(ctypes.Structure):
                    _fields_ = [("len", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                        (f"f{k}", ctypes.c_ulonglong) for k in range(7)
                    ]

                m = MEM()
                m.len = ctypes.sizeof(MEM)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
                self.ram = m.load / 100
            except (AttributeError, OSError):
                pass

    def read(self):
        self.refresh()
        self.shown_cpu += (self.cpu - self.shown_cpu) * 0.15
        return self.shown_cpu, self.ram


class Audio:
    """What the PC is playing, via WASAPI loopback in a background thread:
    16 log-spaced band levels, the bass and the loudness, all auto-gained."""

    BANDS = 16
    RATE = 48000
    SIZE = 2048
    HOP = 1600  # 30 spectra a second, as many as there are frames
    RECHECK = 2.0  # seconds between two looks at which device Windows plays to

    def __init__(self):
        self.bands = [0.0] * self.BANDS
        self.bass = 0.0
        self.level = 0.0
        self.stamp = 0.0
        self.error = ""
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(target=self.loop, daemon=True, name="audio")
            self.thread.start()

    def stop(self):
        self.running = False

    def read(self):
        """Band levels; silence when nothing came for a moment."""
        if time.monotonic() - self.stamp > 0.25:
            self.bass = self.level = 0.0
            return [0.0] * self.BANDS
        return self.bands

    def loop(self):
        warnings.filterwarnings("ignore")
        # OpenBLAS reserves some 30 MB per processor core when numpy loads. Only the
        # FFT is used here, so one thread is plenty.
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        try:
            import sys

            again = "soundcard" in sys.modules
            import numpy as np
            import soundcard as sc  # its first import sets COM up in this thread
            from soundcard import mediafoundation

            # soundcard waits for data by waking up every quarter of the second
            # value (3 ms by default, so 0.75 ms). 5 ms is enough for 30 fps.
            mediafoundation._Recorder.deviceperiod = property(lambda rec: (0.01, 0.02))

            if again:
                ctypes.windll.ole32.CoInitializeEx(None, 0)
            warnings.filterwarnings("ignore", module="soundcard")
            warnings.filterwarnings("ignore", message="data discontinuity")
        except Exception as error:  # noqa: BLE001 - any import trouble means no sound effects
            self.error = str(error)
            return
        freqs = np.fft.rfftfreq(self.SIZE, 1 / self.RATE)
        edges = np.geomspace(40, 16000, self.BANDS + 1)
        spans = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            a = int(np.searchsorted(freqs, lo))
            spans.append((a, max(a + 1, int(np.searchsorted(freqs, hi)))))
        # Mean of every band in one call: sums between neighbouring edges.
        cuts = np.array(spans).ravel()
        widths = np.array([b - a for a, b in spans])
        tilt = np.sqrt((edges[:-1] * edges[1:]) ** 0.5 / 1000)
        window = np.hanning(self.SIZE)
        buf = np.zeros(self.SIZE)
        ref = 1e-3
        ref_level = 1e-3
        ref_bass = 1e-3
        while self.running:
            try:
                speaker = sc.default_speaker()
                mic = sc.get_microphone(id=str(speaker.id), include_loopback=True)
                checked = time.monotonic()
                with mic.recorder(samplerate=self.RATE, channels=2, blocksize=4800) as rec:
                    self.error = ""
                    while self.running:
                        if time.monotonic() - checked > self.RECHECK:
                            # The old device does not fail when another one is chosen, it falls silent.
                            checked = time.monotonic()
                            if sc.default_speaker().id != speaker.id:
                                break
                        data = rec.record(numframes=self.HOP)
                        mono = data.mean(axis=1) if data.ndim > 1 else data
                        buf = np.concatenate([buf, mono])[-self.SIZE :]
                        spec = np.abs(np.fft.rfft(buf * window))
                        raw = np.add.reduceat(spec, cuts)[::2] / widths
                        bands = raw * tilt
                        low = float(raw[:3].mean())
                        ref_bass = max(ref_bass * 0.994, low, 1e-3)
                        ref = max(ref * 0.992, float(bands.max()), 1e-3)
                        vals = np.clip(bands / ref, 0, 1) ** 0.8
                        rms = float(np.sqrt(np.mean(mono * mono))) if len(mono) else 0.0
                        ref_level = max(ref_level * 0.994, rms, 1e-3)
                        self.bands = [float(v) for v in vals]
                        self.bass = min(1.0, (low / ref_bass) ** 1.2)
                        self.level = min(1.0, rms / ref_level)
                        self.stamp = time.monotonic()
            except Exception as error:  # noqa: BLE001 - device changes, unplugged headphones...
                self.error = str(error)
                time.sleep(1.0)


class Engine:
    """Runs the selected PC effect: real time steps, a per-effect clock that
    follows the speed setting smoothly, inputs only when the effect needs them."""

    def __init__(self):
        self.keys = PRESSES
        self.audio = Audio()
        self.stats = Stats()
        self.clock = {}
        self.last = None
        self.current = None

    def idle(self):
        self.audio.stop()
        self.last = None

    def listen(self, effect):
        """Only the sound, for an effect nobody watches here: the keyboard draws it."""
        self.last = None
        if effect.audio:
            self.audio.start()
        else:
            self.audio.stop()

    def frame(self, effect, values, drawing):
        now = time.monotonic()
        dt = 0.033 if self.last is None else max(0.0, min(0.1, now - self.last))
        self.last = now
        if effect is not self.current:
            self.current = effect
            effect.reset()
            self.keys.pending.clear()
        if effect.audio:
            self.audio.start()
        else:
            self.audio.stop()
        c = Ctx()
        c.t = now
        c.dt = dt
        c.p = values
        self.clock[effect.id] = self.clock.get(effect.id, 0.0) + dt * values.get("speed", 5) / 5
        c.u = self.clock[effect.id]
        c.stops = [rgb(s) for s in values.get("stops") or ["#ffffff"]]
        presses = self.keys.take()
        c.presses = presses if effect.reactive else []
        c.audio = self.audio
        c.drawing = [rgb(s) for s in drawing]
        c.stats = self.stats
        return bytes([
            0 if v < 0 else 255 if v > 255 else int(v) for colour in effect.render(c) for v in colour
        ])
