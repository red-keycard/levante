"""Strutture dati e calcoli sulle date, senza dipendenze da Qt o da Google."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from config import TZ

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]
GIORNI = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"]


@dataclass
class Calendar:
    id: str
    name: str
    color: str
    writable: bool
    primary: bool = False
    selected: bool = True
    reminders: tuple = ()    # minuti di anticipo degli avvisi predefiniti
    account: str = ""        # account Google da cui proviene


@dataclass
class Event:
    id: str
    calendar_id: str
    title: str
    start: datetime          # sempre con fuso Europe/Rome
    end: datetime            # estremo escluso, anche per gli eventi di tutto il giorno
    all_day: bool
    location: str = ""
    description: str = ""
    recurring_id: str = ""   # id della serie, se è una ricorrenza
    reminders: tuple | None = None   # ((metodo, minuti), ...); None = predefiniti
    recurrence: tuple = ()   # righe RRULE, presenti solo sull'evento che descrive la serie
    declined: bool = False
    free: bool = False       # segnato come «disponibile»: non occupa tempo
    link: str = ""           # videochiamata
    attendees: tuple = ()    # invitati, come li descrive Google
    can_invite: bool = True  # falso se l'evento è organizzato da altri
    locked: bool = False     # tipi speciali (compleanni, da Gmail...) non modificabili

    @property
    def first_day(self) -> date:
        return self.start.date()

    @property
    def last_day(self) -> date:
        if self.end <= self.start:
            return self.start.date()
        return (self.end - timedelta(microseconds=1)).date()

    @property
    def is_bar(self) -> bool:
        """Vero se va disegnato come barra (tutto il giorno o su più giorni)."""
        return self.all_day or self.last_day > self.first_day


@dataclass
class Draft:
    """Dati inseriti nel dialogo, da scrivere su Google."""
    calendar_id: str
    title: str
    start: datetime
    end: datetime
    all_day: bool
    location: str
    description: str
    reminders: tuple | None = None
    recurrence: tuple = ()
    attendees: tuple | None = None   # indirizzi email; None = invariati
    add_meet: bool = False
    notify: bool = False             # avvisa gli invitati per email


def now() -> datetime:
    return datetime.now(TZ)


def today() -> date:
    return now().date()


def midnight(d: date) -> datetime:
    return datetime.combine(d, time(), TZ)


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    nxt = date(y + (m == 11), (m + 1) % 12 + 1, 1)
    return date(y, m + 1, min(d.day, (nxt - timedelta(days=1)).day))


def months_between(start: date, end: date) -> list[date]:
    """Primi giorni dei mesi toccati dall'intervallo [start, end)."""
    out, m = [], start.replace(day=1)
    while m < end:
        out.append(m)
        m = add_months(m, 1)
    return out


def sort_key(ev: Event):
    return (not ev.is_bar, ev.start, ev.first_day - ev.last_day, ev.title.lower())


def assign_lanes(events, first: date, days: int):
    """Dispone gli eventi su righe senza sovrapposizioni in un gruppo di giorni.

    Restituisce tuple (evento, riga, colonna iniziale, colonna finale)."""
    last = first + timedelta(days=days - 1)
    lanes: list[set[int]] = []
    out = []
    for ev in sorted(events, key=sort_key):
        if ev.last_day < first or ev.first_day > last:
            continue
        a = max(0, (ev.first_day - first).days)
        b = min(days - 1, (ev.last_day - first).days)
        cols = set(range(a, b + 1))
        for i, used in enumerate(lanes):
            if not used & cols:
                break
        else:
            i = len(lanes)
            lanes.append(set())
        lanes[i] |= cols
        out.append((ev, i, a, b))
    return out


def assign_columns(segments):
    """Affianca gli eventi che si sovrappongono nello stesso giorno.

    segments: (evento, minuto inizio, minuto fine). Restituisce
    (evento, inizio, fine, colonna, numero di colonne)."""
    out, group, ends = [], [], []

    def flush():
        out.extend((ev, a, b, c, len(ends)) for ev, a, b, c in group)
        group.clear()
        ends.clear()

    for ev, a, b in sorted(segments, key=lambda s: (s[1], -s[2])):
        if ends and a >= max(ends):
            flush()
        for c, e in enumerate(ends):
            if a >= e:
                ends[c] = b
                break
        else:
            c = len(ends)
            ends.append(b)
        group.append((ev, a, b, c))
    flush()
    return out


def fmt_day(d: date) -> str:
    return f"{GIORNI[d.weekday()]} {d.day} {MESI[d.month - 1]}"


def fmt_range(a: date, b: date) -> str:
    """Es. «21 – 27 dicembre 2026» oppure «28 dic 2026 – 3 gen 2027»."""
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day} – {b.day} {MESI[a.month - 1]} {a.year}"
    left = f"{a.day} {MESI[a.month - 1][:3]}" + (f" {a.year}" if a.year != b.year else "")
    return f"{left} – {b.day} {MESI[b.month - 1][:3]} {b.year}"


def fmt_when(ev: Event) -> str:
    if ev.all_day:
        if ev.first_day == ev.last_day:
            return f"{fmt_day(ev.first_day).capitalize()}, tutto il giorno"
        return f"Da {fmt_day(ev.first_day)} a {fmt_day(ev.last_day)}"
    if ev.first_day == ev.last_day:
        return f"{fmt_day(ev.first_day).capitalize()}, {ev.start:%H:%M} – {ev.end:%H:%M}"
    return f"{fmt_day(ev.first_day).capitalize()} {ev.start:%H:%M} – {fmt_day(ev.last_day)} {ev.end:%H:%M}"


def draft_of(ev: Event) -> Draft:
    return Draft(ev.calendar_id, ev.title, ev.start, ev.end, ev.all_day, ev.location,
                 ev.description, ev.reminders, ev.recurrence)
