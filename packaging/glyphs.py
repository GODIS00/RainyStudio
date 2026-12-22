"""Adds to src/fonts/Nunito-ExtraBlack.ttf the signs the program shows and Nunito does not have.
Without them Qt goes through every font in Windows for a replacement, a third of a second
on each start. Run once per new version of the font: pip install fonttools, then this file."""
from math import atan2, cos, pi, sin
from pathlib import Path

from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

FONT = Path(__file__).resolve().parent.parent / "src" / "fonts" / "Nunito-ExtraBlack.ttf"
R = 74  # half of a stroke
MIDDLE, CAPS = 292, 353  # the height of "+", the middle of a capital


def arc(cx, cy, r, start, turn, steps):
    """Points of an arc, off and on the curve by turns."""
    step = turn / steps
    for i in range(steps):
        a, b = start + step * (i + .5), start + step * (i + 1)
        k = r / cos(step / 2)
        yield (cx + k * cos(a), cy + k * sin(a)), (cx + r * cos(b), cy + r * sin(b))


def close(pen, first, curves):
    pen.moveTo(tuple(map(round, first)))
    for piece in curves:
        if len(piece) == 2:
            pen.qCurveTo(*(tuple(map(round, p)) for p in piece))
        else:
            pen.lineTo(tuple(map(round, piece[0])))
    pen.closePath()


def stroke(pen, a, b, r=R):
    way = atan2(b[1] - a[1], b[0] - a[0])
    left = (a[0] + r * cos(way + pi / 2), a[1] + r * sin(way + pi / 2))
    curves = [((b[0] + r * cos(way + pi / 2), b[1] + r * sin(way + pi / 2)),)]
    curves += arc(*b, r, way + pi / 2, -pi, 4)
    curves += [((a[0] + r * cos(way - pi / 2), a[1] + r * sin(way - pi / 2)),)]
    curves += arc(*a, r, way - pi / 2, -pi, 4)
    close(pen, left, curves)


def circle(pen, x, y, r, turn=-2 * pi):
    close(pen, (x + r, y), arc(x, y, r, 0, turn, 8))


def arrow(dx, dy):
    # Half of the length and the size of the head.
    half, head = 262, 212
    width = 2 * (half + R + 40) if dx else 2 * (head + R + 40)
    x, y = width / 2, MIDDLE if dx else CAPS

    def draw(pen):
        tip = (x + dx * half, y + dy * half)
        stroke(pen, (x - dx * half, y - dy * half), tip)
        for side in (1, -1):
            stroke(pen, tip, (tip[0] - dx * head + side * dy * head, tip[1] - dy * head + side * dx * head))
    return round(width), draw


def dot(pen):
    circle(pen, 290, MIDDLE, 232)


def ring(pen):
    circle(pen, 290, MIDDLE, 232)
    circle(pen, 290, MIDDLE, 112, 2 * pi)


def check(pen):
    stroke(pen, (120, 330), (270, 170))
    stroke(pen, (270, 170), (560, 540))


SIGNS = {"←": ("arrowleft", *arrow(-1, 0)), "↑": ("arrowup", *arrow(0, 1)), "→": ("arrowright", *arrow(1, 0)),
         "↓": ("arrowdown", *arrow(0, -1)), "●": ("uni25CF", 580, dot), "○": ("uni25CB", 580, ring),
         "✓": ("uni2713", 680, check)}


def main():
    font = TTFont(FONT)
    glyf, have = font["glyf"], font.getBestCmap()
    for sign, (name, width, draw) in SIGNS.items():
        if ord(sign) in have and have[ord(sign)] != name:
            continue
        pen = TTGlyphPen(None)
        draw(pen)
        glyph = pen.glyph()
        if len(glyph.endPtsOfContours) > 1 and sign != "○":
            glyph.flags[0] |= 0x40  # the strokes overlap
        glyf[name] = glyph  # adds the name to the glyph order too
        glyph.recalcBounds(glyf)
        font["hmtx"][name] = (width, glyph.xMin)
        for table in font["cmap"].tables:
            if table.isUnicode():
                table.cmap[ord(sign)] = name
    font.save(FONT)
    print(FONT.name, FONT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
