"""SEC EDGAR fundamentals puller (keyless XBRL companyfacts). Never raises."""
import datetime as dt, json, logging, os, time
from services._util import PullerError, classify_http_error, retry_get, sanitize_sym

logger = logging.getLogger("worldfin.edgar")
# SEC rejects User-Agents without a contact email (HTTP 403); keep one so the
# official ticker->CIK map stays reachable.
_UA = {"User-Agent": "WorldFin Research worldfin@example.com"}
_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{}.json"
_EFTS_URL = ("https://efts.sec.gov/LATEST/search-index?q=%22{sym}%22&forms=10-K")


def _fund_dir():
    d = os.environ.get("WORLDFIN_FUND")
    if not d:
        try:
            from services.lake_db import LAKE as _LD
            d = os.path.join(_LD, "fund")
        except Exception:
            d = os.path.join(os.getcwd(), "lake", "fund")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def _load_cik_cache():
    try:
        with open(os.path.join(_fund_dir(), "_cik.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _save_cik_cache(d):
    p = os.path.join(_fund_dir(), "_cik.json")
    try:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh)
        os.replace(tmp, p)
    except Exception:
        pass


def _tickers_map():
    cache = _load_cik_cache()
    full = cache.get("_full") or {}
    if full.get("map") and time.time() - float(full.get("ts", 0)) < 30 * 86400:
        return full["map"]
    try:
        data = retry_get(_TICKERS_URL, headers=_UA, timeout=20, retries=3).json()
        m = {str(r["ticker"]).upper(): int(r["cik_str"]) for r in data.values()}
        cache["_full"] = {"ts": time.time(), "map": m}
        _save_cik_cache(cache)
        return m
    except Exception as e:
        logger.warning("company_tickers.json unavailable (%s)", type(e).__name__)
        return None


def _efts_resolve(sym):
    try:
        d = retry_get(_EFTS_URL.format(sym=sym), headers=_UA, timeout=20, retries=1).json()
        symu = str(sym).upper()
        hits = (((d.get("hits") or {}).get("hits")) or [])[:8]
        paren = __import__("re").compile(r"\(([A-Z0-9.\-=^]+)\)")
        # 1) exact exchange-ticker match: display names carry the ticker in parens
        for h in hits:
            src = h.get("_source") or {}
            ciks = [c for c in (src.get("ciks") or []) if str(c).isdigit()]
            tickers = set()
            for nm in (src.get("display_names") or []):
                for tok in paren.findall(str(nm)):
                    tickers.add(tok.upper())
            if ciks and symu in tickers:
                return int(ciks[0])
        # 2) word-boundary name match, only for symbols long enough to be unambiguous
        if len(symu) >= 4:
            pat = __import__("re").compile(r"(?<![A-Z0-9])" + __import__("re").escape(symu) + r"(?![A-Z0-9])")
            for h in hits:
                src = h.get("_source") or {}
                ciks = [c for c in (src.get("ciks") or []) if str(c).isdigit()]
                if ciks and any(pat.search(str(n)) for n in (src.get("display_names") or [])):
                    return int(ciks[0])
        return None
    except Exception as e:
        logger.warning("efts resolve %s failed (%s)", sym, type(e).__name__)
        return None


def _resolve_cik(sym):
    cache = _load_cik_cache()
    if cache.get(sym):
        return int(cache[sym])
    cik = (_tickers_map() or {}).get(sym) or _efts_resolve(sym)
    if cik:
        cache[sym] = int(cik)
        _save_cik_cache(cache)
    return cik


def _facts(cik):
    url = _FACTS_URL.format(str(int(cik)).zfill(10))
    return retry_get(url, headers=_UA, timeout=30, retries=2).json()


_CONCEPTS = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"],
    "net_income": ["NetIncomeLoss"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "cogs": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfSales"],
    "op_income": ["OperatingIncomeLoss"],
    "rd": ["ResearchAndDevelopmentExpense", "ResearchAndDevelopment"],
    "sga": ["SellingGeneralAndAdministrativeExpense", "SellingGeneralAndAdministrative"],
    "cfo": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment"],
}


def _first(facts, concepts):
    best = None
    for cand in ([concepts] if isinstance(concepts, str) else list(concepts)):
        node = ((facts.get("facts") or {}).get("us-gaap") or {}).get(cand) or {}
        for lst in (node.get("units") or {}).values():
            for o in lst or []:
                v = o.get("val")
                if isinstance(v, (int, float)) and v == v:
                    end = str(o.get("end", ""))
                    if len(end) >= 7 and (best is None or end > best[0]):
                        best = (end, float(v), o.get("fp"))
    return None if best is None else {"end": best[0], "val": best[1], "fp": best[2]}


_QF = __import__("re").compile(r"CY(\d{4})Q([1-4])")
_FYF = __import__("re").compile(r"^CY(\d{4})$")


def _shift_date(yyyymmdd, days):
    try:
        d = dt.datetime.strptime(str(yyyymmdd)[:10], "%Y-%m-%d") + dt.timedelta(days=days)
        return d.strftime("%Y-%m-%d")
    except Exception:
        return "0000-00-00"


def _obs_list(facts, concepts):
    """Per-period observations for the first candidate concept that yields data.

    The companyfacts endpoint exposes raw per-filing observations under
    facts.us-gaap.<concept>.units.<unit> (no pre-aggregated 'frames'), so periods are
    reconstructed from each observation's calendar-scoped `frame` tag, falling back to
    its fiscal-period (`fp`) field. Records sharing a period-end are deduped keeping the
    framed (calendar-quarter) value; result is sorted by end desc."""
    cands = []
    for cand in ([concepts] if isinstance(concepts, str) else list(concepts)):
        node = ((facts.get("facts") or {}).get("us-gaap") or {}).get(cand) or {}
        recs = []
        for lst in (node.get("units") or {}).values():
            for o in lst or []:
                v = o.get("val")
                end = str(o.get("end", ""))
                if not isinstance(v, (int, float)) or v != v or len(end) < 7:
                    continue
                frame = o.get("frame") or ""
                mq = _QF.search(frame)
                mf = _FYF.match(frame)
                if mq:
                    ptype, year, q = "Q", int(mq.group(1)), int(mq.group(2))
                elif mf:
                    ptype, year, q = "FY", int(mf.group(1)), None
                else:
                    fp = o.get("fp") or ""
                    if fp in ("Q1", "Q2", "Q3"):
                        ptype, year, q = "Q", int(end[:4]), int(fp[1])
                    elif fp == "FY" or o.get("form") == "10-K":
                        ptype, year, q = "FY", int(end[:4]), None
                    else:
                        continue
                recs.append({"val": float(v), "end": end, "ptype": ptype,
                             "year": year, "q": q, "framed": bool(frame)})
        if not recs:
            continue
        best = {}
        for r in recs:  # dedupe by (period-type, period-end); prefer the framed value
            key = (r["ptype"], r["end"])
            cur = best.get(key)
            if cur is None or (not cur["framed"] and r["framed"]):
                best[key] = r
        cands.append([best[k] for k in sorted(best, key=lambda k: best[k]["end"], reverse=True)])
    # legacy concept tags must not shadow the live ones; prefer most recent period-end
    return max(cands, key=lambda l: (l[0]["end"], len(l))) if cands else []


def _ttm(facts, concepts, anchor_end=None):
    obs = _obs_list(facts, concepts)
    quarters = [r for r in obs if r["ptype"] == "Q"]
    win = None
    if anchor_end:
        lo = _shift_date(anchor_end, -365)
        cand = [r for r in quarters if lo <= r["end"] <= str(anchor_end)]
        if len(cand) >= 2:
            win = sorted(cand, key=lambda r: r["end"], reverse=True)[:4]
    if win is None and len(quarters) >= 2:
        win = quarters[:4]
    if win:
        return {"end": win[0]["end"], "val": sum(r["val"] for r in win)}
    fy = [r for r in obs if r["ptype"] == "FY"]
    if fy:  # no quarterly scope available -> latest annual as a coarse proxy
        return {"end": fy[0]["end"], "val": fy[0]["val"]}
    last = _first(facts, concepts)
    if last:
        return {"end": last["end"], "val": last["val"]}
    return None


def _hist_annual(facts, concepts, n=6):
    obs = [r for r in _obs_list(facts, concepts) if r["ptype"] == "FY"]
    by_year = {}
    for r in obs:  # latest filing per fiscal year (obs already sorted end desc)
        by_year.setdefault(r["year"], r)
    out = [{"end": p["end"], "val": p["val"]} for p in (by_year[y] for y in sorted(by_year))][-n:]
    if not out:
        s2 = {}
        [s2.__setitem__(r2["year"], s2.get(r2["year"], 0.0) + r2["val"]) for r2 in _obs_list(facts, concepts) if r2["ptype"] == "Q" and r2.get("q")]
        out = [{"end": "%d-12-31" % y, "val": round(v, 2), "derived": True} for y, v in sorted(s2.items())][-n:]
    return out


def _compute(facts, sym):
    anchor = None
    for c in (_CONCEPTS["revenue"], _CONCEPTS["net_income"], _CONCEPTS["cogs"], _CONCEPTS["op_income"]):
        ends = [r["end"] for r in _obs_list(facts, c) if r["ptype"] == "Q"]
        if ends:
            anchor = max(ends) if anchor is None else max(anchor, ends[0])
    def t(c):
        r = _ttm(facts, c, anchor)
        return r["val"] if r else None

    rev_ttm, ni_ttm = t(_CONCEPTS["revenue"]), t(_CONCEPTS["net_income"])
    eps_ttm, cogs_ttm = t(_CONCEPTS["eps_diluted"]), t(_CONCEPTS["cogs"])
    rd_ttm, sga_ttm = t(_CONCEPTS["rd"]), t(_CONCEPTS["sga"])
    op_ttm, cfo_ttm, capex_ttm = (t(_CONCEPTS["op_income"]), t(_CONCEPTS["cfo"]),
                                      t(_CONCEPTS["capex"]))

    def inst(concepts):
        r = _first(facts, concepts)
        return r["val"] if r else None

    equity = inst(["StockholdersEquity", "CommonStockEquity"])
    assets = inst(["Assets"])
    liabilities = inst(["Liabilities"])
    cash = inst(["CashAndCashEquivalentsAtCarryingValue",
                  "CashCashEquivalentsAndShortTermInvestments"])
    debt_lt = inst(["LongTermDebtNoncurrent", "LongTermDebt"])
    debt_st = inst(["LongTermDebtCurrent", "ShortTermBorrowings", "CommercialPaper"])
    ca, cl = inst(["AssetsCurrent"]), inst(["LiabilitiesCurrent"])
    shares = inst(["CommonStockSharesOutstanding", "EntityCapitalStockSharesOutstanding"])

    def ratio(num, den, pct=False):
        if num is None or not den:
            return None
        return round(num / den * (100.0 if pct else 1.0), 2)

    debt_total = None
    if debt_lt is not None and debt_st is not None:
        debt_total = debt_lt + debt_st
    elif debt_lt is not None or debt_st is not None:
        debt_total = debt_lt if debt_lt is not None else debt_st

    gm_num = (rev_ttm - cogs_ttm) if (rev_ttm is not None and cogs_ttm is not None) else None
    ratios = {
        "gross_margin_pct": ratio(gm_num, rev_ttm, True),
        "net_margin_pct": ratio(ni_ttm, rev_ttm, True),
        "op_margin_pct": ratio(op_ttm, rev_ttm, True),
        "debt_to_equity": ratio(debt_total, equity),
        "current_ratio": ratio(ca, cl),
        "roe_pct": ratio(ni_ttm, equity, True),
    }
    fcf = None
    if cfo_ttm is not None and capex_ttm is not None:
        fcf = round(cfo_ttm - capex_ttm, 0)

    return {
        "sym": sym,
        "name": facts.get("entityName"),
        "cik": facts.get("cik"),
        "pulled_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "ttm": {"revenue": rev_ttm, "net_income": ni_ttm, "eps_diluted": eps_ttm,
                "cogs": cogs_ttm, "op_income": op_ttm, "rd": rd_ttm, "sga": sga_ttm,
                "fcf": fcf},
        "ratios": {k: v for k, v in ratios.items() if v is not None},
        "instant": {"equity": equity, "assets": assets, "liabilities": liabilities,
                    "cash": cash, "debt_total": debt_total,
                    "current_assets": ca, "current_liab": cl,
                    "shares_outstanding": shares},
        "history": {
            "revenue_annual": _hist_annual(facts, _CONCEPTS["revenue"]),
            "net_income_annual": _hist_annual(facts, _CONCEPTS["net_income"]),
            "eps_diluted_annual": _hist_annual(facts, _CONCEPTS["eps_diluted"]),
            "cogs_annual": _hist_annual(facts, _CONCEPTS["cogs"]),
            "op_income_annual": _hist_annual(facts, _CONCEPTS["op_income"]),
            "rd_annual": _hist_annual(facts, _CONCEPTS["rd"]),
            "sga_annual": _hist_annual(facts, _CONCEPTS["sga"]),
            "cfo_annual": _hist_annual(facts, _CONCEPTS["cfo"]),
            "capex_annual": _hist_annual(facts, _CONCEPTS["capex"]),
                    },
    }


def pull(symbols):
    """Fetch EDGAR fundamentals for equities. Returns [(sym, status, rows)]."""
    out = []
    for raw in symbols:
        sym = sanitize_sym(raw) or str(raw).upper()
        try:
            cik = _resolve_cik(sym)
            if not cik:
                out.append((sym, "not_found", 0))
                continue
            payload = _compute(_facts(cik), sym)
            p = os.path.join(_fund_dir(), sym + ".json")
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            os.replace(tmp, p)
            out.append((sym, "ok", 1))
        except PullerError as e:
            out.append((sym, getattr(e, "reason", None) or type(e).__name__, 0))
        except Exception as e:
            err = classify_http_error(e)
            out.append((sym, getattr(err, "reason", None) or type(e).__name__, 0))
    return out
