"""Percorsi, fuso orario e log condivisi da tutta l'applicazione."""
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from zoneinfo import ZoneInfo

# Tutto vive accanto al programma (di norma ~/gcal-app)
BASE = Path(__file__).resolve().parent
CREDENTIALS_FILE = BASE / "credentials.json"
TOKEN_FILE = BASE / "token.json"
SETTINGS_FILE = BASE / "settings.json"
CACHE_FILE = BASE / "cache.json"
LOG_FILE = BASE / "app.log"

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TZ_NAME = "Europe/Rome"
TZ = ZoneInfo(TZ_NAME)
SYNC_MINUTES = 5

# Si configura solo il nostro logger e non quello radice: le librerie Google
# a livello INFO scriverebbero nel log anche il codice di autorizzazione.
log = logging.getLogger("gcal")


def setup_logging():
    handler = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
