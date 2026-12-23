"""Seasonality analytics — pure computation, no I/O.

``compute_seasonality(closes_monthly, years)`` is a deterministic function of its
inputs only (no network, no filesystem), so it can be unit-tested hermetically.

Input shape: closes_monthly = [{"ymd": "YYYY-MM", "close": float}, ...] ascending.
Output:
  - heatmap: {year: {month: return}}
  - year_totals: {year: compound_return}
  - monthly_mean: {month: mean_return}
  - monthly_stats: {month: {name, full_name, mean, median, win_rate, pos_years, neg_years, total_years, min, max, std_dev}}
  - best_month: {month, name, mean, win_rate}
  - worst_month: {month, name, mean, win_rate}
  - current: {ymd, month, name, ret_mtd, hist_mean, hist_win_rate, zscore}
  - win_rate: overall win rate percentage
"""
from __future__ import annotations

import statistics as _st
from typing import Any, Dict, List

_MONTH_NAMES = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"]
_MONTH_FULL = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno",
               "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"]
_MONTHS = ["01", "02", "03", "04", "05", "06",
           "07", "08", "09", "10", "11", "12"]


def _returns(closes_monthly: List[Dict[str, Any]]):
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
        if not ym or len(ym) != 7 or close <= 0 or (seq and seq[-1][3] == ym):
            continue
        seq.append((int(ym[:4]), ym[5:7], close, ym))
    out = []
    for i in range(1, len(seq)):
        py, pm, pc, pym = seq[i - 1]
        cy, cm, cc, cym = seq[i]
        if pc <= 0 or cc <= 0:
            continue
        out.append((cy, cm, round((cc / pc - 1.0) * 100.0, 2)))
    return out


def compute_seasonality(closes_monthly: List[Dict[str, Any]], years: int = 10) -> Dict[str, Any]:
    """Pure seasonality computation over monthly closes.

    ``years`` bounds the trailing window of calendar years retained in the heatmap.
    All statistics are computed only from data actually present; missing months are None.
    Returns a dict safe to serialize directly as JSON.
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
    window_years = sorted(window)

    # heatmap[year][month] -> return % of that month
    heatmap = {}
    for (y, m, r) in rets:
        if y not in window or m not in _MONTHS:
            continue
        heatmap.setdefault(y, {})[m] = round(r, 2)

    # Compound total return for each year in the window
    year_totals = {}
    for y in window_years:
        m_dict = heatmap.get(y, {})
        if m_dict:
            compound = 1.0
            for m in _MONTHS:
                if m in m_dict and m_dict[m] is not None:
                    compound *= (1.0 + m_dict[m] / 100.0)
            year_totals[str(y)] = round((compound - 1.0) * 100.0, 2)
        else:
            year_totals[str(y)] = None

    # Per-month granular analytics across the window
    monthly_stats = {}
    monthly_mean = {}
    for idx, m in enumerate(_MONTHS):
        vals = [r for (y, mi, r) in rets if mi == m and y in window]
        if vals:
            pos = sum(1 for v in vals if v > 0)
            neg = sum(1 for v in vals if v < 0)
            wr = round(pos / len(vals) * 100.0, 1)
            mu = round(sum(vals) / len(vals), 2)
            med = round(float(_st.median(vals)), 2)
            sd = round(float(_st.pstdev(vals)), 2) if len(vals) > 1 else 0.0
            v_min = round(min(vals), 2)
            v_max = round(max(vals), 2)
        else:
            wr, mu, med, sd, v_min, v_max = None, None, None, None, None, None
            pos, neg = 0, 0

        monthly_stats[m] = {
            "name": _MONTH_NAMES[idx],
            "full_name": _MONTH_FULL[idx],
            "mean": mu,
            "median": med,
            "win_rate": wr,
            "pos_years": pos,
            "neg_years": neg,
            "total_years": len(vals),
            "min": v_min,
            "max": v_max,
            "std_dev": sd
        }
        monthly_mean[m] = mu

    scored = [(m, v) for m, v in monthly_mean.items() if v is not None]
    best = max(scored, key=lambda t: t[1]) if scored else (None, None)
    worst = min(scored, key=lambda t: t[1]) if scored else (None, None)

    best_m = best[0]
    worst_m = worst[0]
    best_month = {
        "month": best_m,
        "name": _MONTH_FULL[int(best_m) - 1] if best_m else None,
        "mean": best[1],
        "win_rate": monthly_stats[best_m]["win_rate"] if best_m else None
    }
    worst_month = {
        "month": worst_m,
        "name": _MONTH_FULL[int(worst_m) - 1] if worst_m else None,
        "mean": worst[1],
        "win_rate": monthly_stats[worst_m]["win_rate"] if worst_m else None
    }

    # Current observation & MTD context
    current = {"ymd": None, "month": None, "name": None, "ret_mtd": None, "hist_mean": None, "hist_win_rate": None, "zscore": None}
    if rets:
        cy, cm, cr = rets[-1]
        c_idx = int(cm) - 1
        hist = [r for (y, mi, r) in rets if mi == cm and y in window and y != cy]
        current["ymd"] = f"{cy:04d}-{cm}"
        current["month"] = cm
        current["name"] = _MONTH_FULL[c_idx]
        current["ret_mtd"] = round(cr, 2)
        current["hist_mean"] = monthly_stats[cm]["mean"]
        current["hist_win_rate"] = monthly_stats[cm]["win_rate"]
        if len(hist) >= 2:
            mu = sum(hist) / len(hist)
            sd = _st.pstdev(hist)
            current["zscore"] = round((cr - mu) / sd, 2) if sd > 1e-9 else None

    # Overall win rate across all months in window
    window_rets = [r for (y, _, r) in rets if y in window]
    overall_wr = round(100.0 * sum(1 for r in window_rets if r > 0) / len(window_rets), 1) if window_rets else None
    total_cells = len(window_years) * len(_MONTHS)
    missing_cells = total_cells - sum(len(heatmap.get(y, {})) for y in window_years)

    return {
        "ok": bool(rets),
        "years": years,
        "months": [f"{m}" for m in _MONTHS],
        "month_names": _MONTH_NAMES,
        "window_years": window_years,
        "heatmap": {str(y): heatmap.get(y, {}) for y in window_years},
        "year_totals": year_totals,
        "monthly_mean": monthly_mean,
        "monthly_stats": monthly_stats,
        "best_month": best_month,
        "worst_month": worst_month,
        "current": current,
        "win_rate": overall_wr,
        "meta": {
            "last_sync_ymd": current.get("ymd"),
            "missing_cells": missing_cells,
            "total_cells": total_cells,
        },
    }
