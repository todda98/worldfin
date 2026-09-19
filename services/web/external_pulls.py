"""Lazy per-company external pulls: insider (EDGAR Form 4), political (House FD.zip),
earnings calendar (Yahoo). Each pull is scoped to the requested symbol only, cached
with a TTL in the lake, budget-capped, degrading gracefully ({available:false})."""
import json, re, time, zipfile
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAKE = REPO / "lake"
_UA = {"User-Agent": "worldfin/1.0 (local research)", "Accept": "*/*"}


def _get(url, timeout=15):
    """HTTP seam -> bytes|None. Browser UA + bounded retries via the shared util."""
    try:
        from services._util import retry_get
        r = retry_get(url, headers={"Accept": "*/*"}, timeout=timeout)
        if getattr(r, "status_code", 200) >= 400:
            return None
        return r.content
    except Exception:
        return None


def _xml_root(raw):
    """Parse XML bytes tolerating stray leading PI/prolog noise; None on failure."""
    try:
        return ET.fromstring(raw)
    except Exception:
        pass
    try:
        s = raw.decode("utf-8", "replace")
        m = re.search(r"<[A-Za-z_]", s)
        if m and m.start() > 0:
            return ET.fromstring(s[m.start():])
    except Exception:
        pass
    return None


def _cache_get(path, ttl):
    try:
        p = Path(path)
        if p.exists():
            d = json.loads(p.read_text())
            if time.time() - float(d.get("pulled_at", 0)) < ttl:
                return {k: v for k, v in d.items() if k != "pulled_at"}
    except Exception:
        pass
    return None


def _cache_set(path, payload):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        p.write_text(json.dumps({"pulled_at": time.time(), **payload}))
    except Exception:
        pass


def _days(s, default=90):
    m = re.fullmatch(r"(\d+)\s*d", str(s or "").strip())
    return int(m.group(1)) if m else default


def _cik(sym):
    try:
        return str((json.loads((LAKE / "fund" / (sym + ".json")).read_text()).get("cik") or ""))
    except Exception:
        return ""


