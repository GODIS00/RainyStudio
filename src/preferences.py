"""Local settings and a wired-only updater. It installs two images, both checked by hash."""
import os
import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QUrl, Signal, QTimer, QProcess
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QFileDialog, QSpinBox, QStackedWidget, QCheckBox, QComboBox, QWidget, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QProgressBar, QVBoxLayout)
from firmware import update
import journal
import languages
import looks
from languages import flash_error, tr, LANGS, PREF
from profiles import PROFILE, write_profile
import protocol
import theme
from version import VERSION


def finish_restart(request, guard, set_startup):
    try:
        if request == "reset":
            files = [PROFILE.with_name(n) for n in ("studio.json", "editor.json", "shortcuts.json", PREF.name)]
            backup = Path(tempfile.mkdtemp(prefix="backup-", dir=PROFILE.parent))
            for path in files:
                if path.exists():
                    shutil.copy2(path, backup / path.name)
            try:
                set_startup(False)
                for path in files:
                    path.unlink(missing_ok=True)
            except OSError:
                for saved in backup.iterdir():
                    shutil.copy2(saved, PROFILE.parent / saved.name)
                raise
        else:
            write_profile(PREF, request)
    except OSError as error:
        QMessageBox.warning(None, tr("Настройки"), str(error))
    guard.unlock()
    frozen = getattr(sys, "frozen", False)
    if frozen:
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    if not QProcess.startDetached(sys.executable, [] if frozen else [str(Path(__file__).with_name("studio.py"))]):
        QMessageBox.warning(None, "Rainy Studio", tr("Перезапусти приложение"))


class Flash(QThread):
    progress = Signal(int)

    def __init__(self, dialog, target, current):
        super().__init__(dialog)
        self.target, self.current = target, current
        self.error = ""

    def run(self):
        try:
            update.update(self.target, self.progress.emit, self.current)
            journal.LOG.info("Firmware installed: %s, CRC %s", self.target, update.image(self.target)[-4:][::-1].hex())
        except Exception as exc:
            journal.LOG.exception("Firmware update failed: %s", self.target)
            self.error = str(exc) or type(exc).__name__


def glyph(code):
    """A sign of the Windows icon font as a button icon."""
    from PySide6.QtGui import QFont, QIcon, QPainter, QPixmap

    icon = QIcon()
    for mode, ink in ((QIcon.Normal, theme.color("sign")), (QIcon.Selected, "white")):
        image = QPixmap(64, 64)
        image.fill(Qt.transparent)
        with QPainter(image) as painter:
            font = QFont(theme.icon_font())
            font.setPixelSize(54)
            painter.setFont(font)
            painter.setPen(ink)
            painter.drawText(image.rect(), Qt.AlignCenter, chr(code))
        icon.addPixmap(image, mode)
    return icon


