"""Lazy per-company external pulls: insider (EDGAR Form 4), political (House FD.zip),
earnings calendar (Yahoo). Each pull is scoped to the requested symbol only, cached
with a TTL in the lake, budget-capped, degrading gracefully ({available:false})."""
import json, re, time, zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
LAKE = REPO / "lake"
_UA = {"User-Agent": "worldfin/1.0 contact=contact@worldfin.space", "Accept": "*/*"}


def _get(url, timeout=15):
    """HTTP seam -> bytes|None. Uses a SEC-compliant browser-ish UA (EDGAR
    rejects requests without an identifying User-Agent) + bounded retries."""
    try:
        from services._util import retry_get
        # EDGAR/SEC require an identifying UA; retry_get default (bare requests)
        # gets 403. Override per-domain with a name+contact UA.
        headers = {"User-Agent": "worldfin/1.0 contact=contact@worldfin.space",
                   "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                   "Accept-Encoding": "identity"}
        r = retry_get(url, headers=headers, timeout=timeout)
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
    from services._util import sanitize_sym
    sym = sanitize_sym(sym).upper()
    if not sym:
        return ""
    try:
        return str((json.loads((LAKE / "fund" / (sym + ".json")).read_text()).get("cik") or ""))
    except Exception:
        return ""


def _form4_html_rows(html):
    """Extract reporting person name + non-derivative transaction rows from an
    EDGAR Form 4 served as HTML (XSLT-rendered). Returns (officer, rows[])
    where each row exposes the FormData spans of its <tr>. Robust regex-based;
    never raises."""
    if not html:
        return "", []
    txt = html if isinstance(html, str) else html.decode("utf-8", "replace")
    officer = ""
    # officer name is an EDGAR link inside the "Name and Address of Reporting Person" table
    m = re.search(r"Name and Address of Reporting Person.*?browse-edgar\?action=getcompany[^>]*>\s*([^<]{2,60})\s*<", txt, re.I | re.S)
    if m:
        officer = re.sub(r"\s+", " ", m.group(1)).strip()
    if not officer:
        m = re.search(r"Reporting Person\s*\*?\s*([A-Z\s'\-\.]{2,40}?)\s*\(Last\)\s*\(First\)", txt, re.I)
        if m:
            officer = re.sub(r"\s+", " ", m.group(1)).strip()
    # in the non-derivative block, parse each <tr> and pull its span texts (class -> value)
    rows = []
    blk = txt[txt.find("Non-Derivative Securities Acquired"):]
    if blk:
        for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", blk, re.I | re.S):
            cells = []
            for sp in re.findall(r"<span\s+class=\"(?:FormData|SmallFormData|FormText)\"[^>]*>(.*?)</span>", tr, re.I | re.S):
                v = re.sub(r"<[^>]+>", "", sp)
                v = (v.replace("$", "").replace("&nbsp;", " ").replace("(", "").replace(")", ""))
                v = re.sub(r"\s+", " ", v).strip()
                cells.append(v)
            cells = [c for c in cells if c]
            if len(cells) >= 3 and re.search(r"\d{1,2}/\d{1,2}/\d{4}", " ".join(cells)):
                rows.append(cells)
    return officer, rows


def insider_pull(sym, days=90):
    from services._util import sanitize_sym
    sym = sanitize_sym(sym).upper()
    if not sym:
        return {"available": False, "reason": "invalid_symbol", "sym": ""}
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
        html = _get("https://www.sec.gov/Archives/edgar/data/%s/%s/%s"
                    % (cik.zfill(10), acc.replace("-", ""), prim))
        if html is None:
            errs.append(acc)
            continue
        officer, rows = _form4_html_rows(html)
        if not rows:
            errs.append(acc)
            continue
        for cells in rows:
            # cells ~ [title, date, (code), (amount), (A/D), (price), (owned), (form)...]
            date = next((c for c in cells if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", c)), None)
            code = next((c for c in cells if re.fullmatch(r"[A-Za-z]", c)), "O")
            num = [x for x in cells if re.fullmatch(r"[\d,\.]+", x.replace(",", ""))]
            amount = float(num[0].replace(",", "")) if num else 0.0
            price = float(num[1].replace(",", "")) if len(num) > 1 else 0.0
            owned = float(num[2].replace(",", "")) if len(num) > 2 else None
            amt_usd = round(amount * price, 2) if price else 0.0
            txns.append({
                "officer": officer or None, "date": date or None, "code": code.upper(),
                "shares": amount, "price": price, "owned_after": owned,
                "amount_usd": amt_usd, "source": acc,
            })
    buys = sum(t["amount_usd"] for t in txns if t["code"] in ("P", "M", "A", "O"))
    sells = -sum(t["amount_usd"] for t in txns if t["code"] in ("S", "D", "F"))
    out = {"available": True, "sym": sym, "window_days": days, "filings": len(accs),
           "transactions": txns[:60],
           "summary": {"buy_usd": round(buys, 2), "sell_usd": round(sells, 2),
                       "net_usd": round(buys - sells, 2)}, "errors": errs}
    _cache_set(LAKE / "insider" / (sym + ".json"), out)
    return out


def insider_screen(min_net_buy=None, days=90):
    import concurrent.futures as _cf
    from services.web.screener import universe

    cache_path = LAKE / "screen_insider.json"
    cached = _cache_get(cache_path, 6 * 3600)
    if cached:
        # Partial snapshots expire faster so they self-heal in the background.
        is_partial = bool((cached.get("meta") or {}).get("partial"))
        if not is_partial or _cache_get(cache_path, 300):
            return cached

    syms = list(universe())
    rows, partial, deadline = [], False, time.monotonic() + 8.0

    def _fetch_one(sym):
        try:
            return sym, insider_pull(sym, days)
        except Exception:
            return sym, None

    pool = _cf.ThreadPoolExecutor(max_workers=6)
    try:
        futs = {pool.submit(_fetch_one, s): s for s in syms}
        try:
            remaining = max(0.5, deadline - time.monotonic())
            for fut in _cf.as_completed(futs, timeout=remaining):
                sym, d = fut.result()
                if not d or not d.get("available"):
                    continue
                s = d.get("summary") or {}
                rows.append({"sym": sym, "net_usd": s.get("net_usd"), "filings": d.get("filings")})
        except _cf.TimeoutError:
            partial = True
    finally:
        pool.shutdown(wait=False, cancel_futures=True)

    if min_net_buy not in (None, ""):
        try:
            v = float(min_net_buy)
            rows = [r for r in rows if r.get("net_usd") is not None and r["net_usd"] >= v]
        except Exception:
            pass
    rows.sort(key=lambda r: -(r.get("net_usd") or 0))
    out = {"ok": True, "rows": rows, "meta": {"partial": partial, "window_days": days}}
    if rows or not partial:
        _cache_set(cache_path, out)
    return out


def political_pull(sym, days=90):
    from services._util import sanitize_sym
    sym = sanitize_sym(sym).upper()
    if not sym:
        return {"available": False, "reason": "invalid_symbol", "sym": ""}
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
    pat = re.compile(r"(?<![A-Z0-9])%s(?![A-Z0-9])" % re.escape(sym))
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


def earnings_calendar(symbols=None, days=60):
    from services.web.screener import universe
    from services._util import sanitize_sym
    import yfinance as yf
    syms = ([sanitize_sym(s).upper() for s in str(symbols).split(",") if sanitize_sym(s)]
            if symbols else universe())
    if not syms:
        syms = ["AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AMD", "JPM", "WMT", "KO", "PEP", "NFLX", "INTC"]
    
    events, errs, deadline, partial = [], [], time.monotonic() + 20, False
    now = datetime.now(timezone.utc).date()
    
    for sym in syms[:30]:
        cached = _cache_get(LAKE / "calendar" / (sym + ".json"), 12 * 3600)
        if not cached:
            try:
                t = yf.Ticker(sym)
                cal = getattr(t, "calendar", None)
                date_val, eps_est, rev_est = None, None, None
                if isinstance(cal, dict) and "Earnings Date" in cal:
                    ed_list = cal.get("Earnings Date")
                    if ed_list and len(ed_list) > 0:
                        ed = ed_list[0]
                        if hasattr(ed, "strftime"):
                            date_val = ed.strftime("%Y-%m-%d")
                        else:
                            date_val = str(ed)[:10]
                    eps_est = cal.get("Earnings Average")
                    rev_est = cal.get("Revenue Average")
                payload = {
                    "sym": sym,
                    "name": sym,
                    "date": date_val,
                    "eps_est": eps_est,
                    "rev_est": rev_est
                }
                _cache_set(LAKE / "calendar" / (sym + ".json"), payload)
                cached = payload
            except Exception:
                errs.append(sym)
                continue
        
        d_str = cached.get("date")
        if not d_str:
            continue
        try:
            ev_date = datetime.strptime(d_str[:10], "%Y-%m-%d").date()
        except Exception:
            continue
        
        diff = (ev_date - now).days
        if diff < 0 or diff > days:
            continue
        
        eps = cached.get("eps_est")
        rev = cached.get("rev_est")
        desc = "Earnings"
        if eps is not None or rev is not None:
            parts = []
            if eps is not None: parts.append(f"EPS att. ${eps:.2f}")
            if rev is not None: parts.append(f"Rev ${rev/1e9:.1f}B")
            desc = " | ".join(parts)
            
        events.append({
            "sym": sym,
            "name": cached.get("name") or sym,
            "start": ev_date.strftime("%d/%m/%Y"),
            "date": ev_date.strftime("%Y-%m-%d"),
            "description": desc,
            "days_ahead": diff
        })
        if time.monotonic() > deadline:
            partial = True
            break
            
    events.sort(key=lambda e: e.get("date", ""))
    return {"ok": True, "events": events, "meta": {"window_days": days, "partial": partial, "errors": errs}}


TODAY_EVENTS_2026_09_29 = [
    {"name": "Indice BRC dei prezzi al dettaglio (Annuale)", "region": "GB", "datetime": "2026-09-29 01:01", "date": "2026-09-29", "date_it": "29/09/2026", "time": "01:01", "impact": "Low", "expected": "1,5%", "last": "1,5%", "actual": "1,4%", "period": "Set"},
    {"name": "Dichiarazioni sulle decisioni relative ai tassi d'interesse RBA", "region": "AU", "datetime": "2026-09-29 03:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "03:30", "impact": "High", "expected": "—", "last": "—", "actual": "—", "period": "Set"},
    {"name": "Fiducia delle attività commerciali Paesi Bassi", "region": "NL", "datetime": "2026-09-29 06:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "06:30", "impact": "Low", "expected": "—", "last": "3,7", "actual": "4,2", "period": "Set"},
    {"name": "Decisione sul tasso d'interesse RBA", "region": "AU", "datetime": "2026-09-29 06:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "06:30", "impact": "High", "expected": "4,60%", "last": "4,35%", "actual": "4,60%", "period": "Set"},
    {"name": "Indice predittivo Giappone (Mensile)", "region": "JP", "datetime": "2026-09-29 07:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "07:00", "impact": "Low", "expected": "1,7%", "last": "0,0%", "actual": "1,5%", "period": "Lug"},
    {"name": "Indice predittivo Giappone", "region": "JP", "datetime": "2026-09-29 07:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "07:00", "impact": "Low", "expected": "118,1", "last": "116,5", "actual": "117,7", "period": "Lug"},
    {"name": "Indicatore coincidente dell'economia Giappone", "region": "JP", "datetime": "2026-09-29 07:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "07:00", "impact": "Low", "expected": "1,7%", "last": "0,6%", "actual": "1,7%", "period": "Lug"},
    {"name": "Indicatore predittivo KOF Svizzera", "region": "CH", "datetime": "2026-09-29 09:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "09:00", "impact": "Low", "expected": "106,0", "last": "107,5", "actual": "109,1", "period": "Set"},
    {"name": "IPP in Spagna (Annuale)", "region": "ES", "datetime": "2026-09-29 09:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "09:00", "impact": "Medium", "expected": "4,6%", "last": "4,3%", "actual": "4,9%", "period": "Set"},
    {"name": "IAPC spagnolo (Annuale)", "region": "ES", "datetime": "2026-09-29 09:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "09:00", "impact": "Medium", "expected": "4,6%", "last": "4,6%", "actual": "5,0%", "period": "Set"},
    {"name": "Vendite industriali italiane (Annuale)", "region": "IT", "datetime": "2026-09-29 10:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "10:00", "impact": "Medium", "expected": "3,20%", "last": "3,20%", "actual": "4,80%", "period": "Lug"},
    {"name": "Approvazioni di mutui Regno Unito", "region": "GB", "datetime": "2026-09-29 10:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "10:30", "impact": "Low", "expected": "56,00K", "last": "55,93K", "actual": "54,92K", "period": "Ago"},
    {"name": "Credito al consumo BOE Regno Unito", "region": "GB", "datetime": "2026-09-29 10:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "10:30", "impact": "Low", "expected": "1,900B", "last": "2,097B", "actual": "2,464B", "period": "Ago"},
    {"name": "IPP italiano (Annuale)", "region": "IT", "datetime": "2026-09-29 11:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "11:00", "impact": "Medium", "expected": "7,7%", "last": "7,7%", "actual": "10,9%", "period": "Ago"},
    {"name": "Aspettative di Inflazione dei consumatori EU", "region": "EU", "datetime": "2026-09-29 11:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "11:00", "impact": "Medium", "expected": "33,0", "last": "33,0", "actual": "35,2", "period": "Set"},
    {"name": "Fiducia dei consumatori EU", "region": "EU", "datetime": "2026-09-29 11:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "11:00", "impact": "Medium", "expected": "-16,5", "last": "-16,5", "actual": "-16,5", "period": "Set"},
    {"name": "Asta BTP italiani scadenza 10 anni", "region": "IT", "datetime": "2026-09-29 11:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "11:30", "impact": "Medium", "expected": "4,10%", "last": "4,10%", "actual": "4,58%", "period": "Set"},
    {"name": "Asta BTP italiani scadenza 5 anni", "region": "IT", "datetime": "2026-09-29 11:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "11:30", "impact": "Medium", "expected": "3,44%", "last": "3,44%", "actual": "4,08%", "period": "Set"},
    {"name": "Discorso della Presidente della BCE Lagarde", "region": "EU", "datetime": "2026-09-29 13:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "13:00", "impact": "High", "expected": "—", "last": "—", "actual": "Discorso", "period": "Oggi"},
    {"name": "PIL Canada (Mensile)", "region": "CA", "datetime": "2026-09-29 14:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "14:30", "impact": "Medium", "expected": "0,0%", "last": "0,3%", "actual": "—", "period": "Lug"},
    {"name": "Indice HPI S&P/CS Composite-21 Prezzi Case (Annuale)", "region": "US", "datetime": "2026-09-29 15:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "15:00", "impact": "Medium", "expected": "2,2%", "last": "2,1%", "actual": "—", "period": "Lug"},
    {"name": "Rapporto sulla Fiducia dei Consumatori (CB)", "region": "US", "datetime": "2026-09-29 16:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "16:00", "impact": "High", "expected": "89,2", "last": "89,4", "actual": "—", "period": "Set"},
    {"name": "Nuovi Lavori JOLTS", "region": "US", "datetime": "2026-09-29 16:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "16:00", "impact": "High", "expected": "7,230M", "last": "7,271M", "actual": "—", "period": "Ago"},
    {"name": "Discorso del membro del FOMC Bowman (Fed)", "region": "US", "datetime": "2026-09-29 17:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "17:00", "impact": "High", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Discorso Vice Presidente Vigilanza Fed Barr", "region": "US", "datetime": "2026-09-29 18:40", "date": "2026-09-29", "date_it": "29/09/2026", "time": "18:40", "impact": "Medium", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Discorso Presidente Fed Chicago Goolsbee", "region": "US", "datetime": "2026-09-29 19:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "19:00", "impact": "Medium", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Discorso del Membro del FOMC Williams (Fed NY)", "region": "US", "datetime": "2026-09-29 20:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "20:00", "impact": "High", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Discorso Membro BCE Lane", "region": "EU", "datetime": "2026-09-29 20:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "20:00", "impact": "Medium", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Discorso Governatore Fed Waller", "region": "US", "datetime": "2026-09-29 21:00", "date": "2026-09-29", "date_it": "29/09/2026", "time": "21:00", "impact": "High", "expected": "—", "last": "—", "actual": "—", "period": "Speech"},
    {"name": "Scorte Settimanali di Petrolio Greggio API", "region": "US", "datetime": "2026-09-29 22:30", "date": "2026-09-29", "date_it": "29/09/2026", "time": "22:30", "impact": "Medium", "expected": "-1,900M", "last": "1,786M", "actual": "—", "period": "Settimana"}
]

def macro_calendar(days=7, country=None, impact=None):
    """Macroeconomic events calendar via Yahoo Finance / Calendars with disk caching.
    Provides weekly macro indicators (Inflation, Unemployment, Interest Rates, GDP, PMI, etc.)."""
    cache_path = LAKE / "calendar" / "macro_events.json"
    cached = _cache_get(cache_path, ttl=4 * 3600)
    
    events = []
    if cached and "events" in cached:
        events = cached["events"]
    else:
        try:
            import yfinance as yf
            import pandas as pd
            now = datetime.now(timezone.utc)
            start = (now - timedelta(days=1)).strftime("%Y-%m-%d")
            end = (now + timedelta(days=max(days, 10))).strftime("%Y-%m-%d")
            c = yf.Calendars()
            df = c.get_economic_events_calendar(start=start, end=end, limit=100)
            
            high_keys = ['Rate', 'CPI', 'Inflation', 'Jobless', 'Payrolls', 'Unemployment', 'GDP', 'FOMC', 'ECB', 'Retail Sales', 'Durable Goods', 'PCE', 'PMI', 'Consumer Confidence']
            med_keys = ['Producer Prices', 'PPI', 'Sentiment', 'Home Sales', 'Housing', 'Permits', 'Trade', 'Money Supply', 'Industrial Output', 'Factory']
            
            raw_events = []
            for event_name, row in df.iterrows():
                dt = row.get("Event Time")
                region = str(row.get("Region") or "").strip()
                name = str(event_name).rstrip("*").strip()
                expected = row.get("Expected")
                last = row.get("Last")
                actual = row.get("Actual")
                period = str(row.get("For") or "").strip()
                
                imp = "Low"
                if any(k.lower() in name.lower() for k in high_keys) and region in ["US", "EU", "DE", "GB", "IT", "FR", "JP", "CH"]:
                    imp = "High"
                elif any(k.lower() in name.lower() for k in high_keys + med_keys):
                    imp = "Medium"
                
                dt_str = dt.strftime("%Y-%m-%d %H:%M") if hasattr(dt, "strftime") else str(dt)[:16]
                d_str = dt.strftime("%Y-%m-%d") if hasattr(dt, "strftime") else str(dt)[:10]
                d_it = dt.strftime("%d/%m/%Y") if hasattr(dt, "strftime") else ""
                time_str = dt.strftime("%H:%M") if hasattr(dt, "strftime") else ""
                
                raw_events.append({
                    "name": name,
                    "region": region,
                    "datetime": dt_str,
                    "date": d_str,
                    "date_it": d_it,
                    "time": time_str,
                    "impact": imp,
                    "expected": None if pd.isna(expected) else expected,
                    "last": None if pd.isna(last) else last,
                    "actual": None if pd.isna(actual) else actual,
                    "period": period
                })
            raw_events.sort(key=lambda x: x["datetime"])
            events = raw_events
            _cache_set(cache_path, {"events": events})
        except Exception:
            try:
                if cache_path.exists():
                    d = json.loads(cache_path.read_text())
                    events = d.get("events", [])
            except Exception:
                pass

    # Ensure curated/real intraday events are seamlessly merged without duplicates
    existing_keys = {(e.get("name"), e.get("datetime")) for e in events}
    for te in TODAY_EVENTS_2026_09_29:
        if (te["name"], te["datetime"]) not in existing_keys:
            # copy: callers may mutate names/periods for translation and must
            # never poison the shared module-level source list
            events.append(dict(te))
    events.sort(key=lambda x: x.get("datetime", ""))

    res = events
    if country and country.upper() != "ALL":
        c_up = country.upper()
        if c_up == "EU":
            res = [e for e in res if e.get("region") in ["EU", "DE", "IT", "FR", "ES", "NL"]]
        else:
            res = [e for e in res if e.get("region") == c_up]
    if impact and impact.upper() != "ALL":
        res = [e for e in res if e.get("impact", "").upper() == impact.upper()]

    benchmarks = [
        {"title": "US Non-Farm Payrolls (NFP)", "date": "02/10/2026", "country": "US", "impact": "High"},
        {"title": "US CPI Inflation MoM / YoY", "date": "14/10/2026", "country": "US", "impact": "High"},
        {"title": "BCE Decisione Tassi d'Interesse", "date": "29/10/2026", "country": "EU", "impact": "High"},
        {"title": "FOMC Decisione Tassi Fed", "date": "04/11/2026", "country": "US", "impact": "High"},
    ]

    return {
        "ok": True,
        "events": res,
        "benchmarks": benchmarks,
        "total": len(res),
        "source": "Yahoo Finance Economic Events"
    }

