# worldfin — personal macro/commodity decision layer

## Run now (P0/P1, no Docker, CPU-only)
    pip install -r requirements.txt
    python run_local.py
Web: http://127.0.0.1:8003  |  analytics :8002  |  ingestion :8001
Trigger a pull:   curl -X POST http://127.0.0.1:8001/pull
List/preview:     GET /series , GET /series/{sym}/preview

## Activate real sources (edit .env, then re-run)
- Macro: set FRED_API_KEY (free) -> pulls CPIAUCSL,DGS10YR,UNRATE.
- Commodities: add confirmed tickers to STOOQ_SYMBOLS (or wire EIA/USDA pullers).

## Remote access
Run the stack at home; reach web(8003) from anywhere via Tailscale (personal free tier)
or Cloudflare Tunnel + auth. Never expose ingestion/analytics/timesfm directly.
