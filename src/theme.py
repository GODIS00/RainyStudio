"""Graphite surfaces with one solid accent."""
import os
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QPainter

FONT = "Nunito ExtraBlack"
# Windows 10 has no Segoe Fluent Icons; the older font has the same signs.
ICON_FONTS = ["Segoe Fluent Icons", "Segoe MDL2 Assets"]


def icon_font():
    # One name, and one that exists: a list of families, or a missing one, makes Qt
    # look through the names of every font in Windows, a third of a second at the start.
    global _icon_font
    if _icon_font is None:
        there = QFontDatabase.families()
        _icon_font = next((name for name in ICON_FONTS if name in there), ICON_FONTS[-1])
    return _icon_font


_icon_font = None


def install_font(app):
    path = Path(__file__).resolve().parent / "fonts" / "Nunito-ExtraBlack.ttf"
    if FONT not in QFontDatabase.families():
        QFontDatabase.addApplicationFont(str(path))
    if FONT in QFontDatabase.families() and app.font().family() != FONT:
        app.setFont(QFont(FONT, 10))


SEEDS = dict(zip(("Синий", "Шалфей", "Лаванда", "Терракота", "Роза", "Графит"),
                 ("#5475be", "#387866", "#7960ad", "#a45637", "#ae526d", "#606875")))
DEFAULT_SEED = SEEDS["Синий"]
UI = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "RainyStudio" / "ui"

# Surfaces, darkest to lightest.
BG = "#15161b"
LOW = "#1a1b21"
CARD = "#1f2027"
HIGH = "#282932"
HIGHEST = "#32333e"
LINE = "#2e2f39"
TEXT = "#f4f4f8"
MUTED = "#a7a9b5"
GOOD = "#2ee6a6"


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    ).name()


def scheme(seed):
    color = QColor(seed)
    # Keep white text readable on custom accents.
    while color.lightness() > 5 and sum(k * (((v / 255 + .055) / 1.055) ** 2.4)
            for k, v in zip((.2126, .7152, .0722), color.getRgb()[:3])) > .18:
        color = color.darker(105)
    g0 = g1 = g2 = color.name()
    return {
        "grad0": g0,
        "grad1": g1,
        "grad2": g2,
        "primary": g1,
        "onPrimary": "#ffffff",
        "primaryContainer": mix(CARD, g1, 0.35),
        "onPrimaryContainer": "#ffffff",
        "secondaryContainer": mix(CARD, g1, 0.2),
        "onSecondaryContainer": mix("#ffffff", g1, 0.25),
        "surface": BG,
        "surfaceContainerLow": LOW,
        "surfaceContainer": CARD,
        "surfaceContainerHigh": HIGH,
        "surfaceContainerHighest": HIGHEST,
        "onSurface": TEXT,
        "onSurfaceVariant": MUTED,
        "outline": "#4a4b58",
        "outlineVariant": LINE,
        "inverseSurface": TEXT,
        "inverseOnSurface": CARD,
        "good": GOOD,
        "error": "#ff4d5e",
    }


def dominant(colors):
    """The most colourful bright colour of a profile, as an accent."""
    best, score = None, -1.0
    for c in colors:
        h, s, v, _ = QColor(c).getHsvF()
        if v > 0.15 and s * v > score:
            best, score = QColor(c).name(), s * v
    return best or DEFAULT_SEED


def rgba(color, alpha):
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


def qbrush_gradient(c, rect, alpha=255):
    color = QColor(c["primary"])
    color.setAlpha(alpha)
    return color


