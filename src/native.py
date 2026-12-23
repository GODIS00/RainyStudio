"""VIA v3, Rainy 75 RGB ANSI. Only write a single Fn mapping at a time."""

import time

from protocol import TAG, LinkError, transfer

EFFECTS = [
    "Выключено",
    "Волна",
    "Вихрь",
    "Потоки",
    "Перелив",
    "Дыхание",
    "Импульс",
    "Затухание",
    "Рябь",
    "Лазер",
    "Звёзды",
    "Мозаика",
    "Каскад",
    "Крылья",
    "Метеор",
    "Дождь",
    "Сканер",
    "Отклик",
    "Орбита",
]
MATRIX = bytes.fromhex(
    "000102030405060708090a0b0c0d0eff0f101112131415161718191a1b1c1dff1e1f202122232425262728292a2bffff2d2e2f303132333435363738ff392c3a3bff3c3d3e3f404142434445ff4647ff48494affffffffff4bff4c4dff4e4f50"
)
DEFAULT = {
    0: 0x7C00,
    1: 0x7F02,
    2: 0x7F03,
    3: 0x7F04,
    4: 0x7F00,
    28: 0x7820,
    29: 0x4D,
    30: 0x7F01,
    41: 0x7826,
    42: 0x7825,
    43: 0x7821,
    51: 0x7F07,
    54: 0x7F0A,
    57: 0x7823,
    70: 0x7F08,
    71: 0x7827,
    73: 0x7F05,
    66: 0x7F06,
    75: 0x7F09,
    78: 0x782A,
    79: 0x7828,
    80: 0x7829,
}
ACTIONS = {
    0x7820: "Подсветка вкл / выкл",
    0x7821: "Следующий эффект",
    0x7823: "Сменить оттенок",
    0x7825: "Насыщенность +",
    0x7826: "Насыщенность −",
    0x7827: "Яркость +",
    0x7828: "Яркость −",
    0x7829: "Ускорить",
    0x782A: "Замедлить",
    0x7F05: "Блокировка Win",
    0x7F06: "Windows / Mac",
    0x7F09: "Заряд батареи",
    0x4D: "End",
    0x4A: "Home",
    0x4B: "Page Up",
    0x4E: "Page Down",
    0x4C: "Delete",
    0x46: "Print Screen",
    0x49: "Insert",
    0x47: "Scroll Lock",
    0x48: "Pause",
    0xA8: "Без звука",
    0xA9: "Громкость +",
    0xAA: "Громкость −",
    0xAB: "Следующий трек",
    0xAC: "Предыдущий трек",
    0xAE: "Пуск / пауза",
}
# Fn layer: reset, Bluetooth / 2.4 GHz slots, connection switch, polling rate,
# special L, VIA version and the Fn key itself stay as they are, otherwise the
# keyboard could lose pairing or recovery functions. On the base layer only the
# Fn key is kept, without it the Fn layer would be unreachable.
PROTECTED = {0, 1, 2, 3, 4, 30, 51, 54, 70, 76}
# Only the Fn key itself is locked. System keys of the Fn layer can be changed
# after a warning (the app asks first); a backup can put them back.
PROTECTED_BY_LAYER = {0: {76}, 1: {76}}
SYSTEM = {0: set(), 1: PROTECTED - {76}}
LAYERS = {0: "Основной слой", 1: "Слой Fn"}
SPECIAL = {
    0x7C00: "Сброс",
    0x7F00: "Радиоканал 2,4 ГГц",
    0x7F01: "Смена подключения",
    0x7F02: "Bluetooth 1",
    0x7F03: "Bluetooth 2",
    0x7F04: "Bluetooth 3",
    0x7F07: "Задержка опроса",
    0x7F08: "Версия VIA",
    0x7F0A: "Спецфункция L",
    0x5221: "Слой Fn",
}
for i in range(12):
    ACTIONS[58 + i] = f"F{i + 1}"
for i in range(26):
    ACTIONS[4 + i] = chr(65 + i)

# Keycodes follow QMK 0.19+ numbering, as this firmware does (Fn is MO(1) =
# 0x5221, lighting is QK_UNDERGLOW_* = 0x7820..). Grouped for the picker.
def _seq(start, names):
    return [(start + i, n) for i, n in enumerate(names)]


