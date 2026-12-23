"""Every colour of the interface: graphite or light surfaces with one solid accent."""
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

# The drawn keyboard is dark in both looks: on light keys white light could not be
# told from none, and dim colours would not show.
KEY_CASE, KEY_EDGE, KEY_OFF, KEY_NOTE = "#1f2027", "#2e2f39", "#2b2c36", "#d9dbe6"

DARK = {
    # surfaces, from the window up to what lies on a card
    "surface": "#15161b", "surfaceContainerLow": "#1a1b21", "surfaceContainer": "#1f2027",
    "surfaceContainerHigh": "#282932", "surfaceContainerHighest": "#32333e", "pressed": "#3c3d49",
    "outlineVariant": "#2e2f39", "outline": "#4a4b58", "fieldHover": "#474856", "swatchHover": "#888d9c",
    "onSurface": "#f4f4f8", "onSurfaceVariant": "#a7a9b5", "strong": "white", "nav": "#b9bdca",
    "tool": "#d5d8e4", "toolOff": "#4b4d59", "disabled": "#5b5d69", "locked": "#565865",
    "faint": "#6f7180", "unseen": "#7d808e", "sign": "#c1c6d3",
    "good": "#2ee6a6", "danger": "#f6959e", "dangerSoft": "#40252f",
    "field": "#292b34", "fieldLine": "#373944", "knobOff": "#9a9cab", "trackOff": "#32333e",
    "knobLocked": "#8e8e93", "shadow": "#0d000000", "caseShadow": "#0e000000", "rim": "#0effffff",
    "onlineInk": "#48dcad", "onlineBack": "#182e2c", "offlineInk": "#acb0bf", "offlineBack": "#282932",
    "batteryBack": "#252730", "batteryHover": "#333540", "batteryLine": "#adb2bf", "batteryInk": "#ebedf4",
    "batteryBolt": "#ffffff", "levelUnknown": "#989faa", "levelLow": "#fa737d", "levelHalf": "#efb460", "levelGood": "#53d5a5",
}
LIGHT = {
    "surface": "#e9ebf1", "surfaceContainerLow": "#f3f4f8", "surfaceContainer": "#fcfcfe",
    "surfaceContainerHigh": "#e3e6ee", "surfaceContainerHighest": "#d7dbe5", "pressed": "#cbd0dc",
    "outlineVariant": "#d9dce5", "outline": "#a9aebc", "fieldHover": "#b4b9c7", "swatchHover": "#a9aebc",
    "onSurface": "#1c1e27", "onSurfaceVariant": "#575c6b", "strong": "#1c1e27", "nav": "#454a59",
    "tool": "#454a59", "toolOff": "#b9bdc9", "disabled": "#9a9fae", "locked": "#a4a9b7",
    "faint": "#7c8190", "unseen": "#8b909e", "sign": "#4d5261",
    "good": "#077a52", "danger": "#c02b3c", "dangerSoft": "#fbe3e6",
    "field": "#f3f4f8", "fieldLine": "#d3d7e1", "knobOff": "#ffffff", "trackOff": "#c5c9d5",
    "knobLocked": "#eef0f5", "shadow": "#04000000", "caseShadow": "#07000000", "rim": "#00ffffff",
    "onlineInk": "#0b7350", "onlineBack": "#dcf3ea", "offlineInk": "#575c6b", "offlineBack": "#e1e4ec",
    "batteryBack": "#f6f7fa", "batteryHover": "#ffffff", "batteryLine": "#6b7080", "batteryInk": "#2a2d38",
    "batteryBolt": "#2a2d38", "levelUnknown": "#8d93a1", "levelLow": "#e0404f", "levelHalf": "#dd8f1f", "levelGood": "#1fae7c",
}


def mix(a, b, t):
    a, b = QColor(a), QColor(b)
    return QColor(
        round(a.red() + (b.red() - a.red()) * t),
        round(a.green() + (b.green() - a.green()) * t),
        round(a.blue() + (b.blue() - a.blue()) * t),
    ).name()


def scheme(seed, dark=True):
    color = QColor(seed)
    # Keep white text readable on custom accents.
    while color.lightness() > 5 and sum(k * (((v / 255 + .055) / 1.055) ** 2.4)
            for k, v in zip((.2126, .7152, .0722), color.getRgb()[:3])) > .18:
        color = color.darker(105)
    accent = color.name()
    ground = DARK if dark else LIGHT
    return {
        **ground,
        "grad0": accent,
        "grad1": accent,
        "grad2": accent,
        "primary": accent,
        "onPrimary": "#ffffff",
        "secondaryContainer": mix(ground["surfaceContainer"], accent, 0.2 if dark else 0.12),
        # Words in the colour of the accent, on a card or on a tint of the accent.
        "tint": color.lighter(135).name() if dark else color.darker(118).name(),
        "onSoft": "#ffffff" if dark else color.darker(150).name(),
    }


