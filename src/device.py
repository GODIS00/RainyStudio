"""The keyboard itself: the assistant that gets it ready, and the page that tells
what it is, checks its keys and lights, and writes a report for a complaint."""
import platform
from pathlib import Path
from statistics import median

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QApplication, QCheckBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QVBoxLayout, QWidget)

from firmware import update
import fx
import journal
import languages
from languages import tr
import layers
import mix
from profiles import PROFILE
import protocol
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


def firmware_name(crc=None, version=0, stock=False):
    known = update.KNOWN.get(crc)
    if known == "stock" or (known is None and stock):
        return tr("Заводская V0111")
    named = {"v8": "V8.1", "v8-original": "V8", "v8a": "V8", "studio": "V5"}
    if known:
        return "Rainy Studio " + named.get(known, known[:2].upper())
    return f"Rainy Studio V{version}" if version else "Rainy Studio"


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
        button(line, "Помощник подключения", lambda: host.switch(5))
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
            firmware=firmware_name(self.info.get("crc"), protocol.LINK.streamer.version, h.active is None)
            + ("  ·  " + tr("в настройках есть V9") if 0 < protocol.LINK.streamer.version < 9 else "")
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


class Step(QFrame):
    def __init__(self, number, title):
        super().__init__()
        self.setObjectName("card")
        self.number = number
        line = QHBoxLayout(self)
        line.setContentsMargins(18, 14, 18, 14)
        line.setSpacing(16)
        self.sign = label(str(number), "badge")
        self.sign.setFixedSize(34, 30)
        self.sign.setAlignment(Qt.AlignCenter)
        line.addWidget(self.sign, 0, Qt.AlignTop)
        self.body = QVBoxLayout()
        self.body.setSpacing(7)
        line.addLayout(self.body, 1)
        self.body.addWidget(label(title, "heading"))
        self.text = label("", wrap=True)
        self.body.addWidget(self.text)

    def show_state(self, text, done):
        self.text.setText(tr(text))
        self.sign.setText("✓" if done else str(self.number))


class Assistant(QWidget):
    """Cable, factory file, firmware: everything a new keyboard needs, in one place."""

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.settings = host.settings_page
        self.asked = 0
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 5, 0, 0)
        box.setSpacing(12)
        box.addWidget(label("Настройка клавиатуры", "title"))
        box.addWidget(label("Три шага, и заработают свои цвета и анимации.", wrap=True))
        self.cable = Step(1, "Подключи клавиатуру кабелем")
        self.file = Step(2, "Выбери файл с сайта Wobkey")
        self.flash = Step(3, "Установи прошивку")
        for step in (self.cable, self.file, self.flash):
            box.addWidget(step)
        line = QHBoxLayout()
        self.file.body.addLayout(line)
        self.sources = [
            button(line, "Сайт Wobkey", lambda: QDesktopServices.openUrl(QUrl(update.SITE))),
            button(line, "Выбрать файл…", self.pick, "tonal")]
        line.addStretch()
        self.risk = QCheckBox("Я устанавливаю прошивку на свой страх и риск")
        self.risk.setFocusPolicy(Qt.NoFocus)
        self.risk.toggled.connect(self.refresh)
        self.flash.body.addWidget(self.risk)
        line = QHBoxLayout()
        self.flash.body.addLayout(line)
        self.install = button(line, "Установить", self.start, "primary")
        line.addStretch()
        self.progress = QProgressBar()
        self.flash.body.addWidget(self.progress)
        self.progress.hide()
        self.settings.progress.valueChanged.connect(self.progress.setValue)
        self.told = label("", wrap=True)
        self.told.setTextFormat(Qt.PlainText)
        self.told.hide()
        self.flash.body.addWidget(self.told)
        self.settings.told.connect(self.tell)
        box.addStretch()
        line = QHBoxLayout()
        line.addStretch()
        box.addLayout(line)
        self.leave = button(line, "Пропустить", lambda: host.switch(0))
        self.begin = button(line, "Начать", lambda: host.switch(0), "primary")
        self.clock = QTimer(self, interval=500)
        self.clock.timeout.connect(self.tick)

    def showEvent(self, event):
        super().showEvent(event)
        self.asked = 0
        self.refresh()
        self.clock.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.clock.stop()
        self.risk.setChecked(False)
        self.told.hide()

    def tick(self):
        # The usual check comes every 12 s: too slow for somebody plugging a cable.
        self.asked += 1
        if self.asked % 5 == 0 and state(self.host) != "ready" and not self.host.connection.running:
            self.host.probe()
        self.refresh()

    def tell(self, text):
        self.told.setText(text)
        self.told.setVisible(bool(text))

    def refresh(self):
        now, busy = state(self.host), self.host.updating
        ready = now == "ready"
        self.cable.show_state({
            "absent": "Вставь кабель USB и выбери проводной режим: Fn + Tab → Esc.",
            "wireless": "Клавиатура отвечает через донгл. Для прошивки вставь кабель и выбери Fn + Tab → Esc.",
        }.get(now, "Клавиатура подключена"), now not in ("absent", "wireless"))
        try:
            found = bool(update.factory())
        except update.Missing:
            found = False
        self.file.show_state("Прошивка уже установлена, файл не нужен" if ready else
                             "Заводской образ найден" if found else FACTORY_TEXT, ready or found)
        for b in self.sources:
            b.setVisible(not ready and not found)
            b.setEnabled(not busy)
        self.flash.show_state("Прошивка Rainy Studio установлена" if ready else
                              "Без неё свои цвета и анимации не работают. Не отключай кабель до конца установки.", ready)
        self.risk.setVisible(not ready and not busy)
        self.install.setVisible(not ready and not busy)
        self.install.setEnabled(found and now in ("factory", "old") and self.risk.isChecked())
        self.progress.setVisible(busy)
        self.leave.setVisible(not ready)
        self.leave.setEnabled(not busy)
        self.begin.setVisible(ready)

    def pick(self):
        self.settings.pick_factory()
        self.refresh()

    def start(self):
        self.settings.risk.setChecked(True)
        self.risk.setChecked(False)
        self.settings.prepare("v9")
        self.refresh()
