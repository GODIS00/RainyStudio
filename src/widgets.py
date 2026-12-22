"""Drawing tools and interactive ANSI keyboard."""

from PySide6.QtCore import QEasingCurve, QPoint, QPointF, QRect, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractButton, QLabel, QLayout, QPushButton, QScrollArea, QSizePolicy, QSlider, QWidget,
)

from profiles import KEYS, PRESETS, mix
from languages import tr
from theme import FONT, icon_font

NO_PEN = Qt.PenStyle.NoPen
CENTER = Qt.AlignmentFlag.AlignCenter
ACCENT = "#a8bbff"


def font(size, bold=False):
    f = QFont(FONT)
    f.setPixelSize(size)
    return f


def logo():
    """The "r." mark: a light r with a cyan square, at every icon size."""
    import base64

    from logo_data import PNG

    source = QPixmap()
    source.loadFromData(base64.b64decode(PNG), "PNG")
    icon = QIcon()
    for size in (16, 20, 24, 26, 32, 40, 48, 64, 128, 256, 512):
        icon.addPixmap(
            source.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
    return icon


def key_rects(unit, left, top, gap):
    return [
        QRectF(left + x * unit + gap, top + y * unit + gap, w * unit - 2 * gap, unit - 2 * gap)
        for _, x, y, w in KEYS
    ]


class Strip(QScrollArea):
    """A row of cards that the mouse wheel moves sideways, one card a notch."""

    def __init__(self, step):
        super().__init__()
        self.step = step
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        bar = self.horizontalScrollBar()
        self.slide = QVariantAnimation(self, duration=170, easingCurve=QEasingCurve.Type.OutCubic)
        self.slide.valueChanged.connect(lambda value: bar.setValue(round(value)))
        bar.sliderPressed.connect(self.slide.stop)

    def move_by(self, distance):
        bar, slide = self.horizontalScrollBar(), self.slide
        going = slide.state() == QVariantAnimation.State.Running
        # Quick turns add up instead of starting over from where the row is now.
        goal = (slide.endValue() if going else bar.value()) + distance
        goal = float(min(bar.maximum(), max(bar.minimum(), goal)))
        slide.stop()
        slide.setStartValue(float(bar.value()))
        slide.setEndValue(goal)
        slide.start()

    def wheelEvent(self, event):
        exact, turn = event.pixelDelta(), event.angleDelta()
        event.accept()
        if not exact.isNull():  # a touchpad: it is smooth already
            self.slide.stop()
            bar = self.horizontalScrollBar()
            bar.setValue(bar.value() - (exact.x() or exact.y()))
        elif turn.x() or turn.y():
            self.move_by(-(turn.y() or turn.x()) / 120 * self.step)


class Thumbnail(QPushButton):
    WIDTH = 130

    def __init__(self, name, colors):
        super().__init__()
        self.name = name
        self.colors = colors
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.WIDTH, 78)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            c = NavButton.colors
            box = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
            p.setBrush(QColor(c.get("secondaryContainer" if self.isChecked() else "surfaceContainer", "#1f2027")))
            if self.isChecked():
                from theme import qbrush_gradient

                p.setPen(QPen(qbrush_gradient(c, box), 2.2))
            else:
                p.setPen(
                    QPen(
                        QColor(
                            c.get("primary", ACCENT)
                            if self.hasFocus()
                            else c.get("outline", "#4a4b58")
                            if self.underMouse()
                            else c.get("outlineVariant", "#2e2f39")
                        ),
                        1.2,
                    )
                )
            p.drawRoundedRect(box, 13, 13)
            p.setPen(NO_PEN)
            off = QColor(c.get("surfaceContainerHighest", "#394250"))
            for box, color in zip(key_rects(6.7, 10, 8, 0.65), self.colors):
                p.setBrush(QColor(color) if color != "#000000" else off)
                p.drawRoundedRect(box, 1.3, 1.3)
            p.setFont(font(12, True))
            p.setPen(QColor(c.get("onSurface", "#edf1ff")))
            p.drawText(
                10, 68, p.fontMetrics().elidedText(tr(self.name) if self.name in PRESETS else self.name, Qt.TextElideMode.ElideRight, self.width() - 20)
            )


