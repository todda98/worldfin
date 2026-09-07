import os
import datetime as dt
from fastapi import FastAPI
from schema.types import HealthDoc
from .pullers import stooq, fred
app = FastAPI(title="ingestion")
def _symbols():
    return [s.strip() for s in os.environ.get("STOOQ_SYMBOLS", "^spx").split(",") if s.strip()]
def _fred_ids():
    return [s.strip() for s in os.environ.get("FRED_SERIES", "").split(",") if s.strip()]
@app.get("/health", response_model=HealthDoc)
def health():
    return HealthDoc(service="ingestion", ts=dt.datetime.utcnow().timestamp())
@app.post("/pull")
def pull():
    out = {"stooq": stooq.pull(_symbols()), "fred": fred.pull(_fred_ids())}
    return out
