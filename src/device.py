"""The keyboard itself: the assistant that gets it ready, and the page that tells
what it is, checks its keys and lights, and writes a report for a complaint."""
import math
import platform
from pathlib import Path
from statistics import median

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from firmware import update
import fx
import journal
import languages
from languages import tr
import layers
import mix
from profiles import KEYS, PROFILE
import protocol
import ready as mixes
from version import VERSION
from widgets import Keyboard

NEEDED = 8  # the extension version this program is made for
OFFLINE = "Нет связи. Подключи клавиатуру."
FACTORY_TEXT = ("Скачай на сайте Wobkey файл RGB Firmware (Standard/Pro) и выбери его здесь. "
                "Запускать его не нужно.")
COLOURS = (("Красный", "#ff0000"), ("Зелёный", "#00ff00"), ("Синий", "#0000ff"), ("Белый", "#ffffff"))


def state(host):
    """absent; wireless: it answers, but an update needs the cable; factory; old; ready."""
    if host.port.property("offline"):
        return "absent"
    if host.active is not None and protocol.LINK.streamer.version >= NEEDED:
        return "ready"
    if host.last_port != "USB":
        return "wireless"
    return "factory" if host.active is None else "old"


def firmware_name(crc=None, version=0, stock=False, minor=0):
    known = update.KNOWN.get(crc)
    if known == "stock" or (known is None and stock):
        return tr("Заводская V0111")
    named = {"v9": "V9.2", "v9-first": "V9.1", "v9-original": "V9", "v8": "V8.1", "v8-original": "V8", "v8a": "V8", "studio": "V5"}
    if known:
        return "Rainy Studio " + named.get(known, known[:2].upper())
    return f"Rainy Studio V{version}" + (f".{minor}" if minor else "") if version else "Rainy Studio"


def report(host, info):
    """Plain text for a complaint. No key presses, no names of programs or profiles."""
    times = info.get("times") or []
    screen = host.screen()
    lines = [
        f"Rainy Studio {VERSION}",
        f"Windows {platform.version()}, Python {platform.python_version()}",
        f"Window {host.width()}x{host.height()}, scale {screen.devicePixelRatio():g}",
        f"Language {languages.LANGS[languages.LANG]}",
        "",
        f"State {state(host)}, port {info.get('port') or '-'}",
        f"Extension V{info.get('version', 0)}, CRC {info.get('crc') or '-'}",
        f"Answers {len(times)}, lost {info.get('lost', 0)}"
        + (f", median {median(times):.1f} ms, longest {max(times):.1f} ms" if times else ""),
        f"Battery {host.automation.level if host.automation.level is not None else '-'}, "
        f"external power {host.automation.powered}, charging {host.automation.charging}",
        "",
        f"Profiles {len(host.library)}, program rules {len(host.rules)}, "
        f"effect running {bool(host.effects.streaming)}",
        "Power " + ", ".join(f"{key}={value}" for key, value in host.power.items()),
        "",
        "--- " + journal.NAME,
    ]
    try:
        log = PROFILE.with_name(journal.NAME).read_text("utf-8", "replace").splitlines()[-200:]
    except OSError:
        log = ["-"]
    return journal.HOME.sub("~", "\n".join(lines + log)) + "\n"


def button(line, value, slot, kind=""):
    b = QPushButton(value)
    b.setObjectName(kind)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.NoFocus)  # keys under test must not press buttons
    b.clicked.connect(lambda: slot())
    line.addWidget(b)
    return b


def label(value, kind="sub", wrap=False):
    view = QLabel(value)
    view.setObjectName(kind)
    view.setWordWrap(wrap)
    return view


