"""Shared lake access: one reusable DuckDB connection per process + price-file resolution."""
import glob
import os
import threading
import time

import duckdb

from schema.types import SeriesRef
from ._util import sanitize_sym

LAKE = os.environ.get("WORLDFIN_LAKE", "lake")

_conn = None
_lock = threading.Lock()
_ls_cache = [0.0, []]

# Symbols whose canonical lake name differs from the UI headline name.
PRICE_ALIASES = {
    "SP500": ["GSPC", "^GSPC", "SPX", "SPY"],
    "S&P500": ["GSPC", "^GSPC", "SPX", "SPY"],
    "NASDAQ": ["IXIC", "^IXIC", "QQQ"],
    "NDX": ["IXIC", "^IXIC", "QQQ"],
    "DOW": ["DJI", "^DJI", "DIA"],
    "DOWJONES": ["DJI", "^DJI", "DIA"],
    "GOLD": ["GC=F"],
    "OIL": ["CL=F"],
    "CRUDE": ["CL=F"],
    "BITCOIN": ["BTC-USD", "BTC"],
}


def canon_name(sym) -> str:
    """Canonical lake file-name component for a symbol (sanitized + '/'->'_', '^' dropped)."""
    return sanitize_sym(str(sym)).replace("/", "_").replace("^", "")


def get_conn():
    global _conn
    if _conn is None:
        with _lock:
            if _conn is None:
                _conn = duckdb.connect()  # in-memory, reused per process
    return _conn


def q(sql, *params):
    """Execute on the shared connection (serialized)."""
    con = get_conn()
    with _lock:
        return con.execute(sql, list(params))


def list_series():
    """Top-level lake series refs (5s TTL cache), sorted by symbol."""
    now = time.monotonic()
    if now - _ls_cache[0] < 5.0 and _ls_cache[1]:
        return _ls_cache[1]
    out = []
    for f in sorted(glob.glob(os.path.join(LAKE, "*.parquet"))):
        base = os.path.basename(f)[:-8]
        if "_" not in base:
            continue
        source, sym = base.split("_", 1)
        try:
            n = q("SELECT count(*) FROM read_parquet(?)", [f]).fetchone()[0]
        except Exception:
            continue
        out.append(SeriesRef(symbol=sym, source=source, rows=n))
    _ls_cache[:] = [now, out]
    return out


def resolve_price_file(sym):
    """First existing price parquet for sym (or its aliases), sanitized."""
    cands = [sym] + PRICE_ALIASES.get(str(sym).upper(), []) + PRICE_ALIASES.get(str(sym), [])
    seen = set()
    for c in cands:
        s = canon_name(c)
        if not s or s in seen:
            continue
        seen.add(s)
        fs = glob.glob(os.path.join(LAKE, f"*_{s}.parquet"))
        if fs:
            return sorted(fs)[0]
    return None


def read_prices(sym, limit=500, cols=("date", "open", "high", "low", "close", "volume")):
    """Ascending price rows for sym. [] when absent."""
    f = resolve_price_file(sym)
    if not f:
        return []
    colsql = ", ".join(cols)
    sql = f"SELECT {colsql} FROM read_parquet(?) ORDER BY date DESC LIMIT {int(limit)}"
    df = None
    try:
        con = duckdb.connect()
        df = con.execute(sql, [f]).fetchdf()
        con.close()
    except Exception:
        df = None
    if df is None or len(df) == 0 or "date" not in df.columns:
        return []
    keep = [c for c in cols if c in df.columns]
    return df[keep].iloc[::-1].reset_index(drop=True)


def fetch_monthly(sym, limit=10000):
    """Last observation per calendar month, ascending: [{"ymd","close"}...] (audit #1 Option A)."""
    import pandas as pd

    df = read_prices(sym, limit=limit)
    if not isinstance(df, pd.DataFrame) or len(df) == 0 \
            or "date" not in df.columns or "close" not in df.columns:
        return []
    out = []
    for d, v in zip(df["date"], df["close"]):
        try:
            if v is None or pd.isna(v):
                continue
            ym = str(d)[:7]
            if out and out[-1]["ymd"] == ym:
                out[-1]["close"] = float(v)  # ascending -> last obs of month wins
            else:
                out.append({"ymd": ym, "close": float(v)})
        except Exception:
            continue
    return out
