"""Seed FRED macro (usa .env per FRED_API_KEY). 10y+ di storia macro completa."""
import os, sys, time
os.environ.setdefault("WORLDFIN_LAKE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "lake"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except Exception as e:
    print("dotenv skip:", e)
from services.ingestion.pullers import fred

FRED_IDS = ["CPIAUCSL","FEDFUNDS","UNRATE","DGS10","DGS10YR","T10Y2Y","GDP","SP500"]
t0 = time.time()
if not os.environ.get("FRED_API_KEY"):
    print("[fred] FRED_API_KEY assente -> niente da fare")
    sys.exit(0)
ok = err = 0
for sid in FRED_IDS:
    t = time.time()
    try:
        res = fred.pull([sid])
        s, status, n = res[0] if res else (sid, "?", 0)
        tag = "OK" if status == "ok" else status
        ok += 1 if tag == "OK" else 0
        err += 0 if tag == "OK" else 1
        print(f"[fred] {s:<12} {tag:<12} rows={n:<7} ({time.time()-t:.1f}s)", flush=True)
    except Exception as e:
        err += 1
        print(f"[fred] {sid:<12} EXC {e.__class__.__name__}: {e}", flush=True)
print(f"[fred] DONE {time.time()-t0:.0f}s ok={ok} err={err}", flush=True)