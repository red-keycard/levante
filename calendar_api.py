"""Chiamate alla Google Calendar API v3."""
import json
import re
import uuid
from datetime import date, datetime
from urllib.parse import urlsplit

from auth import AppError, LoginNeeded, OfflineError
from config import TZ, TZ_NAME, log
from models import Calendar, Draft, Event, midnight


def _reasons(err) -> set[str]:
    """Codici di errore restituiti da Google, es. {'rateLimitExceeded'}."""
    try:
        body = json.loads(err.content)["error"]
        found = {e.get("reason", "") for e in body.get("errors", [])}
        return found | {d.get("reason", "") for d in body.get("details", [])}
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()


def translate(err) -> AppError:
    """Traduce un errore HTTP di Google in un messaggio comprensibile."""
    status, why = err.resp.status, _reasons(err)
    if why & {"accessNotConfigured", "SERVICE_DISABLED"}:
        return AppError("La Google Calendar API non è abilitata nel progetto. Abilitala nella Google "
                        "Cloud Console (Libreria), aspetta qualche minuto e riprova.")
    if status == 429 or why & {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}:
        return AppError("Troppe richieste a Google in poco tempo. Aspetta un minuto e riprova.")
    if status == 403:
        return AppError("Non hai i permessi per modificare questo evento o calendario.")
    if status in (404, 410):
        return AppError("Questo evento non esiste più su Google Calendar.")
    if status == 400:
        return AppError("Google non ha accettato i dati dell'evento. Controlla date e orari.")
    if status >= 500:
        return AppError("Google Calendar non risponde in questo momento. Riprova tra poco.")
    return AppError("Si è verificato un problema con Google Calendar. I dettagli sono in app.log.")


# Solo servizi noti: un indirizzo qualsiasi nella descrizione non diventa un pulsante
CALL_HOSTS = ("meet.google.com", "zoom.us", "teams.microsoft.com", "teams.live.com", "webex.com", "whereby.com")


def call_link(raw: dict) -> str:
    """Indirizzo della videochiamata, dai dati di Google o dal testo dell'evento."""
    points = raw.get("conferenceData", {}).get("entryPoints", ())
    found = [raw.get("hangoutLink", "")] + [p.get("uri", "") for p in points if p.get("entryPointType") == "video"]
    found += re.findall(r"https://[^\s<>\"']+", f"{raw.get('location', '')} {raw.get('description', '')}")
    for url in found:
        try:
            u = urlsplit(url.replace("&amp;", "&").rstrip(".,;)"))
            host = u.hostname or ""
        except ValueError:
            continue
        if u.scheme == "https" and len(u.path) > 1 and any(host == h or host.endswith("." + h) for h in CALL_HOSTS):
            return u.geturl()
    return ""


def parse_event(raw: dict, calendar_id: str) -> Event | None:
    if raw.get("status") == "cancelled" or "start" not in raw:
        return None
    s, e = raw["start"], raw["end"]
    all_day = "date" in s
    if all_day:
        start, end = (midnight(date.fromisoformat(x["date"])) for x in (s, e))
    else:
        start, end = (datetime.fromisoformat(x["dateTime"]).astimezone(TZ) for x in (s, e))
    return Event(
        id=raw["id"], calendar_id=calendar_id,
        title=raw.get("summary") or ("Occupato" if raw.get("visibility") == "private" else "(Senza titolo)"),
        start=start, end=end, all_day=all_day,
        location=raw.get("location", ""), description=raw.get("description", ""),
        recurring_id=raw.get("recurringEventId", ""),
        reminders=_reminders(raw.get("reminders")),
        recurrence=tuple(raw.get("recurrence", ())),
        declined=any(a.get("self") and a.get("responseStatus") == "declined"
                     for a in raw.get("attendees", ())),
        free=raw.get("transparency") == "transparent",
        link=call_link(raw), attendees=tuple(raw.get("attendees", ())),
        can_invite=raw.get("organizer", {}).get("self", False) and not raw.get("attendeesOmitted", False),
        locked=raw.get("eventType", "default") != "default")


