"""EDGAR fundamentals puller (keyless, reusable).

Resolves each equity's CIK via SEC company_tickers.json (explicit 'cik_str' field),
pulls per-concept XBRL facts (light payloads) with retry/backoff, and merges real
reported figures into lake/fund/{SYM}.json:
  * ttm.eps_diluted   <- latest FY diluted EPS (fallback: most recent point)
  * ttm.revenue / net_income <- latest FY
  * history.eps_diluted_annual <- last ~6 FY points (~5y window for the growth method)
Merges are idempotent and guarded: populated fields are never overwritten, so re-runs
only fill gaps. Commodities/indices/FX/crypto have no EDGAR identity and are skipped.
Usage: python pull_edgar_fundamentals.py [SYM ...]   (default: every equity in the price universe)
"""
import glob, os, sys, json, time
import httpx

H = {"User-Agent": "worldfin research contact@example.com", "Accept-Encoding": "gzip"}
HERE = os.path.dirname(os.path.abspath(__file__))
FUND = os.path.join(HERE, "lake", "fund")


def _concept(cik, tag):
    url = ("https://data.sec.gov/api/xbrl/companyconcept/"
           "CIK%s/us-gaap/%s.json" % (str(cik).zfill(10), tag))
    for i in range(5):
        try:
            r = httpx.get(url, headers=H, timeout=25)
            if r.status_code == 200:
                return json.loads(r.text)
        except Exception:
            pass
        time.sleep(1.0 * (i + 1))
    return None


def _pts(d, fp_only):
    if not d:
        return []
    units = d.get("units") or {}
    arr = (units.get(next(iter(units), "")) or [])
    out = [{"date": x.get("end"), "val": float(x["val"])} for x in arr
           if isinstance(x.get("val"), (int, float)) and ((not fp_only) or x.get("fp") == "FY")]
    return sorted(out, key=lambda z: (z["date"] or ""))


def _cik_map():
    r = httpx.get("https://www.sec.gov/files/company_tickers.json", headers=H, timeout=20)
    m = {}
    for k, v in r.json().items():
        if v.get("ticker"):
            m[v["ticker"]] = str(v.get("cik_str") or "")
    return m


def _price_universe_equities():
    syms = set()
    for f in glob.glob(os.path.join(HERE, "lake", "*.parquet")):
        b = os.path.basename(f)[:-8]
        if "_" in b:
            syms.add(b.split("_", 1)[1].upper())
    return syms


def _pull(sym, cik_map):
    cik = cik_map.get(sym)
    if not cik:
        print("%-6s no EDGAR identity (commodity/index/FX/crypto/foreign)" % sym)
        return
    eps_c = _concept(cik, "EarningsPerShareDiluted")
    rev_c = _concept(cik, "Revenues")
    ni_c  = _concept(cik, "NetIncomeLoss")
    eps_fy, eps_any = _pts(eps_c, True), _pts(eps_c, False)
    latest = (eps_fy[-1]["val"] if eps_fy else (eps_any[-1]["val"] if eps_any else None))

    fp = os.path.join(FUND, sym + ".json")
    doc = {}
    if os.path.exists(fp):
        try:
            doc = json.load(open(fp, encoding="utf-8"))
        except Exception:
            doc = {}
    ttm, hist, ch = doc.get("ttm") or {}, doc.get("history") or {}, []

    if latest and ttm.get("eps_diluted") is None:
        ttm["eps_diluted"] = round(latest, 4); ch.append("eps=%.2f" % latest)
    rv = _pts(rev_c, True)[-1]["val"] if _pts(rev_c, True) else None
    ni = _pts(ni_c, True)[-1]["val"]  if _pts(ni_c, True)  else None
    if rv is not None and ttm.get("revenue") is None:
        ttm["revenue"] = rv; ch.append("rev")
    if ni is not None and ttm.get("net_income") is None:
        ttm["net_income"] = ni; ch.append("ni")
    if len(eps_fy) >= 3 and not hist.get("eps_diluted_annual"):
        hist["eps_diluted_annual"] = eps_fy[-6:]; ch.append("hist%d" % len(eps_fy))

    doc["ttm"], doc["history"] = ttm, hist
    json.dump(doc, open(fp, "w", encoding="utf-8"), ensure_ascii=False)
    print("%-6s %s" % (sym, ",".join(ch) or "NO EPS FACTS (transient/foreign)"))
    time.sleep(0.6)


def main():
    args = [a.upper() for a in sys.argv[1:]]
    targets = sorted(args) if args else sorted(_price_universe_equities())
    cik_map = _cik_map()
    for sym in targets:
        _pull(sym, cik_map)


if __name__ == "__main__":
    main()