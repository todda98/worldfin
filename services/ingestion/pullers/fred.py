import os
import requests
import pandas as pd
from .base import write_series
def pull(series_ids):
    key = os.environ.get("FRED_API_KEY", "")
    if not key:
        return [("fred", "no-key", 0)]
    res = []
    for sid in series_ids:
        try:
            r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                             params={"series_id": sid, "api_key": key, "file_type": "json"}, timeout=30)
            r.raise_for_status()
            df = pd.DataFrame(r.json()["observations"])
            out = pd.DataFrame({
                "date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
                "close": pd.to_numeric(df["value"], errors="coerce")})
            _, n = write_series(out, sid, "fred")
            res.append((sid, "ok", n))
        except Exception as e:
            res.append((sid, f"err:{e.__class__.__name__}", 0))
    return res
