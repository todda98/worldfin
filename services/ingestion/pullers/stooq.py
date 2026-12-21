import io
import logging

import pandas as pd

from services._util import PullerError, retry_get, sanitize_sym
from .base import write_series

logger = logging.getLogger("worldfin.stooq")
BASE = "https://stooq.com/q/d/l/"


def fetch(symbol):
    symbol = sanitize_sym(symbol) or str(symbol)
    r = retry_get(f"{BASE}?s={symbol}&i=d", timeout=30)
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
        except PullerError as pe:  # noqa: BLE001 - one bad symbol must not kill the batch
            logger.error("stooq pull %s failed (%s): %s", s, pe.reason, pe.detail)
            res.append((s, f"err:{pe.reason}", 0))
        except Exception as e:  # noqa: BLE001 - parse/shape failures are permanent
            logger.error("stooq pull %s parse failure: %r", s, e)
            res.append((s, "err:parse", 0))
    return res
