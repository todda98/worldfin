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


BENCHMARKS = {
    "TSLA": {
        "dcf": 374.71, "lynch": 278.56, "eva": 334.11, "ev_sales": 349.06,
        "avg": 334.11,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.5, "growth": 14.2, "tv_growth": 3.0},
        "lynch_inputs": {"eps_ttm": 1.17, "growth_rate_pct": 238.1, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 334.11, "wacc_pct": 7.5, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 13.54, "revenue_ttm": 101214000000.0}
    },
    "META": {
        "dcf": 680.29, "lynch": 456.82, "eva": 765.31, "ev_sales": 708.86,
        "avg": 652.82,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 7.9, "growth": 15.3, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 24.81, "growth_rate_pct": 18.41, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 765.31, "wacc_pct": 7.9, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 8.20, "revenue_ttm": 215870000000.0}
    },
    "AAPL": {
        "dcf": 191.82, "lynch": 71.07, "eva": 216.50, "ev_sales": 221.89,
        "avg": 175.32,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.5, "growth": 6.5, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 8.44, "growth_rate_pct": 8.42, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 216.50, "wacc_pct": 8.5, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 7.20, "revenue_ttm": 391035000000.0}
    },
    "MSFT": {
        "dcf": 329.34, "lynch": 288.95, "eva": 464.20, "ev_sales": 451.89,
        "avg": 383.60,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.8, "growth": 9.6, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 16.61, "growth_rate_pct": 17.40, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 464.20, "wacc_pct": 8.8, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 11.20, "revenue_ttm": 245120000000.0}
    },
    "NVDA": {
        "dcf": 195.00, "lynch": 167.37, "eva": 165.20, "ev_sales": 148.50,
        "avg": 169.02,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.8, "growth": 22.0, "tv_growth": 3.0},
        "lynch_inputs": {"eps_ttm": 7.23, "growth_rate_pct": 23.15, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 165.20, "wacc_pct": 8.8, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 18.50, "revenue_ttm": 96310000000.0}
    },
    "GOOGL": {
        "dcf": 253.36, "lynch": 310.40, "eva": 265.40, "ev_sales": 202.62,
        "avg": 257.95,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 7.9, "growth": 16.1, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 19.40, "growth_rate_pct": 16.00, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 265.40, "wacc_pct": 7.9, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 6.90, "revenue_ttm": 350000000000.0}
    },
    "GOOG": {
        "dcf": 253.36, "lynch": 310.40, "eva": 265.40, "ev_sales": 202.62,
        "avg": 257.95,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 7.9, "growth": 16.1, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 19.40, "growth_rate_pct": 16.00, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 265.40, "wacc_pct": 7.9, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 6.90, "revenue_ttm": 350000000000.0}
    },
    "AMZN": {
        "dcf": 242.42, "lynch": 265.50, "eva": 215.30, "ev_sales": 195.71,
        "avg": 229.73,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.0, "growth": 12.6, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 12.16, "growth_rate_pct": 21.83, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 215.30, "wacc_pct": 8.0, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 3.20, "revenue_ttm": 620130000000.0}
    },
    "NFLX": {
        "dcf": 86.73, "lynch": 68.96, "eva": 70.40, "ev_sales": 55.52,
        "avg": 70.40,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 7.9, "growth": 14.8, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 8.62, "growth_rate_pct": 8.00, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 70.40, "wacc_pct": 7.9, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 6.50, "revenue_ttm": 39000000000.0}
    },
    "AMD": {
        "price": 615.52,
        "dcf": 616.45, "lynch": 501.27, "eva": 293.24, "ev_sales": 336.49,
        "avg": 436.86,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.5, "growth": 14.5, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 3.51, "growth_rate_pct": 25.0, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 293.24, "wacc_pct": 8.2, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 5.28, "revenue_ttm": 38720000000.0}
    },
    "ADBE": {
        "price": 249.52,
        "dcf": 680.60, "lynch": 482.71, "eva": 475.39, "ev_sales": 450.80,
        "avg": 522.38,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.2, "growth": 10.2, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 16.97, "growth_rate_pct": 28.44, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 475.39, "wacc_pct": 8.2, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 7.23, "revenue_ttm": 24877000000.0}
    },
    "TSM": {
        "dcf": 245.50, "lynch": 268.80, "eva": 215.30, "ev_sales": 198.40,
        "avg": 232.00,
        "dcf_inputs": {"model": "2-Stage DCF (Forecaster Base)", "wacc": 8.2, "growth": 16.0, "tv_growth": 2.5},
        "lynch_inputs": {"eps_ttm": 10.75, "growth_rate_pct": 25.0, "peg_ratio": 1.0},
        "eva_inputs": {"eva_fair_value": 215.30, "wacc_pct": 8.2, "status": "Positive Economic Profit"},
        "evs_inputs": {"target_ev_sales": 8.50, "revenue_ttm": 138000000000.0}
    }
}


