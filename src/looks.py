"""Profiles to give away: a .rainy file holds a colouring, a mix, a keyboard layout,
or any of the three. Nothing else of the PC gets into it. Only data, never commands."""
import re
from pathlib import Path

from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout

import configs
import layers
from languages import tr
from profiles import PROFILE, read_json, validate, write_profile

SUFFIX = ".rainy"
FILTER = "Rainy Studio (*.rainy)"
VERSION = 1
PARTS = ("colors", "mix", "layout")


def write(path, name, parts):
    path = Path(path)
    if path.suffix.lower() != SUFFIX or path.resolve().parent == PROFILE.parent.resolve():
        raise ValueError(tr("Выбери другую папку и файл .rainy"))
    write_profile(path, {"model": configs.MODEL, "version": VERSION, "rainy": {"name": name, **parts}})


def read(path):
    """(name, parts). Everything is checked before anything is used."""
    data = read_json(Path(path), 1024 * 1024)
    if not isinstance(data, dict) or data.get("model") != configs.MODEL or type(data.get("version")) is not int:
        raise ValueError("Это не профиль Rainy Studio")
    if data["version"] > VERSION:
        raise ValueError("Профиль создан в более новой версии программы")
    body = data.get("rainy")
    if set(data) != {"model", "version", "rainy"} or not isinstance(body, dict) or data["version"] != VERSION:
        raise ValueError("Это не профиль Rainy Studio")
    name = body.get("name")
    parts = {key: body[key] for key in PARTS if key in body}
    if not isinstance(name, str) or not parts or set(body) - set(PARTS) - {"name"}:
        raise ValueError("Это не профиль Rainy Studio")
    try:
        if "colors" in parts:
            rows, level = parts["colors"]
            if type(level) is not int or not 0 <= level <= 100:
                raise ValueError("brightness")
            parts["colors"] = (validate(rows), level)
        if "mix" in parts:
            parts["mix"] = layers.strict(parts["mix"])
        if "layout" in parts:
            configs.unpack(parts["layout"])
    except (ValueError, TypeError) as exc:
        raise ValueError("Это не профиль Rainy Studio") from exc
    return clean(name) or tr("Профиль"), parts


def clean(name):
    return " ".join("".join(c if c.isprintable() else " " for c in name).split())[:40]


def free(name, taken):
    """The name, or the first "name 2", "name 3" that nobody uses."""
    n, found = 2, name
    while found in taken:
        found, n = f"{name[:36]} {n}", n + 1
    return found


