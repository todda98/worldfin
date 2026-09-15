# worldfin — roadmap & status

Personal macro/commodity decision layer. This file is the single source of truth for what exists, what works today, and what comes next.

## Architecture (as built)

```
            ┌─────────────┐   HTTP    ┌──────────────┐
 browser →  │ web :8003   │ ────────→ │ analytics:8002│
            │ dashboard,  │           │ /features     │
            │ trades, corr│           └──────┬───────┘
            └─────────────┘                  │ reads
                 │                            ▼
                 │                    ┌──────────────┐
                 └──────────────────→ │ lake/ (parquet)│  ← single source of data
                                      └──────▲───────┘
                                             │ writes
            ┌─────────────┐   pullers        │
            │ ingestion:8001│ ← FRED / Yahoo / STOOQ
            └─────────────┘
```

- **ingestion :8001** — `POST /pull` triggers pullers (`services/ingestion/pullers/`: `fred.py`, `yahoo.py`, `stooq.py`). Writes one parquet per symbol into `lake/`.
- **analytics :8002** — reads the lake with DuckDB; today: `/health`, `/features` (symbol → source → row count).
- **web :8003** — HTML dashboard + API: series preview, ticker detail (`/t/{sym}`), macro grid & narrative panels, correlation evidence panel, portfolio/trade endpoints. Never exposed externally.
- **schema/** — shared pydantic models (`HealthDoc`, `SeriesRef`, `BarRow`, `ForecastResult`, `FeedbackObject`).
- Local run: `python run_local.py` (no Docker). Container path exists in `compose/` but is not the active mode. Cold restart helper: `restart.sh`.

## Status by phase

| Phase | Scope | State |
|-------|-------|-------|
| **P0** — skeleton | repo layout, shared schema, local lake, run_local.py | ✅ done (commit `bfc6f0a`) |
| **P1** — ingestion + analytics + web | pullers wired; features endpoint; dashboard with stats/profile/financial/seasonality sections; ticker detail view; correlation verification (evidence-backed) | ✅ done (`1f76f76`, `b8ef83f`, `0715e59`) |
| **PB** — resolve/watchlist/download-on-demand | `/resolve/{sym}` + `guess_category`, persistent watchlist (`lake/watchlist.json`), `/add` triggers ingestion pull | ✅ done (verified over HTTP) |
| **PC** — UI redesign | static/templates extraction, dark theme default (+ light option), 3-column grid, header/tape, self-hosted chart (zero CDN refs), in-place updates on new surfaces | ✅ done (verified over HTTP) |
| **P2** — decision layer | forecasts, feedback loop, alerts | ⬜ not started |
| **P3** — hardening & ops | auth, scheduling, monitoring | ⬜ not started |

## What works today (verified in-tree)

- Pulls: FRED macro series (`CPIAUCSL`, `DGS10YR`, `UNRATE`, +`FEDFUNDS`, `T10Y2Y`, `SP500` already in lake), Yahoo equities/ETFs/crypto/FX (34 symbols in lake), STOOQ commodity tickers (`CL=F`, `GC=F`, `NG=F`, …).
- Web: dashboard, `/t/{symbol}` detail (sparklines, OHLCV, macro rows, narrative readings), correlation evidence panel with verdict bands, portfolio tracking + trade/close endpoints.
- Download-on-demand: `GET /resolve/{sym}` (category auto-guessed) and `POST /add` pull missing symbols through ingestion; watchlist persisted at `lake/watchlist.json` via `GET/POST/DELETE /watchlist`. All UI assets served from `/static` — no external references.

## Next steps — P2 (decision layer)

1. **Forecasting** — wire the `timesfm`/forecast path already stubbed in schema (`ForecastResult`: horizon, median, levels, quantiles). Analytics endpoint: `POST /forecast {symbol, horizon}` → lake-backed model, persisted result.
2. **Feedback loop** — implement `FeedbackObject` (regime, point estimate, uncertainty band, drivers, analogues, confidence, alerts): after each forecast matures, score it against realized values and store the record in the lake.
3. **Alerts** — threshold + regime-change rules evaluated on pull; surfaced as web banner rows.
4. **Decision view** — single-page synthesis per symbol: latest forecast band vs. realized path, active alerts, correlation context. This is the product's reason to exist; everything above feeds it.

## Next steps — P3 (hardening & ops)

1. Auth on web :8003 (basic/Tailscale identity) before any remote exposure.
2. Scheduled pulls (cron or ingestion loop with backoff) instead of manual `POST /pull`.
3. Health monitoring + restart automation (`restart.sh` already exists; add watchdog).
4. Optional: move lake to DuckDB persistent catalog for scale; keep parquet layout compatible.

## Source activation checklist (.env)

- [x] Yahoo puller — active (no key needed)
- [ ] `FRED_API_KEY` — set to unlock macro pulls
- [ ] `STOOQ_SYMBOLS` — add confirmed commodity tickers
- [ ] EIA / USDA pullers — not yet written; planned as additional ingestion sources

## Repo hygiene

- Working tree clean; local `main` == `origin/main` (last sync verified 2026‑09‑14).
- Runtime artifacts (`*.log`, `stack.err/out`, `nul`) are git-ignored.