def switch_images(c):
    """Pill switches for QCheckBox: gradient track when on, drawn once per accent."""
    UI.mkdir(parents=True, exist_ok=True)
    paths = {}
    tag = "".join(QColor(c[k]).name()[1:] for k in ("grad0", "grad1", "grad2"))
    for state in ("on", "off"):
        path = UI / f"neon-switch-{state}-{tag if state == 'on' else 'off'}.png"
        if not path.exists():
            image = QImage(104, 60, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            with QPainter(image) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(Qt.PenStyle.NoPen)
                track = QRectF(2, 2, 100, 56)
                p.setBrush(qbrush_gradient(c, track) if state == "on" else QColor(HIGHEST))
                p.drawRoundedRect(track, 28, 28)
                x = 50 if state == "on" else 8
                p.setBrush(QColor(0, 0, 0, 50))
                p.drawEllipse(QRectF(x, 9, 44, 44))
                p.setBrush(QColor("#ffffff") if state == "on" else QColor("#9a9cab"))
                p.drawEllipse(QRectF(x, 8, 44, 44))
            image.save(str(path))
        paths[state] = path.as_posix()
    return paths


def chevron_image():
    """The down chevron of combo boxes (QSS cannot draw one by itself)."""
    UI.mkdir(parents=True, exist_ok=True)
    path = UI / "neon-chevron.png"
    if not path.exists():
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPen

        image = QImage(40, 24, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(MUTED), 4.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.drawPolyline([QPointF(10, 7), QPointF(20, 17), QPointF(30, 7)])
        image.save(str(path))
    return path.as_posix()


def stylesheet(c):
    a = c["primary"]
    grad = a
    soft = rgba(a, .22)
    hover_grad = QColor(a).lighter(108).name()
    tint = QColor(a).lighter(135).name()
    sw = switch_images(c)
    icons = icon_font()
    return f"""
* {{ font-family: "{FONT}"; }}
QWidget {{ color:{TEXT}; font-size:13px; }}
QWidget#main {{ background:{BG}; }}
QDialog, QMessageBox, QInputDialog, QColorDialog {{ background:{CARD}; }}
QLabel#brand {{ font: 16px "{FONT}"; color:{TEXT}; }}
QLabel#title {{ font: 22px "{FONT}"; color:{TEXT}; }}
QLabel#heading {{ font: 13px "{FONT}"; color:{TEXT}; }}
QLabel#sub, QLabel#muted {{ color:{MUTED}; font-size:12px; }}
QLabel#section {{ color:{MUTED}; font: 11px "{FONT}"; letter-spacing:1px; }}
QLabel#port {{ color:{GOOD}; background:{rgba(GOOD, 0.10)};
  border:1px solid {rgba(GOOD, 0.45)}; border-radius:12px; padding:4px 10px; }}
QLabel#port[offline="true"] {{ color:{MUTED}; background:{HIGH}; border:1px solid {LINE}; }}
QLabel#badge {{ color:white; font: 12px "{FONT}"; background:{grad};
  border-radius:10px; padding:3px 10px; }}

QLabel#step {{ font: 12px "{FONT}"; color:{MUTED}; background:{HIGH}; border-radius:14px; }}
QLabel#step[stage="now"] {{ background:{grad}; color:white; }}
QLabel#step[stage="done"] {{ background:{rgba(GOOD, 0.16)}; color:{GOOD}; }}
QLabel#heading[stage="later"] {{ color:{MUTED}; }}
QPushButton#tile {{ background:{CARD}; border:1px solid {LINE}; border-radius:16px; padding:0; min-height:106px; }}
QPushButton#tile:hover, QPushButton#tile:focus {{ background:{HIGH}; border-color:{a}; }}
QLabel#tileGlyph {{ font: 20px "{icons}"; color:{tint}; }}

QFrame#card {{ background:{CARD}; border-radius:16px; border:1px solid {LINE}; }}
QFrame#tabbar {{ background:{CARD}; border-radius:16px; border:1px solid {LINE}; }}
QFrame#segmented {{ background:{LOW}; border-radius:14px; border:1px solid {LINE}; }}

QPushButton {{ background:{HIGH}; color:{TEXT}; border:none; border-radius:12px;
  padding:5px 12px; min-height:20px; }}
QPushButton:hover {{ background:{HIGHEST}; }}
QPushButton:pressed {{ background:#3c3d49; }}
QPushButton:checked {{ background:{grad}; color:white; }}
QPushButton:disabled {{ color:#5b5d69; background:{LOW}; }}
QFrame#prefLine {{background:{LINE};border:none;}}
QPushButton#prefNav {{background:transparent;color:#b9bdca;text-align:left;min-height:38px;max-height:38px;padding:0 12px;border-radius:10px;}}
QPushButton#prefNav:hover {{background:{HIGH};color:white;}}
QPushButton#prefNav:checked {{background:{soft};color:white;border:1px solid {rgba(a,0.42)};padding:0 11px;min-height:36px;max-height:36px;}}
QPushButton#prefReset {{background:transparent;color:#f6959e;}}
QPushButton#prefReset:hover {{background:#40252f;}}
QPushButton#primary {{ background:{grad}; color:white; border-radius:12px; padding:7px 19px;
  font: 13px "{FONT}"; }}
QPushButton#primary:hover {{ background:{hover_grad}; }}
QPushButton#primary:pressed {{ background:{c['grad1']}; }}
QPushButton#primary:disabled {{ background:{HIGH}; color:#5b5d69; }}
QPushButton#tonal {{ background:{soft}; color:{tint}; border:1px solid {rgba(a, 0.55)};
  border-radius:11px; padding:5px 12px; }}
QPushButton#tonal:hover {{ background:{rgba(a, 0.3)}; color:white; }}
QPushButton#tonal:disabled {{ background:{LOW}; color:#5b5d69; border-color:{LINE}; }}
QPushButton#tonal[current="true"] {{ background:{grad}; color:white; }}
QPushButton#text, QPushButton#quiet {{ background:transparent; color:{tint}; padding:4px 8px; }}
QPushButton#text:hover, QPushButton#quiet:hover {{ background:{HIGH}; color:white; }}
QPushButton#glyph {{ font: bold 17px "{icons}"; background:{CARD}; border:1px solid {LINE};
  border-radius:10px; padding:5px; min-width:18px; color:{MUTED}; }}
QPushButton#glyph:hover {{ background:{HIGH}; color:{TEXT}; }}
QPushButton#caption, QPushButton#captionClose {{
  background:transparent; color:{TEXT}; border:none; border-radius:9px;
  padding:0; font: 11px "{icons}";
}}
QPushButton#caption:hover {{ background:{HIGHEST}; }}
QPushButton#caption:pressed {{ background:{HIGH}; }}
QPushButton#captionClose:hover {{ background:#c42b3b; color:white; }}
QPushButton#captionClose:pressed {{ background:#a52230; color:white; }}
QPushButton#tab {{ background:transparent; color:{MUTED}; border-radius:12px; padding:5px 13px;
  font: 13px "{FONT}"; }}
QPushButton#tab:hover {{ color:{TEXT}; background:{HIGH}; }}
QPushButton#tab:checked {{ background:{grad}; color:white; }}
QPushButton#segbtn {{ background:transparent; color:{MUTED}; border-radius:9px; padding:4px 10px; }}
QPushButton#segbtn:hover {{ color:{TEXT}; background:{HIGH}; }}
QPushButton#segbtn:checked {{ background:{HIGHEST}; color:white; border:1px solid {rgba(a, 0.7)}; }}
QPushButton#chip, QPushButton#small, QPushButton#segment {{ background:transparent; color:{TEXT};
  border:1.5px solid {HIGHEST}; border-radius:10px; padding:3px 9px; }}
QPushButton#chip:hover, QPushButton#small:hover, QPushButton#segment:hover {{ border-color:{rgba(a, 0.8)}; color:white; }}
QPushButton#chip:checked, QPushButton#segment:checked {{ background:{rgba(a, 0.16)}; border:1.5px solid {a}; color:white; }}
QPushButton#key {{ background:{HIGH}; border-radius:8px; padding:4px 6px; min-width:40px; }}
QPushButton#key:hover {{ background:{HIGHEST}; }}
QPushButton#key:checked {{ background:{grad}; color:white; }}

QSlider {{ }}
QSlider::groove:horizontal {{ height:6px; background:{HIGHEST}; border-radius:3px; }}
QSlider::sub-page:horizontal {{ background:{grad}; border-radius:3px; }}
QSlider::handle:horizontal {{ background:white; width:22px; height:22px; margin:-8px 0; border-radius:11px; }}
QProgressBar {{ min-height:8px; max-height:8px; background:{HIGHEST}; border:none; border-radius:4px; color:transparent; }}
QProgressBar::chunk {{ background:{grad}; border-radius:4px; }}
QCheckBox {{ spacing:7px; color:{TEXT}; font-size:12px; }}
QCheckBox::indicator {{ width:38px; height:22px; }}
QCheckBox::indicator:unchecked {{ image:url({sw['off']}); }}
QCheckBox::indicator:checked {{ image:url({sw['on']}); }}
QLineEdit, QComboBox, QKeySequenceEdit {{ background:{LOW}; color:{TEXT}; border:1px solid {LINE};
  border-radius:10px; padding:5px 9px; selection-background-color:{a}; }}
QLineEdit:focus, QComboBox:focus, QKeySequenceEdit:focus, QComboBox:on {{ border:1px solid {a}; }}
QLineEdit:hover, QComboBox:hover {{ border:1px solid #474856; }}
QComboBox::drop-down {{ border:none; width:30px; subcontrol-origin:padding; subcontrol-position:center right; }}
QComboBox::down-arrow {{ image:url({chevron_image()}); width:14px; height:9px; margin-right:12px; }}
QComboBox QAbstractItemView {{ background:{HIGH}; color:{TEXT}; selection-background-color:{a};
  border:1px solid {LINE}; border-radius:10px; padding:4px; outline:0; }}
QListWidget {{ background:transparent; border:none; outline:0; color:{TEXT}; }}
QListWidget::item {{ border-radius:9px; padding:4px 9px; margin:1px 0; }}
QListWidget::item:selected {{ background:{grad}; color:white; }}
QListWidget::item:hover:!selected:!disabled {{ background:{HIGH}; }}
QMenu {{ background:{HIGH}; border:1px solid {LINE}; border-radius:14px; padding:6px; }}
QMenu::item {{ padding:8px 18px; border-radius:9px; }}
QMenu::item:selected {{ background:{grad}; color:white; }}
QMenu::separator {{ height:1px; background:{LINE}; margin:4px 8px; }}
QToolTip {{ color:{TEXT}; background:{HIGH}; border:1px solid {LINE}; padding:6px 9px; }}
QScrollArea {{ border:0; background:transparent; }}
QScrollBar:vertical {{ width:6px; background:transparent; margin:4px 0; }}
QScrollBar::handle:vertical {{ background:{HIGHEST}; border-radius:3px; min-height:30px; }}
QScrollBar::handle:vertical:hover {{ background:{a}; }}
QScrollBar:horizontal {{ height:6px; background:transparent; margin:0 4px; }}
QScrollBar::handle:horizontal {{ background:{HIGHEST}; border-radius:3px; min-width:30px; }}
QScrollBar::handle:horizontal:hover {{ background:{a}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
"""
