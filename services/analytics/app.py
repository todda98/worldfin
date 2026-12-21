import glob, os
import datetime as dt
import duckdb
from fastapi import FastAPI
from schema.types import HealthDoc, SeriesRef
LAKE = os.environ.get("WORLDFIN_LAKE", "lake")
app = FastAPI(title="analytics")
@app.get("/health", response_model=HealthDoc)
def health():
    return HealthDoc(service="analytics", ts=dt.datetime.utcnow().timestamp())
@app.get("/features", response_model=list[SeriesRef])
def features():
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
