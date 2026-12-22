import ctypes
import math
import time
from ctypes import wintypes

from PySide6.QtCore import QObject, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QComboBox,
    QFrame,
    QGridLayout,
    QSizePolicy,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import fx
import layers
import mix
import protocol
from layer_panel import LayerPanel
from profiles import read_json
import languages
from languages import tr, localize
from native import DEFAULT, EFFECTS
from profiles import KEYS, PRESETS, PROFILE, write_profile
from widgets import Keyboard, SmoothSlider


class _ClickOnly(QObject):
    """Search fields take the caret only when clicked. Esc, or a click
    anywhere else, gives it back, so typing never lands in them by itself."""

    fields = []

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication

        focused = QApplication.focusWidget()
        if focused in self.fields:
            if event.type() == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget):
                if obj is not focused and not focused.isAncestorOf(obj):
                    focused.clearFocus()
            elif (
                event.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride)
                and obj is focused
                and event.key() == Qt.Key.Key_Escape
            ):
                event.accept()
                focused.clearFocus()
                return True
        return False


_click_only = None


def click_only(edit):
    global _click_only
    from PySide6.QtWidgets import QApplication

    if _click_only is None:
        _click_only = _ClickOnly()
        QApplication.instance().installEventFilter(_click_only)
    edit.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
    _ClickOnly.fields.append(edit)


def no_key_focus(root):
    """Buttons, switches and lists answer the mouse only, so Space, Enter,
    letters and arrows typed to try an effect never press or pick anything."""
    from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QAbstractSlider

    for kind in (QAbstractButton, QAbstractItemView, QAbstractSlider):
        for widget in root.findChildren(kind):
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)


def text(s, style="sub"):
    l = QLabel(tr(s))
    l.source_text = s
    l.setObjectName(style)
    return l


def btn(s, fn, primary=False):
    b = QPushButton(tr(s))
    b.source_text = s
    b.clicked.connect(lambda: fn())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if primary:
        b.setObjectName("primary")
    return b


class ColorStop(QPushButton):
    """Paint the swatch at the display's native scale, including fractional DPI."""

    def __init__(self, colour):
        super().__init__()
        self.colour = QColor(colour)
        self.setStyleSheet("QPushButton { padding:0; min-height:0; border:none; }")
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(tr("Цвет") + " " + self.colour.name().upper())
        self.setToolTip(self.colour.name().upper() + " · " + tr("Нажми, чтобы изменить. Перетащи, чтобы поменять местами. Правая кнопка — убрать"))

    # Dragged along its row, a colour changes places with its neighbours.
    ordered = Signal(bool)  # True: the hand let go
    dots = ()  # all of the row, in their order
    grip = None  # where the dot was taken
    homes = None  # the places in the row, while it is dragged

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.grip = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.grip is None or len(self.dots) < 2:
            super().mouseMoveEvent(event)
            return
        if self.homes is None:
            if abs(event.position().x() - self.grip.x()) < QApplication.startDragDistance():
                super().mouseMoveEvent(event)
                return
            self.homes = [dot.pos() for dot in self.dots]
            self.setDown(False)  # no click when it is let go
            self.setCursor(Qt.ClosedHandCursor)
            self.raise_()
        x = self.mapToParent(event.position().toPoint()).x() - self.grip.x()
        x = max(self.homes[0].x(), min(self.homes[-1].x(), x))
        self.move(x, self.homes[0].y())
        place = min(range(len(self.homes)), key=lambda n: abs(self.homes[n].x() - x))
        if place != self.dots.index(self):
            self.dots.remove(self)
            self.dots.insert(place, self)
            for dot, home in zip(self.dots, self.homes):
                if dot is not self:
                    dot.slide(home)
            self.ordered.emit(False)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.grip = None
            if self.homes is not None:
                self.homes = None
                self.ordered.emit(True)
                return
        super().mouseReleaseEvent(event)

    def slide(self, home):
        self.glide = QPropertyAnimation(self, b"pos", self)
        self.glide.setDuration(120)
        self.glide.setEndValue(home)
        self.glide.start()

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            inset = 2.5 if self.isDown() else 1.0
            circle = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
            painter.setPen(Qt.NoPen)
            painter.setBrush(self.colour)
            painter.drawEllipse(circle)
            if self.underMouse() or self.hasFocus():
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor("white"), 1.5))
                painter.drawEllipse(circle)
            elif self.colour.lightness() < 65:
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(QColor(255, 255, 255, 85), 1.0))
                painter.drawEllipse(circle)


def panel(host=None):
    """A Material 3 surface card for content."""
    p = QFrame()
    p.setObjectName("card")
    layout = QVBoxLayout(p)
    layout.setContentsMargins(10, 10, 10, 10)
    layout.setSpacing(6)
    return p, layout


def segmented(options):
    """iOS segmented control: one grey track, the chosen segment raised."""
    from PySide6.QtWidgets import QButtonGroup

    frame = QFrame()
    frame.setObjectName("segmented")
    row = QHBoxLayout(frame)
    row.setContentsMargins(2, 2, 2, 2)
    row.setSpacing(2)
    group = QButtonGroup(frame)
    buttons = []
    for caption, callback in options:
        b = btn(caption, callback)
        b.setObjectName("segbtn")
        b.setCheckable(True)
        group.addButton(b)
        row.addWidget(b)
        buttons.append(b)
    return frame, buttons


def horizontal(layout):
    line = QHBoxLayout()
    line.setSpacing(7)
    layout.addLayout(line)
    return line


class Preview(Keyboard):
    dragged = None  # called for every further key while the button is held
    last_key = None

    def mousePressEvent(self, e):
        i = self.last_key = self.hit(e.position())
        if i is not None and hasattr(self, "clicked"):
            self.clicked(i)

    def mouseMoveEvent(self, e):
        self.hover = self.hit(e.position())
        if self.dragged and e.buttons() & Qt.LeftButton and self.hover not in (None, self.last_key):
            self.last_key = self.hover
            self.dragged(self.hover)
        self.update()


REACTIVE = {7, 8, 9, 17}  # stock effects that light up on key presses
PATTERNS = ["Полосы", "Волна", "Круги", "Перелив", "Мерцание", "Статично"]
PALETTES = {
    "Закат": ["#ff5e3a", "#ff2a68", "#8a2be2"],
    "Океан": ["#00c6ff", "#0072ff", "#00ffd5"],
    "Неон": ["#ff00e6", "#00f0ff", "#fffb00"],
    "Лава": ["#ff2200", "#ff8800", "#ffd000"],
    "Лес": ["#00ff87", "#0bab64", "#60efff"],
    "Синтвейв": ["#ff2bd6", "#7b2fff", "#00e5ff"],
    "Лёд": ["#ffffff", "#9fe7ff", "#4aa8ff"],
    "Конфеты": ["#ff9ad5", "#c3a6ff", "#9ae6ff"],
    "Матрица": ["#00ff41", "#d4ffd4"],
    "Огонь": ["#ff0000", "#ff6a00", "#ffc800", "#fff3b0"],
    "Светофор": ["#2ee6a6", "#ffd23f", "#ff2d4a"],
    "Полиция": ["#ff0030", "#0050ff"],
    "Мята": ["#4dffb8", "#1fd1a0", "#17a8e8"],
    "Белый": ["#ffffff"],
}


def checked_cfg(data):
    """Saved PC effect settings: {"fx": {effect id: {param: value}}}. The old
    single-gradient format is moved into the gradient effect."""
    cfg = {"fx": {}}
    if not isinstance(data, dict):
        return cfg
    saved = data.get("fx")
    if not isinstance(saved, dict) and "stops" in data:
        saved = {"gradient": {**data, "size": data.get("scale", 2)}}
    if not isinstance(saved, dict):
        return cfg
    for key, values in saved.items():
        effect = fx.BY_ID.get(key)
        if effect is None or not isinstance(values, dict):
            continue
        clean = {}
        for prm in effect.params:
            if prm.key in values:
                clean[prm.key] = prm.check(values[prm.key])
        stops = values.get("stops")
        if effect.palette and isinstance(stops, list):
            stops = [QColor(c).name() for c in stops if isinstance(c, str) and QColor(c).isValid()]
            if 1 <= len(stops) <= 6:
                clean["stops"] = stops
        cfg["fx"][key] = clean
    return cfg


