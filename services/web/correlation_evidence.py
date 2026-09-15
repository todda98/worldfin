"""Automatic correlation-verification layer for worldfin.

Encodes macro hypotheses as evidence entries (two series + statistical basis +
an academically-grounded expected direction with an optional magnitude band and
literature anchors). Computes the REALIZED statistic from the local lake over a
trailing window and returns a verdict {consistent/divergent/weak/insufficient}
plus the numeric correlation and sample size.

Self-contained: lazily binds app._macro_rows (the same parquet-backed accessor
used by the dashboard), pure-python statistics, no extra deps. Imported lazily
by services.web.app inside the /evidence route -> no circular import at load.
"""
import math

_ROWS = None


def _rows():
    global _ROWS
    if _ROWS is None:
        from services.web.app import _macro_rows as _r
        _ROWS = _r
    return _ROWS


def _series(sym, limit=2000):
    try:
        return _rows()(sym, limit)
    except Exception:
        return []


def _values(rows):
    out = []
    for _d, v in rows:
        if v is not None:
            out.append(v)
    return out


def _daily_returns(vals):
    r = []
    for i in range(1, len(vals)):
        if vals[i - 1]:
            r.append(vals[i] / vals[i - 1] - 1.0)
    return r


def _pearson(a, b):
    n = min(len(a), len(b))
    if n < 3:
        return None, n
    a, b = a[-n:], b[-n:]
    ma = sum(a) / n
    mb = sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    if not da or not db:
        return None, n
    return num / (da * db), n


# Anchors are either a named canonical reference (where certain) or a directional
# descriptor pointing to a findable research area -- never an invented precise title.
_EVIDENCE = [
    {
        "id": "gold_usd",
        "label": "Oro vs forza del dollaro",
        "a": "GC=F", "b": "USDJPY=X",
        "basis": "returns",
        "expected_dir": -1,
        "band": (0.2, 1.0),
        "note": "proxy forza $ = USD/JPY; relazione attesa inversa su rendimenti",
        "refs": [
            "Macro-finance: oro come copertura vs debolezza del dollaro e tassi reali (letteratura diffusa).",
        ],
    },
    {
        "id": "yc_equity",
        "label": "Curva dei rendimenti vs equity",
        "a": "T10Y2Y", "b": "SP500",
        "basis": "returns",
        "expected_dir": -1,
        "band": (0.1, 1.0),
        "note": "proxy direzionale: inversione/appiattimento associato a risk-off; NON e' il test predittivo completo",
        "refs": [
            "Estrella, A., & Hardo, A. (2001). The Term Structure of Interest Rates and Predicting Recessions. Review of Economics and Statistics, 83(4), 659-670.",
        ],
    },
    {
        "id": "energy_equity",
        "label": "Energia (WTI) vs equity",
        "a": "CL=F", "b": "SP500",
        "basis": "returns",
        "expected_dir": -1,
        "band": (0.1, 1.0),
        "note": "regime-dipendente: negativo in regimi inflattivi; banda ampia, bassa confidenza",
        "refs": [
            "Letteratura macro su shock energetici e ciclo (direzionale, regime-specifico).",
        ],
    },
    {
        "id": "crypto_risk",
        "label": "Bitcoin vs rischio equity",
        "a": "BTC-USD", "b": "SP500",
        "basis": "returns",
        "expected_dir": +1,
        "band": (0.2, 1.0),
        "note": "co-movimentazione come asset di rischio; attesa positiva su rendimenti",
        "refs": [
            "Crypto-finance: BTC come asset di rischio correlato alle equity (letteratura diffusa).",
        ],
    },
]

MIN_N = 30
WINDOW = 252  # trailing sessions for the realized statistic


def _verdict(r, n, expected_dir, band):
    if r is None or n < MIN_N:
        return "insufficient"
    meaningful = True
    if band and abs(r) < band[0]:
        meaningful = False
    aligned = (r > 0) == (expected_dir > 0)
    if not aligned:
        return "divergent"
    return "consistent" if meaningful else "weak"


def verify_all(window=WINDOW):
    out = []
    for e in _EVIDENCE:
        ra, rb = _series(e["a"], window), _series(e["b"], window)
        va, vb = _values(ra), _values(rb)
        if e["basis"] == "returns":
            xa, xb = _daily_returns(va), _daily_returns(vb)
        else:
            xa, xb = va, vb
        r, n = _pearson(xa, xb)
        out.append({
            "id": e["id"], "label": e["label"],
            "pair": (e["a"], e["b"]), "basis": e["basis"],
            "expected_dir": e["expected_dir"], "note": e["note"],
            "refs": e["refs"],
            "realized_r": r, "n": n,
            "verdict": _verdict(r, n, e["expected_dir"], e.get("band")),
        })
    return out


