"""Barra laterale: nuovo evento, calendario mensile, elenco dei calendari."""
from datetime import date, timedelta

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QToolButton,
                               QVBoxLayout, QWidget)

from models import MESI, add_months, monday, today
from ui.theme import ACCENT, FAINT, MUTED, RAISED, TEXT, ColorCheck, font_px, icon


class MiniGrid(QWidget):
    picked = Signal(object)
    ROW = 29

    def __init__(self):
        super().__init__()
        self.month = today().replace(day=1)
        self.selected = today()
        self.hover = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(self.ROW * 7)

    def sizeHint(self):
        return QSize(230, self.ROW * 7)

    def _day_at(self, pos) -> date | None:
        row, col = int(pos.y() // self.ROW) - 1, int(pos.x() // (self.width() / 7))
        if 0 <= row < 6 and 0 <= col < 7:
            return monday(self.month) + timedelta(days=row * 7 + col)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, center = self.width() / 7, Qt.AlignmentFlag.AlignCenter
        p.setFont(font_px(self, 11))
        p.setPen(FAINT)
        for i, ch in enumerate("LMMGVSD"):
            p.drawText(QRectF(i * w, 0, w, self.ROW), center, ch)
        for i in range(42):
            d = monday(self.month) + timedelta(days=i)
            r = QRectF(i % 7 * w, (i // 7 + 1) * self.ROW, w, self.ROW)
            dot = QRectF(r.center().x() - 13, r.center().y() - 13, 26, 26)
            p.setPen(Qt.PenStyle.NoPen)
            if d == today():
                p.setBrush(ACCENT)
                p.drawEllipse(dot)
            elif d in (self.selected, self.hover):
                p.setBrush(RAISED)
                p.drawEllipse(dot)
            p.setFont(font_px(self, 12, d in (today(), self.selected)))
            p.setPen(Qt.GlobalColor.white if d == today()
                     else TEXT if d.month == self.month.month else FAINT)
            p.drawText(r, center, str(d.day))

    def mouseMoveEvent(self, e):
        self.hover = self._day_at(e.position())
        self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and (d := self._day_at(e.position())):
            self.picked.emit(d)


class Sidebar(QFrame):
    new_event = Signal()
    find_slots = Signal()
    date_picked = Signal(object)
    remove_account = Signal(str, str)

    def __init__(self, store):
        super().__init__(objectName="sidebar")
        self.store = store
        self.setFixedWidth(270)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 12)
        root.setSpacing(6)

        new = QPushButton(icon("plus", "white"), "  Nuovo evento", objectName="primary")
        new.setToolTip("Nuovo evento (Ctrl+N)")
        new.clicked.connect(self.new_event)
        root.addWidget(new)
        slots = QPushButton(icon("clock"), "  Trova orari liberi")
        slots.setToolTip("Trova quando sei disponibile (Ctrl+L)")
        slots.clicked.connect(self.find_slots)
        root.addWidget(slots)
        root.addSpacing(14)

        self.grid = MiniGrid()
        self.grid.picked.connect(self.date_picked)
        head = QHBoxLayout()
        self.month_label = QLabel(objectName="miniTitle")
        head.addWidget(self.month_label, 1)
        for name, step, tip in (("left", -1, "Mese precedente"), ("right", 1, "Mese successivo")):
            b = QToolButton(icon=icon(name, MUTED), toolTip=tip)
            b.clicked.connect(lambda _=False, s=step: self._show_month(add_months(self.grid.month, s)))
            head.addWidget(b)
        root.addLayout(head)
        root.addWidget(self.grid)
        root.addSpacing(14)

        root.addWidget(QLabel("I tuoi calendari", objectName="miniTitle"))
        box = QWidget(objectName="plain")
        self.list = QVBoxLayout(box)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(1)
        self.list.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(box)
        root.addWidget(scroll, 1)
        add = QPushButton(icon("plus", MUTED), "  Aggiungi account", objectName="quiet")
        add.setToolTip("Collega un altro account Google")
        add.clicked.connect(store.add_account)
        root.addWidget(add)
        store.calendars_changed.connect(self._fill)
        self._signature = None
        self._show_month(self.grid.month)
        self._empty = QLabel("Compariranno qui dopo l'accesso a Google.", objectName="hint", wordWrap=True)
        self.list.addWidget(self._empty)

    def _show_month(self, d):
        self.grid.month = d.replace(day=1)
        self.month_label.setText(f"{MESI[d.month - 1].capitalize()} {d.year}")
        self.grid.update()

    def set_date(self, d):
        self.grid.selected = d
        self._show_month(d)

    def _fill(self):
        cals = list(self.store.calendars.values())
        accounts = [(a.key, a.email) for a in self.store.accounts.values()]
        signature = (accounts, [(c.id, c.name, c.color, c.account) for c in cals])
        if signature == self._signature:   # niente di nuovo: si evita lo sfarfallio
            return
        self._signature = signature
        while item := self.list.takeAt(0):
            item.widget().deleteLater()
        for key, email in accounts:
            self.list.addWidget(self._account(key, email or "Nuovo account"))
            for c in cals:
                if c.account != key:
                    continue
                row = ColorCheck(email if c.name == email else c.name, c.color)
                row.setToolTip(c.name)
                row.setChecked(self.store.is_visible(c.id))
                row.toggled.connect(lambda on, i=c.id: self.store.set_visible(i, on))
                self.list.addWidget(row)

    def _account(self, key, email):
        """Intestazione di un account, con il menu per rimuoverlo."""
        box = QWidget(objectName="plain")
        lay = QHBoxLayout(box)
        lay.setContentsMargins(8, 6, 0, 0)
        label = QLabel(objectName="hint", toolTip=email)
        label.setText(label.fontMetrics().elidedText(email, Qt.TextElideMode.ElideMiddle, 180))
        lay.addWidget(label, 1)
        b = QToolButton(icon=icon("dots", MUTED), toolTip="Opzioni account")
        menu = QMenu(b)
        menu.addAction("Rimuovi da questo PC").triggered.connect(lambda: self.remove_account.emit(key, email))
        b.clicked.connect(lambda: menu.popup(b.mapToGlobal(b.rect().bottomLeft())))
        lay.addWidget(b)
        return box
