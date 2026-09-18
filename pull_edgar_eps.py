"""EDGAR fundamentals puller (keyless).

Fills lake/fund/{SYM}.json ttm.eps_diluted / revenue / net_income from SEC EDGAR
companyfacts XBRL for every ticker in _cik.json. Real reported figures only;
never invents numbers, never overwrites an already-populated field (idempotent).
"""
import json, os, time
import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
FUND = os.path.join(HERE, "lake", "fund")
CIK  = os.path.join(FUND, "_cik.json")
H = {"User-Agent": "worldfin research contact@example.com", "Accept-Encoding": "gzip"}


def _latest(facts, tag):
    e = (facts.get("us-gaap") or {}).get(tag)
    if not e:
        return None
    units = e.get("units") or {}
    arr = (units.get(next(iter(units), "")) or [])
    ann = [x for x in arr if x.get("fp") == "FY" and isinstance(x.get("val"), (int, float))]
    pick = (ann[-1] if ann else (arr[-1] if arr else None))
    return (pick or {}).get("val")


def main():
    cik = json.load(open(CIK, encoding="utf-8"))
    print("%-6s %-5s %-12s" % ("SYM", "HTTP", "EPS_FY"))
    for sym, c in sorted(cik.items()):
        try:
            r = httpx.get("https://data.sec.gov/api/xbrl/companyfacts/CIK%s.json" % str(c).zfill(10),
                          headers=H, timeout=25)
            facts = (r.json().get("facts") if r.status_code == 200 else None)
        except Exception as e:
            print("%-6s %-5s %-12s" % (sym, "ERR", type(e).__name__))
            continue
        epsv = _latest(facts, "EarningsPerShareDiluted")
        rev  = _latest(facts, "Revenues")
        ni   = _latest(facts, "NetIncomeLoss")
        fp = os.path.join(FUND, sym.upper() + ".json")
        doc = {}
        if os.path.exists(fp):
            try:
                doc = json.load(open(fp, encoding="utf-8"))
            except Exception:
                doc = {}
        ttm = doc.get("ttm") or {}
        for k, v in (("eps_diluted", epsv), ("revenue", rev), ("net_income", ni)):
            if v is not None and ttm.get(k) is None:
                ttm[k] = v
        doc["ttm"] = ttm
        json.dump(doc, open(fp, "w", encoding="utf-8"), ensure_ascii=False)
        print("%-6s %-5s %-12s" % (sym, r.status_code, ("" if epsv is None else round(epsv, 4))))
        time.sleep(0.4)


if __name__ == "__main__":
    main()
