"""Earnings calendar via Yahoo quoteSummary (free, spec 6.1). Never raises."""
from __future__ import annotations

import time

from services._util import PullerError, retry_get, sanitize_sym

_URL = "https://query1.finance.yahoo.com/v10/finance/quoteSummary/{sym}"
_TTL_OK, _TTL_NEG = 21600, 300
_CACHE: dict[str, tuple[float, dict]] = {}


def _earnings_for(sym):
    key = sym.upper()
    now = time.time()
    hit = _CACHE.get(key)
    if hit and hit[0] > now:
        return dict(hit[1])
    payload = {"available": False, "date": None, "eps_estimate": None}
    try:
        data = retry_get(_URL.format(sym=key), params={"modules": "calendarEvents"},
                         timeout=8, retries=2).json()
        res = (data.get("quoteSummary") or {}).get("result") or []
        r0 = res[0] if res and isinstance(res[0], dict) else {}
        evs = ((r0.get("calendarEvents") or {}).get("earnings") or [])
        raw = None
        for cand in ("raw",):
            if isinstance(evs, list) and evs:
                raw = (evs[0].get(cand) or evs[0])
            elif isinstance(evs, dict):
                raw = evs.get(cand) or evs
        date = str(raw.get("earningsDate") or "")[:10] if isinstance(raw, dict) else None
        eps_est = raw.get("epsAverage") if isinstance(raw, dict) else None
        try:
            eps_est = float(eps_est)
        except (TypeError, ValueError):
            eps_est = None
        payload = {"available": bool(date), "date": date or None, "eps_estimate": eps_est}
    except PullerError as e:
        payload["reason"] = e.reason
    except Exception as e:  # noqa: BLE001 - shape drift / network
        payload["reason"] = type(e).__name__
    _CACHE[key] = (now + (_TTL_OK if payload.get("available") else _TTL_NEG), dict(payload))
    return dict(payload)


def earnings(symbols, date_from=None, date_to=None, limit=50):
    """Upcoming earnings dates for requested symbols. Never raises."""
    items = []
    try:
        syms = [sanitize_sym(s) or s.strip().upper() for s in str(symbols).split(",") if s.strip()][:limit]
        for sym in syms:
            info = _earnings_for(sym)
            d = info.get("date")
            if not d:
                continue
            if date_from and d < date_from:
                continue
            if date_to and d > date_to:
                continue
            items.append({"symbol": sym, "date": d, "eps_estimate": info.get("eps_estimate"),
                          "source": "yahoo"})
        items.sort(key=lambda r: (r["date"], r["symbol"]))
    except Exception as e:  # noqa: BLE001 - envelope must survive any drift
        return {"ok": False, "items": [], "error": type(e).__name__}
    if not items:
        return {"ok": True, "kind": "earnings", "items": [], "status": "empty",
                "note": "no upcoming earnings dates resolved (yahoo best-effort)",
                "stale": True, "computed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    return {"ok": True, "kind": "earnings", "items": items,
            "stale": not bool(items), "computed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
