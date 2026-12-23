<p align="center"><img src="levante.png" width="128" alt="Logo di Levante: un sole che sorge su una pagina di calendario"></p>

<h1 align="center">Levante</h1>

<p align="center">Il tuo Google Calendar sul desktop Linux, in italiano.<br>
<a href="https://mattperry92.github.io/levante/">Sito</a> · <a href="https://github.com/MattPerry92/levante/archive/refs/heads/main.zip">Scarica lo zip</a> · <a href="https://mattperry92.github.io/levante/privacy.html">Privacy</a></p>

![Vista settimanale di Levante](docs/img/settimana.png)

Levante mostra e gestisce Google Calendar da una finestra nativa, senza tenere aperto il browser. Si collega direttamente a Google: gli eventi creati qui compaiono sul telefono e in ogni altra app collegata allo stesso account, e viceversa. È nato per Ubuntu con KDE Plasma ed è scritto in Python con PySide6.

## Funzioni

- **Cerca o crea** (`Ctrl+K`): scrivi «cena con Giulia venerdì alle 20» e l'evento è pronto, oppure cerca tra quelli passati e futuri.
- **Orari liberi**: Levante incrocia tutti i calendari, trova quando sei disponibile e scrive il messaggio da inviare.
- **Videochiamate**: crea il link Google Meet ed entra con **Partecipa** in Meet, Zoom, Teams e Webex.
- **Invitati**: li aggiungi all'evento, scegli se avvisarli per email e vedi chi ha accettato.
- **Tre viste**: Mese, Settimana e Agenda dei prossimi 30 giorni.
- **Più account Google insieme**, per esempio personale e lavoro, ognuno con i suoi calendari e colori.
- **Trascinamento**: sposta un evento, cambiane la durata o disegnane uno nuovo con il mouse. Spostamenti ed eliminazioni si possono annullare.
- **Eventi ricorrenti**: ogni giorno, settimana, mese o anno. Si modifica una sola data o tutta la serie.
- **Avvisi sul desktop**: quelli impostati su Google Calendar, oppure un anticipo uguale per tutti gli eventi.
- **Icona vicino all'orologio**, con i prossimi impegni.
- **Sincronizzazione automatica** ogni 5 minuti, o subito con `F5`.
- **Consultabile senza internet**: gli ultimi eventi letti restano sul computer.
- **Nessun server intermedio**: i dati passano solo tra il tuo computer e Google.

| Cerca o crea | Orari liberi |
|---|---|
| ![Barra per cercare o creare un evento scrivendo una frase](docs/img/cerca.png) | ![Finestra che propone gli orari liberi](docs/img/orari.png) |

| Mese | Agenda |
|---|---|
| ![Vista mensile](docs/img/mese.png) | ![Vista agenda](docs/img/agenda.png) |

## Installazione

Servono Python 3.11 o successivo e una distribuzione Linux recente a 64 bit. Lo script usa `apt` solo se manca `python3-venv`. Levante è stato usato su Ubuntu 26.04 con KDE Plasma; altrove potrebbe richiedere qualche adattamento.

### 1. Scarica Levante

```bash
git clone https://github.com/MattPerry92/levante.git ~/levante
```

