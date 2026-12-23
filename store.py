"""Account, cache degli eventi e sincronizzazione in background."""
import queue
import time
from dataclasses import replace
from datetime import date, timedelta

from PySide6.QtCore import QObject, QThread, QTimer, Signal, Slot

from auth import AppError, Auth, LoginNeeded, OfflineError
from calendar_api import CalendarClient
from config import SYNC_MINUTES, TOKEN_FILE, log
from models import Event, add_months, months_between, now, sort_key, today

UPCOMING = 29   # giorni sempre caricati, per gli avvisi e l'icona vicino all'orologio


class Worker(QThread):
    """Thread che parla con Google per un account, un lavoro alla volta."""
    finished_job = Signal(object, object, object)   # callback, risultato, errore

    def __init__(self):
        super().__init__()
        self.jobs = queue.Queue()

    def run(self):
        while (job := self.jobs.get()) is not None:
            fn, callback = job
            try:
                result, error = fn(), None
            except AppError as e:
                result, error = None, e
            except Exception:
                log.exception("Errore imprevisto")
                result, error = None, AppError("Si è verificato un errore imprevisto. I dettagli sono in app.log.")
            self.finished_job.emit(callback, result, error)


class Account:
    def __init__(self, key, email, client):
        self.key, self.email, self.client = key, email, client
        self.worker = Worker()
        self.error = None
        self.loaded = False

    def load(self):
        """Eseguito nel thread: elenco dei calendari, controllando di chi è l'accesso."""
        cals = self.client.calendars()
        email = next((c.id for c in cals if c.primary), self.email or "Account Google")
        if self.email and email != self.email:
            self.client.auth.invalidate()
            self.client.auth.blocked = True
            raise LoginNeeded(f"Nel browser hai scelto {email}, ma qui serve {self.email}. Premi «Riprova».")
        self.client.auth.email = email
        return email, [replace(c, account=self.key) for c in cals]


def google_client(key, email, on_browser):
    """Il primo account usa token.json, gli altri token-2.json, token-3.json..."""
    path = TOKEN_FILE.with_name(f"token-{key}.json") if key else TOKEN_FILE
    return CalendarClient(Auth(on_browser, path, email))


