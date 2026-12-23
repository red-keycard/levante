"""Finestra per creare, modificare o consultare un evento."""
import re
from datetime import datetime, timedelta

from PySide6.QtCore import QDate, QDateTime, Qt, QTime, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QPainter, QTextCharFormat, QTextDocumentFragment
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDateEdit, QDialog, QFormLayout, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox,
                               QTimeEdit, QVBoxLayout, QWidget)

from config import TZ
from models import GIORNI, Draft, midnight
from recurrence import Rule, monthly_labels, parse, to_rrule
from ui.theme import MUTED, ColorCheck, icon, pixmap, visible

RISPOSTE = {"accepted": "accettato", "declined": "rifiutato", "tentative": "forse", "needsAction": "in attesa"}
UNITS = {"DAILY": ("giorno", "giorni"), "WEEKLY": ("settimana", "settimane"),
         "MONTHLY": ("mese", "mesi"), "YEARLY": ("anno", "anni")}
TIMED = [(0, "All'inizio"), (5, "5 minuti prima"), (10, "10 minuti prima"), (15, "15 minuti prima"),
         (30, "30 minuti prima"), (60, "1 ora prima"), (120, "2 ore prima"), (1440, "1 giorno prima")]
# Per gli eventi di tutto il giorno Google conta i minuti dalla mezzanotte
WHOLE_DAY = [(360, "Il giorno prima alle 18:00"), (900, "Il giorno prima alle 9:00"),
             (2340, "2 giorni prima alle 9:00"), (9540, "Una settimana prima alle 9:00")]


def color_icon(color):
    pm = pixmap("", size=14)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(visible(color))
    p.drawRoundedRect(1, 1, 12, 12, 4, 4)
    p.end()
    return pm


def qdate(d):
    return QDate(d.year, d.month, d.day)


class DateField(QDateEdit):
    def __init__(self):
        super().__init__(calendarPopup=True, displayFormat="ddd d MMM yyyy")
        cal = self.calendarWidget()
        cal.setVerticalHeaderFormat(cal.VerticalHeaderFormat.NoVerticalHeader)
        cal.setFirstDayOfWeek(Qt.DayOfWeek.Monday)
        fmt = QTextCharFormat()       # sabato e domenica non in rosso
        fmt.setForeground(MUTED)
        for d in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            cal.setWeekdayTextFormat(d, fmt)