In alternativa scarica lo [zip](https://github.com/MattPerry92/levante/archive/refs/heads/main.zip), estrailo nella tua Home e rinomina la cartella `levante-main` in `levante`.

### 2. Crea le tue credenziali Google

Levante non include credenziali: ognuno usa le proprie, gratuite.

1. Apri la [Google Cloud Console](https://console.cloud.google.com/) e crea un progetto.
2. In **API e servizi → Libreria** abilita **Google Calendar API**.
3. In **Google Auth Platform** completa la configurazione iniziale, con pubblico **Esterno**.
4. In **Pubblico → Utenti di prova** aggiungi il tuo indirizzo Gmail.
5. In **Client** crea un client di tipo **App desktop** e scarica il file JSON.
6. Rinominalo `credentials.json` e mettilo nella cartella di Levante.

### 3. Installa

```bash
cd ~/levante
bash installa.sh
```

Lo script prepara l'ambiente Python, scarica le librerie e aggiunge **Levante** al menu delle applicazioni. Se sposti la cartella, rilancialo.

### 4. Accedi

Apri **Levante** dal menu. Nel browser scegli l'account e concedi l'accesso. Google avvisa che l'app non è verificata: è normale, perché le credenziali sono le tue. Prosegui solo se come sviluppatore è indicato il tuo indirizzo.

### Aggiornare

Esci da Levante con `Ctrl+Q`, poi:

```bash
cd ~/levante
git pull
bash installa.sh
```

Accessi e preferenze restano.

## Uso

| Azione | Come |
|---|---|
| Nuovo evento | **Nuovo evento**, `Ctrl+N`, o doppio clic su uno spazio vuoto |
| Cercare, o creare scrivendo una frase | `Ctrl+K` |
| Trovare orari liberi | `Ctrl+L` |
| Aprire o modificare | Clic sull'evento |
| Spostare | Trascina l'evento (`Esc` per rinunciare) |
| Cambiare durata | Nella vista Settimana, trascina il bordo inferiore |
| Disegnare un evento | Nella vista Settimana, trascina su uno spazio vuoto |
| Mese, Settimana, Agenda | `Ctrl+1`, `Ctrl+2`, `Ctrl+3` |
| Indietro, avanti | `Alt+←`, `Alt+→` |
| Oggi | `Ctrl+T` |
| Aggiornare subito | `F5` |
| Uscire del tutto | `Ctrl+Q` |

- **Frasi che capisce**: «riunione domani dalle 15 alle 16:30», «yoga ogni lunedì e giovedì alle 18:30 per un'ora», «vacanza dal 3 al 8 gennaio», «pranzo oggi alle 13 @ Trattoria». Prima di salvare puoi controllare tutto.
- **Altri account**: premi **Aggiungi account** in basso a sinistra.
- **Avvisi e avvio automatico**: si regolano dall'ingranaggio. Levante parte insieme al computer, ma puoi disattivarlo.
- **Finestra chiusa**: l'app resta attiva per gli avvisi. Clic sull'icona vicino all'orologio per riaprirla, clic destro per i prossimi impegni.

<p align="center"><img src="docs/img/evento.png" width="440" alt="Finestra di creazione di un evento ricorrente"></p>

## Problemi comuni

- **«La Google Calendar API non è abilitata»**: abilitala nella Libreria del progetto e aspetta qualche minuto.
- **Errore 403 `access_denied` nel browser**: il tuo indirizzo non è tra gli utenti di prova.
- **L'accesso scade ogni 7 giorni**: succede finché il progetto Google è in modalità Test. Per evitarlo va pubblicato da **Pubblico → Pubblica app**, che richiede una home page e una pagina sulla privacy tue.
- **App bloccata dall'amministratore**: per un account aziendale serve l'autorizzazione di chi gestisce Google Workspace.
- **Gli avvisi non compaiono**: ingranaggio, **Prova un avviso**. Controlla anche che il desktop non sia in «Non disturbare».
- **Errore `xcb` all'avvio in una sessione X11**: `sudo apt install libxcb-cursor0`.
- **Altro**: i dettagli sono nel file `app.log`, nella cartella di Levante.

## Limiti noti

- Di un evento ricorrente si modifica una data o tutta la serie, non «da questa data in poi».
- Un evento non si può spostare da un account a un altro.
- Agli inviti ricevuti si risponde da Google Calendar.
- La ricerca copre gli ultimi 5 anni e i prossimi 2, nei calendari spuntati.
- Senza connessione si consultano gli ultimi eventi letti, ma non si può salvare.
- Gli avvisi riguardano i calendari spuntati e arrivano solo se l'app è attiva.

## Privacy

`credentials.json` e i file `token*.json` danno accesso al tuo calendario e `cache.json` contiene gli ultimi eventi letti: restano sul tuo computer, sono esclusi da Git e non vanno condivisi. Leggi le [norme sulla privacy](https://mattperry92.github.io/levante/privacy.html).

Levante è un progetto personale di Matteo Perrone, non affiliato a Google. Google Calendar è un marchio di Google LLC.
