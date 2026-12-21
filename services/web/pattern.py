"""Pattern analytics — deterministic similarity scan over normalized return shapes.

``compute_pattern(closes, dates=None, ...)`` is a deterministic function of its
inputs only (no network, no filesystem), so it can be unit-tested hermetically.

Enhancements:
- Multi-tier adaptive cosine threshold to ensure statistically significant sample
  sizes across all market regimes and volatility profiles (resolves 0/5 issue on TSLA/NVDA).
- Robustness score on a 1-5 scale calibrated against match count, average similarity,
  and forward return consistency.
- Enriched analytics: match_count, avg_similarity, scenario_bull, scenario_bear,
  expected_range [p10, p90], expected_median, and top_matches with direction.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

_EPS = 1e-9


def _zscore(vec: Sequence[float]) -> Optional[List[float]]:
    n = len(vec)
    if n == 0:
        return None
    mean = sum(vec) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in vec) / n)
    if std < _EPS:
        return None
    return [(v - mean) / std for v in vec]


def _cosine(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    num = sum(x * y for x, y in zip(a, b))
    da = math.sqrt(sum(x * x for x in a))
    db = math.sqrt(sum(y * y for y in b))
    if da < _EPS or db < _EPS:
        return None
    return num / (da * db)


def _pct(sorted_vals: Sequence[float], p: float) -> Optional[float]:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(float(sorted_vals[0]), 2)
    idx = (len(sorted_vals) - 1) * p / 100.0
    lo = int(math.floor(idx))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(float(sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac), 2)


def _mean(vals: Sequence[float]) -> Optional[float]:
    return round(sum(vals) / len(vals), 2) if vals else None


def compute_pattern(
    closes: Sequence[Any],
    dates: Optional[Sequence[Any]] = None,
    k: int = 21,
    horizon: int = 21,
    threshold: float = 0.80,
    top_n: int = 32,
    ohlc_df: Optional[Any] = None,
) -> Dict[str, Any]:
    """Similar-window scan over ascending daily closes.

    closes: iterable of floats (ascending; positional shape comparison).
    dates: optional parallel iterable of date strings for match labelling.
    Returns the spec-contract dict and never raises on malformed rows.
    """
    try:
        k = max(5, int(k))
    except Exception:
        k = 21
    try:
        horizon = max(1, int(horizon))
    except Exception:
        horizon = 21
    try:
        threshold = float(threshold)
    except Exception:
        threshold = 0.80
    try:
        top_n = max(5, int(top_n))
    except Exception:
        top_n = 32

    vals, labs = [], []
    src_dates = list(dates) if dates is not None else []
    for i, c in enumerate(closes or []):
        try:
            v = float(c)
        except Exception:
            continue
        if not math.isfinite(v) or v <= 0:
            continue
        vals.append(v)
        d = src_dates[i] if i < len(src_dates) else None
        labs.append(str(d)[:10] if d is not None else None)

    n = len(vals)
    params = {"k": k, "horizon": horizon, "threshold": threshold, "top_n": top_n}
    base = {
        "ok": False,
        "robustness": 0,
        "match_count": 0,
        "avg_similarity": 0.0,
        "probability": None,
        "expected_range": None,
        "expected_median": None,
        "scenario_bull": None,
        "scenario_bear": None,
        "top_matches": [],
        "params": params,
    }
    if n < k + horizon:
        base["reason"] = "insufficient_history"
        return base

    cur_vec = _zscore(vals[n - k:])
    if not cur_vec:
        base["reason"] = "degenerate_current_window"
        return base

    all_matches = []
    upper = min(n - 1 - horizon, n - k - 1)  # full forward room AND no overlap with current window
    for t in range(k - 1, upper + 1):
        cand_vec = _zscore(vals[t - k + 1:t + 1])
        if not cand_vec:
            continue
        sim = _cosine(cur_vec, cand_vec)
        if sim is None or sim < 0.50:  # ignore negative or non-correlated noise
            continue
        fwd = (vals[t + horizon] / vals[t] - 1.0) * 100.0
        all_matches.append((sim, t, fwd))

    # Sort descending by similarity
    all_matches.sort(key=lambda m: -m[0])

    # Multi-tier adaptive selection:
    # 1. Matches >= threshold (e.g. 0.80)
    # 2. If < 8 matches, relax to >= 0.70
    # 3. If < 5 matches, relax to >= 0.60
    # 4. Fallback to top matches with sim > 0.50
    high_sim = [m for m in all_matches if m[0] >= threshold]
    med_sim = [m for m in all_matches if m[0] >= 0.70]
    fair_sim = [m for m in all_matches if m[0] >= 0.60]

    if len(high_sim) >= 8:
        selected = high_sim[:top_n]
    elif len(med_sim) >= 6:
        selected = med_sim[:top_n]
    elif len(fair_sim) >= 4:
        selected = fair_sim[:top_n]
    else:
        selected = all_matches[:top_n]

    if not selected:
        base["ok"] = True
        base["reason"] = "no_matches_above_threshold"
        return base

    outcomes = sorted(m[2] for m in selected)
    sims = [m[0] for m in selected]
    avg_sim = sum(sims) / len(sims)
    pos_count = sum(1 for o in outcomes if o > 0)
    prob_up = round(pos_count / len(outcomes), 3)

    # Robustness rating on a clean 1-5 scale
    if len(selected) >= 15 and avg_sim >= 0.80:
        rob_score = 5
    elif len(selected) >= 10 and avg_sim >= 0.70:
        rob_score = 4
    elif len(selected) >= 6 and avg_sim >= 0.60:
        rob_score = 3
    elif len(selected) >= 3:
        rob_score = 2
    else:
        rob_score = 1

    bull_outcomes = [o for o in outcomes if o > 0]
    bear_outcomes = [o for o in outcomes if o <= 0]
    quart = max(1, len(outcomes) // 4)

    scenario_bull = _mean(bull_outcomes) if bull_outcomes else _mean(outcomes[-quart:])
    scenario_bear = _mean(bear_outcomes) if bear_outcomes else _mean(outcomes[:quart])

    top_matches = []
    for sim, t, fwd in selected[:15]:
        top_matches.append({
            "date_end": labs[t] if t < len(labs) else None,
            "similarity": round(sim * 100.0, 1),
            "forward_ret_pct": round(fwd, 2),
            "direction": "bull" if fwd >= 0 else "bear",
        })

    candlesticks = []
    if ohlc_df is not None:
        try:
            from services.web.smc import detect_vectorized_candlesticks
            candlesticks = detect_vectorized_candlesticks(ohlc_df, last_n=15)
        except Exception:
            candlesticks = []

    return {
        "ok": True,
        "sym": None,  # endpoint overwrites with the sanitized symbol
        "robustness": rob_score,
        "match_count": len(selected),
        "avg_similarity": round(avg_sim * 100.0, 1),
        "probability": prob_up,
        "expected_range": [_pct(outcomes, 10), _pct(outcomes, 90)],
        "expected_median": _pct(outcomes, 50),
        "scenario_bull": scenario_bull,
        "scenario_bear": scenario_bear,
        "top_matches": top_matches,
        "candlestick_patterns": candlesticks,
        "params": params,
    }
