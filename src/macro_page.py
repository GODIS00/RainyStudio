"""The page for macros: record or build the steps, choose a key, write them."""

import time
from copy import deepcopy

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMenu,
    QMessageBox, QProgressBar, QSizePolicy, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

import fx
import macros
import native
from languages import tr
from layer_panel import LayerList
from macro_player import Hotkeys, Player
from macro_recorder import Recorder, tidy
from macros import BOARD, PC, TRIGGERS, Store, place_of
from pages import VK_TO_HID, Preview, btn, horizontal, panel, segmented, text
from preferences import glyph
from profiles import KEYS, PROFILE
from widgets import FlowLayout

REPEATS = {"once": "Один раз", "times": "Несколько раз", "hold": "Пока держу клавишу", "toggle": "Включить / выключить"}
PAUSES = {"kept": "Паузы как при записи", "same": "Одинаковые паузы", "none": "Без пауз"}
SIGNS = {"key": 0xE765, "down": 0xE74B, "up": 0xE74A, "pause": 0xE916, "text": 0xE8D2, "mouse": 0xE962, "wheel": 0xE962, "run": 0xE8A7}
MOUSE = {"left": "Левая кнопка мыши", "right": "Правая кнопка мыши", "middle": "Средняя кнопка мыши",
         "back": "Кнопка мыши «Назад»", "forward": "Кнопка мыши «Вперёд»"}
HOLDS = {"down": "Держать", "up": "Отпустить"}
QUIET = 60  # seconds without a key, and the recording ends by itself
OWN, OTHER, LOCKED = "#ffb020", "#8f7cff", "#3fc9b4"  # LED


def key_name(code, mods=0):
    parts = [name for bit, name in native.MODS if mods & bit] + [tr(native.NAMES.get(code, f"0x{code:02X}"))]
    return " + ".join(parts)


def plain(words):
    """For tooltips and questions, which would take <b> for a command."""
    return words.replace("<", "&lt;")


def describe(step):
    kind = step["do"]
    if kind == "key":
        return key_name(step["code"], step["mods"])
    if kind in HOLDS:
        return f"{tr(HOLDS[kind])}   {key_name(step['code'])}"
    if kind == "pause":
        return f"{tr('Пауза')}   {step['ms']} {tr('мс')}"
    if kind == "text":
        return f"{tr('Текст')}   " + " ⏎ ".join(step["text"].split("\n"))
    if kind == "wheel":
        return f"{tr('Колесо ↑' if step['by'] > 0 else 'Колесо ↓')}   × {abs(step['by'])}"
    if kind == "mouse":
        return (f"{tr(HOLDS[step['act']])}   " if step["act"] in HOLDS else "") + tr(MOUSE[step["button"]])
    # The whole path: a file from somebody else may name anything.
    return f"{tr('Открыть')}   {step['target']}"


def factory(layer, idx):
    """What the key does on a keyboard nobody has changed."""
    if layer:
        return native.DEFAULT.get(idx, 1)
    return next((VK_TO_HID[vk] for vk, key in fx.VK_LED.items() if key == idx and vk in VK_TO_HID), 0)


