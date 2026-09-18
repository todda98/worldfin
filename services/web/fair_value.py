"""Fair-value composite from local data only (no external APIs).

Two internally-computed methods over the locally-pulled universe:
  * multiples       - implied value re-priced at the peer-median P/E multiple.
  * growth_adjusted - EPS(TTM) x peer-median P/E, adjusted by normalized 5y
                      EPS CAGR (clipped to +/-30%).
The composite is the mean of available methods; delta% vs last close yields a
verdict on a +/-15% band. Equity-only at presentation level. Never raises."""
import json
import os


def _fund_dir():
    d = os.environ.get("WORLDFIN_FUND")
    if not d:
        try:
            from services.lake_db import LAKE as _LD
            d = os.path.join(_LD, "fund")
        except Exception:
            d = os.path.join(os.getcwd(), "lake", "fund")
    return d


def _last_close(sym):
    try:
        from services.lake_db import read_prices
        df = read_prices(sym, limit=5)
        vals = [float(x) for x in list(df["close"])]
        vals = [v for v in vals if v == v and v > 0]
        return vals[-1] if vals else None
    except Exception:
        return None


def _universe():
    """[(sym, pe, eps_ttm, price)] over local payloads with computable P/E."""
    out = []
    try:
        files = [f for f in os.listdir(_fund_dir()) if f.endswith(".json") and not f.startswith("_")]
    except Exception:
        return out
    for fn in sorted(files):
        sym = fn[:-5].upper()
        try:
            with open(os.path.join(_fund_dir(), fn), encoding="utf-8") as fh:
                p = json.load(fh)
            eps = (p.get("ttm") or {}).get("eps_diluted")
            price = _last_close(sym)
            if eps and eps > 0 and price:
                out.append((sym, price / eps, float(eps), float(price)))
        except Exception:
            continue
    return out


def _cagr(hist):
    try:
        pts = [h["val"] for h in hist if isinstance(h.get("val"), (int, float)) and h.get("val") > 0]
        if len(pts) < 3:
            return None
        a, b = pts[0], pts[-1]
        yrs = max(len(pts) - 1, 1)
        return ((b / a) ** (1.0 / yrs) - 1) * 100
    except Exception:
        return None


def fair_value(sym):
    """Fair-value composite for sym from local data. Never raises."""
    try:
        with open(os.path.join(_fund_dir(), str(sym).upper() + ".json"), encoding="utf-8") as fh:
            p = json.load(fh)
    except Exception:
        return {"available": False, "reason": "no_local_fundamentals"}
    eps = (p.get("ttm") or {}).get("eps_diluted")
    price = _last_close(sym)
    if not eps or eps <= 0 or not price:
        return {"available": False, "reason": "insufficient_inputs"}
    uni = [u for u in _universe() if u[0] != str(sym).upper()]
    pes = sorted(u[1] for u in uni)
    if len(pes) < 5:
        return {"available": False, "reason": "peer_universe_too_small"}
    med_pe = pes[len(pes) // 2]
    pe_now = price / eps
    rank = sum(1 for x in pes if x <= pe_now) / len(pes) * 100

    methods = []
    if med_pe > 0:
        implied_a = round(med_pe * eps, 2)
        methods.append({"method": "multiples",
                        "label": "Peer-median P/E re-pricing",
                        "value": implied_a,
                        "delta_pct": round((implied_a / price - 1) * 100, 1),
                        "inputs": {"pe_now": round(pe_now, 2), "median_pe": round(med_pe, 2),
                                   "percentile_rank": round(rank, 1)}})
    g = _cagr((p.get("history") or {}).get("eps_diluted_annual") or [])
    if g is not None:
        adj = max(min(g / 100.0, 0.30), -0.30)
        implied_b = round(med_pe * eps * (1 + adj), 2)
        methods.append({"method": "growth_adjusted",
                        "label": "EPS x median P/E, growth-adjusted",
                        "value": implied_b,
                        "delta_pct": round((implied_b / price - 1) * 100, 1),
                        "inputs": {"eps_cagr_5y_pct": round(g, 1)}})
    if not methods:
        return {"available": False, "reason": "no_computable_method"}
    fv = round(sum(m["value"] for m in methods) / len(methods), 2)
    delta = round((fv / price - 1) * 100, 1)
    verdict = ("SOTTOVALUTATO" if delta > 15 else "SOVRAVALUTATO" if delta < -15 else "IN LINEA")
    return {"available": True, "price": price, "fair_value": fv,
            "delta_pct": delta, "verdict": verdict, "methods": methods}
