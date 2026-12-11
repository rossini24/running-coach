# Running Coach: istruzioni per Claude

App PWA di Luca (GitHub Pages: https://rossini24.github.io/running-coach/). Tutto il contenuto sta in `data.json`; `index.html` lo legge all'apertura.

## Quando Luca scrive "aggiorna l'app"
Prendi TUTTI i dati possibili da Garmin (MCP `garmin`, serve il PC collegato) e aggiorna `data.json`, poi commit e push:
1. **Attività nuove** (`ultime_attivita`): riga in `history.rows`, dettaglio con `dinamiche_corsa` (punti_serie ~85, poi script di estrazione) in `details[id]`, commento del coach in `notes[id]` (type easy/quality/long, title, splits, plus = cosa va, crit = punto critico).
2. **Notte** (`sonno` del giorno): orari, durata, fasi, punteggio, REM %, respirazione, FC e stress nel sonno, bisogno di sonno → `health.today.night` e riga in `health.rows`.
3. **Recupero e stato** (`stato_allenamento`): HRV notte/picco/media/fascia, prontezza con i fattori, ore di recupero, stato Garmin, ACWR, bilanciamento del carico, VO2max → `health.today`, `health.status`, `health.balance`, `health.vo2`.
4. **Giornata** (`riepilogo_giornata` di oggi e di ieri): body battery, FC a riposo, passi, kcal, stress, minuti intensi, piani → `health.today.bb`, `health.today.yesterday`.
5. Aggiorna `state.advice`, `state.health` (cosa va / punto critico, tono che dà morale) e `state.plan.sessions`.
6. Privacy: taglia i primi e gli ultimi 400 m di ogni traccia GPS prima di pubblicare.
7. **Mappa** (`tracks.enc`): per ogni attività nuova con GPS chiama `leggi_dati_garmin` con `get_activity_details` (`maxchart` 1, `maxpoly` 6000, `max_caratteri` 3000000), poi `tools/extract.py` e `tools/build.py`. Le tracce sono cifrate (AES-GCM, PBKDF2): la password NON va mai scritta nel repo; se non è in `/home/claude/tracks/.pw`, chiedila a Luca. Le tracce intere stanno solo in `tracks.enc`, mai in chiaro nel repo.

## Aggiornamento automatico (dal 10/12/2026)
- **Numeri:** la GitHub Action `.github/workflows/garmin.yml` gira in catena ogni ~30 minuti (ogni giro fa partire il successivo; di notte 1-6 salta il download; il cron è solo un riavvio di scorta) e lancia `tools/garmin_sync.py`: attività nuove (riga, dettaglio, traccia nella mappa), notte, HRV, prontezza, stato, bilanciamento, giornata. Le attività nuove finiscono in `auto.pending`; `auto.synced` è l'ora dell'ultima sincronizzazione. Segreti GitHub: `STATE_KEY`, `GARMIN_TOKENS` (solo primo avvio), `MAP_PW`. I token Garmin aggiornati stanno cifrati in `garmin.enc`.
- **Testi del coach:** un'attività programmata di Claude (9:37 e 21:37) scrive `notes` per gli id in `auto.pending`, aggiorna `state.advice`, `state.health`, `state.plan`, le note della notte e della prontezza, poi svuota `auto.pending`.
- **Allenamenti sull'orologio senza PC:** scrivi un file JSON in `workouts/queue/` (formato in `tools/garmin_workout.py`: passi warmup/interval/recovery/cooldown con km o sec, `pace` [lento, veloce], `repeat`) e fai push: la GitHub Action "Allenamento su Garmin" lo crea, lo mette nel calendario del giorno e lo sposta in `workouts/done/` con l'esito.
- **"aggiorna l'app" senza PC:** fai `git pull`, e se `auto.synced` è recente fai solo la parte dei testi del coach. Se serve un dato non ancora sincronizzato e il PC è collegato, usa l'MCP `garmin` come prima.

Regole del coach: niente lunghi lenti imposti fino a febbraio (i lunghi sono a sentimento; se tirati valgono come qualità), non ossessionare con i numeri, segnala sempre il punto critico ma con un dato che dà morale. Maratona di Milano: 4 aprile 2027.
