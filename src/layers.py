"""Layer stack in visual order, topmost first. Only the merged frame goes to HID."""
import re
import fx
from profiles import GROUPS, rgb

LIMIT = 6
ALL = tuple(range(fx.N))
MODES = ("Обычный", "Сложение", "Экран", "Светлее", "Умножение")


class Solid(fx.Effect):
    id, name = "solid", "Сплошной цвет"
    palette = ["#8652ff"]
    desc = "Сплошной цвет"

    def render(self, c):
        return [c.stops[0]] * fx.N


OPTIONS = [Solid(), *fx.EFFECTS]
CATALOG = {item.id: type(item) for item in OPTIONS}


def layer(effect, opacity=100, blend=2, keys=ALL, **params):
    return dict(effect=effect, opacity=opacity, blend=blend, enabled=True,
                keys=sorted(keys), params=params)


def demo():
    """What the constructor used to open with. It starts empty now."""
    return [layer("trail", 100, 2, stops=["#ffffff"]),
            layer("gradient", 90, 0, GROUPS["WASD"], stops=["#ff2745"], pattern=4),
            layer("aurora", 65, 0)]


def checked(data):
    """Layers from the settings. Nothing is a mix as well: the one everybody starts with."""
    try:
        return strict(data) if data else []
    except ValueError:
        return []


def strict(data):
    """Layers from a file. ValueError when it is not a mix at all."""
    if not isinstance(data, list) or not 1 <= len(data) <= LIMIT:
        raise ValueError("Invalid layers")
    out = []
    for row in data:
        if not isinstance(row, dict) or not isinstance(row.get("effect"),str) or row["effect"] not in CATALOG:
            raise ValueError("Invalid layers")
        effect = CATALOG[row["effect"]]()
        keys = row.get("keys")
        if not isinstance(keys,list) or len(keys)>fx.N or any(type(k)!=int or k not in ALL for k in keys):
            raise ValueError("Invalid layers")
        params = row.get("params")
        if not isinstance(params,dict):
            raise ValueError("Invalid layers")
        values = {p.key:p.check(params[p.key]) for p in effect.params if p.key in params}
        colors = params.get("stops")
        if effect.palette and isinstance(colors,list) and 1 <= len(colors) <= 6 and all(
                isinstance(s,str) and re.fullmatch("#[0-9a-fA-F]{6}",s) for s in colors):
            values["stops"] = list(colors)
        item = layer(effect.id, keys=set(keys), **values)
        for key, maximum in (("opacity",100),("blend",len(MODES)-1)):
            if type(row.get(key)) is int and 0 <= row[key] <= maximum:
                item[key] = row[key]
        item["enabled"] = row.get("enabled") is not False
        out.append(item)
    return out


class Stack(fx.Effect):
    id, name = "stack", "Конструктор"

    def __init__(self, data):
        self.items = data
        self.cache = {}

    def reset(self):
        self.cache.clear()

    def instance(self, item):
        key = id(item)
        slot = self.cache.get(key)
        if slot is None or slot[0] is not item or slot[1].id != item["effect"]:
            slot = [item, CATALOG[item["effect"]](), 0.]
            self.cache[key] = slot
        return slot

    def active(self):
        return (i for i in self.items if i["enabled"] and i["opacity"] and i["keys"])

    @property
    def audio(self):
        return any(CATALOG[i["effect"]].audio for i in self.active())

    @property
    def reactive(self):
        return any(CATALOG[i["effect"]].reactive for i in self.active())

    @property
    def sharp(self):
        return any(CATALOG[i["effect"]].sharp for i in self.active())

    def render(self, context):
        out = [fx.BLACK] * fx.N
        for item in reversed(list(self.active())):
            slot = self.instance(item)
            effect = slot[1]
            c = fx.Ctx()
            c.t, c.dt, c.stats, c.audio, c.drawing = context.t, context.dt, context.stats, context.audio, context.drawing
            c.p = {**fx.defaults(effect), **item["params"]}
            slot[2] += c.dt * c.p.get("speed",5) / 5
            c.u = slot[2]
            c.stops = [rgb(s) for s in c.p.get("stops") or ["#ffffff"]]
            c.presses = list(context.presses) if effect.reactive else []
            frame = list(effect.render(c))
            mode, amount = item["blend"], item["opacity"]/100
            for k in item["keys"]:
                a = out[k]
                x, y, z = frame[k]
                b = (0 if x < 0 else 255 if x > 255 else x,
                     0 if y < 0 else 255 if y > 255 else y,
                     0 if z < 0 else 255 if z > 255 else z)
                if not mode and amount == 1:
                    out[k] = b
                    continue
                if mode == 1:
                    b = tuple(min(255,x+y) for x,y in zip(a,b))
                elif mode == 2:
                    b = tuple(x+y-x*y/255 for x,y in zip(a,b))
                elif mode == 3:
                    b = fx.brighter(a,b)
                elif mode == 4:
                    b = tuple(x*y/255 for x,y in zip(a,b))
                out[k] = fx.mix(a,b,amount)
        return out

