# SPI Clone — SPA con auto-update

Single-page app HTML che mostra rating Elo stile SPI e previsioni 1X2 con quote eque.
**I dati si aggiornano da soli ogni notte** grazie a GitHub Actions; tu apri solo l'HTML.

## Architettura

```
GitHub repo
├── scripts/build_data.py      ← gira ogni notte su GitHub Actions
├── .github/workflows/update.yml ← schedula lo script alle 06:00 UTC
├── data/
│   ├── ratings.json           ← rating Elo aggiornati
│   ├── fixtures.json          ← previsioni prossimi 14 giorni
│   └── meta.json              ← timestamp ultimo run
└── index.html                 ← SPA (apri in locale)
                                  ↓ fetch
                          raw.githubusercontent.com
                          (CORS abilitato, funziona dal browser)
```

## Setup in 5 minuti

### 1. Crea il repo su GitHub

Crea un nuovo repository **pubblico** (privato non funziona, raw.githubusercontent.com richiederebbe auth). Chiamalo come vuoi, es. `spi-clone`.

### 2. Carica i file

Carica nel repo questi file mantenendo la struttura:

```
spi-clone/
├── scripts/build_data.py
├── .github/workflows/update.yml
└── index.html                  (puoi anche tenerlo solo in locale)
```

La cartella `data/` viene creata e popolata dallo script al primo run.

### 3. Lancia il primo aggiornamento manualmente

Vai su **Actions** nel tuo repo GitHub → trova "Update SPI ratings" → click su **"Run workflow"**.

Aspetta 2-3 minuti. Al primo run lo script:
1. Scarica lo storico 538 (può richiedere ~1 minuto)
2. Calibra i rating Elo iniziali su tutti i match storici
3. Aggiorna con i risultati della stagione corrente
4. Genera `data/*.json` e li committa nel repo

### 4. Apri la SPA in locale

Scarica `index.html` sul tuo computer e aprilo con doppio click. Al primo avvio chiede:

- **Repository**: `tuonome/spi-clone`
- **Branch**: `main` (o `master` se hai un repo vecchio)

La config si salva in `localStorage` del browser. Da quel momento l'HTML legge sempre i dati freschi da GitHub.

### 5. Aggiornamento automatico

Da ora in poi, ogni notte alle 06:00 UTC GitHub Actions ri-esegue lo script, scarica i risultati nuovi, ricalcola i rating e committa. Tu apri l'HTML quando vuoi e vedi i numeri aggiornati.

Se vuoi forzare un aggiornamento (es. lunedì mattina dopo i risultati del weekend): Actions → "Run workflow".

## Cosa puoi fare nella SPA

- **Prossime partite**: tabella di tutte le partite dei prossimi 14 giorni con probabilità 1X2 e quote eque, filtrabili per lega o squadra
- **Classifica forza**: ranking Elo di tutte le ~1500 squadre nel database, ordinabile per lega
- **Calcola match**: scegli due squadre qualsiasi (anche di leghe diverse) e ottieni la previsione

## Cose da sapere

**Perché "quote eque"**: 1 / probabilità. Col 50% → 2.00, col 25% → 4.00. Sono le quote senza margine del bookmaker. Per confronto, le quote reali dei book hanno un margine del 5–8%, quindi saranno tipicamente più basse.

**Limiti del modello**: usa solo Elo + bonus margine di vittoria. Lo SPI vero usa anche xG match-by-match (dati a pagamento). Per stime veloci di partite competitive funziona; per match di Coppa con squadre poco viste può sbagliare di più.

**Leghe coperte dall'aggiornamento**: Premier League, Championship, League One, League Two, Bundesliga 1+2, Serie A+B, La Liga 1+2, Ligue 1+2, Eredivisie, Pro League, Primeira Liga, Süper Lig, Greek Super League, Scottish Premiership. Le altre leghe 538 (MLS, brasiliano, ecc.) restano nel database con i rating storici ma non si aggiornano.

**Mobile**: la SPA è responsive, funziona anche da telefono. Se la apri da uno smartphone diverso da quello di setup, devi riconfigurare il repo (localStorage è per dispositivo).

## Quando non funziona

| Sintomo | Causa probabile | Fix |
|---|---|---|
| "Impossibile caricare i dati" | Repo privato, o nome sbagliato | Verifica repo pubblico e nome esatto |
| "404 su ratings.json" | Workflow non ancora lanciato | Vai su Actions → Run workflow |
| Rating fermi a una settimana fa | Action fallita | Controlla tab Actions per l'errore |
| Squadra "non trovata" in Calcola match | Nome diverso da quello in DB | Usa l'autocomplete |

## File di questo progetto

- `index.html` — la SPA, autocontenuta (HTML+CSS+JS in un solo file)
- `scripts/build_data.py` — Python script eseguito da GitHub Actions
- `.github/workflows/update.yml` — definizione del cron job
- `README.md` — questo file
