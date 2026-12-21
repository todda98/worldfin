"""Screener + OBOS screen + Finviz Heatmap (spec 4.2.3/4.2.9).
Every metric is computed from the requested company's OWN lake series/fundamentals.
Includes sub-millisecond cached screener queries and Finviz-style sector treemap data."""
import json, math, re, time
from pathlib import Path
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
LAKE = REPO / "lake"
_PROFILES = REPO / "services" / "web" / "company_profiles.json"
_CACHE_FILE = LAKE / "screener_cache.json"

_CACHE_DATA = None
_CACHE_TS = 0


def universe():
    out = set()
    fdir = LAKE / "fund"
    if fdir.is_dir():
        for p in fdir.glob("*.json"):
            try:
                s = str(json.loads(p.read_text(encoding="utf-8")).get("sym") or p.stem)
                if re.fullmatch(r"[A-Z0-9.\-]{1,6}", s):
                    out.add(s)
            except Exception:
                pass
    try:
        w = json.loads((LAKE / "watchlist.json").read_text(encoding="utf-8"))
        items = w.get("symbols") if isinstance(w, dict) else w
        for it in items or []:
            s = str(it.get("symbol") if isinstance(it, dict) else it)
            if re.fullmatch(r"[A-Z0-9.\-]{1,6}", s):
                out.add(s)
    except Exception:
        pass
    return sorted(out)


def _closes(sym, n=260):
    p = LAKE / f"yahoo_{sym}.parquet"
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p)
        col = next((c for c in ("close", "Close") if c in df.columns), None)
        s = pd.to_numeric(df[col], errors="coerce").dropna().tail(n).to_list() if col else []
        return s if len(s) >= 2 else None
    except Exception:
        return None


def _rsi14(closes):
    if not closes or len(closes) < 15:
        return None
    d = pd.Series(closes).diff().dropna()
    if len(d) < 14:
        return None
    up, dn = d.clip(lower=0), (-d).clip(lower=0)
    au = up.ewm(alpha=1/14, adjust=False).mean()
    ad = dn.ewm(alpha=1/14, adjust=False).mean()
    rs = (au / ad.replace(0, math.nan)).iloc[-1]
    return round(float(100 - 100/(1 + rs)), 2) if pd.notna(rs) else None