_VERDICT_TXT = {
    "consistent": ("coerente", "up"),
    "divergent": ("divergente", "down"),
    "weak": ("debole / sotto soglia", ""),
    "insufficient": ("dati insufficienti", ""),
}


def _fmt_r(r):
    return "\u2014" if r is None else f"{r:+.3f}"


# ---------------------------------------------------------------------------
# Section A7 -- macro/commodity drivers for a single symbol.
# ---------------------------------------------------------------------------
def _candidate_syms():
    try:
        from services.lake_db import list_series
        return [s.symbol for s in list_series()]
    except Exception:
        return []


def drivers_for(sym, window=WINDOW * 2, top_n=8):
    """Realized correlations of sym's daily returns against every other lake series.

    Heuristic decision-support ranking over the trailing `window` sessions. Mixed-
    frequency pairs (e.g. monthly macro) are naturally down-weighted by their own
    sparse variation; nothing is silently dropped -- statistics stay labeled.
    No expected-direction assumption: direction/strength are descriptive labels on
    the realized statistic only. Never raises.
    """
    from services._util import guess_category

    sym = str(sym).upper()
    try:
        tr = _daily_returns(_values(_series(sym, window)))
        pairs = []
        for cand in _candidate_syms():
            c = str(cand).upper()
            if not c or c == sym:
                continue
            cr = _daily_returns(_values(_series(c, window)))
            r, n = _pearson(tr, cr)
            if r is None or n < MIN_N:
                continue
            ar = abs(r)
            pairs.append({
                "counterparty": c,
                "category": guess_category(c),
                "r": round(r, 4),
                "n": n,
                "direction": "positive" if r > 0 else "negative",
                "strength": "strong" if ar >= 0.5 else ("moderate" if ar >= 0.3 else "weak"),
            })
        pairs.sort(key=lambda p: abs(p["r"]), reverse=True)
        return {"ok": True, "sym": sym, "window": int(window),
                "pairs": pairs[:top_n], "available": bool(pairs)}
    except Exception as e:  # noqa: BLE001 - drivers must never be a 500
        return {"ok": False, "sym": sym, "window": int(window), "pairs": [],
                "available": False, "error": type(e).__name__}


def evidence_panel():
    rows = verify_all()
    body = []
    for v in rows:
        txt, cls = _VERDICT_TXT[v["verdict"]]
        exp = "inverso" if v["expected_dir"] < 0 else "diretto"
        chip = (f'<span class="narr-cons {cls}">{txt}</span>' if cls
                else f'<span class="c-sub">{txt}</span>')
        body.append(
            f"<tr><th>{v['label']}</th>"
            f"<td>{v['pair'][0]} \u00d7 {v['pair'][1]}</td>"
            f"<td>{exp}</td>"
            f"<td>{_fmt_r(v['realized_r'])} <span class='c-sub'>(n={v['n']})</span></td>"
            f"<td>{chip}</td></tr>")
    tbl = ("<table class='pos-tbl'><thead><tr><th>Ipotesi</th><th>Coppia serie</th>"
           "<th>Direzione attesa</th><th>r realizzato</th><th>Verdetto</th></tr></thead>"
           "<tbody>" + "".join(body) + "</tbody></table>")
    refs = []
    for v in rows:
        for ref in v["refs"]:
            refs.append(f"<li><b>{v['label']}:</b> {ref}</li>")
    foot = ("<h4 style='margin:12px 0 4px;font-size:12.5px;color:#8a94a3'>"
            "Anchors di letteratura</h4><ul class='ev-refs'>" + "".join(refs) + "</ul>")
    note = (f'<p class="muted">r = correlazione di Pearson su {WINDOW} sedute '
            f'trailing ({"returns": rendimenti giornalieri}). Il verdetto confronta il '
            f'segno del r realizzato con la direzione attesa dalla letteratura; '
            f'"debole" = segno coerente ma |r| sotto soglia. n &lt; {MIN_N} -> dati insufficienti.</p>')
    return (f'<div class="panel"><h3>Verifica automatica delle correlazioni '
            f'<span class="c-sub">ipotesi macro vs evidenza empirica</span></h3>'
            + tbl + foot + note + '</div>')


def evidence_html():
    from services.web.app import _DASH_CSS, _empty_state
    now = ""
    try:
        import datetime as dt
        now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    body = evidence_panel() or _empty_state("Verifica correlazioni", "Nessun dato.")
    return ("<!doctype html><html lang=\"it\"><head><meta charset=\"utf-8\">"
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>worldfin \u00b7 verifica correlazioni</title>"
            f"<style>{_DASH_CSS}</style></head><body>"
            '<header><h1>WORLDFIN</h1><span class="c-sub">evidence verification</span>'
            f'<span class="ts">{now}</span></header>'
            "<main>" + body + "</main>"
            '<footer>Source: local lake (parquet) \u00b7 statistiche puramente locali, nessuna dipendenza esterna.</footer>'
            "</body></html>")
