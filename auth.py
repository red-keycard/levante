"""Accesso a Google (OAuth) e conservazione del token."""
import json
import os
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

from config import CREDENTIALS_FILE, SCOPES, TOKEN_FILE, log

LOGIN_TIMEOUT = 300
_one_login = threading.Lock()   # con più account si apre una pagina di accesso alla volta

PAGE = """<!doctype html><html lang="it"><meta charset="utf-8"><title>Levante</title>
<body style="font:18px sans-serif;background:#12141c;color:#e9ebf5;text-align:center;padding-top:20vh">%s"""


class AppError(Exception):
    """Errore con un messaggio già adatto a essere mostrato all'utente."""


class OfflineError(AppError):
    def __init__(self):
        super().__init__("Connessione a internet assente. Riproverò da solo tra qualche minuto.")


class LoginNeeded(AppError):
    def __init__(self, msg="Serve di nuovo l'accesso a Google. Premi «Riprova» per aprire il browser."):
        super().__init__(msg)


class Auth:
    """Accesso di un singolo account. Usata dal thread di quell'account,
    tranne cancel() che si può chiamare da ovunque."""

    def __init__(self, on_browser=lambda: None, token_file=TOKEN_FILE, email=""):
        self.token_file, self.email = token_file, email
        self.waiting = False           # in attesa che l'utente completi l'accesso
        self._cancel = threading.Event()
        self._closed = False
        self.on_browser = on_browser   # avvisa l'interfaccia che si apre il browser
        # Dopo un accesso non completato non si riapre il browser a ogni
        # sincronizzazione: si aspetta che l'utente prema «Riprova».
        self.blocked = False
        self._creds = None

    def invalidate(self):
        """Scarta il token: al prossimo uso si ripete l'accesso."""
        self._creds = None
        self.token_file.unlink(missing_ok=True)

    def credentials(self):
        from google.auth.exceptions import RefreshError, TransportError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        if self._creds is None and self.token_file.exists():
            try:
                self._creds = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
            except (ValueError, OSError):
                log.warning("Token illeggibile: verrà ricreato")
        if self._creds and self._creds.valid:
            return self._creds
        if self._creds and self._creds.refresh_token:
            try:
                self._creds.refresh(Request())
                self._save()
                return self._creds
            except TransportError:
                raise OfflineError() from None
            except RefreshError as e:
                if getattr(e, "retryable", False):
                    raise AppError("Google non risponde in questo momento. Riproverò tra poco.") from e
                # Tipico della modalità Test: il token scade dopo 7 giorni
                log.warning("Token scaduto o revocato: serve un nuovo accesso")
                self.invalidate()
        return self._login()

    def _login(self):
        if self.blocked:
            raise LoginNeeded()
        if not CREDENTIALS_FILE.exists():
            self.blocked = True
            raise LoginNeeded(f"Manca il file credentials.json nella cartella {CREDENTIALS_FILE.parent}. "
                              "Copialo lì e premi «Riprova».")
        from google_auth_oauthlib.flow import InstalledAppFlow
        try:
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
        except (ValueError, OSError, json.JSONDecodeError):
            self.blocked = True
            raise LoginNeeded("Il file credentials.json non è valido. Riscaricalo dalla Google Cloud "
                              "Console (client «App desktop») e premi «Riprova».") from None
        self.blocked = True   # torna False solo se l'accesso va a buon fine
        with _one_login:
            if self._closed:           # app in chiusura o account rimosso durante l'attesa
                raise LoginNeeded()
            self._cancel.clear()
            self.waiting = True
            log.info("Apertura del browser per l'accesso")
            try:
                self._creds = self._browser_login(flow)
            except Exception as e:   # tempo scaduto, consenso negato, rete assente
                # Si registra solo il tipo: il testo potrebbe contenere il codice di accesso
                log.error("Accesso non completato: %s", type(e).__name__)
                raise LoginNeeded("Accesso a Google non completato. Premi «Riprova» per ripeterlo.") from None
            finally:
                self.waiting = False
        self.blocked = False
        self._save()
        log.info("Accesso completato")
        return self._creds

    def cancel(self):
        """Smette di aspettare il browser."""
        self._cancel.set()

    def close(self):
        """Come cancel(), ma impedisce anche i tentativi successivi."""
        self._closed = True
        self._cancel.set()

    def _browser_login(self, flow):
        """Apre la pagina di Google e aspetta la risposta su un indirizzo locale."""
        state, answer = secrets.token_urlsafe(24), {}

        class Handler(BaseHTTPRequestHandler):
            timeout = 5     # una connessione muta non deve bloccare l'attesa

            def do_GET(self):
                q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
                good = q.get("state") == state and ("code" in q or "error" in q)
                if good:
                    answer.update(q)
                text = ("Accesso completato. Puoi chiudere questa scheda e tornare a Levante."
                        if good and "code" in q else "Accesso non completato. Torna a Levante e riprova.")
                self.send_response(200 if good else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write((PAGE % text).encode())

            def log_message(self, *_):   # l'indirizzo contiene il codice: mai nei log
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            server.timeout = .5
            flow.redirect_uri = f"http://127.0.0.1:{server.server_port}/"
            hint = {"login_hint": self.email} if self.email else {}
            url, _ = flow.authorization_url(
                state=state, access_type="offline",
                prompt="consent" if self.email else "select_account consent", **hint)
            self.on_browser()
            webbrowser.open(url)
            deadline = time.monotonic() + LOGIN_TIMEOUT
            while not answer:
                if self._cancel.is_set() or time.monotonic() > deadline:
                    raise TimeoutError
                server.handle_request()
        if "code" not in answer:
            raise PermissionError
        flow.fetch_token(code=answer["code"])
        return flow.credentials

    def _save(self):
        # File temporaneo creato già con permessi 600 e poi rinominato
        tmp = self.token_file.with_suffix(".tmp")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(self._creds.to_json())
        os.replace(tmp, self.token_file)