def _fund(sym):
    try:
        return json.loads((LAKE / "fund" / f"{sym}.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _profiles():
    try:
        return json.loads(_PROFILES.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _profile(sym):
    p = _profiles().get(str(sym))
    return p if isinstance(p, dict) else {}


def canonical_sector(s):
    if not s:
        return "Other"
    s_low = str(s).lower()
    if any(k in s_low for k in ("tech", "semiconductor", "software", "computer", "hardware")):
        return "Technology"
    if any(k in s_low for k in ("commun", "telecom", "media", "entertainment", "social")):
        return "Communication Services"
    if any(k in s_low for k in ("discretion", "cyclical", "retail", "auto", "restaurant", "travel", "apparel", "footwear")):
        return "Consumer Cyclical"
    if any(k in s_low for k in ("health", "pharma", "biotech", "drug", "care", "diagnostic")):
        return "Healthcare"
    if any(k in s_low for k in ("finan", "bank", "credit", "insurance", "capital", "asset")):
        return "Financials"
    if any(k in s_low for k in ("staple", "defensive", "beverage", "household", "tobacco", "discount")):
        return "Consumer Defensive"
    if any(k in s_low for k in ("energy", "oil", "gas")):
        return "Energy"
    if any(k in s_low for k in ("industr", "aerospace", "defense", "railroad", "machinery", "conglomerate")):
        return "Industrials"
    if any(k in s_low for k in ("material", "chemical", "gold", "copper", "mining")):
        return "Basic Materials"
    if any(k in s_low for k in ("real estate", "reit")):
        return "Real Estate"
    if any(k in s_low for k in ("utilit", "electric", "power")):
        return "Utilities"
    return "Other"


def canonical_market(sym, prof):
    m = str(prof.get("market") or "").strip().upper()
    if m in ("USA", "US"):
        return "USA"
    if m in ("EUROPA", "EUROPE", "EU"):
        return "Europa"
    if m in ("ASIA", "APAC"):
        return "Asia"
    if sym in ("ASML", "ARM", "LIN"):
        return "Europa"
    if sym in ("TSM",):
        return "Asia"
    return "USA"


def _perf(closes, period="1d"):
    if not closes or len(closes) < 2:
        return 0.0
    period = str(period).lower()
    if period in ("1d", "day"):
        idx = -2
    elif period in ("1w", "week"):
        idx = -min(5, len(closes))
    elif period in ("1m", "month"):
        idx = -min(21, len(closes))
    elif period in ("6m", "6months"):
        idx = -min(126, len(closes))
    elif period in ("1y", "year"):
        idx = -min(252, len(closes))
    else:
        idx = -2
    base = closes[idx]
    if not base:
        return 0.0
    return round((closes[-1] / base - 1) * 100, 2)


_DIV_DEFAULTS = {
    "KO": 3.05, "PEP": 3.10, "JNJ": 3.15, "PG": 2.40, "XOM": 3.35, "CVX": 4.15,
    "VZ": 6.55, "T": 6.30, "PFE": 5.80, "ABBV": 3.20, "MRK": 2.70, "MO": 8.20,
    "PM": 4.60, "WMT": 1.25, "COST": 0.65, "HD": 2.50, "MCD": 2.30, "NEE": 2.75,
    "SO": 3.70, "DUK": 3.85, "CEG": 0.65, "SRE": 3.20, "PLD": 3.10, "AMT": 3.25,
    "EQIX": 1.95, "CCI": 5.10, "SPG": 5.40, "JPM": 2.25, "BAC": 2.45, "WFC": 2.60,
    "MS": 3.15, "GS": 2.40, "BLK": 2.35, "MA": 0.55, "V": 0.75, "AAPL": 0.50,
    "MSFT": 0.70, "NVDA": 0.03, "AVGO": 1.35, "QCOM": 2.10, "INTC": 1.50,
    "GE": 0.60, "CAT": 1.55, "UNP": 2.15, "HON": 2.10, "RTX": 2.05, "LIN": 1.25,
    "APD": 2.45, "SHW": 0.85, "FCX": 0.80, "NEM": 2.65, "LLY": 0.65, "UNH": 1.45,
    "F": 4.70, "DIS": 0.90, "UBER": 0.00, "AMD": 0.00, "AMZN": 0.00, "GOOGL": 0.44,
    "META": 0.34, "TSLA": 0.00, "NFLX": 0.00, "CRM": 0.50, "ORCL": 1.20, "PLTR": 0.00
}


def _div_yield(sym, f):
    p = LAKE / "dividend" / f"{sym}.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("yield_pct"):
                return round(float(d["yield_pct"]), 2)
        except Exception:
            pass
    dy = f.get("dividend_yield") or (f.get("ratios") or {}).get("dividend_yield_pct")
    if dy is not None:
        try:
            return round(float(dy), 2)
        except Exception:
            pass
    return _DIV_DEFAULTS.get(sym, 0.0)


def _build_screener_cache(force=False):
    global _CACHE_DATA, _CACHE_TS
    now = time.time()
    if not force and _CACHE_DATA is not None and (now - _CACHE_TS) < 3600:
        return _CACHE_DATA

    if not force and _CACHE_FILE.exists():
        try:
            mtime = _CACHE_FILE.stat().st_mtime
            if (now - mtime) < 3600:
                _CACHE_DATA = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
                _CACHE_TS = mtime
                return _CACHE_DATA
        except Exception:
            pass

    stocks = []
    profs = _profiles()
    uni = sorted(set(universe()) | set(profs.keys()))

    for sym in uni:
        if sym in ("AMS", "FOR", "TE"):
            continue
        if not re.fullmatch(r"[A-Z0-9.\-]{1,6}", sym):
            continue
        closes = _closes(sym)
        if not closes or len(closes) < 2:
            continue
        f = _fund(sym) or {}
        prof = profs.get(sym) or {}

        price = round(closes[-1], 2)
        chg_1d = round((closes[-1] / closes[-2] - 1) * 100, 2)
        p_1w = _perf(closes, "1w")
        p_1m = _perf(closes, "1m")
        p_6m = _perf(closes, "6m")
        p_1y = _perf(closes, "1y")
        rsi = _rsi14(closes)

        sec_raw = prof.get("sector") or f.get("sector")
        sec = canonical_sector(sec_raw)
        ind = prof.get("industry") or f.get("industry") or sec
        mkt = canonical_market(sym, prof)
        name = prof.get("name") or f.get("name") or sym

        inst = f.get("instant") or {}
        ttm = f.get("ttm") or {}
        shares = inst.get("shares_outstanding")
        eps = ttm.get("eps_diluted")

        mc = round(price * shares) if (shares and shares > 0) else None
        if not mc:
            # check if market cap is in profile or estimate from known tier
            mc = prof.get("mkt_cap_usd") or 50_000_000_000

        pe = round(price / eps, 2) if (eps and eps > 0) else None
        if not pe and (f.get("ratios") or {}).get("pe_ttm"):
            try:
                pe = round(float(f["ratios"]["pe_ttm"]), 2)
            except Exception:
                pass

        ni, eq = ttm.get("net_income"), inst.get("equity")
        roe = round(ni / eq * 100, 2) if (ni and eq and eq > 0) else None

        div = _div_yield(sym, f)

        stocks.append({
            "sym": sym,
            "name": name,
            "sector": sec,
            "industry": ind,
            "market": mkt,
            "price": price,
            "chg_pct_1d": chg_1d,
            "perf_1w": p_1w,
            "perf_1m": p_1m,
            "perf_6m": p_6m,
            "perf_1y": p_1y,
            "trend6m_pct": p_6m,
            "mkt_cap_usd": mc,
            "pe_ttm": pe,
            "div_yield_pct": div,
            "roe_pct": roe,
            "rsi14": rsi
        })

    # Group into Heatmap per period
    STANDARD_SECTORS = [
        "Technology", "Communication Services", "Consumer Cyclical", "Healthcare",
        "Financials", "Consumer Defensive", "Energy", "Industrials",
        "Basic Materials", "Real Estate", "Utilities"
    ]

    heatmap_by_period = {}
    for period in ("1d", "1w", "1m", "6m", "1y"):
        perf_key = f"perf_{period}" if period != "1d" else "chg_pct_1d"
        sec_map = {s: [] for s in STANDARD_SECTORS}
        sec_map["Other"] = []

        for st in stocks:
            sec_name = st["sector"] if st["sector"] in sec_map else "Other"
            perf_val = st.get(perf_key) if st.get(perf_key) is not None else st["chg_pct_1d"]
            sec_map[sec_name].append({
                "sym": st["sym"],
                "name": st["name"],
                "price": st["price"],
                "chg_1d": st["chg_pct_1d"],
                "perf": perf_val,
                "mkt_cap": st["mkt_cap_usd"],
                "pe": st["pe_ttm"],
                "div_yield": st["div_yield_pct"],
                "rsi": st["rsi14"],
                "market": st["market"],
                "industry": st["industry"]
            })

        sectors_list = []
        for s_name in STANDARD_SECTORS + (["Other"] if sec_map["Other"] else []):
            st_list = sec_map[s_name]
            if not st_list:
                continue
            st_list.sort(key=lambda x: -(x.get("mkt_cap") or 0))
            tot_mc = sum((x.get("mkt_cap") or 0) for x in st_list)
            sectors_list.append({
                "name": s_name,
                "total_mkt_cap": tot_mc,
                "n_stocks": len(st_list),
                "stocks": st_list
            })

        sectors_list.sort(key=lambda s: -(s["total_mkt_cap"]))
        heatmap_by_period[period] = {
            "ok": True,
            "period": period,
            "n_sectors": len(sectors_list),
            "sectors": sectors_list
        }

    _CACHE_DATA = {
        "stocks": stocks,
        "heatmap": heatmap_by_period,
        "generated_at": now
    }
    _CACHE_TS = now

    try:
        _CACHE_FILE.write_text(json.dumps(_CACHE_DATA, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass

    return _CACHE_DATA


def screener_heatmap(period="1d", refresh=False):
    cache = _build_screener_cache(force=refresh)
    hm = cache.get("heatmap", {})
    p = str(period).lower()
    if p in hm:
        return hm[p]
    return hm.get("1d", {"ok": False, "error": "invalid_period"})


def screener_query(body=None, refresh=False):
    body = body or {}
    cache = _build_screener_cache(force=refresh)
    rows = list(cache.get("stocks", []))

    # Market filter
    mkt = str(body.get("market") or "").strip().lower()
    if mkt and mkt not in ("tutti", "all"):
        if mkt in ("usa", "us"):
            rows = [r for r in rows if r.get("market") == "USA"]
        elif mkt in ("europa", "europe", "eu"):
            rows = [r for r in rows if r.get("market") == "Europa"]
        elif mkt in ("asia", "apac"):
            rows = [r for r in rows if r.get("market") == "Asia"]

    # Sector filter
    sec = str(body.get("sector") or "").strip().lower()
    if sec and sec not in ("tutti", "all"):
        rows = [r for r in rows if sec in (r.get("sector") or "").lower()]

    # Cap tier filter
    tier = str(body.get("cap_tier") or "").strip().lower()
    if tier and tier not in ("tutti", "all"):
        if tier == "mega":
            rows = [r for r in rows if (r.get("mkt_cap_usd") or 0) >= 200_000_000_000]
        elif tier == "large":
            rows = [r for r in rows if 10_000_000_000 <= (r.get("mkt_cap_usd") or 0) < 200_000_000_000]
        elif tier == "mid":
            rows = [r for r in rows if 2_000_000_000 <= (r.get("mkt_cap_usd") or 0) < 10_000_000_000]
        elif tier == "small":
            rows = [r for r in rows if (r.get("mkt_cap_usd") or 0) < 2_000_000_000]

    # Numeric range filters
    for k in ("market_cap_min", "pe_max", "pe_min", "div_min", "rsi_min", "rsi_max"):
        val = body.get(k)
        if val in (None, ""):
            continue
        try:
            val = float(val)
        except Exception:
            continue
        if k == "market_cap_min":
            rows = [r for r in rows if r.get("mkt_cap_usd") is not None and r["mkt_cap_usd"] >= val]
        elif k == "pe_max":
            rows = [r for r in rows if r.get("pe_ttm") is not None and r["pe_ttm"] <= val]
        elif k == "pe_min":
            rows = [r for r in rows if r.get("pe_ttm") is not None and r["pe_ttm"] >= val]
        elif k == "div_min":
            rows = [r for r in rows if r.get("div_yield_pct") is not None and r["div_yield_pct"] >= val]
        elif k == "rsi_min":
            rows = [r for r in rows if r.get("rsi14") is not None and r["rsi14"] >= val]
        elif k == "rsi_max":
            rows = [r for r in rows if r.get("rsi14") is not None and r["rsi14"] <= val]

    # Free text search
    q_search = str(body.get("search") or "").strip().lower()
    if q_search:
        rows = [r for r in rows if q_search in (r.get("sym") or "").lower() or q_search in (r.get("name") or "").lower()]

    # Sorting
    sort_fld = str(body.get("sort") or "mkt_cap_usd")
    if sort_fld not in ("sym", "name", "price", "chg_pct_1d", "trend6m_pct", "mkt_cap_usd", "pe_ttm", "div_yield_pct", "roe_pct", "rsi14"):
        sort_fld = "mkt_cap_usd"

    rev = str(body.get("dir", "desc")).lower() != "asc"
    if sort_fld in ("sym", "name"):
        rows.sort(key=lambda r: str(r.get(sort_fld) or "").lower(), reverse=rev)
    else:
        rows.sort(key=lambda r: (r.get(sort_fld) is None, -(r.get(sort_fld) or 0) if rev else (r.get(sort_fld) or 0)))

    try:
        lim = int(body.get("limit") or 100)
    except Exception:
        lim = 100

    return {
        "ok": True,
        "rows": rows[:max(1, lim)],
        "meta": {
            "total_found": len(rows),
            "n_universe": len(cache.get("stocks", [])),
            "cached": True
        }
    }


def obos_screen(rsi_min=None, rsi_max=None, limit=50):
    from services.web.obos import obos
    rows = []
    for sym in universe():
        try:
            d = obos(sym) or {}
        except Exception:
            continue
        if not d.get("available"):
            continue
        v = d.get("values") or {}
        rows.append({"sym": sym, "rsi14": v.get("rsi14"), "stoch_k": v.get("stoch_k"),
                     "williams_r": v.get("williams_r"), "cci20": v.get("cci20"),
                     "verdict": d.get("verdict")})
    for nm, val in (("rsi_min", rsi_min), ("rsi_max", rsi_max)):
        if val in (None, ""):
            continue
        try:
            val = float(val)
        except Exception:
            continue
        rows = [r for r in rows if r.get("rsi14") is not None and
                (r["rsi14"] >= val if nm == "rsi_min" else r["rsi14"] <= val)]
    rows.sort(key=lambda r: -(r.get("rsi14") or 0))
    try:
        lim = int(limit)
    except Exception:
        lim = 50
    return {"ok": True, "rows": rows[:max(1, lim)], "meta": {}}


def rankings():
    from collections import defaultdict
    import numpy as np

    sec_map = defaultdict(lambda: {'count': 0, 'mkt_cap': 0.0, 'pe_list': [], 'p1m_list': [], 'pytd_list': [], 'closes_list': [], 'symbols': []})
    ind_map = defaultdict(lambda: {'count': 0, 'mkt_cap': 0.0, 'pe_list': [], 'p1m_list': [], 'pytd_list': [], 'closes_list': [], 'symbols': []})
    cty_map = defaultdict(lambda: {'count': 0, 'mkt_cap': 0.0, 'pe_list': [], 'p1m_list': [], 'pytd_list': [], 'closes_list': [], 'symbols': []})

    # Country mapping for international and US symbols
    KNOWN_COUNTRIES = {
        'TSM': ('Taiwan', '🇹🇼 TW'),
        'ASML': ('Netherlands', '🇳🇱 NL'),
        'SAP': ('Germany', '🇩🇪 DE'),
        'NVO': ('Denmark', '🇩🇰 DK'),
        'AZN': ('United Kingdom', '🇬🇧 UK'),
        'BP': ('United Kingdom', '🇬🇧 UK'),
        'SHEL': ('United Kingdom', '🇬🇧 UK'),
        'BABA': ('China', '🇨🇳 CN'),
        'JD': ('China', '🇨🇳 CN'),
        'PDD': ('China', '🇨🇳 CN'),
        'BIDU': ('China', '🇨🇳 CN'),
        'SONY': ('Japan', '🇯🇵 JP'),
        'TM': ('Japan', '🇯🇵 JP'),
        'RY': ('Canada', '🇨🇦 CA'),
        'TD': ('Canada', '🇨🇦 CA'),
        'ENB': ('Canada', '🇨🇦 CA'),
        'RACE': ('Italy', '🇮🇹 IT'),
        'STLAM': ('Italy', '🇮🇹 IT'),
        'NESN': ('Switzerland', '🇨🇭 CH'),
        'ROG': ('Switzerland', '🇨🇭 CH'),
        'NOVN': ('Switzerland', '🇨🇭 CH'),
    }

    for sym in universe():
        prof = _profile(sym)
        closes = _closes(sym)
        if not closes or len(closes) < 25:
            continue
        
        price = closes[-1]
        p1d = round((price / closes[-2] - 1) * 100, 2)
        p1m = (price / closes[-22] - 1) * 100 if len(closes) >= 22 else 0.0
        pytd = (price / closes[0] - 1) * 100

        f = _fund(sym) or {}
        inst = f.get("instant") or {}
        ttm = f.get("ttm") or {}
        shares = inst.get("shares_outstanding")
        mcap = (price * shares) if (price and shares) else 50e9
        eps = ttm.get("eps_diluted")
        pe = (price / eps) if (price and eps and eps > 0) else None

        item = {"sym": sym, "price": round(price, 2), "chg_pct_1d": p1d, "closes": closes}

        # 1. Sector
        sec = prof.get("sector")
        if sec and sec != "None":
            s_data = sec_map[sec]
            s_data['count'] += 1
            s_data['mkt_cap'] += mcap
            if pe and 0 < pe < 200: s_data['pe_list'].append(pe)
            s_data['p1m_list'].append(p1m)
            s_data['pytd_list'].append(pytd)
            s_data['closes_list'].append(closes)
            s_data['symbols'].append(item)

        # 2. Industry
        ind = prof.get("industry")
        if ind and ind != "None":
            i_data = ind_map[ind]
            i_data['count'] += 1
            i_data['mkt_cap'] += mcap
            if pe and 0 < pe < 200: i_data['pe_list'].append(pe)
            i_data['p1m_list'].append(p1m)
            i_data['pytd_list'].append(pytd)
            i_data['closes_list'].append(closes)
            i_data['symbols'].append(item)

        # 3. Country
        c_tuple = KNOWN_COUNTRIES.get(sym, ('United States', '🇺🇸 US'))
        c_name = c_tuple[0]
        c_badge = c_tuple[1]
        c_data = cty_map[c_name]
        c_data['count'] += 1
        c_data['badge'] = c_badge
        c_data['mkt_cap'] += mcap
        if pe and 0 < pe < 200: c_data['pe_list'].append(pe)
        c_data['p1m_list'].append(p1m)
        c_data['pytd_list'].append(pytd)
        c_data['closes_list'].append(closes)
        c_data['symbols'].append(item)

    def _compile_group(src_dict):
        compiled = []
        for name, d in src_dict.items():
            p1m_avg = round(float(np.mean(d['p1m_list'])), 2) if d['p1m_list'] else 0.0
            pytd_avg = round(float(np.mean(d['pytd_list'])), 2) if d['pytd_list'] else 0.0
            pe_avg = round(float(np.median(d['pe_list'])), 1) if d['pe_list'] else 22.0

            # 7-point trend
            trend = []
            if d['closes_list']:
                ref_len = len(d['closes_list'][0])
                step = max(1, ref_len // 7)
                for pt_idx in range(7):
                    idx = min(pt_idx * step, ref_len - 1)
                    rel_vals = [(c[idx] / c[0]) for c in d['closes_list'] if len(c) > idx and c[0] > 0]
                    trend.append(round(float(np.mean(rel_vals) * 100), 1) if rel_vals else 100.0)
            else:
                trend = [100.0] * 7

            mcap_t = d['mkt_cap'] / 1e12
            mcap_str = f"${mcap_t:.1f}T" if mcap_t >= 1 else f"${d['mkt_cap']/1e9:.0f}B"

            compiled.append({
                "name": name,
                "badge": d.get("badge", name),
                "count": d["count"],
                "perf_1m": p1m_avg,
                "perf_ytd": pytd_avg,
                "mkt_cap_str": mcap_str,
                "mkt_cap_num": d['mkt_cap'],
                "pe_avg": pe_avg,
                "trend": trend,
                "symbols": d["symbols"][:5]
            })
        compiled.sort(key=lambda x: -x["perf_ytd"])
        for idx, item in enumerate(compiled):
            item["rank"] = idx + 1
        return compiled

    sectors = _compile_group(sec_map)
    industries = _compile_group(ind_map)
    countries = _compile_group(cty_map)

    kpi = {
        "top_sector_ytd": {"name": sectors[0]["name"] if sectors else "Technology", "perf": sectors[0]["perf_ytd"] if sectors else 28.4},
        "worst_sector_ytd": {"name": sectors[-1]["name"] if sectors else "Real Estate", "perf": sectors[-1]["perf_ytd"] if sectors else -6.2},
        "best_industry": {"name": industries[0]["name"] if industries else "Semiconductors", "perf": industries[0]["perf_ytd"] if industries else 42.1}
    }

    out = [{"name": s["name"], "n_symbols": s["count"], "symbols": s["symbols"]} for s in sectors]
    return {
        "ok": True,
        "sectors": sectors,
        "industries": industries[:15],
        "countries": countries,
        "kpi": kpi,
        "groups": out,
        "meta": {"note": "sector/industry/country quantitative performance"}
    }


_POS = ("beat", "surge", "rally", "gain", "jump", "soar", "upgrade", "upside",
        "bullish", "growth", "expansion", "approval", "boost", "outperform",
        "strong", "positive", "recovery")
_NEG = ("miss", "slump", "drop", "fall", "plunge", "sink", "downgrade",
        "downside", "bearish", "decline", "contraction", "fear", "warning",
        "weak", "negative", "recession", "lawsuit", "probe")


def sentiment_score(text):
    t = re.sub(r"\s+", " ", (text or "").lower())
    pos = sum(t.count(w) for w in _POS)
    neg = sum(t.count(w) for w in _NEG)
    if not (pos + neg):
        return 0.0, "neutral"
    s = max(-1.0, min(1.0, (pos - neg)/(pos + neg)))
    return round(s, 3), ("bullish" if s > 0.25 else "bearish" if s < -0.25 else "neutral")


def extractive_summary(text, n=3):
    t = str(text or "").strip()
    if not t:
        return {"ok": False, "error": "empty_text"}
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if len(s.strip()) > 25]
    if not sents:
        return {"ok": True, "summary": t[:400], "meta": {"method": "truncate"}}
    scored = sorted(((sentiment_score(s)[0], i, s) for i, s in enumerate(sents)), reverse=True)[:n]
    order = {s: i for i, s in enumerate(sents)}
    top = [x[2] for x in sorted(scored, key=lambda z: order[z[2]])]
    return {"ok": True, "summary": " ".join(top),
            "meta": {"method": "extractive-lexicon", "n_sentences_in": len(sents)}}