class Device(QWidget):
    """The "Device" section of the settings."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.info = {}
        self.asking = False
        self.testing = False
        self.lamp = None
        self.resume = None
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(9)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(7)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        box.addLayout(grid)
        self.values = {}
        names = (("model", "Модель"), ("firmware", "Прошивка"), ("port", "Подключение"), ("battery", "Заряд батареи"),
                 ("shows", "Сейчас играет"), ("delay", "Задержка"), ("program", "Версия программы"),
                 ("lost", "Потеряно ответов"))
        for n, (key, name) in enumerate(names):
            grid.addWidget(label(name), n // 2, n % 2 * 2)
            value = self.values[key] = label("—", "heading")
            value.setTextFormat(Qt.PlainText)
            grid.addWidget(value, n // 2, n % 2 * 2 + 1)
        self.board = Keyboard(["#000000"] * fx.N)
        self.board.setAttribute(Qt.WA_TransparentForMouseEvents)
        box.addWidget(self.board, 1)
        self.note = label("", wrap=True)
        box.addWidget(self.note)
        line = QHBoxLayout()
        line.setSpacing(6)
        box.addLayout(line)
        self.keys = button(line, "Тест клавиш", self.toggle_keys, "tonal")
        line.addStretch()
        line.addWidget(label("Тест подсветки"))
        self.lamps = []
        for name, colour in COLOURS:
            b = button(line, name, lambda c=colour: self.toggle_lamp(c), "chip")
            b.setCheckable(True)
            self.lamps.append((b, colour))
        line = QHBoxLayout()
        line.setSpacing(6)
        box.addLayout(line)
        self.check = button(line, "Проверить связь", self.inspect)
        button(line, "Помощник подключения", lambda: host.switch(host.ASSISTANT))
        line.addStretch()
        button(line, "Сохранить отчёт…", self.save).setToolTip(
            "В отчёте нет нажатий и названий программ и профилей")
        self.clock = QTimer(self, interval=1000)
        self.clock.timeout.connect(self.refresh)
        self.key_timer = QTimer(self, interval=30)
        self.key_timer.timeout.connect(self.watch_keys)
        # The keyboard drops the colour by itself soon after the last word.
        self.lamp_timer = QTimer(self, interval=2200)
        self.lamp_timer.timeout.connect(self.shine)

    # -- facts -----------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.clock.start()
        self.inspect()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()
        self.stop_keys()
        self.stop_lamp()

    def inspect(self):
        if self.asking or self.host.updating:
            return
        self.asking = True
        self.check.setEnabled(False)
        self.host.connection.submit("inspect")

    def inspected(self, result):
        self.asking = False
        self.check.setEnabled(True)
        self.info = result[2] if result else {}
        self.refresh()

    def shows(self):
        h = self.host
        if h.effects.streaming:
            return tr("Анимации") + " · " + h.effects.title.text()
        if h.active:
            return tr("Раскраска")
        return tr("Микс из памяти клавиатуры" if protocol.LINK.mix else "Штатные эффекты")

    def refresh(self):
        h, now = self.host, state(self.host)
        answers = now != "absent"
        if not answers:
            self.info = {}
        times = self.info.get("times")
        values = dict(
            model="Wobkey Rainy 75 Pro" if answers else "—",
            firmware=firmware_name(self.info.get("crc"), protocol.LINK.streamer.version, h.active is None,
                                   protocol.LINK.minor)
            + ("  ·  " + tr("в настройках есть V9.2")
               if 0 < protocol.LINK.streamer.version < 9 or (protocol.LINK.streamer.version == 9 and protocol.LINK.minor < 2)
               else "")
            if answers else "—",
            port=tr(h.last_port) if answers else tr("○  Нет связи").removeprefix("○  "),
            battery=h.automation.status() or "—",
            shows=self.shows() if answers and h.active is not None else "—",
            delay=f"{median(times):.0f} / {max(times):.0f} ms" if times else "—",
            program=VERSION,
            lost=f"{self.info['lost']} / {self.info['lost'] + len(times)}" if times else "—",
        )
        for key, value in values.items():
            self.values[key].setText(value)
        able = now == "ready" and not h.updating
        for b, _ in self.lamps:
            b.setEnabled(able)
            b.setToolTip("" if able else tr("Нужна прошивка Rainy Studio"))
        if not able and self.lamp:
            self.stop_lamp()

    # -- keys ------------------------------------------------------------------
    def toggle_keys(self):
        if self.testing:
            self.stop_keys()
            return
        self.testing = True
        self.seen = set()
        fx.PRESSES.poll()
        fx.PRESSES.seen.clear()
        self.board.grabKeyboard()  # Tab, Space and Enter are only keys here
        self.keys.setText(tr("Остановить тест"))
        self.key_timer.start()
        self.watch_keys()

    def watch_keys(self):
        fx.PRESSES.poll()
        if self.host.isActiveWindow():
            self.seen |= fx.PRESSES.seen
            held = fx.PRESSES.held()
        else:
            held = set()  # typing in other programs is none of our business
        fx.PRESSES.seen.clear()
        self.board.colors = ["#2ee6a6" if i in self.seen else "#000000" for i in range(fx.N)]
        self.board.pressing = {i: 1.0 for i in held}
        self.board.refresh()
        total = len(set(fx.VK_LED.values()))
        self.note.setText(f"{tr('Проверено')} {len(self.seen)} / {total}   ·   "
                          + tr("Нажимай клавиши по одной. Fn не видна Windows."))

    def stop_keys(self):
        if not self.testing:
            return
        self.testing = False
        self.key_timer.stop()
        self.board.releaseKeyboard()
        self.board.pressing = {}
        self.board.colors = ["#000000"] * fx.N
        self.board.refresh()
        self.note.setText("")
        self.keys.setText(tr("Тест клавиш"))

    # -- lights ----------------------------------------------------------------
    def toggle_lamp(self, colour):
        if self.lamp == colour or self.host.updating:
            self.stop_lamp()
            return
        if self.lamp is None and self.host.effects.streaming:
            self.resume = self.host.running_effect()
            self.host.effects.stop()
        self.lamp = colour
        self.mark()
        self.shine()
        self.lamp_timer.start()

    def mark(self):
        for b, colour in self.lamps:
            b.setChecked(colour == self.lamp)

    def shine(self):
        self.host.connection.submit("lamp", mix.pack([layers.layer("solid", 100, 0, stops=[self.lamp])]))

    def lit(self, result):
        """The answer of the keyboard. False: its light is off."""
        if self.lamp and result and not result[2]:
            self.stop_lamp()
            self.host.notify("Подсветка выключена на самой клавиатуре")

    def stop_lamp(self):
        if self.lamp is None:
            self.mark()
            return
        self.lamp = None
        self.lamp_timer.stop()
        self.mark()
        host, effect = self.host, self.resume
        self.resume = None
        if host.exiting:
            host.resume_effect = effect or host.resume_effect
        elif effect:
            host.resume_effect = effect
            host.resume()
        elif host.online:
            host.automation.relight()

    # -- report ----------------------------------------------------------------
    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, tr("Сохранить отчёт…"), "Rainy-report.txt", "TXT (*.txt)")
        if not path:
            return
        try:
            Path(path).write_text(report(self.host, self.info), "utf-8")
            self.host.notify("Файл сохранён")
        except OSError as error:
            self.host.notify(tr("Ошибка записи") + f" · {error}")


class Step(QWidget):
    """One line of the assistant. Only the current one shows what there is to do."""

    def __init__(self, number, title):
        super().__init__()
        self.number = number
        line = QHBoxLayout(self)
        line.setContentsMargins(18, 9, 18, 9)
        line.setSpacing(14)
        self.sign = label(str(number), "step")
        self.sign.setFixedSize(28, 28)
        self.sign.setAlignment(Qt.AlignCenter)
        line.addWidget(self.sign, 0, Qt.AlignTop)
        self.body = QVBoxLayout()
        self.body.setSpacing(6)
        line.addLayout(self.body, 1)
        self.title = label(title, "heading")
        self.title.setMinimumHeight(28)
        head = QHBoxLayout()
        self.body.addLayout(head)
        head.addWidget(self.title)
        head.addStretch()
        self.result = label("")
        head.addWidget(self.result)
        self.text = label("", wrap=True)
        self.body.addWidget(self.text)

    def show_state(self, text, done, current):
        for view, shown in ((self.text, current), (self.result, done)):
            view.setText(tr(text))
            view.setVisible(shown)
        self.sign.setText("✓" if done else str(self.number))
        stage = "done" if done else "now" if current else "later"
        if self.sign.property("stage") != stage:
            for view in (self.sign, self.title):
                view.setProperty("stage", stage)
                view.style().unpolish(view)
                view.style().polish(view)


class Tile(QPushButton):
    """A big button: a sign, a name and a line about it."""

    def __init__(self, glyph, name, text, slot):
        super().__init__()
        self.setObjectName("tile")
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.clicked.connect(lambda: slot())
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 13, 16, 13)
        box.setSpacing(4)
        for view in (label(glyph, "tileGlyph"), label(name, "heading"), label(text, wrap=True)):
            view.setAttribute(Qt.WA_TransparentForMouseEvents)
            view.setAlignment(Qt.AlignTop)
            box.addWidget(view)
        box.setStretch(2, 1)


class Assistant(QWidget):
    """Cable, factory file, firmware: everything a new keyboard needs, in one place."""

    HINT = ("Esc", "Tab", "Fn")  # what switches the keyboard to the cable

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.settings = host.settings_page
        self.asked = 0
        self.phase = 0.0
        self.lit = 0.0      # how much of the board is alight, 0..1
        self.stage = None   # 0..2: the current step, 3: everything is done
        self.show_mix = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        column = QWidget()
        column.setMaximumWidth(860)
        outer.addStretch(1)
        outer.addWidget(column, 100)
        outer.addStretch(1)
        box = QVBoxLayout(column)
        box.setContentsMargins(0, 4, 0, 4)
        box.setSpacing(6)
        box.addStretch(1)
        self.title = label("Настройка клавиатуры", "title")
        self.lead = label("Три шага, и заработают свои цвета и анимации.", wrap=True)
        for view in (self.title, self.lead):
            view.setAlignment(Qt.AlignCenter)
            box.addWidget(view)
        self.board = Keyboard(["#000000"] * fx.N)
        self.board.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.board.setMinimumHeight(120)
        self.board.setMaximumHeight(350)
        box.addWidget(self.board, 20)

        self.steps = QFrame()
        self.steps.setObjectName("card")
        rows = QVBoxLayout(self.steps)
        rows.setContentsMargins(0, 4, 0, 4)
        rows.setSpacing(0)
        self.cable = Step(1, "Подключи клавиатуру кабелем")
        self.file = Step(2, "Выбери файл с сайта Wobkey")
        self.flash = Step(3, "Установи прошивку")
        for step in (self.cable, self.file, self.flash):
            if step is not self.cable:
                rule = QFrame()
                rule.setObjectName("prefLine")
                rule.setFixedHeight(1)
                rows.addWidget(rule)
            rows.addWidget(step)
        box.addWidget(self.steps)
        line = QHBoxLayout()
        self.file.body.addLayout(line)
        self.sources = [
            button(line, "Выбрать файл…", self.pick, "primary"),
            button(line, "Сайт Wobkey", lambda: QDesktopServices.openUrl(QUrl(update.SITE)))]
        line.addStretch()
        line = QHBoxLayout()
        self.flash.body.addLayout(line)
        self.install = button(line, "Установить", self.start, "primary")
        self.risk = QCheckBox("Я устанавливаю прошивку на свой страх и риск")
        self.risk.setFocusPolicy(Qt.NoFocus)
        self.risk.toggled.connect(self.refresh)
        line.addSpacing(8)
        line.addWidget(self.risk)
        line.addStretch()
        self.progress = QProgressBar()
        self.flash.body.addWidget(self.progress)
        self.progress.hide()
        self.settings.progress.valueChanged.connect(self.progress.setValue)
        # Outside the steps: a failed update may leave the first one as the current.
        self.told = label("", wrap=True)
        self.told.setTextFormat(Qt.PlainText)
        self.told.setAlignment(Qt.AlignCenter)
        self.told.hide()
        box.addWidget(self.told)
        self.settings.told.connect(self.tell)

        self.tiles = QWidget()
        line = QHBoxLayout(self.tiles)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(12)
        tiles = [Tile(*each, lambda n=n: host.switch(n)) for n, each in enumerate((
            ("\ue945", "Анимации", "Готовые эффекты и свои слои"),
            ("\ue790", "Раскраска", "Свой цвет для каждой клавиши"),
            ("\ue765", "Клавиши", "Новые действия для клавиш"),
            ("\ue768", "Макросы", "Много нажатий одной клавишей")))]
        for tile in tiles:
            line.addWidget(tile, 1)
        self.begin = tiles[0]
        box.addWidget(self.tiles)
        line = QHBoxLayout()
        line.addStretch()
        box.addLayout(line)
        self.leave = button(line, "Пропустить", lambda: host.switch(0), "quiet")
        line.addStretch()
        box.addStretch(1)
        self.clock = QTimer(self, interval=500)
        self.clock.timeout.connect(self.tick)
        self.player = QTimer(self, interval=33)
        self.player.timeout.connect(self.play)

    def showEvent(self, event):
        super().showEvent(event)
        self.asked = 0
        self.refresh()
        self.clock.start()
        self.player.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()
        self.player.stop()
        self.risk.setChecked(False)
        self.tell("")

    def tick(self):
        # The usual check comes every 12 s: too slow for somebody plugging a cable.
        self.asked += 1
        if self.asked % 5 == 0 and state(self.host) != "ready" and not self.host.connection.running:
            self.host.probe()
        self.refresh()

    def tell(self, text):
        self.told.setText(text)
        self.told.setVisible(bool(text) and self.stage != 3)
        self.host.ambient_from()

    def play(self):
        """The board above the steps: it lights up as they get done, then plays."""
        self.phase += 0.033
        if self.stage == 3:
            if self.show_mix is None:
                self.show_mix = mixes.Moving([layers.layer("aurora", 100, 0, **fx.defaults(fx.BY_ID["aurora"]))])
            self.board.colors = self.show_mix.colors(0.033)
        else:
            goal = (self.stage + (self.progress.value() / 100 if self.host.updating else 0)) / 3
            self.lit += (goal - self.lit) * 0.12
            accent = QColor(self.host.roles["primary"])
            glow = 0.55 + 0.45 * math.sin(self.phase * 3.6)
            colors = []
            for name, x, y, w, *_ in KEYS:
                power = max(0.0, min(1.0, (self.lit * 18 - x - w / 2) / 1.6))
                if self.stage == 0 and name in self.HINT:
                    power = glow
                colors.append(QColor.fromRgbF(*(v * power for v in accent.getRgbF()[:3])).name())
            self.board.colors = colors
        self.board.refresh()

    def refresh(self):
        now, busy = state(self.host), self.host.updating
        ready = now == "ready"
        try:
            found = bool(update.factory())
        except update.Missing:
            found = False
        wired = now not in ("absent", "wireless")
        stage = 2 if busy else 3 if ready else 0 if not wired else 2 if found else 1
        self.cable.show_state({
            "absent": "Вставь кабель USB и выбери проводной режим: Fn + Tab → Esc.",
            "wireless": "Клавиатура отвечает через донгл. Для прошивки вставь кабель и выбери Fn + Tab → Esc.",
        }.get(now, "Клавиатура подключена"), stage > 0, stage == 0)
        self.file.show_state("Заводской образ найден" if found else FACTORY_TEXT, found, stage == 1)
        for b in self.sources:
            b.setVisible(stage == 1)
        self.flash.show_state("Без неё свои цвета и анимации не работают. Не отключай кабель до конца установки.",
                              False, stage == 2)
        self.risk.setVisible(stage == 2 and not busy)
        self.install.setVisible(stage == 2 and not busy)
        self.install.setEnabled(found and now in ("factory", "old") and self.risk.isChecked())
        self.progress.setVisible(busy)
        self.leave.setVisible(stage != 3 and not busy)
        if stage != self.stage:
            self.stage = stage
            done = stage == 3
            self.title.setText(tr("Клавиатура готова" if done else "Настройка клавиатуры"))
            self.lead.setText(tr("Прошивка Rainy Studio установлена" if done else
                                 "Три шага, и заработают свои цвета и анимации."))
            self.steps.setVisible(not done)
            self.tiles.setVisible(done)
            self.told.setVisible(bool(self.told.text()) and not done)
            self.host.ambient_from()

    def pick(self):
        self.settings.pick_factory()
        self.refresh()

    def start(self):
        self.settings.risk.setChecked(True)
        self.risk.setChecked(False)
        self.settings.prepare("v9")
        self.refresh()
