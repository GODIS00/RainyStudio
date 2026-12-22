"""Versioned JSON for Rainy 75 Pro. Only data, never Python objects or commands."""
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QFileDialog, QMessageBox

import native
from languages import tr
from profiles import KEYS, PROFILE, read_json, write_profile

MODEL = "Rainy75-Pro-ANSI-V0111"


def pack(snapshot):
    fn, base, knobs = snapshot
    native.validate_layout({0: base, 1: fn}, knobs)
    return {"base": list(base), "fn": list(fn), "knobs": [list(knobs[i]) for i in range(2)]}


def unpack(data):
    if (not isinstance(data, dict) or set(data) != {"base", "fn", "knobs"}
            or not isinstance(data["knobs"], list) or len(data["knobs"]) != 2):
        raise ValueError("Invalid layout")
    layers = {0: data["base"], 1: data["fn"]}
    knobs = dict(enumerate(data["knobs"]))
    native.validate_layout(layers, knobs)
    return {"layers": layers, "knobs": knobs}


def read_config(path, kind):
    obj = read_json(path, 8 * 1024 * 1024)
    if isinstance(obj, dict) and "backup" in obj and kind in ("layout","shortcuts"):
        if (set(obj) != {"model","version","backup"} or not isinstance(obj["backup"], dict)
                or kind not in obj["backup"]):
            raise ValueError("Invalid layout")
        obj[kind] = obj.pop("backup")[kind]
    if (not isinstance(obj, dict) or set(obj) != {"model", "version", kind}
            or obj["model"] != MODEL or type(obj["version"]) is not int or obj["version"] != 1):
        raise ValueError("Invalid layout")
    return obj[kind]


def write_config(path, kind, value):
    path = Path(path)
    if path.suffix.lower() != ".json" or path.resolve().parent == PROFILE.parent.resolve():
        raise ValueError(tr("Выбери другую папку и файл JSON"))
    write_profile(path, {"model": MODEL, "version": 1, kind: value})


def changes(current, target):
    lines = []
    for layer in (0, 1):
        for kind, labels, old in (("layers", [k[0] for k in KEYS], current[1-layer]),
                                  ("knobs", native.KNOB, current[2][layer])):
            for i, code in enumerate(target[kind][layer]):
                if code == old[i]:
                    continue
                if kind == "layers" and i in native.PROTECTED_BY_LAYER[layer]:
                    raise ValueError(tr("Эта клавиша защищена от переназначения"))
                mark = "⚠ " if kind == "layers" and i in native.SYSTEM[layer] else ""
                lines.append(f"{mark}{tr(native.LAYERS[layer])} · {tr(labels[i])}    "
                             f"{tr(native.name(old[i]))} → {tr(native.name(code))}  [0x{code:04X}]")
    return lines


def shortcuts(rows, keys):
    if not isinstance(rows, list) or len(rows) != len(keys.rows):
        raise ValueError("Invalid shortcuts")
    result, seen = [], set()
    for pair, (_, combo) in zip(rows, keys.rows):
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
            raise ValueError("Invalid shortcuts")
        sequence, action = pair
        if len(sequence) > 60 or len(action) > 100 or not keys.valid_action(action):
            raise ValueError(tr("Недоступное действие или профиль"))
        seq = QKeySequence(sequence)
        if sequence:
            if seq.count() != 1 or seq.toString() != sequence or sequence in seen:
                raise ValueError("Invalid shortcuts")
            key = seq[0]
            mods = key.keyboardModifiers()
            code = key.key()
            digit = 48 <= code <= 57
            if (not mods & (Qt.ControlModifier | Qt.AltModifier) or mods & Qt.MetaModifier
                    or (mods & Qt.KeypadModifier and not digit)
                    or not (digit or 65 <= code <= 90 or Qt.Key_F1.value <= code <= Qt.Key_F12.value)):
                raise ValueError("Invalid shortcuts")
            seen.add(sequence)
        index = combo.findData(action)
        if index < 0:
            raise ValueError(tr("Недоступное действие или профиль"))
        result.append((seq, index))
    return result


