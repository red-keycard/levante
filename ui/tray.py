"""Icona vicino all'orologio: prossimi impegni, avvisi, apertura e uscita."""
from datetime import timedelta

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from models import now
from ui.theme import app_icon, icon


class Tray(QObject):
    open_window = Signal()
    open_event = Signal(object)
    new_event = Signal()
    quit = Signal()

    def __init__(self, store):
        super().__init__()
        self.store, self._shown, self._alert = store, None, None
        self.menu = QMenu()
        self.tray = QSystemTrayIcon(app_icon())
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activated)
        self.tray.messageClicked.connect(self._clicked)
        store.events_changed.connect(self.update)
        self.timer = QTimer(self, interval=30_000)
        self.timer.timeout.connect(self.update)
        self.timer.start()
        self.update()
        self.tray.show()

    def _activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_window.emit()

    def notify(self, title, text, ev=None):
        self._alert = ev
        self.tray.showMessage(title, text, app_icon(), 15_000)

    def _clicked(self):
        self.open_event.emit(self._alert) if self._alert else self.open_window.emit()

    def update(self):
        t = now()
        events = [e for e in self.store.events(t.date(), t.date() + timedelta(days=2))
                  if e.end > t and not e.declined]
        events.sort(key=lambda e: (e.first_day > t.date(), e.is_bar, e.start))
        rows = []
        for e in events[:8]:
            hour = "" if e.is_bar else f"{e.start:%H:%M}  "
            rows.append((e.first_day > t.date(), hour + e.title[:48].replace("&", "&&"), e))
        call = next((e for e in events if e.link and not e.all_day and e.start - timedelta(minutes=10) <= t), None)
        state = (t.date(), [(a, b) for a, b, _ in rows], call and call.link)
        if state == self._shown:       # il menu si rifà solo se cambia qualcosa
            return
        self._shown = state
        self.menu.clear()
        if call:
            self.menu.addAction(icon("video"), f"Partecipa: {call.title[:40]}".replace("&", "&&")).triggered.connect(
                lambda _=False, u=call.link: QDesktopServices.openUrl(QUrl(u)))
            self.menu.addSeparator()
        for tomorrow, head in ((False, "Oggi"), (True, "Domani")):
            group = [(label, e) for is_t, label, e in rows if is_t == tomorrow]
            if group or not tomorrow:
                self.menu.addAction(head if group else "Oggi non hai altri impegni").setEnabled(False)
            for label, e in group:
                self.menu.addAction(label).triggered.connect(lambda _=False, x=e: self.open_event.emit(x))
            if group or not tomorrow:
                self.menu.addSeparator()
        self.menu.addAction("Nuovo evento").triggered.connect(lambda: self.new_event.emit())
        self.menu.addAction("Apri Levante").triggered.connect(lambda: self.open_window.emit())
        self.menu.addSeparator()
        self.menu.addAction("Esci").triggered.connect(lambda: self.quit.emit())
        nxt = next((e for e in events if not e.is_bar and e.start > t), None)
        self.tray.setToolTip("Levante" + (
            f"\n{'Domani ' if nxt.first_day > t.date() else ''}{nxt.start:%H:%M}  {nxt.title}" if nxt else ""))
