# WorldFin / Aperture Terminal — CHANGELOG

## 2026-09-19 — v20260919-1: autostart watchdog + fix edgar (shadowing/CIK)
- restart.sh: risoluzione python del venv prima di ogni fallback (fix crash boot "No module named dotenv" che lasciava i servizi down dopo riavvio)
- Task Scheduler WorldFinWatchdogLoop (ogni 5 min) + autostart_watchdog.ps1: TCP-check porte 8001/8002/8003, rilancio automatico se down
- _cik.json: correzione mapping AMD->24880 (puntava a entita defunta -> dati fermi al 2017)
- edgar._obs_list: selezione concetto XBRL per period-end piu recente; tag legacy non ombreggia piu il concetto live. Fallback storico annuale derivato da trimestri quando manca tag FY
- nota operativa: re-pull AMD in attesa (throttling SEC HTTPError su data.sec.gov); TSM/VRT senza dati (risoluzione CIK da sistemare)

**Scopo.** Registro permanente delle modifiche al progetto, sessioni su sessione, sincronizzato in cloud (GitHub) con tutto il resto. È l'unico posto dove guardare "cosa è cambiato e quando".

**REGOLA DI AGGIORNAMENTO (obbligatoria ogni sessione).**
1. A ogni batch di modifiche significative aggiungi UNA voce in cima alla sezione `## Cronologia

### 2026-09-18 — Cloud sync batch #2: dati calcolati per ogni azienda (non solo AMD)
- `services/web/screener.py` (nuovo): screener con dati aggiornati/calcolati sulla specifica azienda.
- `services/web/external_pulls.py` (nuovo): pull esterni di dati per-simbolo.
- `services/web/app.py`: wiring dei nuovi moduli (+187 righe).
- `frontend/deepseek_html_20260916_ba86fd.html`: aggiornamenti pannelli/layout (+134 righe).
`.
2. Formato: data · titolo breve · cosa cambia · file/endpoint toccati · commit hash (quando già committato).
3. Append-only, più recente in alto; non cancellare voci vecchie.
4. Se una modifica sostituisce un documento di riferimento (es. nuova revisione della specifica), aggiornalo anche nella tabella sotto.

---

## Documenti di riferimento (dove guardare cosa)

| Argomento | File nel repo | Note |
|---|---|---|
| **Specifica tecnica** (fonte di verità: funzionalità, formule OBOS/Fair Value, provider dati) | `docs/specifica/Specifica_worldfin.md` | Revisione sincronizzata. La revisione corrente dichiarata dall'operatore è *Aperture Terminal v1.1*: quando disponibile va a sostituire questa via drop-in-replace (stesso percorso). |
| **Frontend SPA** (HTML, layout §11) — servito da `/` | `frontend/deepseek_html_20260916_ba86fd.html` | Base + modifiche di layout. |
| **Frontend — backup originale intatto** | `frontend/deepseek_html_20260916_ba86fd.BAK.html` | Pre-modifiche; per diff/revert. |
| **Prompt AI locale** (guideline/strategia del modello) | `docs/prompt/worldfin_PROMPT_AI_LOCALE_v2.txt` | |
| **Roadmap / report engineering** | `ROADMAP.md`, `REPORT_*.md` (root) | Stato fasi, decisioni architetturali. |

> Convenzione: la specifica governa il *cosa*; questo CHANGELOG registra il *quando/come*; git registra il *diff esatto*.

---

## Cronologia

### 2026-09-18 — Sincronizzazione cloud + changelog (batch corrente)
- **Tutto in GitHub:** frontend SPA (+ backup `.BAK`), specifica e prompt già presenti nel repo sono stati verificati byte-identici rispetto alle sorgenti (`cmp`) e committati/pushati. Da questo commit il progetto è interamente versionato e ripristinabile da clone.
- **Frontend SPA completata secondo specifica §11** (+720/−1, puramente additivo; titolo invariato) — entra nel versioning con questo batch.
- **Moduli decisionali web nuovi:** `services/web/pattern.py` (§7.1), `services/web/obos.py` (§7.8), `services/web/fair_value.py` (§7.9).
- **Ingest EDGAR nuovo:** `services/ingestion/pullers/edgar.py`, `pull_edgar_eps.py`, `pull_edgar_fundamentals.py`, `seed_fund.py` (fundamentals/insider da SEC EDGAR + seed locali).
- **Wiring** in `services/web/app.py` degli endpoint analytics/OBOS/FV/Pattern alla SPA.
- **Questo file** (`CHANGELOG.md`) creato come registro permanente delle modifiche.

### Chiusura fasi B+C — commit `585d6c0`
`/resolve` + `guess_category`, watchlist persistente (scritture atomiche), `/add` download-on-demand; redesign UI servita da static/templates (dark default, griglia 3-col, chart self-hosted); fix body-extraction asincrono in `/watchlist`; ROADMAP allineato.

### TradingView widget ticker — commit `93da206`
Widget advanced-chart sulle pagine ticker con fallback lightweight-charts (offline/unmapped); symbol mapping in `services/web/tv.py`.

### Fase-2 fundamentals/drivers/news — commit `6c79f12`
Fundamentals/drivers/news collegati a lake+external con graceful degradation; seed macro FRED incl. DGS10.

### Fase-1 ticker JSON + history — commit `2389ea7`
`guess_category` (B2) + storico 10y default (A1) + endpoint JSON ticker (A3).

### Hardening lake/puller/web — commit `030efd6` (+ precedenti)
`lake_db`: hardening read_prices/fetch_monthly contro ritorni vuoti/non-DataFrame; pullers: fix overwrite-merge + input hardening; web: ripristino riga symbol-path di preview().

---
*Aggiornato: 2026-09-18. Append-only — non rimuovere voci.*