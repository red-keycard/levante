"""Regole di ripetizione: conversione da e verso il formato RRULE di Google."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

from config import TZ
from models import GIORNI, MESI

CODES = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]
ORDINALI = {1: "primo", 2: "secondo", 3: "terzo", 4: "quarto", -1: "ultimo"}


@dataclass(frozen=True)
class Rule:
    freq: str                        # DAILY, WEEKLY, MONTHLY, YEARLY
    interval: int = 1
    days: frozenset = frozenset()    # solo WEEKLY: 0 = lunedì
    nth: int = 0                     # solo MONTHLY: «il quarto mercoledì»; 0 = stesso giorno del mese
    until: date | None = None
    count: int = 0


def nth_of(d: date) -> int:
    """Posizione del giorno nel mese: 1-4, oppure -1 se cade nella quinta settimana."""
    n = (d.day - 1) // 7 + 1
    return n if n <= 4 else -1


def to_rrule(r: Rule, start: date, all_day: bool) -> str:
    parts = [f"FREQ={r.freq}"]
    if r.interval > 1:
        parts.append(f"INTERVAL={r.interval}")
    if r.freq == "WEEKLY":
        parts.append("BYDAY=" + ",".join(CODES[d] for d in sorted(r.days or {start.weekday()})))
    if r.freq == "MONTHLY" and r.nth:
        parts.append(f"BYDAY={r.nth}{CODES[start.weekday()]}")
    if r.count:
        parts.append(f"COUNT={r.count}")
    elif r.until:
        if all_day:
            parts.append(f"UNTIL={r.until:%Y%m%d}")
        else:   # con un orario, Google vuole l'istante finale in UTC
            end = datetime.combine(r.until, time(23, 59, 59), TZ).astimezone(timezone.utc)
            parts.append(f"UNTIL={end:%Y%m%dT%H%M%SZ}")
    return "RRULE:" + ";".join(parts)


def parse(lines, start: date) -> Rule | None:
    """None se la regola usa opzioni che il dialogo non sa mostrare."""
    rules = [x for x in lines if x.startswith("RRULE:")]
    if len(rules) != 1:
        return None
    try:
        p = dict(x.split("=", 1) for x in rules[0][6:].split(";") if x)
        freq, interval, count = p.pop("FREQ"), int(p.pop("INTERVAL", 1)), int(p.pop("COUNT", 0))
        raw, until = p.pop("UNTIL", ""), None
        if len(raw) == 8:
            until = datetime.strptime(raw, "%Y%m%d").date()
        elif raw:
            until = datetime.strptime(raw.rstrip("Z"), "%Y%m%dT%H%M%S").replace(
                tzinfo=timezone.utc).astimezone(TZ).date()
        if p.pop("WKST", "MO") != "MO" and interval > 1:
            return None
        byday, days, nth = p.pop("BYDAY", ""), frozenset(), 0
        if freq == "WEEKLY":
            days = frozenset(CODES.index(x) for x in byday.split(",")) if byday else frozenset({start.weekday()})
        elif freq == "MONTHLY" and byday:
            nth = int(byday[:-2])
            if CODES.index(byday[-2:]) != start.weekday() or nth not in ORDINALI:
                return None
        elif byday:
            return None
        if int(p.pop("BYMONTHDAY", start.day)) != start.day or int(p.pop("BYMONTH", start.month)) != start.month:
            return None
        if p or freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"):
            return None
        return Rule(freq, interval, days, nth, until, count)
    except (KeyError, ValueError):
        return None


def monthly_labels(d: date) -> list[tuple[str, int]]:
    n, wd = nth_of(d), GIORNI[d.weekday()]
    out = [(f"Il giorno {d.day}", 0), (f"{'La' if d.weekday() == 6 else 'Il'} {_ord(n, d)} {wd}", n)]
    # Il quarto è spesso anche l'ultimo: si offrono entrambe le letture
    if n == 4 and (d + timedelta(days=7)).month != d.month:
        out.append((f"{'L’ultima' if d.weekday() == 6 else 'L’ultimo'} {wd}", -1))
    return [(t.replace("Il ultimo", "L’ultimo").replace("La ultima", "L’ultima"), v) for t, v in out]


def _ord(n, d):
    w = ORDINALI[n]
    return w[:-1] + "a" if d.weekday() == 6 else w


def yearly_label(d: date) -> str:
    return f"{d.day} {MESI[d.month - 1]}"