class Picker(QWidget):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        self.h = 0.58
        self.s = 0.68
        self.v = 1.0
        self.drag = None
        self.setMinimumHeight(122)
        self.setMaximumHeight(320)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Насыщенность, светлота и цветовой тон")

    def set_color(self, color):
        h, s, v, _ = QColor(color).getHsvF()
        if h >= 0:
            self.h = h
        self.s, self.v = s, v
        self.update()

    def paintEvent(self, event):
        w, h = self.width() - 14, self.height() - 40
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(NO_PEN)
            field = QRectF(7, 7, w, h)
            sat = QLinearGradient(7, 0, w + 7, 0)
            sat.setColorAt(0, QColor("white"))
            sat.setColorAt(1, QColor.fromHsvF(self.h, 1, 1))
            dim = QLinearGradient(0, 7, 0, h + 7)
            dim.setColorAt(0, QColor(0, 0, 0, 0))
            dim.setColorAt(1, QColor(0, 0, 0))
            for brush in (sat, dim):
                p.setBrush(brush)
                p.drawRoundedRect(field, 8, 8)
            hue = QLinearGradient(7, 0, w + 7, 0)
            for i in range(7):
                hue.setColorAt(i / 6, QColor.fromHsvF(i / 6, 1, 1))
            p.setBrush(hue)
            p.drawRoundedRect(QRectF(7, h + 22, w, 10), 5, 5)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for pt in (
                QPointF(7 + w * self.s, 7 + (1 - self.v) * h),
                QPointF(7 + w * self.h, h + 27),
            ):
                for color, width in [("#77343434", 4), ("#ffffff", 2)]:
                    p.setPen(QPen(QColor(color), width))
                    p.drawEllipse(pt, 6, 6)

    def mousePressEvent(self, event):
        self.drag = "h" if event.position().y() > self.height() - 25 else "sv"
        self.mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag = None

    def mouseMoveEvent(self, event):
        if not self.drag:
            return
        x = max(0, min(1, (event.position().x() - 7) / (self.width() - 14)))
        if self.drag == "h":
            self.h = x
        else:
            self.s = x
            self.v = 1 - max(0, min(1, (event.position().y() - 7) / (self.height() - 40)))
        self.changed.emit(QColor.fromHsvF(self.h, self.s, self.v).name())
        self.update()


