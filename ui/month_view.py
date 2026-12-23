"""Vista mensile."""
from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QMenu, QToolTip, QWidget

from models import GIORNI, assign_lanes, fmt_day, fmt_when, monday, today
from ui.theme import (ACCENT, BG, FAINT, LINE, MUTED, RAISED, SURFACE, TEXT, draw_chip, font_px, mix,
                      pixmap, visible)


class EventCanvas(QWidget):
    """Base delle viste disegnate: clic, trascinamento e suggerimenti."""
    open_event = Signal(object)
    new_at = Signal(object, object, int)   # giorno, minuto (None = tutto il giorno), durata
    moved = Signal(object, object)         # evento originale, evento spostato
    dragging = Signal(object)              # posizione del mouse, per scorrere la griglia

    def __init__(self, store):
        super().__init__()
        self.store = store
        self.hits = []                # (rettangolo, evento) dell'ultimo disegno
        self.hover = None
        self.press = None             # (posizione, evento o None, modalità)
        self.drag = None              # anteprima dell'evento trascinato
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    # Le viste definiscono come il movimento del mouse cambia l'evento
    def drag_mode(self, pos, ev):
        return "move"

    def dragged(self, ev, mode, start, pos):
        """Spostamento di giorni interi, valido per il mese e le barre."""
        a, b = self.day_at(start), self.day_at(pos)
        if not a or not b:
            return self.drag or ev
        d = timedelta(days=(b - a).days)
        return replace(ev, start=ev.start + d, end=ev.end + d)

    def day_at(self, pos):
        return None

    def shown_events(self, start, end):
        """Eventi da disegnare: quello trascinato appare già nella nuova posizione."""
        events = self.store.events(start, end)
        if self.drag:
            events = [e for e in events if (e.calendar_id, e.id) != (self.drag.calendar_id, self.drag.id)]
            events.append(self.drag)
        return events

    def event_at(self, pos):
        return next((ev for r, ev in reversed(self.hits) if r.contains(pos)), None)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            ev = self.event_at(e.position())
            self.press = (e.position(), ev, self.drag_mode(e.position(), ev) if ev else "new")

    def mouseMoveEvent(self, e):
        pos = e.position()
        if self.press and e.buttons() & Qt.MouseButton.LeftButton:
            start, ev, mode = self.press
            if ev and (self.drag or (pos - start).manhattanLength() > 7) and self.store.can_edit(ev):
                self.drag = self.hover = self.dragged(ev, mode, start, pos)
                self.setCursor(Qt.CursorShape.SizeVerCursor if mode == "resize"
                               else Qt.CursorShape.ClosedHandCursor)
                self.dragging.emit(pos)
                self.update()
            return
        ev = self.event_at(pos)
        self.setCursor(Qt.CursorShape.ArrowCursor if not ev else
                       Qt.CursorShape.SizeVerCursor
                       if self.drag_mode(pos, ev) == "resize" and self.store.can_edit(ev)
                       else Qt.CursorShape.PointingHandCursor)
        if ev is not self.hover:
            self.hover = ev
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        press, drag = self.press, self.drag
        self.cancel_drag()
        if not press or not press[1]:
            return
        if drag:
            if (drag.start, drag.end) != (press[1].start, press[1].end):
                self.moved.emit(press[1], drag)
        elif self.event_at(e.position()) is press[1] or (press[0] - e.position()).manhattanLength() <= 7:
            self.open_event.emit(press[1])

    def cancel_drag(self):
        self.press = self.drag = self.hover = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.press:
            self.cancel_drag()
        else:
            super().keyPressEvent(e)

    def leaveEvent(self, _):
        if not self.press:
            self.hover = None
            self.update()

    def event(self, e):
        if e.type() == QEvent.Type.ToolTip:
            if ev := self.event_at(QPointF(e.pos())):
                parts = [ev.title, fmt_when(ev)] + ([ev.location] if ev.location else [])
                QToolTip.showText(e.globalPos(), "\n".join(parts), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)