def _reminders(raw):
    if not raw or raw.get("useDefault", True):
        return None
    return tuple((o["method"], o["minutes"]) for o in raw.get("overrides", ()))


def _reminders_body(value) -> dict:
    if value is None:
        return {"useDefault": True}
    return {"useDefault": False, "overrides": [{"method": m, "minutes": n} for m, n in value]}


def _new_meet():
    return {"createRequest": {"requestId": uuid.uuid4().hex, "conferenceSolutionKey": {"type": "hangoutsMeet"}}}


def _extra(d: Draft) -> dict:
    """Parametri della richiesta: email agli invitati ed eventuale link Meet."""
    return {"sendUpdates": "all" if d.notify else "none"} | ({"conferenceDataVersion": 1} if d.add_meet else {})


def _when(moment: datetime, all_day: bool, patch: bool) -> dict:
    if all_day:
        out, other = {"date": moment.date().isoformat()}, ("dateTime", "timeZone")
    else:
        out, other = {"dateTime": moment.isoformat(), "timeZone": TZ_NAME}, ("date",)
    # In modifica i campi dell'altro tipo vanno azzerati, altrimenti Google
    # rifiuta il passaggio da «orario» a «tutto il giorno» e viceversa.
    return out | {k: None for k in other} if patch else out


def build_body(d: Draft, original: Event | None = None) -> dict:
    """Corpo della richiesta; in modifica contiene solo i campi cambiati."""
    if original is None:
        body = {"summary": d.title, "location": d.location, "description": d.description,
                "start": _when(d.start, d.all_day, False), "end": _when(d.end, d.all_day, False),
                "reminders": _reminders_body(d.reminders)}
        if d.recurrence:
            body["recurrence"] = list(d.recurrence)
        if d.attendees:
            body["attendees"] = [{"email": x} for x in d.attendees]
        if d.add_meet:
            body["conferenceData"] = _new_meet()
        return body
    body = {}
    if d.attendees is not None:
        # Chi era già invitato conserva la sua risposta; le sale prenotate restano
        old = {a.get("email", "").lower(): a for a in original.attendees}
        people = [old.get(x.lower(), {"email": x}) for x in d.attendees]
        people += [a for a in original.attendees if a.get("resource") and a not in people]
        if people != list(original.attendees):
            body["attendees"] = people
    if d.add_meet:
        body["conferenceData"] = _new_meet()
    if d.title != original.title:
        body["summary"] = d.title
    if d.location != original.location:
        body["location"] = d.location
    if d.description != original.description:
        body["description"] = d.description
    if d.reminders != original.reminders:
        body["reminders"] = _reminders_body(d.reminders)
    if d.recurrence != original.recurrence:
        body["recurrence"] = list(d.recurrence)
    # Una ripetizione ha bisogno del fuso orario: in quel caso si inviano anche le date
    if "recurrence" in body or (
            (d.start, d.end, d.all_day) != (original.start, original.end, original.all_day)):
        body["start"] = _when(d.start, d.all_day, True)
        body["end"] = _when(d.end, d.all_day, True)
    return body