class Keyboard(QWidget):
    edited = Signal(list)
    sampled = Signal(str)
    selected = Signal(int)

    def __init__(self, colors):
        super().__init__()
        self.colors = colors
        self.brightness = 100
        self.inks = ["#6ce0ff", "#bc76ff"]
        self.ink = 0
        self.mode = "brush"
        self.selection = set()
        self.hover = None
        self.start = None
        self.preview = None
        self.setMinimumHeight(215)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Клавиатура Rainy 75 Pro, 81 клавиша")

    def refresh(self):
        """Repaint the keys only, not the settings panel floating below them."""
        self.update(self.case.toAlignedRect())

    def release(self):
        """Forget cached pictures while the window is hidden."""
        self.layers = None
        self.sprites = {}

    def resizeEvent(self, event):
        self.layout_keys()

    def layout_keys(self):
        overlay = getattr(self, "overlay", None)
        # Keys never hide under a floating panel: leave room for all of it.
        if overlay is not None:
            overlay.layout().activate()  # its rows may have changed just now
        inset = overlay.sizeHint().height() + 8 if overlay is not None else 0
        # The case and some air around it, or its shadow would end in a hard line.
        # Above a floating panel the shadow has the panel's room to fade in.
        self.unit = min((self.width() - 44) / 16.4, (self.height() - inset - (32 if overlay is not None else 42)) / 6.27)
        x = (self.width() - 16.4 * self.unit) / 2
        free = self.height() - inset - 6.27 * self.unit - 28
        y = 13 + free / 2 - min(3, free / 4)
        if overlay is not None:
            ow = min(self.width() - 8, max(600, int(16.4 * self.unit + 24)))
            oh = overlay.sizeHint().height()
            overlay.setGeometry((self.width() - ow) // 2, self.height() - oh - 2, ow, oh)
        self.case = QRectF(x - 13, y - 13, 16.4 * self.unit + 26, 6.27 * self.unit + 28)
        self.boxes = key_rects(self.unit, x, y, self.unit * 0.053)
        self.layers = None
        self.sprites = {}

    def set_legends(self, legends):
        self.legends = legends
        self.layers = None
        self.sprites = {}
        self.update()

    def build_layers(self):
        """Only the case is static: a plain dark plate with a hairline edge."""
        dpr = self.devicePixelRatioF()
        case = QPixmap(self.size() * dpr)
        case.setDevicePixelRatio(dpr)
        case.fill(Qt.GlobalColor.transparent)
        with QPainter(case) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            # A floating card with a soft drop shadow and a light top rim.
            body = self.case.adjusted(0.5, 0.5, -0.5, -0.5)
            p.setPen(NO_PEN)
            side = max(0.0, min(14.4, body.left() - 1, self.width() - body.right() - 1))
            above = max(0.0, min(5.8, body.top() - 1))
            below = max(0.0, min(18.7, self.height() - body.bottom() - 1))
            p.setBrush(QColor(0, 0, 0, 14))
            for i in range(6, 0, -1):
                k = i / 6
                p.drawRoundedRect(body.adjusted(-side * k, -above * k, side * k, below * k), 20 + side * k, 20 + side * k)
            p.setBrush(QColor("#1f2027"))
            p.setPen(QPen(QColor("#2e2f39"), 1))
            p.drawRoundedRect(body, 20, 20)
            rim = QLinearGradient(body.topLeft(), QPointF(body.left(), body.top() + 40))
            rim.setColorAt(0, QColor(255, 255, 255, 12))
            rim.setColorAt(1, QColor(255, 255, 255, 0))
            p.setPen(NO_PEN)
            p.setBrush(rim)
            p.drawRoundedRect(body, 20, 20)
        self.layers = case

    def lights(self):
        colors = self.preview or self.colors
        scale = self.brightness / 100
        out = []
        for c in colors:
            color = QColor(c)
            if scale != 1:
                color = QColor(
                    round(color.red() * scale), round(color.green() * scale), round(color.blue() * scale)
                )
            out.append(color)
        return out

    def label_sprite(self, i, dark, rect, caption):
        """Key labels are drawn once per size and colour, then reused."""
        cache = self.__dict__.setdefault("sprites", {})
        key = (i, dark, caption, round(rect.width()), round(rect.height()))
        sprite = cache.get(key)
        if sprite is None:
            dpr = self.devicePixelRatioF()
            sprite = QPixmap(round(rect.width() * dpr), round(rect.height() * dpr))
            sprite.setDevicePixelRatio(dpr)
            sprite.fill(Qt.GlobalColor.transparent)
            local = QRectF(0, 0, rect.width(), rect.height())
            label = KEYS[i][0]
            with QPainter(sprite) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(QColor("#111113" if dark else "#f5f5f7"))
                if caption and self.unit >= 26:
                    p.setFont(font(max(7, round(self.unit * 0.19)), True))
                    p.drawText(local.translated(0, -self.unit * 0.14), CENTER, label)
                    p.drawText(local.translated(0, self.unit * 0.16), CENTER, caption)
                else:
                    size = max(9, round(self.unit * (0.2 if len(label) > 3 else 0.27)))
                    while True:
                        p.setFont(font(size, True))
                        fits = p.fontMetrics().horizontalAdvance(label) <= rect.width() - 2
                        if fits or size <= 7:
                            break
                        size -= 1
                    if fits:  # on a tiny board no name is better than half a name
                        p.drawText(local, CENTER, label)
            cache[key] = sprite
        return sprite

    def paintEvent(self, event):
        """Flat keys: an unlit key is graphite, a lit key is filled with its
        colour. No glow, so nothing bleeds over the rest of the window."""
        if self.layers is None:
            self.build_layers()
        lights = self.lights()
        radius = self.unit * 0.14
        legends = getattr(self, "legends", {})
        unlit = QColor("#2b2c36")
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.drawPixmap(0, 0, self.layers)
            pressing = getattr(self, "pressing", None) or {}
            accent = QColor(NavButton.colors.get("primary", "#2ee6ff"))
            for i, (rect, light) in enumerate(zip(self.boxes, lights)):
                lit = light.value() > 8
                fill = QColor(light) if lit else unlit
                if lit and light.value() < 110:
                    # Dim LEDs still read as their colour on screen.
                    h, s, v, _ = light.getHsvF()
                    fill = QColor.fromHsvF(max(h, 0), s, 0.25 + v * 0.75)
                p.setPen(NO_PEN)
                k = pressing.get(i, 0.0)
                if k:
                    # A pressed key sinks in a little and glows with the accent.
                    sink = self.unit * 0.075 * k
                    box = rect.adjusted(sink, sink, -sink, -sink)
                    glow = QColor(accent)
                    for grow, alpha in ((4.0, 40), (2.0, 80)):
                        glow.setAlpha(int(alpha * k))
                        p.setBrush(glow)
                        p.drawRoundedRect(box.adjusted(-grow, -grow, grow, grow), radius + grow, radius + grow)
                    p.setBrush(fill.darker(100 + int(25 * k)))
                    p.drawRoundedRect(box, radius, radius)
                    ring = QColor(accent)
                    ring.setAlpha(int(255 * k))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(ring, 2))
                    p.drawRoundedRect(box.adjusted(1, 1, -1, -1), radius, radius)
                    p.setPen(NO_PEN)
                else:
                    p.setBrush(fill)
                    p.drawRoundedRect(rect, radius, radius)
                if i in self.selection or i == self.hover:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.setPen(QPen(QColor("#ffffff"), 2 if i in self.selection else 1))
                    p.drawRoundedRect(rect.adjusted(1, 1, -1, -1), radius, radius)
                luma = 0.299 * fill.red() + 0.587 * fill.green() + 0.114 * fill.blue()
                p.drawPixmap(rect.topLeft(), self.label_sprite(i, luma > 150, rect, legends.get(i)))
            if self.start is not None and self.mode == "select":
                accent = QColor(NavButton.colors.get("primary", "#ff3d7f"))
                p.setPen(QPen(accent, 1.4, Qt.PenStyle.DashLine))
                accent.setAlpha(34)
                p.setBrush(accent)
                p.drawRect(QRectF(self.start, self.last).normalized())
            note = getattr(self, "note", "")
            if note:
                p.setFont(font(15, True))
                p.setPen(QColor("#d9dbe6"))
                band = QRectF(self.case.left(), self.case.center().y() - 22, self.case.width(), 44)
                p.fillRect(band, QColor(21, 22, 27, 220))
                p.drawText(band, CENTER, note)

    def hit(self, pt):
        for i, box in enumerate(self.boxes):
            if box.contains(pt):
                return i

    def select(self, indices):
        self.selection = set(indices)
        self.selected.emit(len(self.selection))
        self.update()

    def apply_to(self, indices, color):
        colors = self.colors.copy()
        for i in indices:
            colors[i] = color
        self.edited.emit(colors)

    def mousePressEvent(self, e):
        point = e.position()
        i = self.hit(point)
        if e.button() == Qt.MouseButton.RightButton:
            if i is not None:
                self.sampled.emit(self.colors[i])
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.start = self.last = point
        self.base = (
            self.selection.copy() if e.modifiers() & Qt.KeyboardModifier.ControlModifier else set()
        )
        self.preview = self.colors.copy()
        self.mouseMoveEvent(e)

    def mouseMoveEvent(self, e):
        point = e.position()
        self.hover = self.hit(point)
        if self.start is not None:
            if self.mode == "select":
                area = QRectF(self.start, point).normalized().adjusted(-1, -1, 1, 1)
                self.select(self.base ^ {i for i, b in enumerate(self.boxes) if area.intersects(b)})
            elif self.mode == "gradient":
                delta = point - self.start
                length = QPointF.dotProduct(delta, delta)
                if length > 4:
                    for i in self.selection or range(81):
                        ratio = (
                            QPointF.dotProduct(self.boxes[i].center() - self.start, delta) / length
                        )
                        self.preview[i] = mix(*self.inks, ratio)
            else:
                delta = point - self.last
                steps = max(1, int(delta.manhattanLength() / (self.unit * 0.25)))
                for step in range(1, steps + 1):
                    i = self.hit(self.last + delta * (step / steps))
                    if i is not None and (not self.selection or i in self.selection):
                        self.preview[i] = "#000000" if self.mode == "erase" else self.inks[self.ink]
            self.last = point
        self.update()

    def mouseReleaseEvent(self, e):
        if self.start is not None and e.button() == Qt.MouseButton.LeftButton:
            self.mouseMoveEvent(e)
            colors = self.preview
            self.preview = self.start = None
            if colors != self.colors:
                self.edited.emit(colors)
            self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()