class RepeatEditor(QWidget):
    """Scelta della ripetizione: frequenza, giorni e fine."""
    resized = Signal()

    def __init__(self):
        super().__init__()
        # Altezza sempre pari al contenuto: le righe che compaiono non vengono schiacciate
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSizeConstraint(QVBoxLayout.SizeConstraint.SetMinimumSize)
        root.setSpacing(8)
        self.kind = QComboBox()
        root.addWidget(self.kind)
        self.detail = QWidget()
        root.addWidget(self.detail)
        det = QVBoxLayout(self.detail)
        det.setContentsMargins(0, 0, 0, 0)
        det.setSpacing(8)
        line = QHBoxLayout()
        self.interval = QSpinBox(minimum=1, maximum=99)
        self.interval.setFixedWidth(72)
        self.unit = QLabel()
        self.monthly = QComboBox()
        line.addWidget(QLabel("Ogni"))
        line.addWidget(self.interval)
        line.addWidget(self.unit)
        line.addWidget(self.monthly, 1)
        line.addStretch()
        det.addLayout(line)
        self.week = QWidget()
        wl = QHBoxLayout(self.week)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(6)
        self.days = []
        for g in GIORNI:
            b = QPushButton(g[0].upper(), objectName="day", checkable=True, toolTip=g.capitalize(),
                            autoDefault=False)
            self.days.append(b)
            wl.addWidget(b)
        wl.addStretch()
        det.addWidget(self.week)
        line = QHBoxLayout()
        self.stop = QComboBox()
        self.stop.addItems(["Senza fine", "Fino al", "Per un numero di volte"])
        self.until = DateField()
        self.count = QSpinBox(minimum=1, maximum=730, value=10, suffix=" volte")
        line.addWidget(self.stop, 1)
        line.addWidget(self.until, 1)
        line.addWidget(self.count, 1)
        det.addLayout(line)
        self.start = None
        self.kind.currentIndexChanged.connect(self._refresh)
        self.stop.currentIndexChanged.connect(self._refresh)
        self.interval.valueChanged.connect(self._refresh)

    def load(self, recurrence, start, series):
        """series: si modifica una serie esistente, che deve restare tale."""
        self.lines, self.start = tuple(recurrence), start
        rule = parse(recurrence, start) if recurrence else None
        self.kind.blockSignals(True)
        self.kind.clear()
        if not series:
            self.kind.addItem("Non si ripete", "")
        if recurrence and not rule:
            self.kind.addItem("Ripetizione personalizzata (invariata)", "keep")
        for f, text in (("DAILY", "Ogni giorno"), ("WEEKLY", "Ogni settimana"), ("MONTHLY", "Ogni mese"),
                        ("YEARLY", "Ogni anno")):
            self.kind.addItem(text, f)
        self.kind.setCurrentIndex(self.kind.findData(rule.freq) if rule else 0)
        self.kind.blockSignals(False)
        self.interval.setValue(rule.interval if rule else 1)
        for i, b in enumerate(self.days):
            b.setChecked(i in rule.days if rule and rule.days else i == start.weekday())
        self._months(rule.nth if rule else 0)
        self.until.setDate(qdate(rule.until if rule and rule.until else start + timedelta(days=90)))
        self.count.setValue(rule.count if rule and rule.count else 10)
        self.stop.setCurrentIndex(2 if rule and rule.count else 1 if rule and rule.until else 0)
        self._refresh()
        self.original = self.rule()

    def _months(self, nth):
        self.monthly.clear()
        for text, value in monthly_labels(self.start):
            self.monthly.addItem(text, value)
        self.monthly.setCurrentIndex(max(self.monthly.findData(nth), 0))

    def set_start(self, d):
        """Segue la data di inizio: cambia giorno della settimana e del mese."""
        old = self.start
        if d == old:
            return
        self.start = d
        if [i for i, b in enumerate(self.days) if b.isChecked()] == [old.weekday()]:
            self.days[old.weekday()].setChecked(False)
            self.days[d.weekday()].setChecked(True)
        index = self.monthly.currentIndex()
        self._months(0)
        self.monthly.setCurrentIndex(min(index, self.monthly.count() - 1))

    def _refresh(self):
        f = self.kind.currentData()
        self.detail.setVisible(f in UNITS)
        if f in UNITS:
            self.unit.setText(UNITS[f][self.interval.value() > 1])
        self.week.setVisible(f == "WEEKLY")
        self.monthly.setVisible(f == "MONTHLY")
        self.until.setVisible(self.stop.currentIndex() == 1)
        self.count.setVisible(self.stop.currentIndex() == 2)
        self.detail.layout().activate()
        self.layout().activate()
        self.resized.emit()

    def rule(self):
        f = self.kind.currentData()
        if f not in UNITS:
            return f
        stop = self.stop.currentIndex()
        return Rule(f, self.interval.value(),
                    frozenset(i for i, b in enumerate(self.days) if b.isChecked()) if f == "WEEKLY" else frozenset(),
                    self.monthly.currentData() if f == "MONTHLY" else 0,
                    self.until.date().toPython() if stop == 1 else None, self.count.value() if stop == 2 else 0)

    def problem(self):
        r = self.rule()
        if isinstance(r, Rule):
            if r.freq == "WEEKLY" and self.start.weekday() not in r.days:
                return f"L'evento inizia di {GIORNI[self.start.weekday()]}: includi quel giorno tra quelli scelti."
            if r.until and r.until < self.start:
                return "La ripetizione finisce prima dell'inizio dell'evento."
        return ""

    def result(self, all_day, same_kind, start_changed):
        """Righe di ripetizione da salvare; identiche a prima se non è cambiato nulla."""
        r = self.rule()
        if r == "keep" or (r == self.original and same_kind and not start_changed):
            return self.lines
        if not r:
            return ()
        extra = tuple(x for x in self.lines if not x.startswith("RRULE:"))   # date escluse
        return (to_rrule(r, self.start, all_day), *extra)


