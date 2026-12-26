# WorldFin

Local-first quantitative equity research and wealth terminal: SEC EDGAR fair value, Wilder momentum, 25Y seasonality, FRED macro regimes, US Congress STOCK Act trades, and European UCITS FIRE simulations.
Runs locally on CPU with DuckDB, Parquet, and SQLite (`WAL` mode); zero third-party trackers.

[![CI](https://github.com/todda98/worldfin/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/todda98/worldfin/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/todda98/worldfin)](https://github.com/todda98/worldfin/releases)
[![License: AGPL-3.0 + Commercial](https://img.shields.io/badge/license-AGPL--3.0%20%2B%20Commercial-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](requirements.txt)
[![Live](https://img.shields.io/badge/live-worldfin.space-0ea5e9.svg)](https://worldfin.space)

## What it does

- **Multi-Model Fair Value & Forensics**: Dynamic DCF, Peter Lynch, EVA, and EV/Sales computed from real SEC EDGAR filings (never hardcoded benchmarks), alongside Altman Z, Piotroski F (0–9), and Beneish M scores.
- **Seasonality & Momentum**: Intra-year cumulative trajectory vs. 5Y/10Y/20Y/25Y averages and best-correlated analog years, plus true Wilder-smoothed RSI(14), Stochastic %K/%D, Williams %R, and CCI(20).
- **Macro Cycles & Rates**: Nelson-Siegel yield curve fitting, 10Y–2Y spread regime detection, Merrill Lynch / Ray Dalio cycle clock, CPI, Fed Funds, UNRATE, and Fear & Greed composite.
- **Congress & Insider Alpha**: Automated US House STOCK Act disclosures and SEC Form 4 insider activity trackers.
- **European UCITS FIRE Planner**: ISIN lookup, weighted TER, expected CAGR, annual volatility, aggregate top-holdings look-through, dividend tax drag, and Monte Carlo retirement bands.
- **Grounded BYOK AI & Auth**: Optional multi-agent debates using your own API key with field-aware numeric grounding (`services/web/grounding.py`), plus local PBKDF2-HMAC-SHA256 user accounts and optional SMTP/Telegram signup notifications.

## Screenshots

Real captures from the live terminal (Midnight Glass dark theme):

| Dashboard & Algorithms | Seasonality & Analog Curve | OBOS Momentum (Wilder RSI) |
|---|---|---|
| ![WorldFin Markets and Algorithms Dashboard](services/web/static/welcome_shots/01_dashboard.png) | ![NVDA Intra-Year Seasonality Curve](services/web/static/welcome_shots/02_seasonality.png) | ![OBOS Momentum and Wilder RSI](services/web/static/welcome_shots/03_obos.png) |
| **Fair Value & Solidity (`AAPL`)** | **Economic Cycles & Macro Regime** | **FIRE & UCITS ETF Planner** |
| ![AAPL Fair Value and Quality Forensics](services/web/static/welcome_shots/04_fundamentals.png) | ![Economic Cycles and Macro Regime](services/web/static/welcome_shots/05_macro.png) | ![FIRE and UCITS ETF Portfolio Planner](services/web/static/welcome_shots/06_fire.png) |

## Quick start

- **Windows Launcher (`.exe`)**: download [`WorldFin.exe`](https://github.com/todda98/worldfin/releases/latest/download/WorldFin.exe) from the latest [release](https://github.com/todda98/worldfin/releases), verify `SHA256SUMS.txt`, and run it (requires Python 3.11+ on PATH; source in [`desktop/WorldFinLauncher.cs`](desktop/WorldFinLauncher.cs)).
- **Windows (PowerShell)**:
  ```powershell
  git clone https://github.com/todda98/worldfin.git
  cd worldfin
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  pip install -r requirements.txt
  copy .env.example .env
  python seed_now.py
  python run_local.py
  ```
- **macOS / Linux**:
  ```bash
  git clone https://github.com/todda98/worldfin.git
  cd worldfin
  python3 -m venv .venv && source .venv/bin/activate
  pip install -r requirements.txt
  cp .env.example .env
  python seed_now.py
  python run_local.py
  ```
- **Docker Compose**:
  ```bash
  cp .env.example .env
  docker compose -f compose/docker-compose.yml up -d --build
  ```

Open [http://127.0.0.1:8003](http://127.0.0.1:8003) (unauthenticated visitors land on `/welcome` and sign in or register on `/auth`).

### Key `.env` variables

- `FRED_API_KEY`: free key from [FRED](https://fred.stlouisfed.org/docs/api/api_key.html) for US macro series.
- `WORLDFIN_ADMIN_KEY`: random admin key (`python -c "import secrets; print('WF-ADMIN-' + secrets.token_hex(16).upper())"`).
- `SMTP_USER` / `SMTP_PASSWORD` / `RECIPIENT_EMAIL`: optional email alerts when a new user registers.
- `WORLDFIN_AUTH_TOKEN`: optional global Bearer token lock for private LAN deployments.

## Feature status

| Area | Status | Notes |
|---|---|---|
| Fair Value, Solidity, Seasonality, OBOS, Macro | Stable | Core quant modules covered by `tests/test_quant_golden.py` |
| Auth (`/welcome`, `/auth`), PBKDF2 accounts, notifications | Stable | Local SQLite WAL, HttpOnly cookies, covered by `tests/test_auth_accounts.py` |
| FIRE & UCITS ETF planner | Beta | Historical PAC, tax drag, Monte Carlo, look-through |
| WorldFin 360° Outlook & BYOK AI | Beta | Grounded numeric checks; requires user key for LLM calls |
| Modular refactor (`app.py` & `WorldFin.html`) | Planned | Splitting routes/UI into smaller domain modules |

## Known limits

- Core files `services/web/app.py` and `frontend/WorldFin.html` are currently large monoliths; progressive modularization is planned.
- SEC EDGAR fundamentals primarily cover US-listed equities; European/Asian filings require future XBRL/ESEF adapters.
- `DCF` is intentionally skipped (`N/D`) when a ticker lacks matching-year CFO and CapEx in local SEC filings rather than inventing `CapEx = 0`.
- SQLite (`WAL`) is designed for single-instance deployments.
- Financial calculations are for research and educational use only and do not constitute investment, tax, or legal advice.

## Architecture

```mermaid
flowchart LR
    UI["Landing (/welcome) · Auth (/auth) · Terminal SPA (/)"] --> Web["Web Gateway (:8003)<br/>FastAPI · Auth · Quant Engines"]
    Web --> Lake[("Local Data Lake<br/>DuckDB + Parquet<br/>SQLite WAL")]
    Web --> Ingestion["Ingestion (:8001)<br/>Yahoo · FRED · Stooq · SEC EDGAR"]
    Web --> Analytics["Analytics (:8002)<br/>DuckDB & QuantLib"]
    Ingestion --> Lake
    Analytics --> Lake
    Web -. "Strict BYOK" .-> LLM["Gemini / DeepSeek / OpenRouter"]
```

Ports `8001` and `8002` bind strictly to `127.0.0.1`. Port `8003` binds to `127.0.0.1` by default (`WORLDFIN_WEB_HOST`).

## Documentation & links

- [Live terminal](https://worldfin.space) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)
- [Open-source license (AGPL-3.0)](LICENSE) · [Commercial license](LICENSE-COMMERCIAL.md)
- **Open-Core mode**: Public repository ships the open-source core (`services/web/pro_bridge.py`). Private Pro modules live in `todda98/worldfin-pro` (gitignored `worldfin_pro/`). Run Core-only locally with `WORLDFIN_DISABLE_PRO=1`; runtime status is exposed at `GET /api/capabilities`.
- **Tests**: `pytest -q` (smoke, quant golden, Open-Core bridge, and optional Pro suites)
