"""Barra «Cerca o crea»: ricerca tra gli eventi e inserimento rapido."""
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from models import GIORNI, MESI, Event, fmt_when, now
from quickadd import parse
from recurrence import Rule
from ui.event_dialog import color_icon
from ui.theme import icon

EVERY = {"DAILY": "ogni giorno", "WEEKLY": "ogni settimana", "MONTHLY": "ogni mese", "YEARLY": "ogni anno"}


def describe_rule(r: Rule) -> str:
    if r.interval > 1:
        return f"ogni {r.interval} " + {"DAILY": "giorni", "WEEKLY": "settimane", "MONTHLY": "mesi", "YEARLY": "anni"}[r.freq]
    if r.freq == "WEEKLY" and r.days:
        return "ogni " + " e ".join(GIORNI[d] for d in sorted(r.days))
    return EVERY[r.freq]


class Palette(QWidget):
    create = Signal(object)       # Quick
    open_event = Signal(object)

    def __init__(self, store, parent):
        super().__init__(parent)
        self.store, self.found, self.left, self.offline = store, {}, 0, False
        self.panel = QFrame(self, objectName="palette")
        lay = QVBoxLayout(self.panel)
        lay.setContentsMargins(12, 12, 12, 10)
        lay.setSpacing(8)
        self.input = QLineEdit(objectName="title", placeholderText="Cerca un evento o scrivine uno nuovo")
        self.input.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.input.installEventFilter(self)
        self.input.textChanged.connect(self._typed)
        self.list = QListWidget(objectName="results")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._choose)
        self.hint = QLabel(objectName="hint", wordWrap=True)
        for w in (self.input, self.list, self.hint):
            lay.addWidget(w)
        self.delay = QTimer(self, interval=350, singleShot=True)
        self.delay.timeout.connect(self._search)
        parent.installEventFilter(self)
        self.hide()

    def open(self):
        self.setGeometry(self.parentWidget().rect())
        self.input.clear()
        self._typed("")
        self.show()
        self.raise_()
        self.input.setFocus()

    def close(self):
        self.delay.stop()
        self.store.stop_search()
        self.hide()

    def paintEvent(self, _):
        QPainter(self).fillRect(self.rect(), QColor(8, 9, 14, 150))

    def mousePressEvent(self, e):
        if not self.panel.geometry().contains(e.position().toPoint()):
            self.close()

    def eventFilter(self, obj, e):
        if obj is self.parentWidget() and e.type() == QEvent.Type.Resize and self.isVisible():
            self.setGeometry(obj.rect())
            self._place()
        elif obj is self.input and e.type() == QEvent.Type.KeyPress:
            k = e.key()
            if k == Qt.Key.Key_Escape:
                self.close()
                return True
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.list.count():
                step = 1 if k == Qt.Key.Key_Down else -1
                self.list.setCurrentRow((self.list.currentRow() + step) % self.list.count())
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if item := self.list.currentItem():
                    self._choose(item)
                return True
        return super().eventFilter(obj, e)

    def _choose(self, item):
        kind, value = item.data(Qt.ItemDataRole.UserRole)
        self.close()
        (self.create if kind == "new" else self.open_event).emit(value)

    # --- contenuto ---
    def _typed(self, text):
        self.found, self.left, self.offline = {}, 0, False
        self.store.stop_search()
        text = text.strip()
        if len(text) >= 2:
            low = text.lower()         # intanto si mostra ciò che è già sul computer
            for (cal, _m), (_t, evs) in self.store.cache.items():
                if self.store.is_visible(cal):
                    for e in evs:
                        if low in f"{e.title} {e.location} {e.description}".lower():
                            self.found[cal, e.id] = e
            self.left = 1
            self.delay.start()
        else:
            self.delay.stop()
        self._show()

    def _search(self):
        def got(events, left, error):
            self.found.update({(e.calendar_id, e.id): e for e in events})
            self.left, self.offline = left, self.offline or bool(error)
            self._show()
        self.left = 0
        self.store.search(self.input.text().strip(), got)

    def _results(self) -> list[Event]:
        """Prima i prossimi, poi i passati dal più recente; una sola data per serie."""
        t, out = now(), []
        events = sorted((e for e in self.found.values() if e.calendar_id in self.store.calendars),
                        key=lambda e: e.start)
        for group in ([e for e in events if e.end > t], [e for e in reversed(events) if e.end <= t]):
            seen = {e.recurring_id for e in out if e.recurring_id}
            for e in group:
                if not e.recurring_id or e.recurring_id not in seen:
                    seen.add(e.recurring_id)
                    out.append(e)
        return out[:40]

    def _show(self):
        text = self.input.text().strip()
        row = max(self.list.currentRow(), 0)
        self.list.clear()
        rows = []
        for e in self._results():
            cal = self.store.calendars[e.calendar_id]
            when, month = fmt_when(e), MESI[e.start.month - 1]
            if e.start.year != now().year:
                when = when.replace(month, f"{month} {e.start.year}", 1)
            rows.append((color_icon(cal.color), f"{e.title}\n{when}", ("event", e)))
        if text:
            q = parse(text, now())
            shown = Event("", "", q.title or "Nuovo evento", q.start, q.end, q.all_day)
            extra = (f", {describe_rule(q.rule)}" if q.rule else "") + (f", {q.location}" if q.location else "")
            new = (icon("plus"), f"Crea «{shown.title}»\n{fmt_when(shown)}{extra}", ("new", q))
            rows.insert(0, new) if q.dated else rows.append(new)
        for ic, label, data in rows:
            item = QListWidgetItem(QIcon(ic), label)
            item.setData(Qt.ItemDataRole.UserRole, data)
            self.list.addItem(item)
        self.list.setCurrentRow(min(row, self.list.count() - 1))
        self.list.setVisible(bool(rows))
        self.hint.setText(
            "Prova «cena con Giulia venerdì alle 20» o «riunione domani dalle 15 alle 16:30»." if not text else
            "Cerco su Google…" if self.left else
            "Ricerca su Google non completa: vedi soprattutto gli eventi già caricati." if self.offline else
            "Invio per scegliere, ↑ ↓ per spostarti, Esc per chiudere.")
        self._place()

    def _place(self):
        w = min(620, self.width() - 40)
        rows = sum(self.list.sizeHintForRow(i) for i in range(min(self.list.count(), 7)))
        self.list.setFixedHeight(rows + 6)
        self.panel.setFixedWidth(w)
        self.panel.adjustSize()
        self.panel.move((self.width() - w) // 2, max(24, self.height() // 9))