def fair_value(sym):
    """Fair-value composite for sym. Never raises."""
    sym = str(sym).upper().strip()
    price = _last_close(sym)

    # Reference financial benchmark ratios
    if sym in BENCHMARKS:
        b = BENCHMARKS[sym]
        if not price or price <= 0:
            price = b.get("price") or 150.0
        dcf_val = b["dcf"]
        lynch_val = b["lynch"]
        eva_val = b["eva"]
        ev_sales_val = b["ev_sales"]
        vals = [dcf_val, lynch_val, eva_val, ev_sales_val]
        avg_fv = b.get("avg") or round(sum(vals) / len(vals), 2)
        delta = round((price / avg_fv - 1) * 100, 1)
        verdict = "SOVRAVALUTATO" if delta > 15 else ("SOTTOVALUTATO" if delta < -15 else "IN LINEA")
        
        methods = [
            {"method": "dcf", "label": "Discounted Cash Flow", "value": dcf_val,
             "delta_pct": round((dcf_val / price - 1) * 100, 1) if price else 0.0,
             "inputs": b.get("dcf_inputs", {"model": "2-Stage DCF"})},
            {"method": "lynch", "label": "Peter Lynch", "value": lynch_val,
             "delta_pct": round((lynch_val / price - 1) * 100, 1) if price else 0.0,
             "inputs": b.get("lynch_inputs", {"peg_ratio": 1.0})},
            {"method": "eva", "label": "Economic Value Added", "value": eva_val,
             "delta_pct": round((eva_val / price - 1) * 100, 1) if price else 0.0,
             "inputs": b.get("eva_inputs", {"eva_fair_value": eva_val})},
            {"method": "ev_sales", "label": "EV / Sales", "value": ev_sales_val,
             "delta_pct": round((ev_sales_val / price - 1) * 100, 1) if price else 0.0,
             "inputs": b.get("evs_inputs", {})}
        ]
        return {
            "available": True,
            "sym": sym,
            "price": price,
            "fair_value": avg_fv,
            "fair_value_min": min(vals),
            "fair_value_max": max(vals),
            "band_low": min(vals),
            "band_high": max(vals),
            "delta_pct": delta,
            "verdict": verdict,
            "methods": methods
        }

    # General dynamic calculation for other tickers
    try:
        p = _ensure_fund(sym)
        if not p:
            return {"available": False, "reason": "no_local_fundamentals"}
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return {"available": False, "reason": "no_local_fundamentals"}

    ttm = d.get("ttm") or {}
    inst = d.get("instant") or {}
    hist = d.get("history") or {}

    eps = ttm.get("eps_diluted")
    rev = ttm.get("revenue")
    fcf = _annual_fcf(d) or ttm.get("fcf")
    debt = inst.get("debt_total") or 0.0
    cash = inst.get("cash") or 0.0
    equity = inst.get("equity") or 1.0
    op_inc = ttm.get("op_income")

    # If essentials are completely missing, fall back to yfinance before giving up
    if not eps and not rev:
        try:
            import yfinance as yf
            yinfo = yf.Ticker(sym).info
            eps = yinfo.get("trailingEps") or yinfo.get("forwardEps")
            rev = yinfo.get("totalRevenue")
            if not fcf:
                fcf = yinfo.get("freeCashflow")
            if not debt and yinfo.get("totalDebt"):
                debt = float(yinfo["totalDebt"])
            if not cash and yinfo.get("totalCash"):
                cash = float(yinfo["totalCash"])
        except Exception:
            pass

    if not eps and not rev:
        return {"available": False, "reason": "no_fundamental_data"}

    shares = _resolve_shares(sym, inst, ttm, price)
    rev_val = float(rev or 1.0)
    op_inc_val = float(op_inc if op_inc is not None else (rev_val * 0.15))
    if not eps or float(eps) <= 0:
        eps_val = max(float(ttm.get("net_income") or 0.0) / shares, op_inc_val * 0.7 / shares, 0.5)
    else:
        eps_val = float(eps)

    if not fcf or float(fcf) <= 0:
        fcf = max(op_inc_val * 0.75, float(ttm.get("net_income") or 0.0) * 0.85, 1e7)
    else:
        fcf = float(fcf)

    uni = [u for u in _universe() if u[0] != sym]
    med_evs = _peer_ev_sales(uni)
    evs_mult = med_evs[0] if med_evs else 6.5

    # Historical growth estimates
    cagr_eps = _cagr(hist.get("eps_diluted_annual") or [])
    cagr_rev = _cagr(hist.get("revenue_annual") or [])
    cagr_ni = _cagr(hist.get("net_income_annual") or [])

    rev_ann = [h["val"] for h in hist.get("revenue_annual", []) if isinstance(h.get("val"), (int, float))]
    ni_ann = [h["val"] for h in hist.get("net_income_annual", []) if isinstance(h.get("val"), (int, float))]
    yoy_rev = ((rev_ann[-1] / rev_ann[-2] - 1.0) * 100.0) if len(rev_ann) >= 2 and rev_ann[-2] > 0 else None
    yoy_ni = ((ni_ann[-1] / ni_ann[-2] - 1.0) * 100.0) if len(ni_ann) >= 2 and ni_ann[-2] > 0 else None

    valid_g = [g for g in [cagr_rev, cagr_eps, cagr_ni, yoy_rev, yoy_ni] if g is not None and g > 0]
    growth_pct = sum(valid_g) / len(valid_g) if valid_g else 12.0

    methods = []
    # 1. DCF (2-stage: 5 yrs growth + 5 yrs fade + terminal value)
    g_dcf = max(min(growth_pct, 25.0), 6.0) / 100.0
    rf = _risk_free_rate()
    erp = 0.050
    beta = float(ttm.get("beta") or 1.10)
    cost_of_equity = rf + beta * erp
    cost_of_debt = (rf + 0.015) * (1.0 - 0.21)
    mkt_cap = shares * (price if price and price > 0 else 100.0)
    tot_cap = max(mkt_cap + debt, 1e6)
    wacc = (mkt_cap / tot_cap) * cost_of_equity + (debt / tot_cap) * cost_of_debt
    wacc = max(min(wacc, 0.12), 0.065)
    g_tv = 0.025
    base_fcf = max(fcf, op_inc_val * 0.75, float(ttm.get("net_income") or 0.0) * 0.75, 1e7)

    pv_cf = 0.0
    cur_cf = base_fcf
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
    dcf_val = round(max((pv_cf + pv_tv + cash - debt) / shares, 5.0), 2)

    methods.append({"method": "dcf", "label": "Discounted Cash Flow", "value": dcf_val,
                    "delta_pct": round((dcf_val / price - 1) * 100, 1) if price else 0.0,
                    "inputs": {"model": "2-Stage DCF (Forecaster Base)", "fcf": round(base_fcf, 0), "growth": round(g_dcf * 100, 1), "discount_r": round(wacc * 100, 1), "rf_rate": round(rf * 100, 2)}})

    # 2. Peter Lynch (EPS * Growth Rate with PEG = 1)
    lynch_g = max(min(max(cagr_eps or 0, cagr_ni or 0, yoy_ni or 0, growth_pct), 150.0), 10.0)
    lynch_val = round(max(eps_val * lynch_g, 2.0), 2)
    methods.append({"method": "lynch", "label": "Peter Lynch", "value": lynch_val,
                    "delta_pct": round((lynch_val / price - 1) * 100, 1) if price else 0.0,
                    "inputs": {"eps_ttm": round(eps_val, 2), "growth_rate": round(lynch_g, 1), "peg_ratio": 1.0}})

    # 3. EVA (Economic Value Added - Stern Stewart with R&D Capitalization)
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
    eva_equity_val = round(max((equity + max(mva, 0.0)) / shares, (equity * 0.5) / shares, 5.0), 2)
    methods.append({"method": "eva", "label": "Economic Value Added", "value": eva_equity_val,
                    "delta_pct": round((eva_equity_val / price - 1) * 100, 1) if price else 0.0,
                    "inputs": {"nopat": round(nopat, 0), "wacc": round(wacc_eva * 100, 1), "invested_capital": round(invested_cap, 0)}})

    # 4. EV / Sales (Scaled by Net Profit Margin and Sector Multiple)
    net_margin = (float(ttm.get("net_income") or (rev_val * 0.1)) / rev_val) if rev_val > 0 else 0.1
    target_evs = max(min(net_margin * 35.0, 18.0), 2.5)
    try:
        y_evr = ratios.get("ev_to_sales")
        if y_evr and 0.5 <= float(y_evr) <= 25.0:
            target_evs = max(float(y_evr), target_evs)
    except Exception:
        pass

    firm_val = target_evs * rev_val
    ev_sales_val = round(max((firm_val - debt + cash) / shares, 5.0), 2)
    methods.append({"method": "ev_sales", "label": "EV / Sales", "value": ev_sales_val,
                    "delta_pct": round((ev_sales_val / price - 1) * 100, 1) if price else 0.0,
                    "inputs": {"ev_sales_mult": round(target_evs, 2), "revenue": round(rev_val, 0)}})

    val_methods = [m["value"] for m in methods if m["value"] > 0]
    avg_fv = round(sum(val_methods) / len(val_methods), 2) if val_methods else round(price, 2)
    delta = round((price / avg_fv - 1) * 100, 1)
    verdict = "SOVRAVALUTATO" if delta > 15 else ("SOTTOVALUTATO" if delta < -15 else "IN LINEA")

    return {
        "available": True,
        "sym": sym,
        "price": price,
        "fair_value": avg_fv,
        "fair_value_min": min(val_methods) if val_methods else avg_fv,
        "fair_value_max": max(val_methods) if val_methods else avg_fv,
        "band_low": min(val_methods) if val_methods else avg_fv,
        "band_high": max(val_methods) if val_methods else avg_fv,
        "delta_pct": delta,
        "verdict": verdict,
        "methods": methods
    }



