"""Mixes that come with the program, and the window to choose one."""
import math
import random
from copy import deepcopy

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QDialog, QGridLayout

import fx
import layers
from languages import tr
from layers import layer
from pages import LIFT
from profiles import GROUPS
from widgets import Thumbnail

NORMAL, ADD, SCREEN, LIGHTER, MULTIPLY = range(5)
WASD, ARROWS = GROUPS["WASD"], GROUPS["Стрелки"]

# The top layer first, as in the constructor.
MIXES = {
    "Сияние и звёзды": [
        layer("trail", 100, SCREEN, stops=["#ffffff"], fade=5),
        layer("stars", 85, SCREEN, speed=4, density=4, bg=0),
        layer("aurora", 100, NORMAL, speed=4, size=6, glow=6)],
    "Океан и дождь": [
        layer("splash", 100, SCREEN, stops=["#dfffff", "#5ad7ff"], size=4),
        layer("ripples", 80, SCREEN, speed=5, density=5, bg=0),
        layer("shallows", 100, NORMAL, speed=3, size=6, light=6)],
    "Костёр": [
        layer("trail", 100, SCREEN, stops=["#fff3b0", "#ffc800"], fade=6),
        layer("confetti", 70, SCREEN, stops=["#ffb84d", "#ff6a00"], speed=6, density=2),
        layer("fire", 100, NORMAL, speed=5, height=6)],
    "Ночной город": [
        layer("trail", 100, SCREEN, stops=["#ffd23f", "#ff8a1f"], fade=6),
        layer("comets", 90, SCREEN, stops=["#ffffff", "#ffb84d", "#ff3d7f"], speed=6, density=3, angle=0, trail=6),
        layer("gradient", 65, NORMAL, stops=["#0a1a6b", "#3b1a8f", "#0b4f8a"], pattern=1, speed=2, size=3)],
    "Киберпанк": [
        layer("split_beam", 100, SCREEN, stops=["#ffffff", "#fffb00", "#00f0ff"], speed=6, bg=0),
        layer("scanner", 80, SCREEN, stops=["#00f0ff"], dir=0, speed=4, width=2, trail=6),
        layer("plasma", 75, NORMAL, stops=["#ff00a0", "#5a00d6", "#0030c8"], speed=4, size=6)],
    "Цифровой код": [
        layer("splash", 100, SCREEN, stops=["#d4ffd4", "#00ff41"], size=5),
        layer("solid", 70, LIGHTER, WASD, stops=["#9dffb4"]),
        layer("matrix", 100, NORMAL, speed=5, density=6, trail=6)],
    "Цветение сакуры": [
        layer("trail", 100, SCREEN, stops=["#ffffff", "#ffd6e7"], fade=4),
        layer("confetti", 90, SCREEN, stops=["#ffffff", "#ff9ad5"], speed=3, density=4),
        layer("gradient", 70, NORMAL, stops=["#ff4f93", "#ff9ec4", "#a85cff"], pattern=1, speed=2, size=2)],
    "Глубокий космос": [
        layer("comets", 100, SCREEN, stops=["#ffffff", "#8fd3ff"], speed=4, density=2, angle=20, trail=7),
        layer("stars", 100, SCREEN, speed=3, density=6, bg=0),
        layer("spiral", 35, NORMAL, stops=["#0a0f5c", "#4b0f8a", "#0f4c8a"], speed=2, arms=2, twist=6)],
    "Вулкан": [
        layer("cross", 100, SCREEN, stops=["#fff3b0", "#ffc800"], speed=5),
        layer("fire", 70, SCREEN, stops=["#8a0000", "#ff3c00", "#ffb300"], speed=4, height=3),
        layer("lava", 90, NORMAL, speed=3, count=5, size=5, bg=8)],
    "Гроза": [
        layer("split_beam", 100, SCREEN, stops=["#ffffff", "#bfe6ff", "#5c7dff"], speed=8, trail=4, bg=0),
        layer("ripples", 70, SCREEN, stops=["#6fb7ff", "#3a6bff"], speed=8, density=8, size=3, bg=0),
        layer("plasma", 65, NORMAL, stops=["#0b1550", "#263a9c", "#1b1f3f"], speed=3, size=7)],
    "Для игр": [
        layer("trail", 100, SCREEN, stops=["#ffffff"], fade=3),
        layer("solid", 100, NORMAL, WASD, stops=["#ff2745"]),
        layer("solid", 100, NORMAL, ARROWS, stops=["#ff9156"]),
        layer("gradient", 40, NORMAL, stops=["#0050ff", "#00c6ff"], pattern=3, speed=3)],
    "Неоновый вихрь": [
        layer("splash", 100, SCREEN, stops=["#ffffff", "#00ffd0", "#ff308c"], size=6),
        layer("helix", 100, NORMAL, speed=5, size=5, turns=2)],
    "Праздник": [
        layer("fireworks", 100, SCREEN, speed=5, density=6),
        layer("confetti", 60, SCREEN, speed=5, density=4),
        layer("gradient", 25, NORMAL, stops=["#1a0f5c", "#5c0f4c"], pattern=3, speed=2)],
    "Дискотека": [
        layer("equalizer", 100, SCREEN, stops=["#00e5ff", "#7b2fff", "#ff2bd6"], style=0, gain=6),
        layer("bass", 60, NORMAL, gain=6, wave=True, bg=10)],
    "Тихий вечер": [
        layer("trail", 80, SCREEN, stops=["#ffd9a0"], fade=7),
        layer("gradient", 40, NORMAL, stops=["#ff7a3d", "#ffb36b", "#d9508a"], pattern=1, speed=1, size=2)],
}