def scaled(frame, level):
    """What the Rainy Studio firmware sends to the LEDs for a custom frame."""
    level = max(0, min(9, level))
    return bytes(x * level * 57 >> 9 for x in frame)


LIFT = [round(255 * math.sqrt(v / 255)) for v in range(256)]


def shown(frame):
    """LED values to screen colors. LEDs look brighter than linear sRGB values,
    so dim levels are lifted with a square root instead of staying near black."""
    text = bytes(frame).translate(bytes(LIFT)).hex()
    return ["#" + text[i : i + 6] for i in range(0, len(text), 6)]


class Effects(QWidget):
    """Keyboard effects run on the keyboard: choosing one applies it and the
    preview mirrors the real LED buffer. PC effects have settings kept here.
    From firmware V8 on the keyboard draws them too: it gets the settings and the
    levels of sound and load, and the preview is the same effect computed here.
    Older firmware gets every frame, and the preview is the confirmed frame."""

    TOUCH = 2.0  # seconds between signs of life while the keyboard draws

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.streaming = False
        self.locked = False  # factory firmware: only its own effects
        self.steered = None  # what the keyboard draws now: (mix, brightness)
        self.steered_at = 0.0
        self.dirty = False
        self.syncing = False
        self.online_preview = False
        self.started = time.monotonic()
        self.cfg = checked_cfg({})
        self.engine = fx.Engine()
        grid = QHBoxLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(10)
        rail, nav = panel(host)
        rail.setFixedWidth(204)
        self.builder = btn("Конструктор", self.toggle_layers)
        self.builder.setObjectName("tonal")
        nav.addWidget(self.builder)
        self.layers = LayerPanel(self)
        self.layers.hide()
        nav.addWidget(self.layers,1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск эффекта")
        self.search.setClearButtonEnabled(True)
        click_only(self.search)
        self.search.textChanged.connect(self.filter_list)
        nav.addWidget(self.search)
        self.list = QListWidget()
        # Typing must never pick another effect (type-ahead, arrow keys):
        # the list follows the mouse only.
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        # Sorted: "off" first, then the effects that play by themselves and
        # the ones that answer key presses, each alphabetically, then PC effects.
        self.rows = {}

        def entry(caption, data):
            item = QListWidgetItem(tr(caption))
            item.setData(Qt.ItemDataRole.UserRole + 1, caption)
            item.setData(Qt.ItemDataRole.UserRole, data)
            self.list.addItem(item)
            self.rows[data] = self.list.count() - 1

        def section(caption):
            header = QListWidgetItem(tr(caption))
            header.setData(Qt.ItemDataRole.UserRole + 1, caption)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            header.setForeground(QColor("#6f7180"))
            f = header.font()
            f.setPixelSize(11)
            header.setFont(f)
            header.setSizeHint(QSize(0, 38))  # air above, the caption near its group
            header.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
            self.list.addItem(header)

        entry("Конструктор", ("pc", -1))
        self.list.item(0).setHidden(True)
        entry(EFFECTS[0], 0)
        section("САМИ ПО СЕБЕ")
        for mode in sorted((m for m in range(1, len(EFFECTS)) if m not in REACTIVE), key=lambda m: EFFECTS[m]):
            entry(EFFECTS[mode], mode)
        section("ОТ НАЖАТИЙ")
        for mode in sorted(REACTIVE, key=lambda m: EFFECTS[m]):
            entry(EFFECTS[mode], mode)
        for group in fx.GROUPS:
            section(group)
            for k, effect in enumerate(fx.EFFECTS):
                if effect.group == group:
                    entry(effect.name, ("pc", k))
        nav.addWidget(self.list)
        self.get = btn("Установить прошивку", lambda: host.switch(5), True)
        self.get.setStyleSheet("padding:7px 8px;")
        self.get.hide()
        nav.addWidget(self.get)
        grid.addWidget(rail)
        area = QVBoxLayout()
        area.setSpacing(5)
        grid.addLayout(area, 1)
        line = horizontal(area)
        self.title = text("Волна", "title")
        line.addWidget(self.title)
        line.addStretch()
        self.source = text("")
        line.addWidget(self.source)
        self.reset_button = btn("Сбросить", self.reset_effect)
        self.reset_button.setObjectName("text")
        self.reset_button.setToolTip("Вернуть настройки этого эффекта по умолчанию")
        line.addWidget(self.reset_button)
        self.board = Preview(["#000000"] * 81)
        self.board.setCursor(Qt.CursorShape.ArrowCursor)
        area.addWidget(self.board, 1)
        self.desc = text("")
        self.desc.setWordWrap(True)
        area.addWidget(self.desc)
        self.custom = self.build_custom()
        area.addWidget(self.custom)
        # Floating glass capsule over the bottom of the preview, iOS style.
        from glass import CLEAR, GlassPanel

        controls = GlassPanel(host, radius=18, variant=CLEAR)
        controls.setParent(self.board)
        layout = QVBoxLayout(controls)
        layout.setContentsMargins(14, 5, 8, 5)
        bar = horizontal(layout)
        self.bar = bar
        self.board.overlay = controls
        self.sliders = []
        self.captions = []
        for name, limit, value in [("Яркость", 9, 7), ("Скорость", 4, 2)]:
            col = QVBoxLayout()
            col.setSpacing(0)
            if not self.sliders:
                self.brightness_box = col
            bar.addLayout(col, 1)
            caption = text(tr(name) + "   " + str(value), "heading")
            slider = SmoothSlider()
            slider.setRange(0, limit)
            slider.setValue(value)
            slider.setAccessibleName(name)
            slider.valueChanged.connect(lambda v, l=caption, n=name: l.setText(f"{tr(n)}   {v}"))
            col.addWidget(caption)
            col.addWidget(slider)
            self.sliders.append(slider)
            self.captions.append(caption)
        self.sliders[0].valueChanged.connect(self.level_changed)
        self.sliders[1].valueChanged.connect(self.speed_changed)
        # Colour of the keyboard's own effects (VIA hue / saturation, 0..255).
        tint_bar = horizontal(layout)
        layout.setSpacing(2)
        self.color_boxes = []
        self.hue = self.sat = None
        for name in ("Оттенок", "Насыщенность"):
            col = QVBoxLayout()
            col.setSpacing(0)
            caption = text(name, "heading")
            slider = SmoothSlider()
            slider.setRange(0, 255)
            slider.setAccessibleName(name)
            col.addWidget(caption)
            col.addWidget(slider)
            tint_bar.addLayout(col, 1)
            self.color_boxes.append((caption, slider))
        self.hue = self.color_boxes[0][1]
        self.sat = self.color_boxes[1][1]
        self.hue.setObjectName("hue")
        self.hue.gradient = [(i / 6, QColor.fromHsvF(i / 6 % 1, 1, 1).name()) for i in range(7)]
        self.hue.setValue(0)
        self.sat.setValue(255)
        self.hue.valueChanged.connect(self.color_changed)
        self.sat.valueChanged.connect(self.color_changed)
        self.color_push = QTimer(self, singleShot=True, interval=220)
        self.color_push.timeout.connect(
            lambda: self.host.native("color", (self.hue.value(), self.sat.value()))
        )
        self.tint_sat()
        self.apply = btn("Запустить", self.send, True)
        bar.addWidget(self.apply)
        self.push = QTimer(self, singleShot=True, interval=260)
        self.push.timeout.connect(self.push_native)
        self.level_push = QTimer(self, singleShot=True, interval=260)
        self.level_push.timeout.connect(
            lambda: self.host.native("level", max(1, self.sliders[0].value()))
        )
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.tick)
        self.list.currentRowChanged.connect(self.row_changed)
        self.load((1, 7, 2))

    # -- state ---------------------------------------------------------------
    def data(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def pc_kind(self):
        data = self.data()
        return data[1] if isinstance(data, (tuple, list)) else None

    def mode(self):
        data = self.data()
        return data if isinstance(data, int) else None

    def select_mode(self, mode):
        if mode in self.rows:
            self.list.setCurrentRow(self.rows[mode])

    def lock(self, locked):
        """Factory firmware shows its own effects only. What needs ours is grey."""
        if locked == self.locked:
            return
        self.locked = locked
        if locked:
            if self.streaming:
                self.host.resume_effect = self.host.running_effect()
                self.stop()
            if self.pc_kind() is not None:
                self.syncing = True
                self.select_mode(1)
                self.syncing = False
                self.host.connection.submit("settings")  # which one it really is
        tip = tr("Нужна прошивка Rainy Studio") if locked else ""
        for data, row in self.rows.items():
            if isinstance(data, tuple):
                item = self.list.item(row)
                item.setFlags(Qt.ItemFlag.NoItemFlags if locked else
                              Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                item.setData(Qt.ItemDataRole.ForegroundRole, QColor("#565865") if locked else None)
                item.setToolTip(tip)
        self.builder.setEnabled(not locked)
        self.builder.setToolTip(tip)
        self.get.setVisible(locked)
        self.refresh()
        if not locked and self.host.resume_effect and not self.host.retrying:
            QTimer.singleShot(0, self.host.resume)

    def load(self, values):
        """Show the keyboard's settings without sending anything back."""
        if self.streaming or self.pc_kind() is not None:
            # A PC effect is being looked at or played: don't jump away from it.
            return
        self.syncing = True
        self.select_mode(values[0])
        for slider, v in zip(self.sliders, values[1:3]):
            slider.setValue(v)
        if len(values) >= 5 and not self.color_push.isActive():
            self.hue.setValue(values[3])
            self.sat.setValue(values[4])
            self.tint_sat()
        self.syncing = False
        self.dirty = False
        self.refresh()

    def toggle_layers(self):
        if self.pc_kind() == -1:
            self.layer_view(self.layers.isHidden())
            self.refresh()
        else:
            self.select_mode(("pc",-1))

    def layer_view(self, enabled):
        self.layers.setVisible(enabled)
        if enabled:
            self.layers.update_zone()
        else:
            self.board.select([])
        self.search.setVisible(not enabled)
        self.list.setVisible(not enabled)
        self.builder.setText(tr("К списку эффектов" if enabled else "Конструктор"))
        # The mix has no row in the list, so its button shows that it is chosen.
        current = not enabled and self.pc_kind() == -1
        if bool(self.builder.property("current")) != current:
            self.builder.setProperty("current", current)
            self.builder.style().unpolish(self.builder)
            self.builder.style().polish(self.builder)
        self.board.clicked = self.layers.key if enabled else lambda k: None
        self.board.dragged = self.layers.sweep if enabled else None
        self.board.setCursor(Qt.PointingHandCursor if enabled else Qt.ArrowCursor)

    def row_changed(self, row):
        self.layer_view(self.pc_kind()==-1)
        if self.pc_kind() is None and self.streaming:
            self.stop()
        if not self.syncing and self.pc_kind() is None:
            self.dirty = True
            self.push.start()
        self.refresh()
        if self.streaming:
            self.host.persist()

    def level_changed(self, value):
        if self.syncing:
            return
        if self.pc_kind() is None:
            self.dirty = True
            self.push.start()
        elif self.streaming and value:
            self.level_push.start()

    def speed_changed(self, value):
        if not self.syncing and self.pc_kind() is None:
            self.dirty = True
            self.push.start()

    def tint_sat(self):
        hue = QColor.fromHsvF(self.hue.value() / 255, 1, 1).name()
        self.sat.gradient = [(0, "#ffffff"), (1, hue)]
        self.sat.update()

    def color_changed(self, *args):
        self.tint_sat()
        if not self.syncing and self.pc_kind() is None:
            self.color_push.start()

    def push_native(self):
        if self.mode() is not None:
            self.host.native("effects", (self.mode(), *(s.value() for s in self.sliders)))

    def refresh(self):
        kind = self.pc_kind()
        item = self.list.currentItem()
        editing = kind == -1 and not self.layers.isHidden()
        self.title.setText((item.text() if item else "") + (
            "  ·  " + tr(layers.CATALOG[self.layers.item["effect"]].name) if editing and self.layers.item else ""))
        empty = kind == -1 and not self.layers.item
        off = self.mode() == 0
        # Next to the list of effects the settings of some layer would say nothing.
        for view in (self.custom, self.reset_button):
            view.setVisible(editing and not empty or kind not in (None, -1))
        self.brightness_box.setDirection(QBoxLayout.LeftToRight if kind is not None else QBoxLayout.TopToBottom)
        if kind is not None and getattr(self, "shown_kind", None) != kind:
            self.show_cfg()
        self.apply.setVisible(kind is not None)
        self.apply.setEnabled(self.streaming or not empty)
        for w in (self.captions[1], self.sliders[1]):
            w.setVisible(kind is None)
        self.bar.setStretch(1, 1 if kind is None else 0)
        for caption, slider in self.color_boxes:
            caption.setVisible(kind is None and not off)
            slider.setVisible(kind is None and not off)
        self.source.setText(tr("Превью на ПК") if kind is not None else "")
        self.apply.setText(tr("Остановить" if self.streaming else "Запустить на клавиатуре"))
        self.sliders[0].setMinimum(1 if kind is not None else 0)
        self.board.layout_keys()
        if kind is None:
            self.desc.setText(tr("Эффекты с ПК и конструктор заработают после установки прошивки." if self.locked else
                                 "Штатный эффект применяется сразу. Превью показывает подсветку клавиатуры."))
        elif empty:
            self.desc.setText("")
        else:
            effect = self.current_effect()
            extra = ""
            if effect.reactive:
                extra = " " + tr("Реагирует во всех программах.")
            if kind == -1:
                if any(i["effect"]=="strobe" and i["enabled"] for i in self.layers.mix.items):
                    effect = fx.BY_ID["strobe"]
                    self.desc.setText(tr(effect.id) if languages.LANG else effect.desc)
                else:
                    self.desc.setText("" if self.layers.isHidden() else tr("Клавиши слоя выбирай на схеме: щёлкай или веди мышью. Верхний слой рисуется поверх остальных."))
            else:
                self.desc.setText((tr(effect.id) if languages.LANG else effect.desc) + extra)
        self.source.setToolTip(
            tr("По USB кадры передаются чаще, чем через донгл.")
            if kind is not None and protocol.LINK.streamer.version < 8 else ""
        )
        self.running()

    # -- preview ---------------------------------------------------------------
    def running(self):
        if getattr(getattr(self.host, "automation", None), "active", None):
            self.timer.stop()
            self.engine.idle()
            self.steered = None  # the application's profile is on the keyboard
            return
        items = self.onboard()
        if items is not None:
            fed = None if self.host.automation.resting else mix.pace(items)
            watched = self.isVisible() and not self.host.isMinimized()
            pace = (33 if fed == 0 or (watched and self.host.isActiveWindow())
                    else 100 if watched else 1000 if fed is None else 500)
            if not self.timer.isActive() or self.timer.interval() != pace:
                self.timer.start(pace)
            return
        if (self.isVisible() and not self.host.isMinimized()) or self.streaming:
            # While streaming, every confirmed frame starts the next one and the
            # timer is only a safety net. Behind other windows 10 fps is enough.
            pace = 200 if self.streaming else 33 if self.host.isActiveWindow() else 100
            if not self.timer.isActive() or self.timer.interval() != pace:
                self.timer.start(pace)
        else:
            self.timer.stop()
            self.engine.idle()

    def showEvent(self, event):
        self.running()

    def hideEvent(self, event):
        self.running()

    def chain(self):
        """Called when a frame or mirror read finished: start the next one now
        instead of waiting for the timer."""
        if self.streaming or (self.isVisible() and self.pc_kind() is None and self.host.isActiveWindow()):
            self.tick()

    def tick(self):
        if self.host.updating or self.host.exiting or self.host.retrying or self.host.automation.active:
            return
        if self.host.isMinimized() and not self.streaming:
            return
        items = self.onboard()
        if self.streaming and items is None and self.host.connection.running:
            return
        kind = self.pc_kind()
        if kind is None:
            self.engine.idle()
            if self.host.automation.resting:
                return
            # Mirror the keyboard. Requests are skipped while anything else is queued.
            if self.isVisible() and not self.host.connection.running:
                self.host.connection.submit("mirror")
            self.blend()
            return
        effect = self.layers.mix if kind == -1 else fx.EFFECTS[kind]
        if items is not None and (not self.isVisible() or self.host.isMinimized()):
            self.engine.listen(effect)
            self.steer(items)
            return
        frame = self.engine.frame(effect, {} if kind == -1 else self.values(effect), self.host.board.colors)
        error = self.engine.audio.error if effect.audio else ""
        self.board.note = (tr("Нет звука") + " · " + error if error else
                           tr("Слоёв пока нет. Нажми «+» слева.") if kind == -1 and not self.layers.item else "")
        if items is not None:
            self.show_frame(self.host.automation.scale(frame), "● играет в клавиатуре")
            self.steer(items)
        elif not self.streaming:
            self.show_frame(frame)
        elif not self.host.connection.running:
            protocol.LINK.smooth = not effect.sharp
            self.host.connection.submit("animate", self.host.automation.scale(frame))

    def onboard(self):
        """The layers of the running effect if the keyboard draws them itself."""
        kind = self.pc_kind()
        if not self.streaming or kind is None or protocol.LINK.streamer.version < 8:
            return None
        if kind == -1:
            items = self.layers.mix.items
        else:
            effect = fx.EFFECTS[kind]
            items = [layers.layer(effect.id, 100, 0, **self.values(effect))]
        return items if mix.live(items) else None

    def steer(self, items):
        """Tells the keyboard what changed, the levels an effect listens to, or
        now and then only that the program is still here."""
        self.running()
        connection = self.host.connection
        if connection.running:
            return
        automation = self.host.automation
        fed = None if automation.resting else mix.pace(items)
        plan = (mix.pack(items, self.host.board.colors, fed=True), automation.shade())
        due = self.steered_at + (self.TOUCH if fed is None else fed)
        if plan != self.steered or time.monotonic() >= due:
            connection.submit("play", (plan[0], None if fed is None else mix.levels(self.engine), plan[1]))

    def played(self, job):
        self.steered = (job[0], job[2])
        self.steered_at = time.monotonic()

    def show_frame(self, frame, source="● кадр подтверждён"):
        if self.streaming:
            self.source.setText(tr(source))
        self.board.brightness = 100
        colors = shown(scaled(frame, self.sliders[0].value()))
        note = getattr(self.board, "note", "")
        if colors != self.board.colors or note != getattr(self, "note_shown", None):
            self.note_shown = note
            self.board.colors = colors
            self.board.refresh()

    def show_mirror(self, snapshot):
        if self.pc_kind() is not None:
            return
        frame, level, mode = snapshot
        self.board.note = "" if mode and level else tr("Подсветка выключена")
        self.board.brightness = 100
        # Real frames come as fast as the link allows (about 30 a second by
        # cable, about 3 over the 2.4 GHz receiver). The preview glides from
        # the frame on screen to each new one over the time between them.
        now = time.monotonic()
        last = getattr(self, "mirror_at", None)
        gap = min(0.6, max(0.03, now - last)) if last else 0.03
        self.mirror_from = self.blended() if getattr(self, "mirror_to", None) else frame
        self.mirror_to = frame
        self.mirror_at = now
        self.mirror_gap = gap
        self.blend()
        self.source.setText(tr("● вживую с клавиатуры"))

    def blended(self):
        """The frame on screen now, between the last two real frames."""
        start, end = self.mirror_from, self.mirror_to
        if self.mirror_gap < 0.07:  # by cable real frames are smooth enough
            return end
        k = min(1.0, (time.monotonic() - self.mirror_at) / self.mirror_gap)
        if k >= 1.0:
            return end
        return bytes(round(a + (b - a) * k) for a, b in zip(start, end))

    def blend(self):
        if getattr(self, "mirror_to", None) is None or self.pc_kind() is not None:
            return
        frame = self.blended()
        if frame != getattr(self, "mirror_shown", None):
            self.mirror_shown = frame
            self.board.colors = shown(frame)
            self.board.refresh()

    def offline(self, message):
        if self.pc_kind() is not None:
            return
        self.board.note = tr("Нет связи с клавиатурой · превью идёт с неё" if self.host.port.property("offline")
                             else "Заводская прошивка не показывает превью")
        self.board.colors = ["#000000"] * 81
        self.source.setText("")
        self.board.update()

    # -- actions -------------------------------------------------------------
    # -- PC effect customisation --------------------------------------------
    def build_custom(self):
        """The settings card of the selected PC effect, built from its parameters."""
        card, box = panel()
        box.setContentsMargins(12, 7, 12, 6)
        self.settings = QWidget()
        box.addWidget(self.settings)
        self.custom_box = box
        self.save_timer = QTimer(self, singleShot=True, interval=700)
        self.save_timer.timeout.connect(self.host.persist)
        self.save_timer.timeout.connect(self.layers.note)
        return card

    def retranslate(self):
        if self.locked:  # the hints of the grey rows
            self.lock(False)
            self.lock(True)
        self.layers.retranslate()
        self.layer_view(self.pc_kind()==-1 and not self.layers.isHidden())
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setText(tr(item.data(Qt.ItemDataRole.UserRole + 1)))
        self.filter_list(self.search.text())
        for name, label, slider in zip(("Яркость", "Скорость"), self.captions, self.sliders):
            label.setText(f"{tr(name)}   {slider.value()}")
        if self.pc_kind() is not None:
            self.show_cfg()
        self.refresh()

    def filter_list(self, query):
        query = query.strip().lower()
        header = None
        shown = False
        for row in range(1,self.list.count()):
            item = self.list.item(row)
            if item.data(Qt.ItemDataRole.UserRole) is None:
                if header is not None:
                    header.setHidden(not shown)
                header, shown = item, False
                continue
            hit = not query or query in item.text().lower()
            item.setHidden(not hit)
            shown = shown or hit
        if header is not None:
            header.setHidden(not shown)

    def current_effect(self):
        kind = self.pc_kind()
        if kind == -1:
            return self.layers.mix.instance(self.layers.item)[1] if self.layers.item else None
        return fx.EFFECTS[kind] if kind is not None else None

    def values(self, effect):
        if self.pc_kind()==-1:
            return {**fx.defaults(effect), **self.layers.item["params"]}
        return {**fx.defaults(effect), **self.cfg["fx"].get(effect.id, {})}

    def export_cfg(self):
        return {**self.cfg,"stack":self.layers.mix.items,"blank":True,"mixes":self.layers.presets}

    def set_cfg(self, data):
        self.cfg = checked_cfg(data or {})
        self.layers.restore(data if isinstance(data,dict) else {})
        self.show_cfg()

    @staticmethod
    def slider_text(prm, value):
        return f"{tr(prm.label).upper()}  {value}{prm.unit.replace('Гц',tr('Гц'))}"

    def show_cfg(self):
        """Rebuild the settings card for the selected effect."""
        effect = self.current_effect()
        self.shown_kind = self.pc_kind()
        new = QWidget()
        lay = QVBoxLayout(new)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        if effect is not None:
            from PySide6.QtWidgets import QCheckBox

            v = self.values(effect)
            self.palette = self.palette_row(v["stops"]) if effect.palette else None
            if self.palette is not None:
                lay.addWidget(self.palette)
            for prm in effect.params:
                if prm.kind != "choice":
                    continue
                line = QHBoxLayout()
                cap = text(tr(prm.label).upper(), "section")
                cap.setFixedWidth(76)
                line.addWidget(cap)
                seg, buttons = segmented(
                    [
                        (option, lambda checked=False, k=prm.key, i=i: self.set_value(k, i))
                        for i, option in enumerate(prm.options)
                    ]
                )
                buttons[v[prm.key]].setChecked(True)
                line.addWidget(seg)
                line.addStretch()
                lay.addLayout(line)
            sliders = [prm for prm in effect.params if prm.kind == "slider"]
            toggles = [prm for prm in effect.params if prm.kind == "toggle"]
            line = None
            for n, prm in enumerate(sliders):
                if n % 3 == 0:
                    line = QHBoxLayout()
                    line.setSpacing(14)
                    lay.addLayout(line)
                col = QVBoxLayout()
                col.setSpacing(0)
                cap = text(self.slider_text(prm, v[prm.key]), "section")
                slider = SmoothSlider()
                slider.setRange(prm.lo, prm.hi)
                slider.setValue(v[prm.key])
                slider.setAccessibleName(tr(prm.label))
                slider.valueChanged.connect(
                    lambda value, prm=prm, cap=cap: (
                        cap.setText(self.slider_text(prm, value)),
                        self.set_value(prm.key, value),
                    )
                )
                col.addWidget(cap)
                col.addWidget(slider)
                line.addLayout(col, 1)
            if toggles:
                if line is None or len(sliders) % 3 == 0:
                    line = QHBoxLayout()
                    line.setSpacing(14)
                    lay.addLayout(line)
                    stretch = True
                else:
                    stretch = False
                col = QVBoxLayout()
                col.setSpacing(6)
                for prm in toggles:
                    box = QCheckBox(prm.label)
                    box.setChecked(v[prm.key])
                    box.toggled.connect(lambda value, k=prm.key: self.set_value(k, value))
                    col.addWidget(box)
                line.addLayout(col)
                if stretch:
                    line.addStretch()
        no_key_focus(new)
        old = self.settings
        self.custom_box.replaceWidget(old, new)
        old.hide()
        old.deleteLater()
        self.settings = new
        localize(new)

    def palette_row(self, stops):
        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        caption = text("ЦВЕТА", "section")
        caption.setFixedWidth(76)
        row.addWidget(caption)
        dots = []

        def reorder(done):
            order = [dot.colour.name() for dot in dots]
            if done:  # the row is built anew, but not under the mouse event
                QTimer.singleShot(0, lambda: self.set_stops(order))
            else:
                self.set_value("stops", order, save=False)  # seen on the keyboard at once

        for i, colour in enumerate(stops):
            b = ColorStop(colour)
            b.dots = dots
            b.ordered.connect(reorder)
            dots.append(b)
            b.clicked.connect(lambda checked=False, k=i: self.edit_color(k))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, k=i: self.remove_color(k))
            row.addWidget(b)
        add = btn("+", self.add_color)
        add.setObjectName("chip")
        add.setToolTip(tr("Добавить цвет (до 6)"))
        add.setEnabled(len(stops) < 6)
        row.addWidget(add)
        row.addStretch()
        if self.current_effect().id == "solid":
            add.hide()
            return row_widget
        presets = btn("Готовые палитры", self.palette_menu)
        presets.setObjectName("text")
        row.addWidget(presets)
        return row_widget

    def set_value(self, key, value, save=True):
        effect = self.current_effect()
        if effect is None:
            return
        if self.pc_kind()==-1:
            self.layers.item["params"][key] = value
        else:
            self.cfg["fx"].setdefault(effect.id, {})[key] = value
        if save:
            self.save_timer.start()

    def stops(self):
        effect = self.current_effect()
        return list(self.values(effect)["stops"]) if effect is not None and effect.palette else None

    def set_stops(self, stops):
        """Only the row of colours is built anew, the sliders below stay as they are."""
        self.set_value("stops", stops)
        old, self.palette = self.palette, self.palette_row(stops)
        no_key_focus(self.palette)
        self.settings.layout().replaceWidget(old, self.palette)
        old.hide()
        old.deleteLater()
        localize(self.palette)

    def reset_effect(self):
        effect = self.current_effect()
        if effect is None:
            return
        if self.pc_kind()==-1:
            self.layers.item["params"].clear()
        else:
            self.cfg["fx"].pop(effect.id, None)
        effect.reset()
        self.show_cfg()
        self.save_timer.start()

    def edit_color(self, index):
        from PySide6.QtWidgets import QColorDialog

        stops = self.stops()
        col = QColorDialog.getColor(QColor(stops[index]), self, tr("Цвет эффекта"))
        if col.isValid():
            stops[index] = col.name()
            self.set_stops(stops)

    def add_color(self):
        stops = self.stops()
        if stops is not None and len(stops) < 6:
            h, s, v, _ = QColor(stops[-1]).getHsvF()
            stops.append(QColor.fromHsvF((max(h, 0) + 0.15) % 1, max(s, 0.7), max(v, 0.9)).name())
            self.set_stops(stops)

    def remove_color(self, index):
        stops = self.stops()
        if stops is not None and len(stops) > 1:
            stops.pop(index)
            self.set_stops(stops)

    def palette_menu(self):
        from PySide6.QtGui import QCursor, QIcon, QPixmap, QPainter as Painter
        from PySide6.QtWidgets import QMenu

        menu = QMenu(self)
        menu.setStyleSheet("QMenu::icon {padding-left:12px;}")
        effect = self.current_effect()
        if effect is not None and effect.palette:
            menu.addAction(tr("Как задумано"), lambda: self.set_stops(list(effect.palette)))
            menu.addSeparator()
        for name, stops in PALETTES.items():
            from PySide6.QtGui import QPainterPath
            pix = QPixmap(64, 64)
            pix.setDevicePixelRatio(4)
            pix.fill(Qt.GlobalColor.transparent)
            with Painter(pix) as p:
                p.setRenderHint(Painter.Antialiasing)
                mask = QPainterPath()
                mask.addRoundedRect(0., 0., 16., 16., 5., 5.)
                p.setClipPath(mask)
                for i, c in enumerate(stops):
                    x = round(i * 16 / len(stops))
                    p.fillRect(x, 0, round((i+1)*16/len(stops))-x, 16, QColor(c))
            menu.addAction(QIcon(pix), tr(name), lambda s=stops: self.set_stops(list(s)))
        menu.exec(QCursor.pos())

    def stop(self):
        was = self.streaming
        self.streaming = False
        self.steered = None
        if was:
            self.refresh()

    def read_settings(self):
        self.dirty = False
        self.host.native("settings")

    def send(self):
        """Primary button: start or stop a PC effect; for keyboard effects apply now."""
        if self.pc_kind() is None:
            self.push.stop()
            self.push_native()
            return
        if not self.streaming and self.current_effect() is None:
            self.host.notify("Слоёв пока нет. Нажми «+» слева.")
            return
        self.steered = None
        if self.streaming:
            self.streaming = False
            self.host.stock(mix_too=False)
            self.refresh()
            return
        self.host.live.setChecked(False)
        self.host.live_timer.stop()
        self.host.notify("Запуск эффекта с ПК…")
        self.streaming = True
        self.host.resume_effect = None
        self.host.persist()
        if self.sliders[0].value():
            self.host.native("level", self.sliders[0].value())
        self.refresh()


# Windows virtual keys to HID usages, for "press a key" capture.
VK_TO_HID = {
    **{0x41 + i: 0x04 + i for i in range(26)},
    **{0x31 + i: 0x1E + i for i in range(9)},
    0x30: 0x27,
    **{0x70 + i: 0x3A + i for i in range(12)},
    **{0x7C + i: 0x68 + i for i in range(12)},
    0x0D: 0x28, 0x1B: 0x29, 0x08: 0x2A, 0x09: 0x2B, 0x20: 0x2C, 0xBD: 0x2D, 0xBB: 0x2E,
    0xDB: 0x2F, 0xDD: 0x30, 0xDC: 0x31, 0xBA: 0x33, 0xDE: 0x34, 0xC0: 0x35, 0xBC: 0x36,
    0xBE: 0x37, 0xBF: 0x38, 0x14: 0x39, 0x2C: 0x46, 0x91: 0x47, 0x13: 0x48, 0x2D: 0x49,
    0x24: 0x4A, 0x21: 0x4B, 0x2E: 0x4C, 0x23: 0x4D, 0x22: 0x4E, 0x27: 0x4F, 0x25: 0x50,
    0x28: 0x51, 0x26: 0x52, 0x90: 0x53, 0x6F: 0x54, 0x6A: 0x55, 0x6D: 0x56, 0x6B: 0x57,
    0x60: 0x62, **{0x61 + i: 0x59 + i for i in range(9)}, 0x6E: 0x63, 0x5D: 0x65,
    0xA2: 0xE0, 0xA0: 0xE1, 0xA4: 0xE2, 0x5B: 0xE3, 0xA3: 0xE4, 0xA1: 0xE5, 0xA5: 0xE6,
    0x5C: 0xE7, 0xAD: 0xA8, 0xAF: 0xA9, 0xAE: 0xAA, 0xB0: 0xAB, 0xB1: 0xAC, 0xB2: 0xAD,
    0xB3: 0xAE,
}


def hid_from_event(event):
    vk = event.nativeVirtualKey()
    scan = event.nativeScanCode()
    if vk == 0x10:  # Shift: left 0x2A, right 0x36
        return 0xE5 if scan & 0xFF == 0x36 else 0xE1
    if vk == 0x11:  # Ctrl, extended = right
        return 0xE4 if scan & 0x100 else 0xE0
    if vk == 0x12:  # Alt, extended = right
        return 0xE6 if scan & 0x100 else 0xE2
    if vk == 0x0D and scan & 0x100:
        return 0x58
    return VK_TO_HID.get(vk)


class KeysPage(QWidget):
    """Remap any key, and the knob, on the base layer or the Fn layer. The
    first successful read stores a backup so everything can be put back."""

    def __init__(self, host):
        super().__init__()
        from native import CATALOG, MODS
        from widgets import FlowLayout

        self.host = host
        self.target = ("key", 16)
        self.layer = 0
        self.codes = None  # {layer: tuple of 81 codes}
        self.knobs = None  # {layer: (left, right)}
        self.backup_path = PROFILE.with_name("keymap-backup.json")
        self.backup = self.read_backup()
        self.capturing = False
        self.escape = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        line = horizontal(layout)
        line.addWidget(text("Клавиши", "title"))
        line.addSpacing(12)
        seg, self.layer_buttons = segmented(
            [("Основной слой", lambda: self.set_layer(0)), ("Слой Fn", lambda: self.set_layer(1))]
        )
        line.addWidget(seg)
        line.addStretch()
        refresh = btn("Обновить", lambda: host.native("fn"))
        refresh.setObjectName("text")
        line.addWidget(refresh)
        self.undo_stack = []
        self.undo_pending = False
        self.undo_button = btn("Отменить", self.undo_layout)
        self.undo_button.setEnabled(False)
        line.addWidget(self.undo_button)
        self.restore_button = btn("Вернуть всё как было", self.restore_all)
        line.addWidget(self.restore_button)
        self.board = Preview(["#000000"] * 81)
        self.board.clicked = self.pick
        preview = horizontal(layout)
        layout.setStretchFactor(preview, 1)
        preview.addWidget(self.board, 1)
        side, selection = panel()
        side.setFixedWidth(244)
        preview.addWidget(side)
        selection.addWidget(text("ВЫБРАНО", "section"))
        self.title = text("Чтение раскладки…", "heading")
        self.title.setWordWrap(True)
        selection.addWidget(self.title)
        self.capture_button = btn("Нажать на клавиатуре", self.toggle_capture)
        self.capture_button.setObjectName("tonal")
        selection.addWidget(self.capture_button)
        self.default_button = btn("По умолчанию", self.to_default)
        selection.addWidget(self.default_button)
        selection.addStretch()
        selection.addWidget(text("КРУТИЛКА", "section"))
        self.knob_buttons = []
        for direction in (0, 1):
            b = btn("", lambda d=direction: self.pick_knob(d))
            b.setObjectName("segment")
            b.setCheckable(True)
            self.knob_buttons.append(b)
            selection.addWidget(b)
        self.hint = text("Бирюзовые клавиши системные. Изменение требует подтверждения. Fn защищена.")
        self.hint.setWordWrap(True)
        selection.addWidget(self.hint)
        card, form = panel()
        form.setSpacing(5)
        tools = horizontal(form)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск действия: громкость, F13, копировать…")
        self.search.setClearButtonEnabled(True)
        click_only(self.search)
        self.search.textChanged.connect(self.searched)
        tools.addWidget(self.search, 1)
        tools.addWidget(text("Вместе с"))
        self.mod_buttons = {}
        for bit, caption in MODS + [(0x10, "правые")]:
            b = btn(caption, self.mark_current)
            b.setObjectName("chip")
            b.setCheckable(True)
            self.mod_buttons[bit] = b
            tools.addWidget(b)
        cats_host = QWidget()
        cats = FlowLayout(cats_host, 4)
        self.categories = {}
        for name in CATALOG:
            b = btn(name, lambda n=name: self.show_category(n))
            b.setObjectName("chip")
            b.setCheckable(True)
            self.categories[name] = b
            cats.addWidget(b)
        form.addWidget(cats_host)
        self.grid_host = QWidget()
        self.grid = FlowLayout(self.grid_host, 4)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.grid_host)
        self.action_scroll = scroll
        scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        form.addWidget(scroll)
        layout.addWidget(card)
        self.chips = {}
        self.set_layer(0, refresh=False)
        self.show_category("Буквы")

    # -- data ------------------------------------------------------------------
    def read_backup(self):
        self.backup_error = None
        try:
            from native import validate_layout
            data = read_json(self.backup_path, 65536)
            backup = {i: tuple(data[str(i)]) for i in (0, 1)}
            encoders = {i: tuple(data["knobs"][str(i)]) for i in (0, 1)} if data.get("knobs") else {}
            validate_layout(backup, encoders or {0: (0, 0), 1: (0, 0)})
            backup["knobs"] = encoders
            return backup
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            # Never replace an unreadable original with an already remapped layout.
            self.backup_error = str(exc) or type(exc).__name__
            return None

    def save_backup(self):
        if self.backup_error:
            self.host.notify(f"{self.backup_path.name} · {self.backup_error}")
            return
        data = {str(k): list(v) for k, v in self.backup.items() if k != "knobs"}
        data["knobs"] = {str(k): list(v) for k, v in self.backup.get("knobs", {}).items()}
        try:
            write_profile(self.backup_path, data)
        except OSError as exc:
            self.host.notify(f"{self.backup_path.name} · {exc}")

    def default(self, layer, idx):
        if self.backup and layer in self.backup:
            return self.backup[layer][idx]
        if layer == 1:
            return DEFAULT.get(idx, self.codes[0][idx] if self.codes else 0)
        return self.codes[0][idx] if self.codes else 0

    def knob_default(self, layer, direction):
        saved = (self.backup or {}).get("knobs", {}).get(layer)
        return saved[direction] if saved else (0xAA, 0xA9)[direction]

    def load(self, result):
        fn, base, knobs = result
        self.codes = {0: tuple(base), 1: tuple(fn)}
        self.knobs = {int(k): tuple(v) for k, v in knobs.items()}
        if self.backup is None:
            # First read on this PC: keep the keyboard's current layout as "default".
            self.backup = dict(self.codes)
            self.backup["knobs"] = dict(self.knobs)
            self.save_backup()
        elif not self.backup.get("knobs"):
            self.backup["knobs"] = dict(self.knobs)
            self.save_backup()
        self.busy(False)
        for b in self.knob_buttons:
            b.setEnabled(True)
        self.redraw()
        self.retarget()

    def absent(self, reason):
        """Nothing was read yet and nothing can be: say why instead of waiting."""
        if self.codes:
            return
        self.busy(True)
        self.title.setText(tr(reason))
        for b in self.knob_buttons:
            b.setText("—")
            b.setEnabled(False)

    def snapshot(self):
        return (self.codes[1], self.codes[0], dict(self.knobs)) if self.codes and self.knobs else None

    def undo_layout(self):
        from configs import pack, unpack
        if not self.undo_stack or not self.undo_button.isEnabled():
            return
        before, after = self.undo_stack[-1]
        if self.snapshot() != after:
            self.host.notify("Назначение изменилось. Сначала обнови раскладку.")
            return
        payload = unpack(pack(before))
        payload["expected"] = after
        self.undo_pending = True
        self.host.native("restore_keys", payload)

    def committed(self, result, action, payload):
        from configs import pack
        # Undo only our edit, even if a different key changed in another editor.
        if action == "restore_keys":
            old = payload["expected"]
        else:
            layer, index, previous, *_ = payload
            fn, base, knobs = result
            layers = [list(base), list(fn)]
            encoders = {key: list(pair) for key, pair in knobs.items()}
            (layers if action == "assign" else encoders)[layer][index] = previous
            old = (tuple(layers[1]), tuple(layers[0]), {k:tuple(v) for k,v in encoders.items()})
        if self.undo_pending:
            self.undo_pending = False
            if self.undo_stack and result == self.undo_stack[-1][0]:
                self.undo_stack.pop()
        elif old and old != result:
            try:
                pack(old)
                pack(result)
            except ValueError:
                self.undo_stack.clear()
            else:
                self.undo_stack.append((old, result))
                self.undo_stack = self.undo_stack[-20:]
        self.load(result)

    def busy(self, state):
        self.undo_button.setEnabled(not state and bool(self.undo_stack) and self.snapshot() == self.undo_stack[-1][1])
        for b in (self.capture_button, self.default_button, self.restore_button):
            b.setEnabled(not state)
        self.grid_host.setEnabled(not state)

    # -- view ------------------------------------------------------------------
    def set_layer(self, layer, refresh=True):
        self.layer = layer
        for i, b in enumerate(self.layer_buttons):
            b.setChecked(i == layer)
        if refresh:
            self.redraw()
            self.retarget()

    def redraw(self):
        from native import PROTECTED_BY_LAYER, name, short

        if not self.codes:
            return
        codes = self.codes[self.layer]
        from native import SYSTEM

        protected = PROTECTED_BY_LAYER[self.layer]
        system = SYSTEM[self.layer]
        legends = {}
        colors = []
        for i, code in enumerate(codes):
            changed = code != self.default(self.layer, i)
            special = self.layer == 1 and code != self.codes[0][i]
            if changed or special:
                legends[i] = short(code)
            colors.append(
                "#3fc9b4"
                if i in protected or (i in system and not changed)
                else "#ff9854" if changed else "#8f7cff" if special else "#000000"
            )
        self.board.set_legends(legends)
        self.board.colors = colors
        self.board.update()
        if self.knobs:
            for direction, b in enumerate(self.knob_buttons):
                side = ("←  Влево", "Вправо  →")[direction]
                action = tr(name(self.knobs[self.layer][direction]))
                b.setToolTip(action)
                side, metrics = f"{tr(side)}  ·  ", b.fontMetrics()
                room = min(122, 186 - metrics.horizontalAdvance(side))
                b.setText(side + metrics.elidedText(action, Qt.ElideRight, room))

    def retarget(self):
        kind, value = self.target
        if kind == "key":
            self.pick(value)
        else:
            self.pick_knob(value)

    def current(self):
        kind, value = self.target
        if kind == "key":
            return self.codes[self.layer][value] if self.codes else None
        return self.knobs[self.layer][value] if self.knobs else None

    def pick(self, i):
        from native import PROTECTED_BY_LAYER, name

        self.target = ("key", i)
        self.board.select([i])
        for b in self.knob_buttons:
            b.setChecked(False)
        if not self.codes:
            return
        code = self.codes[self.layer][i]
        locked = i in PROTECTED_BY_LAYER[self.layer]
        where = "Fn + " if self.layer else ""
        from native import SYSTEM

        state = "   ·   " + tr("защищена") if locked else "   ·   " + tr("системная") if i in SYSTEM[self.layer] else ""
        self.title.setText(f"{where}{KEYS[i][0]}   →   {tr(name(code))}{state}")
        self.lock(locked)

    def pick_knob(self, direction):
        from native import KNOB, name

        self.target = ("knob", direction)
        self.board.select([])
        for d, b in enumerate(self.knob_buttons):
            b.setChecked(d == direction)
        if not self.knobs:
            return
        where = "Fn + " if self.layer else ""
        self.title.setText(f"{where}{tr(KNOB[direction])}   →   {tr(name(self.knobs[self.layer][direction]))}")
        self.lock(False)

    def lock(self, locked):
        for b in (self.capture_button, self.default_button):
            b.setEnabled(not locked)
        self.grid_host.setEnabled(not locked)
        self.mark_current()

    def fill(self, entries):
        while self.grid.count():
            item = self.grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.chips = {}
        for code, caption in entries:
            b = btn(caption, lambda c=code: self.assign(c))
            b.setObjectName("key")
            b.setCheckable(True)
            self.chips[code] = b
            self.grid.addWidget(b)
        self.grid_host.updateGeometry()
        # Two rows fit the alphabet. Longer action lists get one more visible row.
        self.action_scroll.setFixedHeight(64 if len(self.chips) <= 26 else 96)
        self.mark_current()

    def show_category(self, category):
        from native import CATALOG

        for n, b in self.categories.items():
            b.setChecked(n == category)
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self.fill(CATALOG[category])

    def searched(self, query):
        from native import CATALOG

        query = query.strip().lower()
        if not query:
            self.show_category(next((n for n, b in self.categories.items() if b.isChecked()), "Буквы"))
            return
        for b in self.categories.values():
            b.setChecked(False)
        seen = set()
        found = []
        for group, entries in CATALOG.items():
            for code, caption in entries:
                if code not in seen and (query in tr(caption).lower() or query in tr(group).lower()):
                    seen.add(code)
                    found.append((code, caption))
        self.fill(found)

    def mods(self):
        bits = 0
        for bit, b in self.mod_buttons.items():
            if b.isChecked():
                bits |= bit
        return bits if bits & 0x0F else 0

    def mark_current(self):
        code = self.current()
        mods = self.mods()
        for c, b in self.chips.items():
            want = (mods << 8) | c if mods and 0x04 <= c <= 0xE7 else c
            b.setChecked(code is not None and code == want)

    # -- actions ---------------------------------------------------------------
    def assign(self, value):
        from native import MIXES, allowed, known

        mods = self.mods()
        if mods and 0x04 <= value <= 0xE7:
            value = (mods << 8) | value
        kind, target = self.target
        if kind == "knob":
            if not self.knobs:
                return
            old = self.knobs[self.layer][target]
            default = self.knob_default(self.layer, target)
            if value in MIXES:  # the knob goes its own way in the firmware
                self.host.notify("Это действие нельзя назначить")
                return
            if value == old:
                self.mark_current()
                return
            if not (known(value) or value == default):
                self.host.notify("Это действие нельзя назначить")
                return
            self.busy(True)
            self.host.native("assign_knob", (self.layer, target, old, value, default))
            return
        if not self.codes:
            return
        old = self.codes[self.layer][target]
        default = self.default(self.layer, target)
        if value in MIXES and protocol.LINK.streamer.version < 9:
            self.host.notify("Нужна прошивка V9. Она есть в настройках.")
            return
        if not allowed(self.layer, target, value, default):
            self.host.notify("Клавишу Fn переназначить нельзя: без неё пропадёт слой Fn")
            return
        if value == old:
            self.mark_current()
            return
        if not self.confirm_system(target, old, value, default):
            return
        self.busy(True)
        self.host.native("assign", (self.layer, target, old, value, default))

    def confirm_system(self, idx, old, value, default):
        """Bluetooth, 2.4 GHz, reset and friends: ask once before moving them."""
        from PySide6.QtWidgets import QMessageBox
        from native import SYSTEM, name

        if idx not in SYSTEM[self.layer] or value == default:
            return True
        answer = QMessageBox.question(
            self, tr("Системная клавиша"),
            f"Fn + {KEYS[idx][0]}   ·   {tr(name(old))} → {tr(name(value))}\n\n"
            + tr("Заменить системную функцию? Она станет недоступна до переназначения или возврата к исходной настройке."),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def to_default(self):
        kind, target = self.target
        for b in self.mod_buttons.values():
            b.setChecked(False)
        if kind == "knob":
            self.assign(self.knob_default(self.layer, target))
        elif self.codes:
            self.assign(self.default(self.layer, target))

    def restore_all(self):
        from PySide6.QtWidgets import QMessageBox

        if not self.backup or not self.codes:
            return
        if (
            QMessageBox.question(
                self, tr("Раскладка"), tr("Вернуть все клавиши и крутилку обоих слоёв к сохранённой раскладке?"), QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        self.busy(True)
        self.host.native(
            "restore_keys",
            {"layers": {0: self.backup[0], 1: self.backup[1]}, "knobs": dict(self.backup.get("knobs", {})), "expected": (self.codes[1], self.codes[0], self.knobs)},
        )

    def toggle_capture(self):
        from PySide6.QtWidgets import QApplication

        self.capturing = not self.capturing
        app = QApplication.instance()
        if self.capturing:
            app.installEventFilter(self)
            self.capture_button.setText(tr("Жду нажатия… (Esc дважды — отмена)"))
            self.host.notify("Нажми клавишу, которую должна выдавать выбранная")
            self.escape = False
        else:
            app.removeEventFilter(self)
            self.capture_button.setText(tr("Нажать на клавиатуре"))

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent

        if not self.capturing or event.type() not in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            return False
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if event.isAutoRepeat():
            return True
        code = hid_from_event(event)
        if code == 0x29:
            # Esc once (after a short pause) is the wanted key, twice cancels.
            if self.escape:
                self.escape = False
                self.toggle_capture()
                self.host.notify("Назначение отменено")
            else:
                self.escape = True
                QTimer.singleShot(600, self.finish_escape)
            return True
        self.toggle_capture()
        if code is None:
            self.host.notify("Эту клавишу нельзя назначить")
        else:
            self.assign(code)
        return True

    def finish_escape(self):
        if self.capturing and self.escape:
            self.escape = False
            self.toggle_capture()
            self.assign(0x29)

    def hideEvent(self, event):
        if self.capturing:
            self.toggle_capture()


class Hotkeys(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.path = PROFILE.with_name("shortcuts.json")
        self.rows = []
        self.bound = {}
        self.registered = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        box.addWidget(text("Горячие клавиши", "title"))
        box.addWidget(
            text(
                "Сочетания работают и в трее. Используй Ctrl или Alt с буквой, цифрой, Num 0–9 либо F1–F12."
            )
        )
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        box.addLayout(grid)
        try:
            data = read_json(self.path, 65536) if self.path.exists() else []
            if not isinstance(data, list) or len(data) > 8 or not all(
                isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and len(y) <= 100 for y in x)
                for x in data
            ):
                data = []
        except (OSError, ValueError):
            data = []
        self.row_labels = []
        for i in range(8):
            card, body = panel()
            grid.addWidget(card, i % 4, i // 4)
            body.setContentsMargins(14, 12, 14, 12)
            line = QGridLayout()
            line.setHorizontalSpacing(12)
            line.setVerticalSpacing(6)
            body.addLayout(line)
            caption = text(f"{i + 1:02}   " + tr("Сочетание"), "section")
            self.row_labels.append(caption)
            line.addWidget(caption, 0, 0)
            line.addWidget(text("Действие", "section"), 0, 1)
            key = QKeySequenceEdit()
            key.setMaximumSequenceLength(1)
            key.setClearButtonEnabled(True)
            key.findChild(QLineEdit).setPlaceholderText("Нажми сочетание")
            action = QComboBox()
            key.setFixedWidth(168)
            action.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            line.addWidget(key, 1, 0)
            line.addWidget(action, 1, 1)
            line.setColumnStretch(1, 1)
            self.rows.append((key, action))
            if i < len(data):
                key.setKeySequence(QKeySequence(data[i][0]))
                action.addItem(data[i][1])
        box.addStretch(1)
        shortcuts, commands = panel()
        commands.addWidget(text("В РЕДАКТОРЕ", "section"))
        actions = horizontal(commands)
        for shortcut, caption in (
            ("Ctrl+S", "Сохранить"), ("Ctrl+O", "Открыть"), ("Ctrl+Z", "Отменить"),
            ("Ctrl+Y", "Повторить"), ("Ctrl+Enter", "Применить"),
        ):
            actions.addWidget(text(shortcut, "heading"))
            actions.addWidget(text(caption), 1)
        box.addWidget(shortcuts)
        line = horizontal(box)
        self.msg = text("Чтобы удалить сочетание, очисти поле и сохрани изменения.")
        self.msg.setWordWrap(True)
        self.msg.setTextFormat(Qt.PlainText)
        line.addWidget(self.msg, 1)
        line.addWidget(btn("Сохранить сочетания", self.save, True))
        self.refresh()
        self.save(False)

    def refresh(self):
        for i, caption in enumerate(self.row_labels, 1):
            caption.setText(f"{i:02}   " + tr("Сочетание"))
        for key, action in self.rows:
            prev = action.currentData() or action.currentText()
            action.clear()
            names = (
                ["Показать редактор", "Штатные эффекты", "Применить рисунок"]
                + ["Эффект · " + n for n in EFFECTS]
                + ["Профиль · " + n for n in self.host.entries]
            )
            if prev and prev not in names:
                names.append(prev)
            for name in names:
                category, sep, title = name.partition(" · ")
                display = tr(category) + sep + (title if category == "Профиль" and title not in PRESETS else tr(title))
                action.addItem(display, name)
            if prev:
                action.setCurrentIndex(action.findData(prev))

    def valid_action(self, name):
        return (name in ("Показать редактор", "Штатные эффекты", "Применить рисунок")
                or (name.startswith("Эффект · ") and name[9:] in EFFECTS)
                or (name.startswith("Профиль · ") and name[10:] in self.host.entries))

    def unbind(self):
        for ident in self.bound:
            ctypes.windll.user32.UnregisterHotKey(wintypes.HWND(int(self.host.winId())), ident)
        self.bound.clear()
        self.registered.clear()

    def save(self, write=True):
        # Keep the previous bindings live until both Windows and the file
        # accept the new set. A shortcut can move between rows without rebinding.
        hwnd = wintypes.HWND(int(self.host.winId()))
        user32 = ctypes.windll.user32
        free = iter(i for i in range(0x3170, 0x3170 + 2 * len(self.rows)) if i not in self.bound)
        desired = {}
        actions = {}
        staged = []
        data = []
        problems = []
        for i, (edit, action) in enumerate(self.rows):
            seq = edit.keySequence()
            data.append([seq.toString(), action.currentData()])
            if seq.isEmpty():
                if not self.valid_action(action.currentData()):
                    data[-1][1] = "Показать редактор"
                continue
            if not self.valid_action(action.currentData()):
                problems.append(str(i + 1))
                continue
            combo = seq[0]
            code = combo.key()
            mods = combo.keyboardModifiers()
            flags = (
                (1 if mods & Qt.AltModifier else 0)
                | (2 if mods & Qt.ControlModifier else 0)
                | (4 if mods & Qt.ShiftModifier else 0)
            )
            if mods & Qt.KeypadModifier:
                code = 0x60 + code - 48 if 48 <= code <= 57 else 0
            elif Qt.Key_F1.value <= code <= Qt.Key_F12.value:
                code = 112 + code - Qt.Key_F1.value
            elif not (65 <= code <= 90 or 48 <= code <= 57):
                code = 0
            shortcut = (flags, code)
            if not code or not flags & 3 or mods & Qt.MetaModifier or shortcut in desired:
                problems.append(str(i + 1))
                continue
            ident = self.registered.get(shortcut)
            if ident is None:
                ident = next(free)
                if not user32.RegisterHotKey(hwnd, ident, flags | 0x4000, code):
                    problems.append(str(i + 1))
                    continue
                staged.append(ident)
            desired[shortcut] = ident
            actions[ident] = action.currentData()

        problem = ""
        if problems:
            problem = tr("Занятые или неподдерживаемые сочетания") + " · " + ", ".join(problems)
        elif write:
            try:
                write_profile(self.path, data)
            except OSError as exc:
                problem = str(exc).replace("<", "&lt;") or tr("Ошибка записи")
        if write and problem:
            for ident in staged:
                user32.UnregisterHotKey(hwnd, ident)
            self.msg.setText(tr("Изменения не применены.") + " " + problem)
            return
        if write:
            self.msg.setText(tr("Сочетания сохранены"))
        elif problem:
            self.msg.setText(problem)
        for ident in self.bound.keys() - actions.keys():
            user32.UnregisterHotKey(hwnd, ident)
        self.registered = desired
        self.bound = actions

    def trigger(self, ident):
        name = self.bound.get(ident, "")
        if name == "Показать редактор":
            self.host.reveal()
        elif name == "Применить рисунок":
            self.host.send()
        elif name == "Штатные эффекты":
            self.host.stock()
        elif name.startswith("Эффект · "):
            effect = name.split(" · ", 1)[1]
            if effect not in EFFECTS:
                self.host.notify(tr("Эффект недоступен"))
                return
            self.host.effects.select_mode(EFFECTS.index(effect))
            self.host.effects.send()
        elif name.startswith("Профиль · "):
            profile = name.split(" · ", 1)[1]
            if profile in self.host.entries:
                self.host.load_named(profile)
                self.host.send()
            else:
                self.host.notify("Этот профиль удалён")
