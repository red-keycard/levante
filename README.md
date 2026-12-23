# Levante

App desktop per vedere e gestire il tuo Google Calendar su Ubuntu con KDE Plasma.

## Installazione

La cartella deve contenere il tuo `credentials.json` (client OAuth di tipo «App desktop»), e nel progetto Google deve essere abilitata la **Google Calendar API**.

```bash
cd ~/gcal-app
bash installa.sh
```

Lo script crea l'ambiente Python, scarica le librerie e aggiunge **Levante** al menu di KDE. Se sposti la cartella, rilancialo.

A mano, senza voce nel menu:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python main.py
```

Per aggiornare da una versione precedente: esci dall'app, estrai il nuovo zip sopra la cartella e rilancia `installa.sh`. Accessi e preferenze restano.

Al primo avvio si apre il browser: scegli l'account, premi **Continua** all'avviso «Google non ha verificato questa app» e concedi l'accesso al calendario.

## Uso

| Azione | Come |
|---|---|
| Nuovo evento | Pulsante in alto a sinistra, `Ctrl+N`, o doppio clic su uno spazio vuoto |
| Aprire o modificare | Clic sull'evento |
| Spostare | Trascina l'evento su un altro orario o giorno (`Esc` per rinunciare) |
| Cambiare durata | Nella vista Settimana, trascina il bordo inferiore |
| Disegnare un evento | Nella vista Settimana, trascina su uno spazio vuoto |
| Mese, Settimana, Agenda | `Ctrl+1`, `Ctrl+2`, `Ctrl+3` |
| Indietro, avanti | `Alt+←`, `Alt+→` |
| Oggi | `Ctrl+T` |
| Aggiornare subito | `F5` (altrimenti ogni 5 minuti) |
| Uscire del tutto | `Ctrl+Q`, o **Esci** dall'icona vicino all'orologio |

Chiudendo la finestra l'app resta attiva per gli avvisi. Dall'icona vicino all'orologio: clic per aprire, clic destro per i prossimi impegni. Avvisi e avvio automatico si regolano dall'ingranaggio.

**Altri account:** aggiungi l'indirizzo agli utenti di prova (Google Auth Platform, Pubblico), poi premi **Aggiungi account** in basso a sinistra.

## Problemi comuni

- **«La Google Calendar API non è abilitata»**: abilitala in Google Cloud Console, Libreria, e aspetta qualche minuto.
- **Errore 403 `access_denied` nel browser**: il tuo indirizzo non è tra gli utenti di prova (Google Auth Platform, Pubblico).
- **Il browser si riapre ogni settimana**: con l'app Google in modalità Test l'accesso scade dopo 7 giorni.
- **Google dice che l'app è bloccata dall'amministratore**: per un account aziendale serve l'autorizzazione di chi gestisce Google Workspace.
- **Gli avvisi non compaiono**: ingranaggio, **Prova un avviso**. Se non vedi nulla, controlla che KDE non sia in «Non disturbare».
- **Errore `xcb` all'avvio in una sessione X11**: `sudo apt install libxcb-cursor0`.
- **Altro**: i dettagli sono in `app.log`.

## Limiti noti

- Di un evento ricorrente si modifica una data o tutta la serie, non «da questa data in poi».
- Un evento non si può spostare da un account a un altro.
- Gli avvisi riguardano i calendari spuntati e arrivano solo se l'app è attiva. Per gli eventi di tutto il giorno arrivano solo se impostati sul singolo evento.
- Gli invitati non ricevono email quando crei, modifichi o elimini un evento da qui.
- Senza connessione restano visibili solo gli eventi già caricati dall'apertura dell'app, e non si può salvare.
- Compleanni ed eventi creati da Gmail sono in sola lettura.

`credentials.json` e i file `token*.json` danno accesso al tuo calendario: non condividerli.
