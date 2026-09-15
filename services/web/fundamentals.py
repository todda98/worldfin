"""Fundamentals & company profile — Section A4.

Equity symbols combine a local corporate description (company_profiles.json)
with live Yahoo v7 quote metrics under a 1-hour success cache (5-minute negative
cache so an unreachable endpoint is not hammered). Non-equity classes get the
price-derived stats only -- never invented ratios. Every path degrades to
offline data instead of raising: this module must not be able to produce a 500.
"""
import json
import os
import time

from services._util import PullerError, guess_category, sanitize_sym, retry_get

_PROFILES_PATH = os.path.join(os.path.dirname(__file__), "company_profiles.json")
_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote"
_QUOTE_TTL = 3600   # successful metrics cached 1h (A4)
_NEG_TTL = 300      # failures negatively cached, shorter
_PRICE_LOOKBACK = 300
_TRAIL_52W = 252    # ~1 year of sessions for locally-derived high/low

_profiles_memo = None
_cache = {}         # sym -> (expires_ts, payload)


def _load_profiles():
    global _profiles_memo
    if _profiles_memo is None:
        try:
            with open(_PROFILES_PATH, "r", encoding="utf-8") as fh:
                _profiles_memo = json.load(fh)
        except Exception:
            _profiles_memo = {}
    return _profiles_memo


def profile_for(sym):
    """Local corporate description for sym (equity only). None when absent."""
    entry = _load_profiles().get(str(sym).upper())
    if not isinstance(entry, dict) or not entry.get("description"):
        return None
    return {k: entry[k] for k in ("name", "sector", "description") if entry.get(k)}


def price_stats(closes):
    """Pure price-derived stats over an ascending list of closes. JSON-safe.

    No ratios, no invented fundamentals -- arithmetic on local lake data only.
    """
    vals = []
    for v in closes or []:
        try:
            f = float(v)
        except Exception:
            continue
        if f > 0:
            vals.append(f)
    last = vals[-1] if vals else None
    prev = vals[-2] if len(vals) >= 2 else None
    change_1d = round((last / prev - 1.0) * 100.0, 4) if (last and prev) else None
    tail = vals[-_TRAIL_52W:]
    return {
        "last_close": last,
        "change_1d_pct": change_1d,
        "high_52w": max(tail) if tail else None,
        "low_52w": min(tail) if tail else None,
    }


def _num(x):
    try:
        f = float(x)
    except Exception:
        return None
    return f


def _http_json(params):
    """Single network seam for the v7 quote call (tests monkeypatch this)."""
    resp = retry_get(_QUOTE_URL, params=params, timeout=8, retries=2)
    return resp.json()


def fetch_yahoo_metrics(sym, now=None):
    """Live v7 quote metrics for an equity symbol with TTL caching.

    Returns {"available": bool, ...metrics} -- never raises. Successes cached
    _QUOTE_TTL seconds; failures _NEG_TTL seconds with the classified reason.
    """
    key = str(sym).upper()
    now = time.time() if now is None else now
    hit = _cache.get(key)
    if hit and hit[0] > now:
        return dict(hit[1])
    payload = {"available": False, "reason": None}
    try:
        data = _http_json({"symbols": key})
        result = (data.get("quoteResponse") or {}).get("result") or []
        q0 = result[0] if result and isinstance(result[0], dict) else {}
        payload = {
            "available": bool(q0),
            "market_cap": _num(q0.get("marketCap")),
            "pe_ratio": _num(q0.get("peRatio")),
            "eps": _num(q0.get("eps")),
            "price_to_book": _num(q0.get("priceToBook")),
            "high_52w_yahoo": _num(q0.get("fiftyTwoWeekHigh")),
            "low_52w_yahoo": _num(q0.get("fiftyTwoWeekLow")),
            "reason": None,
        }
    except PullerError as e:
        payload["reason"] = e.reason
    except Exception as e:  # noqa: BLE001 - parse/network shape drift
        payload["reason"] = type(e).__name__
    ttl = _QUOTE_TTL if payload.get("available") else _NEG_TTL
    _cache[key] = (now + ttl, payload)
    return dict(payload)


def fundamentals(sym):
    """Full fundamentals envelope for sym. Never raises."""
    sym = sanitize_sym(sym) or str(sym)
    cat = guess_category(sym)
    stats = {"last_close": None, "change_1d_pct": None, "high_52w": None, "low_52w": None}
    try:
        from services.lake_db import read_prices
        df = read_prices(sym, limit=_PRICE_LOOKBACK)
        if hasattr(df, "columns") and "close" in getattr(df, "columns", []):
            stats = price_stats(list(df["close"]))
    except Exception:
        pass
    out = {"sym": sym, "category": cat, "quote": stats}
    if cat == "equity":
        prof = profile_for(sym)
        out["profile"] = dict(prof) if prof else {"available": False,
                                                   "note": "no local description for this ticker"}
        try:
            out["metrics"] = fetch_yahoo_metrics(sym)
        except Exception as e:  # noqa: BLE001 - belt and braces
            out["metrics"] = {"available": False, "reason": type(e).__name__}
    else:
        out["profile"] = {"available": False,
                           "note": f"non-equity ({cat}): no corporate fundamentals by design"}
    return out
