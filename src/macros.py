"""Macros: their steps, the bytes the keyboard keeps, and the copy on this PC.

The factory firmware plays 16 macros out of 512 bytes, one after another, each
ended by a zero. The program plays up to 12 more, started by F13 to F24."""

import json
import re

import native
from profiles import read_json, write_profile

BOARD, PC = "board", "pc"
SLOTS = 16
SIZE = 512
ROOM = SIZE - SLOTS          # every macro is ended by a zero, an empty one too
FIRST = native.PLAYED[0]     # the keycode of macro 1 in the keyboard
TRIGGERS = range(0x68, 0x74)  # F13 to F24 start the macros of the program
REPEATS = ("once", "times", "hold", "toggle")
PAUSE = 60000
BAD = "Такой шаг для макроса не подходит"
LIMIT = 200                  # macros on this PC
FILE = 4 * 1024 * 1024       # bytes their file may have
STEPS, LETTERS, NAME = 500, 2000, 48
BUTTONS = ("left", "right", "middle", "back", "forward")
ACTS = ("click", "down", "up")
SHIFT = 0xE1
MODS = range(0xE0, 0xE8)
MEDIA = range(0xA8, 0xAF)
KEYS = {code for code in native.NAMES if 4 <= code < 0x74 or code in MODS or code in MEDIA}
TAP, DOWN, UP, WAIT = b"\1\1", b"\1\2", b"\1\3", b"\1\4"

# Signs by their place on a US keyboard: (key, with Shift).
SIGNS = {"\n": (0x28, 0), "\t": (0x2B, 0)}
for plain, shifted, code in (("1234567890", "!@#$%^&*()", 0x1E), ("-=[]\\", "_+{}|", 0x2D), (";'`,./", ':"~<>?', 0x33)):
    for n in range(len(plain)):
        SIGNS.setdefault(plain[n], (code + n, 0))
        SIGNS[shifted[n]] = (code + n, 1)
RAW = re.compile("[A-Za-z0-9 ]")  # the player types only these when they come as plain bytes


# -- steps ---------------------------------------------------------------------
def clean(step):
    """The step again, or ValueError. Steps come from a file or from another program."""
    if not isinstance(step, dict):
        raise ValueError(BAD)
    kind = step.get("do")

    def whole(name, low, high):
        value = step.get(name)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(BAD)
        return value

    if kind in ("key", "down", "up"):
        if whole("code", 4, 0xE7) not in KEYS:
            raise ValueError(BAD)
        mods = {"mods": whole("mods", 0, 15)} if kind == "key" else {}
        return {"do": kind, "code": step["code"], **mods}
    if kind == "pause":
        return {"do": kind, "ms": whole("ms", 1, PAUSE)}
    if kind == "wheel":
        if not whole("by", -100, 100):
            raise ValueError(BAD)
        return {"do": kind, "by": step["by"]}
    if kind == "mouse":
        if step.get("button") not in BUTTONS or step.get("act") not in ACTS:
            raise ValueError(BAD)
        return {"do": kind, "button": step["button"], "act": step["act"]}
    value = step.get({"text": "text", "run": "target"}.get(kind))
    if not isinstance(value, str) or not value:
        raise ValueError(BAD)
    if kind == "text":
        if len(value) > LETTERS or any(c < " " and c not in "\n\t" or "\ud800" <= c <= "\udfff" for c in value):
            raise ValueError(BAD)
        return {"do": kind, "text": value}
    # A program by its full path, or a page. Nothing else gets started.
    if len(value) > 1000 or not re.fullmatch(r"https?://\S+|[A-Za-z]:\\[^\x00-\x1f]+", value):
        raise ValueError(BAD)
    return {"do": kind, "target": value}


def encode(steps):
    """Bytes for the player in the keyboard. Whatever is still down at the end is let go."""
    out, held = bytearray(), []

    def press(code):
        out.extend(DOWN + bytes([code]))
        held.append(code)

    def release(code):
        out.extend(UP + bytes([code]))
        if code in held:
            held.remove(code)

    for step in steps:
        kind = step["do"]
        if kind == "key":
            mods = [code for bit, code in enumerate(MODS) if step["mods"] >> bit & 1 and code not in held]
            for code in mods:
                press(code)
            out += TAP + bytes([step["code"]])
            for code in reversed(mods):
                release(code)
        elif kind == "down":
            press(step["code"])
        elif kind == "up":
            release(step["code"])
        elif kind == "pause":
            out += WAIT + b"%d|" % step["ms"]
        elif kind == "text":
            shifted = False
            for sign in [*step["text"], None]:
                code, shift = (None, 0) if sign is None or RAW.match(sign) else SIGNS[sign]
                if shift != shifted:
                    out += (DOWN if shift else UP) + bytes([SHIFT])
                    shifted = shift
                if sign is not None:
                    out += TAP + bytes([code]) if code else sign.encode()
        else:
            raise ValueError(BAD)
    for code in reversed(held.copy()):
        release(code)
    return bytes(out)


