"""Finestra principale: barra superiore, viste e collegamento con i dati."""
from datetime import datetime, time, timedelta

from PySide6.QtCore import QTimer
from PySide6.QtGui import QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMenu, QMessageBox, QPushButton, QStackedWidget, QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

from config import TZ
from models import MESI, add_months, draft_of, fmt_range, midnight, now, today
from settings import set_autostart
from ui.agenda_view import DAYS, AgendaView
from ui.event_dialog import EventDialog
from ui.month_view import MonthView
from ui.sidebar import Sidebar
from ui.theme import crossfade, icon
from ui.tray import Tray
from ui.week_view import WeekView

MONTH, WEEK, AGENDA = range(3)


class MainWindow(QMainWindow):
    def __init__(self, store, settings):
        super().__init__()
        self.settings, self.tray, self._quitting = settings, None, False
        self.store, self.date, self._day = store, today(), today()
        self.setWindowTitle("Levante")
        self.setMinimumSize(1050, 620)
        self.resize(1280, 820)

        self.sidebar = Sidebar(store)
        self.month, self.week, self.agenda = MonthView(store), WeekView(store), AgendaView(store)
        self.stack = QStackedWidget()
        for v in (self.month, self.week, self.agenda):
            self.stack.addWidget(v)
        main = QWidget()
        col = QVBoxLayout(main)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self._topbar())
        col.addWidget(self._banner())
        col.addWidget(self.stack, 1)
        root = QWidget()
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.sidebar)
        row.addWidget(main, 1)
        self.setCentralWidget(root)

        self.sidebar.new_event.connect(self.new_event)
        self.sidebar.date_picked.connect(self.go)
        for v in (self.month, self.week.header, self.week.grid, self.agenda):
            v.open_event.connect(self.open_event)
        for v in (self.month, self.week.header, self.week.grid):
            v.new_at.connect(self.new_at)
            v.moved.connect(self._moved)
        self.sidebar.remove_account.connect(self._remove_account)
        store.notice.connect(self.toast)
        store.events_changed.connect(self._reload)
        store.status.connect(self._status)
        store.problem.connect(self._problem)
        store.write_failed.connect(self._write_failed)
        for keys, fn in (("Ctrl+N", self.new_event), ("Ctrl+Q", self.quit), ("F5", store.retry), ("Ctrl+T", self.go_today),
                         ("Alt+Left", lambda: self.step(-1)), ("Alt+Right", lambda: self.step(1)),
                         ("Ctrl+1", lambda: self.show_view(MONTH)), ("Ctrl+2", lambda: self.show_view(WEEK)),
                         ("Ctrl+3", lambda: self.show_view(AGENDA))):
            QShortcut(QKeySequence(keys), self, activated=fn)
        self.clock = QTimer(self, interval=30_000)
        self.clock.timeout.connect(self._tick)
        self.clock.start()
        self._sync_view()
        self.stack.setFocus()

    # --- costruzione ---
    def _topbar(self):
        bar = QFrame(objectName="topbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(20, 12, 16, 12)
        lay.setSpacing(6)
        b = QPushButton("Oggi", toolTip="Vai a oggi (Ctrl+T)")
        b.clicked.connect(self.go_today)
        lay.addWidget(b)
        lay.addSpacing(6)
        for name, step, tip in (("left", -1, "Indietro (Alt+←)"), ("right", 1, "Avanti (Alt+→)")):
            t = QToolButton(icon=icon(name), toolTip=tip)
            t.clicked.connect(lambda _=False, s=step: self.step(s))
            lay.addWidget(t)
        lay.addSpacing(8)
        self.title = QLabel(objectName="period")
        lay.addWidget(self.title)
        lay.addStretch()
        self.dot = QLabel(objectName="dot")
        self.dot.setFixedSize(8, 8)
        self.status_label = QLabel(objectName="hint")
        lay.addWidget(self.dot)
        lay.addWidget(self.status_label)
        r = QToolButton(icon=icon("refresh"), toolTip="Aggiorna adesso (F5)")
        r.clicked.connect(self.store.retry)
        lay.addWidget(r)
        g = QToolButton(icon=icon("gear"), toolTip="Impostazioni")
        self.options = self._options_menu()
        g.clicked.connect(lambda: self.options.popup(g.mapToGlobal(g.rect().bottomLeft())))
        lay.addWidget(g)
        lay.addSpacing(10)
        seg = QFrame(objectName="segment")
        sl = QHBoxLayout(seg)
        sl.setContentsMargins(3, 3, 3, 3)
        sl.setSpacing(2)
        self.views = QButtonGroup(self)
        for i, name in enumerate(("Mese", "Settimana", "Agenda")):
            v = QPushButton(name, checkable=True, objectName="segmentButton", toolTip=f"Ctrl+{i + 1}")
            self.views.addButton(v, i)
            v.ensurePolished()
            v.setMinimumWidth(v.sizeHint().width())
            sl.addWidget(v)
        self.views.button(MONTH).setChecked(True)
        self.views.idClicked.connect(self.show_view)
        lay.addWidget(seg)
        return bar

    def _options_menu(self):
        menu = QMenu(self)
        menu.addAction("Avvisi sul desktop").setEnabled(False)
        group = QActionGroup(menu)
        current = str(self.settings.data.get("notifiche", "google"))
        for value, text in (("google", "Come su Google Calendar"), ("5", "5 minuti prima di ogni evento"),
                            ("10", "10 minuti prima di ogni evento"), ("15", "15 minuti prima di ogni evento"),
                            ("30", "30 minuti prima di ogni evento"), ("no", "Nessun avviso")):
            a = group.addAction(menu.addAction(text))
            a.setCheckable(True)
            a.setChecked(value == current)
            a.triggered.connect(lambda _=False, v=value: self.settings.set("notifiche", v))
        menu.addAction("Prova un avviso").triggered.connect(
            lambda: self.alert("Avviso di prova", "Gli avvisi di Levante funzionano.", None))
        menu.addSeparator()
        auto = menu.addAction("Avvia insieme al PC")
        auto.setCheckable(True)
        auto.setChecked(self.settings.get("avvio", True))
        auto.toggled.connect(lambda on: (self.settings.set("avvio", on), set_autostart(on)))
        menu.addSeparator()
        menu.addAction("Aggiungi account Google").triggered.connect(self.store.add_account)
        menu.addAction("Esci da Levante\tCtrl+Q").triggered.connect(self.quit)
        return menu

    def _banner(self):
        self.banner = QFrame(objectName="banner")
        lay = QHBoxLayout(self.banner)
        lay.setContentsMargins(20, 9, 12, 9)
        self.banner_text = QLabel(wordWrap=True)
        lay.addWidget(self.banner_text, 1)
        b = QPushButton("Riprova")
        b.clicked.connect(self.store.retry)
        lay.addWidget(b)
        c = QToolButton(icon=icon("close"), toolTip="Nascondi")
        c.clicked.connect(self.banner.hide)
        lay.addWidget(c)
        self.banner.hide()
        return self.banner

    def resizeEvent(self, e):
        super().resizeEvent(e)
        # Finestra stretta: resta solo il pallino, il testo passa nel suggerimento
        self.status_label.setVisible(self.width() >= 1180)

    # --- icona vicino all'orologio, apertura e chiusura ---
    def start(self, hidden, tries=0):
        """Crea l'icona. All'accensione del PC il pannello può non essere ancora pronto."""
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = Tray(self.store)
            self.tray.open_window.connect(self.reveal)
            self.tray.new_event.connect(lambda: (self.reveal(), self.new_event()))
            self.tray.open_event.connect(lambda ev: (self.reveal(), self.open_event(ev)))
            self.tray.quit.connect(self.quit)
            QApplication.setQuitOnLastWindowClosed(False)
        elif tries < 30:
            QTimer.singleShot(2000, lambda: self.start(True, tries + 1))
        elif not self.isVisible():
            self.show()                    # senza icona non ci sarebbe modo di aprirla
        if hidden:
            QApplication.setQuitOnLastWindowClosed(False)
        else:
            self.show()

    def reveal(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if self._quitting or not self.tray:
            e.accept()
            return QApplication.quit()
        e.accept()                         # la finestra si chiude, il programma resta attivo
        if not self.settings.get("icona_spiegata", False):
            self.settings.set("icona_spiegata", True)
            self.tray.notify("Levante resta attivo", "Continua ad avvisarti degli eventi. "
                             "Lo ritrovi nell'icona vicino all'orologio.")

    def quit(self):
        self._quitting = True
        if dlg := QApplication.activeModalWidget():
            dlg.close()
        QApplication.quit()

    def alert(self, title, text, ev):
        if self.tray:
            self.tray.notify(title, text, ev)
        else:
            self.toast(f"{title}: {text.splitlines()[0]}")

    def toast(self, text, undo=None):
        """Messaggio breve in basso, con la possibilità di annullare."""
        for old in self.stack.parentWidget().findChildren(QFrame, "toast"):
            old.hide()
            old.deleteLater()
        t = QFrame(self.stack.parentWidget(), objectName="toast")
        lay = QHBoxLayout(t)
        lay.setContentsMargins(16, 8, 8 if undo else 16, 8)
        lay.addWidget(QLabel(text))
        if undo:
            b = QPushButton("Annulla", objectName="quiet")
            b.clicked.connect(lambda: (t.hide(), t.deleteLater(), undo()))
            lay.addWidget(b)
        t.adjustSize()
        area = t.parentWidget()
        t.move((area.width() - t.width()) // 2, area.height() - t.height() - 22)
        t.show()
        QTimer.singleShot(7000, t, t.deleteLater)

    # --- navigazione ---
    def _sync_view(self):
        """Allinea vista, titolo e calendario piccolo alla data corrente."""
        view = self.stack.currentWidget()
        view.set_date(self.date)
        start, end = view.range()
        self.title.setText(f"{MESI[self.date.month - 1].capitalize()} {self.date.year}"
                           if view is self.month else fmt_range(start, end - timedelta(days=1)))
        self.sidebar.set_date(self.date)
        self.store.set_range(start, end)

    def go(self, d):
        if not 1971 <= d.year <= 2199:
            return
        if d != self.date:
            crossfade(self.stack)
        self.date = d
        self._sync_view()

    def go_today(self):
        self.go(today())

    def step(self, n):
        i = self.stack.currentIndex()
        self.go(add_months(self.date, n) if i == MONTH
                else self.date + timedelta(days=n * (7 if i == WEEK else DAYS)))

    def show_view(self, i):
        self.views.button(i).setChecked(True)
        if i != self.stack.currentIndex():
            crossfade(self.stack)
            self.stack.setCurrentIndex(i)
            self._sync_view()

    def _reload(self):
        view = self.stack.currentWidget()
        view.update() if view is self.month else view.reload()

    def _tick(self):
        """A mezzanotte sposta l'evidenziazione sul nuovo giorno."""
        if today() != self._day:
            if self.date == self._day:
                self.date = today()
            self._day = today()
            self._sync_view()

    # --- stato e messaggi ---
    def _status(self, state, text):
        self.status_label.setText(text)
        self.dot.setToolTip(text)
        self.dot.setProperty("state", state)
        self.dot.style().unpolish(self.dot)
        self.dot.style().polish(self.dot)

    def _problem(self, text):
        self.banner_text.setText(text)
        self.banner.setVisible(bool(text))

    def _write_failed(self, text):
        QMessageBox(QMessageBox.Icon.NoIcon, "Modifica non salvata",
                    f"La modifica non è stata salvata su Google.\n\n{text}",
                    QMessageBox.StandardButton.Ok, self).exec()

    # --- eventi ---
    def new_event(self):
        """Propone la prossima ora piena, nel giorno selezionato."""
        n = now()
        self.new_at(self.date, min(n.hour + 1, 23) * 60 if self.date == today() else 9 * 60)

    def _moved(self, old, new):
        self.store.update(old, draft_of(new))
        what = "Durata modificata" if old.start == new.start else "Evento spostato"
        self.toast(what + (" solo per questa data" if old.recurring_id else ""),
                   lambda: self.store.update(new, draft_of(old)))

    def _remove_account(self, key, email):
        box = QMessageBox(self)
        box.setWindowTitle("Rimuovi account")
        box.setText(f"Vuoi rimuovere {email} da questo PC?")
        box.setInformativeText("I calendari e gli eventi restano su Google: qui non li vedrai più.")
        yes = box.addButton("Rimuovi", QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is yes and key in self.store.accounts:
            self.store.remove_account(key)

    def new_at(self, day, minute, length=60):
        if not any(c.writable for c in self.store.calendars.values()):
            QMessageBox(QMessageBox.Icon.NoIcon, "Levante", "Prima serve l'accesso a Google: i calendari "
                        "non sono ancora stati caricati.", QMessageBox.StandardButton.Ok, self).exec()
            return
        if minute is None:
            args = dict(start=midnight(day), end=midnight(day + timedelta(days=1)), all_day=True)
        else:
            start = datetime.combine(day, time(minute // 60, minute % 60), TZ)
            args = dict(start=start, end=start + timedelta(minutes=length))
        dlg = EventDialog(self.store, self, **args)
        if dlg.exec() and dlg.action == "save":
            self.store.create(dlg.draft)
        dlg.deleteLater()

    def open_event(self, ev):
        if ev.calendar_id not in self.store.calendars:
            return
        dlg = EventDialog(self.store, self, event=ev)
        if dlg.exec():
            if dlg.action == "save":
                self.store.update(dlg.ev, dlg.draft)
            elif dlg.action:
                self.store.delete(dlg.ev, dlg.action == "delete_series")
        dlg.deleteLater()