LOOKS = {"dark": "Тёмная", "light": "Светлая", "system": "Как в Windows"}

now = {}  # the roles in use, for everything that is painted by hand


def activate(roles):
    now.clear()
    now.update(roles)


def color(role):
    return QColor(now[role])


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
        path = UI / f"neon-switch-{state}-{tag if state == 'on' else QColor(c['trackOff']).name()[1:]}.png"
        if not path.exists():
            image = QImage(104, 60, QImage.Format.Format_ARGB32_Premultiplied)
            image.fill(Qt.GlobalColor.transparent)
            with QPainter(image) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setPen(Qt.PenStyle.NoPen)
                track = QRectF(2, 2, 100, 56)
                p.setBrush(qbrush_gradient(c, track) if state == "on" else QColor(c["trackOff"]))
                p.drawRoundedRect(track, 28, 28)
                x = 50 if state == "on" else 8
                p.setBrush(QColor(0, 0, 0, 50))
                p.drawEllipse(QRectF(x, 9, 44, 44))
                p.setBrush(QColor("#ffffff") if state == "on" else QColor(c["knobOff"]))
                p.drawEllipse(QRectF(x, 8, 44, 44))
            image.save(str(path))
        paths[state] = path.as_posix()
    return paths


def chevron_image(c):
    """The down chevron of combo boxes (QSS cannot draw one by itself)."""
    UI.mkdir(parents=True, exist_ok=True)
    path = UI / f"neon-chevron-{QColor(c['onSurfaceVariant']).name()[1:]}.png"
    if not path.exists():
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QPen

        image = QImage(40, 24, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        with QPainter(image) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor(c["onSurfaceVariant"]), 4.5)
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
    tint, strong = c["tint"], c["strong"]
    sw = switch_images(c)
    icons = icon_font()
    return f"""
* {{ font-family: "{FONT}"; }}
QWidget {{ color:{c['onSurface']}; font-size:13px; }}
QWidget#main {{ background:{c['surface']}; }}
QDialog, QMessageBox, QInputDialog, QColorDialog {{ background:{c['surfaceContainer']}; }}
QLabel#brand {{ font: 16px "{FONT}"; color:{c['onSurface']}; }}
QLabel#title {{ font: 22px "{FONT}"; color:{c['onSurface']}; }}
QLabel#heading {{ font: 13px "{FONT}"; color:{c['onSurface']}; }}
QLabel#sub, QLabel#muted {{ color:{c['onSurfaceVariant']}; font-size:12px; }}
QLabel#section {{ color:{c['onSurfaceVariant']}; font: 11px "{FONT}"; letter-spacing:1px; }}
QLabel#port {{ color:{c['good']}; background:{rgba(c['good'], 0.10)};
  border:1px solid {rgba(c['good'], 0.45)}; border-radius:12px; padding:4px 10px; }}
QLabel#port[offline="true"] {{ color:{c['onSurfaceVariant']}; background:{c['surfaceContainerHigh']}; border:1px solid {c['outlineVariant']}; }}
QLabel#badge {{ color:white; font: 12px "{FONT}"; background:{grad};
  border-radius:10px; padding:3px 10px; }}

QLabel#step {{ font: 12px "{FONT}"; color:{c['onSurfaceVariant']}; background:{c['surfaceContainerHigh']}; border-radius:14px; }}
QLabel#step[stage="now"] {{ background:{grad}; color:white; }}
QLabel#step[stage="done"] {{ background:{rgba(c['good'], 0.16)}; color:{c['good']}; }}
QLabel#heading[stage="later"] {{ color:{c['onSurfaceVariant']}; }}
QPushButton#tile {{ background:{c['surfaceContainer']}; border:1px solid {c['outlineVariant']}; border-radius:16px; padding:0; min-height:106px; }}
QPushButton#tile:hover, QPushButton#tile:focus {{ background:{c['surfaceContainerHigh']}; border-color:{a}; }}
QLabel#tileGlyph {{ font: 20px "{icons}"; color:{tint}; }}

QFrame#card {{ background:{c['surfaceContainer']}; border-radius:16px; border:1px solid {c['outlineVariant']}; }}
QFrame#tabbar {{ background:{c['surfaceContainer']}; border-radius:16px; border:1px solid {c['outlineVariant']}; }}
QFrame#segmented {{ background:{c['surfaceContainerLow']}; border-radius:14px; border:1px solid {c['outlineVariant']}; }}

QPushButton {{ background:{c['surfaceContainerHigh']}; color:{c['onSurface']}; border:none; border-radius:12px;
  padding:5px 12px; min-height:20px; }}
QPushButton:hover {{ background:{c['surfaceContainerHighest']}; }}
QPushButton:pressed {{ background:{c['pressed']}; }}
QPushButton:checked {{ background:{grad}; color:white; }}
QPushButton:disabled {{ color:{c['disabled']}; background:{c['surfaceContainerLow']}; }}
QFrame#prefLine {{background:{c['outlineVariant']};border:none;}}
QPushButton#prefNav {{background:transparent;color:{c['nav']};text-align:left;min-height:38px;max-height:38px;padding:0 12px;border-radius:10px;}}
QPushButton#prefNav:hover {{background:{c['surfaceContainerHigh']};color:{strong};}}
QPushButton#prefNav:checked {{background:{soft};color:{c['onSoft']};border:1px solid {rgba(a,0.42)};padding:0 11px;min-height:36px;max-height:36px;}}
QPushButton#prefReset {{background:transparent;color:{c['danger']};}}
QPushButton#prefReset:hover {{background:{c['dangerSoft']};}}
QPushButton#primary {{ background:{grad}; color:white; border-radius:12px; padding:7px 19px;
  font: 13px "{FONT}"; }}
QPushButton#primary:hover {{ background:{hover_grad}; }}
QPushButton#primary:pressed {{ background:{c['grad1']}; }}
QPushButton#primary:disabled {{ background:{c['surfaceContainerHigh']}; color:{c['disabled']}; }}
QPushButton#tonal {{ background:{soft}; color:{tint}; border:1px solid {rgba(a, 0.55)};
  border-radius:11px; padding:5px 12px; }}
QPushButton#tonal:hover {{ background:{rgba(a, 0.3)}; color:{c['onSoft']}; }}
QPushButton#tonal:disabled {{ background:{c['surfaceContainerLow']}; color:{c['disabled']}; border-color:{c['outlineVariant']}; }}
QPushButton#tonal[current="true"] {{ background:{grad}; color:white; }}
QPushButton#text, QPushButton#quiet {{ background:transparent; color:{tint}; padding:4px 8px; }}
QPushButton#text:hover, QPushButton#quiet:hover {{ background:{c['surfaceContainerHigh']}; color:{strong}; }}
QPushButton#glyph {{ font: bold 17px "{icons}"; background:{c['surfaceContainer']}; border:1px solid {c['outlineVariant']};
  border-radius:10px; padding:5px; min-width:18px; color:{c['onSurfaceVariant']}; }}
QPushButton#glyph:hover {{ background:{c['surfaceContainerHigh']}; color:{c['onSurface']}; }}
QPushButton#caption, QPushButton#captionClose {{
  background:transparent; color:{c['onSurface']}; border:none; border-radius:9px;
  padding:0; font: 11px "{icons}";
}}
QPushButton#caption:hover {{ background:{c['surfaceContainerHighest']}; }}
QPushButton#caption:pressed {{ background:{c['surfaceContainerHigh']}; }}
QPushButton#captionClose:hover {{ background:#c42b3b; color:white; }}
QPushButton#captionClose:pressed {{ background:#a52230; color:white; }}
QPushButton#tab {{ background:transparent; color:{c['onSurfaceVariant']}; border-radius:12px; padding:5px 13px;
  font: 13px "{FONT}"; }}
QPushButton#tab:hover {{ color:{c['onSurface']}; background:{c['surfaceContainerHigh']}; }}
QPushButton#tab:checked {{ background:{grad}; color:white; }}
QPushButton#segbtn {{ background:transparent; color:{c['onSurfaceVariant']}; border-radius:9px; padding:4px 10px; }}
QPushButton#segbtn:hover {{ color:{c['onSurface']}; background:{c['surfaceContainerHigh']}; }}
QPushButton#segbtn:checked {{ background:{c['surfaceContainerHighest']}; color:{c['onSoft']}; border:1px solid {rgba(a, 0.7)}; }}
QPushButton#chip, QPushButton#small, QPushButton#segment {{ background:transparent; color:{c['onSurface']};
  border:1.5px solid {c['surfaceContainerHighest']}; border-radius:10px; padding:3px 9px; }}
QPushButton#chip:hover, QPushButton#small:hover, QPushButton#segment:hover {{ border-color:{rgba(a, 0.8)}; color:{strong}; }}
QPushButton#chip:checked, QPushButton#segment:checked {{ background:{rgba(a, 0.16)}; border:1.5px solid {a}; color:{c['onSoft']}; }}
QPushButton#key {{ background:{c['surfaceContainerHigh']}; border-radius:8px; padding:4px 6px; min-width:40px; }}
QPushButton#key:hover {{ background:{c['surfaceContainerHighest']}; }}
QPushButton#key:checked {{ background:{grad}; color:white; }}

QSlider {{ }}
QSlider::groove:horizontal {{ height:6px; background:{c['surfaceContainerHighest']}; border-radius:3px; }}
QSlider::sub-page:horizontal {{ background:{grad}; border-radius:3px; }}
QSlider::handle:horizontal {{ background:white; width:22px; height:22px; margin:-8px 0; border-radius:11px; }}
QProgressBar {{ min-height:8px; max-height:8px; background:{c['surfaceContainerHighest']}; border:none; border-radius:4px; color:transparent; }}
QProgressBar::chunk {{ background:{grad}; border-radius:4px; }}
QCheckBox {{ spacing:7px; color:{c['onSurface']}; font-size:12px; }}
QCheckBox::indicator {{ width:38px; height:22px; }}
QCheckBox::indicator:unchecked {{ image:url({sw['off']}); }}
QCheckBox::indicator:checked {{ image:url({sw['on']}); }}
QLineEdit, QComboBox, QKeySequenceEdit {{ background:{c['surfaceContainerLow']}; color:{c['onSurface']}; border:1px solid {c['outlineVariant']};
  border-radius:10px; padding:5px 9px; selection-background-color:{a}; }}
QLineEdit:focus, QComboBox:focus, QKeySequenceEdit:focus, QComboBox:on {{ border:1px solid {a}; }}
QLineEdit:hover, QComboBox:hover {{ border:1px solid {c['fieldHover']}; }}
QComboBox::drop-down {{ border:none; width:30px; subcontrol-origin:padding; subcontrol-position:center right; }}
QComboBox::down-arrow {{ image:url({chevron_image(c)}); width:14px; height:9px; margin-right:12px; }}
QComboBox QAbstractItemView {{ background:{c['surfaceContainerHigh']}; color:{c['onSurface']}; selection-background-color:{a};
  border:1px solid {c['outlineVariant']}; border-radius:10px; padding:4px; outline:0; }}
QListWidget {{ background:transparent; border:none; outline:0; color:{c['onSurface']}; }}
QListWidget::item {{ border-radius:9px; padding:4px 9px; margin:1px 0; }}
QListWidget::item:selected {{ background:{grad}; color:white; }}
QListWidget::item:hover:!selected:!disabled {{ background:{c['surfaceContainerHigh']}; }}
QMenu {{ background:{c['surfaceContainerHigh']}; border:1px solid {c['outlineVariant']}; border-radius:14px; padding:6px; }}
QMenu::item {{ padding:8px 18px; border-radius:9px; }}
QMenu::item:selected {{ background:{grad}; color:white; }}
QMenu::separator {{ height:1px; background:{c['outlineVariant']}; margin:4px 8px; }}
QToolTip {{ color:{c['onSurface']}; background:{c['surfaceContainerHigh']}; border:1px solid {c['outlineVariant']}; padding:6px 9px; }}
QSpinBox {{ background:{c['field']}; color:{c['onSurface']}; border:1px solid {c['fieldLine']}; border-radius:7px; }}
QPushButton#tool {{ background:transparent; color:{c['tool']}; border:none; border-radius:8px; padding:2px; font: bold 13px "{icons}"; }}
QPushButton#tool:hover {{ background:{c['surfaceContainerHigh']}; }}
QPushButton#tool:disabled {{ background:transparent; color:{c['toolOff']}; }}
QPushButton#seed {{ border:2px solid transparent; border-radius:11px; min-height:30px; padding:0; }}
QPushButton#seed:hover {{ border-color:{c['swatchHover']}; }}
QPushButton#seed:checked {{ border-color:{c['onSurface']}; }}
QPushButton#paint {{ border:1px solid {rgba(c['onSurface'], 0.08)}; border-radius:9px; padding:0; }}
QPushButton#paint:hover {{ border:2px solid {c['onSurface']}; }}
QScrollArea {{ border:0; background:transparent; }}
QScrollBar:vertical {{ width:6px; background:transparent; margin:4px 0; }}
QScrollBar::handle:vertical {{ background:{c['surfaceContainerHighest']}; border-radius:3px; min-height:30px; }}
QScrollBar::handle:vertical:hover {{ background:{a}; }}
QScrollBar:horizontal {{ height:6px; background:transparent; margin:0 4px; }}
QScrollBar::handle:horizontal {{ background:{c['surfaceContainerHighest']}; border-radius:3px; min-width:30px; }}
QScrollBar::handle:horizontal:hover {{ background:{a}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
"""


activate(scheme(DEFAULT_SEED))
