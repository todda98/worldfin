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


_YQ_UA = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")}
_yq_state = {"session": None, "crumb": None}


def _yahoo_session():
    """Lazily establish a Yahoo session (cookie + crumb). Never raises."""
    import requests as _rq
    if _yq_state["session"] is not None and _yq_state["crumb"]:
        return _yq_state["session"], _yq_state["crumb"]
    try:
        s = _rq.Session()
        s.headers.update(_YQ_UA)
        try:
            s.get("https://fc.yahoo.com", timeout=8)          # sets the A3 cookie (404 expected)
        except Exception:
            pass
        crumb = s.get("https://query2.finance.yahoo.com/v1/test/getcrumb", timeout=8).text.strip()
        _yq_state["session"], _yq_state["crumb"] = s, (crumb or None)
    except Exception:
        _yq_state["session"], _yq_state["crumb"] = None, None
    return _yq_state["session"], _yq_state["crumb"]


def _http_json(params):
    """Single network seam for the v7 quote call (tests monkeypatch this).

    Yahoo gates /v7/finance/quote behind a cookie+crumb handshake; establish it lazily and
    refresh once on an empty/401 response so transient crumb expiry self-heals."""
    params = dict(params or {})
    last_err = None
    for _ in range(2):
        sess, crumb = _yahoo_session()
        if crumb:
            params["crumb"] = crumb
        try:
            resp = (sess.get(_QUOTE_URL, params=params, timeout=8)
                    if sess is not None else retry_get(_QUOTE_URL, params=params, timeout=8, retries=1))
        except Exception as e:  # noqa: BLE001 - network shape drift
            last_err = e
            _yq_state["session"], _yq_state["crumb"] = None, None   # force re-handshake next attempt
            continue
        if resp.status_code == 401 or not getattr(resp, "content", b""):
            _yq_state["session"], _yq_state["crumb"] = None, None
            last_err = PullerError("yahoo_unauthorized")
            continue
        return resp.json()
    if last_err is not None:
        raise last_err
    return retry_get(_QUOTE_URL, params=params, timeout=8, retries=1).json()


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
            "pe_ratio": _num(q0.get("trailingPE") if q0.get("trailingPE") is not None else q0.get("peRatio")),
            "eps": _num(q0.get("epsTrailingTwelveMonths") if q0.get("epsTrailingTwelveMonths") is not None else q0.get("eps")),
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


def read_fund(sym):
    """Local SEC-EDGAR payload for sym (dict) or None. Never raises."""
    try:
        import json as _json
        import os as _os
        d = _os.environ.get("WORLDFIN_FUND")
        if not d:
            try:
                from services.lake_db import LAKE as _LD
                d = _os.path.join(_LD, "fund")
            except Exception:
                d = _os.path.join(_os.getcwd(), "lake", "fund")
        with open(_os.path.join(d, sanitize_sym(sym) + ".json"), encoding="utf-8") as fh:
            return _json.load(fh)
    except Exception:
        return None


def _local_metrics(sym, stats=None):
    """Metrics envelope from the local EDGAR payload (keyless source)."""
    f = read_fund(sym)
    if not isinstance(f, dict) or not f.get("ttm"):
        return {"available": False, "reason": "no_edgar_payload"}
    price = None
    try:
        price = float((stats or {}).get("last_close"))
    except Exception:
        pass
    ttm = f.get("ttm") or {}
    shares = (f.get("instant") or {}).get("shares_outstanding")
    eps, rev = ttm.get("eps_diluted"), ttm.get("revenue")
    mc = price * shares if (price and shares and shares > 0) else None
    pe = round(price / eps, 2) if (price and eps and eps > 0) else None
    return {"available": True, "source": "sec_edgar", "pulled_at": f.get("pulled_at"),
            "name": f.get("name"), "cik": f.get("cik"),
            "price": price, "eps": eps, "market_cap": mc, "pe_ratio": pe,
            "ttm": ttm, "ratios": f.get("ratios") or {},
            "instant": f.get("instant") or {}, "history": f.get("history") or {}}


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
        out["metrics"] = _local_metrics(sym, stats)
    else:
        out["profile"] = {"available": False,
                           "note": f"non-equity ({cat}): no corporate fundamentals by design"}
    return out
