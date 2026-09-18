"""Pattern analytics — pure computation over normalized return shapes.

``compute_pattern(closes, dates=None, ...)`` is a deterministic function of its
inputs only (no network, no filesystem), so it can be unit-tested hermetically.
The web endpoint feeds it the ascending daily closes from ``lake_db.read_prices``
and wraps failures with symbol + reason. No ML: normalized (z-scored) window
shapes are compared by cosine similarity; forward outcomes
are measured a fixed horizon
beyond each match's end. Output follows the spec contract — robustness,
bull/bear scenarios, probability of positive outcome, expected range.
"""
import math

_EPS = 1e-9


def _zscore(vec):
    n = len(vec)
    mean = sum(vec) / n
    std = math.sqrt(sum((v - mean) ** 2 for v in vec) / n)
    if std < _EPS:
        return None
    return [(v - mean) / std for v in vec]


def _cosine(a, b):
    num = sum(x * y for x, y in zip(a, b))
    da = math.sqrt(sum(x * x for x in a))
    db = math.sqrt(sum(y * y for y in b))
    if da < _EPS or db < _EPS:
        return None
    return num / (da * db)


def _pct(sorted_vals, p):
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return round(float(sorted_vals[0]), 2)
    idx = (len(sorted_vals) - 1) * p / 100.0
    lo = int(math.floor(idx))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = idx - lo
    return round(float(sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac), 2)


def _mean(vals):
    return round(sum(vals) / len(vals), 2) if vals else None


def compute_pattern(closes,dates=None, k=21, horizon=21, threshold=0.80, top_n=32):
    """Similar-window scan over ascending daily closes.

    closes: iterable of floats (ascending; positional shape comparison).
    dates:  optional parallel iterable of date strings for match labelling.
    Returns the spec-contract dict and never raises on malformed rows.
    """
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
    base = {"ok": False, "robustness": 0, "probability": None,
            "expected_range": None, "scenario_bull": None, "scenario_bear": None,
            "top_matches": [], "params": params}
    if n < k + horizon:
        base["reason"] = "insufficient_history"
        return base

    cur_vec = _zscore(vals[n - k:])
    if not cur_vec:
        base["reason"] = "degenerate_current_window"
        return base

    matches = []
    upper = min(n - 1 - horizon, n - k - 1)   # full forward room AND no overlap with current window
    for t in range(k - 1, upper + 1):
        cand_vec = _zscore(vals[t - k + 1:t + 1])
        if not cand_vec:
            continue
        sim = _cosine(cur_vec, cand_vec)
        if sim is None or sim < threshold:
            continue
        fwd = (vals[t + horizon] / vals[t] - 1.0) * 100.0
        matches.append((sim, t, fwd))
    matches.sort(key=lambda m: -m[0])
    matches = matches[:top_n]

    if not matches:
        base["ok"] = True
        base["reason"] = "no_matches_above_threshold"
        return base

    outcomes = sorted(m[2] for m in matches)
    quart = max(1, len(outcomes) // 4)
    return {
        "ok": True,
        "sym": None,   # endpoint overwrites with the sanitized symbol
        "robustness": len(matches),
        "probability": round(sum(1 for o in outcomes if o > 0) / len(outcomes), 3),
        "expected_range": [_pct(outcomes, 10), _pct(outcomes, 90)],
        "scenario_bull": _mean(sorted(outcomes)[-quart:]),
        "scenario_bear": _mean(outcomes[:quart]),
        "top_matches": [
            {"date_end": labs[t], "similarity": round(sim, 3),
             "forward_ret_pct": round(fwd, 2)}
            for sim, t, fwd in matches[:10]
        ],
        "params": params,
    }
