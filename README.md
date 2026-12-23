<div align="center">

<h1>WorldFin</h1>

<p>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-AGPL%20v3%20%2B%20Commercial-2563eb.svg" alt="License AGPL-3.0 + Commercial"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/FastAPI-DuckDB%20%2B%20Parquet-009688.svg?logo=fastapi&logoColor=white" alt="FastAPI + DuckDB">
  <img src="https://img.shields.io/badge/AI%20Council-Strict%20BYOK%20%2B%20Grounded-7C3AED.svg" alt="Grounded BYOK AI">
  <img src="https://img.shields.io/badge/Telemetry-Zero%20Trackers-10B981.svg" alt="Zero Telemetry">
  <a href="https://worldfin.space"><img src="https://img.shields.io/badge/Live%20Terminal-worldfin.space-0ea5e9.svg" alt="Live Terminal"></a>
</p>

<p>
  <strong>Your data. Your keys. Your quantitative intelligence terminal.</strong><br>
  A self-hosted, local-first financial research platform powered by <strong>DuckDB + Parquet</strong>, combining institutional equity valuation (DCF / Altman Z / Piotroski F / Beneish M), macro yield curves, Smart Money Concepts, 10-year seasonality, US Congress STOCK Act trades, UCITS FIRE Monte Carlo simulations, and a fact-checked <strong>BYOK Multi-Agent AI Investment Council</strong>.
</p>

<p>
  <a href="#-why-worldfin">Why WorldFin</a> ·
  <a href="#-core-modules">Core Modules</a> ·
  <a href="#-architecture">Architecture</a> ·
  <a href="#-60-second-quickstart">Quickstart</a> ·
  <a href="#-privacy--byok-security-model">Security &amp; BYOK</a> ·
  <a href="#-license">License</a>
</p>

</div>

---

## 🎯 Why WorldFin?

Retail investors and independent quants usually face a broken trade-off:
- **\$2,000+/month terminals** locked behind proprietary paywalls, or
- **Fragmented freemium web apps** stuffed with ads, trackers, opaque AI hallucinations, and zero access to your own data.

**WorldFin** runs a complete quantitative research stack locally on a single machine (CPU-only, no cloud database required) using a columnar **DuckDB + Parquet** data lake and a zero-build single-page terminal UI:

- **Deterministic Math First:** Every valuation, solidity score, seasonality heatmap, fractal pattern match, and yield-curve fit is computed locally from real historical series and SEC EDGAR filings.
- **Grounded BYOK AI (Zero Hallucination Gate):** Optional multi-agent Bull vs. Bear debates and Investment Council deliberations run strictly with **your own API key** (Gemini, DeepSeek, OpenRouter, or admin-configured local Ollama) and pass through an automated **Grounding Gate** (`services/web/grounding.py`) that verifies numeric claims against local lake ground truth.
- **Zero Telemetry, Local-First Storage:** Prices live in `lake/*.parquet`, portfolios & sessions in local SQLite (`WAL` mode). No third-party analytics, no tracking pixels, no SaaS lock-in.

---

## 🧩 Core Modules

| Module | What It Computes | Key Files |
| :--- | :--- | :--- |
| **Multi-Model Fair Value** | Composite intrinsic valuation (DCF, earnings/FCF multiples, margin of safety vs. live price) | `services/web/fair_value.py` |
| **Financial Solidity & Forensics** | **Altman Z-Score**, **Piotroski F-Score (0–9)**, **Beneish M-Score** (earnings manipulation risk), and multi-year value generation (ROIC vs. WACC) | `services/web/solidity.py`, `company_insights.py` |
| **Smart Money Concepts (SMC) & OBOS** | Fair Value Gaps (FVGs), Order Blocks, structure shifts, plus RSI(14), Stochastic %K/%D, Williams %R, and CCI(20) | `services/web/smc.py`, `obos.py` |
| **10-Year Seasonality & Pattern Analogs** | Monthly return heatmaps, win-rate distributions, and cosine-similarity historical analog projections (bull/bear forward ranges) | `services/web/seasonality.py`, `pattern.py` |
| **Macro, Yield Curve & Economic Cycles** | Parametric **Nelson-Siegel** US Treasury yield-curve fitting, 10y–2y spread regime detection, causal cross-asset evidence, and Fear & Greed composite | `services/analytics/quantlib/rates.py`, `economic_cycles.py`, `correlation_evidence.py` |
| **US Congress & Insider Alpha** | Automated **STOCK Act** congressional disclosure tracker (party/chamber breakdown, net USD flows, filing delay) & SEC insider activity | `services/web/political_trades.py`, `external_pulls.py` |
| **FIRE & UCITS ETF Simulator** | European/Italian-ready FIRE planner with curated UCITS ETF catalog (ISIN lookup, TER, bollo, capital gains tax, inflation modes) & Monte Carlo decumulation | `services/web/fire_sim.py`, `fire_etf.py`, `fire_routes.py` |
| **Grounded AI Council & Paper Trading** | Multi-persona committee (Value / Macro / Momentum / Quant), adversarial Bull vs. Bear debates, numeric claim grounding audit, and SQLite paper portfolios | `services/web/ai_advisor.py`, `grounding.py`, `paper_portfolio.py` |
| **QuantLib Analytics** | Econometrics, volatility estimators, tail risk metrics, and interest-rate term structures | `services/analytics/quantlib/` |

---

## 🧭 Architecture