class Transfer:
    def __init__(self, host):
        self.host = host
        self.pending = None
        self.writing = False

    def warn(self, error):
        QMessageBox.warning(self.host, tr("Конфигурации"), tr(str(error)).replace("<", "&lt;"))

    def start(self, kind, importing):
        if self.pending or self.writing or self.host.updating:
            return
        title = tr("Импорт" if importing else "Экспорт")
        picker = QFileDialog.getOpenFileName if importing else QFileDialog.getSaveFileName
        path, _ = picker(self.host, title, "" if importing else "Rainy-" + kind + ".json", "JSON (*.json)")
        if not path:
            return
        try:
            data = read_config(Path(path), kind) if importing else None
            if kind == "shortcuts":
                keys = self.host.hotkeys
                keys.refresh()
                if importing:
                    preview = shortcuts(data, keys)
                    for (edit, combo), (seq, index) in zip(keys.rows, preview):
                        edit.setKeySequence(seq)
                        combo.setCurrentIndex(index)
                    self.host.switch(3)
                    keys.msg.setText(tr("Проверь сочетания и нажми «Сохранить сочетания»"))
                else:
                    rows = [[e.keySequence().toString(), c.currentData()] for e, c in keys.rows]
                    shortcuts(rows, keys)
                    write_config(path, kind, rows)
                    self.host.notify(tr("Файл сохранён"))
                return
            target = unpack(data) if importing else ("backup" if kind == "backup" else None)
            self.pending = (path, target)
            self.host.native("fn")
        except (ValueError, OSError) as exc:
            self.warn(exc)

    def backup(self, path, layout):
        import languages
        h = self.host
        data = {
            "settings": h.state_data(), "colors": h.board.colors,
            "language": languages.LANGS[languages.LANG],
            "startup": h.settings_page.startup.currentIndex(),
            "shortcuts": [[e.keySequence().toString(), c.currentData()] for e, c in h.hotkeys.rows],
            "layout": layout, "original_layout": h.fn.backup,
        }
        write_config(path, "backup", data)
        h.notify(tr("Файл сохранён") if layout else tr("Сохранено без раскладки"))

    def offline(self):
        path, target = self.pending
        self.pending = None
        if callable(target):
            self.warn("Не удалось прочитать раскладку. Подключи клавиатуру и повтори.")
            return True
        if target == "backup":
            try:
                self.backup(path, None)
            except (ValueError, OSError) as exc:
                self.warn(exc)
            return True
        return False

    def ready(self, snapshot):
        path, target = self.pending
        self.pending = None
        try:
            original = pack(snapshot)
            if callable(target):  # a .rainy file waits for the layout
                target(original)
                return
            if target == "backup":
                self.backup(path, original)
                return
            if target is None:
                write_config(path, "layout", original)
                self.host.notify(tr("Файл сохранён"))
                return
            lines = changes(snapshot, target)
            if not lines:
                self.host.notify(tr("Нет изменений"))
                return
            dlg = QMessageBox(self.host)
            dlg.setTextFormat(Qt.PlainText)
            dlg.setWindowTitle(tr("Импорт"))
            dlg.setText(tr("Изменения клавиш") + f" ({len(lines)})\n" +
                        tr("Проверь назначения. Системные клавиши отмечены ⚠. Не отключай клавиатуру.") +
                        "\n\n" + "\n".join(lines[:5]))
            dlg.setDetailedText("\n".join(lines))
            ok = dlg.addButton(tr("Записать в клавиатуру"), QMessageBox.DestructiveRole)
            cancel = dlg.addButton(tr("Отмена"), QMessageBox.RejectRole)
            dlg.setDefaultButton(cancel)
            dlg.setEscapeButton(cancel)
            dlg.exec()
            if dlg.clickedButton() is not ok or self.host.updating:
                return
            backup = PROFILE.parent / "backups" / datetime.now().strftime("layout-%Y%m%d-%H%M%S-%f.json")
            write_config(backup, "layout", original)
            target["expected"] = snapshot
            self.writing = True
            self.host.native("restore_keys", target)
        except (OSError, ValueError) as exc:
            self.warn(exc)

