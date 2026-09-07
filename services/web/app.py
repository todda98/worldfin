import glob, os
import datetime as dt
import pandas as pd
import httpx
import duckdb
from fastapi import FastAPI
from schema.types import HealthDoc, SeriesRef, BarRow
ANALYTICS = os.environ.get("WORLDFIN_ANALYTICS", "http://127.0.0.1:8002")
LAKE = os.environ.get("WORLDFIN_LAKE", "lake")
app = FastAPI(title="web-gateway")
def _lake_refs():
    con = duckdb.connect()
    out = []
    for f in glob.glob(os.path.join(LAKE, "*.parquet")):
        try:
            source, sym = os.path.basename(f)[:-8].split("_", 1)
            n = con.execute("SELECT count(*) FROM read_parquet(?)", [f]).fetchone()[0]
            out.append(SeriesRef(symbol=sym, source=source, rows=n))
        except Exception:
            pass
    return out
@app.get("/health", response_model=HealthDoc)
def health():
    return HealthDoc(service="web", ts=dt.datetime.utcnow().timestamp())
@app.get("/series", response_model=list[SeriesRef])
def series():
    try:
        r = httpx.get(f"{ANALYTICS}/features", timeout=5)
        r.raise_for_status()
        return [SeriesRef(**x) for x in r.json()]
    except Exception:
        return _lake_refs()
@app.get("/series/{sym}/preview", response_model=list[BarRow])
def preview(sym: str, n: int = 10):
    pat = os.path.join(LAKE, f"*_{sym.replace('/','_').replace('^','')}.parquet")
    fs = glob.glob(pat)
    if not fs:
        return []
    df = duckdb.execute(f"SELECT * FROM read_parquet(?) ORDER BY date DESC LIMIT {int(n)}", [fs[0]]).fetchdf()
    if "date" not in df.columns or len(df) == 0:
        return []
    df = df.iloc[::-1].reset_index(drop=True)
    recs = []
    for _, row in df.iterrows():
        d = {k: (None if pd.isna(row[k]) else row[k]) for k in ["date","open","high","low","close","volume"] if k in df.columns}
        recs.append(BarRow(**d))
    return recs