def decode(data):
    """The steps in a macro of the keyboard. ValueError: this one was not made by VIA."""
    steps, at = [], 0
    while at < len(data):
        if data[at] != 1:
            sign = chr(data[at])
            if sign not in "\n\t" and not " " <= sign <= "~":
                raise ValueError(BAD)
            if steps and steps[-1]["do"] == "text":
                steps[-1]["text"] += sign
            else:
                steps.append({"do": "text", "text": sign})
            at += 1
            continue
        kind = data[at + 1:at + 2]
        if kind == WAIT[1:]:
            end = data.find(b"|", at)
            digits = data[at + 2:end]
            if end < 0 or not digits.isdigit() or len(digits) > 5:
                raise ValueError(BAD)
            if int(digits):
                steps.append({"do": "pause", "ms": min(int(digits), PAUSE)})
            at = end + 1
            continue
        name = {TAP[1:]: "key", DOWN[1:]: "down", UP[1:]: "up"}.get(kind)
        if name is None or at + 2 >= len(data):
            raise ValueError(BAD)
        step = {"do": name, "code": data[at + 2]}
        steps.append(clean({**step, "mods": 0} if name == "key" else step))
        at += 3
    return combine(steps)


def combine(steps):
    """Ctrl down, C, Ctrl up is one step: Ctrl+C. With two keys in between it stays as
    it is: Alt+Tab twice is not the same as Tab twice while Alt is held."""
    out = []
    for step in steps:
        out.append(step)
        size = 1
        while step["do"] == "up" and len(out) >= 2 * size + 1 and size <= 4:
            start = len(out) - 2 * size - 1
            downs, tap, ups = out[start:start + size], out[start + size], out[start + size + 1:]
            bits = [s["code"] - MODS[0] for s in downs if s["do"] == "down" and s["code"] in MODS[:4]]
            if (len(bits) == size and bits == sorted(set(bits)) and tap["do"] == "key" and not tap["mods"]
                    and tap["code"] not in MODS and [s["do"] for s in ups] == ["up"] * size
                    and [s["code"] for s in reversed(ups)] == [s["code"] for s in downs]
                    and not (start and out[start - 1]["do"] == "down" and out[start - 1]["code"] in MODS)):
                out[start:] = [{**tap, "mods": sum(1 << bit for bit in bits)}]
                break
            size += 1
    return out


def length(steps):
    """About how long the keyboard plays it over the cable, in ms."""
    cost = {"key": 16, "down": 8, "up": 8}
    return sum(step["ms"] if step["do"] == "pause" else 16 * len(step["text"]) if step["do"] == "text"
               else cost.get(step["do"], 0) + 16 * step.get("mods", 0).bit_count() for step in steps)


def held(steps):
    """Keys that are down during a pause: long enough to be cut off by another macro."""
    down, found = [], set()
    for step in steps:
        if step["do"] == "down":
            down.append(step["code"])
        elif step["do"] == "up" and step["code"] in down:
            down.remove(step["code"])
        elif step["do"] == "pause":
            found.update(down)
    return found


def obstacle(macro, place):
    """Why the macro cannot live there, or None."""
    if place == PC:
        if any(step.get("code") in TRIGGERS for step in macro["steps"]):
            return "Клавиши F13–F24 запускают макросы программы, поэтому нажимать их она не может"
        return None
    if macro["repeat"] != "once":
        return "Повторять макрос умеет только программа"
    for step in macro["steps"]:
        if step["do"] in ("mouse", "wheel", "run"):
            return "Мышь, программы и сайты доступны только через программу"
        if step["do"] == "text" and not all(RAW.match(c) or c in SIGNS for c in step["text"]):
            return "Клавиатура печатает только латинские буквы, цифры и знаки"
        if step.get("code") in MEDIA:
            return "Мультимедийные клавиши доступны только через программу"
    return None


def split(raw):
    """What the keyboard keeps, macro by macro. Without a zero in the last byte that is
    nothing: it never had a macro, or a write broke off half way."""
    parts = raw.split(b"\0")[:SLOTS] if raw and not raw[-1] else []
    return parts + [b""] * (SLOTS - len(parts))


def join(parts):
    return (b"\0".join(parts) + b"\0").ljust(SIZE, b"\0")


