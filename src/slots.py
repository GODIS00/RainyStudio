"""The mixes stored in the keyboard (firmware V9): five slots, their keys, and the way
back into the constructor."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout

import mix
import protocol
from languages import tr


class Slots(QDialog):
    def __init__(self, panel):
        host = panel.owner.host
        super().__init__(host)
        self.panel, self.host = panel, host
        self.states = None
        self.setWindowTitle(tr("Миксы в клавиатуре"))
        self.setMinimumWidth(560)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(10)
        self.note = QLabel(tr("Читаю миксы…"))
        self.note.setObjectName("sub")
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.rows = []
        for n in range(protocol.SLOTS):
            card = QFrame()
            card.setObjectName("card")
            line = QHBoxLayout(card)
            line.setContentsMargins(14, 8, 10, 8)
            number = QLabel(str(n + 1))
            number.setObjectName("heading")
            line.addWidget(number)
            name = QLabel("")
            name.setTextFormat(Qt.PlainText)
            line.addWidget(name, 1)
            row = {"name": name, "play": self.button(line, "Играть", lambda n=n: self.play(n)),
                   "open": self.button(line, "Открыть", lambda n=n: self.open(n), "Открыть в конструкторе"),
                   "store": self.button(line, "Записать", lambda n=n: self.store(n), "Записать текущий микс сюда")}
            self.rows.append(row)
            box.addWidget(card)
        line = QHBoxLayout()
        box.addLayout(line)
        self.keys = self.button(line, "Назначить Fn + 1…5", self.assign)
        self.keys.setObjectName("tonal")
        line.addStretch()
        self.button(line, "Закрыть", self.accept)
        self.show_states()

    def button(self, line, text, slot, tip=""):
        b = QPushButton(tr(text))
        b.setToolTip(tr(tip))
        b.setAutoDefault(False)
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: slot())
        line.addWidget(b)
        return b

    def show_states(self):
        ready = self.states is not None
        self.keys.setEnabled(ready)
        for n, row in enumerate(self.rows):
            state = self.states[n] if ready else {}
            blob = state.get("blob")
            text = mix.title(blob) if state.get("filled") else tr("Пусто") if ready else ""
            row["name"].setText(row["name"].fontMetrics().elidedText(text, Qt.ElideRight, 180))
            row["name"].setToolTip(text)
            row["play"].setText(tr("Остановить" if state.get("chosen") else "Играть"))
            row["play"].setEnabled(bool(blob) or bool(state.get("chosen")))
            row["open"].setEnabled(bool(blob))
            row["store"].setEnabled(ready)

    def work(self, text):
        self.note.setText(tr(text))
        self.states = None
        self.show_states()

    def read(self):
        self.host.connection.submit("slots")

    def store(self, n):
        blob = self.panel.packed()
        if blob is None:
            return
        if self.states[n]["filled"] and QMessageBox.question(
                self, tr("Миксы в клавиатуре"), tr("Заменить микс в этом слоте?"),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        self.work("Записываю микс в клавиатуру…")
        self.host.keep_mix(blob, n)

    def play(self, n):
        chosen = self.states[n]["chosen"]
        self.work("Читаю миксы…")
        self.host.choose_mix(protocol.NOBODY if chosen else n)

    def open(self, n):
        blob = self.states[n]["blob"]
        items = mix.unpack(blob)
        if items:
            if blob[2] & 2 and any(item["effect"] == "breath" for item in items):
                self.host.edit(["#" + blob[i:i+3].hex() for i in range(292, 535, 3)])
                self.host.live_timer.stop()
            self.panel.show_items(items)
            self.accept()

    def assign(self):
        self.work("Обмен с клавиатурой…")
        self.host.native("mix_keys")

    HINT = "Клавиша микса включает его, а повторное нажатие возвращает штатный эффект."

    def received(self, action, result, error):
        """Everything the keyboard answered while this window is open."""
        if action not in ("slots", "choose", "keep_mix", "mix_keys"):
            return
        if result is None or result[1] is None:
            if action != "slots" and self.host.online:
                self.read()
            self.note.setText(tr(error or "Нет связи. Подключи клавиатуру."))
            return
        if action == "slots":
            self.states = result[2]
            if self.note.text() in (tr("Читаю миксы…"), tr("Записываю микс в клавиатуру…")):
                self.note.setText(tr(self.HINT))
            self.show_states()
            return
        self.note.setText(tr(error or self.HINT))
        if action == "mix_keys":
            busy = result[2][1]
            self.note.setText(tr("Эти клавиши заняты, их назначение не изменено") + ": Fn + " + ", ".join(map(str, busy))
                              if busy else tr("Готово: Fn + 1…5 переключают миксы, даже без программы."))
        self.read()
