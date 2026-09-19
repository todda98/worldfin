import os
import datetime as dt
from fastapi import FastAPI
from schema.types import HealthDoc
from .pullers import stooq, fred, yahoo
from pydantic import BaseModel
app = FastAPI(title="ingestion")
def _symbols():
    return [s.strip() for s in os.environ.get("STOOQ_SYMBOLS", "^spx").split(",") if s.strip()]
def _fred_ids():
    return [s.strip() for s in os.environ.get("FRED_SERIES", "").split(",") if s.strip()]
def _equity_symbols():
    return [s.strip().upper() for s in os.environ.get("YAHOO_SYMBOLS", "").split(",") if s.strip()]
@app.get("/health", response_model=HealthDoc)
def health():
    return HealthDoc(service="ingestion", ts=dt.datetime.utcnow().timestamp())
@app.post("/pull")
def pull():
    out = {"stooq": stooq.pull(_symbols()), "fred": fred.pull(_fred_ids())}
    eq = _equity_symbols()
    if eq:
        out["equity"] = yahoo.pull(eq, rng="10y")
    return out

_CATALOG = {
    "macro": [("CPIAUCSL", "CPI"), ("FEDFUNDS", "Fed Funds"), ("UNRATE", "Unemployment"),
              ("T10Y2Y", "10y-2y spread"), ("DGS10", "10y Treasury"), ("GDP", "Real GDP")],
    "index": [("GSPC", "S&P 500"), ("IXIC", "Nasdaq Comp"), ("DJI", "Dow Jones"),
              ("RUT", "Russell 2000"), ("VIX", "VIX"), ("STOXX50E", "Euro Stoxx 50")],
    "commodity": [("CL=F", "WTI crude"), ("BZ=F", "Brent"), ("NG=F", "Nat gas"),
                  ("GC=F", "Gold"), ("SI=F", "Silver"), ("HG=F", "Copper"), ("ZW=F", "Wheat")],
    "crypto": [("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum"), ("SOL-USD", "Solana"), ("XRP-USD", "XRP")],
    "fx": [("EURUSD=X", "EUR/USD"), ("GBPUSD=X", "GBP/USD"), ("USDJPY=X", "USD/JPY"), ("USDCNY=X", "USD/CNY")],
    "equity": [("AAPL", "Apple"), ("MSFT", "Microsoft"), ("NVDA", "NVIDIA"),
               ("AMZN", "Amazon"), ("GOOGL", "Alphabet"), ("TSLA", "Tesla")],
}


class PullSymbolIn(BaseModel):
    symbol: str
    category: str = "equity"


@app.get("/catalog")
def catalog(category: str = ""):
    cat = (category or "").lower()
    if not cat:
        return [{"symbol": s, "label": l, "category": c}
                for c, items in _CATALOG.items() for (s, l) in items]
    return [{"symbol": s, "label": l, "category": cat} for (s, l) in _CATALOG.get(cat, [])]


@app.post("/pull/symbol")
def pull_symbol(p: PullSymbolIn):
    sym = p.symbol.strip().upper()
    cat = (p.category or "").lower()
    try:
        if cat == "macro":
            res = fred.pull([sym])
        else:
            source = "yahoo" if cat in ("equity", "") else "mkt"
            res = yahoo.pull([sym], source=source)
        ok, status, rows = (res[0] if res else (None, None, 0))
        fund_ok = False
        if status == "ok" and cat in ("equity", ""):
            try:
                from .pullers import edgar
                fr = edgar.pull([sym])
                fund_ok = bool(fr) and fr[0][1] == "ok"
            except Exception:
                fund_ok = False
        return {"ok": status == "ok", "status": status, "rows": rows or 0,
                "symbol": sym, "category": cat, "fundamentals": fund_ok}
    except Exception as e:
        return {"ok": False, "error": f"{e.__class__.__name__}: {e}", "symbol": sym}
