"""Dividend yield via Nasdaq (free, keyless) with TTL cache. Never raises.

Sources:
  GET https://api.nasdaq.com/api/quote/{sym}/dividends?assetclass=stocks
Returns annual dividend yield %, annual dividend/share, payout ratio and the
last 12 cash distributions when Nasdaq provides them. Degrades to
{available:false, reason} on failure (network, quote not found, N/A).
"""
import datetime as dt
import json
import os
import time

import httpx

_UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
_URL = "https://api.nasdaq.com/api/quote/{sym}/dividends?assetclass=stocks"


def _cache_dir():
    return os.environ.get("WORLDFIN_DIVIDEND", os.path.join(os.getcwd(), "lake", "dividend"))


def _cache_get(sym):
    try:
        p = os.path.join(_cache_dir(), sym + ".json")
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if time.time() - float(d.get("ts", 0)) < 7 * 86400:
            return d
    except Exception:
        pass
    return None


def _cache_set(sym, payload):
    try:
        os.makedirs(_cache_dir(), exist_ok=True)
        tmp = os.path.join(_cache_dir(), sym + ".json.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        os.replace(tmp, os.path.join(_cache_dir(), sym + ".json"))
    except Exception:
        pass


def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).replace("%", "").replace("$", "").replace(",", "").strip()
        return float(s) if s and s.lower() != "n/a" else None
    except Exception:
        return None


def _rows_of(data):
    dv = data.get("dividends") or {}
    if isinstance(dv, list):
        return dv
    if isinstance(dv, dict):
        return dv.get("rows") or []
    return []


def dividend(sym):
    """Dividend data for sym. Never raises."""
    from services._util import sanitize_sym
    sym = sanitize_sym(sym).upper()
    if not sym:
        return {"available": False, "reason": "invalid_symbol", "sym": ""}
    cached = _cache_get(sym)
    if cached and cached.get("ok"):
        return cached
    try:
        r = httpx.get(_URL.format(sym=sym), headers=_UA, timeout=12)
        d = r.json()
        data = d.get("data") or {}
    except Exception as e2:
        out = {"available": False, "reason": "nasdaq_unreachable", "sym": sym,
               "note": type(e2).__name__}
        _cache_set(sym, dict(out, ok=False, ts=time.time()))
        return out

    yield_pct = _num(data.get("yield"))
    ann_div = _num(data.get("annualizedDividend"))
    payout = _num(data.get("payoutRatio"))
    divs = _rows_of(data)[:4]

    distributions = []
    for r in divs or []:
        d_obj = None
        try:
            d_obj = dt.datetime.strptime(str(r.get("exOrEffDate") or r.get("exDivDate") or r.get("paymentDate") or ""), "%m/%d/%Y").date().isoformat()
        except Exception:
            d_obj = None
        amount = _num(r.get("amount"))
        distributions.append({"date": d_obj, "amount_per_share": amount})

    if yield_pct is None and ann_div is None:
        out = {"available": False, "reason": "no_dividend_data", "sym": sym,
               "yield_pct": None, "annual_div_per_share": None}
        _cache_set(sym, dict(out, ok=False, ts=time.time()))
        return out

    out = {"available": True, "sym": sym, "yield_pct": yield_pct,
           "annual_div_per_share": ann_div, "payout_ratio": payout,
           "distributions": distributions,
           "pulled_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    _cache_set(sym, dict(out, ok=True, ts=time.time()))
    return out