class EventDialog(QDialog):
    """Dopo exec(): action vale 'save', 'delete', 'delete_series' o None.
    L'evento a cui si riferisce l'azione è in self.ev."""

    def __init__(self, store, parent, event=None, start=None, end=None, all_day=False,
                 title="", location="", rule=None):
        super().__init__(parent)
        self.ev, self.action, self.draft, self.master = event, None, None, None
        self._open = True
        self.finished.connect(lambda _: setattr(self, "_open", False))
        self.editable = editable = event is None or store.can_edit(event)
        self.setWindowTitle("Nuovo evento" if event is None else
                            "Modifica evento" if editable else "Dettagli evento")
        self.setMinimumWidth(540)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)
        root.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)

        self.title = QLineEdit(objectName="title", placeholderText="Titolo dell'evento")
        self.title.setMinimumWidth(492)
        root.addWidget(self.title)
        if event and editable and event.recurring_id:
            root.addWidget(self._scope(store), 0, Qt.AlignmentFlag.AlignLeft)
        self.join = QPushButton(icon("video"), "  Partecipa alla videochiamata", objectName="join", autoDefault=False)
        self.join.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.ev.link)))
        root.addWidget(self.join)
        self.note = QLabel(objectName="hint", wordWrap=True)
        root.addWidget(self.note)

        form = self.form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(form)
        self.all_day = ColorCheck("Tutto il giorno")
        self.meet = ColorCheck("Crea link Google Meet")
        line = QHBoxLayout()
        line.addWidget(self.all_day)
        line.addWidget(self.meet)
        form.addRow("", line)
        self.d1, self.d2 = DateField(), DateField()
        self.t1, self.t2 = QTimeEdit(displayFormat="HH:mm"), QTimeEdit(displayFormat="HH:mm")
        for name, d, t in (("Inizio", self.d1, self.t1), ("Fine", self.d2, self.t2)):
            line = QHBoxLayout()
            line.setSpacing(8)
            line.addWidget(d, 1)
            line.addWidget(t)
            t.setFixedWidth(96)
            form.addRow(name, line)
        self.repeat = RepeatEditor()
        form.addRow("Ripeti", self.repeat)
        self.repeat.resized.connect(self._relayout)
        self.calendar = QComboBox()
        own = store.calendars.get(event.calendar_id) if event else None
        several = len(store.accounts) > 1
        for c in store.calendars.values():
            # Un evento esistente si sposta solo tra calendari dello stesso account
            if (c.writable and editable and (not own or c.account == own.account)) or c is own:
                acc = store.accounts[c.account].email
                label = f"{c.name} ({acc})" if several and acc != c.name else c.name
                self.calendar.addItem(color_icon(c.color), label, c.id)
        form.addRow("Calendario", self.calendar)
        self.reminder = QComboBox()
        form.addRow("Avviso", self.reminder)
        self.location = QLineEdit(placeholderText="Indirizzo o link")
        form.addRow("Luogo", self.location)
        self.guests = QLineEdit(placeholderText="Email separate da una virgola")
        self.guests.textChanged.connect(self._guests_changed)
        form.addRow("Invitati", self.guests)
        self.answers = QLabel(objectName="hint", wordWrap=True)
        form.addRow("", self.answers)
        self.notify = ColorCheck("Avvisa gli invitati per email")
        self.notify.setChecked(True)
        form.addRow("", self.notify)
        self.description = QPlainTextEdit(placeholderText="Note, dettagli, promemoria")
        self.description.setFixedHeight(84)
        self.description.setTabChangesFocus(True)
        form.addRow("Descrizione", self.description)
        for i in range(1, form.rowCount()):   # etichette allineate alla riga
            if label := form.itemAt(i, QFormLayout.ItemRole.LabelRole):
                label.widget().setFixedHeight(35 if label.widget().text() else 0)

        self.error = QLabel(objectName="error", wordWrap=True)
        self.error.hide()
        root.addWidget(self.error)
        buttons = QHBoxLayout()
        if event and editable:
            b = QPushButton("Elimina", objectName="danger", autoDefault=False)
            b.clicked.connect(self._delete)
            buttons.addWidget(b)
        buttons.addStretch()
        cancel = QPushButton("Annulla" if editable else "Chiudi", autoDefault=False)
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        if editable:
            save = QPushButton("Salva", objectName="primary", default=True)
            save.clicked.connect(self._save)
            buttons.addWidget(save)
        root.addLayout(buttons)

        self._prev = None
        self.all_day.toggled.connect(self._toggle)
        self.d1.dateChanged.connect(self._shift_end)
        self.t1.timeChanged.connect(self._shift_end)
        if event:
            self._fill(event)
        else:
            self.title.setText(title)
            self.location.setText(location)
            self._loaded = ("", "", "")
            self.join.hide()
            self._guests_changed()
            self.form.setRowVisible(self.answers, False)
            self._dates(start, end, all_day)
            self._reminders(None)
            self.repeat.load((to_rrule(rule, start.date(), all_day),) if rule else (), start.date(), False)
            self.note.hide()
        if not editable:
            for w in (self.title, self.location, self.description, self.guests):
                w.setReadOnly(True)
                w.setPlaceholderText("")
            for w in (self.all_day, self.d1, self.d2, self.t1, self.t2, self.calendar, self.reminder):
                w.setEnabled(False)
            self.meet.hide()
            self.form.setRowVisible(self.notify, False)
        elif event and event.recurring_id:
            self.calendar.setEnabled(False)   # Google non sposta una sola ricorrenza
        ((save if title else self.title) if event is None else save if editable else cancel).setFocus()

    # --- invitati ---
    _had_guests, _guest_text = False, ""

    def _emails(self):
        return tuple(dict.fromkeys(x for x in re.split(r"[\s,;]+", self.guests.text().strip()) if x))

    def _guests_changed(self):
        """La casella per avvisare compare solo se c'è qualcuno da avvisare."""
        mine = self.ev is None or self.ev.can_invite
        self.form.setRowVisible(self.notify, self.editable and mine and (bool(self._emails()) or self._had_guests))

    # --- singola data o tutta la serie ---
    def _scope(self, store):
        seg = QFrame(objectName="segment")
        lay = QHBoxLayout(seg)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.scope = QButtonGroup(self)
        for i, text in enumerate(("Solo questa data", "Tutta la serie")):
            b = QPushButton(text, checkable=True, objectName="segmentButton", autoDefault=False)
            self.scope.addButton(b, i)
            lay.addWidget(b)
        self.scope.button(0).setChecked(True)
        whole = self.scope.button(1)
        whole.setEnabled(False)
        whole.setToolTip("Carico la serie…")
        instance = self.ev

        def loaded(master, error):
            if not self._open:           # finestra già chiusa
                return
            if error or not master:
                return whole.setToolTip("Non riesco a leggere la serie da Google in questo momento.")
            self.master = master
            whole.setEnabled(True)
            whole.setToolTip("")
        store.fetch_series(instance, loaded)
        self.scope.idClicked.connect(lambda i: self._switch(self.master if i else instance))
        return seg

    def _switch(self, target):
        """Cambia ambito senza perdere i testi e gli orari già modificati."""
        if target is self.ev:
            return
        texts = (self.title.text(), self.location.text(), self.description.toPlainText())
        changed = [t if t != old else None for t, old in zip(texts, self._loaded)]
        t1, t2, was = self.t1.time(), self.t2.time(), self.ev
        times = not was.all_day and (
            (t1.hour(), t1.minute(), t2.hour(), t2.minute()) !=
            (was.start.hour, was.start.minute, was.end.hour, was.end.minute))
        self._fill(target)
        for w, t in zip((self.title.setText, self.location.setText, self.description.setPlainText), changed):
            if t is not None:
                w(t)
        if times and not target.all_day:
            self.t1.setTime(t1)
            self.t2.setTime(t2)

    def _relayout(self):
        """QFormLayout ricorda la vecchia altezza delle righe: va fatta ricalcolare."""
        self.form.invalidate()
        self.layout().invalidate()
        self.layout().activate()

    # --- valori iniziali ---
    def _fill(self, ev):
        self.ev = ev
        series = bool(ev.recurrence)
        self.join.setVisible(bool(ev.link))
        self.meet.setVisible(self.editable and not ev.link)
        people = [a for a in ev.attendees if not a.get("resource") and a.get("email")]
        self._had_guests = bool(people)
        self.guests.setText(", ".join(a["email"] for a in people))
        self.guests.setReadOnly(not (self.editable and ev.can_invite))
        self._guest_text = self.guests.text()
        self.answers.setText("\n".join(
            f"{a.get('displayName') or a['email']}: {RISPOSTE.get(a.get('responseStatus'), 'in attesa')}"
            for a in people[:6]) + (f"\ne altri {len(people) - 6}" if len(people) > 6 else ""))
        self.form.setRowVisible(self.answers, bool(people))
        self._guests_changed()
        self.title.setText(ev.title)
        self.location.setText(ev.location)
        self.description.setPlainText(self._plain(ev.description))
        self.calendar.setCurrentIndex(self.calendar.findData(ev.calendar_id))
        self._loaded = (self.title.text(), self.location.text(), self.description.toPlainText())
        self._dates(ev.start, ev.end, ev.all_day)
        self._reminders(ev.reminders)
        self.repeat.load(ev.recurrence, ev.first_day, series)
        self.form.setRowVisible(self.repeat, self.editable and not ev.recurring_id)
        text = ("Evento in sola lettura: puoi consultarlo ma non modificarlo." if not self.editable else
                "Stai modificando tutte le date della serie, anche quelle passate. L'inizio qui sotto è "
                "quello della prima data." if series else "")
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _dates(self, start, end, all_day):
        self._prev = None                # niente trascinamento della fine durante il caricamento
        last = max(start, end - timedelta(days=1)) if all_day else end   # fine inclusa per l'utente
        self.d1.setDate(qdate(start))
        self.d2.setDate(qdate(last))
        base = start.replace(hour=9, minute=0) if all_day else start
        stop = base + timedelta(hours=1) if all_day else end
        self.t1.setTime(QTime(base.hour, base.minute))
        self.t2.setTime(QTime(stop.hour, stop.minute))
        self.all_day.setChecked(all_day)
        self._toggle(all_day)
        self._prev = self._qstart()

    def _reminders(self, value):
        """value: None = predefinito del calendario, altrimenti ((metodo, minuti), ...)."""
        self.reminder.clear()
        self._reminder_values = []

        def add(text, v):
            self.reminder.addItem(text)
            self._reminder_values.append(v)
        add("Predefinito del calendario", None)
        add("Nessun avviso", ())
        for m, text in WHOLE_DAY if self.all_day.isChecked() else TIMED:
            add(text, (("popup", m),))
        if value not in self._reminder_values:
            add("Avvisi personalizzati (invariati)", value)
        self.reminder.setCurrentIndex(self._reminder_values.index(value))

    @staticmethod
    def _plain(text):
        """Le descrizioni di Google possono contenere HTML: si mostra il testo."""
        return QTextDocumentFragment.fromHtml(text.replace("\n", "<br>")).toPlainText() \
            if "<" in text and ">" in text else text

    def _toggle(self, on):
        self.t1.setVisible(not on)
        self.t2.setVisible(not on)
        if self._prev is not None:       # cambiato dall'utente: gli anticipi hanno altri significati
            v = self._reminder_values[self.reminder.currentIndex()]
            self._reminders(v if v in (None, ()) else None)

    def _qstart(self):
        return QDateTime(self.d1.date(), self.t1.time())

    def _shift_end(self):
        """Spostando l'inizio, la fine lo segue e la durata resta uguale."""
        if self._prev is None:
            return
        new = self._qstart()
        end = QDateTime(self.d2.date(), self.t2.time()).addSecs(self._prev.secsTo(new))
        self._prev = new
        self.d2.setDate(end.date())
        self.t2.setTime(end.time())
        self.repeat.set_start(self.d1.date().toPython())

    def _moment(self, d, t):
        q, h = d.date(), t.time()
        return datetime(q.year(), q.month(), q.day(), h.hour(), h.minute(), tzinfo=TZ)

    # --- salvataggio ed eliminazione ---
    def _save(self):
        title = self.title.text().strip()
        all_day = self.all_day.isChecked()
        if all_day:
            start = midnight(self._moment(self.d1, self.t1).date())
            # Per Google la fine è esclusa: il giorno dopo l'ultimo
            end = midnight(self._moment(self.d2, self.t2).date() + timedelta(days=1))
        else:
            start, end = self._moment(self.d1, self.t1), self._moment(self.d2, self.t2)
        repeats = not (self.ev and self.ev.recurring_id)
        problem = ("Scrivi un titolo per l'evento." if not title else
                   "Non hai calendari su cui puoi scrivere." if not self.calendar.currentData() else
                   "La fine deve venire dopo l'inizio." if end < start or (all_day and end == start) else
                   self.repeat.problem() if repeats else "")
        known = self._guest_text.split(", ")
        wrong = [x for x in self._emails() if x not in known and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", x)]
        if not problem and wrong:
            problem = f"«{wrong[0]}» non è un indirizzo email valido."
        if problem:
            self.error.setText(problem)
            self.error.show()
            return
        loc, desc = self.location.text().strip(), self.description.toPlainText()
        ev = self.ev
        if ev:
            # I testi non toccati tornano identici all'originale (HTML compreso),
            # e gli orari conservano i secondi se non sono stati cambiati.
            title = ev.title if self.title.text() == self._loaded[0] else title
            loc = ev.location if self.location.text() == self._loaded[1] else loc
            desc = ev.description if desc == self._loaded[2] else desc
            if start == ev.start.replace(second=0, microsecond=0):
                start = ev.start
            if end == ev.end.replace(second=0, microsecond=0):
                end = ev.end
        rules = self.repeat.result(all_day, not ev or ev.all_day == all_day,
                                   not ev or ev.first_day != start.date()) if repeats else ()
        self.draft = Draft(self.calendar.currentData(), title, start, end, all_day, loc, desc,
                           self._reminder_values[self.reminder.currentIndex()], rules,
                           self._emails() if self.guests.text() != self._guest_text else None,
                           self.meet.isChecked() and not self.meet.isHidden(),
                           self.notify.isChecked() and bool(self._emails() or self._had_guests)
                           and (not ev or ev.can_invite))
        self.action = "save"
        self.accept()

    def _delete(self):
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.NoIcon)
        box.setWindowTitle("Elimina evento")
        box.setTextFormat(Qt.TextFormat.PlainText)
        role = QMessageBox.ButtonRole
        series = None
        if self.ev.recurrence:
            box.setText(f"Vuoi eliminare tutta la serie «{self.ev.title}»?")
            box.setInformativeText("Verranno eliminate tutte le date, comprese quelle passate.")
        else:
            box.setText(f"Vuoi eliminare «{self.ev.title}»?")
        if self.ev.recurring_id:
            box.setInformativeText("È un evento ricorrente. Puoi eliminare solo questa data oppure tutta "
                                   "la serie, comprese le date passate.")
            series = box.addButton("Tutta la serie", role.DestructiveRole)
        if self._had_guests and self.ev.can_invite and self.notify.isChecked():
            box.setInformativeText((box.informativeText() + "\n\nGli invitati riceveranno un'email.").strip())
        one = box.addButton("Solo questa data" if series else "Elimina", role.DestructiveRole)
        cancel = box.addButton("Annulla", role.RejectRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        for b in filter(None, (one, series)):
            b.setObjectName("danger")
        box.exec()
        if box.clickedButton() in (one, series) and box.clickedButton():
            self.action = "delete_series" if box.clickedButton() is series else "delete"
            self.accept()
