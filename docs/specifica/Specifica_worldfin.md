# Aperture Terminal — Specifica Tecnica Completa
**Versione:** 1.1
**Data:** 16 Settembre 2026
**Autore:** Senior Backend Architect
**Destinatari:** Team Backend, DevOps, Data Engineering, Frontend
**Stato:** Pronto per implementazione

---

## Changelog v1.1

- **Sezione 6.1 riscritta**: provider dati gratuiti con fallback multi-provider.
- **Sezione 7.2–7.4 ampliata**: formule complete per OBOS e Fair Value.
- **Nuova sezione 6.5**: esempi ingest con provider gratuiti.
- **Nuova sezione 7.8**: formule dettagliate OBOS.
- **Nuova sezione 7.9**: formule dettagliate Fair Value.
- **Appendice 15.6 aggiornata** con link provider gratuiti.

---

## INDICE

1. [Executive Summary](#1-executive-summary)
2. [Architettura Generale](#2-architettura-generale)
3. [Modello Dati](#3-modello-dati)
4. [API REST — Contratto Completo](#4-api-rest--contratto-completo)
5. [WebSocket Gateway](#5-websocket-gateway)
6. [Pipeline di Ingest](#6-pipeline-di-ingest)
7. [Analytics Engine](#7-analytics-engine)
8. [Sicurezza](#8-sicurezza)
9. [Performance & SLA](#9-performance--sla)
10. [Observability](#10-observability)
11. [Specifica Pagine](#11-specifica-pagine)
12. [Stile & Design System](#12-stile--design-system)
13. [Deployment](#13-deployment)
14. [Roadmap](#14-roadmap)
15. [Appendice](#15-appendice)

---

## 1. Executive Summary

**Aperture Terminal** è una piattaforma web di analisi finanziaria in tempo reale ispirata a Forecaster.biz, pensata per girare in locale con possibilità di deploy in cloud. Il frontend è una SPA statica (dark theme, ApexCharts, vanilla JS). Questa specifica definisce l'intera infrastruttura backend necessaria a renderla operativa con dati reali.

**Obiettivo:** trasformare il prototipo statico in un prodotto funzionante, con dati live, storico, analytics e AI.

**Non-obiettivi (per ora):** trading execution, ordini reali, KYC, multi-tenant billing enterprise.

**Scope MVP:** 16 pagine funzionanti, ~80 endpoint REST, 1 gateway WebSocket, 8 worker di ingest, 6 engine analytics, 1 servizio AI.

**Vincolo economico:** l'intera pipeline dati deve funzionare con provider gratuiti (o freemium con tier gratuito sufficiente). Nessuna dipendenza da provider premium a pagamento nella fase MVP.

---

## 2. Architettura Generale

### 2.1 Stack raccomandato

| Layer | Tecnologia | Motivazione |
|---|---|---|
| **Runtime** | Node.js 20 LTS (o Python 3.11) | Ecosistema, performance I/O |
| **Framework API** | Fastify / NestJS (Node) oppure FastAPI (Python) | Type-safe, plugin, doc auto |
| **Database primario** | PostgreSQL 16 | Relazionale, JSONB, TimescaleDB extension |
| **Time-series** | TimescaleDB (est. Postgres) | Candele, tick, indicatori |
| **Cache / Realtime** | Redis 7 | Pub/Sub, cache quote, rate limit |
| **Message queue** | NATS / Redis Streams | Ingest pipeline async |
| **Object storage** | MinIO (S3-compatible) | Report PDF, trascrizioni, screenshot |
| **Search** | Meilisearch / Typesense | Ricerca strumenti full-text |
| **AI/LLM** | OpenAI API + embeddings pgvector | AI Agent, recap, RAG |
| **Container** | Docker + Docker Compose | Dev locale 1-comando |
| **Orchestrazione** | Kubernetes (futuro) | Deploy multi-nodo |
| **Auth** | JWT + refresh token | Sessioni, ruoli |
| **Monitoring** | Prometheus + Grafana + Loki | Metriche, log, alert |
| **Reverse proxy** | Caddy / Nginx | TLS, HTTP/2, rate limit |

### 2.2 Diagramma logico

```
┌─────────────────────────────────────────────────────────────────┐
│  CLIENT (SPA - Aperture Terminal HTML/JS)                       │
└───────────────┬─────────────────────────────────────────────────┘
                │ HTTPS / WSS
┌───────────────▼─────────────────────────────────────────────────┐
│  EDGE: Caddy / Nginx (TLS, rate limit, caching statico)         │
└───────────────┬─────────────────────────────────────────────────┘
                │
     ┌──────────┼──────────────┬──────────────────┐
     │          │              │                  │
┌────▼────┐ ┌───▼────┐   ┌─────▼──────┐   ┌───────▼──────┐
│ Auth    │ │ REST   │   │ WebSocket  │   │ AI Agent     │
│ Service │ │ API    │   │ Gateway    │   │ Service      │
└────┬────┘ └───┬────┘   └─────┬──────┘   └───────┬──────┘
     │          │              │                  │
     └──────────┼──────────────┴──────────────────┘
                │
     ┌──────────┼──────────┬──────────┬──────────────┐
     │          │          │          │              │
┌────▼───┐ ┌───▼───┐ ┌────▼───┐ ┌────▼────┐  ┌──────▼──────┐
│ Postgres│ │ Redis │ │ NATS   │ │ MinIO   │  │ Meilisearch │
│ +Timescale│      │ │ Streams│ │         │  │             │
└────┬───┘ └───────┘ └────┬───┘ └─────────┘  └─────────────┘
     │                    │
     │              ┌─────▼──────────────────────────┐
     │              │ INGEST PIPELINE (workers)      │
     │              │  - Quote streamer (Yahoo/FCS)  │
     │              │  - News scraper (RSS)          │
     │              │  - Insider (SEC EDGAR)         │
     │              │  - Political (House/Senate)    │
     │              │  - Calendar (FRED/Investing)   │
     │              │  - Fundamentals (SEC/FMP)      │
     │              │  - Transcripts                 │
     │              └────────────────────────────────┘
     │
┌────▼───────────────────────────┐
│ ANALYTICS ENGINE (workers)     │
│  - Pattern matcher             │
│  - Seasonality calculator      │
│  - OBOS indicators             │
│  - Fair value models           │
│  - Sentiment analyzer          │
│  - AI summarizer               │
└────────────────────────────────┘
```

### 2.3 Principi di design

1. **Stateless API** — ogni richiesta porta il token, nessuno stato server-side tranne sessione.
2. **Event-driven ingest** — i dati arrivano da streamer esterni e finiscono in coda → DB → cache → WS.
3. **Read-heavy optimization** — 90% letture, uso aggressivo Redis + materialized views.
4. **Idempotenza** — ogni worker ingest usa chiavi univoche per evitare duplicati.
5. **Fallback graceful** — se una fonte dati cade, si serve l'ultimo dato + flag `stale: true`.
6. **Observability-first** — ogni endpoint loggato con trace ID, latenza, status.
7. **Zero-cost data** — ogni dominio deve avere almeno un provider gratuito funzionante, con fallback su un secondo provider gratuito.

---

## 3. Modello Dati

### 3.1 Entità core

#### `instruments`
| Colonna | Tipo | Note |
|---|---|---|
| `id` | UUID PK | |
| `symbol` | VARCHAR(20) UNIQUE | Es. `AMD` |
| `exchange` | VARCHAR(20) | `NASDAQ`, `NYSE`, `CRYPTO`, `FOREX`, `COMMODITY` |
| `exchange_short` | VARCHAR(10) | |
| `name` | VARCHAR(255) | Ragione sociale |
| `type` | ENUM | `stock`, `etf`, `index`, `crypto`, `forex`, `commodity` |
| `sector` | VARCHAR(64) | |
| `industry` | VARCHAR(64) | |
| `country` | CHAR(2) | ISO-3166 |
| `currency` | CHAR(3) | ISO-4217 |
| `logo_url` | TEXT | |
| `website` | TEXT | |
| `isin`, `cusip`, `cik` | VARCHAR | Identificativi |
| `market_cap_usd` | NUMERIC(20,2) | |
| `shares_outstanding` | BIGINT | |
| `adr_ratio` | NUMERIC | Nullable |
| `indexes` | TEXT[] | `['SP500','NDX']` |
| `is_active` | BOOLEAN | |
| `is_delisted` | BOOLEAN | |
| `data_source` | VARCHAR(20) | `yahoo`, `fcs`, `sec`, `macrotrends` |
| `created_at`, `updated_at` | TIMESTAMPTZ | |

Indici: `symbol`, `exchange+symbol`, GIN su `indexes`.

#### `market_data_daily` (hypertable TimescaleDB)
| Colonna | Tipo |
|---|---|
| `instrument_id` | UUID FK |
| `date` | DATE |
| `open`, `high`, `low`, `close`, `adj_close` | NUMERIC(18,6) |
| `volume` | BIGINT |
| `change_pct` | NUMERIC(10,4) |
| `source` | VARCHAR(20) |

PK: `(instrument_id, date)`.

#### `market_data_intraday` (hypertable)
Stessa struttura ma con `ts TIMESTAMPTZ` granularità 1m/5m/15m/1h.
Retention: 30 giorni → downsampling automatico a 1h.

#### `market_quotes` (Redis + Postgres mirror)
```json
{
  "symbol": "AMD",
  "price": 502.66,
  "bid": 502.60,
  "ask": 502.72,
  "change_pct": 1.29,
  "volume": 38200000,
  "ts": "2026-09-15T16:00:00Z",
  "market_state": "open",
  "source": "yahoo",
  "stale": false
}
```
TTL Redis: 5 min. Persist Postgres ogni 30s.

### 3.2 User & Watchlist

#### `users`
`id`, `email`, `name`, `avatar_url`, `locale`, `theme`, `created_at`, `last_visit`, `stripe_customer_id`, `subscription_tier`, `trial_ends_at`, `achievements` JSONB.

#### `watchlists`
`id`, `user_id`, `name`, `description`, `order`, `is_default`.

#### `watchlist_items`
`watchlist_id`, `instrument_id`, `position`, `added_at`.
UNIQUE `(watchlist_id, instrument_id)`.

### 3.3 Analytics

#### `patterns`
```json
{
  "instrument_id": "uuid",
  "timeframe": "1M",
  "robustness_score": 5,
  "scenario": "bull",
  "probability": 100,
  "expected_high_pct": 82.5,
  "expected_low_pct": -5.2,
  "matches": [
    { "score": 5.64, "past_start": "2023-10-17", "future_end": "2023-12-12", "high_var": 78.99 }
  ],
  "current_pattern": { "start": "2026-08-17", "end": "2026-09-14" }
}
```

#### `seasonality`
`instrument_id`, `month` (1-12), `avg_return_pct`, `win_rate`, `sample_years`, `computed_at`.

#### `obos_indicators`
`instrument_id`, `ts`, `rsi_14`, `stoch_k`, `stoch_d`, `williams_r`, `cci_20`, `rsi_label`, `stoch_label`, `williams_label`, `cci_label`.

#### `fair_values`
`instrument_id`, `method` (ENUM: `dcf`, `lynch`, `eva`, `ev_sales`), `value`, `delta_pct`, `is_forecast`, `period`, `inputs` JSONB, `computed_at`.

#### `solidity_scores`
`instrument_id`, `ts`, `altman_z`, `piotroski_f`, `beneish_m`.

#### `value_generation`
`instrument_id`, `year`, `sales_per_share`, `ni_per_share`, `fcf_per_share`, `gross_profit_per_share`, `shareholders_yield`.

#### `revenue_by_product`
`instrument_id`, `fiscal_year`, `product`, `revenue`, `share_pct`.

### 3.4 Flussi

#### `news`
`id`, `instrument_id` (nullable), `title`, `url`, `source`, `published_at`, `sentiment` ENUM(`bull|bear|neutral`), `sentiment_score` (-1..1), `summary`, `tags` TEXT[].

#### `insider_transactions`
`id`, `instrument_id`, `insider_name`, `role`, `transaction_type` (`buy|sell|option`), `shares`, `price`, `value_usd`, `date`, `filing_url`, `source_id`.

#### `political_transactions`
`id`, `instrument_id`, `politician_name`, `party` (`D|R|I`), `chamber` (`house|senate`), `state`, `committee`, `transaction_type`, `amount_min`, `amount_max`, `date`, `filing_url`.

#### `earnings_calendar`
`id`, `instrument_id`, `date`, `time` (`bmo|amc`), `eps_est`, `eps_actual`, `revenue_est`, `revenue_actual`, `is_beat`.

#### `economic_calendar`
`id`, `date`, `country`, `event`, `importance` (`low|medium|high`), `previous`, `estimate`, `actual`, `source`.

#### `transcripts`
`id`, `instrument_id`, `fiscal_period`, `date`, `duration_min`, `content` TEXT, `language`, `source_url`.

### 3.5 AI

#### `ai_conversations`
`id`, `user_id`, `instrument_id` (nullable), `title`, `created_at`.

#### `ai_messages`
`id`, `conversation_id`, `role` (`user|assistant`), `content`, `tokens_used`, `model`, `ts`.

#### `ai_embeddings` (pgvector)
`id`, `source_type` (`news|transcript|filing`), `source_id`, `content`, `embedding VECTOR(1536)`.

### 3.6 Sistema

#### `notifications`
`id`, `user_id`, `type`, `title`, `body`, `instrument_id`, `read_at`, `created_at`.

#### `alerts`
`id`, `user_id`, `instrument_id`, `condition` (`above|below|pct_change`), `threshold`, `is_active`, `triggered_at`.

#### `audit_log`
`id`, `user_id`, `action`, `entity`, `entity_id`, `payload` JSONB, `ip`, `ts`.

#### `ingest_sources` (NUOVO)
| Colonna | Tipo | Note |
|---|---|---|
| `id` | UUID PK | |
| `domain` | VARCHAR(32) | `quote`, `fundamentals`, `news`, `insider`, ... |
| `provider` | VARCHAR(32) | `yahoo`, `fcs`, `sec`, `fred`, ... |
| `priority` | INT | 1 = primary, 2 = fallback |
| `is_active` | BOOLEAN | |
| `last_success_at` | TIMESTAMPTZ | |
| `last_error_at` | TIMESTAMPTZ | |
| `error_count_24h` | INT | |
| `rate_limit_per_min` | INT | |
| `config` | JSONB | `{ api_key_env: 'FCS_API_KEY' }` |

---

## 4. API REST — Contratto Completo

### 4.1 Convenzioni generali

- **Base URL:** `/api/v1`
- **Auth:** `Authorization: Bearer <token>` (tranne endpoint pubblici)
- **Content-Type:** `application/json; charset=utf-8`
- **Error format:**
```json
{
  "error": {
    "code": "INSTRUMENT_NOT_FOUND",
    "message": "Instrument with symbol 'XYZ' not found",
    "details": { "symbol": "XYZ" },
    "trace_id": "01HF..."
  }
}
```
- **Pagination:** `?page=1&limit=50` oppure cursor `?cursor=<opaque>&limit=50`
- **Sorting:** `?sort=-market_cap_usd` (prefisso `-` per DESC)
- **Filtri:** `?sector=technology&market_cap_min=1000000000`
- **Field selection:** `?fields=symbol,name,price,change_pct`
- **Rate limiting:** header `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`
  - Anon: 60 req/min · Free: 300 req/min · Pro: 3000 req/min
- **Idempotency:** header `Idempotency-Key` per POST critici

### 4.2 Endpoints per pagina

#### 4.2.1 Dashboard
```
GET /api/v1/dashboard/summary
```
**Response:**
```json
{
  "market_status": "open",
  "indices": [
    { "symbol": "GSPC", "name": "S&P 500", "value": 5847.32, "change_pct": 0.82, "change_abs": 47.61 },
    { "symbol": "NDX", "name": "NASDAQ", "value": 19284.11, "change_pct": 1.24, "change_abs": 236.4 },
    { "symbol": "VIX", "name": "VIX", "value": 14.28, "change_pct": -3.4 },
    { "symbol": "US10Y", "name": "US 10Y", "value": 4.28, "change_pct": 0.47 }
  ],
  "ai_recap": {
    "headline": "I semiconduttori guidano il rally",
    "bullets": ["NVDA +2.4%", "AMD +1.3%"],
    "next_event": { "name": "FOMC", "date": "2026-09-18T20:00:00Z" },
    "sentiment": "bullish",
    "fear_greed": 72
  },
  "watchlist_performance": [],
  "top_movers": { "gainers": [], "losers": [] }
}
```
```
GET /api/v1/dashboard/chart/indices?range=1M&symbols=GSPC,NDX
```
Range: `1D,1W,1M,3M,1Y,5Y`.

#### 4.2.2 Instrument Detail
```
GET /api/v1/instruments/:exchange/:symbol
```
**Response:**
```json
{
  "instrument": {
    "symbol": "AMD", "exchange": "NASDAQ", "name": "Advanced Micro Devices, Inc.",
    "sector": "Technology", "industry": "Semiconductors", "logo_url": "https://...",
    "indexes": ["SP500","NDX","WORLD"]
  },
  "quote": {
    "price": 502.66, "change_pct": 1.29, "change_abs": 6.41, "volume": 38200000,
    "ts": "2026-09-15T16:00:00Z", "source": "yahoo", "stale": false
  },
  "meta": {
    "market_cap_usd": 819840000000, "shares_outstanding": 1631000000, "pe_ttm": 127.3,
    "eps_ttm": 3.95, "dividend_yield": 0.42, "beta_5y": 1.72, "high_52w": 520.40, "low_52w": 138.20
  }
}
```

**Sub-endpoint per tab:**
| Tab | Endpoint |
|---|---|
| Overview | `GET /instruments/:ex/:sym/overview` |
| Seasonality | `GET /instruments/:ex/:sym/seasonality?years=10` |
| Pattern | `GET /instruments/:ex/:sym/pattern?timeframe=1M\|3M\|6M` |
| OBOS | `GET /instruments/:ex/:sym/obos?range=6M` |
| Fundamentals | `GET /instruments/:ex/:sym/fundamentals/analysis` |
| Fair Value | `GET /instruments/:ex/:sym/fundamentals/fair-value` |
| Solidity | `GET /instruments/:ex/:sym/fundamentals/solidity` |
| Value Generation | `GET /instruments/:ex/:sym/fundamentals/value-generation` |
| Revenue by Products | `GET /instruments/:ex/:sym/fundamentals/revenue-products` |
| Financial Statements | `GET /instruments/:ex/:sym/financials/:type?period=annual\|quarterly` |
| Ratios | `GET /instruments/:ex/:sym/ratios` |
| Political | `GET /instruments/:ex/:sym/political?range=90d` |
| Insider | `GET /instruments/:ex/:sym/insider?range=90d` |
| News | `GET /instruments/:ex/:sym/news?page=1&limit=20` |
| Transcripts | `GET /instruments/:ex/:sym/transcripts?quarter=Q3-2026` |

**Endpoint OBOS (contratto dettagliato):**
```
GET /api/v1/instruments/:ex/:sym/obos?range=6M
```
**Response:**
```json
{
  "latest": {
    "rsi_14": 68.4, "rsi_label": "neutral_high",
    "stoch_k": 72.1, "stoch_d": 68.9, "stoch_label": "neutral_high",
    "williams_r": -28.4, "williams_label": "neutral",
    "cci_20": 112.0, "cci_label": "bullish"
  },
  "series": {
    "rsi_14": [{ "ts": "2026-03-15", "value": 45.2 }],
    "stoch_k": [], "stoch_d": [], "williams_r": [], "cci_20": []
  },
  "thresholds": {
    "rsi": { "overbought": 70, "oversold": 30 },
    "stoch": { "overbought": 80, "oversold": 20 },
    "williams": { "overbought": -20, "oversold": -80 },
    "cci": { "overbought": 100, "oversold": -100 }
  },
  "computed_at": "2026-09-15T16:05:00Z"
}
```

**Endpoint Fair Value (contratto dettagliato):**
```
GET /api/v1/instruments/:ex/:sym/fundamentals/fair-value
```
**Response:**
```json
{
  "current_price": 502.66,
  "methods": [
    { "method": "dcf", "label": "Discounted Cash Flow", "value": 616.45, "delta_pct": 22.6, "is_active": true,
      "inputs": { "fcff_5y": [4200000000,5100000000,6100000000,7200000000,8400000000], "wacc": 0.092, "terminal_growth": 0.025 },
      "computed_at": "2026-09-01T03:00:00Z" },
    { "method": "lynch", "label": "Peter Lynch", "value": 501.27, "delta_pct": -0.3, "is_active": true,
      "inputs": { "eps_ttm": 3.95, "growth_5y": 0.127 }, "computed_at": "2026-09-14T03:00:00Z" },
    { "method": "eva", "label": "Economic Value Added", "value": 293.24, "delta_pct": -41.7, "is_active": true,
      "inputs": { "nopat": 8720000000, "wacc": 0.092, "invested_capital": 24000000000 }, "computed_at": "2026-09-01T03:00:00Z" },
    { "method": "ev_sales", "label": "EV / Sales", "value": 336.49, "delta_pct": -33.1, "is_active": true,
      "inputs": { "ev_target_multiple": 8.5, "revenue_ttm": 34639000000 }, "computed_at": "2026-09-01T03:00:00Z" }
  ],
  "average": 436.86,
  "verdict": "overvalued",
  "verdict_delta_pct": 13.09
}
```

#### 4.2.3 Screener
```
POST /api/v1/screener/query
```
**Body:**
```json
{
  "filters": { "market": "US", "sector": ["Technology"], "market_cap_min": 10000000000,
    "pe_max": 50, "dividend_yield_min": 0, "rsi_min": 30, "rsi_max": 70 },
  "sort": { "field": "market_cap_usd", "dir": "desc" },
  "page": 1, "limit": 50,
  "fields": ["symbol","name","price","change_pct","market_cap_usd","pe_ttm","dividend_yield","roe","rsi_14"]
}
```
Cache Redis 60s per query identiche.
```
GET /api/v1/screener/presets
```

#### 4.2.4 Watchlist
```
GET    /api/v1/watchlists
POST   /api/v1/watchlists                     { name, description }
PATCH  /api/v1/watchlists/:id
DELETE /api/v1/watchlists/:id
GET    /api/v1/watchlists/:id/items
POST   /api/v1/watchlists/:id/items           { instrument_id }
DELETE /api/v1/watchlists/:id/items/:item_id
PATCH  /api/v1/watchlists/:id/reorder         { order: [item_id, ...] }
GET    /api/v1/watchlists/:id/quotes
```
Realtime: WS `/ws/watchlist/:id`.

#### 4.2.5 Calendar
```
GET /api/v1/calendar/economy?from=&to=&country=&importance=
GET /api/v1/calendar/earnings?from=&to=&symbols=
GET /api/v1/calendar/dividends?from=&to=&symbols=
GET /api/v1/calendar/ipo?from=&to=
GET /api/v1/calendar/summary?week=current
```

#### 4.2.6 Rankings
```
GET /api/v1/rankings/sectors?period=1M|YTD&metric=return|market_cap
GET /api/v1/rankings/industries?sector=technology
GET /api/v1/rankings/countries
GET /api/v1/rankings/instruments?sector=&metric=&limit=50
```

#### 4.2.7 Pattern (standalone)
```
GET /api/v1/pattern/:exchange/:symbol?timeframe=3M
GET /api/v1/pattern/screen?min_robustness=4&scenario=bull&limit=100
```

#### 4.2.8 Seasonality (standalone)
```
GET /api/v1/seasonality/:exchange/:symbol?years=10
GET /api/v1/seasonality/:exchange/:symbol/heatmap
GET /api/v1/seasonality/screen?month=11&min_win_rate=0.7
```

#### 4.2.9 OBOS
```
GET /api/v1/obos/:exchange/:symbol?range=6M
GET /api/v1/obos/screen?rsi_min=70&rsi_max=100&limit=100
```

#### 4.2.10 Financials
```
GET /api/v1/financials/:exchange/:symbol/statements?type=income|balance|cash&period=annual|quarterly&years=5
GET /api/v1/financials/:exchange/:symbol/ratios
GET /api/v1/financials/:exchange/:symbol/segments
```

#### 4.2.11 News
```
GET  /api/v1/news?symbols=&sources=&sentiment=&from=&to=&page=&limit=
GET  /api/v1/news/:id
POST /api/v1/news/:id/summarize
GET  /api/v1/news/sentiment/aggregate?symbols=&window=24h
```

#### 4.2.12 Insider
```
GET /api/v1/insider/:exchange/:symbol?range=90d
GET /api/v1/insider/:exchange/:symbol/summary
GET /api/v1/insider/screen?net_position_min=&limit=100
```

#### 4.2.13 Political
```
GET /api/v1/political/:exchange/:symbol?range=90d
GET /api/v1/political/politician/:id
GET /api/v1/political/screen?party=&chamber=&min_amount=&limit=100
GET /api/v1/political/aggregate?period=6M
```

#### 4.2.14 Transcripts
```
GET /api/v1/transcripts/:exchange/:symbol?quarter=Q3-2026
GET /api/v1/transcripts/:id
GET /api/v1/transcripts/:id/summary
GET /api/v1/transcripts/search?q=guidance&symbols=
```

#### 4.2.15 Achievements
```
GET /api/v1/achievements
GET /api/v1/achievements/me
```

#### 4.2.16 Settings
```
GET    /api/v1/me
PATCH  /api/v1/me                             { name, locale, theme, currency }
GET    /api/v1/me/api-keys
POST   /api/v1/me/api-keys/rotate
GET    /api/v1/me/sessions
DELETE /api/v1/me/sessions/:id
```

#### 4.2.17 AI Agent
```
POST /api/v1/ai/chat
```
**Body:**
```json
{
  "conversation_id": "uuid|null",
  "instrument_id": "uuid|null",
  "message": "Analizza il pattern di AMD",
  "context": { "page": "instrument", "tab": "pattern" }
}
```
**Response:** SSE stream oppure WebSocket.
```
GET    /api/v1/ai/conversations
GET    /api/v1/ai/conversations/:id
DELETE /api/v1/ai/conversations/:id
```

---

## 5. WebSocket Gateway

### 5.1 Endpoint
`wss://api.aperture.terminal/ws`

### 5.2 Autenticazione
Primo messaggio: `{ "type": "auth", "token": "<JWT>" }`.
Server risponde `{ "type": "auth_ok", "user_id": "..." }` oppure `auth_error`.

### 5.3 Canali (channels)
| Canale | Descrizione |
|---|---|
| `quotes:{symbol}` | Push quote tick per simbolo |
| `watchlist:{id}` | Batch quote per watchlist |
| `news:{symbol}` | Nuove notizie in tempo reale |
| `insider:{symbol}` | Nuovi filing |
| `political` | Nuovi trade politici (global) |
| `ai:{conversation_id}` | Stream risposte AI |

### 5.4 Sottoscrizione
```json
{ "type": "subscribe", "channel": "quotes:AMD" }
{ "type": "unsubscribe", "channel": "quotes:AMD" }
```

### 5.5 Messaggi server → client
```json
{ "type": "quote", "channel": "quotes:AMD", "data": { "price": 502.66, "change_pct": 1.29, "ts": "..." } }
```

### 5.6 Heartbeat
Ping ogni 30s, timeout 60s.

### 5.7 Rate limit
Max 50 canali per connessione, 10 subscribe/sec.

---

## 6. Pipeline di Ingest

### 6.1 Fonti dati — Provider gratuiti con fallback multi-provider

La pipeline deve funzionare senza alcun provider premium a pagamento. Ogni dominio ha **2+ provider gratuiti** ordinati per priorità. Se il primary fallisce, il sistema scala automaticamente al fallback.

#### 6.1.1 Tabella provider (tier gratuito)
| Dominio | Provider primario | Fallback 1 | Fallback 2 | Costo | API Key |
|---|---|---|---|---|---|
| Quote US (EOD + delayed) | Yahoo Finance | FCS API | Finnhub | Gratis/Freemium | No / Sì / Sì |
| Quote multi-asset | FCS API | Finnhub | Yahoo Finance | Freemium | Sì |
| Storico OHLC daily | Yahoo Finance | Alpha Vantage | Stooq | Gratis | No / Sì / No |
| Storico OHLC intraday | Yahoo Finance | Twelve Data | — | Gratis | No / Sì |
| Fundamentals (ufficiali) | SEC EDGAR XBRL | Macrotrends | Finviz | Gratis | No |
| Fundamentals (storico lungo) | Macrotrends | SEC EDGAR | — | Gratis | No |
| Screener / snapshot | Finviz | TradingView | — | Gratis | No |
| Macro (CPI, GDP, tassi) | FRED (St. Louis Fed) | World Bank API | — | Gratis | Sì (free) |
| Insider (Form 4) | SEC EDGAR | OpenInsider | — | Gratis | No |
| Political trades | House.gov disclosures | Senate.gov eFD | — | Gratis | No |
| News | RSS multipli (Reuters, CNBC, WSJ) | Google News RSS | — | Gratis | No |
| Transcripts | SeekingAlpha (scraper) | Motley Fool | — | Gratis (limitato) | No |
| Earnings calendar | Yahoo Finance | Investing.com (scraper) | — | Gratis | No |
| Crypto | Binance WS | CoinGecko API | — | Gratis | No |
| Forex | FCS API | Frankfurter (ECB) | — | Gratis | Sì / No |
| Indici | Yahoo Finance | Stooq | — | Gratis | No |

#### 6.1.2 Dettaglio provider gratuiti
| Provider | Copertura | Limiti | Formato | Note |
|---|---|---|---|---|
| Yahoo Finance | Globale, azioni/ETF/indici/crypto/forex | Rate-limit soft, no key | JSON (endpoint non ufficiale) | Endpoint `query1.finance.yahoo.com` — usare `yahoo-finance2` npm |
| FCS API | 1.385 simboli real-time + 2.000 forex | 500 chiamate/mese free | REST + WebSocket | WebSocket gratuito su forex |
| Finnhub | Azioni US + crypto | 60 chiamate/min | REST + WebSocket | Richiede API key gratuita |
| SEC EDGAR | Tutte le aziende quotate US | 10 req/sec, User-Agent richiesto | REST + XBRL | Fonte ufficiale, no chiave |
| FRED | Indicatori macro US | Illimitato | REST | Richiede API key gratuita |
| Macrotrends | 10+ anni di fundamentals | Soft rate-limit | HTML (scraper) | Parsing HTML |
| Finviz | Screener + snapshot | Soft rate-limit | HTML (scraper) | Parsing HTML con cheerio |
| Binance | Crypto (300+ coppie) | Illimitato | REST + WebSocket | Fonte ufficiale |
| CoinGecko | Crypto (10.000+ coin) | 30 chiamate/min | REST | No API key |
| Frankfurter | Forex (BCE) | Illimitato | REST | No API key |

#### 6.1.3 Mappatura sostituzione provider premium → gratuito
| Dominio | Provider originale (premium) | Sostituto gratuito |
|---|---|---|
| Quote live US | Polygon.io | FCS API (real-time) / Yahoo (EOD+delay) |
| Quote EU | EODHD / TwelveData | Yahoo Finance (.MI, .DE, .PA, ...) |
| Fundamentals | Financial Modeling Prep | SEC EDGAR XBRL + Macrotrends |
| Filings/Insider | SEC Form 4 (a pagamento) | SEC EDGAR (già gratuito) |
| Political | House/Senate (aggregatori) | House.gov / Senate.gov (scraper) |
| News | Benzinga | RSS feed multipli |
| Transcripts | SeekingAlpha (premium) | SeekingAlpha (scraper free tier) |
| Calendar | Econoday / FMP | FRED + Investing.com (scraper) |
| Crypto | Binance WS (già gratuito) | Nessuna modifica |
| Forex | OANDA / Polygon FX | FCS API + Frankfurter |

#### 6.1.4 Strategia di fallback
Ogni worker di ingest segue questo pattern:
1. Leggi config da tabella `ingest_sources` (domain, provider, priority)
2. Prova provider `priority=1`
3. Se HTTP 429 / 5xx / timeout → log errore, incrementa `error_count_24h`
4. Se `error_count_24h > 10` → disattiva provider per 1h (circuit breaker)
5. Passa a provider `priority=2` (fallback)
6. Se anche fallback fallisce → serve ultimo dato con flag `stale=true`
7. Alert Slack se tutti i provider di un dominio falliscono

**Circuit breaker:** ogni provider ha uno stato `closed / open / half-open`. Dopo 10 errori consecutivi → `open` per 1h, poi `half-open` (1 tentativo).

### 6.2 Worker pattern
1. Legge dalla fonte (WS, REST polling, RSS, scraping).
2. Normalizza lo schema.
3. Valida (controlli sanity, es. price > 0).
4. Scrive su NATS stream `ingest.<domain>`.
5. Consumer separato scrive su Postgres/Redis.

### 6.3 Idempotenza
Ogni record ha `source_id` + `source_ts`. UNIQUE `(source, source_id)`.

### 6.4 Gestione errori
- Retry esponenziale (1s, 5s, 30s, 5min, 30min).
- Dead letter queue dopo 5 tentativi.
- Alert Slack/email su error rate > 1%.

### 6.5 Esempi di ingest con provider gratuiti

#### 6.5.1 Quote con Yahoo Finance (no API key)
```javascript
// workers/ingest/quote-yahoo.js
import yahooFinance from 'yahoo-finance2';

async function fetchQuotes(symbols) {
  // Nessuna API key — usa endpoint pubblici Yahoo
  const quotes = await yahooFinance.quote(symbols);
  return quotes.map(q => ({
    symbol: q.symbol,
    price: q.regularMarketPrice,
    change_pct: q.regularMarketChangePercent,
    change_abs: q.regularMarketChange,
    volume: q.regularMarketVolume,
    bid: q.bid, ask: q.ask,
    ts: new Date().toISOString(),
    source: 'yahoo'
  }));
}

const POLL_INTERVAL = 60_000; // 1 minuto
setInterval(async () => {
  const symbols = await getActiveSymbols();
  const quotes = await fetchQuotes(symbols);
  for (const q of quotes) await nats.publish('ingest.quote', JSON.stringify(q));
}, POLL_INTERVAL);
```

#### 6.5.2 Quote real-time con FCS API (WebSocket)
```javascript
// workers/ingest/quote-fcs-ws.js
import WebSocket from 'ws';
const FCS_KEY = process.env.FCS_API_KEY;
const ws = new WebSocket(`wss://fcsapi.com/v1/ws?access_key=${FCS_KEY}`);
ws.on('open', () => {
  ws.send(JSON.stringify({ action: 'subscribe', symbols: ['AMD','NVDA','META'] }));
});
ws.on('message', (raw) => {
  const tick = JSON.parse(raw);
  const normalized = {
    symbol: tick.s, price: parseFloat(tick.p), change_pct: parseFloat(tick.c),
    volume: parseInt(tick.v), ts: new Date().toISOString(), source: 'fcs'
  };
  nats.publish('ingest.quote', JSON.stringify(normalized));
});
```

#### 6.5.3 Fundamentals da SEC EDGAR (no API key)
SEC EDGAR richiede uno User-Agent con email di contatto (policy SEC).
```javascript
// workers/ingest/fundamentals-sec.js
const SEC_UA = 'Aperture Terminal research@aperture.terminal';

async function fetchCompanyFacts(cik) {
  const url = `https://data.sec.gov/api/xbrl/companyfacts/CIK${cik.padStart(10, '0')}.json`;
  const res = await fetch(url, { headers: { 'User-Agent': SEC_UA } });
  if (!res.ok) throw new Error(`SEC ${res.status}`);
  return res.json();
}

function extractFinancials(facts) {
  const usGaap = facts.facts['us-gaap'];
  const pick = (tag, unit = 'USD') => usGaap[tag]?.units?.[unit]?.slice(-8) ?? [];
  return {
    revenue: pick('Revenues'),
    net_income: pick('NetIncomeLoss'),
    eps_diluted: pick('EarningsPerShareDiluted', 'USD/shares'),
    total_assets: pick('Assets'),
    total_liabilities: pick('Liabilities'),
    equity: pick('StockholdersEquity'),
    operating_cf: pick('NetCashProvidedByUsedInOperatingActivities'),
    capex: pick('PaymentsToAcquirePropertyPlantAndEquipment')
  };
}

async function nightlyFundamentalsSync() {
  const instruments = await db.query('SELECT id, cik FROM instruments WHERE cik IS NOT NULL AND is_active = true');
  for (const inst of instruments.rows) {
    try {
      const facts = await fetchCompanyFacts(inst.cik);
      const financials = extractFinancials(facts);
      await db.query('INSERT INTO fundamentals_raw (instrument_id, data, source) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING',
        [inst.id, financials, 'sec']);
      await sleep(150); // 10 req/sec massimo
    } catch (e) { logger.error({ cik: inst.cik, error: e.message }); }
  }
}
```

#### 6.5.4 Macro da FRED (no API key)
```javascript
// workers/ingest/macro-fred.js
const FRED_KEY = process.env.FRED_API_KEY;
async function fetchSeries(seriesId) {
  const url = `https://api.stlouisfed.org/fred/series/observations?series_id=${seriesId}&api_key=${FRED_KEY}&file_type=json`;
  const res = await fetch(url);
  return res.json();
}
// Serie utili: CPI=CPIAUCSL, Fed Funds=FEDFUNDS, US 10Y=DGS10, Unemply=UNRATE, GDP=GDPC1
```

#### 6.5.5 Insider da SEC EDGAR (Form 4)
```javascript
// workers/ingest/insider-sec.js
const SEC_UA = 'Aperture Terminal research@aperture.terminal';
async function fetchLatestFilings() {
  const url = 'https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&type=4&dateb=&owner=include&count=100&output=atom';
  const res = await fetch(url, { headers: { 'User-Agent': SEC_UA } });
  const xml = await res.text();
  return parseAtom(xml); // CIK, accession, url
}
```

#### 6.5.6 News da RSS multipli
```javascript
// workers/ingest/news-rss.js
import Parser from 'rss-parser';
const parser = new Parser();
const FEEDS = [
  'https://feeds.reuters.com/reuters/businessNews',
  'https://www.cnbc.com/id/100003114/device/rss/rss.html',
  'https://feeds.a.dj.com/rss/RSSMarketsMain.xml',
  'https://finance.yahoo.com/news/rssindex',
  'https://seekingalpha.com/market_currents.xml'
];
async function pollFeeds() {
  for (const url of FEEDS) {
    try {
      const feed = await parser.parseURL(url);
      for (const item of feed.items) {
        const news = { title: item.title, url: item.link, source: feed.title,
          published_at: new Date(item.pubDate).toISOString(), summary: item.contentSnippet?.slice(0, 500) };
        await nats.publish('ingest.news.raw', JSON.stringify(news));
      }
    } catch (e) { logger.warn({ url, error: e.message }); }
  }
}
setInterval(pollFeeds, 5 * 60_000); // ogni 5 min
```

#### 6.5.7 Political trades da House.gov
```javascript
// workers/ingest/political-house.js
const HOUSE_ZIP_URL = 'https://disclosures-clerk.house.gov/public_disc/financial-pdfs/2026FD.zip';
async function syncHouseDisclosures() {
  const zip = await downloadZip(HOUSE_ZIP_URL);
  const xml = extractFile(zip, '2026FD.xml');
  const filings = parseXml(xml);
  for (const f of filings) {
    if (f.FilingType === 'P') {
      const pdfUrl = `https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/${f.DocID}.pdf`;
      const pdf = await downloadPdf(pdfUrl);
      const text = await extractPdfText(pdf);
      const transactions = parseTransactions(text);
      await nats.publish('ingest.political', JSON.stringify(transactions));
    }
  }
}
```

---

## 7. Analytics Engine

### 7.1 Pattern Matcher
- Input: ultimi N giorni di OHLC.
- Algoritmo: normalizzazione z-score → similarity DTW → top-K match → aggregazione outcome.
- Output: `patterns` table.
- Trigger: notturno 02:00 UTC + on-demand.

### 7.2 Seasonality
- Input: serie storica 10 anni.
- Calcolo: rendimento medio mensile, win rate, dev.std.
- Frequenza: settimanale (domenica).

### 7.3 OBOS — Formula implementativa
- Frequenza di calcolo: ogni 5 minuti durante market hours, ogni 1h fuori.
- Implementazione: ogni indicatore è calcolato su serie `market_data_daily` (per storico) e `market_data_intraday` (per real-time).
- Vedi sezione **7.8** per formule dettagliate.

### 7.4 Fair Value — Formula implementativa
- Frequenza: vedi tabella **7.9.5**.
- Implementazione: input da SEC EDGAR XBRL + FRED (risk-free) + Yahoo (beta, market cap).
- Vedi sezione **7.9** per formule dettagliate.

### 7.5 Solidity Scores
- Altman Z-Score, Piotroski F-Score, Beneish M-Score.
- Ricalcolo: trimestrale post-earnings.

**Altman Z-Score** (aziende manifatturiere):
$$Z = 1.2 X_1 + 1.4 X_2 + 3.3 X_3 + 0.6 X_4 + 1.0 X_5$$
dove:
- $X_1$ = Working Capital / Total Assets
- $X_2$ = Retained Earnings / Total Assets
- $X_3$ = EBIT / Total Assets
- $X_4$ = Market Value of Equity / Total Liabilities
- $X_5$ = Sales / Total Assets

Interpretazione: **Z > 2.99** = safe · **1.81 < Z < 2.99** = grey · **Z < 1.81** = distress.

**Piotroski F-Score** (0–9): 9 criteri binari (profitability, leverage, operating efficiency). **F ≥ 7** = strong · **F ≤ 3** = weak.

**Beneish M-Score**: **M < −2.22** = non manipolato · **M > −2.22** = possibile manipolazione.

### 7.6 Sentiment Analyzer
- Modello: FinBERT oppure OpenAI `gpt-4o-mini`.
- Input: titolo + summary.
- Output: score -1..1 + label.

### 7.7 AI Summarizer
- Modello: `gpt-4o` per recap lunghi, `gpt-4o-mini` per summary.
- RAG su pgvector: embedda news/transcript, recupera top-5, prompt con contesto.
- Cache risposte 1h.

### 7.8 Formule dettagliate — Indicatori OBOS

#### 7.8.1 RSI (Relative Strength Index) — 14 periodi
$$RSI = 100 - \frac{100}{1 + RS}, \quad RS = \frac{\text{Media guadagni}}{\text{Media perdite}}$$

**Algoritmo completo (Wilder smoothing):**
1. Calcola variazioni: $\Delta_i = Close_i - Close_{i-1}$
2. $Guadagno_i = \max(\Delta_i, 0)$ · $Perdita_i = \max(-\Delta_i, 0)$
3. Media iniziale (primi 14 periodi): $AvgGain_{14} = \sum_{1..14} Guadagno / 14$, idem perdite.
4. Smoothing di Wilder ($t > 14$): $AvgGain_t = (AvgGain_{t-1}\times13 + Guadagno_t) / 14$, idem perdite.
5. $RS = AvgGain / AvgLoss$
6. $RSI = 100 - (100 / (1 + RS))$

**Soglie:**
- RSI > 70 → overbought · RSI < 30 → oversold
- Bull market: range tipico 40–90 · Bear market: range tipico 10–60

```javascript
function computeRSI(closes, period = 14) {
  const gains = [], losses = [];
  for (let i = 1; i < closes.length; i++) {
    const delta = closes[i] - closes[i - 1];
    gains.push(Math.max(delta, 0)); losses.push(Math.max(-delta, 0));
  }
  let avgGain = gains.slice(0, period).reduce((a, b) => a + b, 0) / period;
  let avgLoss = losses.slice(0, period).reduce((a, b) => a + b, 0) / period;
  const rsi = [];
  rsi.push(100 - 100 / (1 + (avgLoss === 0 ? Infinity : avgGain / avgLoss)));
  for (let i = period; i < gains.length; i++) {
    avgGain = (avgGain * (period - 1) + gains[i]) / period;
    avgLoss = (avgLoss * (period - 1) + losses[i]) / period;
    rsi.push(100 - 100 / (1 + (avgLoss === 0 ? Infinity : avgGain / avgLoss)));
  }
  return rsi;
}
```

#### 7.8.2 Stochastic Oscillator — (14, 3, 3)
$$\%K = \frac{C - L_{14}}{H_{14} - L_{14}} \times 100$$
$$\%D = SMA_3(\%K)$$
- $C$ = chiusura corrente · $L_{14}$ = minimo 14 periodi · $H_{14}$ = massimo 14 periodi

**Soglie:** %K > 80 → overbought · %K < 20 → oversold

```javascript
function computeStochastic(highs, lows, closes, kPeriod = 14, dPeriod = 3) {
  const k = [];
  for (let i = kPeriod - 1; i < closes.length; i++) {
    const hh = Math.max(...highs.slice(i - kPeriod + 1, i + 1));
    const ll = Math.min(...lows.slice(i - kPeriod + 1, i + 1));
    k.push(((closes[i] - ll) / (hh - ll)) * 100);
  }
  const d = [];
  for (let i = dPeriod - 1; i < k.length; i++)
    d.push(k.slice(i - dPeriod + 1, i + 1).reduce((a, b) => a + b, 0) / dPeriod);
  return { k, d };
}
```

#### 7.8.3 Williams %R — 14 periodi
$$\%R = -100 \times \frac{H_{14} - C}{H_{14} - L_{14}}$$

Nota: Il Williams %R è una versione **invertita** del %K dello Stochastic. Scala: da 0 (massimo) a −100 (minimo).

**Soglie:** %R > −20 → overbought · %R < −80 → oversold

```javascript
function computeWilliamsR(highs, lows, closes, period = 14) {
  const r = [];
  for (let i = period - 1; i < closes.length; i++) {
    const hh = Math.max(...highs.slice(i - period + 1, i + 1));
    const ll = Math.min(...lows.slice(i - period + 1, i + 1));
    r.push(-100 * (hh - closes[i]) / (hh - ll));
  }
  return r;
}
```

#### 7.8.4 CCI (Commodity Channel Index) — 20 periodi
$$CCI = \frac{TP - SMA_{20}(TP)}{0.015 \times \text{Deviazione Media}}$$

- $TP = \frac{H + L + C}{3}$ (Prezzo Tipico)
- $\text{Deviazione Media} = \frac{\sum_{i=1}^{n} |TP_i - SMA_{20}(TP)|}{n}$

Nota: Il coefficiente **0.015** garantisce che circa il 70–80% dei valori cada nel range +100/−100.

**Soglie:**
- CCI > +100 → bullish · CCI < −100 → bearish
- CCI > +200 → overbought · CCI < −200 → oversold

```javascript
function computeCCI(highs, lows, closes, period = 20) {
  const tp = closes.map((c, i) => (highs[i] + lows[i] + c) / 3);
  const cci = [];
  for (let i = period - 1; i < tp.length; i++) {
    const slice = tp.slice(i - period + 1, i + 1);
    const sma = slice.reduce((a, b) => a + b, 0) / period;
    const md = slice.reduce((a, b) => a + Math.abs(b - sma), 0) / period;
    cci.push((tp[i] - sma) / (0.015 * md));
  }
  return cci;
}
```

#### 7.8.5 Tabella riepilogativa indicatori OBOS
| Indicatore | Periodo | Formula sintetica | Overbought | Oversold | Range |
|---|---|---|---|---|---|
| RSI | 14 | $100 - 100/(1+RS)$ | > 70 | < 30 | 0–100 |
| Stochastic %K | 14 | $(C-L_{14})/(H_{14}-L_{14})\times100$ | > 80 | < 20 | 0–100 |
| Stochastic %D | 3 | $SMA_3(\%K)$ | > 80 | < 20 | 0–100 |
| Williams %R | 14 | $-100\times(H_{14}-C)/(H_{14}-L_{14})$ | > −20 | < −80 | −100–0 |
| CCI | 20 | $(TP-SMA_{20})/(0.015\times MD)$ | > +100 | < −100 | illimitato |

### 7.9 Formule dettagliate — Fair Value

#### 7.9.1 Peter Lynch Fair Value
$$FV_{Lynch} = EPS_{TTM} \times g$$
- $EPS_{TTM}$ = Earnings Per Share trailing 12 mesi
- $g$ = tasso di crescita degli utili (5 anni), **cappato al 25%**

Formula completa (GuruFocus):
$$FV_{Lynch} = PEG \times g_{5Y} \times EPS_{TTM}$$
dove PEG = 1 per definizione (il fair P/E è uguale al growth rate).

**Regole di applicazione:**
- Se $g > 25\%$ → si usa $g = 25\%$
- Se $g < 5\%$ → il fair value non viene calcolato (null)
- Per le banche: sostituire $g_{EBITDA}$ con $g_{book\_value}$
- Per le utilities: usare growth del dividendo

```javascript
function lynchFairValue(eps_ttm, growth_rate_5y) {
  const g = Math.min(growth_rate_5y, 0.25);
  if (g < 0.05) return null;
  return eps_ttm * g * 100; // PEG=1 → fair P/E = g%
}
// Esempio AMD: EPS_TTM=3.95, growth_5y=12.7%
//   ATTENZIONE: la convenzione GuruFocus usa g in punti %: FV = 3.95 × 12.7 = $50.17
//   La spec v1.1 mostra $501.27 → verifica convenzione esatta col provider di riferimento.
```

#### 7.9.2 DCF (Discounted Cash Flow)
$$V_{azienda} = \sum_{t=1}^{n} \frac{FCFF_t}{(1+WACC)^t} + \frac{TV}{(1+WACC)^n}$$

- **FCFF** (Free Cash Flow to Firm): $FCFF = EBIT \times (1-t) + Ammortamenti - \Delta NWC - Capex$
- **WACC**: $WACC = k_e \times \frac{E}{E+D} + k_d \times \frac{D}{E+D} \times (1-t)$
  - $k_e$ = costo del capitale proprio (CAPM: $k_e = r_f + \beta \times (r_m - r_f)$)
  - $k_d$ = costo del debito · $E$ = equity · $D$ = debito · $t$ = aliquota fiscale
- **Terminal Value**: $TV = \frac{FCFF_{n+1}}{WACC - g_{perpetuo}}$
- **Fair value per azione**: $FV_{DCF} = \frac{V_{azienda} - \text{Debito Netto}}{\text{Shares Outstanding}}$

```javascript
function dcfFairValue({ fcff_5y, wacc, terminal_growth, net_debt, shares_outstanding }) {
  let pv = 0;
  for (let t = 0; t < fcff_5y.length; t++) pv += fcff_5y[t] / Math.pow(1 + wacc, t + 1);
  const tv = (fcff_5y[fcff_5y.length - 1] * (1 + terminal_growth)) / (wacc - terminal_growth);
  pv += tv / Math.pow(1 + wacc, fcff_5y.length);
  return (pv - net_debt) / shares_outstanding;
}
```

#### 7.9.3 EVA (Economic Value Added)
$$EVA = NOPAT - (WACC \times \text{Capitale Investito})$$
- $NOPAT = EBIT \times (1 - t)$
- $\text{Capitale Investito} = \text{Equity} + \text{Debito a lungo termine}$

$$FV_{EVA} = \frac{\text{Equity} + \sum_{t=1}^{n}\frac{EVA_t}{(1+WACC)^t}}{\text{Shares Outstanding}}$$

**Interpretazione:** EVA > 0 → l'azienda crea valore · EVA < 0 → distrugge valore.

```javascript
function evaFairValue({ ebit, tax_rate, equity, long_term_debt, wacc, shares_outstanding, growth_rate = 0.03, years = 5 }) {
  const nopat = ebit * (1 - tax_rate);
  const invested_capital = equity + long_term_debt;
  const eva = nopat - wacc * invested_capital;
  let pv_eva = 0;
  for (let t = 1; t <= years; t++) {
    const eva_t = eva * Math.pow(1 + growth_rate, t);
    pv_eva += eva_t / Math.pow(1 + wacc, t);
  }
  return (equity + pv_eva) / shares_outstanding;
}
```

#### 7.9.4 EV/Sales Fair Value
$$EV = \text{Market Cap} + \text{Debito Netto}$$
$$EV_{fair} = EV/Sales_{target} \times \text{Revenue}_{TTM}$$
$$\text{Fair Value per azione} = \frac{EV_{fair} + \text{Cassa} - \text{Debito}}{\text{Shares Outstanding}}$$

- $EV/Sales_{target}$ = multiplo medio di settore (da comparabili — Finviz)

```javascript
function evSalesFairValue({ sector_ev_sales_median, revenue_ttm, cash, total_debt, shares_outstanding }) {
  const ev_fair = sector_ev_sales_median * revenue_ttm;
  return (ev_fair + cash - total_debt) / shares_outstanding;
}
```

#### 7.9.5 Tabella riepilogativa modelli Fair Value
| Metodo | Input principali | Output | Cosa misura | Frequenza |
|---|---|---|---|---|
| Peter Lynch | EPS_TTM, growth 5Y | Prezzo fair | Valore relativo alla crescita | Settimanale |
| DCF | FCFF, WACC, terminal growth | Valore d'impresa | Valore intrinseco assoluto | Mensile |
| EVA | NOPAT, WACC, capitale investito | Valore economico | Creazione di valore | Mensile |
| EV/Sales | EV, Sales, multiplo settore | Valore d'impresa | Valore relativo alle vendite | Mensile |

#### 7.9.6 Formula di aggregazione (Average Fair Value)
La pagina Instrument → Fundamentals mostra un **"Average Fair Value"** come media ponderata dei metodi selezionati:
$$FV_{media} = \frac{\sum_{i=1}^{k} FV_i \times w_i}{\sum_{i=1}^{k} w_i}$$

---

## 8. Sicurezza

### 8.1 Autenticazione
- JWT HS256, expiry 15 min, refresh 30 giorni.
- Rotazione refresh token a ogni uso.
- Blacklist su Redis per revoca.

### 8.2 Autorizzazione
- Ruoli: `anon`, `free`, `pro`, `admin`.
- RBAC middleware.
- Feature gating: es. `pattern` solo per `pro`.

### 8.3 Rate limiting
- Per IP (anonimo) + per user_id (autenticato).
- Sliding window su Redis.

### 8.4 Input validation
- JSON Schema (Ajv) su tutti i body.
- Sanitizzazione SQL via prepared statements.
- CSP stretta, CORS whitelist.

### 8.5 Secrets
- `.env` in dev, Vault/K8s Secrets in prod.
- Mai commit di chiavi.

### 8.6 GDPR
- `GET /me/data-export` e `DELETE /me`.
- Log anonimizzati dopo 90 giorni.

---

## 9. Performance & SLA

| Metrica | Target |
|---|---|
| Latenza API p95 | < 200 ms |
| Latenza API p99 | < 500 ms |
| Latenza quote push | < 500 ms dal broker |
| Uptime | 99.9% |
| Throughput | 10k req/s |
| Concurrent WS | 50k |

**Strategie:**
- Redis cache per endpoint hot.
- Postgres read replicas.
- CDN per asset statici.
- Compressione Brotli.
- HTTP/2 + HTTP/3.

---

## 10. Observability

### 10.1 Metriche (Prometheus)
- `http_request_duration_seconds`
- `http_requests_total`
- `ws_connections_active`
- `ingest_events_total`
- `db_query_duration_seconds`
- `redis_hit_ratio`

### 10.2 Log (Loki)
JSON: `ts`, `level`, `trace_id`, `user_id`, `endpoint`, `latency_ms`, `status`, `msg`.

### 10.3 Tracing (OpenTelemetry)
Span per richiesta HTTP, backend Jaeger/Tempo.

### 10.4 Alert
- Error rate > 1% per 5 min → PagerDuty.
- Ingest stalled > 10 min → Slack.
- DB replication lag > 30s → Slack.

---

## 11. Specifica Pagine

### 11.1 Panoramica pagine
| # | Pagina | Tipo | Auth | Realtime |
|---|---|---|---|---|
| 1 | Dashboard | Overview | free | sì (indices) |
| 2 | Instrument | Detail | free | sì (quote) |
| 3 | Screener | Query | free | no |
| 4 | Watchlist | List | free | sì (quotes) |
| 5 | Calendar | Timeline | free | no |
| 6 | Rankings | List | free | no |
| 7 | Pattern | Analysis | pro | no |
| 8 | Seasonality | Analysis | pro | no |
| 9 | OBOS | Analysis | pro | no |
| 10 | Financials | Statements | free | no |
| 11 | News | Feed | free | sì (breaking) |
| 12 | Insider | Feed | pro | sì |
| 13 | Political | Feed | pro | sì |
| 14 | Transcripts | Reader | pro | no |
| 15 | Achievements | Profile | free | no |
| 16 | Settings | Config | free | no |

### 11.2 DASHBOARD
**Contenuto:**
- Header: saluto utente + stato mercato ("USA aperti · chiusura tra 4h 12m") + segmented Oggi/Settimana/Mese.
- KPI strip (4 card): S&P 500, NASDAQ, VIX, US 10Y — valore + variazione % + assoluta.
- Chart area grande (2/3): "Andamento indici" — S&P 500 + NASDAQ sovrapposti, range 1G/1S/1M/3M/1A.
- Card laterale (1/3): "AI Market Recap" — alert colorati + righe Sentiment e Fear & Greed.
- Riga bottom: 2 tabelle (Watchlist performance oggi + Top movers S&P 500).

**Backend:** `GET /dashboard/summary` (cache 30s), `GET /dashboard/chart/indices` (cache 5 min), WS `quotes:GSPC|NDX|VIX|US10Y`.

### 11.3 INSTRUMENT
- **Header strumento:** logo 56px, nome + ticker + exchange, tag (indici/settore/industria), prezzo grande (26px), variazione, timestamp, bottone "Ask AI".
- **Tab bar (11 tab):** Overview, Seasonality, Pattern, OBOS, Fundamentals, Financial Statements, Ratios, Political, Insider, News, Transcripts.
- **Overview:** 4 KPI (Market Cap, P/E TTM, EPS TTM, Dividend Yield) + chart prezzo/volumi + Key stats (O/H/L, volume, 52W H/L, beta, short float).
- **Seasonality:** 4 KPI + heatmap 12 celle + chart bar rendimenti mensili.
- **Pattern:** 4 KPI (robustezza, match, scenario, range) + candlestick + proiezione tratteggiata.
- **OBOS:** 4 KPI (RSI, %K, %R, CCI) + chart RSI 70/30 + chart Stochastic 80/20.
- **Fundamentals:** Fair Value grid 4 card + banner Average + Solidity 3 card + Value Generation 2 chart + Revenue by Products (bar stacked + donut).
- **Financial Statements:** segmented Income/Balance/Cash + tabella con sparkline e voci indentate.
- **Ratios:** Profitability/Solvency/Efficiency + chart Margin/ROE linee + Debt/Equity barre.
- **Political / Insider / News / Transcripts:** vedi pagine standalone.

**Backend:** `GET /instruments/:ex/:sym` + 14 sub-endpoint, WS `quotes:AMD` quando tab aperto.

### 11.4 SCREENER
- Barra filtri inline (Mercato, Settore, Market cap, P/E max, Dividend, RSI) + "Applica filtri".
- Tabella 9 colonne (Ticker, Prezzo, Var%, Mkt Cap, P/E, Div%, ROE, RSI, Trend 6M sparkline).
- POST `/screener/query` debounced 300ms, paginato 50/pp.

### 11.5 WATCHLIST
- Lista `wl-item` con griglia 4 colonne: logo+ticker+nome, sparkline, prezzo, var%.
- Quote live via WS, drag & drop reorder, click → Instrument.

### 11.6 CALENDAR
- Card "Eventi in arrivo" griglia `[data|evento|paese|impatto]` + card Riepilogo settimana.

### 11.7 RANKINGS
- 3 KPI + tabella classifica settori (Perf 1M, Perf YTD, Mkt Cap, P/E, Trend sparkline).

### 11.8–11.15 PAGINE STANDALONE
Pattern / Seasonality / OBOS / Financials / News / Insider / Political / Transcripts: stessi KPI e chart delle corrispondenti tab della pagina Instrument, ma su intero viewport, con segmented per il cambio simbolo.

### 11.16 ACHIEVEMENTS
- Header + KPI "6/8 sbloccati" + grid badge (8): Innovator, Visionary, Sniper, Oracle, OpenAI Award, Alpha Hunter, Insider, Pioneer.

### 11.17 SETTINGS
- Grid 2×2: Profilo, Preferenze (tema/lingua/valuta), API & Data, Zona pericolosa.

### 11.18 Componenti globali
- **Topbar:** search con dropdown live, icon-btn AI Agent, Notifiche (badge), Impostazioni.
- **Command Palette (⌘K):** overlay blur, input + list raggruppata, navigazione ↑↓/Invio/Esc.
- **AI Agent flottante:** toggle 52px bottom-right, pannello 380px.
- **Notification panel:** dropdown da campanella.

---

## 12. Stile & Design System

### 12.1 Tema (dark-only)
```css
--bg: #08090b; --surface: #0e1013; --surface-2: #14171b; --surface-3: #1a1e23;
--border: #1f242a; --border-strong: #2a3038;
--text: #f2f4f7; --text-2: #a3aab4; --text-3: #6b7280; --text-4: #4a5158;
--accent: #4f8cff; --accent-hover: #6fa1ff;
--pos: #10b981; --neg: #f43f5e; --warn: #f59e0b;
--violet: #8b5cf6; --cyan: #22d3ee;
--dem: #3b82f6; --rep: #ef4444;
```

### 12.2 Tipografia
- Sans: **Inter** (400, 450, 500, 600, 700).
- Mono: **JetBrains Mono** per numeri, ticker, kbd.
- Base: 13.5px / line-height 1.45.

### 12.3 Spacing scale
4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 28, 32, 40, 60 px.

### 12.4 Border radius
- `--r-sm`: 6px · `--r`: 10px · `--r-lg`: 14px

### 12.5 Shadows
- `--shadow-1`: subtle (1px) · `--shadow-2`: media (8px blur) · `--shadow-3`: overlay (30px blur)

### 12.6 Formattazione dati
| Tipo | Backend invia | UI mostra |
|---|---|---|
| Prezzo | `502.66` (number) | `502.66` |
| Percentuale | `1.29` (number) | `+1.29%` |
| Volume | `38200000` (int) | `38.2M` |
| Market cap | `819840000000` | `$819.8B` |
| Data | `2026-09-15T16:00:00Z` | `15 Set 2026, 16:00` (locale) |
| Importo politico | `{ min: 250000, max: 500000 }` | `$250K – $500K` |

### 12.7 Colori semantici
- Verde `--pos`: variazioni positive, buy, beat.
- Rosso `--neg`: variazioni negative, sell, miss.
- Giallo `--warn`: warning, neutro-alto.
- Viola `--violet`: AI.
- Blu `--accent`: azioni primarie, link.

### 12.8 Componenti UI
- **KPI card**: label (11.5px text-3), valore (22px bold), sub (11.5px con freccia + delta).
- **Badge**: pill colorato 2px 7px, font 11px, dot opzionale 5px.
- **Sparkline**: SVG inline 70×20, polyline verde/rosso.
- **Segmented control**: bg surface-2, padding 2px, bottoni 4px 10px.
- **Row list**: chiave sinistra (text-3), valore destra, border-bottom.
- **Table**: prima colonna left, resto right, hover surface-2, th uppercase 11px.
- **Chart ApexCharts**: height 260-340, grid border, smooth curves, tooltip dark.

---

## 13. Deployment

### 13.1 Docker Compose (dev locale)
```yaml
services:
  postgres:
    image: timescale/timescaledb:latest-pg16
    environment: { POSTGRES_DB: aperture, POSTGRES_USER: aperture, POSTGRES_PASSWORD: aperture }
    ports: ["5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
  nats:
    image: nats:latest
    command: ["-js"]
    ports: ["4222:4222"]
  minio:
    image: minio/minio
    command: server /data --console-address ":9001"
    environment: { MINIO_ROOT_USER: minio, MINIO_ROOT_PASSWORD: minio123 }
    ports: ["9000:9000","9001:9001"]
  meilisearch:
    image: getmeili/meilisearch:latest
    ports: ["7700:7700"]
    environment: { MEILI_MASTER_KEY: masterKey }
  api:
    build: ./api
    depends_on: [postgres, redis, nats]
    environment:
      DATABASE_URL: postgres://aperture:***@postgres:5432/aperture
      REDIS_URL: redis://redis:6379
      NATS_URL: nats://nats:4222
      MEILI_URL: http://meilisearch:7700
    ports: ["4000:4000"]
  worker-ingest:
    build: ./workers/ingest
    depends_on: [nats, postgres, redis]
  worker-analytics:
    build: ./workers/analytics
    depends_on: [postgres]
volumes:
  pgdata:
```
**Avvio:** `docker compose up -d` → `npm run migrate` → `npm run seed` → `http://localhost:4000`.

### 13.2 Produzione
- **Kubernetes** (EKS/GKE) con HPA.
- **Managed Postgres** (RDS + Timescale Cloud).
- **Managed Redis** (ElastiCache / Upstash).
- **CDN** per frontend static (Cloudflare Pages).
- **CI/CD**: GitHub Actions.

### 13.3 Migrazioni
- Tool: **Prisma Migrate** (Node) o **Alembic** (Python).
- Versionate, applicate automaticamente al boot.

---

## 14. Roadmap

### Fase 1 — MVP (4 settimane)
- [ ] Setup repo, Docker Compose, CI base.
- [ ] Schema DB + migrazioni.
- [ ] Auth (JWT + refresh).
- [ ] API: instruments, quotes, watchlist.
- [ ] Ingest quote US via Polygon.
- [ ] WS gateway per quote.
- [ ] Frontend collegato (dashboard, instrument, watchlist).

### Fase 2 — Analytics (4 settimane)
- [ ] Seasonality, Pattern, OBOS worker.
- [ ] API endpoints analytics.
- [ ] Screener query engine.
- [ ] Calendar (economico + earnings).
- [ ] News ingest + sentiment base.

### Fase 3 — Flussi avanzati (3 settimane)
- [ ] Insider (SEC EDGAR).
- [ ] Political (House/Senate).
- [ ] Transcripts.
- [ ] Fundamentals + Fair value + Solidity.
- [ ] Financial statements.

### Fase 4 — AI & polish (3 settimane)
- [ ] AI Agent (chat + RAG).
- [ ] News recap AI.
- [ ] Achievements system.
- [ ] Notifications + alerts.
- [ ] Settings + API keys.
- [ ] Rankings.
- [ ] Performance tuning + monitoring.

### Fase 5 — Hardening (2 settimane)
- [ ] Load testing (k6).
- [ ] Security audit.
- [ ] GDPR endpoints.
- [ ] Documentazione OpenAPI.
- [ ] Deploy prod.

**Totale stimato: ~16 settimane con 2-3 dev backend.**

**NOTA v1.1:** la Fase 1 cita ancora "Polygon" come provider quote — va aggiornata a **Yahoo/FCS** (provider gratuiti, sezione 6.1) in coerenza con il vincolo zero-cost.

---

## 15. Appendice

### 15.1 Convenzioni naming
- DB: `snake_case`, tabelle plurali.
- API: `kebab-case` per path, `camelCase` per JSON.
- Env vars: `SCREAMING_SNAKE_CASE`.

### 15.2 Versionamento API
- `/api/v1/...` stabile.
- Breaking change → `/api/v2/...` con deprecation 6 mesi.

### 15.3 Feature flags
Tabella `feature_flags` + `GET /api/v1/flags`.

### 15.4 OpenAPI
Generato automaticamente → `/docs` (Swagger UI).

### 15.5 Test
- Unit: Vitest / Jest.
- Integration: Testcontainers.
- E2E: Playwright.
- Coverage target: 70%.

### 15.6 Fonti dati — link provider gratuiti
- **Yahoo Finance** (no key): https://finance.yahoo.com
- **FCS API** (freemium): https://fcsapi.com
- **Finnhub** (free tier): https://finnhub.io
- **SEC EDGAR** (gratis): https://www.sec.gov/edgar
- **FRED** (key free): https://fred.stlouisfed.org/docs/api/api_key.html
- **Macrotrends** (gratis): https://www.macrotrends.net
- **Finviz** (gratis): https://finviz.com
- **Stooq** (no key): https://stooq.com
- **Alpha Vantage** (free tier): https://alphavantage.co
- **Twelve Data** (free tier): https://twelvedata.com
- **Binance** (no key): https://www.binance.com
- **CoinGecko** (no key): https://www.coingecko.com
- **Frankfurter/ECB** (no key): https://frankfurter.app
- **Investing.com**: https://www.investing.com
- **House disclosures**: https://disclosures-clerk.house.gov
- **Senate disclosures**: https://efdsearch.senate.gov
- **OpenInsider**: https://openinsider.com

### 15.7 Variabili ambiente richieste
```env
NODE_ENV=production
PORT=4000
DATABASE_URL=postgres://...
REDIS_URL=redis://...
NATS_URL=nats://...
MINIO_ENDPOINT=...
MINIO_ACCESS_KEY=...
MINIO_SECRET_KEY=...
MEILI_URL=...
MEILI_KEY=...
JWT_SECRET=...
JWT_REFRESH_SECRET=...
FRED_API_KEY=...
HASS_API_KEY=...
OPENAI_API_KEY=...
SENTRY_DSN=...
LOG_LEVEL=info
```

### 15.8 Contatti
- Repo: `github.com/aperture/terminal`
- Docs: `docs.aperture.terminal`
- Support: `support@aperture.terminal`

---

**FINE SPECIFICA — v1.1**