def place_of(code):
    return BOARD if code in range(FIRST, FIRST + SLOTS) else PC if code in TRIGGERS else None


# -- the copy on this PC -------------------------------------------------------
def whole(item):
    """A macro from a file, without its number and code. Anything odd: ValueError."""
    try:
        if (type(item["count"]) is not int or not 2 <= item["count"] <= 999
                or type(item["gap"]) is not int or not 10 <= item["gap"] <= PAUSE
                or item["place"] not in (BOARD, PC) or item["repeat"] not in REPEATS
                or not isinstance(item["name"], str) or not 0 < len(item["name"]) <= NAME
                or any("\ud800" <= c <= "\udfff" for c in item["name"]) or not isinstance(item["steps"], list) or len(item["steps"]) > STEPS):
            raise ValueError(BAD)
        macro = {"name": item["name"], "place": item["place"], "steps": [clean(step) for step in item["steps"]],
                 "repeat": item["repeat"], "count": item["count"], "gap": item["gap"]}
        if "raw" in item:
            if 0 in bytes.fromhex(item["raw"]) or macro["place"] != BOARD or macro["repeat"] != "once":
                raise ValueError(BAD)
            macro["raw"] = item["raw"]
        elif obstacle(macro, macro["place"]):
            raise ValueError(BAD)
    except (TypeError, KeyError, AttributeError) as error:
        raise ValueError(BAD) from error
    return macro