CATALOG = {
    "Буквы": [(4 + i, chr(65 + i)) for i in range(26)],
    "Цифры и знаки": [(0x1E + i, str((i + 1) % 10)) for i in range(10)]
    + [
        (0x2D, "-"), (0x2E, "="), (0x2F, "["), (0x30, "]"), (0x31, "\\"), (0x33, ";"),
        (0x34, "'"), (0x35, "\u0060"), (0x36, ","), (0x37, "."), (0x38, "/"),
        (0x32, "ISO #"), (0x64, "ISO \\"),
    ],
    "F1–F24": [(0x3A + i, f"F{i + 1}") for i in range(12)] + [(0x68 + i, f"F{i + 13}") for i in range(12)],
    "Управление": [
        (0x29, "Esc"), (0x28, "Enter"), (0x2A, "Backspace"), (0x2B, "Tab"), (0x2C, "Space"),
        (0x39, "Caps Lock"), (0x65, "Меню"), (0x46, "Print Screen"), (0x47, "Scroll Lock"),
        (0x48, "Pause"), (0x49, "Insert"), (0x4C, "Delete"), (0x4A, "Home"), (0x4D, "End"),
        (0x4B, "Page Up"), (0x4E, "Page Down"), (0x52, "↑"), (0x51, "↓"), (0x50, "←"), (0x4F, "→"),
    ],
    "Модификаторы": [
        (0xE0, "Ctrl"), (0xE1, "Shift"), (0xE2, "Alt"), (0xE3, "Win"),
        (0xE4, "Правый Ctrl"), (0xE5, "Правый Shift"), (0xE6, "Правый Alt"), (0xE7, "Правый Win"),
    ],
    "Цифровой блок": [(0x53, "Num Lock"), (0x54, "Num /"), (0x55, "Num *"), (0x56, "Num −"),
                      (0x57, "Num +"), (0x58, "Num Enter"), (0x67, "Num ="), (0x85, "Num ,")]
    + [(0x59 + i, f"Num {i + 1}") for i in range(9)]
    + [(0x62, "Num 0"), (0x63, "Num .")],
    "Мультимедиа": [
        (0xAE, "Пуск / пауза"), (0xAD, "Стоп"), (0xAB, "Следующий трек"), (0xAC, "Предыдущий трек"),
        (0xBB, "Перемотка вперёд"), (0xBC, "Перемотка назад"), (0xA8, "Без звука"),
        (0xA9, "Громкость +"), (0xAA, "Громкость −"), (0xAF, "Медиаплеер"), (0xB0, "Извлечь"),
    ],
    "Система": [
        (0xA5, "Выключение"), (0xA6, "Сон"), (0xA7, "Пробуждение"), (0xBD, "Яркость экрана +"),
        (0xBE, "Яркость экрана −"), (0xB2, "Калькулятор"), (0xB1, "Почта"), (0xB3, "Этот компьютер"),
        (0xBF, "Панель управления"), (0xC0, "Ассистент"), (0x7A, "Отменить"), (0x79, "Повторить"),
        (0x7B, "Вырезать"), (0x7C, "Копировать"), (0x7D, "Вставить"), (0x7E, "Найти"), (0x75, "Справка"),
    ],
    "Браузер": _seq(0xB4, ["Поиск", "Домой", "Назад", "Вперёд", "Остановить", "Обновить", "Избранное"]),
    "Мышь": [(0xCD, "Курсор ↑"), (0xCE, "Курсор ↓"), (0xCF, "Курсор ←"), (0xD0, "Курсор →")]
    + [(0xD1 + i, f"Кнопка {i + 1}") for i in range(5)]
    + [(0xD9, "Колесо ↑"), (0xDA, "Колесо ↓"), (0xDB, "Колесо ←"), (0xDC, "Колесо →"),
       (0xDD, "Скорость 1"), (0xDE, "Скорость 2"), (0xDF, "Скорость 3")],
    "Языки": [(0x87 + i, f"Intl {i + 1}") for i in range(5)] + [(0x90, "Lang 1 (한/영)"), (0x91, "Lang 2 (漢字)")],
    "Слои": [
        (0x5221, "Fn (удерживать)"), (0x5261, "Fn (вкл / выкл)"), (0x5281, "Fn (одно нажатие)"),
        (0x5200, "Основной слой"), (0x0001, "Прозрачная (как ниже)"),
    ],
    "Подсветка": [
        (0x7820, "Подсветка вкл / выкл"), (0x7821, "Следующий эффект"), (0x7822, "Предыдущий эффект"),
        (0x7823, "Оттенок +"), (0x7824, "Оттенок −"), (0x7825, "Насыщенность +"), (0x7826, "Насыщенность −"),
        (0x7827, "Яркость +"), (0x7828, "Яркость −"), (0x7829, "Ускорить"), (0x782A, "Замедлить"),
    ],
    "Миксы": [(0x7E40 + i, f"Микс {i + 1}") for i in range(5)]
    + [(0x7E45, "Следующий микс"), (0x7E46, "Микс вкл / выкл")],
    "Подключение": [
        (0x7F02, "Bluetooth 1"), (0x7F03, "Bluetooth 2"), (0x7F04, "Bluetooth 3"),
        (0x7F00, "Радиоканал 2,4 ГГц"), (0x7F01, "Смена подключения"), (0x7F05, "Блокировка Win"),
        (0x7F06, "Windows / Mac"), (0x7F07, "Частота опроса"), (0x7F09, "Заряд батареи"),
    ],
    "Без действия": [(0x0000, "Отключить клавишу")],
}
NAMES = {code: name for group in CATALOG.values() for code, name in group}
MODS = [(0x01, "Ctrl"), (0x02, "Shift"), (0x04, "Alt"), (0x08, "Win")]
RIGHT = 0x10
MIXES = range(0x7E40, 0x7E47)  # firmware V9 and up understands them
MACROS = range(0x7700, 0x7780)  # codes for macros in VIA
PLAYED = range(0x7702, 0x7712)  # the ones this keyboard plays, see macros.py
MACRO_SIZE = 512
SHORT = {
    **{0x7E40 + i: f"Mix {i + 1}" for i in range(5)}, 0x7E45: "Mix →", 0x7E46: "Mix",
    0x7820: "On/off", 0x7821: "Эффект", 0x7822: "Эфф −", 0x7823: "Hue +", 0x7824: "Hue −",
    0x7825: "Sat +", 0x7826: "Sat −", 0x7827: "Свет +", 0x7828: "Свет −", 0x7829: "Темп +",
    0x782A: "Темп −", 0x7F05: "Замок", 0x7F06: "ОС", 0x7F09: "Заряд", 0x7F00: "2.4G",
    0x7F01: "Связь", 0x7F02: "BT 1", 0x7F03: "BT 2", 0x7F04: "BT 3", 0x7C00: "Сброс",
    0x7F07: "Опрос", 0x7F08: "VIA", 0x7F0A: "Спец L", 0x5221: "Fn", 0x5261: "Fn ⇄", 0x5281: "Fn ¹",
    0x5200: "Слой 0", 0x0000: "—", 0x0001: "▽", 0xA8: "Mute", 0xA9: "Vol +", 0xAA: "Vol −",
    0xAB: "Next", 0xAC: "Prev", 0xAD: "Stop", 0xAE: "Play", 0x4C: "Del", 0x4B: "PgUp",
    0x4E: "PgDn", 0x46: "PrtSc", 0x47: "ScrLk", 0x2A: "Bksp", 0x39: "Caps", 0x65: "Menu",
    0x49: "Ins", 0x53: "NumLk", 0xE0: "Ctrl", 0xE1: "Shift", 0xE2: "Alt", 0xE3: "Win",
    0xE4: "RCtrl", 0xE5: "RShift", 0xE6: "RAlt", 0xE7: "RWin", 0xB2: "Calc", 0xA6: "Sleep",
}


