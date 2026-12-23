"""Floating cards and their soft shadows. Drawn with plain Qt: no per-frame
refraction, so numpy is not needed (it is loaded only for sound effects)."""

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame

import theme


REGULAR, CLEAR = "regular", "clear"


# -- widget --------------------------------------------------------------------
class GlassPanel(QFrame):
    """A floating solid card."""

    def __init__(self, host, radius=22, variant=None):
        super().__init__()
        self.host = host
        self.radius = radius
        self.variant = variant or REGULAR
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        host.glass.append(self)

    def paintEvent(self, event):
        """A solid floating card (the neon theme has no glass): a plain fill,
        a hairline edge and a faint light catching the top rim."""
        w, h = self.width(), self.height()
        if w < 8 or h < 8:
            return
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
            fill = theme.color("surfaceContainer")
            if self.variant is CLEAR:
                fill.setAlpha(238)
            p.fillPath(path, fill)
            p.setPen(QPen(theme.color("outlineVariant"), 1))
            p.drawPath(path)
            rim = QLinearGradient(0, 0, 0, min(h, 2 * self.radius))
            rim.setColorAt(0, theme.color("rim"))
            rim.setColorAt(1, Qt.GlobalColor.transparent)
            p.fillPath(path, rim)


def shadow_shapes(host):
    """Where every visible card of the window is: (x, y, w, h, radius)."""
    panels = [(panel, panel.radius) for panel in host.glass]
    panels += [(f, 22) for f in host.findChildren(QFrame) if f.objectName() in ("card", "tabbar")]
    shapes = []
    for panel, radius in panels:
        if panel.isVisible():
            top = panel.mapTo(host, QPoint(0, 0))
            shapes.append((top.x(), top.y(), panel.width(), panel.height(), radius))
    return shapes


def paint_shadows(painter, shapes):
    """Soft drop shadows, so every card seems to hover over the backdrop."""
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(theme.color("shadow"))
    for x, y, w, h, radius in shapes:
        rect = QRectF(x, y + 8, w, h)
        for i in range(7, 0, -1):
            spread = i * 2.6
            painter.drawRoundedRect(
                rect.adjusted(-spread, -spread * 0.5, spread, spread),
                radius + spread,
                radius + spread,
            )