class Store:
    def __init__(self, path):
        self.path = path
        self.items = []
        self.sent = b""       # the keyboard's memory as it was seen last
        self.planned = b""    # and as a write that has not been confirmed would leave it
        self.broken = False   # the file could not be understood and was put aside
        self.blocked = None   # it could not even be read: never write over it
        try:
            self.items, self.sent, self.planned = self.read()
        except FileNotFoundError:
            pass
        except (ValueError, TypeError, KeyError, AttributeError):
            self.broken = True
            path.replace(path.with_name("macros-broken.json"))
        except OSError as error:
            self.blocked = str(error)

    def read(self):
        data = read_json(self.path, FILE)
        if data["version"] != 1 or not isinstance(data["macros"], list) or len(data["macros"]) > 5 * LIMIT:
            raise ValueError(BAD)
        sent, planned = bytes.fromhex(data["sent"]), bytes.fromhex(data.get("planned", ""))
        if {len(sent), len(planned)} - {0, SIZE}:
            raise ValueError(BAD)
        items, seen = [], set()
        for item in data["macros"]:
            macro = {"id": item["id"], "code": item["code"], **whole(item)}
            if "next" in item:
                macro["next"] = item["next"]
            taken = {code for code in (macro["code"], macro.get("next")) if code is not None}
            if (type(macro["id"]) is not int or any(type(code) is not int or place_of(code) is None for code in taken)
                    or seen & (taken | {-macro["id"]})):
                raise ValueError(BAD)
            seen |= taken | {-macro["id"]}
            items.append(macro)
        return items, sent, planned

    def save(self):
        if self.blocked:
            raise OSError(self.blocked)
        data = {"version": 1, "sent": self.sent.hex(), "planned": self.planned.hex(), "macros": self.items}
        if len(json.dumps(data)) > FILE:
            raise ValueError("Макросы слишком большие. Сократи текст.")
        write_profile(self.path, data)

    # -- the list
    def add(self, name, **more):
        macro = {"id": max((m["id"] for m in self.items), default=0) + 1, "name": name[:NAME], "place": BOARD, "code": None,
                 "steps": [], "repeat": "once", "count": 2, "gap": 50, **more}
        self.items.append(macro)
        return macro

    def portable(self):
        """The macros for a file: what they do, not where they are in this keyboard."""
        result = []
        for m in self.items:
            macro = {key: m[key] for key in ("name", "place", "steps", "repeat", "count", "gap")}
            if m["steps"]:
                macro["place"] = PC if obstacle(macro, BOARD) else macro["place"]
            elif "raw" in m:
                macro["raw"] = m["raw"]
            result.append(macro)
        return result

    def bring(self, items):
        """Adds the macros of a file. They get no key: somebody should see the steps first."""
        if not isinstance(items, list) or not items:
            raise ValueError("В этом файле нет макросов")
        self.check_room(len(items))
        fresh = []
        for item in items:
            macro = whole(item)
            if macro["steps"] and macro.pop("raw", None) and obstacle(macro, BOARD):
                macro["place"] = PC  # only the steps count, they are what the page shows
            fresh.append(macro)
        before = len(self.items)
        for macro in fresh:
            n, name, names = 2, macro["name"], {m["name"] for m in self.items}
            while macro["name"] in names:
                macro["name"], n = f"{name[:NAME - 4]} {n}", n + 1
            self.add(**macro)
        try:
            self.save()
        except (ValueError, OSError):
            del self.items[before:]
            raise
        return self.items[before:]

    def check_room(self, more=1):
        if len(self.items) + more > LIMIT:
            raise ValueError("Макросов может быть не больше 200")

    def drop(self, macro):
        """For one that the keyboard has never heard of. The others go through a plan."""
        self.items.remove(macro)
        self.save()

    def get(self, ident):
        return next((m for m in self.items if m["id"] == ident), None)

    def edit(self, macro, steps=None, **more):
        """Changes a macro. What the keyboard cannot play moves into the program: returns
        why. ValueError: it can be played nowhere, or not where it was asked to be."""
        new = {**macro, **more}
        if steps is not None:
            if len(steps) > STEPS:
                raise ValueError("В макросе может быть до 500 шагов")
            new["steps"] = [clean(step) for step in steps]
        why = None if steps is None and "raw" in new and new["repeat"] == "once" else obstacle(new, BOARD)
        if new["place"] == BOARD and why:
            if more.get("place") == BOARD:
                raise ValueError(why)
            new["place"] = PC
        if steps is not None or new["place"] == PC:
            if new.pop("raw", None) and not new["steps"] and steps is None:
                raise ValueError("Этот макрос записан другой программой, его шаги неизвестны")
        if new["place"] == PC and obstacle(new, PC):
            raise ValueError(obstacle(new, PC))
        moved = why if new["place"] != macro["place"] and "place" not in more else None
        old = dict(macro)
        macro.clear()
        macro.update(new)
        try:
            self.save()
        except (ValueError, OSError):
            macro.clear()
            macro.update(old)
            raise
        return moved

    def title(self, code):
        return next((m["name"] for m in self.items if m["code"] == code), None)

    @staticmethod
    def keys(macro, codes):
        """Where the macro is: [(layer, key)]."""
        if macro["code"] is None or codes is None:
            return []
        return [(layer, i) for layer in (0, 1) for i, code in enumerate(codes[layer]) if code == macro["code"]]

    # -- the memory of the keyboard
    @staticmethod
    def settled(macro):
        return macro["code"] is not None and place_of(macro["code"]) == macro["place"]

    def bytes_of(self, macro):
        if "raw" in macro:
            return bytes.fromhex(macro["raw"])
        loose = {code for m in self.items if m is not macro and m["place"] == BOARD for code in held(m["steps"])}
        return b"".join(UP + bytes([code]) for code in sorted(loose)) + encode(macro["steps"])

    def onboard(self):
        """The macros whose steps the keyboard keeps."""
        return [m for m in self.items if m["place"] == BOARD and (m["steps"] or "raw" in m)]

    def used(self):
        return sum(len(self.bytes_of(m)) for m in self.onboard())

    def parts(self, codes, raw=b""):
        """What the memory has to hold, macro by macro."""
        parts = [b""] * SLOTS
        for m in self.items:
            if place_of(codes.get(m["id"])) != BOARD:
                continue
            n = codes[m["id"]] - FIRST
            if m["place"] == PC:
                parts[n] = split(raw)[n]  # the program has no key for it yet
            elif m["steps"] or "raw" in m:
                parts[n] = self.bytes_of(m)
        return parts

    def pending(self, raw):
        """Does the keyboard still have to learn something?"""
        if any(m["code"] is not None and not self.settled(m) or "next" in m for m in self.items):
            return True
        if any(not self.settled(m) for m in self.onboard()):
            return True
        return self.parts({m["id"]: m["code"] for m in self.items}) != split(raw)

    def adopt(self, raw):
        """Looks at what the keyboard holds. Macros nobody here knows come into the list.
        True: a known one is not what was written last, and somebody has to decide."""
        if raw[-1]:
            return False  # empty: nothing to choose from, the macros here are the only ones
        known = {m["code"] - FIRST for m in self.items if place_of(m["code"]) == BOARD}
        known |= {m["next"] - FIRST for m in self.items if place_of(m.get("next")) == BOARD}
        now, before = split(raw), split(self.sent)
        if self.planned and now == split(self.planned):
            before = now  # our own write, the link broke before the keys were done
        conflict = any(now[n] != before[n] for n in known)
        fresh = [n for n in range(SLOTS) if now[n] and n not in known]
        for n in fresh:
            try:
                steps = decode(now[n])
            except ValueError:
                steps = []
            self.add(f"VIA {n + 1}", code=FIRST + n, steps=steps, raw=now[n].hex())
        if not conflict and (fresh or raw != self.sent):
            self.sent = raw
            self.save()
        return conflict

    def take(self, raw):
        """The keyboard is right: what was changed there replaces the copy here."""
        parts, before = split(raw), split(self.sent)
        for m in self.items:
            if place_of(m["code"]) != BOARD or parts[m["code"] - FIRST] == before[m["code"] - FIRST]:
                continue
            part = parts[m["code"] - FIRST]
            m.pop("next", None)
            if not part:
                m["code"] = None  # gone from the keyboard, still here
                continue
            try:
                m["steps"] = decode(part)
            except ValueError:
                m["steps"] = []
            m.update(place=BOARD, repeat="once", raw=part.hex())
        self.sent, self.planned = raw, b""
        self.save()

    def plan(self, codes, raw, home, assign=None, clear=None, remove=None):
        """Everything one write has to do. codes: the layout {layer: 81 codes}, home: what a
        key does without macros, assign: (macro, layer, key), clear: (layer, key)."""
        items = [m for m in self.items if m["id"] != remove]
        layout = {layer: list(codes[layer]) for layer in (0, 1)}
        ours = {c for m in self.items for c in (m["code"], m.get("next")) if c is not None}
        # What a macro in the keyboard presses must not start one of the program.
        pressed = {s["code"] for m in items if m["place"] == BOARD for s in m["steps"] if s.get("code") in TRIGGERS}
        foreign = set(pressed)
        for code in (*layout[0], *layout[1]):
            basic = code & 0xFF if native.combo(code) else code
            if code not in ours:
                foreign.add(basic)
        new = {}
        for m in items:
            if not (m["place"] == BOARD and (m["steps"] or "raw" in m) or m["code"] is not None or assign and assign[0] == m["id"]):
                continue
            wanted = next((c for c in (m.get("next"), m["code"]) if place_of(c) == m["place"] and c not in pressed), None)
            new[m["id"]] = wanted
        late = None  # why one of them has to wait
        for m in items:
            if m["id"] in new and new[m["id"]] is None:
                room = range(FIRST, FIRST + SLOTS) if m["place"] == BOARD else TRIGGERS
                free = [c for c in room if c not in ours and c not in new.values()]
                free = [c for c in free if c not in foreign] or (free if m["place"] == BOARD else [])
                if not free:
                    late = ("В клавиатуре заняты все 16 мест для макросов" if m["place"] == BOARD
                            else "Заняты все клавиши F13–F24, которыми запускаются макросы программы")
                    if assign and assign[0] == m["id"]:
                        raise ValueError(late)
                new[m["id"]] = free[0] if free else m["code"]  # without a place it stays as it is
        moves = {}
        for m in self.items:
            for code in (m["code"], m.get("next")):
                if code is not None and code != new.get(m["id"]):
                    moves[code] = new.get(m["id"])
        for layer, keys in layout.items():
            for idx, code in enumerate(keys):
                if code in moves:
                    keys[idx] = home(layer, idx) if moves[code] is None else moves[code]
        if clear:
            layout[clear[0]][clear[1]] = home(*clear)
        if assign:
            layout[assign[1]][assign[2]] = new[assign[0]]
        keep, self.items = self.items, items
        try:
            parts = self.parts(new, raw)
        finally:
            self.items = keep
        if sum(map(len, parts)) > ROOM:
            raise ValueError("Макросы не помещаются в клавиатуру. Сократи их или переведи один в программу.")
        # Nothing new for the memory: leave it alone.
        image = raw if parts == split(raw) else join(parts)
        keys = [(layer, i, codes[layer][i], layout[layer][i]) for layer in (0, 1) for i in range(81)
                if codes[layer][i] != layout[layer][i]]
        if late and image is raw and not keys and remove is None:
            raise ValueError(late)
        # Noted before the first byte goes out: if the link breaks half way, the next
        # try uses the same codes and finds the keys that have them already.
        for m in items:
            if m["id"] in new and new[m["id"]] != m["code"]:
                m["next"] = new[m["id"]]
        self.planned = image
        self.save()
        return {"expected": raw, "image": image, "codes": new, "remove": remove, "keys": keys}

    def done(self, plan):
        """The keyboard has confirmed the plan."""
        self.items = [m for m in self.items if m["id"] != plan["remove"]]
        for m in self.items:
            m.pop("next", None)
            if m["id"] in plan["codes"]:
                m["code"] = plan["codes"][m["id"]]
        self.sent, self.planned = plan["image"], b""
        self.save()
