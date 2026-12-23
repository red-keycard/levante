"""Avvisi prima degli eventi."""
from datetime import datetime, timedelta

from PySide6.QtCore import QObject, QTimer, Signal

from config import TZ
from models import fmt_day, now
from store import UPCOMING


def minutes_before(ev, mode, calendar) -> tuple:
    """Anticipi, in minuti, con cui avvisare per un evento.

    mode: «google» segue gli avvisi impostati su Google Calendar, un numero
    vale per tutti gli eventi con orario, «no» li disattiva."""
    if mode == "no" or ev.declined:
        return ()
    if mode != "google":
        return () if ev.all_day else (int(mode),)
    if ev.reminders is not None:
        return tuple(m for method, m in ev.reminders if method == "popup")
    return () if ev.all_day else calendar.reminders


def describe(ev, t: datetime) -> str:
    if ev.all_day:
        days = (ev.first_day - t.date()).days
        when = "Oggi" if days <= 0 else "Domani" if days == 1 else fmt_day(ev.first_day).capitalize()
        text = f"{when}, tutto il giorno"
    else:
        left = -(-(ev.start.timestamp() - t.timestamp()) // 60)
        if left <= 0:
            text = f"Inizia adesso, alle {ev.start:%H:%M}"
        elif left < 60:
            text = f"Tra {left:.0f} minut{'o' if left == 1 else 'i'}, alle {ev.start:%H:%M}"
        elif ev.first_day == t.date():
            text = f"Oggi alle {ev.start:%H:%M}"
        elif ev.first_day == t.date() + timedelta(days=1):
            text = f"Domani alle {ev.start:%H:%M}"
        else:
            text = f"{fmt_day(ev.first_day).capitalize()} alle {ev.start:%H:%M}"
    return text + (f"\n{ev.location}" if ev.location else "")


class Notifier(QObject):
    alert = Signal(str, str, object)   # titolo, testo, evento (None se sono più di uno)

    def __init__(self, store, settings):
        super().__init__()
        self.store, self.settings = store, settings
        self.done = settings.get("avvisati", {})   # sopravvive al riavvio: niente doppioni
        self.timer = QTimer(self, interval=15_000)
        self.timer.timeout.connect(self.check)
        self.timer.start()
        store.events_changed.connect(self.check)

    def check(self):
        t = now()
        mode = str(self.settings.data.get("notifiche", "google"))
        due, changed = [], False
        for ev in self.store.events(t.date(), t.date() + timedelta(days=UPCOMING)):
            # Oltre l'inizio l'avviso non serve più (5 minuti di tolleranza)
            expired = t >= (ev.end if ev.all_day else ev.start + timedelta(minutes=5))
            cal = self.store.calendars.get(ev.calendar_id)
            if expired or not cal:
                continue
            keys = [f"{ev.calendar_id}|{ev.id}|{ev.start.isoformat()}|{m}"
                    for m in minutes_before(ev, mode, cal)
                    if ev.start.timestamp() - m * 60 <= t.timestamp()]
            if any(k not in self.done for k in keys):
                due.append(ev)
                changed = True
                self.done.update({k: ev.start.isoformat() for k in keys})
        if changed:
            old = t - timedelta(days=2)
            self.done = {k: s for k, s in self.done.items() if datetime.fromisoformat(s).astimezone(TZ) > old}
            self.settings.set("avvisati", self.done)
        if len(due) > 3:
            self.alert.emit(f"{len(due)} eventi in arrivo", "\n".join(e.title for e in due[:5]), None)
        else:
            for ev in due:
                self.alert.emit(ev.title, describe(ev, t), ev)