def combo(code):
    """(mods, basic) for a modifier combination such as Ctrl+C, else None."""
    if 0x0100 <= code <= 0x1FFF and (code >> 8) & 0x0F:
        return code >> 8, code & 0xFF
    return None


def combo_name(code):
    from languages import tr
    mods, basic = combo(code)
    side = tr("Правый") + " " if mods & RIGHT else ""
    parts = [side + n for bit, n in MODS if mods & bit]
    return "+".join(parts + [tr(NAMES.get(basic, f"0x{basic:02X}"))])


def name(code):
    from languages import tr
    if combo(code):
        return combo_name(code)
    if code in PLAYED:
        return f"{tr('Макрос')} {code - PLAYED[0] + 1}"
    return SPECIAL.get(code) or NAMES.get(code) or ACTIONS.get(code) or f"0x{code:04X}"


def short(code):
    from languages import tr
    if combo(code):
        mods, basic = combo(code)
        marks = "".join(m for bit, m in ((1, "^"), (2, "⇧"), (4, "⌥"), (8, "⊞")) if mods & bit)
        return marks + tr(SHORT.get(basic) or NAMES.get(basic, "?"))[:4]
    if code in PLAYED:
        return f"M{code - PLAYED[0] + 1}"
    label = SHORT.get(code) or NAMES.get(code) or SPECIAL.get(code) or f"{code:04X}"
    return tr(label)[:6]


def known(value):
    if value in NAMES or value in ACTIONS or value in MACROS:
        return True
    parts = combo(value)
    return bool(parts) and parts[1] in NAMES and parts[1] <= 0xE7


