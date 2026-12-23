#!/usr/bin/env python3
"""Punto di ingresso di Levante."""
import os
import signal
import sys

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from config import log, setup_logging
from notifier import Notifier
from settings import Settings, set_autostart
from store import Store
from ui.main_window import MainWindow
from ui.theme import apply_theme

CHANNEL = f"gcal-app-{os.getuid()}"


def already_running(hidden) -> bool:
    """Se l'app è già aperta le chiede di mostrarsi, invece di aprirne un'altra."""
    sock = QLocalSocket()
    sock.connectToServer(CHANNEL)
    if not sock.waitForConnected(500):
        return False
    if not hidden:
        # Il gettone permette alla finestra già aperta di passare in primo piano su Wayland
        sock.write(f"mostra {os.environ.get('XDG_ACTIVATION_TOKEN', '')}".encode())
        sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def listen(window) -> QLocalServer:
    server = QLocalServer(window)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(CHANNEL):
        QLocalServer.removeServer(CHANNEL)   # resto di una chiusura improvvisa
        server.listen(CHANNEL)

    def incoming():
        sock = server.nextPendingConnection()

        def read():
            words = bytes(sock.readAll()).decode(errors="ignore").split()
            if words[:1] == ["mostra"]:
                if len(words) > 1:
                    os.environ["XDG_ACTIVATION_TOKEN"] = words[1]
                window.reveal()
        sock.readyRead.connect(read)
        sock.disconnected.connect(sock.deleteLater)
        if sock.bytesAvailable():
            read()
    server.newConnection.connect(incoming)
    return server


def main() -> int:
    setup_logging()
    sys.excepthook = lambda *exc: log.error("Errore non gestito", exc_info=exc)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    hidden = "--nascosta" in sys.argv
    QLocale.setDefault(QLocale(QLocale.Language.Italian, QLocale.Country.Italy))
    app = QApplication(sys.argv)
    app.setApplicationName("gcal-app")
    app.setApplicationDisplayName("Levante")
    app.setDesktopFileName("gcal-app")   # collega la finestra all'icona nel pannello
    if already_running(hidden):
        return 0
    translator = QTranslator(app)        # menu contestuali di Qt in italiano
    if translator.load("qtbase_it", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    apply_theme(app)

    settings = Settings()
    if "avvio" not in settings.data:     # primo avvio di questa versione
        settings.set("avvio", True)
    set_autostart(settings.get("avvio", True))   # riallinea il percorso se la cartella è stata spostata
    store = Store(settings)
    window = MainWindow(store, settings)
    notifier = Notifier(store, settings)
    notifier.alert.connect(window.alert)
    listen(window)
    window.start(hidden)
    store.start()
    code = app.exec()
    if not store.stop():
        os._exit(code)                   # un thread è bloccato sulla rete: nulla da salvare
    return code


if __name__ == "__main__":
    sys.exit(main())
