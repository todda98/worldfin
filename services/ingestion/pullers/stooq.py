import io
import requests
import pandas as pd
from .base import write_series
BASE = "https://stooq.com/q/d/l/"
def fetch(symbol):
    r = requests.get(f"{BASE}?s={symbol}&i=d", timeout=30)
    r.raise_for_status()
    txt = r.text.strip()
    if not txt or "No data" in txt:
        return None
    df = pd.read_csv(io.StringIO(txt))
    df.columns = [c.lower().strip() for c in df.columns]
    out = pd.DataFrame({"date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d")})
    for k in ["open", "high", "low", "close", "volume"]:
        if k in df.columns:
            out[k] = pd.to_numeric(df[k], errors="coerce")
    return out.dropna(subset=["date"])
def pull(symbols):
    res = []
    for s in symbols:
        try:
            df = fetch(s)
            if df is None or len(df) == 0:
                res.append((s, "skip", 0)); continue
            _, n = write_series(df, s, "stooq")
            res.append((s, "ok", n))
        except Exception as e:
            res.append((s, f"err:{e.__class__.__name__}", 0))
    return res