def insider_pull(sym, days=90):
    sym = str(sym).upper()
    cached = _cache_get(LAKE / "insider" / (sym + ".json"), 86400)
    if cached:
        return cached
    cik = _cik(sym)
    if not cik:
        return {"available": False, "reason": "no_cik_in_lake", "sym": sym}
    raw = _get("https://data.sec.gov/submissions/CIK%s.json" % cik.zfill(10))
    if raw is None:
        return {"available": False, "reason": "edgar_unreachable", "sym": sym}
    try:
        rec = json.loads(raw)["filings"]["recent"]
    except Exception:
        return {"available": False, "reason": "edgar_bad_json", "sym": sym}
    now = datetime.now(timezone.utc)
    accs = []
    for i, form in enumerate(rec.get("form", [])):
        if form != "4":
            continue
        try:
            dt = datetime.strptime(rec["filingDate"][i], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if (now - dt).days <= days:
            accs.append((rec["accessionNumber"][i], rec["primaryDocument"][i]))
    txns, errs = [], []
    deadline = time.monotonic() + 20
    for acc, prim in accs[:14]:
        if time.monotonic() > deadline:
            break
        xmlb = _get("https://www.sec.gov/Archives/edgar/data/%s/%s/%s" % (cik.zfill(10), acc.replace("-", ""), prim))
        if xmlb is None:
            errs.append(acc)
            continue
        root = _xml_root(xmlb)
        if root is None:
            errs.append(acc)
            continue
        for t in root.iter("transaction"):
            def g(tag, _t=t):
                e = _t.find(tag)
                return (e.text or "").strip() if e is not None and e.text else None
            try:
                amt = float(g("transactionAmount") or 0) or 0.0
            except Exception:
                amt = 0.0
            txns.append({"officer": g("officerName"), "date": g("transactionDate"),
                         "code": g("transactionCode") or "", "amount_usd": amt})
    buys = sum(t["amount_usd"] for t in txns if t["code"].startswith("M"))
    sells = -sum(t["amount_usd"] for t in txns if t["code"][:1] in ("S", "D") and t["amount_usd"] < 0)
    out = {"available": True, "sym": sym, "window_days": days, "filings": len(accs),
           "transactions": txns[:60],
           "summary": {"buy_usd": round(buys, 2), "sell_usd": round(sells, 2),
                        "net_usd": round(buys - sells, 2)}, "errors": errs}
    _cache_set(LAKE / "insider" / (sym + ".json"), out)
    return out


def insider_screen(min_net_buy=None, days=90):
    from services.web.screener import universe
    cached = _cache_get(LAKE / "screen_insider.json", 6*3600)
    if cached:
        return cached
    rows, partial, deadline = [], False, time.monotonic() + 25
    for sym in universe():
        try:
            d = insider_pull(sym, days)
        except Exception:
            continue
        if not d.get("available"):
            continue
        s = d.get("summary") or {}
        rows.append({"sym": sym, "net_usd": s.get("net_usd"), "filings": d.get("filings")})
        if time.monotonic() > deadline:
            partial = True
            break
    if min_net_buy not in (None, ""):
        try:
            v = float(min_net_buy)
            rows = [r for r in rows if r.get("net_usd") is not None and r["net_usd"] >= v]
        except Exception:
            pass
    rows.sort(key=lambda r: -(r.get("net_usd") or 0))
    out = {"ok": True, "rows": rows, "meta": {"partial": partial, "window_days": days}}
    if not partial:
        _cache_set(LAKE / "screen_insider.json", out)
    return out


def political_pull(sym, days=90):
    sym = str(sym).upper()
    cached = _cache_get(LAKE / "political" / (sym + ".json"), 86400)
    if cached:
        return cached
    have_pypdf = False
    try:
        import pypdf  # noqa: F401
        have_pypdf = True
    except Exception:
        pass
    data = None
    for _year in (datetime.now().year, datetime.now().year - 1):
        raw = _get("https://www.house.gov/sponsored-projects/filings/FD.zip", timeout=25)
        if raw is None:
            continue
        try:
            zf = zipfile.ZipFile(BytesIO(raw))
            xml_name = next((n for n in zf.namelist() if n.lower().endswith(".xml")), None)
            pdfs = [n for n in zf.namelist() if n.lower().endswith(".pdf")]
            root = ET.fromstring(zf.read(xml_name))
            data = {"filings_indexed": sum(1 for _el in root.iter()
                                          if (getattr(_el, "attrib", {}) or {}).get("DocID")),
                    "pdfs": pdfs, "zf": zf}
            break
        except Exception:
            continue
    if data is None:
        return {"available": False, "reason": "house_fd_unreachable", "sym": sym}
    if not have_pypdf:
        return {"available": False, "reason": "pdf_text_unavailable",
                "filings_indexed": data["filings_indexed"], "sym": sym,
                "note": "install pypdf in .venv to enable transaction-level extraction"}
    import pypdf
    cutoff = datetime.now() - timedelta(days=days)
    pat = re.compile(r"(?<![A-Z0-9])%s(?![A-Z0-9])" % sym)
    txns, scanned, deadline, partial = [], 0, time.monotonic() + 25, False
    for name in data["pdfs"]:
        if time.monotonic() > deadline:
            partial = True
            break
        try:
            txt = "\n".join((p.extract_text() or "")
                            for p in pypdf.PdfReader(BytesIO(data["zf"].read(name))))
        except Exception:
            continue
        scanned += 1
        if not pat.search(txt):
            continue
        mdate = re.search(r"Transaction Date[:\s]+(\d{1,2}/\d{1,2}/\d{4})", txt)
        dt = None
        try:
            dt = datetime.strptime(mdate.group(1), "%m/%d/%Y").replace(tzinfo=timezone.utc) if mdate else None
        except Exception:
            pass
        txns.append({"filing": name.rsplit("/", 1)[-1],
                     "transaction_date": dt.strftime("%Y-%m-%d") if dt else None,
                     "in_window": bool(dt and dt >= cutoff), "excerpt": txt[:400]})
    out = {"available": True, "sym": sym, "window_days": days, "scanned_pdfs": scanned,
           "partial": partial, "matches": txns[:25],
           "in_window_count": sum(1 for t in txns if t["in_window"])}
    _cache_set(LAKE / "political" / (sym + ".json"), out)
    return out


def earnings_calendar(symbols=None, days=30):
    from services.web.screener import universe
    syms = ([s.strip().upper() for s in str(symbols).split(",") if s.strip()]
            if symbols else universe())
    events, errs, deadline, partial = [], [], time.monotonic() + 20, False
    now = datetime.now(timezone.utc)
    for sym in syms[:30]:
        cached = _cache_get(LAKE / "calendar" / (sym + ".json"), 6*3600)
        if not cached:
            raw = _get("https://query1.finance.yahoo.com/v1/finance/search?q=%s&quotesCount=1&newsCount=0" % sym)
            try:
                res = (json.loads(raw).get("result") or [{}])
                payload = {"sym": sym, "name": ((res[0].get("quote") or {}).get("shortName")),
                           "event": ((res[0].get("calendarEvents") or [None])[0] or {})}
            except Exception:
                errs.append(sym)
                continue
            _cache_set(LAKE / "calendar" / (sym + ".json"), payload)
            cached = payload
        ev = cached.get("event") or {}
        st = ev.get("startDateTime")
        if not st:
            continue
        dt0 = datetime.fromtimestamp(st, tz=timezone.utc)
        if (dt0 - now).days > days:
            continue
        en = ev.get("endDateTime")
        events.append({"sym": sym, "name": cached.get("name"),
                       "description": ev.get("description") or "Earnings",
                       "start": dt0.strftime("%Y-%m-%d %H:%M"),
                       "end": datetime.fromtimestamp(en, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") if en else None})
        if time.monotonic() > deadline:
            partial = True
            break
    events.sort(key=lambda e: e["start"])
    return {"ok": True, "events": events, "meta": {"window_days": days, "partial": partial, "errors": errs}}
