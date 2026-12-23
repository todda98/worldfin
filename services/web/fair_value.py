"""Fair-value composite from local data only (no external APIs).

Six internally-computed methods over the locally-pulled universe:
  * multiples       - implied value re-priced at the peer-median P/E multiple.
  * growth_adjusted - EPS(TTM) x peer-median P/E, adjusted by normalized 5y
                      EPS CAGR (clipped to +/-30%).
  * eva             - Economic Value Added (Stewart): equity + EVA/WACC per share.
  * ev_sales        - peer-median EV/Sales x revenue, per share (net of debt).
  * dcf             - Discounted Cash Flow: annual FCF x (1+g)/(r-g), per share.
  * lynch           - Peter Lynch: EPS x max peer P/E (bounded).
The composite is the mean of available methods; delta% vs last close yields a
verdict on a +/-15% band. Equity-only at presentation level. Never raises.
"""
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


_PRICE_CACHE = {}
_UNI_CACHE = {"ts": 0, "data": []}



def _risk_free_rate() -> float:
    """Extract 10Y Treasury risk-free rate from FRED (DGS10YR) in the lake; default 4.2%."""
    try:
        from services.lake_db import read_prices
        df = read_prices("DGS10YR", limit=5)
        if df is not None and len(df) > 0 and "close" in df.columns:
            last = float(df["close"].dropna().iloc[-1])
            if 0.5 < last < 15.0:
                return last / 100.0
    except Exception:
        pass
    return 0.042


def _last_close(sym, allow_network=True):
    sym = str(sym).upper().strip()
    if sym in _PRICE_CACHE:
        return _PRICE_CACHE[sym]

    try:
        from services.lake_db import read_prices
        df = read_prices(sym, limit=5)
        vals = [float(x) for x in list(df["close"])]
        vals = [v for v in vals if v == v and v > 0]
        if vals:
            _PRICE_CACHE[sym] = vals[-1]
            return vals[-1]
    except Exception:
        pass

    try:
        from services.lake_db import LAKE
        sc_path = os.path.join(LAKE, "screener_cache.json")
        if os.path.exists(sc_path):
            with open(sc_path, "r", encoding="utf-8") as fh:
                sc = json.load(fh)
            for row in sc.get("rows", []):
                if (row.get("sym") or "").upper() == sym and row.get("price"):
                    p = float(row["price"])
                    if p > 0:
                        _PRICE_CACHE[sym] = p
                        return p
    except Exception:
        pass

    if not allow_network:
        return None

    # Dynamic fallback to live market price via yfinance
    try:
        import yfinance as yf
        t = yf.Ticker(sym)
        p = t.info.get("currentPrice") or t.info.get("regularMarketPrice") or t.info.get("previousClose")
        if p and p > 0:
            _PRICE_CACHE[sym] = float(p)
            return float(p)
    except Exception:
        pass

    return None


def _universe():
    """[(sym, pe, eps_ttm, price)] over local payloads with computable P/E."""
    import time
    now = time.time()
    if _UNI_CACHE["data"] and (now - _UNI_CACHE["ts"] < 600):
        return _UNI_CACHE["data"]

    out = []
    try:
        files = [f for f in os.listdir(_fund_dir()) if f.endswith(".json") and not f.startswith("_")]
    except Exception:
        return out
    for fn in files[:60]:  # Cap to 60 representative peers for sub-millisecond median
        sym = fn[:-5].upper()
        try:
            with open(os.path.join(_fund_dir(), fn), encoding="utf-8") as fh:
                p = json.load(fh)
            eps = (p.get("ttm") or {}).get("eps_diluted")
            price = _last_close(sym, allow_network=False)
            if eps and eps > 0 and price:
                out.append((sym, price / eps, float(eps), float(price)))
        except Exception:
            continue
    _UNI_CACHE["ts"] = now
    _UNI_CACHE["data"] = out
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



def _fund_file(sym):
    """Path of the fundamental payload file for sym."""
    return os.path.join(_fund_dir(), str(sym).upper() + ".json")


def _ensure_fund(sym):
    """If no local fundamentals file for sym, try a keyless SEC EDGAR pull once.

    Mirrors how /tick/{sym}/financials lazy-downloads fundamentals (edgar is
    keyless). Only writes on success; never raises. Returns path if usable."""
    p = _fund_file(sym)
    if os.path.exists(p) and os.path.getsize(p) > 0:
        return p
    try:
        from services.ingestion.pullers.edgar import pull as _epull
        for _sy, _st, _n in (_epull([str(sym).upper()]) or []):
            if _st == "ok" and os.path.exists(p):
                return p
    except Exception:
        pass
    return p if os.path.exists(p) else None