class Preferences(QWidget):
    told = Signal(str)  # what the firmware section says, for the assistant

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        from PySide6.QtWidgets import QButtonGroup, QScrollArea
        from widgets import SmoothSlider

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 5, 0, 0)
        root.setSpacing(12)
        sidebar = QFrame()
        sidebar.setObjectName("card")
        sidebar.setFixedWidth(244)
        root.addWidget(sidebar)
        nav = QVBoxLayout(sidebar)
        nav.setContentsMargins(10, 16, 10, 12)
        nav.setSpacing(5)
        title = QLabel("Настройки")
        title.setObjectName("title")
        title.setContentsMargins(10, 0, 0, 12)
        nav.addWidget(title)

        stack = self.stack = QStackedWidget()
        root.addWidget(stack, 1)
        self.sections = QButtonGroup(self)
        self.signs = {}  # the icon of each section, drawn again when the look changes

        def label(value, kind="sub"):
            item = QLabel(value)
            item.setObjectName(kind)
            item.setWordWrap(True)
            box.addWidget(item)
            return item

        def row():
            line = QHBoxLayout()
            line.setSpacing(8)
            box.addLayout(line)
            return line

        def button(line, value, callback):
            b = QPushButton(value)
            b.setAutoDefault(False)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(callback)
            line.addWidget(b)
            return b

        def separator():
            rule = QFrame()
            rule.setObjectName("prefLine")
            rule.setFixedHeight(1)
            box.addWidget(rule)

        def section(name, sign):
            nonlocal box
            index = stack.count()
            tab = button(nav, name, lambda: stack.setCurrentIndex(index))
            tab.setObjectName("prefNav")
            tab.setCheckable(True)
            tab.setFixedHeight(39)
            tab.setIcon(glyph(sign))
            self.signs[tab] = sign
            self.sections.addButton(tab, index)
            card = QFrame()
            card.setObjectName("card")
            stack.addWidget(card)
            box = QVBoxLayout(card)
            box.setContentsMargins(24, 19, 24, 20)
            box.setSpacing(12)
            line = row()
            heading = QLabel(name)
            heading.setObjectName("title")
            line.addWidget(heading)
            line.addStretch()
            separator()
            return line

        def setting(name):
            line = row()
            line.addWidget(QLabel(name), 1)
            return line

        box = None
        section("Общие", 0xe713)
        self.language = QComboBox()
        self.language.setAccessibleName("Язык")
        self.language.addItems(LANGS)
        self.language.setCurrentIndex(languages.LANG)
        self.language.currentIndexChanged.connect(self.language_change)
        self.language.setFixedWidth(285)
        setting("Язык").addWidget(self.language)
        self.startup = QComboBox()
        self.startup.setAccessibleName("Запускать вместе с Windows")
        self.startup.addItems([tr(v) for v in ("Не запускать", "Открывать главное окно", "Запускать в трее")])
        host.setup_startup(self.startup)
        self.startup.setFixedWidth(285)
        setting("Запускать вместе с Windows").addWidget(self.startup)
        from pages import segmented
        seg, buttons = segmented([(name, lambda look=look: host.set_look(look)) for look, name in theme.LOOKS.items()])
        self.looks = dict(zip(theme.LOOKS, buttons))
        setting("Тема").addWidget(seg)
        separator()
        label("Цвет акцента", "heading")
        line = row()
        self.swatches = {}
        for name, seed in theme.SEEDS.items():
            b = button(line, "", lambda checked=False, s=seed: host.set_seed(s, False))
            self.swatches[seed] = b
            b.setFixedSize(34, 34)
            b.setCheckable(True)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.setObjectName("seed")
            b.setStyleSheet(f"background:{seed};")
        line.addStretch()
        button(line, "Свой цвет…", host.custom_seed)
        self.match = QCheckBox("Как подсветка клавиатуры")
        self.match.clicked.connect(lambda on: host.set_seed(None if on else host.seed, on))
        box.addWidget(self.match)
        self.sync_accent()
        separator()
        button(setting("Журнал ошибок"), "Открыть папку",
               lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(PROFILE.parent))))
        box.addStretch()
        separator()
        line = row()
        tip = QLabel("Изменения сохраняются на этом ПК")
        tip.setObjectName("sub")
        tip.setWordWrap(True)
        line.addWidget(tip, 1)
        button(line, "Сбросить приложение", self.reset_app).setObjectName("prefReset")

        line = section("Заряд батареи", 0xe83f)
        self.readout = QLabel("—")
        self.readout.setObjectName("heading")
        line.addWidget(self.readout)
        box.setSpacing(10)

        def change(key, value):
            host.power[key] = value
            host.automation.next_check = 0
            host.automation.present()
            host.persist()

        def toggle(key, name):
            line = row()
            line.addWidget(QLabel(name),1)
            control = QCheckBox()
            control.setAccessibleName(name)
            control.setChecked(host.power[key])
            control.toggled.connect(lambda value: change(key, value))
            line.addWidget(control)
            return control

        def number(line, key, minimum=0, suffix="%"):
            field = QSpinBox()
            field.setRange(minimum,100)
            field.setSuffix(suffix)
            field.setAccessibleName(key)
            field.setButtonSymbols(QSpinBox.NoButtons)
            field.setAlignment(Qt.AlignCenter)
            field.setFixedSize(56,30)
            field.setKeyboardTracking(False)
            field.setValue(host.power[key])
            field.valueChanged.connect(lambda value: change(key, value))
            minus = button(line, "−", field.stepDown)
            line.addWidget(field)
            plus = button(line, "+", field.stepUp)
            for control in (minus, plus):
                control.setFixedSize(28,30)
                control.setAutoRepeat(True)
                control.setStyleSheet("padding:0; font-size:16px;")
            return (field, minus, plus)

        toggle("indicator","Батарея в шапке")
        toggle("tray","Заряд в подсказке трея")
        toggle("charging","Показывать зарядку")
        line = row()
        line.addWidget(QLabel("Опрос, сек."),1)
        number(line,"interval",10,"")
        separator()
        alerts = toggle("alerts","Уведомления")
        line = row()
        line.addWidget(QLabel("Пороги уведомлений"))
        line.addStretch()
        hint = QLabel("0% отключает порог")
        hint.setObjectName("sub")
        line.addWidget(hint)
        line = row()
        line.setSpacing(5)
        for i in range(1,4):
            if i > 1:
                line.addStretch()
            for control in number(line,"alert"+str(i)):
                control.setEnabled(alerts.isChecked())
                alerts.toggled.connect(control.setEnabled)
        separator()
        saver = toggle("save","Экономия заряда")
        for key, name in (("threshold","Включать при"),("limit","Яркость анимаций с ПК")):
            line = row()
            line.addWidget(QLabel(name),1)
            slider = SmoothSlider()
            slider.setRange(1,100)
            slider.setValue(host.power[key])
            slider.setFixedWidth(202)
            slider.setAccessibleName(name)
            line.addWidget(slider)
            field, minus, plus = number(line,key,1)
            for control in (field, minus, plus, slider):
                control.setEnabled(saver.isChecked())
                saver.toggled.connect(control.setEnabled)
            slider.valueChanged.connect(field.setValue)
            field.valueChanged.connect(slider.setValue)
        separator()
        rest = toggle("rest","Гасить без нажатий")
        rest.setToolTip("Только без кабеля. Любая клавиша включает подсветку.")
        line = row()
        line.addWidget(QLabel("Через, мин."),1)
        for control in number(line,"rest_after",1,""):
            control.setEnabled(rest.isChecked())
            rest.toggled.connect(control.setEnabled)
        box.addStretch()

        section("Профили приложений", 0xe71d)
        line = setting("Приложение")
        button(line, "Выбрать EXE…", lambda: self.edit_rule("")).setObjectName("tonal")
        label("Выбери EXE и профиль. Он включится вместе с приложением.")
        separator()
        self.rules_view = QScrollArea()
        self.rules_view.setWidgetResizable(True)
        self.rules_view.setFrameShape(QFrame.NoFrame)
        self.rules_view.setStyleSheet("QScrollArea {background:transparent; border:none;}")
        box.addWidget(self.rules_view, 1)

        section("Конфигурации", 0xe8b7)
        line = setting("Профиль .rainy")
        button(line, "Импорт", lambda: looks.load(host))
        button(line, "Экспорт", lambda: looks.save(host))
        label("Раскраска, микс и раскладка в одном файле. Файл .rainy можно перетащить в окно программы.")
        separator()
        for key, name in (("layout", "Основной слой и Fn"), ("shortcuts", "Горячие клавиши"), ("macros", "Макросы")):
            line = setting(name)
            button(line, "Импорт", lambda checked=False, k=key: host.transfer.start(k, True))
            button(line, "Экспорт", lambda checked=False, k=key: host.transfer.start(k, False))
            separator()
        label("Профили для сочетаний перенеси отдельно через «Раскраску».")
        separator()
        line = setting("Rainy Studio  /  JSON")
        button(line, "Экспорт всех настроек", lambda: host.transfer.start("backup", False)).setObjectName("tonal")

        box.addStretch()
        section("Прошивка", 0xe950)
        label("Rainy 75 Pro ANSI · V0111 · USB · Fn + Tab → Esc", "heading")
        label("Только по кабелю. Не отключай питание до проверки CRC. При сбое клавиатура может перестать работать. Для восстановления может понадобиться программатор.")
        separator()
        line = row()
        self.factory = QLabel()
        self.factory.setObjectName("sub")
        self.factory.setWordWrap(True)
        line.addWidget(self.factory, 1)
        self.sources = [
            button(line, "Сайт Wobkey", lambda: QDesktopServices.openUrl(QUrl(update.SITE))),
            button(line, "Выбрать файл…", self.pick_factory)]
        self.sources[1].setObjectName("tonal")
        self.show_factory()
        separator()
        self.risk = QCheckBox("Я устанавливаю прошивку на свой страх и риск")
        box.addWidget(self.risk)
        line = row()
        self.buttons = []
        for key, name in (("v10", "Rainy Studio V10"), ("stock", "Заводская V0111")):
            b = button(line, name, lambda checked=False, k=key: self.prepare(k))
            b.setEnabled(False)
            self.risk.toggled.connect(b.setEnabled)
            self.buttons.append(b)
        self.progress = QProgressBar()
        box.addWidget(self.progress)
        self.progress.hide()
        self.info = label("")
        self.info.setTextFormat(Qt.PlainText)
        self.info.hide()
        box.addStretch()
        from device import Device
        section("Устройство", 0xe765)
        box.setSpacing(9)
        self.device = Device(host)
        box.addWidget(self.device, 1)
        from updater import Updates
        section("Обновления", 0xe895)
        self.updates = Updates(host)
        box.addWidget(self.updates, 1)
        nav.addStretch()
        device = QLabel("Rainy 75 Pro   /   ANSI")
        device.setObjectName("sub")
        device.setContentsMargins(10, 0, 0, 8)
        nav.addWidget(device)
        about = QLabel("Rainy Studio " + VERSION)
        about.setObjectName("sub")
        about.setContentsMargins(10, 0, 0, 8)
        nav.addWidget(about)
        button(nav, "Закрыть", self.reject)
        self.sections.button(0).setChecked(True)
        stack.currentChanged.connect(self.section_changed)

    def say(self, text):
        self.info.setText(text)
        self.told.emit(text)

    def show_factory(self):
        """The factory image is not ours to hand out: it comes from the maker's file."""
        try:
            update.factory()
            found = True
        except update.Missing:
            found = False
        self.factory.setText(tr("Заводской образ найден" if found else
            "Скачай на сайте Wobkey файл RGB Firmware (Standard/Pro) и выбери его здесь. Запускать его не нужно."))
        for control in self.sources:
            control.setVisible(not found)

    def pick_factory(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Выбрать файл…"), "", "Wobkey (*.exe *.bin)")
        if not path:
            return
        try:
            update.adopt(path)
            self.info.hide()
            self.told.emit("")
        except (ValueError, OSError) as error:
            self.say(flash_error(error))
            self.info.show()
        self.show_factory()

    def restyle(self):
        """Icons are pictures: draw them in the colours of the new look."""
        for tab, sign in self.signs.items():
            tab.setIcon(glyph(sign))
        self.refresh_rules()
        self.sync_accent()

    def sync_accent(self):
        self.looks[self.host.look].setChecked(True)
        self.match.setChecked(self.host.seed_auto)
        for seed, control in self.swatches.items():
            control.setChecked(not self.host.seed_auto and seed == self.host.seed)

    def section_changed(self, index):
        self.sections.button(index).setChecked(True)
        if index != 4:
            self.risk.setChecked(False)
        if index == 2:
            self.refresh_rules()

    def edit_rule(self, exe):
        self.host.automation.edit(exe)
        self.refresh_rules()

    def drop_rule(self, exe):
        self.host.automation.forget(exe)
        # The pressed button belongs to the list that is rebuilt now.
        QTimer.singleShot(0, self.refresh_rules)

    def refresh_rules(self):
        from profiles import PRESETS
        body = QWidget()
        body.setAutoFillBackground(False)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 4, 6, 0)
        layout.setSpacing(6)
        for exe, profile in sorted(self.host.rules.items()):
            line = QHBoxLayout()
            name = QLabel()
            name.setTextFormat(Qt.PlainText)
            name.setText(name.fontMetrics().elidedText(exe, Qt.ElideMiddle, 270))
            line.addWidget(name, 1)
            edit = QPushButton()
            edit.setFixedWidth(236)
            text = tr(profile) if profile in PRESETS else profile
            edit.setText(edit.fontMetrics().elidedText(text, Qt.ElideRight, 200).replace("&","&&"))
            edit.clicked.connect(lambda checked=False, app=exe: self.edit_rule(app))
            line.addWidget(edit)
            drop = QPushButton()
            drop.setIcon(glyph(0xe74d))
            drop.setFixedWidth(40)
            drop.setCursor(Qt.PointingHandCursor)
            drop.setToolTip(tr("Удалить привязку"))
            drop.setAccessibleName(tr("Удалить привязку") + " · " + exe)
            drop.clicked.connect(lambda checked=False, app=exe: self.drop_rule(app))
            line.addWidget(drop)
            layout.addLayout(line)
        if not self.host.rules:
            empty = QLabel(tr("Нет привязанных приложений"))
            empty.setObjectName("sub")
            layout.addWidget(empty)
        layout.addStretch()
        self.rules_view.setWidget(body)
        body.setAutoFillBackground(False)
        self.rules_view.viewport().setAutoFillBackground(False)

    def ask(self, title, body):
        dlg = QMessageBox(QMessageBox.Warning, tr(title), body, parent=self)
        dlg.setTextFormat(Qt.PlainText)
        ok = dlg.addButton(tr(title), QMessageBox.DestructiveRole)
        cancel = dlg.addButton(tr("Отмена"), QMessageBox.RejectRole)
        dlg.setDefaultButton(cancel)
        dlg.setEscapeButton(cancel)
        dlg.exec()
        agreed = dlg.clickedButton() is ok
        dlg.deleteLater()
        return agreed

    def language_change(self):
        index = self.language.currentIndex()
        if index == languages.LANG:
            return
        try:
            write_profile(PREF, {"language": index})
        except OSError as error:
            self.language.setCurrentIndex(languages.LANG)
            self.host.notify(tr("Ошибка записи") + " · " + str(error))
            return
        self.host.change_language(index)
        self.refresh_rules()
        self.show_factory()

    def reset_app(self):
        if self.ask("Сбросить приложение", tr("Настройки, профили и сочетания будут сброшены. Копия останется в папке приложения. Прошивка и раскладка не изменятся.") + "\n" + str(PROFILE.parent)):
            self.restart("reset")

    def restart(self, value):
        if self.host.updating or self.host.transfer.pending or self.host.transfer.writing:
            return
        self.host.restart = value if value == "reset" else {"language": value}
        QTimer.singleShot(0, self.host.quit_app)

    def prepare(self, target):
        if self.host.updating or self.host.transfer.pending or self.host.transfer.writing or not self.risk.isChecked():
            return
        self.risk.setChecked(False)
        self.info.show()
        try:
            images = {target: update.image(target)[-4:]}
            with update.wired() as device:
                current = update.query(device)
            if current[::-1].hex() not in update.KNOWN:
                raise ValueError("Unknown CRC " + current[::-1].hex())
        except update.Missing as exc:
            self.say(flash_error(exc))
            return
        except (ValueError, OSError) as exc:
            journal.LOG.exception("Firmware update not started: %s", target)
            self.say(tr("Запись не начата. Проверь USB и режим Esc.") + " " + flash_error(exc))
            return
        if current == images[target]:
            self.say(tr("Уже установлено") + " · CRC " + current[::-1].hex())
            return
        name = {"v10":"Rainy Studio V10","stock":tr("Заводская V0111")}[target]
        if not self.ask("Установить", name + "\nCRC " + current[::-1].hex() + " → " +
                        images[target][::-1].hex() + "\n" + tr("Не отключай USB. Дождись проверки CRC.")):
            return
        host = self.host
        host.updating = True
        host.lock_controls(True)
        host.effects.stop()
        host.monitor.stop()
        host.live_timer.stop()
        host.tray.hide()
        with host.connection.wake:
            host.connection.paused = True
        for b in self.findChildren(QPushButton):
            b.setEnabled(False)
        self.language.setEnabled(False)
        self.startup.setEnabled(False)
        self.risk.setEnabled(False)
        self.say(tr("Не отключай USB. Дождись проверки CRC."))
        self.progress.setValue(0)
        self.progress.show()
        self.job = Flash(self, target, current)
        self.job.progress.connect(self.progress.setValue)
        self.job.finished.connect(self.complete)
        self.wait_idle()

    def wait_idle(self):
        if self.host.connection.running:
            QTimer.singleShot(100, self.wait_idle)
            return
        protocol.LINK.close()
        self.job.start()

    def complete(self):
        host = self.host
        host.connection.paused = False
        host.stored = None
        host.updating = False
        host.lock_controls(False)
        if host.tray.isSystemTrayAvailable():
            host.tray.show()
        for b in self.findChildren(QPushButton):
            b.setEnabled(b not in self.buttons)
        self.show_factory()
        self.language.setEnabled(True)
        self.startup.setEnabled(True)
        self.risk.setEnabled(True)
        if self.job.error:
            self.progress.hide()
            self.say(tr("Запись не подтверждена") + " · " + flash_error(self.job.error))
        else:
            self.progress.setValue(100)
            self.say(tr("Установлено. CRC проверена."))
        host.monitor.start()
        host.probe()

    def reject(self):
        if not self.host.updating:
            self.host.switch(self.host.previous_page)

    def hideEvent(self, event):
        self.risk.setChecked(False)
        super().hideEvent(event)
