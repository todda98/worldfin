import os

import pandas as pd

LAKE_DIR = os.environ.get("WORLDFIN_LAKE", "lake")
REQUIRED = ["date", "close"]
def ensure_lake():
    os.makedirs(LAKE_DIR, exist_ok=True)
    return LAKE_DIR
def write_series(df, symbol, source):
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"{source}:{symbol} missing cols {missing}")
    from services.lake_db import canon_name
    sym = canon_name(symbol)
    path = os.path.join(ensure_lake(), f"{source}_{sym}.parquet")
    new = df.copy()
    new["date"] = pd.to_datetime(new["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    new = new.dropna(subset=["date"]).reset_index(drop=True)
    merged = new
    if os.path.exists(path):
        try:
            old = pd.read_parquet(path)
            old["date"] = pd.to_datetime(old["date"], errors="coerce").dt.strftime("%Y-%m-%d")
            merged = (
                pd.concat([old, new], ignore_index=True)
                .dropna(subset=["date"])
                .sort_values("date")
                .drop_duplicates(subset=["date"], keep="last")  # newer pull wins on overlap
                .reset_index(drop=True)
            )
        except Exception:
            merged = new
    tmp = path + ".tmp"
    merged.to_parquet(tmp)          # atomic: readers never see a torn file
    os.replace(tmp, path)
    return path, len(merged)
