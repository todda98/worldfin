import logging
import os

import pandas as pd

from services._util import PullerError, retry_get
from .base import write_series

logger = logging.getLogger("worldfin.fred")

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"


def pull(series_ids):
    key = os.environ.get("FRED_API_KEY", "")
    if not key:
        return [("fred", "no-key", 0)]
    res = []
    for sid in series_ids:
        try:
            r = retry_get(FRED_URL,
                          params={"series_id": sid, "api_key": key, "file_type": "json"},
                          timeout=30)
            r.raise_for_status()
            df = pd.DataFrame(r.json()["observations"])
            out = pd.DataFrame({
                "date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
                "close": pd.to_numeric(df["value"], errors="coerce")})
            _, n = write_series(out, sid, "fred")
            res.append((sid, "ok", n))
        except PullerError as pe:  # noqa: BLE001 - one bad series must not kill the batch
            logger.error("fred pull %s failed (%s): %s", sid, pe.reason, pe.detail)
            res.append((sid, f"err:{pe.reason}", 0))
        except Exception as e:  # noqa: BLE001 - parse/shape failures are permanent
            logger.error("fred pull %s parse failure: %r", sid, e)
            res.append((sid, "err:parse", 0))
    return res
