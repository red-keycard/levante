"""Finestra «Trova orari liberi»."""
from datetime import timedelta

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPlainTextEdit, QPushButton, QTimeEdit, QVBoxLayout)

from freeslots import find, hhmm, message
from models import fmt_day, now
from ui.theme import ColorCheck


class SlotsDialog(QDialog):
    """Dopo exec(), self.choice è (giorno, minuto, durata) se si vuole creare un evento."""

    def __init__(self, store, settings, parent):
        super().__init__(parent)
        self.store, self.settings, self.choice, self._busy = store, settings, None, False
        self.setWindowTitle("Trova orari liberi")
        self.resize(560, 640)
        saved = settings.get("orari", {})
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        self.length, self.days = QComboBox(), QComboBox()
        for m, t in ((15, "15 minuti"), (30, "30 minuti"), (45, "45 minuti"), (60, "1 ora"), (90, "1 ora e mezza"),
                     (120, "2 ore"), (180, "3 ore")):
            self.length.addItem(t, m)
        for d, t in ((3, "Prossimi 3 giorni"), (5, "Prossimi 5 giorni"), (10, "Prossimi 10 giorni"),
                     (15, "Prossimi 15 giorni")):
            self.days.addItem(t, d)
        self.a, self.b = QTimeEdit(displayFormat="HH:mm"), QTimeEdit(displayFormat="HH:mm")
        self.length.setCurrentIndex(max(self.length.findData(saved.get("durata", 60)), 0))
        self.days.setCurrentIndex(max(self.days.findData(saved.get("giorni", 5)), 0))
        for w, m in ((self.a, saved.get("da", 540)), (self.b, saved.get("a", 1080))):
            w.setTime(QTime(m // 60 % 24, m % 60))
            w.setFixedWidth(92)
        line = QHBoxLayout()
        line.addWidget(self.length, 1)
        line.addWidget(self.days, 1)
        root.addLayout(line)
        line = QHBoxLayout()
        for w in (QLabel("Tra le"), self.a, QLabel("e le"), self.b):
            line.addWidget(w)
        line.addStretch()
        root.addLayout(line)
        self.weekend = ColorCheck("Includi sabato e domenica")
        self.weekend.setChecked(bool(saved.get("festivi", False)))
        self.whole = ColorCheck("Escludi i giorni con eventi di tutto il giorno")
        self.whole.setChecked(bool(saved.get("interi", False)))
        self.margin = ColorCheck("Lascia 15 minuti prima e dopo ogni impegno")
        self.margin.setChecked(bool(saved.get("margine", False)))
        box = QVBoxLayout()
        box.setSpacing(0)
        for w in (self.weekend, self.whole, self.margin):
            box.addWidget(w)
        root.addLayout(box)
        self.list = QListWidget(objectName="results")
        self.list.itemChanged.connect(self._changed)
        self.list.itemClicked.connect(lambda i: None)
        root.addWidget(self.list, 1)
        self.note = QLabel(objectName="hint", wordWrap=True)
        root.addWidget(self.note)
        self.text = QPlainTextEdit(placeholderText="Spunta gli orari da proporre: il messaggio si scrive da solo.")
        self.text.setFixedHeight(104)
        root.addWidget(self.text)
        line = QHBoxLayout()
        self.make = QPushButton("Crea evento", autoDefault=False)
        self.make.setToolTip("Spunta un solo orario per creare l'evento")
        self.make.clicked.connect(self._create)
        self.copy = QPushButton("Copia messaggio", objectName="primary", default=True)
        self.copy.clicked.connect(self._copy)
        close = QPushButton("Chiudi", autoDefault=False)
        close.clicked.connect(self.reject)
        line.addWidget(self.make)
        line.addStretch()
        line.addWidget(close)
        line.addWidget(self.copy)
        root.addLayout(line)
        for s in (self.length.currentIndexChanged, self.days.currentIndexChanged, self.a.timeChanged,
                  self.b.timeChanged, self.weekend.toggled, self.whole.toggled, self.margin.toggled):
            s.connect(self.refresh)
        store.events_changed.connect(self._events)
        self._state = None
        self.refresh()

    def _events(self):
        """Dopo una sincronizzazione si ricalcola, senza perdere le spunte se nulla cambia."""
        if self.isVisible():
            self.refresh()

    def refresh(self):
        first, last = (t.time().hour() * 60 + t.time().minute() for t in (self.a, self.b))
        t, days = now(), self.days.currentData()
        end = t.date() + timedelta(days=days * 2 + 4)
        found = find(self.store.events(t.date(), end), t, days, self.length.currentData(), first, last,
                     self.weekend.isChecked(), self.whole.isChecked(), 15 if self.margin.isChecked() else 0) \
            if last > first else []
        self.settings.set("orari", {
            "durata": self.length.currentData(), "giorni": days, "da": first, "a": last,
            "festivi": self.weekend.isChecked(), "interi": self.whole.isChecked(), "margine": self.margin.isChecked()})
        self.note.setText(
            "L'ora di fine deve venire dopo quella di inizio." if last <= first else
            "Non ho ancora letto tutti i calendari: gli orari potrebbero non essere liberi."
            if not self.store.is_complete(t.date(), end) else
            "Nessun orario libero con queste impostazioni." if not found else
            "Considero i calendari spuntati nella barra laterale.")
        if found == self._state:
            return
        self._state = found
        self._busy = True
        self.list.clear()
        for day, spans in found:
            for a, b in spans:
                item = QListWidgetItem(f"{fmt_day(day).capitalize()}, {hhmm(a)} – {hhmm(b)}")
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(Qt.CheckState.Unchecked)
                item.setData(Qt.ItemDataRole.UserRole, (day, a, b))
                self.list.addItem(item)
        self._busy = False
        self._changed()

    def _chosen(self):
        items = (self.list.item(i) for i in range(self.list.count()))
        return [i.data(Qt.ItemDataRole.UserRole) for i in items if i.checkState() == Qt.CheckState.Checked]

    def _changed(self, *_):
        if not self._busy:
            chosen = self._chosen()
            self.text.setPlainText(message(chosen))
            self.copy.setEnabled(bool(chosen))
            self.copy.setText("Copia messaggio")
            self.make.setEnabled(len(chosen) == 1)

    def _copy(self):
        QApplication.clipboard().setText(self.text.toPlainText())
        self.copy.setText("Copiato")

    def _create(self):
        day, a, _b = self._chosen()[0]
        self.choice = (day, a, self.length.currentData())
        self.accept()