class MonthView(EventCanvas):
    HEAD, DAY_H, ROW = 34, 32, 23

    def __init__(self, store):
        super().__init__(store)
        self.first = today().replace(day=1)
        self.more = []                # (rettangolo, giorno) delle scritte «altri N»

    def set_date(self, d: date):
        self.first = d.replace(day=1)
        self.update()

    def range(self):
        start = monday(self.first)
        return start, start + timedelta(days=self.weeks() * 7)

    def weeks(self):
        nxt = (self.first + timedelta(days=32)).replace(day=1)
        return ((nxt - timedelta(days=1)) - monday(self.first)).days // 7 + 1

    def day_at(self, pos):
        rows = self.weeks()
        col = int(pos.x() // (self.width() / 7))
        row = int((pos.y() - self.HEAD) // ((self.height() - self.HEAD) / rows))
        if pos.y() >= self.HEAD and 0 <= col < 7 and 0 <= row < rows:
            return monday(self.first) + timedelta(days=row * 7 + col)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hits, self.more = [], []
        start, end = self.range()
        rows = self.weeks()
        w, h = self.width() / 7, (self.height() - self.HEAD) / rows
        center = Qt.AlignmentFlag.AlignCenter
        for i, g in enumerate(GIORNI):
            p.setFont(font_px(self, 12))
            p.setPen(MUTED if i < 5 else FAINT)
            p.drawText(QRectF(i * w, 0, w, self.HEAD), center, g[:3].capitalize())
        events = self.shown_events(start, end)
        for row in range(rows):
            y = self.HEAD + row * h
            week = start + timedelta(days=row * 7)
            for col in range(7):
                d = week + timedelta(days=col)
                cell = QRectF(col * w, y, w, h)
                inside = d.month == self.first.month
                p.fillRect(cell, mix(BG, SURFACE, .75) if inside and col < 5
                           else mix(BG, SURFACE, .35) if inside else BG)
                p.setPen(LINE)
                p.drawLine(cell.topLeft(), cell.topRight())
                if col:
                    p.drawLine(cell.topLeft(), cell.bottomLeft())
                badge = QRectF(cell.x() + 6, y + 4, 25, 25)
                if d == today():
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(ACCENT)
                    p.drawEllipse(badge)
                p.setFont(font_px(self, 13, d == today()))
                p.setPen(Qt.GlobalColor.white if d == today() else TEXT if inside else FAINT)
                p.drawText(badge, center, str(d.day))

            placed = assign_lanes(events, week, 7)
            slots = max(1, int((h - self.DAY_H - 3) // self.ROW))
            count = [0] * 7
            for _ev, lane, a, b in placed:
                for c in range(a, b + 1):
                    count[c] = max(count[c], lane + 1)
            hidden = [0] * 7
            p.setFont(font_px(self, 12))
            for ev, lane, a, b in placed:
                # Se una colonna trabocca, l'ultima riga resta per «altri N»
                limit = min(slots if count[c] <= slots else slots - 1 for c in range(a, b + 1))
                if lane >= limit:
                    for c in range(a, b + 1):
                        hidden[c] += 1
                    continue
                r = QRectF(a * w + 5, y + self.DAY_H + lane * self.ROW, (b - a + 1) * w - 10, self.ROW - 3)
                self.hits.append((r, ev))
                hover = ev is self.hover
                if ev.is_bar:
                    prefix = "" if ev.all_day or ev.first_day < week else f"{ev.start:%H:%M} "
                    draw_chip(p, r, self.store.color(ev), prefix + ev.title, hover,
                              cut_left=ev.first_day < week)
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                    if hover:
                        p.setBrush(RAISED)
                        p.drawRoundedRect(r, 5, 5)
                    p.setBrush(visible(self.store.color(ev)))
                    p.drawEllipse(QPointF(r.x() + 7, r.center().y()), 3.6, 3.6)
                    p.setPen(MUTED)
                    p.drawText(r.adjusted(16, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, f"{ev.start:%H:%M}")
                    tw = p.fontMetrics().horizontalAdvance("00:00") + 22
                    p.setPen(TEXT)
                    tr = r.adjusted(tw, 0, -2, 0)
                    p.drawText(tr, Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
                        ev.title, Qt.TextElideMode.ElideRight, int(tr.width())))
            for c in range(7):
                if hidden[c]:
                    r = QRectF(c * w + 5, y + self.DAY_H + (slots - 1) * self.ROW, w - 10, self.ROW - 3)
                    p.setPen(MUTED)
                    total = sum(a <= c <= b for _e, _l, a, b in placed)
                    text = (f"{total} eventi" if hidden[c] == total else
                            "un altro" if hidden[c] == 1 else f"altri {hidden[c]}")
                    p.drawText(r.adjusted(9, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, text)
                    self.more.append((r, week + timedelta(days=c)))

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.drag:
            for r, d in self.more:
                if r.contains(e.position()):
                    self.cancel_drag()
                    return self._day_menu(d, e.globalPosition().toPoint())
        super().mouseReleaseEvent(e)

    def _day_menu(self, d, where):
        """Elenco completo di un giorno troppo pieno per la sua casella."""
        menu = QMenu(self)
        menu.addAction(fmt_day(d).capitalize()).setEnabled(False)
        menu.addSeparator()
        for ev in self.store.events(d, d + timedelta(days=1)):
            label = ev.title if ev.is_bar else f"{ev.start:%H:%M}  {ev.title}"
            act = menu.addAction(self._dot(ev), label.replace("&", "&&")[:70])
            act.triggered.connect(lambda _=False, x=ev: self.open_event.emit(x))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(where)

    def _dot(self, ev):
        pm = pixmap("", size=14)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(visible(self.store.color(ev)))
        p.drawEllipse(QRectF(3, 3, 8, 8))
        p.end()
        return pm

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and not self.event_at(e.position()):
            if (d := self.day_at(e.position())) and not any(r.contains(e.position()) for r, _ in self.more):
                self.new_at.emit(d, 9 * 60, 60)