class CalendarClient:
    """Tutti i metodi bloccano: vanno chiamati dal thread di sincronizzazione."""

    def __init__(self, auth):
        self.auth = auth
        self._creds = self._service = None

    def _api(self):
        creds = self.auth.credentials()
        if creds is not self._creds:
            import httplib2
            from google_auth_httplib2 import AuthorizedHttp
            from googleapiclient.discovery import build
            http = AuthorizedHttp(creds, http=httplib2.Http(timeout=20))
            self._service = build("calendar", "v3", http=http, cache_discovery=False)
            self._creds = creds
        return self._service

    def _run(self, make, retries=0):
        """Esegue la richiesta creata da make(servizio), traducendo gli errori.

        retries vale solo per le letture: ripetere una scrittura dopo un errore
        del server potrebbe creare un doppione."""
        import httplib2
        from google.auth.exceptions import RefreshError, TransportError
        from googleapiclient.errors import HttpError
        for attempt in (1, 2):
            try:
                return make(self._api()).execute(num_retries=retries)
            except AppError:
                raise
            except HttpError as e:
                log.error("Errore API %s %s", e.resp.status, sorted(_reasons(e)))
                expired = e.resp.status == 401 or _reasons(e) & {
                    "insufficientPermissions", "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}
                if not expired:
                    raise translate(e) from e
            except RefreshError:
                log.warning("Token rifiutato durante una richiesta")
            except (TransportError, httplib2.HttpLib2Error, OSError) as e:
                log.warning("Rete non disponibile: %s", type(e).__name__)
                raise OfflineError() from None
            # Token non più valido: si rifà l'accesso e si riprova una volta
            self.auth.invalidate()
        raise LoginNeeded()

    def calendars(self) -> list[Calendar]:
        out, page = [], None
        while True:
            res = self._run(lambda s: s.calendarList().list(pageToken=page), 3)
            for c in res.get("items", []):
                out.append(Calendar(
                    id=c["id"], name=c.get("summaryOverride") or c.get("summary", c["id"]),
                    color=c.get("backgroundColor", "#6d7cff"),
                    writable=c.get("accessRole") in ("owner", "writer"),
                    primary=c.get("primary", False), selected=c.get("selected", False),
                    reminders=tuple(r["minutes"] for r in c.get("defaultReminders", ())
                                    if r.get("method") == "popup")))
            page = res.get("nextPageToken")
            if not page:
                return sorted(out, key=lambda c: (not c.primary, not c.writable, c.name.lower()))

    def events(self, calendar_id: str, start: date, end: date) -> list[Event]:
        out, page = [], None
        while True:
            res = self._run(lambda s: s.events().list(
                calendarId=calendar_id, timeMin=midnight(start).isoformat(),
                timeMax=midnight(end).isoformat(), singleEvents=True, orderBy="startTime",
                timeZone=TZ_NAME, maxResults=2500, pageToken=page), 3)
            out += [ev for raw in res.get("items", []) if (ev := parse_event(raw, calendar_id))]
            page = res.get("nextPageToken")
            if not page:
                return out

    def search(self, calendar_id: str, text: str, start: date, end: date) -> list[Event]:
        res = self._run(lambda s: s.events().list(
            calendarId=calendar_id, q=text, timeMin=midnight(start).isoformat(),
            timeMax=midnight(end).isoformat(), singleEvents=True, orderBy="startTime",
            timeZone=TZ_NAME, maxResults=2500), 3)
        return [ev for raw in res.get("items", []) if (ev := parse_event(raw, calendar_id))]

    def series(self, ev: Event) -> Event:
        """L'evento che descrive l'intera serie, con la regola di ripetizione."""
        return parse_event(self._run(lambda s: s.events().get(
            calendarId=ev.calendar_id, eventId=ev.recurring_id), 3), ev.calendar_id)

    def create(self, draft: Draft):
        self._run(lambda s: s.events().insert(calendarId=draft.calendar_id, body=build_body(draft), **_extra(draft)))
        log.info("Evento creato")

    def update(self, original: Event, draft: Draft):
        if draft.calendar_id != original.calendar_id:
            self._run(lambda s: s.events().move(
                calendarId=original.calendar_id, eventId=original.id, destination=draft.calendar_id,
                sendUpdates="all" if draft.notify else "none"))
        body = build_body(draft, original)
        if body:
            self._run(lambda s: s.events().patch(
                calendarId=draft.calendar_id, eventId=original.id, body=body, **_extra(draft)))
        log.info("Evento modificato")

    def delete(self, ev: Event, whole_series: bool, notify: bool = False):
        target = ev.recurring_id if whole_series and ev.recurring_id else ev.id
        self._run(lambda s: s.events().delete(calendarId=ev.calendar_id, eventId=target, sendUpdates="all" if notify else "none"))
        log.info("Evento eliminato")