class MacroPage(QWidget):
    told = Signal(str)  # from the threads that play

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.store = Store(PROFILE.with_name("macros.json"))
        self.raw = None        # the memory of the keyboard, once it was read
        self.conflict = False  # it differs from what was written last
        self.working = False   # a write is on its way
        self.macro = self.store.items[0] if self.store.items else None
        self.layer = 1
        self.past = []         # for undo: (number, what it was)
        self.single = False    # recording just one key or combination
        self.seen = 0
        self.told.connect(host.notify)
        self.player = Player(tell=self.told.emit, keys=Hotkeys)
        self.recorder = Recorder()
        self.build()
        self.watch = QTimer(self, interval=60)
        self.watch.timeout.connect(self.tick)
        self.player.bind(self.store.items)
        self.refresh()
        if self.store.broken:
            QTimer.singleShot(0, lambda: host.notify("Файл макросов был повреждён, он сохранён как macros-broken.json"))

    # -- the window --------------------------------------------------------------
    def build(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        line = horizontal(layout)
        line.addWidget(text("Макросы", "title"))
        line.addStretch()
        self.reload = btn("Обновить", lambda: self.host.native("macros"))
        self.reload.setObjectName("text")
        line.addWidget(self.reload)
        self.write_button = btn("Записать в клавиатуру", self.commit, True)
        line.addWidget(self.write_button)

        self.banner = QFrame()
        self.banner.setObjectName("card")
        line = QHBoxLayout(self.banner)
        line.setContentsMargins(14, 8, 10, 8)
        note = text("Макросы в клавиатуре отличаются от копии на этом ПК", "heading")
        note.setWordWrap(True)
        line.addWidget(note, 1)
        line.addWidget(btn("Записать мои", lambda: self.commit(settle=True)))
        line.addWidget(btn("Взять из клавиатуры", self.take))
        layout.addWidget(self.banner)

        body = horizontal(layout)
        body.setSpacing(10)
        layout.setStretchFactor(body, 1)
        side, box = panel()
        side.setFixedWidth(222)
        body.addWidget(side)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.currentRowChanged.connect(self.choose)
        box.addWidget(self.list, 1)
        self.plus = btn("Новый макрос", self.create)
        self.plus.setObjectName("tonal")
        box.addWidget(self.plus)
        self.room = text("")
        box.addWidget(self.room)
        self.gauge = QProgressBar()
        self.gauge.setRange(0, macros.ROOM)
        self.gauge.setTextVisible(False)
        box.addWidget(self.gauge)

        self.middle = QStackedWidget()
        body.addWidget(self.middle, 1)
        empty, box = panel()
        box.addStretch()
        for words, style in (("Макрос нажимает клавиши за тебя", "title"),
                             ("Сочетания, текст, щелчки мыши, запуск программ. Одной клавишей.", "sub")):
            label = text(words, style)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            box.addWidget(label)
        line = horizontal(box)
        line.addStretch()
        line.addWidget(btn("Создать макрос", self.create, True))
        line.addStretch()
        box.addStretch()
        self.middle.addWidget(empty)
        editor, box = panel()
        self.middle.addWidget(editor)
        line = horizontal(box)
        self.name = QLineEdit()
        self.name.setMaxLength(macros.NAME)
        self.name.setAccessibleName("Название макроса")
        self.name.setFocusPolicy(Qt.ClickFocus)
        self.name.editingFinished.connect(self.rename)
        self.name.returnPressed.connect(self.name.clearFocus)
        line.addWidget(self.name, 1)
        seg, buttons = segmented([("В клавиатуре", lambda: self.change(place=BOARD)), ("Через программу", lambda: self.change(place=PC))])
        self.places = dict(zip((BOARD, PC), buttons))
        line.addWidget(seg)
        line = horizontal(box)
        seg, self.views = segmented([("Шаги", lambda: self.show_view(0)), ("Клавиша", lambda: self.show_view(1))])
        line.addWidget(seg)
        self.keys = text("")
        self.keys.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        line.addWidget(self.keys, 1)
        self.tools = []
        for sign, tip, call in ((0xE7A7, "Отменить   Ctrl+Z", self.undo), (0xE70F, "Изменить шаг", self.edit_step),
                                (0xE8C8, "Дублировать шаг", self.double_step), (0xE74D, "Удалить шаг   Delete", self.remove_step)):
            b = btn(chr(sign), call)
            b.setObjectName("tool")
            b.setFixedSize(30, 26)
            b.setToolTip(tr(tip))
            b.setAccessibleName(tr(tip))
            self.tools.append(b)
            line.addWidget(b)
        self.back, self.pen, self.twin, self.bin = self.tools
        self.view = QStackedWidget()
        box.addWidget(self.view, 1)
        self.build_steps()
        self.build_keys()
        self.build_side(body)
        self.hint = text("")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

    def build_steps(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        self.steps = LayerList()
        self.steps.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.steps.setIconSize(QSize(16, 16))
        self.steps.setTextElideMode(Qt.ElideRight)
        self.steps.carried.connect(self.carry)
        self.steps.dropped.connect(self.dropped)
        self.steps.itemDoubleClicked.connect(lambda _: self.edit_step())
        self.steps.currentRowChanged.connect(lambda _: self.arm())
        box.addWidget(self.steps, 1)
        host = QWidget()
        row = FlowLayout(host, 6)
        self.record_button = btn("Записать нажатия", self.record)
        self.record_button.setObjectName("tonal")
        row.addWidget(self.record_button)
        self.adders = []
        for name, call in (("Клавиша", self.key_menu), ("Пауза", self.add_pause), ("Текст", self.add_text),
                           ("Мышь", self.mouse_menu), ("Программа или сайт", self.run_menu)):
            b = btn(name, call)
            b.setObjectName("small")
            self.adders.append(b)
            row.addWidget(b)
        box.addWidget(host)
        self.view.addWidget(page)

    def build_keys(self):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(6)
        line = horizontal(box)
        seg, self.layers = segmented([("Основной слой", lambda: self.set_layer(0)), ("Слой Fn", lambda: self.set_layer(1))])
        line.addWidget(seg)
        note = text("Щёлкни клавишу, которая запустит макрос. Ещё раз, чтобы убрать.")
        note.setWordWrap(True)
        line.addWidget(note, 1)
        self.board = Preview(["#000000"] * 81)
        self.board.clicked = self.pick
        box.addWidget(self.board, 1)
        self.view.addWidget(page)

    def build_side(self, body):
        self.side, box = panel()
        self.side.setFixedWidth(240)
        body.addWidget(self.side)

        def number(name, low, high, step, changed):
            line = horizontal(box)
            label = text(name)
            line.addWidget(label, 1)
            field = QSpinBox()
            field.setRange(low, high)
            field.setSingleStep(step)
            field.setButtonSymbols(QSpinBox.NoButtons)
            field.setAlignment(Qt.AlignCenter)
            field.setFixedSize(70, 28)
            field.setKeyboardTracking(False)
            field.setFocusPolicy(Qt.ClickFocus)
            field.setAccessibleName(tr(name))
            field.valueChanged.connect(changed)
            line.addWidget(field)
            return label, field

        box.addWidget(text("ПОВТОР", "section"))
        self.repeat = QComboBox()
        self.repeat.setAccessibleName("Повтор макроса")
        for key, name in REPEATS.items():
            self.repeat.addItem(tr(name), key)
        self.repeat.activated.connect(lambda _: self.change(repeat=self.repeat.currentData()))
        box.addWidget(self.repeat)
        self.count = number("Сколько раз", 2, 999, 1, lambda n: self.change(count=n))
        self.gap = number("Промежуток, мс", 10, macros.PAUSE, 10, lambda n: self.change(gap=n))
        box.addSpacing(8)
        box.addWidget(text("ПАУЗЫ", "section"))
        self.pauses = QComboBox()
        self.pauses.setAccessibleName("Паузы")
        for key, name in PAUSES.items():
            self.pauses.addItem(tr(name), key)
        self.pauses.currentIndexChanged.connect(lambda _: self.arm())
        box.addWidget(self.pauses)
        self.length = number("Длина, мс", 1, macros.PAUSE, 10, lambda n: None)
        self.length[1].setValue(50)
        self.level = btn("Применить к шагам", self.level_pauses)
        box.addWidget(self.level)
        box.addStretch()
        self.trial = btn("Проверить", self.play)
        self.trial.setObjectName("tonal")
        box.addWidget(self.trial)
        self.delete = btn("Удалить макрос", self.remove)
        self.delete.setObjectName("prefReset")
        box.addWidget(self.delete)

    # -- showing -----------------------------------------------------------------
    @property
    def codes(self):
        return self.host.fn.codes

    def ready(self):
        return self.raw is not None and self.codes is not None and not self.working

    def where(self, macro):
        """"Fn + 3", or what is missing."""
        found = [("Fn + " if layer else "") + KEYS[i][0] for layer, i in self.store.keys(macro, self.codes)]
        return ", ".join(found) or tr("Клавиша не выбрана" if self.codes else "Клавиатура не подключена")

    def refresh(self):
        """Everything on the page from the macros as they are."""
        with QSignalBlocker(self.list):
            self.list.clear()
            for m in self.store.items:
                item = QListWidgetItem(f"{m['name']}\n{self.where(m)}")
                item.setIcon(glyph(0xE765 if m["place"] == BOARD else 0xE7F4))
                item.setSizeHint(QSize(100, 46))
                item.setToolTip(tr("В клавиатуре" if m["place"] == BOARD else "Через программу"))
                self.list.addItem(item)
            if self.macro in self.store.items:
                self.list.setCurrentRow(self.store.items.index(self.macro))
        used = self.store.used()
        self.room.setText(f"{tr('Память клавиатуры')}   {used} / {macros.ROOM}")
        self.gauge.setValue(min(used, macros.ROOM))
        m = self.macro
        self.middle.setCurrentIndex(1 if m else 0)
        self.side.setVisible(bool(m) and self.view.currentIndex() == 0)
        if m:
            if not self.name.hasFocus():
                self.name.setText(m["name"])
            self.places[m["place"]].setChecked(True)
            for field, value in ((self.count[1], m["count"]), (self.gap[1], m["gap"])):
                if field.hasFocus() and field.text() != field.textFromValue(field.value()):
                    continue  # somebody is typing
                with QSignalBlocker(field):
                    field.setValue(value)
            self.repeat.setCurrentIndex(self.repeat.findData(m["repeat"]))
            for part in self.count:
                part.setVisible(m["repeat"] == "times")
            for part in self.gap:
                part.setVisible(m["repeat"] != "once")
            self.keys.setText(self.where(m))
            if self.order is None:  # not while one of them is dragged
                self.show_steps(m["steps"])
        self.views[self.view.currentIndex()].setChecked(True)
        self.layers[self.layer].setChecked(True)
        self.paint_keys()
        self.arm()
        self.advise()

    def show_steps(self, steps, row=None):
        """The list of steps, with the same one chosen as before."""
        row = self.steps.currentRow() if row is None else row
        with QSignalBlocker(self.steps):
            self.steps.clear()
            for step in steps:
                item = QListWidgetItem(self.icon(step["do"]), describe(step))
                item.setSizeHint(QSize(100, 32))
                item.setToolTip(plain(step.get("target") or describe(step)))
                self.steps.addItem(item)
            if steps:
                self.steps.setCurrentRow(min(max(row, 0), len(steps) - 1))
        self.arm()

    icons = {}

    def icon(self, kind):
        if kind not in self.icons:
            self.icons = {**self.icons, kind: glyph(SIGNS[kind])}
        return self.icons[kind]

    def arm(self):
        """What can be pressed now."""
        m, row = self.macro, self.steps.currentRow()
        recording = self.recorder.active
        locked = self.sealed() or self.leaving()
        for b in (self.pen, self.twin, self.bin):
            b.setVisible(self.view.currentIndex() == 0)
            b.setEnabled(not recording and row >= 0)
        self.back.setEnabled(not recording and bool(self.past))
        for b in (self.plus, self.list, self.delete, *self.places.values(), *self.views, self.repeat):
            b.setEnabled(not recording)
        for b in self.adders:
            b.setEnabled(not recording and not locked)
        self.record_button.setEnabled(not locked)
        self.steps.setEnabled(not recording)
        same = self.pauses.currentData() == "same"
        for part in self.length:
            part.setVisible(same)
        self.level.setVisible(self.pauses.currentData() != "kept")
        self.level.setEnabled(not recording and bool(m) and any(s["do"] == "pause" for s in m["steps"]))
        playing = bool(m) and m["id"] in self.player.runs
        self.trial.setText(tr("Остановить" if playing else "Проверить"))
        self.trial.setEnabled(not recording and bool(m) and bool(m["steps"]))
        self.record_button.setText(tr("Остановить запись" if recording else "Записать нажатия"))
        self.delete.setEnabled(not recording and not self.working)
        self.write_button.setEnabled(not recording and self.ready() and not self.conflict and self.store.pending(self.raw))
        self.banner.setVisible(self.conflict and not self.working)
        self.board.setEnabled(self.ready())

    def sealed(self):
        """Another program wrote it, and nobody here can read its steps."""
        return bool(self.macro) and "raw" in self.macro and not self.macro["steps"]

    removing = None  # the number of the macro the last write takes away

    def leaving(self):
        """The keyboard is just forgetting this one."""
        return self.working and bool(self.macro) and self.macro["id"] == self.removing

    def advise(self):
        """One or two sentences about the macro on screen, the most useful ones."""
        m, words = self.macro, []
        if self.sealed():
            words.append("Этот макрос записан другой программой. Он работает, но шаги показать нельзя.")
        elif m and m["place"] == BOARD:
            if any(s["do"] == "text" for s in m["steps"]):
                words.append("Клавиатура печатает текст в той раскладке, которая включена в Windows. Любой язык печатает вариант «Через программу».")
            if macros.length(m["steps"]) > 300:
                words.append("Пока макрос играет, не запускай другой: клавиша может остаться нажатой, пока её не нажмёшь снова.")
            if not words and m["steps"]:
                words.append("Макрос живёт в клавиатуре и работает без программы на любом компьютере.")
        elif m:
            words.append("Макрос работает, пока Rainy Studio открыта, в том числе в трее. В окна, запущенные от администратора, Windows его не пускает.")
            if m["repeat"] in ("times", "toggle"):
                words.append("Второе нажатие клавиши останавливает его.")
        words.append("Не храни в макросах пароли. В сетевых играх макросы могут быть запрещены.")
        self.hint.setText(" ".join(map(tr, words[:2])))

    def paint_keys(self):
        """The drawn keyboard: this macro's keys, those of the others, and the Fn key."""
        colors, legends = ["#000000"] * 81, {}
        if self.codes:
            for i, code in enumerate(self.codes[self.layer]):
                title = self.store.title(code)
                if title is not None:
                    legends[i] = title[:5]
                    colors[i] = OWN if self.macro and code == self.macro["code"] else OTHER
                elif i in native.PROTECTED_BY_LAYER[self.layer] or i in native.SYSTEM[self.layer]:
                    colors[i] = LOCKED
        self.board.note = "" if self.ready() or self.working else tr("Клавиатура не подключена")
        self.board.colors = colors
        self.board.set_legends(legends)

    def restyle(self):
        self.icons = {}
        self.refresh()

    def retranslate(self):
        for box, names in ((self.repeat, REPEATS), (self.pauses, PAUSES)):
            for i, name in enumerate(names.values()):
                box.setItemText(i, tr(name))
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.watch.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.watch.stop()
        self.finish_recording()

    # -- choosing ----------------------------------------------------------------
    def choose(self, row):
        self.macro = self.store.items[row] if 0 <= row < len(self.store.items) else None
        self.refresh()
        self.show_steps(self.macro["steps"] if self.macro else [], 10 ** 6)

    def show_view(self, index):
        self.view.setCurrentIndex(index)
        self.refresh()

    def set_layer(self, layer):
        self.layer = layer
        self.refresh()

    # -- changing ----------------------------------------------------------------
    def saved(self, call, *args, **more):
        """Runs something that writes the file. True when it did."""
        try:
            call(*args, **more)
        except ValueError as error:
            self.host.notify(str(error))
        except OSError as error:
            self.host.notify(tr("Ошибка записи") + f" · {error}")
        else:
            return True
        self.refresh()
        return False

    def edit(self, steps=None, **more):
        """Every change of a macro goes through here: undo, the file, the player."""
        if self.macro is None or self.recorder.active or self.leaving():
            return False
        before, moved = deepcopy(self.macro), []
        if not self.saved(lambda: moved.append(self.store.edit(self.macro, steps, **more))):
            return False
        if before != self.macro:
            self.past = [*self.past, (before["id"], before)][-60:]
        self.player.bind(self.store.items)
        self.refresh()
        if moved[0]:
            self.host.notify(tr("Макрос переведён в программу") + " · " + tr(moved[0]))
        return True

    def change(self, **more):
        if self.macro and any(self.macro[key] != value for key, value in more.items()):
            self.edit(**more)

    def undo(self):
        while self.past and not self.recorder.active:
            ident, before = self.past.pop()
            macro = self.store.get(ident)
            if macro is None:
                continue
            # Its place in the keyboard may have changed since. That stays.
            now = {key: macro[key] for key in ("code", "next") if key in macro}
            before.pop("next", None)
            macro.clear()
            macro.update({**before, **now})
            self.macro = macro
            self.saved(self.store.save)
            self.player.bind(self.store.items)
            break
        self.refresh()

    def create(self):
        numbers = {m["name"] for m in self.store.items}
        name = next(n for n in (f"{tr('Макрос')} {i}" for i in range(1, 999)) if n not in numbers)
        if self.saved(self.store.check_room):
            self.macro = self.store.add(name)
            self.saved(self.store.save)
            self.view.setCurrentIndex(0)
            self.refresh()

    def bring(self, items):
        """Macros from a file. ValueError or OSError when they do not fit."""
        fresh = self.store.bring(items)
        self.macro = fresh[0]
        self.view.setCurrentIndex(0)
        self.refresh()
        self.host.notify("Макросы добавлены. Проверь шаги и назначь клавиши.")

    def common(self, layout):
        """A layout to give away: the number of a macro means nothing on another keyboard."""
        return {name: [self.home(layer, i) if place_of(code) == BOARD or self.store.title(code) is not None else code
                       for i, code in enumerate(layout[name])] for layer, name in enumerate(("base", "fn"))}

    def rename(self):
        name = self.name.text().strip()
        if self.macro and name and name != self.macro["name"]:
            self.edit(name=name)

    def insert(self, *steps):
        """New steps go below the chosen one. True when they did."""
        if not self.macro or not steps or self.sealed():
            return False
        now = self.macro["steps"]
        at = self.steps.currentRow() + 1 if now else 0
        if self.edit([*now[:at], *steps, *now[at:]]):
            self.show_steps(self.macro["steps"], at + len(steps) - 1)
            self.steps.scrollToItem(self.steps.currentItem())
            return True
        return False

    def replace(self, *steps):
        row = self.steps.currentRow()
        if 0 <= row < len(self.macro["steps"]):
            self.edit([*self.macro["steps"][:row], *steps, *self.macro["steps"][row + 1:]])

    def double_step(self):
        if self.steps.currentRow() >= 0:
            self.insert(deepcopy(self.macro["steps"][self.steps.currentRow()]))

    def remove_step(self):
        row = self.steps.currentRow()
        if self.macro and row >= 0 and self.view.currentIndex() == 0:
            self.edit(self.macro["steps"][:row] + self.macro["steps"][row + 1:])

    order = None  # the steps while one of them is dragged

    def carry(self, start, end):
        self.order = self.order or list(range(self.steps.count()))
        self.order.insert(end, self.order.pop(start))
        with QSignalBlocker(self.steps):
            self.steps.insertItem(end, self.steps.takeItem(start))
            self.steps.setCurrentRow(end)

    def dropped(self):
        order, self.order = self.order, None
        if order and self.macro and len(order) == len(self.macro["steps"]):
            self.edit([self.macro["steps"][i] for i in order])

    def level_pauses(self):
        kind, ms = self.pauses.currentData(), self.length[1].value()
        steps = [{**s, "ms": ms} if s["do"] == "pause" else s for s in self.macro["steps"]
                 if s["do"] != "pause" or kind == "same"]
        self.edit(steps)

    # -- steps by hand
    def menu(self, fill):
        menu = QMenu(self)
        fill(menu)
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def catalog(self, menu, call):
        """All keys a macro can press, by their groups."""
        for group, entries in native.CATALOG.items():
            keys = [(c, n) for c, n in entries if c in macros.KEYS and (
                c not in TRIGGERS or self.macro["place"] == BOARD and self.store.title(c) is None)]
            if keys:
                sub = menu.addMenu(tr(group))
                for code, name in keys:
                    sub.addAction(tr(name), lambda c=code: call(c))

    def key_menu(self):
        def fill(menu):
            menu.addAction(tr("Нажать на клавиатуре"), lambda: self.record(True))
            menu.addSeparator()
            self.catalog(menu, lambda code: self.insert({"do": "key", "code": code, "mods": 0}))
        self.menu(fill)

    def ask_pause(self, value):
        return QInputDialog.getInt(self, tr("Пауза"), tr("Сколько миллисекунд ждать"), value, 1, macros.PAUSE, 10)

    def ask_text(self, value):
        """The steps that type it. A long text needs more than one."""
        words, ok = QInputDialog.getMultiLineText(self, tr("Текст"), tr("Что напечатать"), value)
        words = "".join(c for c in words if c >= " " or c in "\n\t") if ok else ""
        return [{"do": "text", "text": words[i:i + macros.LETTERS]} for i in range(0, len(words), macros.LETTERS)]

    def add_pause(self):
        ms, ok = self.ask_pause(self.length[1].value())
        if ok:
            self.insert({"do": "pause", "ms": ms})

    def add_text(self):
        self.insert(*self.ask_text(""))

    def mouse_menu(self, put=None):
        put = put or self.insert

        def fill(menu):
            for button, name in MOUSE.items():
                menu.addAction(tr(name), lambda b=button: put({"do": "mouse", "button": b, "act": "click"}))
            for act, name in HOLDS.items():
                sub = menu.addMenu(tr(name))
                for button, caption in MOUSE.items():
                    sub.addAction(tr(caption), lambda b=button, a=act: put({"do": "mouse", "button": b, "act": a}))
            menu.addSeparator()
            menu.addAction(tr("Колесо ↑"), lambda: put({"do": "wheel", "by": 1}))
            menu.addAction(tr("Колесо ↓"), lambda: put({"do": "wheel", "by": -1}))
        self.menu(fill)

    def run_menu(self, put=None, target=""):
        put = put or self.insert

        def program():
            path, _ = QFileDialog.getOpenFileName(self, tr("Программа"), "", tr("Программы") + " (*.exe *.lnk *.bat *.cmd)")
            if path:
                put({"do": "run", "target": path.replace("/", "\\")})

        def page():
            address, ok = QInputDialog.getText(self, tr("Сайт"), tr("Адрес страницы"), QLineEdit.Normal,
                                               target if target.startswith("http") else "https://")
            address = address.strip()
            if ok and address:
                put({"do": "run", "target": address if "://" in address else "https://" + address})

        def fill(menu):
            menu.addAction(tr("Выбрать программу…"), program)
            menu.addAction(tr("Адрес сайта…"), page)
        self.menu(fill)

    def edit_step(self):
        row = self.steps.currentRow()
        if self.recorder.active or not self.macro or not 0 <= row < len(self.macro["steps"]):
            return
        step = self.macro["steps"][row]
        kind = step["do"]
        if kind == "pause":
            ms, ok = self.ask_pause(step["ms"])
            if ok:
                self.replace({**step, "ms": ms})
        elif kind == "text":
            if steps := self.ask_text(step["text"]):
                self.replace(*steps)
        elif kind == "wheel":
            by, ok = QInputDialog.getInt(self, tr("Мышь"), tr("Шагов колеса, вниз с минусом"), step["by"], -100, 100)
            if ok and by:
                self.replace({**step, "by": by})
        elif kind == "mouse":
            self.mouse_menu(self.replace)
        elif kind == "run":
            self.run_menu(self.replace, step["target"])
        else:
            self.menu(lambda menu: self.key_options(menu, step))

    def key_options(self, menu, step):
        code, mods = step["code"], step.get("mods", 0)
        for kind, name in (("key", "Нажать"), *HOLDS.items()):
            new = {"do": kind, "code": code, **({"mods": mods} if kind == "key" else {})}
            action = menu.addAction(tr(name), lambda s=new: self.replace(s))
            action.setCheckable(True)
            action.setChecked(step["do"] == kind)
        if step["do"] == "key" and code not in macros.MODS:
            menu.addSeparator()
            for bit, name in native.MODS:
                action = menu.addAction(f"{tr('Вместе с')} {name}", lambda b=bit: self.replace({**step, "mods": mods ^ b}))
                action.setCheckable(True)
                action.setChecked(bool(mods & bit))
        menu.addSeparator()
        self.catalog(menu.addMenu(tr("Другая клавиша")), lambda c: self.replace({**step, "code": c}))

    # -- recording ---------------------------------------------------------------
    def record(self, single=False):
        if self.recorder.active:
            self.finish_recording()
            return
        if not self.macro or self.sealed() or self.leaving() or not self.host.isActiveWindow():
            return
        self.player.stop_all()
        self.name.clearFocus()
        self.single, self.seen = single, 0
        if not self.recorder.start():
            self.host.notify("Windows не разрешила запись клавиш")
            return
        self.host.notify("Нажми клавишу или сочетание" if single else "Идёт запись. Нажимай клавиши, потом останови её кнопкой")
        self.arm()

    def recorded(self):
        kind = "none" if self.single else self.pauses.currentData()
        return tidy(self.recorder.events, {"kept": "kept", "none": 0}.get(kind, self.length[1].value()))

    def finish_recording(self):
        if not self.recorder.active:
            return
        self.recorder.stop()
        steps = self.recorded()
        self.show_steps(self.macro["steps"], self.kept_row())
        if not steps:
            self.host.notify("Ничего не записано")
        elif self.insert(*steps):  # otherwise it has said why not
            self.host.notify(f"{tr('Записано шагов')}: {len(steps)}")
        self.arm()

    def kept_row(self):
        """The step the recording goes below: the preview has moved the choice."""
        return self.below if self.seen else self.steps.currentRow()

    below = 0

    def tick(self):
        """Follows the recording and what is playing, while the page is open."""
        r = self.recorder
        if r.active:
            if len(r.events) != self.seen:
                if not self.seen:
                    self.below = self.steps.currentRow()
                self.seen = len(r.events)
                now, fresh = self.macro["steps"], self.recorded()
                at = self.below + 1 if now else 0
                self.show_steps([*now[:at], *fresh, *now[at:]], at + len(fresh) - 1)
                self.steps.scrollToItem(self.steps.currentItem())
            if (r.full or self.single and r.events and not r.down or time.monotonic() - r.last > QUIET
                    or not self.host.isActiveWindow()):
                self.finish_recording()
        elif self.macro and (self.macro["id"] in self.player.runs) != (self.trial.text() == tr("Остановить")):
            self.arm()

    # -- playing -----------------------------------------------------------------
    def play(self):
        if self.macro["id"] in self.player.runs:
            self.player.stop_all()
        else:
            self.player.play(self.macro)
            self.host.notify("Макрос сыграет через 3 секунды. Перейди в нужное окно.")
        self.arm()

    # -- the keyboard ------------------------------------------------------------
    def home(self, layer, idx):
        """What a key goes back to when its macro leaves it."""
        code = self.host.fn.default(layer, idx)
        ours = place_of(code) == BOARD or self.store.title(code) is not None
        return factory(layer, idx) if ours else code

    def commit(self, settle=False, **what):
        """Writes the memory and the keys in one go."""
        if not self.ready():
            self.host.notify("Подключи клавиатуру, чтобы записать макросы")
            return
        if self.conflict and not settle:
            self.host.notify("Сначала выбери, какие макросы оставить")
            return
        plans = []
        if not self.saved(lambda: plans.append(self.store.plan(self.codes, self.raw, self.home, **what))):
            return
        self.removing = what.get("remove")
        self.busy(True)
        self.host.native("macros_write", plans[0])

    def take(self):
        if not self.ready():
            return
        before = deepcopy(self.store.items)
        if self.saved(self.store.take, self.raw):
            self.conflict = False
            self.past += [(old["id"], old) for old, new in zip(before, self.store.items) if old != new]
            self.player.bind(self.store.items)
            self.refresh()

    def busy(self, state):
        self.working = state
        self.arm()

    def loaded(self, raw):
        """The memory was read."""
        self.raw = raw
        self.saved(self.look)
        self.macro = self.macro or (self.store.items[0] if self.store.items else None)
        self.player.bind(self.store.items)
        self.refresh()

    def look(self):
        self.conflict = self.store.adopt(self.raw)

    def written(self, raw, plan):
        self.raw, self.working, self.conflict = raw, False, False
        row = self.store.items.index(self.macro) if self.macro in self.store.items else 0
        self.saved(self.store.done, plan)
        self.forget()
        if self.macro not in self.store.items:
            self.macro = self.store.items[min(row, len(self.store.items) - 1)] if self.store.items else None
        self.player.bind(self.store.items)
        self.refresh()

    def forget(self):
        """Numbers of removed macros are used again, so their past has to go."""
        self.past = [(ident, before) for ident, before in self.past if self.store.get(ident)]

    def lost(self, just_now=True):
        """No keyboard: nothing may go on repeating, the key that stops it is gone too.
        Over Bluetooth there is never a link, but the keys work: only its end counts."""
        if just_now:
            self.player.stop_all()
        self.raw, self.working = None, False
        self.refresh()

    def pick(self, idx):
        if not self.macro or not self.ready():
            return
        if idx in native.PROTECTED_BY_LAYER[self.layer]:
            self.host.notify("Клавишу Fn переназначить нельзя: без неё пропадёт слой Fn")
            return
        if (self.layer, idx) in self.store.keys(self.macro, self.codes):
            self.commit(clear=(self.layer, idx))
            return
        if not self.macro["steps"] and "raw" not in self.macro:
            self.host.notify("Сначала добавь в макрос шаги")
            return
        code = self.codes[self.layer][idx]
        if idx in native.SYSTEM[self.layer] and self.store.title(code) is None and QMessageBox.question(
                self, tr("Системная клавиша"),
                f"Fn + {KEYS[idx][0]}   ·   {tr(native.name(code))} → {plain(self.macro['name'])}\n\n"
                + tr("Заменить системную функцию? Она станет недоступна до переназначения или возврата к исходной настройке."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.StandardButton.Yes:
            return
        self.commit(assign=(self.macro["id"], self.layer, idx))

    def remove(self):
        m = self.macro
        if m["code"] is not None and not self.ready():
            self.host.notify("Подключи клавиатуру: макрос нужно убрать и из неё")
            return
        if (m["steps"] or "raw" in m) and QMessageBox.question(
                self, tr("Удалить макрос"), f"«{plain(m['name'])}»\n\n" + tr("Удалить макрос? Его клавиши снова станут обычными."),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.StandardButton.Yes:
            return
        if m["code"] is not None or "next" in m:
            self.commit(remove=m["id"])
            return
        row = self.store.items.index(m)
        self.saved(self.store.drop, m)
        self.forget()
        self.macro = self.store.items[min(row, len(self.store.items) - 1)] if self.store.items else None
        self.refresh()

    def entries(self):
        """For the page with the keys: [(keycode, name)] of the macros that have a code."""
        return [(m["code"], m["name"]) for m in self.store.items if m["code"] is not None]

    def close_down(self):
        self.finish_recording()
        self.player.close()
