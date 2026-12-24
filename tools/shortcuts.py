"""Makes tests/shortcuts.json: which words the Python version takes as a shortcut and what it
tells Windows then. python tools/shortcuts.py tests/shortcuts.json"""
import json, sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence

KEYS = ([chr(c) for c in range(65, 91)] + list("0123456789!-;/") + [f"F{n}" for n in range(1, 25)]
        + ["Num+" + c for c in "0123456789+*"] + ["Space", "Tab", "Esc", "Del", "Left", "Media Play"])
rows = []
for bits in range(16):
    held = "".join(word for bit, word in enumerate(("Meta+", "Ctrl+", "Alt+", "Shift+")) if bits >> bit & 1)
    for key in KEYS:
        text = held + key
        seq = QKeySequence(text)
        good = seq.count() == 1 and seq.toString() == text
        code = flags = 0
        if good:
            # As in Hotkeys.save, with the narrower check of configs.shortcuts before it
            mods, code = seq[0].keyboardModifiers(), seq[0].key()
            flags = (1 if mods & Qt.AltModifier else 0) | (2 if mods & Qt.ControlModifier else 0) | (4 if mods & Qt.ShiftModifier else 0)
            if mods & Qt.KeypadModifier:
                code = 0x60 + code - 48 if 48 <= code <= 57 else 0
            elif Qt.Key_F1.value <= code <= Qt.Key_F12.value:
                code = 112 + code - Qt.Key_F1.value
            elif not (65 <= code <= 90 or 48 <= code <= 57):
                code = 0
            good = bool(code and flags & 3 and not mods & Qt.MetaModifier)
        rows.append([text, flags, code] if good else [text, None, None])
json.dump(rows, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False)
print(len(rows), sum(row[1] is not None for row in rows))