class FlowLayout(QLayout):
    """Lays children out left to right and wraps them onto new lines."""

    def __init__(self, parent=None, spacing=6):
        super().__init__(parent)
        self.items = []
        self.gap = spacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, index):
        return self.items[index] if 0 <= index < len(self.items) else None

    def takeAt(self, index):
        return self.items.pop(index) if 0 <= index < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self.arrange(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self.arrange(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self.items:
            size = size.expandedTo(item.minimumSize())
        return size

    def arrange(self, rect, test):
        x, y, line = rect.x(), rect.y(), 0
        for item in self.items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x = rect.x()
                y += line + self.gap
                line = 0
            if not test:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.gap
            line = max(line, hint.height())
        return y + line - rect.y()


class NavButton(QAbstractButton):
    """Material 3 navigation rail destination: an icon in a pill indicator
    over its label."""

    colors = {}

    def __init__(self, glyph, text):
        super().__init__()
        self.glyph = glyph
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(84, 66)
        self.setAccessibleName(text)

    def paintEvent(self, event):
        c = self.colors
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pill = QRectF((self.width() - 56) / 2, 6, 56, 32)
            if self.isChecked():
                p.setBrush(QColor(c.get("secondaryContainer", "#444")))
                p.setPen(NO_PEN)
                p.drawRoundedRect(pill, 16, 16)
            elif self.underMouse():
                hover = QColor(c.get("onSurface", "#fff"))
                hover.setAlphaF(0.08)
                p.setBrush(hover)
                p.setPen(NO_PEN)
                p.drawRoundedRect(pill, 16, 16)
            icon = QFont(icon_font())
            icon.setPixelSize(20)
            p.setFont(icon)
            p.setPen(QColor(c.get("onSecondaryContainer" if self.isChecked() else "onSurfaceVariant", "#ccc")))
            p.drawText(pill, CENTER, self.glyph)
            p.setFont(font(12, True))
            p.setPen(QColor(c.get("onSurface" if self.isChecked() else "onSurfaceVariant", "#ccc")))
            p.drawText(QRectF(0, 42, self.width(), 20), CENTER, self.text())

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()


class SmoothSlider(QSlider):
    """An iOS-like slider: a round white knob with a soft shadow that grows a
    little, with a springy ease, while held; clicks on the track glide the
    knob there; dragging follows the pointer with light smoothing. Keeps the
    QSlider API (valueChanged, sliderReleased, isSliderDown...)."""

    accent = "#0a84ff"
    KNOB = 9.0

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.gradient = None  # [(stop, colour), ...] instead of the accent fill
        self.shown = 0.0  # knob position as a value, animated
        self.scale = 1.0
        self.hovered = 0.0
        # +2 px of shadow offset below the knob, +2 spare on each side.
        self.setMinimumHeight(round(2 * (self.KNOB * self.GROWN + self.SHADOW) + 3))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        # Keys typed to try an effect must not move sliders.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.glide = QVariantAnimation(self, duration=220)
        self.glide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.glide.valueChanged.connect(self._shown)
        self.grow = QVariantAnimation(self, duration=260)
        self.grow.setEasingCurve(QEasingCurve.Type.OutBack)
        self.grow.valueChanged.connect(self._scaled)
        self.hover_anim = QVariantAnimation(self, duration=160)
        self.hover_anim.valueChanged.connect(self._hover)
        self.dragging = False

    def sliderChange(self, change):
        # Not the signal: values are also set while signals are blocked.
        if change == QSlider.SliderChange.SliderValueChange:
            self._follow(self.value())
        super().sliderChange(change)

    # -- animation hooks -----------------------------------------------------
    def _shown(self, value):
        self.shown = float(value)
        self.update()

    def _scaled(self, value):
        self.scale = float(value)
        self.update()

    def _hover(self, value):
        self.hovered = float(value)
        self.update()

    def _animate(self, anim, start, end, duration=None):
        anim.stop()
        if duration:
            anim.setDuration(duration)
        anim.setStartValue(float(start))
        anim.setEndValue(float(end))
        anim.start()

    def _follow(self, value):
        if not self.isVisible():
            # Being built: it appears where it belongs instead of travelling there.
            self.glide.stop()
            self.shown = float(value)
            return
        # Dragging: a short glide keeps the knob soft but close to the pointer.
        self._animate(self.glide, self.shown, value, 70 if self.dragging else 220)

    def showEvent(self, event):
        self.shown = float(self.value())
        super().showEvent(event)

    # -- geometry ------------------------------------------------------------
    # The knob grows to 1.28x while held and casts a shadow 4 px wide: the
    # track ends far enough from the widget's edges that none of it is cut.
    GROWN = 1.28
    SHADOW = 3.0

    def _span(self):
        pad = self.KNOB * self.GROWN + self.SHADOW + 2
        return pad, self.width() - pad

    def _x(self, value):
        left, right = self._span()
        span = max(1, self.maximum() - self.minimum())
        return left + (right - left) * (value - self.minimum()) / span

    def _value_at(self, x):
        left, right = self._span()
        t = min(1.0, max(0.0, (x - left) / max(1.0, right - left)))
        return round(self.minimum() + t * (self.maximum() - self.minimum()))

    # -- input ---------------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self.isEnabled():
            return super().mousePressEvent(event)
        self.dragging = True
        self.setSliderDown(True)
        self._animate(self.grow, self.scale, self.GROWN)
        self.setValue(self._value_at(event.position().x()))
        event.accept()

    def mouseMoveEvent(self, event):
        if self.dragging:
            self.setValue(self._value_at(event.position().x()))
            event.accept()

    def mouseReleaseEvent(self, event):
        if self.dragging and event.button() == Qt.MouseButton.LeftButton:
            self.dragging = False
            self._animate(self.grow, self.scale, 1.0)
            self.setSliderDown(False)
            self._animate(self.glide, self.shown, self.value(), 160)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def enterEvent(self, event):
        self._animate(self.hover_anim, self.hovered, 1.0)

    def leaveEvent(self, event):
        self._animate(self.hover_anim, self.hovered, 0.0)

    def wheelEvent(self, event):
        steps = 1 if event.angleDelta().y() > 0 else -1
        self.setValue(self.value() + steps * max(1, self.singleStep()))
        event.accept()

    # -- painting ------------------------------------------------------------
    def paintEvent(self, event):
        from PySide6.QtGui import QBrush

        left, right = self._span()
        cy = self.height() / 2
        thick = 5 + 2 * self.hovered if not self.gradient else 8 + 2 * self.hovered
        # The track reaches one knob radius past the knob's travel, so the
        # knob never hangs over the ends of the bar.
        track = QRectF(left - self.KNOB, cy - thick / 2, right - left + 2 * self.KNOB, thick)
        x = self._x(self.shown)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(NO_PEN)
            if self.gradient:
                grad = QLinearGradient(track.topLeft(), track.topRight())
                for stop, colour in self.gradient:
                    grad.setColorAt(stop, QColor(colour))
                p.setBrush(QBrush(grad))
                p.drawRoundedRect(track, thick / 2, thick / 2)
            else:
                p.setBrush(QColor("#32333e"))
                p.drawRoundedRect(track, thick / 2, thick / 2)
                fill = QRectF(track.left(), track.top(), max(thick, x - track.left() + self.KNOB * 0.5), thick)
                if self.isEnabled():
                    p.setBrush(QColor(self.accent))
                else:
                    p.setBrush(QColor("#4a4b58"))
                p.drawRoundedRect(fill, thick / 2, thick / 2)
            r = self.KNOB * self.scale
            for i, alpha in enumerate((10, 16, 24)):
                spread = 4 - i * 1.3
                p.setBrush(QColor(0, 0, 0, alpha))
                p.drawEllipse(QPointF(x, cy + 1.5), r + spread, r + spread)
            p.setBrush(QColor("#ffffff") if self.isEnabled() else QColor("#8e8e93"))
            p.drawEllipse(QPointF(x, cy), r, r)
            if self.gradient:
                # The knob shows the colour under it, as iOS colour sliders do.
                grad = QLinearGradient(track.topLeft(), track.topRight())
                for stop, colour in self.gradient:
                    grad.setColorAt(stop, QColor(colour))
                p.setBrush(QBrush(grad))
                p.drawEllipse(QPointF(x, cy), r * 0.62, r * 0.62)


class ConnectionBadge(QLabel):
    clicked = Signal()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def __init__(self, value):
        super().__init__(value)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(30)
        self.setContentsMargins(24, 0, 12, 0)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

    def paintEvent(self, event):
        online = not self.property("offline")
        ink = QColor("#48dcad" if online else "#acb0bf")
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            p.setPen(NO_PEN)
            p.setBrush(QColor("#182e2c" if online else "#282932"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 10, 10)
            p.setBrush(ink)
            p.drawEllipse(QPointF(13, self.height() / 2), 3, 3)
            p.setPen(ink)
            p.drawText(self.contentsRect(), Qt.AlignCenter, self.text())


class BatteryBadge(QAbstractButton):
    """Vector battery, with a continuous charge fill and an optional power cable."""
    def __init__(self):
        super().__init__()
        self.level = None
        self.charging = False
        self.setFixedSize(84, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Заряд батареи")

    def display(self, level, charging, status):
        self.level = level
        self.charging = charging
        self.setText("—" if level is None else status if charging else f"{level}%")
        self.setFixedWidth(50 + self.fontMetrics().horizontalAdvance(status) if charging else 84)
        self.setToolTip(tr("Заряд батареи") + (" · " + status if status else ""))
        self.update()

    def paintEvent(self, event):
        n = 100 if self.charging else self.level  # no level is known until the charger is off
        color = QColor("#989faa" if n is None else "#fa737d" if n <= 10 else
                       "#efb460" if n <= 20 else "#53d5a5")
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setRenderHint(QPainter.TextAntialiasing)
            p.setPen(NO_PEN)
            p.setBrush(QColor("#333540" if self.underMouse() else "#252730"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5,.5,-.5,-.5), 9, 9)
            p.setPen(QPen(QColor("#adb2bf"), 1.3))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(10,9,22,12), 3, 3)
            p.setPen(NO_PEN)
            p.setBrush(QColor("#adb2bf"))
            p.drawRoundedRect(QRectF(33.5,13,2,4), 1, 1)
            if n:
                p.setBrush(color)
                p.drawRoundedRect(QRectF(12,11,max(1,18*n/100),8), 1.5,1.5)
            if self.charging:
                p.setBrush(Qt.NoBrush)
                for ink in ("#252730","#ffffff"):
                    p.setPen(QPen(QColor(ink), 3.5 if ink=="#252730" else 1.5))
                    p.drawPolyline([QPointF(22,10), QPointF(19,15), QPointF(23,15), QPointF(20,20)])
            p.setPen(QColor("#ebedf4"))
            p.drawText(QRectF(38,0,self.width()-42,30),Qt.AlignCenter,self.text())
