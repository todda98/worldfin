import glob, os, re, time
from services.ingestion.pullers import edgar
syms = set()
for p in glob.glob("lake/*.parquet"):
    s = os.path.basename(p)[:-8].upper()
    if re.fullmatch(r"[A-Z]{1,5}", s):
        syms.add(s)
syms |= {"AAPL", "MSFT", "NVDA", "TSLA", "AMZN", "GOOGL", "META", "AVGO", "AMD", "NFLX"}
for sym in sorted(syms)[:24]:
    try:
        print(sym, edgar.pull([sym]), flush=True)
    except Exception as e:
        print(sym, "ERR", type(e).__name__, flush=True)
    time.sleep(0.5)
print("SEED-DONE", flush=True)