class Parts(QDialog):
    """Which parts to take."""

    def __init__(self, host, note, name, rows, action):
        super().__init__(host)
        self.setWindowTitle(tr("Профиль .rainy"))
        self.setMinimumWidth(420)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 18, 20, 18)
        box.setSpacing(10)
        self.name = QLineEdit(name)
        self.name.setMaxLength(40)
        self.name.setAccessibleName(tr("Название профиля"))
        self.name.setPlaceholderText(tr("Название профиля"))
        box.addWidget(self.name)
        label = QLabel(tr(note))
        label.setObjectName("sub")
        label.setWordWrap(True)
        box.addWidget(label)
        self.boxes = {}
        for key, text, checked, tip in rows:
            field = QCheckBox(text)
            field.setChecked(checked)
            field.setToolTip(tip)
            field.toggled.connect(self.check)
            box.addWidget(field)
            self.boxes[key] = field
        line = QHBoxLayout()
        line.addStretch()
        cancel = QPushButton(tr("Отмена"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        line.addWidget(cancel)
        self.ok = QPushButton(tr(action))
        self.ok.setObjectName("primary")
        self.ok.setDefault(True)
        self.ok.clicked.connect(self.accept)
        line.addWidget(self.ok)
        box.addLayout(line)
        self.name.textChanged.connect(self.check)
        self.check()

    def check(self):
        self.ok.setEnabled(bool(self.chosen()) and bool(clean(self.name.text())))

    def chosen(self):
        return [key for key, field in self.boxes.items() if field.isChecked()]


def effects(items):
    names = " + ".join(dict.fromkeys(tr(layers.CATALOG[i["effect"]].name) for i in items))
    return names if len(names) <= 44 else names[:43] + "…"


def warn(host, error):
    QMessageBox.warning(host, tr("Профиль .rainy"), tr(str(error)).replace("<", "&lt;"))


def busy(host):
    return host.updating or host.exiting or host.transfer.pending or host.transfer.writing


def save(host):
    if busy(host):
        return
    stack = host.effects.layers.mix.items
    dlg = Parts(host, "Что сохранить в файл?", tr("Мой профиль"), [
        ("colors", tr("Раскраска"), True, ""),
        *([("mix", tr("Микс") + ": " + effects(stack), True, "")] if stack else []),
        ("layout", tr("Раскладка клавиш"), False, tr("Программа прочитает её из клавиатуры")),
    ], "Экспорт")
    accepted = dlg.exec() == QDialog.Accepted
    name, chosen = clean(dlg.name.text()), dlg.chosen()
    dlg.deleteLater()
    if not accepted:
        return
    path, _ = QFileDialog.getSaveFileName(host, tr("Экспорт"), re.sub(r'[<>:"/\\|?*]', "_", name).strip(". ") + SUFFIX, FILTER)
    if not path:
        return
    parts = {}
    if "colors" in chosen:
        colors, level = host.current()
        parts["colors"] = [colors, level]
    if "mix" in chosen:
        parts["mix"] = stack

    def finish(layout=None):
        if layout is not None:
            parts["layout"] = host.macros.common(layout)
        try:
            write(path, name, parts)
            host.notify("Файл сохранён")
        except (ValueError, OSError) as exc:
            warn(host, exc)

    if "layout" in chosen:
        host.transfer.pending = (path, finish)
        host.native("fn")
    else:
        finish()


def load(host, path=None):
    if busy(host):
        return
    if path is None:
        path, _ = QFileDialog.getOpenFileName(host, tr("Импорт"), "", FILTER)
    if not path:
        return
    try:
        name, parts = read(path)
    except (ValueError, OSError) as exc:
        warn(host, exc)
        return
    rows = []
    if "colors" in parts:
        rows.append(("colors", tr("Раскраска"), True, ""))
    if "mix" in parts:
        rows.append(("mix", tr("Микс") + ": " + effects(parts["mix"]), True, ""))
    if "layout" in parts:
        # Written into the keyboard's memory, so it is never taken unasked.
        rows.append(("layout", tr("Раскладка клавиш"), len(parts) == 1, tr("Перед записью программа покажет изменения")))
    dlg = Parts(host, "Что взять из файла?", name, rows, "Импорт")
    accepted = dlg.exec() == QDialog.Accepted
    name, chosen = clean(dlg.name.text()), dlg.chosen()
    dlg.deleteLater()
    if accepted:
        take(host, name, {key: parts[key] for key in chosen})


def take(host, name, parts):
    panel = host.effects.layers
    if "colors" in parts:
        same = [n for n, value in host.entries.items() if tuple(value) == tuple(parts["colors"])]
        title = same[0] if same else free(name, host.entries)
        if not same:
            host.library = {title: parts["colors"], **host.library}
            host.rebuild_profiles()
        host.load_named(title)
        host.switch(host.PAINT)
    if "mix" in parts:
        if parts["mix"] not in panel.presets.values():
            if len(panel.presets) >= 32:
                QMessageBox.information(host, tr("Мои миксы"), tr("До 32 миксов, до 40 символов"))
            else:
                panel.presets[free(name, panel.presets)] = parts["mix"]
        host.open_mix(parts["mix"])
    host.persist()
    host.notify("Профиль загружен")
    if "layout" in parts:
        host.transfer.pending = (None, configs.unpack(parts["layout"]))
        host.native("fn")