class Store(QObject):
    calendars_changed = Signal()
    events_changed = Signal()
    status = Signal(str, str)      # stato (ok, sync, error, login), testo
    problem = Signal(str)          # messaggio da mostrare; vuoto = nessun problema
    write_failed = Signal(str)
    notice = Signal(str)           # conferma breve
    browser_opened = Signal(str)   # email; emesso dai thread di lavoro

    def __init__(self, settings, make_client=google_client):
        super().__init__()
        self.settings, self.make_client = settings, make_client
        self.calendars = {}
        self.cache = {}            # (calendario, primo del mese) -> (istante, eventi)
        self.range = None
        self.pending = self.pending_writes = 0
        self.generation = 0        # serve a scartare i caricamenti superati
        self.hidden = settings.get("nascosti", {})
        self.accounts, self._retired = {}, []
        for a in settings.get("account", [{"key": "", "email": ""}]):
            self._open(a["key"], a["email"])
        self.browser_opened.connect(self._browser)
        self.timer = QTimer(self, interval=SYNC_MINUTES * 60_000)
        self.timer.timeout.connect(self.refresh)
        # Senza rete si riprova più spesso, così dopo una sospensione torna subito a posto
        self.offline_timer = QTimer(self, interval=30_000, singleShot=True)
        self.offline_timer.timeout.connect(self.refresh)

    # --- avvio e chiusura ---
    def start(self):
        for acc in self.accounts.values():
            acc.worker.start()
        self.timer.start()
        self.refresh()

    def stop(self) -> bool:
        """Chiude i thread. Falso se qualcuno non ha finito in tempo."""
        self.timer.stop()
        self.offline_timer.stop()
        self.generation += 1
        for acc in self.accounts.values():
            acc.client.auth.close()
            acc.worker.jobs.put(None)
        limit = 30_000 if self.pending_writes else 2_500
        return all([acc.worker.wait(limit) for acc in [*self.accounts.values(), *self._retired]])

    # --- account ---
    def _open(self, key, email):
        acc = Account(key, email, self.make_client(
            key, email, lambda: self.browser_opened.emit(self.accounts[key].email if key in self.accounts else email)))
        acc.worker.finished_job.connect(self._job_done)
        self.accounts[key] = acc
        return acc

    def _save_accounts(self):
        self.settings.set("account", [{"key": a.key, "email": a.email}
                                      for a in self.accounts.values() if a.email])

    def add_account(self):
        waiting = next((a for a in self.accounts.values() if not a.email), None)
        if waiting:                       # già in corso: si riapre il browser
            return self.retry()
        n = 2
        while str(n) in self.accounts:
            n += 1
        acc = self._open(str(n), "")
        acc.client.auth.invalidate()      # eventuale resto di un tentativo precedente
        acc.worker.start()
        self.calendars_changed.emit()
        self._load_account(acc)

    def remove_account(self, key):
        """Dimentica l'account su questo PC; su Google non cambia nulla."""
        acc = self.accounts.pop(key)
        acc.client.auth.close()
        self._retired.append(acc)

        def closed():
            acc.client.auth.invalidate()  # solo ora il thread non può più riscrivere il token
            if acc in self._retired:
                self._retired.remove(acc)
        acc.worker.finished.connect(closed)
        acc.worker.jobs.put(None)
        gone = {c for c, cal in self.calendars.items() if cal.account == key}
        self.calendars = {c: cal for c, cal in self.calendars.items() if c not in gone}
        self.cache = {k: v for k, v in self.cache.items() if k[0] not in gone}
        self._save_accounts()
        self.calendars_changed.emit()
        self.events_changed.emit()
        self._report()
        self.refresh()    # un calendario condiviso può ricomparire da un altro account

    def _browser(self, email):
        self.status.emit("login", "Completa l'accesso nel browser")
        who = f" con {email}" if email else ""
        self.problem.emit(f"Completa l'accesso{who} nella pagina aperta nel browser. "
                          "Se l'hai chiusa, premi «Riprova».")

    # --- calendari mostrati o nascosti a mano ---
    def is_visible(self, cal_id):
        cal = self.calendars.get(cal_id)
        return bool(cal) and not self.hidden.get(cal_id, not cal.selected)

    def set_visible(self, cal_id, visible):
        self.hidden[cal_id] = not visible
        self.settings.set("nascosti", self.hidden)
        self.events_changed.emit()
        self._load()

    # --- coda dei lavori ---
    def _submit(self, acc, fn, callback):
        self.pending += 1
        self.status.emit("sync", "Sincronizzazione…")

        def guarded(result, error):
            if self.accounts.get(acc.key) is acc:   # account rimosso nel frattempo
                callback(result, error)
        acc.worker.jobs.put((fn, guarded))

    @Slot(object, object, object)
    def _job_done(self, callback, result, error):
        self.pending -= 1
        callback(result, error)
        self._report()

    def _fail(self, acc, error):
        acc.error = error
        if isinstance(error, OfflineError):
            self.offline_timer.start()

    def _report(self):
        """Riassume in un solo messaggio lo stato di tutti gli account."""
        if any(a.client.auth.waiting for a in self.accounts.values()):
            return
        bad = [a for a in self.accounts.values() if a.error]
        if bad:
            e = bad[0].error
            name = f"{bad[0].email}: " if len(self.accounts) > 1 and bad[0].email \
                and not isinstance(e, OfflineError) else ""
            self.status.emit("error", "Non in linea" if isinstance(e, OfflineError) else
                             "Accesso richiesto" if isinstance(e, LoginNeeded) else "Non sincronizzato")
            self.problem.emit(name + str(e))
        elif not self.pending:
            self.problem.emit("")
            self.status.emit("ok", f"Aggiornato alle {now():%H:%M}" if self.accounts else "Nessun account")

    # --- lettura ---
    def retry(self):
        """Aggiornamento chiesto dall'utente: può riaprire il browser."""
        for acc in self.accounts.values():
            auth = acc.client.auth
            if auth.waiting:
                auth.cancel()
                auth.blocked = False
                self._load_account(acc)
            auth.blocked = False
        self.refresh()

    def refresh(self):
        self.cache = {k: (0, evs) for k, (_, evs) in self.cache.items()}   # tutto da rileggere
        for acc in self.accounts.values():
            if not acc.client.auth.waiting:
                self._load_account(acc)

    def _load_account(self, acc):
        self._submit(acc, acc.load, lambda r, e: self._got_calendars(acc, r, e))

    def _got_calendars(self, acc, result, error):
        if error:
            return self._fail(acc, error)
        email, cals = result
        if not acc.email:
            if any(a.email == email for a in self.accounts.values()):
                self.remove_account(acc.key)
                return self.notice.emit(f"{email} è già collegato")
            acc.email = email
            self._save_accounts()
        acc.error, acc.loaded = None, True
        # Lo stesso calendario può comparire in due account: se ne tiene uno solo,
        # preferendo quello con cui si può scrivere.
        others = {i: c for i, c in self.calendars.items() if c.account != acc.key}
        mine = {c.id: c for c in cals if c.id not in others or (c.writable and not others[c.id].writable)}
        merged = {i: c for i, c in others.items() if i not in mine} | mine
        order = list(self.accounts)
        self.calendars = dict(sorted(merged.items(), key=lambda kv: order.index(kv[1].account)))
        self.calendars_changed.emit()
        self._load()
        self.events_changed.emit()

    def set_range(self, start: date, end: date):
        """Periodo visibile [start, end): carica solo ciò che manca o è vecchio."""
        self.range = (start, end)
        if any(isinstance(a.error, OfflineError) for a in self.accounts.values()):
            self.refresh()
        else:
            self._load()

    def _load(self):
        self.generation += 1
        gen, limit = self.generation, time.monotonic() - SYNC_MINUTES * 60
        t = today()
        wanted = set(months_between(t, t + timedelta(days=UPCOMING)))
        if self.range:
            wanted |= set(months_between(*self.range))
        for cal_id, cal in self.calendars.items():
            acc = self.accounts[cal.account]
            if acc.error or not self.is_visible(cal_id):
                continue
            groups = []            # mesi consecutivi: una sola richiesta
            for m in sorted(wanted):
                if self.cache.get((cal_id, m), (0,))[0] <= max(limit, 0):
                    if groups and add_months(groups[-1][-1], 1) == m:
                        groups[-1].append(m)
                    else:
                        groups.append([m])
            for g in groups:
                first, end = g[0], add_months(g[-1], 1)
                self._submit(
                    acc, lambda a=acc, c=cal_id, x=first, y=end:
                        a.client.events(c, x, y) if gen == self.generation and not a.error else None,
                    lambda evs, err, a=acc, c=cal_id, x=first, y=end: self._got_events(a, c, x, y, evs, err))

    def _got_events(self, acc, cal_id, first, end, events, error):
        if error:
            return self._fail(acc, error)
        # Richiesta superata, oppure c'è una modifica in corso e i dati sarebbero vecchi
        if events is None or self.pending_writes:
            return
        for m in months_between(first, end):
            nxt = add_months(m, 1)
            self.cache[cal_id, m] = (time.monotonic(), [
                e for e in events if e.first_day < nxt and e.last_day >= m])
        self.events_changed.emit()

    def events(self, start: date, end: date):
        """Eventi visibili in [start, end), presi dalla cache."""
        found = {}
        for m in months_between(start, end):
            for cal_id in self.calendars:
                if self.is_visible(cal_id):
                    for e in self.cache.get((cal_id, m), (0, []))[1]:
                        if e.first_day < end and e.last_day >= start:
                            found[cal_id, e.id] = e
        return sorted(found.values(), key=sort_key)

    def color(self, ev):
        cal = self.calendars.get(ev.calendar_id)
        return cal.color if cal else "#6d7cff"

    def can_edit(self, ev):
        cal = self.calendars.get(ev.calendar_id)
        return bool(cal and cal.writable and not ev.locked)

    def fetch_series(self, ev, callback):
        """Legge l'evento che descrive la serie; callback(evento, errore)."""
        acc = self.accounts[self.calendars[ev.calendar_id].account]
        self._submit(acc, lambda: acc.client.series(ev), callback)

    # --- scrittura ---
    def create(self, draft):
        shown = None if draft.recurrence else Event(
            f"tmp-{time.monotonic_ns()}", draft.calendar_id, draft.title, draft.start, draft.end,
            draft.all_day, draft.location, draft.description, locked=True)
        self._write(lambda c: c.create(draft), {draft.calendar_id}, None, shown)

    def update(self, original, draft):
        series = bool(original.recurrence or draft.recurrence)
        shown = None if series else replace(
            original, calendar_id=draft.calendar_id, title=draft.title, start=draft.start, end=draft.end,
            all_day=draft.all_day, location=draft.location, description=draft.description,
            reminders=draft.reminders)
        self._write(lambda c: c.update(original, draft), {original.calendar_id, draft.calendar_id},
                    None if series else original.id, shown)

    def delete(self, ev, whole_series=False):
        self._write(lambda c: c.delete(ev, whole_series), {ev.calendar_id}, ev.id, None)

    def _write(self, fn, cal_ids, old_id, shown):
        """Mostra subito il risultato e lo invia a Google; se fallisce torna com'era."""
        cal = next((self.calendars[c] for c in cal_ids if c in self.calendars), None)
        if not cal:
            return self.write_failed.emit("Il calendario non è più disponibile.")
        acc = self.accounts[cal.account]
        before = {k: v for k, v in self.cache.items() if k[0] in cal_ids}
        for k, (_t, evs) in before.items():
            evs = [e for e in evs if e.id != old_id]
            if shown and k[0] == shown.calendar_id and shown.first_day < add_months(k[1], 1) \
                    and shown.last_day >= k[1]:
                evs.append(shown)
            self.cache[k] = (0, evs)
        self.pending_writes += 1
        self.generation += 1
        acc.client.auth.blocked = False
        self.events_changed.emit()

        def done(_, error):
            self.pending_writes -= 1
            if error:
                self.cache.update({k: (0, evs) for k, (_t, evs) in before.items()})
                self.events_changed.emit()
                self.write_failed.emit(str(error))
                if isinstance(error, (OfflineError, LoginNeeded)):
                    return self._fail(acc, error)
            self._load()
        self._submit(acc, lambda: fn(acc.client), done)
