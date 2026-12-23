"""Colori, icone disegnate a mano e piccoli elementi grafici condivisi."""
import tempfile
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGraphicsOpacityEffect, QLabel, QSizePolicy

BG = QColor("#12141c")
SURFACE = QColor("#191c27")
RAISED = QColor("#222636")
LINE = QColor("#282c3d")
TEXT = QColor("#e9ebf5")
MUTED = QColor("#969cb5")
FAINT = QColor("#626880")
ACCENT = QColor("#6d7cff")
NOW = QColor("#ff6b7a")

_tmp = None   # cartella temporanea per le frecce usate dal foglio di stile


def mix(a, b, t) -> QColor:
    """Colore intermedio tra a (t=0) e b (t=1)."""
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * t) for x, y in
                    zip((a.red(), a.green(), a.blue()), (b.red(), b.green(), b.blue()))))


def visible(color) -> QColor:
    """Schiarisce i colori troppo scuri per lo sfondo dell'app."""
    c = QColor(color)
    return c if c.lightnessF() > .42 else mix(c, "#ffffff", .35)


def pixmap(name, color=TEXT, size=18) -> QPixmap:
    scale = 3
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * scale / 18, size * scale / 18)
    p.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    lines = {"left": [(11, 4.5), (6.5, 9), (11, 13.5)], "right": [(7, 4.5), (11.5, 9), (7, 13.5)],
             "down": [(4.5, 7), (9, 11.5), (13.5, 7)], "up": [(4.5, 11.5), (9, 7), (13.5, 11.5)],
             "check": [(4.5, 9.3), (7.8, 12.5), (13.5, 6)]}
    if name in lines:
        p.drawPolyline([QPointF(*xy) for xy in lines[name]])
    elif name == "plus":
        p.drawLine(QPointF(9, 4), QPointF(9, 14))
        p.drawLine(QPointF(4, 9), QPointF(14, 9))
    elif name == "close":
        p.drawLine(QPointF(5, 5), QPointF(13, 13))
        p.drawLine(QPointF(13, 5), QPointF(5, 13))
    elif name == "refresh":
        p.drawArc(QRectF(3.5, 3.5, 11, 11), 50 * 16, 285 * 16)
        p.drawPolyline([QPointF(12.9, 1.9), QPointF(12.7, 5), QPointF(9.6, 4.9)])
    elif name == "search":
        p.drawEllipse(QPointF(8, 8), 4.4, 4.4)
        p.drawLine(QPointF(11.4, 11.4), QPointF(14.6, 14.6))
    elif name == "clock":
        p.drawEllipse(QPointF(9, 9), 6, 6)
        p.drawPolyline([QPointF(9, 5.6), QPointF(9, 9), QPointF(11.4, 10.6)])
    elif name == "video":
        p.drawRoundedRect(QRectF(2.6, 5, 8.6, 8), 1.8, 1.8)
        p.drawPolyline([QPointF(11.4, 8.4), QPointF(15.2, 6), QPointF(15.2, 12), QPointF(11.4, 9.6)])
    elif name == "dots":
        p.setBrush(QColor(color))
        p.setPen(Qt.PenStyle.NoPen)
        for x in (4, 9, 14):
            p.drawEllipse(QPointF(x, 9), 1.4, 1.4)
    elif name == "gear":
        p.drawEllipse(QPointF(9, 9), 4.6, 4.6)
        p.drawEllipse(QPointF(9, 9), 1.3, 1.3)
        p.translate(9, 9)
        for _ in range(8):
            p.drawLine(QPointF(0, -5.2), QPointF(0, -7))
            p.rotate(45)
    p.end()
    pm.setDevicePixelRatio(scale)
    return pm


def icon(name, color=TEXT) -> QIcon:
    return QIcon(pixmap(name, color))


def app_icon() -> QIcon:
    return QIcon(str(Path(__file__).resolve().parent.parent / "levante.png"))


