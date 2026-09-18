"""SEC EDGAR fundamentals puller (keyless XBRL companyfacts). Never raises."""
import datetime as dt, json, logging, os, time
from services._util import PullerError, classify_http_error, retry_get, sanitize_sym

logger = logging.getLogger("worldfin.edgar")
_UA = {"User-Agent": "worldfin research@localhost"}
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
        for h in (((d.get("hits") or {}).get("hits")) or [])[:5]:
            src = h.get("_source") or {}
            ciks = src.get("ciks") or []
            if ciks and any(sym.upper() in str(n).upper() for n in (src.get("display_names") or [])):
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


def _ttm(facts, concepts):
    frames = ((facts.get("frames") or {}).get("us-gaap")) or {}
    for cand in ([concepts] if isinstance(concepts, str) else list(concepts)):
        qf = (frames.get(cand) or {}).get("quarterly") or {}
        pts = sorted(((str(k), float(v)) for k, v in qf.items()
                      if isinstance(v, (int, float)) and v == v), reverse=True)
        if len(pts) >= 4:
            return {"end": pts[0][0], "val": sum(p[1] for p in pts[:4])}
    last = _first(facts, concepts)
    if last and (last.get("fp") == "FY" or str(last.get("end", ""))[:7].isdigit()):
        return {"end": last["end"], "val": last["val"]}
    return None


def _hist_annual(facts, concepts, n=6):
    frames = ((facts.get("frames") or {}).get("us-gaap")) or {}
    for cand in ([concepts] if isinstance(concepts, str) else list(concepts)):
        af = (frames.get(cand) or {}).get("annual") or {}
        pts = sorted(((str(k), float(v)) for k, v in af.items()
                      if isinstance(v, (int, float)) and v == v), reverse=True)[:n]
        if pts:
            return [{"end": k, "val": v} for k, v in reversed(pts)]
    return []


def _compute(facts, sym):
    def t(c):
        r = _ttm(facts, c)
        return r["val"] if r else None

    rev_ttm, ni_ttm = t(_CONCEPTS["revenue"]), t(_CONCEPTS["net_income"])
    eps_ttm, cogs_ttm = t(_CONCEPTS["eps_diluted"]), t(_CONCEPTS["cogs"])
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
                "cogs": cogs_ttm, "op_income": op_ttm, "fcf": fcf},
        "ratios": {k: v for k, v in ratios.items() if v is not None},
        "instant": {"equity": equity, "assets": assets, "liabilities": liabilities,
                    "cash": cash, "debt_total": debt_total,
                    "current_assets": ca, "current_liab": cl,
                    "shares_outstanding": shares},
        "history": {
            "revenue_annual": _hist_annual(facts, _CONCEPTS["revenue"]),
            "net_income_annual": _hist_annual(facts, _CONCEPTS["net_income"]),
            "eps_diluted_annual": _hist_annual(facts, _CONCEPTS["eps_diluted"]),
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
