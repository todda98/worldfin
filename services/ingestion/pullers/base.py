import os
LAKE_DIR = os.environ.get("WORLDFIN_LAKE", "lake")
REQUIRED = ["date", "close"]
def ensure_lake():
    os.makedirs(LAKE_DIR, exist_ok=True)
    return LAKE_DIR
def write_series(df, symbol, source):
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"{source}:{symbol} missing cols {missing}")
    sym = symbol.replace("/", "_").replace("^", "")
    path = os.path.join(ensure_lake(), f"{source}_{sym}.parquet")
    df.to_parquet(path)
    return path, len(df)