def allowed(layer, idx, value, default):
    """A write is accepted for known codes or the key's own default."""
    return (
        layer in LAYERS
        and idx in range(81)
        and idx not in PROTECTED_BY_LAYER[layer]
        and (known(value) or value == default)
    )


def command(dev, cmd, check, attempts=2):
    data = bytes(cmd).ljust(32, b"\0")
    for _ in range(attempts):
        if dev.write(b"\0" + data) != 33:
            raise LinkError("Ошибка передачи VIA")
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            reply = bytes(dev.read(32, max(1, int(1000 * (deadline - time.monotonic())))))
            if not reply:
                break
            # Skip late Rainy Studio replies: they reuse the brightness query header.
            if len(reply) == 32 and reply[:check] == data[:check] and reply[5:9] != TAG:
                return reply
    raise LinkError("Нет подтверждения VIA. Обнови данные клавиатуры.")


def settings(dev):
    values = tuple(command(dev, [8, 3, i], 3)[3] for i in (2, 1, 3))
    if values[0] >= len(EFFECTS) or values[1] > 9 or values[2] > 4:
        raise LinkError("Недопустимый параметр эффекта")
    return values


def save(dev):
    """VIA custom_save for lighting: keeps effect, brightness, speed and colour
    in the keyboard's flash across power cycles."""
    command(dev, [9, 3], 2)


def color(dev):
    """Hue and saturation of the stock effects (VIA lighting value 4), 0..255."""
    reply = command(dev, [8, 3, 4], 3)
    return reply[3], reply[4]


def mapping(dev, layer):
    raw = b"".join(command(dev, [18, layer, i, 24], 4)[4:28] for i in range(0, 192, 24))
    return tuple(
        int.from_bytes(raw[pos : pos + 2], "big")
        for pos in (MATRIX.index(idx) * 2 for idx in range(81))
    )


def write_key(dev, layer, idx, value):
    row, col = divmod(MATRIX.index(idx), 16)
    command(dev, [5, layer, row, col, value >> 8, value & 255], 4)


def read_macros(dev):
    """The memory for macros, all 512 bytes of it."""
    size = int.from_bytes(command(dev, [13], 1)[1:3], "big")
    if size != MACRO_SIZE:
        raise LinkError("Клавиатура не сообщила о памяти для макросов")
    raw = b""
    while len(raw) < size:
        part = min(28, size - len(raw))
        raw += command(dev, [14, *len(raw).to_bytes(2, "big"), part], 4)[4 : 4 + part]
    return raw


def write_macros(dev, image):
    """Writes the way VIA does: a mark in the last byte, the blocks, and a zero in the last
    byte, which makes the keyboard put everything into its flash at once."""
    if len(image) != MACRO_SIZE or image[-1]:
        raise ValueError("Invalid macro")
    last = [15, *(MACRO_SIZE - 1).to_bytes(2, "big"), 1]
    command(dev, [*last, 0xFF], 4)
    for at in range(0, MACRO_SIZE - 1, 28):
        part = image[at : min(at + 28, MACRO_SIZE - 1)]
        command(dev, [15, *at.to_bytes(2, "big"), len(part), *part], 4)
    command(dev, [*last, 0], 4)
    if read_macros(dev) != image:
        raise LinkError("Макросы не записались. Нажми «Записать» ещё раз.")


def mix_keys(dev):
    """Fn + 1..5 choose a mix. They typed their digit before; a key that got
    another job meanwhile keeps it. Returns the layout and the keys left out."""
    before, busy = mapping(dev, 1), []
    for n in range(5):
        idx, code = 16 + n, 0x7E40 + n
        if before[idx] in (0x1E + n, 0x0001, 0x0000):
            write_key(dev, 1, idx, code)
        elif before[idx] != code:
            busy.append(n + 1)
    after = mapping(dev, 1)
    if any(after[i] != (0x7E40 + i - 16 if 16 <= i < 21 and i - 15 not in busy else before[i]) for i in range(81)):
        raise LinkError("Запись не подтвердилась. Обнови раскладку и проверь.")
    return (after, mapping(dev, 0)), busy


def validate_layout(layers):
    """The shape only. A keyboard may hold codes nobody here knows, set in VIA."""
    if not isinstance(layers, dict) or set(layers) != {0, 1}:
        raise ValueError("Invalid layout")
    for layer, codes in layers.items():
        if not isinstance(codes, (tuple, list)) or len(codes) != 81:
            raise ValueError("Invalid layout")
        for idx, code in enumerate(codes):
            if type(code) is not int or not 0 <= code <= 65535:
                raise ValueError("Invalid keycode")


