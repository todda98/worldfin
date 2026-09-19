"""Overbought/oversold composite from local OHLCV history (spec section 3B).

RSI-14, stochastic %K/%D(14,3), Williams %R(14) and CCI(20) computed in-memory
on the last ~260 closes; a majority vote yields the verdict. Price-based, so it
is valid for every instrument class with history. Never raises."""


def _closes(sym, limit=260):
    try:
        from services.lake_db import read_prices
        df = read_prices(sym, limit=limit)
        vals = []
        for x in list(df["close"]):
            try:
                v = float(x)
            except Exception:
                continue
            if v == v and v > 0:
                vals.append(v)
        return vals
    except Exception:
        return []


def _rsi(c, n=14):
    if len(c) < n + 1:
        return None
    gains = losses = 0.0
    for i in range(len(c) - n, len(c)):
        d = c[i] - c[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    if losses == 0:
        return 100.0
    rs = (gains / n) / (losses / n)
    return round(100 - 100 / (1 + rs), 1)


def _stoch(c, k=14, d=3):
    if len(c) < k:
        return None, None
    kk = []
    for i in range(len(c) - k + 1, len(c)):
        win = c[i - k + 1:i + 1]
        lo, hi = min(win), max(win)
        kk.append(50.0 if hi == lo else (c[i] - lo) / (hi - lo) * 100)
    return round(kk[-1], 1), round(sum(kk[-d:]) / len(kk[-d:]), 1)


def _williams(c, n=14):
    if len(c) < n:
        return None
    win = c[-n:]
    lo, hi = min(win), max(win)
    return -100.0 if hi == lo else round((c[-1] - hi) / (hi - lo) * -100, 1)


def _cci(c, n=20):
    if len(c) < n:
        return None
    win = c[-n:]
    ma = sum(win) / n
    md = sum(abs(x - ma) for x in win) / n
    return None if md == 0 else round((c[-1] - ma) / (0.015 * md), 1)


THRESHOLDS = {
    "rsi14": {"overbought": 70, "oversold": 30},
    "stoch_k": {"overbought": 80, "oversold": 20},
    "stoch_d": {"overbought": 80, "oversold": 20},
    "cci20": {"overbought": 150, "oversold": -150},
    "williams_r": {"overbought": -80, "oversold": -20},
}

_RANGES = {"3M": 63, "6M": 126, "1Y": 252}


def obos(sym, range_key=None):
    """Composite OBOS verdict for sym from local history. Never raises."""
    c = _closes(sym, limit=_RANGES.get(range_key or "6M", 260))
    if len(c) < 35:
        return {"available": False, "reason": "insufficient_history", "verdict": None}
    k1, d1 = _stoch(c)
    vals = {"rsi14": _rsi(c), "stoch_k": k1, "stoch_d": d1,
            "williams_r": _williams(c), "cci20": _cci(c)}
    votes = total = 0
    for name, v in vals.items():
        if not isinstance(v, (int, float)):
            continue
        total += 1
        if name == "williams_r":
            if v <= THRESHOLDS["williams_r"]["overbought"]:
                votes += 1
            elif v >= THRESHOLDS["williams_r"]["oversold"]:
                votes -= 1
        else:
            ob = THRESHOLDS[name]["overbought"]
            os_ = THRESHOLDS[name]["oversold"]
            if v >= ob:
                votes += 1
            elif v <= os_:
                votes -= 1
    verdict = ("OVERBOUGHT" if votes > 0 else "OVERSOLD" if votes < 0 else "NEUTRALE") if total else None
    return {"available": True, "values": vals, "verdict": verdict}
