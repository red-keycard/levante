"""Calcolo degli orari liberi e testo da incollare in un messaggio."""
from datetime import datetime, timedelta

from models import fmt_day, midnight


def find(events, now: datetime, days: int, length: int, first: int, last: int,
         weekends=False, whole_day_busy=False, margin=0):
    """Intervalli liberi di almeno `length` minuti tra le ore `first` e `last` (in minuti).

    Restituisce [(giorno, [(inizio, fine), ...]), ...], con i minuti da mezzanotte."""
    out, day = [], now.date()
    left = days
    while left:
        if weekends or day.weekday() < 5:
            left -= 1
            zero = midnight(day)

            def minute(t):        # confronto sull'orologio, valido anche al cambio dell'ora
                return (t.date() - day).days * 1440 + t.hour * 60 + t.minute
            busy = []
            for e in events:
                if e.declined or e.last_day < day or e.first_day > day:
                    continue
                if e.all_day:
                    if whole_day_busy:
                        busy.append((0, 1440))
                elif not e.free:
                    end = minute(e.end) + (1 if e.end.second else 0)
                    busy.append((minute(e.start) - margin, end + margin))
            at = first
            if day == now.date():   # oggi: almeno mezz'ora da adesso
                at = max(at, minute(now) + 30)
            free = []
            for a, b in sorted(busy) + [(last, last)]:
                a = min(a, last)
                start = -(-at // 15) * 15            # si parte dal quarto d'ora
                if a - start >= length:
                    free.append((start, a // 15 * 15 if a // 15 * 15 - start >= length else a))
                at = max(at, b)
            if free:
                out.append((zero.date(), free))
        day += timedelta(days=1)
    return out


def hhmm(m):
    return f"{m // 60}:{m % 60:02d}"


def message(slots) -> str:
    """slots: [(giorno, inizio, fine), ...] in ordine."""
    lines, last = [], None
    for day, a, b in slots:
        span = f"{hhmm(a)} – {hhmm(b)}"
        if day == last:
            lines[-1] += f", {span}"
        else:
            lines.append(f"• {fmt_day(day)}: {span}")
        last = day
    return "Ecco quando sono disponibile:\n" + "\n".join(lines) if lines else ""
