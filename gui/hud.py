"""Deep Space HUD: grid backdrop, cut-corner glass panels and the reactor core."""
import math

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QWidget

HUD_THEME = "Deep Space HUD"
PANELS = {"infoCard", "hudHeaderCard", "commandDock", "sidebar"}
_state = {"on": True, "accent": "#22E4FF"}


def set_theme(name: str, accent: str):
    _state.update(on=name == HUD_THEME, accent=accent)


def _c(color, alpha):
    q = QColor(color)
    q.setAlpha(max(0, min(255, int(alpha))))
    return q


class HudBackground(QWidget):
    """Root widget: deep-space glow plus a faint targeting grid."""

    def paintEvent(self, event):
        if not _state["on"]:
            return
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor("#03060D"))
        glow = QRadialGradient(QPointF(w * 0.55, h * 0.3), max(w, h) * 0.75)
        glow.setColorAt(0, QColor("#0B2138"))
        glow.setColorAt(1, QColor(3, 6, 13, 0))
        p.fillRect(self.rect(), glow)
        p.setPen(QPen(_c(_state["accent"], 14), 1))
        for x in range(0, w, 44):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 44):
            p.drawLine(0, y, w, y)


class PanelSkin(QObject):
    """App-wide filter that repaints plain card frames as cut-corner HUD panels."""

    def eventFilter(self, obj, event):
        # type() check keeps custom-painted subclasses (hologram stage) untouched
        if (event.type() != QEvent.Type.Paint or not _state["on"]
                or type(obj) is not QFrame or obj.objectName() not in PANELS):
            return False
        p = QPainter(obj)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(obj.rect()).adjusted(1, 1, -1, -1)
        k = min(16.0, r.height() / 3)
        shape = QPainterPath(QPointF(r.left() + k, r.top()))
        for x, y in ((r.right(), r.top()), (r.right(), r.bottom() - k),
                     (r.right() - k, r.bottom()), (r.left(), r.bottom()),
                     (r.left(), r.top() + k)):
            shape.lineTo(x, y)
        shape.closeSubpath()
        fill = QLinearGradient(r.topLeft(), r.bottomRight())
        fill.setColorAt(0, QColor(14, 34, 56, 215))
        fill.setColorAt(1, QColor(5, 12, 24, 225))
        p.fillPath(shape, fill)
        accent = _state["accent"]
        p.setPen(QPen(_c(accent, 70), 1))
        p.drawPath(shape)
        # light strip on the top edge, with a soft halo
        a = QPointF(r.left() + k, r.top() + 1)
        b = QPointF(r.left() + k + min(90.0, r.width() * 0.4), r.top() + 1)
        for width, alpha in ((7, 35), (2, 255)):
            p.setPen(QPen(_c(accent, alpha), width))
            p.drawLine(a, b)
        p.end()
        return True


def paint_reactor(p, cx, cy, r, accent, energy, spin, bands):
    """Counter-rotating segmented rings, tick scale, audio spokes and pulsing core."""
    p.setPen(Qt.PenStyle.NoPen)
    aura = QRadialGradient(QPointF(cx, cy), r * 1.35)
    aura.setColorAt(0, _c(accent, 90 + energy * 120))
    aura.setColorAt(1, _c(accent, 0))
    p.setBrush(aura)
    p.drawEllipse(QPointF(cx, cy), r * 1.35, r * 1.35)
    p.setBrush(Qt.BrushStyle.NoBrush)

    def ring(radius, segments, span, angle, color, width):
        pen = QPen(color, max(1.0, width))
        pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        p.setPen(pen)
        rect = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        for i in range(segments):
            p.drawArc(rect, int((angle + i * 360 / segments) * 16), int(span * 16))

    ring(r, 3, 96, spin, _c(accent, 230), r * 0.025)
    ring(r * 0.88, 36, 4, -spin * 0.6, _c(accent, 120), r * 0.07)
    ring(r * 0.72, 1, 70, spin * 2.2, QColor("#FFB02E"), r * 0.035)
    ring(r * 0.72, 1, 360, 0, _c(accent, 45), 1)
    ring(r * 0.46, 6, 42, -spin * 1.4, _c(accent, 200), r * 0.08)

    for i in range(60):
        a = math.radians(i * 6)
        level = bands[i % len(bands)] if bands else 0.0
        inner, outer = r * 0.54, r * (0.57 + 0.12 * level)
        p.setPen(QPen(_c(accent, 90 + 160 * level), 1.4))
        p.drawLine(QPointF(cx + inner * math.cos(a), cy + inner * math.sin(a)),
                   QPointF(cx + outer * math.cos(a), cy + outer * math.sin(a)))

    core_r = r * (0.26 + 0.09 * energy)
    core = QRadialGradient(QPointF(cx, cy), core_r)
    core.setColorAt(0, QColor("#FFFFFF"))
    core.setColorAt(0.4, _c(accent, 240))
    core.setColorAt(1, _c(accent, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(core)
    p.drawEllipse(QPointF(cx, cy), core_r, core_r)


EXTRA_QSS = """
QFrame#infoCard, QFrame#hudHeaderCard, QFrame#commandDock, QFrame#sidebar { background: transparent; border: none; }
QWidget { font-family: "Bahnschrift"; }
QLabel#brandTitle { color: #22E4FF; font-size: 17px; letter-spacing: 1px; }
QLabel#greeting { font-size: 22px; letter-spacing: 2px; }
QPushButton#navButton { background: transparent; border: none; border-left: 3px solid transparent;
    border-radius: 0; text-align: left; padding-left: 18px; letter-spacing: 2px; color: #7F9BB8; }
QPushButton#navButton:hover { color: #FFFFFF; background: rgba(34,228,255,18); }
QPushButton#navButton[active="true"] { color: #22E4FF; border-left: 3px solid #22E4FF;
    background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 rgba(34,228,255,60), stop:1 rgba(34,228,255,0)); }
QPushButton { border-radius: 2px; }
QLineEdit#dockInput { background: rgba(2,8,18,200); border: 1px solid #1C4560; border-radius: 0;
    font-family: "Consolas"; }
QLineEdit#dockInput:focus { border: 1px solid #22E4FF; }
QLabel#hudPill, QLabel#hudAccentPill { border-radius: 0; font-family: "Consolas"; }
QTextBrowser#conversation { background: rgba(4,11,22,190); border: 1px solid #12324A; border-radius: 0; }
"""
