"""Preferenze salvate in settings.json, accanto al programma."""
import json
import os
import sys
from pathlib import Path

import config
from config import BASE, log

AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart/gcal-app.desktop"


class Settings:
    def __init__(self):
        try:
            data = json.loads(config.SETTINGS_FILE.read_text("utf-8"))
        except (OSError, ValueError):
            data = {}
        self.data = data if isinstance(data, dict) else {}

    def get(self, key, default):
        value = self.data.get(key, default)
        return value if default is None or isinstance(value, type(default)) else default

    def set(self, key, value):
        self.data[key] = value
        tmp = config.SETTINGS_FILE.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), "utf-8")
            os.replace(tmp, config.SETTINGS_FILE)
        except OSError:
            log.warning("Impossibile salvare settings.json")


def set_autostart(on: bool):
    """Avvio insieme al PC, con la sola icona vicino all'orologio."""
    try:
        if not on:
            AUTOSTART.unlink(missing_ok=True)
            return
        AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
        AUTOSTART.write_text(
            "[Desktop Entry]\nType=Application\nName=Levante\n"
            f"Icon={BASE / 'levante.png'}\n"
            f'Exec="{sys.executable}" "{BASE / "main.py"}" --nascosta\nPath={BASE}\n', "utf-8")
    except OSError:
        log.warning("Impossibile modificare l'avvio automatico")