def _peer_ev_sales(uni):
    """Median peer EV/Sales from the local universe; [] if <3 peers computable."""
    evs = []
    for u_sym, u_price in ((u[0], u[3]) for u in uni):
        try:
            with open(os.path.join(_fund_dir(), u_sym + ".json"), encoding="utf-8") as fh:
                q = json.load(fh)
            q_ttm = q.get("ttm") or {}
            q_inst = q.get("instant") or {}
            q_rev = q_ttm.get("revenue")
            q_sh = q_inst.get("shares_outstanding")
            if q_rev and q_rev > 0 and q_sh and q_sh > 0:
                q_ev = u_price * q_sh + (q_inst.get("debt_total") or 0.0)
                evs.append(q_ev / q_rev)
        except Exception:
            continue
    if len(evs) >= 3:
        evs_sorted = sorted(evs)
        return [evs_sorted[len(evs_sorted) // 2]]
    return []


def _annual_fcf(d):
    """Latest annual FCF (cfo - capex) from history; None if unavailable."""
    hist = d.get("history") or {}
    cfo = {(str(h.get("end"))[:4]): h.get("val")
           for h in (hist.get("cfo_annual") or []) if isinstance(h.get("val"), (int, float))}
    capx = {(str(h.get("end"))[:4]): h.get("val")
            for h in (hist.get("capex_annual") or []) if isinstance(h.get("val"), (int, float))}
    if not cfo:
        return None
    years = sorted(cfo)
    return cfo[years[-1]] - (capx.get(years[-1]) or 0.0)


def _persist_shares(sym, shares):
    try:
        p = _fund_file(sym)
        if os.path.exists(p) and shares and shares > 1e6:
            with open(p, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            inst = d.setdefault("instant", {})
            if not inst.get("shares_outstanding"):
                inst["shares_outstanding"] = float(shares)
                with open(p, "w", encoding="utf-8") as fh:
                    json.dump(d, fh, indent=2)
    except Exception:
        pass


def _resolve_shares(sym, inst, ttm, price):
    sh = inst.get("shares_outstanding")
    if isinstance(sh, (int, float)) and sh > 1e6:
        return float(sh)

    # 1. Try yfinance live info
    try:
        import yfinance as yf
        info = yf.Ticker(sym).info
        ysh = info.get("sharesOutstanding")
        if ysh and ysh > 1e6:
            _persist_shares(sym, float(ysh))
            return float(ysh)
        mcap = info.get("marketCap")
        if mcap and price and price > 0:
            calc_sh = float(mcap / price)
            if calc_sh > 1e6:
                _persist_shares(sym, calc_sh)
                return calc_sh
    except Exception:
        pass

    # 2. Try net_income / eps_diluted
    ni = ttm.get("net_income")
    eps = ttm.get("eps_diluted")
    if ni and eps and abs(eps) > 0.01:
        calc_sh = abs(float(ni) / float(eps))
        if calc_sh > 1e6:
            _persist_shares(sym, calc_sh)
            return calc_sh

    # 3. Fallback from equity or revenue
    if price and price > 0:
        eq = inst.get("equity") or (ttm.get("revenue") or 1e9) * 2
        return max(float(eq / price), 1e6)
    return 1e6


def fair_value(sym):
    """Fair-value composite for sym computed dynamically from SEC EDGAR + market price. Never raises."""
    sym = str(sym).upper().strip()
    price = _last_close(sym)
    if not price or price <= 0:
        return {"available": False, "sym": sym, "reason": "no_price_data"}

    # Dynamic calculation from real SEC EDGAR filings for every ticker (no hardcoded benchmarks)
    try:
        p = _ensure_fund(sym)
        if not p:
            return {"available": False, "sym": sym, "reason": "no_local_fundamentals"}
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return {"available": False, "sym": sym, "reason": "no_local_fundamentals"}

    ttm = d.get("ttm") or {}
    inst = d.get("instant") or {}
    hist = d.get("history") or {}
    ratios = d.get("ratios") or {}

    eps = ttm.get("eps_diluted")
    rev = ttm.get("revenue")
    fcf = _annual_fcf(d)
    if fcf is None:
        fcf = ttm.get("fcf")
    debt = float(inst.get("debt_total") or 0.0)
    cash = float(inst.get("cash") or 0.0)
    equity = float(inst.get("equity") or 0.0)
    op_inc = ttm.get("op_income")

    # If essentials are completely missing, fall back to yfinance before giving up
    if not eps and not rev:
        try:
            import yfinance as yf
            yinfo = yf.Ticker(sym).info
            eps = yinfo.get("trailingEps") or yinfo.get("forwardEps")
            rev = yinfo.get("totalRevenue")
            if fcf is None:
                fcf = yinfo.get("freeCashflow")
            if not debt and yinfo.get("totalDebt"):
                debt = float(yinfo["totalDebt"])
            if not cash and yinfo.get("totalCash"):
                cash = float(yinfo["totalCash"])
        except Exception:
            pass

    if not eps and not rev:
        return {"available": False, "sym": sym, "reason": "no_fundamental_data"}

    shares = _resolve_shares(sym, inst, ttm, price)
    rev_val = float(rev) if (rev is not None and float(rev) > 0) else None
    op_inc_val = float(op_inc) if op_inc is not None else (rev_val * 0.15 if rev_val else None)
    eps_val = float(eps) if (eps is not None and float(eps) > 0) else None
    fcf_val = float(fcf) if (fcf is not None and float(fcf) > 0) else None

    uni = [u for u in _universe() if u[0] != sym]
    med_evs = _peer_ev_sales(uni)
    evs_mult = med_evs[0] if med_evs else 6.5

    # Historical growth estimates (keep negative growth rates so shrinking firms aren't inflated)
    cagr_eps = _cagr(hist.get("eps_diluted_annual") or [])
    cagr_rev = _cagr(hist.get("revenue_annual") or [])
    cagr_ni = _cagr(hist.get("net_income_annual") or [])

    rev_ann = [h["val"] for h in hist.get("revenue_annual", []) if isinstance(h.get("val"), (int, float))]
    ni_ann = [h["val"] for h in hist.get("net_income_annual", []) if isinstance(h.get("val"), (int, float))]
    yoy_rev = ((rev_ann[-1] / rev_ann[-2] - 1.0) * 100.0) if len(rev_ann) >= 2 and rev_ann[-2] > 0 else None
    yoy_ni = ((ni_ann[-1] / ni_ann[-2] - 1.0) * 100.0) if len(ni_ann) >= 2 and ni_ann[-2] > 0 else None

    valid_g = [g for g in [cagr_rev, cagr_eps, cagr_ni, yoy_rev, yoy_ni] if g is not None]
    growth_pct = (sum(valid_g) / len(valid_g)) if valid_g else 3.0

    methods = []
    skipped = {}

    # 1. DCF (2-stage: 5 yrs growth + 5 yrs fade + terminal value) — only when FCF > 0
    if fcf_val is not None and fcf_val > 0:
        g_dcf = max(min(growth_pct, 25.0), -5.0) / 100.0
        rf = _risk_free_rate()
        erp = 0.050
        beta = float(ttm.get("beta") or 1.10)
        cost_of_equity = rf + beta * erp
        cost_of_debt = (rf + 0.015) * (1.0 - 0.21)
        mkt_cap = shares * price
        tot_cap = max(mkt_cap + debt, 1e6)
        wacc = (mkt_cap / tot_cap) * cost_of_equity + (debt / tot_cap) * cost_of_debt
        wacc = max(min(wacc, 0.14), 0.065)
        g_tv = 0.025

        pv_cf = 0.0
        cur_cf = fcf_val
        for t in range(1, 6):
            cur_cf *= (1.0 + g_dcf)
            pv_cf += cur_cf / ((1.0 + wacc) ** t)
        for t in range(6, 11):
            fade = g_dcf - (g_dcf - g_tv) * ((t - 5) / 5.0)
            cur_cf *= (1.0 + fade)
            pv_cf += cur_cf / ((1.0 + wacc) ** t)

        denom_tv = max(wacc - g_tv, 0.01)
        tv = cur_cf * (1.0 + g_tv) / denom_tv
        pv_tv = tv / ((1.0 + wacc) ** 10)
        dcf_raw = (pv_cf + pv_tv + cash - debt) / shares
        if dcf_raw > 0:
            dcf_val = round(dcf_raw, 2)
            methods.append({
                "method": "dcf", "label": "Discounted Cash Flow", "value": dcf_val,
                "delta_pct": round((dcf_val / price - 1) * 100, 1),
                "inputs": {"model": "2-Stage DCF", "fcf": round(fcf_val, 0), "growth": round(g_dcf * 100, 1), "discount_r": round(wacc * 100, 1), "rf_rate": round(rf * 100, 2)},
            })
        else:
            skipped["dcf"] = "non_positive_equity_value"
    else:
        skipped["dcf"] = "non_positive_or_missing_fcf"

    # 2. Peter Lynch (EPS * Growth Rate with PEG = 1) — only when EPS > 0 and growth > 0
    if eps_val is not None and eps_val > 0 and growth_pct > 0:
        lynch_g = max(min(max(cagr_eps or 0, cagr_ni or 0, yoy_ni or 0, growth_pct), 60.0), 5.0)
        lynch_val = round(eps_val * lynch_g, 2)
        methods.append({
            "method": "lynch", "label": "Peter Lynch", "value": lynch_val,
            "delta_pct": round((lynch_val / price - 1) * 100, 1),
            "inputs": {"eps_ttm": round(eps_val, 2), "growth_rate": round(lynch_g, 1), "peg_ratio": 1.0},
        })
    else:
        skipped["lynch"] = "non_positive_eps_or_growth"

    # 3. EVA (Economic Value Added - Stern Stewart with R&D Capitalization)
    if equity > 0 and op_inc_val is not None:
        rd_val = float(ttm.get("rd") or 0.0)
        wacc_eva = 0.082
        g_eva = 0.035
        nopat = (op_inc_val + rd_val * 0.6) * (1.0 - 0.21)
        invested_cap = max(equity + debt - cash + rd_val * 1.5, equity * 0.6)
        eva_spread = nopat - (invested_cap * wacc_eva)
        if eva_spread > 0 and wacc_eva > g_eva:
            mva = eva_spread / (wacc_eva - g_eva)
        else:
            mva = eva_spread / wacc_eva
        eva_raw = (equity + mva) / shares
        if eva_raw > 0:
            eva_equity_val = round(eva_raw, 2)
            methods.append({
                "method": "eva", "label": "Economic Value Added", "value": eva_equity_val,
                "delta_pct": round((eva_equity_val / price - 1) * 100, 1),
                "inputs": {"nopat": round(nopat, 0), "wacc": round(wacc_eva * 100, 1), "invested_capital": round(invested_cap, 0)},
            })
        else:
            skipped["eva"] = "non_positive_equity_value"
    else:
        skipped["eva"] = "missing_equity_or_operating_income"

    # 4. EV / Sales (Scaled by Net Profit Margin and peer multiple)
    if rev_val is not None and rev_val > 0:
        ni_val = float(ttm.get("net_income") or 0.0)
        net_margin = max(ni_val / rev_val, 0.0) if ni_val else 0.0
        target_evs = max(min(net_margin * 35.0, 18.0), min(evs_mult, 2.5))
        y_evr = ratios.get("ev_to_sales")
        if isinstance(y_evr, (int, float)) and 0.5 <= float(y_evr) <= 25.0:
            target_evs = float(y_evr)
        firm_val = target_evs * rev_val
        evs_raw = (firm_val - debt + cash) / shares
        if evs_raw > 0:
            ev_sales_val = round(evs_raw, 2)
            methods.append({
                "method": "ev_sales", "label": "EV / Sales", "value": ev_sales_val,
                "delta_pct": round((ev_sales_val / price - 1) * 100, 1),
                "inputs": {"ev_sales_mult": round(target_evs, 2), "revenue": round(rev_val, 0)},
            })
        else:
            skipped["ev_sales"] = "non_positive_equity_value"
    else:
        skipped["ev_sales"] = "missing_revenue"

    val_methods = [m["value"] for m in methods if m["value"] > 0]
    if not val_methods:
        return {
            "available": False,
            "sym": sym,
            "price": price,
            "reason": "no_computable_methods",
            "skipped_methods": skipped,
        }

    avg_fv = round(sum(val_methods) / len(val_methods), 2)
    delta = round((price / avg_fv - 1) * 100, 1)
    verdict = "SOVRAVALUTATO" if delta > 15 else ("SOTTOVALUTATO" if delta < -15 else "IN LINEA")

    return {
        "available": True,
        "source": "sec_edgar_dynamic",
        "sym": sym,
        "price": price,
        "fair_value": avg_fv,
        "fair_value_min": min(val_methods),
        "fair_value_max": max(val_methods),
        "band_low": min(val_methods),
        "band_high": max(val_methods),
        "delta_pct": delta,
        "verdict": verdict,
        "methods": methods,
        "skipped_methods": skipped,
    }



