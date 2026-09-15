"""Full seed: 10y of history for all catalog symbols (Yahoo + FRED).
Uses the existing pullers (upsert-merge in write_series => no data loss).
Range 10y where supported; FRED pulls full history.
"""
import os, sys, time
os.environ.setdefault("WORLDFIN_LAKE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lake"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from services.ingestion.pullers import yahoo, fred, stooq

YAHOO_SYMS = ["GSPC","IXIC","DJI","RUT","VIX","STOXX50E",
              "CL=F","BZ=F","NG=F","GC=F","SI=F","HG=F","ZW=F",
              "BTC-USD","ETH-USD","SOL-USD","XRP-USD",
              "EURUSD=X","GBPUSD=X","USDJPY=X","USDCNY=X",
              "AAPL","MSFT","NVDA","AMZN","GOOGL","TSLA"]
FRED_IDS = ["CPIAUCSL","FEDFUNDS","UNRATE","DGS10","DGS10YR","T10Y2Y","GDP","SP500"]

def bar(msg=""):
    print(msg, flush=True)

t0 = time.time()
bar(f"[seed10y] start {time.time()-t0:.0f}s")

# Yahoo 10y daily
ok = err = 0
for sym in YAHOO_SYMS:
    t = time.time()
    try:
        res = yahoo.pull([sym], rng="10y")
        s, status, n = res[0] if res else (sym, "?", 0)
        tag = "OK" if status == "ok" else status
        if tag == "OK": ok += 1
        else: err += 1
        bar(f"[seed10y] {s:<12} {tag:<12} rows={n:<7} ({time.time()-t:.1f}s)")
    except Exception as e:
        err += 1
        bar(f"[seed10y] {sym:<12} EXC {e.__class__.__name__}: {e}")

# FRED full history
if os.environ.get("FRED_API_KEY"):
    for sid in FRED_IDS:
        t = time.time()
        try:
            res = fred.pull([sid])
            s, status, n = res[0] if res else (sid, "?", 0)
            tag = "OK" if status == "ok" else status
            if tag == "OK": ok += 1
            else: err += 1
            bar(f"[seed10y][fred] {s:<12} {tag:<12} rows={n:<7} ({time.time()-t:.1f}s)")
        except Exception as e:
            err += 1
            bar(f"[seed10y][fred] {sid:<12} EXC {e!r}")
else:
    bar("[seed10y][fred] FRED_API_KEY assente -> skip FRED")

bar(f"[seed10y] DONE in {time.time()-t0:.0f}s | ok={ok} err={err}")