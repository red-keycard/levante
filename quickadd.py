"""Interpreta frasi in italiano come «cena con Giulia venerdì alle 20»."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from models import GIORNI, MESI, midnight
from recurrence import Rule

_NUM = {"un": 1, "uno": 1, "una": 1, "due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
        "otto": 8, "nove": 9, "dieci": 10, "quindici": 15, "venti": 20, "trenta": 30, "quaranta": 40}
_N = r"(\d{1,3}|" + "|".join(sorted(_NUM, key=len, reverse=True)) + ")"
_ACC = str.maketrans("àèéìòù’", "aeeiou'")
_WD = [g.translate(_ACC) for g in GIORNI]
_W = "(" + "|".join(_WD) + ")"
_M = "(" + "|".join(MESI) + "|" + "|".join(m[:3] for m in MESI) + r")\b\.?"
_PART = r"(?:\s+(mattina|pomeriggio|sera))?"
_T = (r"(?:(\d{1,2})(?:[:.](\d{2}))?(?!\d)(?:\s+e\s+(mezza|mezzo|un quarto|\d{1,2}\b)|\s+meno\s+(un quarto|\d{1,2}\b))?"
      r"(?:\s+(?:di|del|della)\s+(mattina|mattino|pomeriggio|sera|notte))?|(mezzogiorno|mezzanotte|una\b))")
_HOUR = {"mattina": 9, "pomeriggio": 15, "sera": 20}


@dataclass
class Quick:
    title: str
    start: datetime
    end: datetime
    all_day: bool
    location: str = ""
    rule: Rule | None = None
    dated: bool = False     # riconosciuta almeno una data o un orario


def _num(s):
    return int(s) if s.isdigit() else _NUM[s]


def _minutes(g, part=""):
    """Gruppi di _T -> (minuti da mezzanotte, valore senza correzione pomeridiana)."""
    h, m, plus, minus, qual, word = g
    if word:
        v = {"mezzogiorno": 720, "mezzanotte": 0, "una": 780}[word]
        return v, v
    hour, minute = int(h), int(m or 0)
    if plus:
        minute = {"mezza": 30, "mezzo": 30, "un quarto": 15}.get(plus) or int(plus)
    raw = hour * 60 + minute
    if minus:
        raw -= 15 if minus == "un quarto" else int(minus)
    if hour > 24 or minute > 59 or not 0 <= raw <= 1440:
        raise ValueError
    qual = qual or part
    if qual in ("pomeriggio", "sera"):
        return (raw + 720 if hour < 12 else raw), raw
    if qual in ("mattina", "mattino", "notte"):
        return (raw - 720 if qual == "notte" and hour == 12 else raw), raw
    # «alle 3» in un calendario vuol dire quasi sempre le 15; «alle 03» no
    return (raw + 720 if 1 <= hour <= 6 and not h.startswith("0") else raw), raw


def parse(text: str, now: datetime) -> Quick:
    text = " ".join(text.split())
    chars = list(text)
    today = now.date()
    st = {"day": None, "last": None, "a": None, "b": None, "dur": None, "part": "", "rule": None, "whole": False}

    def norm():
        return "".join(chars).lower().translate(_ACC)

    def eat(pattern, fn):
        """Applica fn alla prima corrispondenza e la toglie dal testo."""
        for m in re.finditer(pattern, norm()):
            try:
                fn(m)
            except (ValueError, KeyError, OverflowError):
                continue
            chars[m.start():m.end()] = "\0" * (m.end() - m.start())
            return True
        return False

    def next_wd(i):
        return today + timedelta(days=(i - today.weekday() - 1) % 7 + 1)

    def month_day(d, m, y=None):
        m = next(i for i, x in enumerate(MESI, 1) if x.startswith(m[:3])) if isinstance(m, str) else m
        if y:
            return date(y + 2000 if y < 100 else y, m, d)
        for year in range(today.year, today.year + 5):    # 29 febbraio: il primo anno buono
            try:
                if (r := date(year, m, d)) >= today:
                    return r
            except ValueError:
                if not (d, m) == (29, 2):
                    raise
        raise ValueError

    def day_number(d):
        for i in range(62):
            if (r := today + timedelta(days=i)).day == d:
                return r
        raise ValueError

    # --- ripetizione ---
    def every_wd(m):
        days = [_WD.index(x) for x in re.findall(_W, m.group())]
        first = min((today + timedelta(days=(d - today.weekday()) % 7) for d in days))
        st.update(rule=Rule("WEEKLY", 1, frozenset(days)), day=first)

    def every(m):
        n = _num(m[1]) if m[1] else 1
        st["rule"] = Rule({"g": "DAILY", "s": "WEEKLY", "m": "MONTHLY", "a": "YEARLY"}[m[2][0]], n)
    eat(rf"\b(?:ogni|tutti i|tutte le) {_W}(?:(?:,| e) {_W})*", every_wd) or \
        eat(rf"\bogni (?:{_N} )?(giorno|giorni|settimana|settimane|mese|mesi|anno|anni)\b", every)

    # --- date ---
    def span(m):
        b = month_day(int(m[2]), m[3], int(m[4]) if m[4] else None)
        a = b.replace(day=int(m[1]))
        if a > b:
            raise ValueError
        st.update(day=a, last=b, whole=True)

    def named(m):
        st.update(day=today + timedelta(days={"oggi": 0, "domani": 1, "dopodomani": 2}[m[1]]), part=m[2] or "")

    def tonight(m):
        st.update(day=today, part="sera" if "sera" in m[0] else "pomeriggio" if "pom" in m[0] else "mattina")

    def after(m):
        n, u = _num(m[1]), m[2]
        if u[0] in "om" and not u.startswith("mes"):
            t = now + timedelta(minutes=n * (60 if u[0] == "o" else 1))
            st.update(day=t.date(), a=t.hour * 60 + t.minute)
        elif u.startswith("mes"):
            from models import add_months
            st["day"] = add_months(today, n)
        else:
            st["day"] = today + timedelta(days=n * (7 if u[0] == "s" else 1))
    pre = r"\b(?:(?:il|l'|di|per|questo|questa|prossimo|prossima|entro)\s*)*"
    (eat(rf"\bdal(?:l')?\s*(\d{{1,2}}) al(?:l')?\s*(\d{{1,2}}) {_M}(?:\s+(\d{{4}}))?", span)
     or eat(r"\b(oggi|dopodomani|domani)\b" + _PART, named)
     or eat(r"\b(?:stasera|stamattina|questa (?:sera|mattina)|questo pomeriggio)\b", tonight)
     or eat(rf"\b(?:tra|fra) {_N} (giorno|giorni|settimana|settimane|mese|mesi|ora|ore|minuti|minuto)\b", after)
     or eat(rf"{pre}(?:{_W} )?(\d{{1,2}}|primo) {_M}(?:\s+(\d{{4}}))?",
            lambda m: st.update(day=month_day(1 if m[2] == "primo" else int(m[2]), m[3], int(m[4]) if m[4] else None)))
     or eat(rf"{pre}(?:{_W} )?\b(\d{{1,2}})/(\d{{1,2}})(?:/(\d{{4}}|\d{{2}}))?\b",
            lambda m: st.update(day=month_day(int(m[2]), int(m[3]), int(m[4]) if m[4] else None)))
     or eat(rf"{pre}{_W} (\d{{1,2}})\b(?![:.]\d)", lambda m: st.update(day=day_number(int(m[2]))))
     or eat(rf"{pre}{_W}\b(?: prossimo| prossima)?{_PART}",
            lambda m: st.update(day=next_wd(_WD.index(m[1])), part=m[2] or ""))
     or eat(r"\bil (\d{1,2})\b(?![:./]\d)", lambda m: st.update(day=day_number(int(m[1])))))

    # --- orari ---
    def times(m):
        a, _ = _minutes(m.groups()[:6], st["part"])
        b, raw = _minutes(m.groups()[6:12], st["part"])
        if b <= a:
            b = raw + 720 if a < raw + 720 <= 1440 else raw + 1440
        st.update(a=a, b=b)

    def single(m):
        st["a"] = _minutes(m.groups()[:6], st["part"])[0]
    if st["a"] is None:
        (eat(rf"\bdall[ae']\s*{_T}\s*(?:all[ae']|-|–)\s*{_T}", times)
         or eat(r"\b(\d{1,2}):(\d{2})()()()()\s*[-–]\s*(\d{1,2}):(\d{2})()()()()", times)
         or eat(rf"\b(?:alle ore|dalle ore|alle|dalle|all'|dall'|ore|per le|verso le|a(?= mezz))\s*{_T}", single)
         or eat(r"\b(\d{1,2}):(\d{2})\b()()()()", single))

    # --- durata ---
    def length(m):
        s = m[0]
        if "mezz'ora" in s or "mezzora" in s:
            st["dur"] = 30
        elif m[1] is None:
            st["dur"] = 90 if "mezza" in s else 60
        else:
            n, u = _num(m[1]), m[2]
            if u.startswith("giorn"):
                if st["a"] is not None:
                    raise ValueError
                st.update(last=(st["day"] or today) + timedelta(days=n - 1), whole=True)
                return
            st["dur"] = n * 60 if u[0] in "oh" else n
            if m[3]:
                st["dur"] += 30 if m[3].startswith("mezz") else int(m[3])
        if not 0 < st["dur"] <= 1440:
            st["dur"] = None
            raise ValueError
    eat(rf"\b(?:per|di|durata) (?:mezz'ora|mezzora|un'ora(?: e mezza)?|{_N} ?(ore|ora|h|minuti|min|giorni|giorno)\b"
        r"(?: e (mezza|mezzo|\d{1,2})(?: minuti)?)?)", length)
    eat(r"\btutto il giorno\b", lambda m: st.update(whole=True))

    # --- luogo: dopo «@» o «presso», fino alla prossima parte riconosciuta ---
    place = ""
    if m := re.search(r"(?:@|\bpresso )\s*([^\0]+)", "".join(chars), re.I):
        place = m[1].strip(" ,.-")
        chars[m.start():m.end()] = "\0" * (m.end() - m.start())

    title = re.sub(r"[\0\s]+", " ", "".join(chars)).strip(" ,;-")
    title = re.sub(r"^(?:aggiungi|crea|segna|ricordami(?: di| che)?)\s+", "", title, flags=re.I)
    title = re.sub(r"(?:\s+|^)(?:il|di|per|a|e|alle|del|al)$", "", title, flags=re.I).strip(" ,;-")
    title = title[:1].upper() + title[1:]

    dated = any(st[k] is not None for k in ("day", "a", "rule")) or st["whole"]
    minute = st["a"]
    if minute is None and st["part"] and not st["whole"]:
        minute = _HOUR[st["part"]] * 60
    day = st["day"]
    if minute is None and (st["whole"] or day or st["rule"]) and st["dur"] is None:
        day = day or today
        return Quick(title, midnight(day), midnight((st["last"] or day) + timedelta(days=1)), True, place,
                     _fit(st["rule"], day), dated)
    if minute is None:                 # solo un titolo, o una durata: la prossima ora piena
        minute = min(now.hour + 1, 23) * 60 if (day or today) == today else 540
    past = minute <= now.hour * 60 + now.minute
    if day is None:
        day = today + timedelta(days=past)
    elif day == today and past and st["rule"] and st["rule"].days:
        day = min(next_wd(i) for i in st["rule"].days)
    start = midnight(day) + timedelta(minutes=minute)
    end = midnight(day) + timedelta(minutes=st["b"] if st["b"] is not None else minute + (st["dur"] or 60))
    return Quick(title, start, end, False, place, _fit(st["rule"], day), dated)


def _fit(rule, day):
    """Una ripetizione settimanale deve comprendere il giorno di inizio."""
    if rule and rule.freq == "WEEKLY" and day.weekday() not in rule.days:
        return Rule("WEEKLY", rule.interval, rule.days | {day.weekday()})
    return rule
