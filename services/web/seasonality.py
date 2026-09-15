"""Seasonality analytics — pure computation, no I/O.

``compute_seasonality(closes_monthly, years)`` is a deterministic function of its
inputs only (no network, no filesystem), so it can be unit-tested hermetically
(audit A5 / A8). The web endpoint feeds it the last observation per calendar
month from ``lake_db.fetch_monthly`` and wraps the result with the symbol.

Input shape: closes_monthly = [{"ymd": "YYYY-MM", "close": float}, ...] ascending.
Output: month x year return heatmap, mean monthly returns, best/worst historical
month, and a z-score for the most recent observation's calendar month.
"""
import statistics as _st

_MONTHS = ["01", "02", "03", "04", "05", "06",
           "07", "08", "09", "10", "11", "12"]


def _returns(closes_monthly):
    """Ascending monthly pct returns attributed to each observation's calendar month.

    Returns a list of (year:int, month:str, ret:float) in input order. Consecutive
    observations with the same ymd collapse so the later one wins.
    """
    seq = []
    for item in closes_monthly or []:
        try:
            ym = str(item.get("ymd", ""))[:7]
            close = float(item["close"])
        except Exception:
            continue
        if not ym or len(ym) != 7 or close <= 0 or (seq and seq[-1][2] == ym):
            continue
        seq.append((int(ym[:4]), ym[5:7], close, ym))
    out = []
    for i in range(1, len(seq)):
        py, pm, pc, pym = seq[i - 1]
        cy, cm, cc, cym = seq[i]
        if pc <= 0 or cc <= 0:
            continue
        out.append((cy, cm, (cc / pc - 1.0) * 100.0))
    return out


def compute_seasonality(closes_monthly, years=10):
    """Pure seasonality computation over monthly closes.

    ``years`` bounds the trailing window of calendar years retained in the heatmap.
    All statistics are computed only from data actually present; missing months are
    None. Returns a dict safe to serialize directly as JSON.
    """
    try:
        years = int(years)
    except Exception:
        years = 10
    if years <= 0:
        years = 10

    rets = _returns(closes_monthly)
    present_years = sorted({y for (y, _, _) in rets})
    window = set(present_years[-years:]) if present_years else set()

    # heatmap[year][month] -> last return of that month within the window
    heatmap = {}
    monthly_all = {m: [] for m in _MONTHS}
    for (y, m, r) in rets:
        if y not in window or m not in monthly_all:
            continue
        heatmap.setdefault(y, {})[m] = round(r, 4)
        monthly_all[m].append(r)

    monthly_mean = {}
    for m in _MONTHS:
        vals = monthly_all[m]
        monthly_mean[m] = round(sum(vals) / len(vals), 4) if vals else None

    scored = [(m, v) for m, v in monthly_mean.items() if v is not None]
    best = max(scored, key=lambda t: t[1]) if scored else (None, None)
    worst = min(scored, key=lambda t: t[1]) if scored else (None, None)

    # current observation: most recent return and its z-score vs that month's history
    current = {"ymd": None, "ret_mtd": None, "zscore": None}
    if rets:
        cy, cm, cr = rets[-1]
        hist = monthly_all.get(cm, [])
        current["ymd"] = f"{cy:04d}-{cm}"
        current["ret_mtd"] = round(cr, 4)
        if len(hist) >= 2:
            mu = sum(hist) / len(hist)
            sd = _st.pstdev(hist)
            current["zscore"] = round((cr - mu) / sd, 3) if sd > 1e-9 else None

    return {
        "years": years,
        "months": [f"{m}" for m in _MONTHS],
        "window_years": sorted(window),
        "heatmap": {str(y): heatmap.get(y, {}) for y in sorted(heatmap)},
        "monthly_mean": monthly_mean,
        "best_month": {"month": best[0], "mean": best[1]},
        "worst_month": {"month": worst[0], "mean": worst[1]},
        "current": current,
    }
