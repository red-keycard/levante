"""Vista settimanale: intestazione con gli eventi lunghi e griglia oraria."""
from dataclasses import replace
from datetime import timedelta

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QScrollArea, QVBoxLayout, QWidget

from models import GIORNI, assign_columns, assign_lanes, midnight, monday, now, today
from ui.month_view import EventCanvas
from ui.theme import (ACCENT, BG, FAINT, LINE, MUTED, NOW, SURFACE, TEXT, draw_chip, font_px, mix, visible)

GUTTER = 58      # spazio per le ore
SCROLLBAR = 12   # la barra è sempre visibile: le colonne restano allineate


class WeekHeader(EventCanvas):
    TOP, ROW, MAX = 62, 23, 5

    def __init__(self, store):
        super().__init__(store)
        self.week = monday(today())
        self.placed = []
        self.reload()

    def reload(self):
        self._place()
        lanes = max((l + 1 for _e, l, _a, _b in self.placed), default=0)
        self.setFixedHeight(self.TOP + min(lanes, self.MAX) * self.ROW + 6)
        self.update()

    def _place(self):
        events = [e for e in self.shown_events(self.week, self.week + timedelta(days=7)) if e.is_bar]
        self.placed = assign_lanes(events, self.week, 7)

    def day_at(self, pos):
        col = int((pos.x() - GUTTER) // ((self.width() - GUTTER - SCROLLBAR) / 7))
        return self.week + timedelta(days=min(max(col, 0), 6))

    def paintEvent(self, _):
        if self.drag:
            self._place()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hits = []
        w = (self.width() - GUTTER - SCROLLBAR) / 7
        for i in range(7):
            d = self.week + timedelta(days=i)
            x = GUTTER + i * w
            p.setFont(font_px(self, 12))
            p.setPen(ACCENT if d == today() else MUTED if i < 5 else FAINT)
            p.drawText(QRectF(x, 4, w, 18), Qt.AlignmentFlag.AlignCenter, GIORNI[i][:3].capitalize())
            badge = QRectF(x + w / 2 - 16, 24, 32, 32)
            if d == today():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(ACCENT)
                p.drawEllipse(badge)
            p.setFont(font_px(self, 18, d == today()))
            p.setPen(Qt.GlobalColor.white if d == today() else TEXT)
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(d.day))
        p.setFont(font_px(self, 12))
        hidden = 0
        for ev, lane, a, b in self.placed:
            if lane >= self.MAX:
                hidden += 1
                continue
            r = QRectF(GUTTER + a * w + 2, self.TOP + lane * self.ROW, (b - a + 1) * w - 5, self.ROW - 3)
            self.hits.append((r, ev))
            draw_chip(p, r, self.store.color(ev), ev.title, ev is self.hover, cut_left=ev.first_day < self.week)
        if hidden:
            p.setPen(MUTED)
            p.drawText(QRectF(0, self.TOP + (self.MAX - 1) * self.ROW, GUTTER - 8, self.ROW),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"+{hidden}")
        p.setPen(LINE)
        p.drawLine(0, self.height() - 1, self.width(), self.height() - 1)

    def mouseDoubleClickEvent(self, e):
        w = (self.width() - GUTTER - SCROLLBAR) / 7
        col = int((e.position().x() - GUTTER) // w)
        if e.button() == Qt.MouseButton.LeftButton and 0 <= col < 7 and not self.event_at(e.position()):
            self.new_at.emit(self.week + timedelta(days=col), None, 0)


class WeekGrid(EventCanvas):
    HOUR = 54

    def __init__(self, store):
        super().__init__(store)
        self.week = monday(today())
        self.span = None              # (giorno, inizio, fine) di un nuovo evento disegnato col mouse
        self.setFixedHeight(self.HOUR * 24 + 1)
        self.timer = QTimer(self, interval=30_000)   # riga dell'ora corrente
        self.timer.timeout.connect(self.update)
        self.timer.start()

    def day_at(self, pos):
        col = int((pos.x() - GUTTER) // ((self.width() - GUTTER) / 7))
        return self.week + timedelta(days=min(max(col, 0), 6))

    def _minute(self, y, step):
        return min(max(int(y / self.HOUR * 60 // step) * step, 0), 1440)

    def drag_mode(self, pos, ev):
        r = next((r for r, x in reversed(self.hits) if x is ev), None)
        return "resize" if r and r.height() > 18 and pos.y() > r.bottom() - 7 else "move"

    def dragged(self, ev, mode, start, pos):
        """Movimenti a scatti di 15 minuti, senza uscire dalla giornata."""
        steps = round((pos.y() - start.y()) / self.HOUR * 4) * 15
        begin = ev.start.hour * 60 + ev.start.minute
        length = max(int((ev.end - ev.start).total_seconds() // 60), 0)
        if mode == "resize":
            stop = min(max(begin + length + steps, begin + 15), 1440)
            return replace(ev, end=self._at(ev.first_day, stop))
        begin = min(max(begin + steps, 0), max(1440 - length, 0))
        day = ev.first_day + timedelta(days=(self.day_at(pos) - self.day_at(start)).days)
        first = self._at(day, begin)
        return replace(ev, start=first, end=first + timedelta(minutes=length))

    @staticmethod
    def _at(day, minute):
        return midnight(day) + timedelta(minutes=minute)

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        # Trascinando su uno spazio vuoto si disegna un nuovo evento
        if self.press and self.press[2] == "new" and e.buttons() & Qt.MouseButton.LeftButton:
            start, pos = self.press[0], e.position()
            if start.x() > GUTTER and (self.span or abs(pos.y() - start.y()) > 9):
                a, b = sorted((self._minute(start.y(), 15), self._minute(pos.y(), 15)))
                self.span = (self.day_at(start), a, min(max(b, a + 15), 1440))
                self.dragging.emit(pos)
                self.update()

    def mouseReleaseEvent(self, e):
        span = self.span
        super().mouseReleaseEvent(e)
        if span and e.button() == Qt.MouseButton.LeftButton:
            self.new_at.emit(span[0], span[1], span[2] - span[1])

    def cancel_drag(self):
        self.span = None
        super().cancel_drag()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.hits = []
        w, hh = (self.width() - GUTTER) / 7, self.HOUR
        p.fillRect(QRectF(GUTTER, 0, w * 5, self.height()), mix(BG, SURFACE, .75))
        p.fillRect(QRectF(GUTTER + w * 5, 0, w * 2, self.height()), mix(BG, SURFACE, .35))
        idx = (today() - self.week).days
        if 0 <= idx < 7:
            p.fillRect(QRectF(GUTTER + idx * w, 0, w, self.height()), mix(SURFACE, ACCENT, .06))
        p.setFont(font_px(self, 11))
        for h in range(24):
            y = h * hh
            if h:
                p.setPen(LINE)
                p.drawLine(QPointF(GUTTER, y), QPointF(self.width(), y))
                p.setPen(FAINT)
                p.drawText(QRectF(0, y - 9, GUTTER - 10, 18),
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{h:02d}:00")
        p.setPen(LINE)
        for i in range(7):
            p.drawLine(QPointF(GUTTER + i * w, 0), QPointF(GUTTER + i * w, self.height()))
        events = [e for e in self.shown_events(self.week, self.week + timedelta(days=7)) if not e.is_bar]
        for i in range(7):
            day = self.week + timedelta(days=i)
            segs = []
            for ev in events:
                if ev.first_day == day:
                    a = ev.start.hour * 60 + ev.start.minute
                    b = 1440 if ev.end.date() > day else ev.end.hour * 60 + ev.end.minute
                    a = min(a, 1440 - 25)
                    segs.append((ev, a, max(b, a + 25)))   # altezza minima leggibile
            for ev, a, b, c, n in assign_columns(segs):
                cw = (w - 8) / n
                r = QRectF(GUTTER + i * w + 2 + c * cw, a / 60 * hh + 1, cw - 2, (b - a) / 60 * hh - 2)
                self.hits.append((r, ev))
                self._draw(p, r, ev)
        if self.span:
            d, a, b = self.span
            r = QRectF(GUTTER + (d - self.week).days * w + 2, a / 60 * hh + 1, w - 10, (b - a) / 60 * hh - 2)
            p.setPen(QPen(ACCENT, 1.5))
            p.setBrush(mix(BG, ACCENT, .4))
            p.drawRoundedRect(r, 6, 6)
            p.setPen(TEXT)
            p.setFont(font_px(self, 12))
            p.drawText(r.adjusted(9, 2, 0, 0), 0, f"{a // 60:02d}:{a % 60:02d} – {b // 60 % 24:02d}:{b % 60:02d}")
        if 0 <= idx < 7:
            t = now()
            y, x = (t.hour * 60 + t.minute) / 60 * hh, GUTTER + idx * w
            p.setPen(QPen(NOW, 2))
            p.drawLine(QPointF(x, y), QPointF(x + w, y))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(NOW)
            p.drawEllipse(QPointF(x, y), 5, 5)

    def _draw(self, p, r, ev):
        color = self.store.color(ev)
        p.setFont(font_px(self, 12, True))
        if r.height() < 38:
            p.setFont(font_px(self, 12))
            return draw_chip(p, r, color, f"{ev.title}, {ev.start:%H:%M}", ev is self.hover)
        draw_chip(p, r, color, "", ev is self.hover, 6)
        box = r.adjusted(10, 5, -5, -4)
        p.save()
        p.setClipRect(box)
        p.setPen(TEXT)
        lh = p.fontMetrics().height()
        title = QRectF(box.x(), box.y(), box.width(), max(lh, box.height() - 17))
        wrap = Qt.TextFlag.TextWordWrap if title.height() >= lh * 2 else Qt.TextFlag.TextSingleLine
        text = ev.title if title.height() >= lh * 2 else p.fontMetrics().elidedText(
            ev.title, Qt.TextElideMode.ElideRight, int(title.width()))
        used = p.boundingRect(title, wrap, text)
        p.drawText(title, wrap, text)
        p.setFont(font_px(self, 11))
        p.setPen(mix(TEXT, visible(color), .35))
        y = box.y() + min(used.height(), title.height()) + 1
        fm = p.fontMetrics()
        info = f"{ev.start:%H:%M} – {ev.end:%H:%M}"
        if fm.horizontalAdvance(info) > box.width():   # colonna stretta: basta l'inizio
            info = f"{ev.start:%H:%M}"
        if ev.location:
            info += "\n" + fm.elidedText(ev.location.replace("\n", " "), Qt.TextElideMode.ElideRight,
                                         int(box.width()))
        p.drawText(QRectF(box.x(), y, box.width(), box.bottom() - y), 0, info)
        p.restore()

    def mouseDoubleClickEvent(self, e):
        col = int((e.position().x() - GUTTER) // ((self.width() - GUTTER) / 7))
        if e.button() == Qt.MouseButton.LeftButton and 0 <= col < 7 and not self.event_at(e.position()):
            minute = int(e.position().y() / self.HOUR * 2) * 30
            self.new_at.emit(self.week + timedelta(days=col), min(minute, 23 * 60 + 30), 60)


class WeekView(QWidget):
    def __init__(self, store):
        super().__init__()
        self.header, self.grid = WeekHeader(store), WeekGrid(store)
        self.scroll = QScrollArea(widgetResizable=True, objectName="week")
        self.scroll.setWidget(self.grid)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid.dragging.connect(lambda p: self.scroll.ensureVisible(int(p.x()), int(p.y()), 0, 30))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        lay.addWidget(self.scroll, 1)
        self._placed = False

    def showEvent(self, e):
        super().showEvent(e)
        if not self._placed:     # si parte dalle 7:30, non da mezzanotte
            self._placed = True
            QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(int(7.5 * WeekGrid.HOUR)))

    def set_date(self, d):
        self.header.week = self.grid.week = monday(d)
        self.reload()

    def range(self):
        return self.grid.week, self.grid.week + timedelta(days=7)

    def reload(self):
        self.header.reload()
        self.grid.update()