class Moving:
    """A mix drawn small. Typing and sound are made up, nothing is listened to."""

    class Sound:
        """A drum twice a second and a melody that wanders over the bands."""
        t = bass = level = 0.0

        def read(self):
            beat = max(0.0, 1 - self.t % 0.5 * 5)
            self.bass = 0.15 + 0.85 * beat
            self.level = 0.4 + 0.4 * beat
            return [max(0.05, min(1.0, (0.9 - k * 0.03) * abs(math.sin(self.t * (1.3 + k * 0.37) + k)))) for k in range(16)]

    def __init__(self, items):
        self.stack = layers.Stack(deepcopy(items))
        self.sound = self.Sound()
        self.t = 100.0

    def colors(self, dt):
        self.t += dt
        self.sound.t = self.t
        c = fx.Ctx()
        c.t, c.dt, c.u, c.p = self.t, dt, self.t, {}
        c.stops, c.audio, c.stats, c.drawing = [(255, 255, 255)], self.sound, None, [fx.BLACK] * fx.N
        c.presses = [random.randrange(fx.N)] if random.random() < dt * 2.5 else []
        return ["#%02x%02x%02x" % tuple(LIFT[max(0, min(255, int(v)))] for v in key) for key in self.stack.render(c)]


class Gallery(QDialog):
    def __init__(self, parent, chosen):
        super().__init__(parent)
        self.setWindowTitle(tr("Готовые композиции"))
        grid = QGridLayout(self)
        grid.setContentsMargins(18, 18, 18, 18)
        grid.setSpacing(10)
        self.thumbs = []
        for n, (name, items) in enumerate(MIXES.items()):
            thumb = Thumbnail(tr(name), ["#000000"] * fx.N)
            thumb.setCheckable(False)
            thumb.setAutoDefault(False)
            thumb.setStyleSheet(f"min-height:{thumb.height()}px;max-height:{thumb.height()}px;padding:0;")
            thumb.moving = Moving(items)
            thumb.clicked.connect(lambda checked=False, i=items: (self.accept(), chosen(deepcopy(i))))
            grid.addWidget(thumb, n // 5, n % 5)
            self.thumbs.append(thumb)
        self.turn = 0
        self.timer = QTimer(self, interval=25)
        self.timer.timeout.connect(self.step)
        for thumb in self.thumbs:
            for _ in range(20):
                thumb.colors = thumb.moving.colors(0.1)
        self.timer.start()

    def step(self):
        """Three of them at a time: fifteen mixes at once would hold up the window."""
        for k in range(3):
            thumb = self.thumbs[(self.turn + k) % len(self.thumbs)]
            thumb.colors = thumb.moving.colors(0.125)
            thumb.update()
        self.turn = (self.turn + 3) % len(self.thumbs)

    def done(self, result):
        self.timer.stop()
        super().done(result)