def check_new(layer, idx, code, own=None):
    """A key gets an unknown code only when it had it at first (own: that layout)."""
    if not known(code) and not (layer == 1 and DEFAULT.get(idx) == code) and not (own and own[layer][idx] == code):
        raise ValueError(f"Invalid keycode 0x{code:04X}")


def execute(dev, action, payload, active):
    if action == "settings":
        return settings(dev) + color(dev)
    if action == "color":
        hue, sat = payload
        if hue not in range(256) or sat not in range(256):
            raise ValueError("Недопустимый цвет")
        command(dev, [7, 3, 4, hue, sat], 3)
        if color(dev) != (hue, sat):
            raise LinkError("Цвет не подтвердился. Повтори.")
        save(dev)
        return settings(dev) + (hue, sat)
    if action == "effects":
        mode, level, speed = payload
        if mode not in range(19) or level not in range(10) or speed not in range(5):
            raise ValueError("Недопустимый параметр эффекта")
        old = settings(dev)
        for key, prev, value in zip((2, 1, 3), old, payload):
            if prev != value:
                command(dev, [7, 3, key, value], 3)
        result = settings(dev)
        if result != payload:
            raise LinkError("Параметры изменились частично. Обнови данные.")
        save(dev)
        if active:
            transfer(dev, None)
        return result + color(dev)
    if action == "level":
        if payload not in range(1, 10):
            raise ValueError("Недопустимая яркость")
        command(dev, [7, 3, 1, payload], 3)
        save(dev)
        return settings(dev)
    if action == "fn":
        return mapping(dev, 1), mapping(dev, 0)
    if action == "assign":
        layer, idx, old, value, default = payload
        if not allowed(layer, idx, value, default):
            raise ValueError("Эта клавиша защищена от переназначения")
        before = mapping(dev, layer)
        if before[idx] != old:
            raise LinkError("Назначение изменилось. Сначала обнови раскладку.")
        if value != old:
            write_key(dev, layer, idx, value)
            after = mapping(dev, layer)
            if after != before[:idx] + (value,) + before[idx + 1 :]:
                raise LinkError("Запись не подтвердилась. Обнови раскладку и проверь.")
        return mapping(dev, 1), mapping(dev, 0)
    if action == "restore_keys":
        validate_layout(payload["layers"])
        before = (mapping(dev, 1), mapping(dev, 0))
        if before != payload.get("expected"):
            raise LinkError("Назначение изменилось. Сначала обнови раскладку.")
        for layer in (0, 1):
            if any(payload["layers"][layer][i] != before[1-layer][i] for i in PROTECTED_BY_LAYER[layer]):
                raise ValueError("Эта клавиша защищена от переназначения")
            for idx, want in enumerate(payload["layers"][layer]):
                if want != before[1-layer][idx]:
                    check_new(layer, idx, want, payload.get("own"))
        for layer, codes in payload["layers"].items():
            current = mapping(dev, layer)
            for idx, (now, want) in enumerate(zip(current, codes)):
                if now != want and idx not in PROTECTED_BY_LAYER[layer]:
                    write_key(dev, layer, idx, want)
            if any(
                a != b
                for i, (a, b) in enumerate(zip(mapping(dev, layer), codes))
                if i not in PROTECTED_BY_LAYER[layer]
            ):
                raise LinkError("Раскладка восстановлена не полностью. Повтори.")
        return mapping(dev, 1), mapping(dev, 0)
    if action == "macros":
        return read_macros(dev), mapping(dev, 1), mapping(dev, 0)
    if action == "macros_write":
        for layer, idx, _, new in payload["keys"]:
            if layer not in LAYERS or idx not in range(81) or idx in PROTECTED_BY_LAYER[layer] or new not in range(65536):
                raise ValueError("Эта клавиша защищена от переназначения")
        if read_macros(dev) != payload["expected"]:
            raise LinkError("Макросы в клавиатуре изменились. Обнови и повтори.")
        layout = {layer: list(mapping(dev, layer)) for layer in LAYERS}
        if any(layout[layer][idx] != old for layer, idx, old, _ in payload["keys"]):
            raise LinkError("Назначение изменилось. Сначала обнови раскладку.")
        # The macros first: a key must never start one that is not there yet.
        if payload["image"] != payload["expected"]:
            write_macros(dev, payload["image"])
        for layer, idx, _, new in payload["keys"]:
            write_key(dev, layer, idx, new)
            layout[layer][idx] = new
        if any(mapping(dev, layer) != tuple(layout[layer]) for layer in LAYERS):
            raise LinkError("Запись не подтвердилась. Обнови раскладку и проверь.")
        return payload["image"], tuple(layout[1]), tuple(layout[0])
    raise ValueError("Неизвестная операция")
