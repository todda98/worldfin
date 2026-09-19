"""Screener + OBOS screen (spec 4.2.3/4.2.9). Every metric is computed from the
requested company's OWN lake series/fundamentals; stale fundamentals (>24h) are
refreshed lazily per symbol when refresh=true."""
import json, math, re, time
from pathlib import Path
import pandas as pd

REPO = Path(__file__).resolve().parents[2]
LAKE = REPO / "lake"


def universe():
    out = set()
    fdir = LAKE / "fund"
    if fdir.is_dir():
        for p in fdir.glob("*.json"):
            try:
                s = str(json.loads(p.read_text()).get("sym") or p.stem)
                if re.fullmatch(r"[A-Z]{1,5}", s):
                    out.add(s)
            except Exception:
                pass
    try:
        w = json.loads((LAKE / "watchlist.json").read_text())
        items = w.get("symbols") if isinstance(w, dict) else w
        for it in items or []:
            s = str(it.get("symbol") if isinstance(it, dict) else it)
            if re.fullmatch(r"[A-Z]{1,5}", s):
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
        return s if len(s) > 30 else None
    except Exception:
        return None


def _rsi14(closes):
    d = pd.Series(closes).diff().dropna()
    if len(d) < 15:
        return None
    up, dn = d.clip(lower=0), (-d).clip(lower=0)
    au = up.ewm(alpha=1/14, adjust=False).mean()
    ad = dn.ewm(alpha=1/14, adjust=False).mean()
    rs = (au / ad.replace(0, math.nan)).iloc[-1]
    return round(float(100 - 100/(1 + rs)), 2) if pd.notna(rs) else None


def _fund(sym):
    try:
        return json.loads((LAKE / "fund" / f"{sym}.json").read_text())
    except Exception:
        return {}


def screener_query(body=None, refresh=False):
    body = body or {}
    rows, deadline = [], (time.monotonic() + 20 if refresh else None)
    for sym in universe():
        if refresh and time.monotonic() > deadline:
            break
        if refresh:
            try:
                p = LAKE / "fund" / f"{sym}.json"
                if not p.exists() or time.time() - p.stat().st_mtime > 86400:
                    from services.ingestion.pullers.edgar import pull as _edgar_pull
                    _edgar_pull([sym])
            except Exception:
                pass
        closes, f = _closes(sym), (_fund(sym) or {})
        price = round(closes[-1], 2) if closes else None
        chg = round((closes[-1]/closes[-2] - 1)*100, 2) if closes and len(closes) > 1 else None
        rsi = _rsi14(closes) if closes else None
        t6m = (round((closes[-1]/closes[-min(126, len(closes))] - 1)*100, 2)
               if closes and len(closes) > 30 else None)
        eps, inst = (f.get("ttm") or {}).get("eps_diluted"), f.get("instant") or {}
        shares = inst.get("shares_outstanding")
        mc = round(price*shares) if (price is not None and shares) else None
        pe = round(price/eps, 2) if (price is not None and eps) else None
        ni, eq = (f.get("ttm") or {}).get("net_income"), inst.get("equity")
        roe = round(ni/eq*100, 2) if (ni and eq) else None
        rows.append({"sym": sym, "name": f.get("name"), "price": price,
                     "chg_pct_1d": chg, "mkt_cap_usd": mc, "pe_ttm": pe,
                     "roe_pct": roe, "rsi14": rsi, "trend6m_pct": t6m})
    for k in ("market_cap_min", "pe_max", "rsi_min", "rsi_max"):
        v = body.get(k)
        if v in (None, ""):
            continue
        try:
            v = float(v)
        except Exception:
            continue
        fld = {"market_cap_min": "mkt_cap_usd", "pe_max": "pe_ttm",
               "rsi_min": "rsi14", "rsi_max": "rsi14"}[k]
        rows = [r for r in rows if r.get(fld) is not None and
                (r[fld] >= v if k.endswith("_min") else r[fld] <= v)]
    sort = str(body.get("sort") or "mkt_cap_usd")
    rev = str(body.get("dir", "desc")).lower() != "asc"
    rows.sort(key=lambda r: (r.get(sort) is None, -(r.get(sort) or 0) if rev else (r.get(sort) or 0)))
    try:
        lim = int(body.get("limit") or 100)
    except Exception:
        lim = 100
    return {"ok": True, "rows": rows[:max(1, lim)],
            "meta": {"n_universe": len(universe()), "data_gaps": ["dividend_yield"]}}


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


_PROFILES = REPO / "services" / "web" / "company_profiles.json"


def _profiles():
    try:
        return json.loads(_PROFILES.read_text()) or {}
    except Exception:
        return {}


def _profile(sym):
    p = _profiles().get(str(sym))
    return p if isinstance(p, dict) else {}


def rankings():
    groups = {}
    profs = _profiles()
    for sym in set(universe()) | set(profs):
        f = _fund(sym) or {}
        prof = _profile(sym)
        closes = _closes(sym)
        price = round(closes[-1], 2) if closes else None
        chg = round((closes[-1]/closes[-2] - 1)*100, 2) if closes and len(closes) > 1 else None
        for key in (prof.get("sector") or f.get("sector"), prof.get("industry") or f.get("industry")):
            if not key or str(key).strip().lower() == "none":
                continue
            groups.setdefault(str(key), []).append({"sym": sym, "price": price, "chg_pct_1d": chg})
    out = [{"name": k, "n_symbols": len(v), "symbols": v} for k, v in sorted(groups.items())]
    return {"ok": True, "groups": out,
            "meta": {"note": "grouping only where fundamentals carry sector/industry"}}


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
