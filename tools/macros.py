"""Makes tests/macros.json: what the Python version does with macros, for the tests of the
Rust version. python tools/macros.py <src of the Python version> tests/macros.json"""
import json, random, sys, tempfile
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import macros
from macro_page import describe, factory
from macro_recorder import tidy

R = random.Random(5)
KEYS = sorted(macros.KEYS)


def step(board=False):
    kind = R.choice(("key", "key", "key", "down", "up", "pause", "text") + (() if board else ("mouse", "wheel", "run")))
    code = R.choice(KEYS) if R.random() < .6 else R.choice([0xE0, 0xE1, 0xE2, 4, 5, 0x70])
    if board and code in macros.MEDIA:
        code = 6
    return {"key": {"do": "key", "code": code, "mods": R.choice([0, 0, 1, 3, 15])}, "down": {"do": "down", "code": code},
            "up": {"do": "up", "code": code}, "pause": {"do": "pause", "ms": R.choice([1, 50, 999, 60000])},
            "text": {"do": "text", "text": "".join(R.choice("aZ 09!-_:\"\n\t/?" + ("" if board else "яё😀")) for _ in range(R.randint(1, 9)))},
            "mouse": {"do": "mouse", "button": R.choice(macros.BUTTONS), "act": R.choice(macros.ACTS)},
            "wheel": {"do": "wheel", "by": R.choice([-3, 1, 100])}, "run": {"do": "run", "target": R.choice(["https://a.b/c", "C:\\x y.exe"])}}[kind]


def steps(board, most=8):
    out = [step(board) for _ in range(R.randint(0, most))]
    if R.random() < .5:  # a real shortcut, let go in the right or in the wrong order
        mods = R.sample([0xE0, 0xE1, 0xE2], R.randint(1, 3))
        out += [{"do": "down", "code": c} for c in mods] + [{"do": "key", "code": 9, "mods": 0}]
        out += [{"do": "up", "code": c} for c in (mods[::-1] if R.random() < .7 else mods)]
    return out


def attempt(call, *args):
    try:
        return call(*args)
    except ValueError as error:
        return str(error)


lists = []
for n in range(400):
    s = steps(n % 2)
    m = {"steps": s, "repeat": R.choice(macros.REPEATS)}
    data = attempt(macros.encode, s) if macros.obstacle({**m, "repeat": "once"}, "board") is None else None
    lists.append({"steps": s, "repeat": m["repeat"], "bytes": None if data is None else data.hex(), "back": None if data is None else attempt(macros.decode, data),
                  "combined": macros.combine(s), "length": macros.length(s), "held": sorted(macros.held(s)),
                  "board": macros.obstacle(m, "board"), "pc": macros.obstacle(m, "pc"), "words": [describe(x) for x in s]})
wild = []
for n in range(200):
    data = bytes(R.choice([1, 1, 2, 3, 4, 6, 0xE0, 65, 97, 124, 48, 53, 200]) for _ in range(R.randint(1, 9)))
    back = attempt(macros.decode, data)
    wild.append({"bytes": data.hex(), "back": None if isinstance(back, str) else back})

tapes = []
for n in range(300):
    events, at, down = [], 1000, []
    for _ in range(R.randint(0, 14)):
        at += R.choice([3, 15, 25, 35, 45, 90, 180, 260, 700])
        if len(down) > 4 or down and R.random() < .5:
            events.append([at, down.pop(R.randrange(len(down))), False])
        else:
            code = R.choice([c for c in (4, 5, 6, 0xE0, 0xE1, 0xE2) if c not in down])
            down.append(code)
            events.append([at, code, True])
    kind = R.choice(["kept", 0, 40])
    tapes.append({"events": events, "pauses": kind, "steps": tidy(events, kind)})

runs = []
for n in range(24):
    store = macros.Store(Path(tempfile.mkdtemp()) / "macros.json")
    codes = {l: [factory(l, i) for i in range(81)] for l in (0, 1)}
    if R.random() < .3:
        codes[1][9], codes[1][10] = 0x68, 0x7703  # somebody has them already
    raw, log, plan = bytes([255]) * 512 if R.random() < .3 else bytes(512), [], None

    def note(op, result):
        state = json.loads(store.path.read_text("utf-8")) if store.path.exists() else None
        log.append({**op, "result": result, "file": state, "pending": store.pending(raw), "used": store.used()})

    for _ in range(R.randint(4, 40)):
        op = R.choice(["add", "steps", "steps", "steps", "change", "plan", "plan", "plan", "plan", "adopt", "take", "reload", "via"])
        m = R.choice(store.items) if store.items else None
        if op == "add" or m is None:
            names = {x["name"] for x in store.items}
            store.add(next(f"Макрос {i}" for i in range(1, 999) if f"Макрос {i}" not in names))
            store.save()
            note({"op": "add"}, None)
        elif op in ("steps", "change"):
            new = {"steps": steps(R.random() < .7)} if op == "steps" else R.choice(
                [{"place": "pc"}, {"place": "board"}, {"repeat": R.choice(macros.REPEATS)}, {"name": f"n{R.randint(1, 9)}"}, {"gap": 70}])
            if all(m[k] == v for k, v in new.items()):
                continue
            ident = m["id"]
            note({"op": "edit", "id": ident, "new": deepcopy(new)}, attempt(lambda: store.edit(m, **new)))
        elif op == "plan":
            wish = R.choice([{}, {"assign": (m["id"], R.randint(0, 1), R.randint(0, 70))}, {"assign": (m["id"], 0, R.randint(0, 70))},
                             {"clear": (R.randint(0, 1), R.randint(0, 70))}, {"remove": m["id"]}])
            before = {l: list(c) for l, c in codes.items()}
            plan = attempt(lambda: store.plan(codes, raw, factory, **wish))
            good = not isinstance(plan, str)
            entry = {"op": "plan", "wish": wish, "codes": before, "raw": raw.hex()}
            note(entry, {"image": plan["image"].hex(), "keys": plan["keys"]} if good else plan)
            if good and R.random() < .8:
                raw = plan["image"]
                for layer, i, _, code in plan["keys"]:
                    codes[layer][i] = code
                store.done(plan)
                note({"op": "done", "raw": raw.hex()}, None)
            elif good and R.random() < .5:
                raw = plan["image"]  # the link broke behind the memory
        elif op == "via" and not raw[-1]:
            parts = macros.split(raw)
            parts[R.randrange(16)] = R.choice([b"", b"hello", b"\1\1\6", b"\1\7", b"\1\2\x04\1\x0420|"])
            if sum(map(len, parts)) <= macros.ROOM:
                raw = macros.join(parts)
        elif op == "adopt":
            note({"op": "adopt", "raw": raw.hex()}, store.adopt(raw))
        elif op == "take" and not raw[-1]:
            store.take(raw)
            note({"op": "take", "raw": raw.hex()}, None)
        elif op == "reload":
            store = macros.Store(store.path)
            note({"op": "reload"}, store.broken)
    runs.append(log)
Path(sys.argv[2]).write_text(json.dumps({"lists": lists, "wild": wild, "tapes": tapes, "runs": runs}, ensure_ascii=False), "utf-8")
print(sum(map(len, runs)), "operations", sum(isinstance(e["result"], str) for r in runs for e in r), "refused")
