"""Keyless equity daily bars via Yahoo v8 chart API.

Stooq now sits behind a JS proof-of-work anti-bot wall from this network, so
equity price coverage is sourced here instead. A browser-like User-Agent is
required; the default python-requests UA gets 429/401.
"""
import datetime as dt
import requests
import pandas as pd
from .base import write_series

_UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120 Safari/537.36"),
    "Accept": "application/json",
}
_HOSTS = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
_BASE = "https://{host}/v8/finance/chart/{sym}?range={rng}&interval=1d"


def _parse(res):
    ts = res.get("timestamp") or []
    ind = (res.get("indicators") or {}).get("quote") or [{}]
    q = ind[0] if ind else {}

    def col(name, i):
        arr = q.get(name)
        return None if (not arr or i >= len(arr)) else arr[i]

    rows = []
    for i, t in enumerate(ts):
        close = col("close", i)
        d = dt.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d")
        if close is None:
            continue
        rows.append({"date": d, "open": col("open", i), "high": col("high", i),
                     "low": col("low", i), "close": float(close), "volume": col("volume", i)})
    if not rows:
        return None
    df = pd.DataFrame(rows)
    for c in ("open", "high", "low", "close", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.dropna(subset=["date", "close"]).reset_index(drop=True)


def _fetch(symbol, rng="3mo"):
    last = None
    for host in _HOSTS:
        try:
            r = requests.get(_BASE.format(host=host, sym=symbol, rng=rng), headers=_UA, timeout=25)
            r.raise_for_status()
            result = (r.json().get("chart") or {}).get("result") or []
            if not result:
                continue
        except Exception as e:      # transient/HTTPError on this host -> try next
            last = e
            continue
        df = _parse(result[0])
        if df is not None and len(df):
            return df
    if last is not None:
        raise last
    return None


def pull(symbols, rng="3mo", source="yahoo"):
    res = []
    for s in symbols:
        try:
            df = _fetch(s, rng)
            if df is None or len(df) == 0:
                res.append((s, "skip", 0))
                continue
            _, n = write_series(df, s, source)
            res.append((s, "ok", n))
        except Exception as e:
            res.append((s, f"err:{e.__class__.__name__}", 0))
    return res
