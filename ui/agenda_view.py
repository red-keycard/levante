"""Vista agenda: i prossimi 30 giorni, raggruppati per giorno."""
from datetime import timedelta

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QHBoxLayout, QLabel, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from models import GIORNI, MESI, fmt_when, today
from ui.theme import ACCENT, LINE, MUTED, RAISED, SURFACE, TEXT, font_px, visible

DAYS = 30


class AgendaRow(QAbstractButton):
    def __init__(self, ev, day, color, calendar):
        super().__init__()
        self.ev, self.color = ev, visible(color)
        if ev.all_day or (ev.first_day < day < ev.last_day):
            self.when = "Tutto il giorno"
        elif ev.first_day == ev.last_day:
            self.when = f"{ev.start:%H:%M} – {ev.end:%H:%M}"
        else:
            self.when = f"Dalle {ev.start:%H:%M}" if day == ev.first_day else f"Fino alle {ev.end:%H:%M}"
        self.sub = ", ".join(x for x in (ev.location.replace("\n", " "), calendar) if x)
        self.setText(f"{ev.title}, {self.when}")
        self.setToolTip(f"{ev.title}\n{fmt_when(ev)}")
        self.setFixedHeight(56)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(.5, .5, -.5, -.5)
        p.setPen(QPen(ACCENT if self.hasFocus() else LINE, 1))
        p.setBrush(RAISED if self.underMouse() else SURFACE)
        p.drawRoundedRect(r, 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.color)
        p.drawRoundedRect(QRectF(12, 12, 4, self.height() - 24), 2, 2)
        p.setFont(font_px(self, 13))
        p.setPen(MUTED)
        p.drawText(QRectF(30, 0, 120, self.height()), Qt.AlignmentFlag.AlignVCenter, self.when)
        w = self.width() - 172
        p.setPen(TEXT)
        p.setFont(font_px(self, 14, True))
        p.drawText(QRectF(156, 9, w, 20), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
            self.ev.title, Qt.TextElideMode.ElideRight, w))
        p.setPen(MUTED)
        p.setFont(font_px(self, 12))
        p.drawText(QRectF(156, 29, w, 18), Qt.AlignmentFlag.AlignVCenter, p.fontMetrics().elidedText(
            self.sub, Qt.TextElideMode.ElideRight, w))


class AgendaView(QScrollArea):
    open_event = Signal(object)

    def __init__(self, store):
        super().__init__(widgetResizable=True)
        self.store, self.start = store, today()
        self._shown = None
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def set_date(self, d):
        self.start = d
        self.reload()
        self.verticalScrollBar().setValue(0)

    def range(self):
        return self.start, self.start + timedelta(days=DAYS)

    def reload(self):
        events = self.store.events(*self.range())
        names = {c.id: (c.name, c.color) for c in self.store.calendars.values()}
        state = (self.start, today(), events, names)
        if state == self._shown:      # nessuna differenza: non si ricostruisce
            return
        self._shown = state
        pos = self.verticalScrollBar().value()
        page = QWidget(objectName="plain")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(20, 14, 20, 20)
        lay.setSpacing(18)
        lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        for i in range(DAYS):
            day = self.start + timedelta(days=i)
            todays = [e for e in events if e.first_day <= day <= e.last_day]
            if todays:
                lay.addLayout(self._day(day, todays, names))
        if not events:
            msg = ("Nessun evento in questi 30 giorni.\nPremi Ctrl+N per aggiungerne uno."
                   if names else "Gli eventi compariranno qui dopo l'accesso a Google.")
            lay.addWidget(QLabel(msg, objectName="empty", alignment=Qt.AlignmentFlag.AlignCenter))
        self.setWidget(page)
        self.verticalScrollBar().setValue(pos)

    def _day(self, day, events, names):
        row = QHBoxLayout()
        row.setSpacing(16)
        is_today = day == today()
        weekday = "Oggi" if is_today else GIORNI[day.weekday()].capitalize()
        color = ACCENT.name() if is_today else TEXT.name()
        label = QLabel(f"<div style='font-size:24px;color:{color}'>{day.day}</div>"
                       f"<div style='font-size:12px;color:{MUTED.name()}'>{weekday}<br>{MESI[day.month - 1]}</div>")
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setFixedWidth(84)
        label.setAlignment(Qt.AlignmentFlag.AlignTop)
        row.addWidget(label, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        for ev in events:
            name, c = names[ev.calendar_id]
            b = AgendaRow(ev, day, c, name)
            b.clicked.connect(lambda _=False, x=ev: self.open_event.emit(x))
            col.addWidget(b)
        col.addStretch()
        row.addLayout(col, 1)
        return row