def apply_theme(app):
    global _tmp
    app.setStyle("Fusion")
    pal = QPalette()
    R = QPalette.ColorRole
    for role, col in {R.Window: BG, R.Base: SURFACE, R.AlternateBase: RAISED, R.Button: RAISED,
                      R.WindowText: TEXT, R.Text: TEXT, R.ButtonText: TEXT, R.ToolTipBase: RAISED,
                      R.ToolTipText: TEXT, R.PlaceholderText: FAINT, R.Highlight: ACCENT,
                      R.HighlightedText: QColor("white"), R.Link: ACCENT}.items():
        pal.setColor(role, col)
    for role in (R.WindowText, R.Text, R.ButtonText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, MUTED)
    app.setPalette(pal)
    # Il foglio di stile accetta frecce solo come file: si disegnano al volo
    _tmp = tempfile.TemporaryDirectory(prefix="gcal-app-")
    for name in ("down", "up", "check"):
        pm = pixmap(name, TEXT if name == "check" else MUTED, 12)
        pm.setDevicePixelRatio(1)
        pm.save(f"{_tmp.name}/{name}.png")
    qss = (Path(__file__).resolve().parent.parent / "styles.qss").read_text("utf-8")
    app.setStyleSheet(qss.replace("@ICONE@", _tmp.name))
    app.setWindowIcon(app_icon())


def font_px(widget, px, bold=False) -> QFont:
    f = QFont(widget.font())
    f.setPixelSize(px)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


def draw_chip(p, rect: QRectF, color, text, hover=False, radius=5, cut_left=False, cut_right=False):
    """Barra di un evento: fondo tenue, filo laterale nel colore del calendario."""
    c = visible(color)
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.save()
    p.setClipPath(path, Qt.ClipOperation.IntersectClip)
    p.fillRect(rect, mix(BG, c, .48 if hover else .34))
    if not cut_left:
        p.fillRect(QRectF(rect.x(), rect.y(), 3.5, rect.height()), c)
    p.restore()
    r = rect.adjusted(9, 0, -5, 0)
    p.setPen(TEXT)
    p.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
               p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(r.width())))


class ColorCheck(QAbstractButton):
    """Casella di spunta colorata, usata per i calendari e nel dialogo."""

    def __init__(self, text, color=ACCENT, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.color = visible(color)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def sizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 44, 32)

    def minimumSizeHint(self):
        return QSize(60, 32)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self.hasFocus():
            p.setPen(QPen(ACCENT, 1) if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(RAISED)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 7, 7)
        box = QRectF(8, self.height() / 2 - 8, 16, 16)
        p.setPen(QPen(self.color, 1.6))
        p.setBrush(self.color if self.isChecked() else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(box.adjusted(.8, .8, -.8, -.8), 4.5, 4.5)
        if self.isChecked():
            dark = self.color.lightnessF() > .5
            p.drawPixmap(box.toRect(), pixmap("check", BG if dark else "white", 16))
        p.setPen(TEXT if self.isChecked() and self.isEnabled() else MUTED)
        w = self.width() - 40
        p.drawText(QRectF(33, 0, w, self.height()), Qt.AlignmentFlag.AlignVCenter,
                   p.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, w))


def crossfade(widget):
    """Dissolvenza: una foto della vista precedente svanisce sopra la nuova."""
    if not widget.isVisible():
        return
    for old in widget.findChildren(QLabel, "dissolvenza"):
        old.hide()
        old.deleteLater()
    shot = QLabel(widget, objectName="dissolvenza")
    shot.setPixmap(widget.grab())
    shot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    shot.setGeometry(widget.rect())
    effect = QGraphicsOpacityEffect(shot)
    shot.setGraphicsEffect(effect)
    shot.show()
    shot.raise_()
    anim = QPropertyAnimation(effect, b"opacity", shot, duration=190)
    anim.setStartValue(1.0)
    anim.setEndValue(0.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(shot.deleteLater)
    anim.start()
