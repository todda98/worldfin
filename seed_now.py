import os, sys, time
os.environ.setdefault("WORLDFIN_LAKE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lake"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from services.ingestion.pullers import yahoo, stooq

YAHOO_SYMS = ["GSPC","IXIC","DJI","RUT","VIX",
              "CL=F","BZ=F","NG=F","GC=F","SI=F","HG=F","ZW=F",
              "BTC-USD","ETH-USD","SOL-USD","XRP-USD",
              "EURUSD=X","GBPUSD=X","USDJPY=X","USDCNY=X",
              "AAPL","MSFT","NVDA","AMZN","GOOGL","TSLA"]

t0 = time.time()
print(f"[seed] start {len(YAHOO_SYMS)} yahoo + 1 stooq", flush=True)
for sym in YAHOO_SYMS:
    t = time.time()
    try:
        res = yahoo.pull([sym])
        s, status, n = res[0]
        print(f"[seed] {s:<12} {status:<18} rows={n} ({time.time()-t:.1f}s)", flush=True)
    except Exception as e:
        print(f"[seed] {sym:<12} EXC {e!r}", flush=True)
try:
    res = stooq.pull(["^STOXX50E"])
    s, status, n = res[0]
    print(f"[seed] {s:<12} {status:<18} rows={n}", flush=True)
except Exception as e:
    print(f"[seed] ^STOXX50E EXC {e!r}", flush=True)
print(f"[seed] done in {time.time()-t0:.0f}s", flush=True)
