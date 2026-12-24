"""Writes src/effects.rs and tests/golden.txt from the Python version.
    python tools/effects.py path/to/python-edition/src"""
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import fx  # noqa: E402
import layers  # noqa: E402
import mix  # noqa: E402
import native  # noqa: E402
import profiles  # noqa: E402
import ready  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def text(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def colour(c):
    return "[" + ", ".join(map(str, fx.rgb(c))) + "]"


def kind(p):
    if p.kind == "slider":
        return f"Kind::Slider({p.lo}, {p.hi}, {text(p.unit)})"
    return "Kind::Toggle" if p.kind == "toggle" else f"Kind::Choice(&[{', '.join(map(text, p.options))}])"


palettes = {}
source = (Path(sys.argv[1]) / "pages.py").read_text("utf-8")
exec(source[source.index("PALETTES = {"):].split("\n}\n")[0] + "\n}", palettes)
out = ["// Made by tools/effects.py from the Python version, do not edit.",
       "use crate::fx::{Effect, Kind, Param};", "",
       f"pub const GROUPS: [&str; {len(fx.GROUPS)}] = [{', '.join(map(text, fx.GROUPS))}];", "",
       f"pub const PALETTES: [(&str, &[[u8; 3]]); {len(palettes['PALETTES'])}] = ["]
out += [f"({text(n)}, &[{', '.join(map(colour, s))}])," for n, s in palettes["PALETTES"].items()]
reactive = eval(source[source.index("REACTIVE = {") + 11:].split("}")[0] + "}")
out += ["];", "", "/// Effects of the keyboard itself, by their number, and whether they answer key presses",
        f"pub const STOCK: [(&str, bool); {len(native.EFFECTS)}] = ["]
out += [f"({text(n)}, {str(i in reactive).lower()})," for i, n in enumerate(native.EFFECTS)]
out += ["];", "", "/// Ready colourings: a name and 81 colours", f"pub const PRESETS: [(&str, &str); {len(profiles.PRESETS)}] = ["]
out += [f"({text(n)}, {text(''.join(c[1:] for c in cs))})," for n, cs in profiles.PRESETS.items()]
out += ["];", "", f"pub const EFFECTS: [Effect; {len(fx.EFFECTS)}] = ["]
for e in (*fx.EFFECTS, layers.Solid()):
    if e.id == "solid":
        out += ["];", "", "/// One colour, for the layers of the constructor only", "pub const SOLID: Effect ="]
    out += [f"Effect {{ id: {text(e.id)}, number: {mix.EFFECTS.index(e.id)}, name: {text(e.name)}, "
            f"group: {fx.GROUPS.index(e.group) if e.group in fx.GROUPS else 0}, about: {text(e.desc)}, "
            f"palette: &[{', '.join(map(colour, e.palette or []))}], sharp: {str(e.sharp).lower()}, "
            f"reactive: {str(e.reactive).lower()}, params: &["]
    out += [f"Param {{ key: {text(p.key)}, label: {text(p.label)}, start: {int(p.default)}, kind: {kind(p)} }},"
            for p in e.params]
    out += ["] },"]
out[-1] = "] };"
out += ["", "/// The LED at every place of the key matrix, 16 to a row. 255: none",
        f"pub const MATRIX: [u8; {len(native.MATRIX)}] = {list(native.MATRIX)};"]
out += ["", "/// Ready mixes for the constructor, as they stand in a file",
        f"pub const MIXES: [(&str, &str); {len(ready.MIXES)}] = ["]
out += [f'({text(n)}, r##"{json.dumps(m, ensure_ascii=False, separators=(",", ":"))}"##),' for n, m in ready.MIXES.items()]
(ROOT / "src/effects.rs").write_text("\n".join([*out, "];", ""]), "utf-8", newline="\n")

# Settings, packed mix and, where the picture depends on the time alone, its colours.
rnd, lines = random.Random(7), []
STEADY = ("gradient", "rainbow", "aurora", "plasma", "spiral", "helix", "shallows")
for e in fx.EFFECTS:
    for n in range(4):
        p = {q.key: rnd.randint(q.lo, q.hi) if q.kind == "slider" else rnd.randrange(len(q.options) or 2)
             for q in e.params}
        if e.id == "gradient":
            p["pattern"] = n  # the fifth one flickers at random
        stops = [f"#{rnd.randrange(1 << 24):06x}" for _ in range(rnd.randint(1, 6))] if e.palette else []
        item = layers.layer(e.id, 100, 0, **p, **({"stops": stops} if stops else {}))
        frame, steps = "", rnd.randint(1, 300)
        if e.id in STEADY:
            c = fx.Ctx()
            c.p, c.dt, c.stops = p, 0.1, [fx.rgb(s) for s in stops]
            c.u = steps * int(0.1 * p["speed"] * 0.2 * 65536 + 0.5) / 65536
            frame = bytes(max(0, min(255, int(v))) for k in fx.BY_ID[e.id].render(c) for v in k).hex()
        lines.append("|".join([e.id, " ".join(map(str, map(int, p.values()))), " ".join(s[1:] for s in stops),
                               mix.pack([item], fed=True).hex(), str(steps), frame]) + "\n")
(ROOT / "tests/golden.txt").write_text("".join(lines), "ascii", newline="\n")

# Whole mixes: the layers, the bytes for the program and for the keyboard's memory, what comes back out of them.
lines = []
for m in [*ready.MIXES.values(), layers.demo()] + [[] for _ in range(20)]:
    while not m or rnd.random() < 0.5 and len(m) < layers.LIMIT and m not in ready.MIXES.values():
        e = rnd.choice(layers.OPTIONS)
        p = {q.key: rnd.randint(q.lo, q.hi) if q.kind == "slider" else bool(rnd.randrange(2)) if q.kind == "toggle"
             else rnd.randrange(len(q.options)) for q in e.params if rnd.random() < 0.7}
        if e.palette:
            p["stops"] = [f"#{rnd.randrange(1 << 24):06x}" for _ in range(rnd.randint(1, 6))]
        item = layers.layer(e.id, rnd.choice((0, 40, 100)), rnd.randrange(5), rnd.sample(range(81), rnd.choice((0, 9, 81))), **p)
        item["enabled"] = rnd.random() < 0.8
        m.append(item)
    blobs = [mix.pack(m, fed=True), mix.pack(m)]
    lines.append(json.dumps([m, *((b or b"").hex() for b in blobs), mix.title(blobs[1]), mix.unpack(blobs[1])],
                            ensure_ascii=False) + "\n")
(ROOT / "tests/mixes.txt").write_text("".join(lines), "utf-8", newline="\n")

# What a key can do: the codes, their names and the short names on the drawn keyboard.
names = {**native.ACTIONS, **native.NAMES, **native.SPECIAL}
known = sorted(c for c in {*native.NAMES, *native.ACTIONS} if c not in native.MACROS)
system = sorted(native.SYSTEM[1])
label = lambda c: native.SHORT.get(c) or native.NAMES.get(c) or native.SPECIAL.get(c) or ""
out = ["// Made by tools/effects.py from the Python version, do not edit.", "",
       "/// The actions to choose from, in groups", f"pub const CATALOG: [(&str, &[(u16, &str)]); {len(native.CATALOG)}] = ["]
out += [f"({text(g)}, &[{', '.join(f'({c}, {text(n)})' for c, n in rows)}])," for g, rows in native.CATALOG.items()]
out += ["];", "", "/// A code, its name, its short name if it has one, and whether it may be given to a key",
        f"pub const NAMES: [(u16, &str, &str, bool); {len(names)}] = ["]
out += [f"({c}, {text(names[c])}, {text(label(c))}, {str(c in known).lower()})," for c in sorted(names)]
out += ["];", "", "/// Keys that do something together with Fn in the factory layout",
        f"pub const WITH_FN: [(usize, u16); {len(native.DEFAULT)}] = {sorted(native.DEFAULT.items())};", "",
        "/// Keys that hold a function of the keyboard together with Fn",
        f"pub const SYSTEM: [usize; {len(system)}] = {system};", ""]
(ROOT / "src/codes.rs").write_text("\n".join(out), "utf-8", newline="\n")

# Names of all codes there are, a checksum for every 256 of them
import zlib
sums = [zlib.crc32("".join(f"{native.name(c)}|{native.short(c)}|{int(native.known(c))}\n" for c in range(h, h + 256)).encode())
        for h in range(0, 65536, 256)]
(ROOT / "tests/codes.txt").write_text("\n".join(map(str, sums)) + "\n", "ascii", newline="\n")