```mermaid
flowchart LR
    UI["Web Terminal SPA & SSR SEO Pages<br/>(frontend/WorldFin.html · /stock/{sym})"] --> Web["Web Gateway (:8003)<br/>FastAPI · Auth · Quant Engines · BYOK AI"]
    Web --> Lake[("Local Data Lake<br/>DuckDB + Parquet<br/>SQLite WAL")]
    Web --> Ingestion["Ingestion Service (:8001)<br/>Yahoo · FRED · Stooq · SEC EDGAR"]
    Web --> Analytics["Analytics Service (:8002)<br/>DuckDB Feature & QuantLib Layer"]
    Ingestion --> Lake
    Analytics --> Lake
    Web -. "Strict BYOK (User Key Only)" .-> LLM["Gemini / DeepSeek / OpenRouter<br/>or Local Quant Engine"]
```

- **Ports `8001` (ingestion) and `8002` (analytics)** bind strictly to `127.0.0.1` and are never exposed externally.
- **Port `8003` (web gateway)** binds to `127.0.0.1` by default (`WORLDFIN_WEB_HOST`) for safe local operation, and can be exposed remotely over **Tailscale** or **Cloudflare Tunnel**.

---

## ⚡ 60-Second Quickstart

### 1. Clone & Install

```bash
git clone https://github.com/todda98/worldfin.git
cd worldfin
python -m venv .venv
```

Activate your virtual environment and install dependencies:

```bash
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# macOS / Linux
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)

```bash
cp .env.example .env
```

Recommended variables to set in `.env`:
- `FRED_API_KEY` — free key from [FRED](https://fred.stlouisfed.org/docs/api/api_key.html) for US macro series (`CPIAUCSL`, `FEDFUNDS`, `UNRATE`, `T10Y2Y`, `DGS10`, `GDP`).
- `WORLDFIN_ADMIN_KEY` — strong random admin passkey to unlock portfolio mutations and admin controls. Generate one with:
  ```bash
  python -c "import secrets; print('WF-ADMIN-' + secrets.token_hex(16).upper())"
  ```
- *(Optional)* `WORLDFIN_AUTH_TOKEN` — locks the entire web gateway behind a global Bearer token or valid session cookie for private LAN deployments.

### 3. Seed Initial Data & Launch

```bash
# Optional: seed baseline macro & equity series into lake/
python seed_now.py

# Start all 3 local microservices (ingestion :8001, analytics :8002, web :8003)
python run_local.py
```

Open **[http://127.0.0.1:8003](http://127.0.0.1:8003)** in your browser.

### Docker Compose (Alternative)

```bash
docker compose -f compose/docker-compose.yml up --build
```

---

## 🔒 Privacy & BYOK Security Model

WorldFin is designed to be safe both for **single-user local workstations** and **public read-only / gated deployments**:

| Surface | Policy |
| :--- | :--- |
| **User AI Keys (BYOK)** | Passed per-request from the user's browser; never stored on the server and strictly isolated from server `.env` keys. Without a user key, AI endpoints fall back to the deterministic local `quant_engine`. |
| **SSRF Protection** | Non-admin BYOK calls enforce HTTPS-only provider endpoints and block loopback, RFC-1918 private LAN, and cloud metadata (`169.254.169.254`) targets. |
| **Write & Admin Routes** | All portfolio, watchlist, FIRE persistence, ticker ingestion, and configuration mutations require a valid session token (`HttpOnly`, `SameSite=Lax`, `Secure` on HTTPS). |
| **Rate Limiting** | Proxy-aware (`CF-Connecting-IP` / `X-Forwarded-For` on localhost) IP rate limiting protects key redemption and waitlist signups against brute-force and spam. |
| **Security Headers** | Every response ships with `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, and `Permissions-Policy`. |
| **Telemetry** | Zero third-party analytics, zero ad trackers, zero external databases. |

See [SECURITY.md](SECURITY.md) for responsible disclosure and deployment hardening guidelines.

---

## 🗺️ Roadmap & Extensions

- [x] Local DuckDB + Parquet data lake with on-demand Yahoo / FRED / Stooq / SEC EDGAR ingestion
- [x] Multi-model Fair Value, Altman Z / Piotroski F / Beneish M, SMC, Seasonality & Fractal Patterns
- [x] US Congress STOCK Act tracker & European UCITS FIRE Monte Carlo planner
- [x] Grounded Multi-Agent AI Council & Bull vs. Bear Debate with strict BYOK isolation
- [ ] European & Asian exchange fundamental adapters (XBRL / ESEF)
- [ ] Walk-forward strategy backtester UI & portfolio risk attribution (Factor / VaR / CVaR)

---

## 🤝 Contributing

Contributions, bug reports, quantitative model improvements, and data pullers are welcome! Read [CONTRIBUTING.md](CONTRIBUTING.md) to get started.

---

## ⚖️ License

WorldFin is **dual-licensed** (same model as [OmniLocal AI](https://github.com/todda98/omnilocal-ai)):

1. **Open Source — GNU Affero General Public License v3.0 (AGPL-3.0):** You are free to self-host, inspect, modify, and use WorldFin under the terms of AGPL-3.0. See [LICENSE](LICENSE).
2. **Commercial License:** If you wish to embed, rebrand, white-label, or offer WorldFin (or derivative works) as a proprietary or hosted commercial service without AGPL-3.0 source-disclosure obligations, see [LICENSE-COMMERCIAL.md](LICENSE-COMMERCIAL.md) and contact the maintainer via GitHub ([todda98/worldfin](https://github.com/todda98/worldfin)).

---

> **Disclaimer:** WorldFin is an open-source software tool for quantitative research, data visualization, and educational simulation. Nothing in this repository constitutes financial, investment, tax, or legal advice. Backtested or simulated results do not guarantee future performance.
