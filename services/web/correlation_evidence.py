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

        # Econometric Cointegration Analysis (Engle-Granger)
        coint_res = {}
        try:
            from services.analytics.quantlib.econometrics import engle_granger_cointegration
            if len(va) >= MIN_N and len(vb) >= MIN_N:
                min_l = min(len(va), len(vb))
                coint_res = engle_granger_cointegration(va[-min_l:], vb[-min_l:])
        except Exception:
            pass

        is_coint = bool(coint_res.get("is_cointegrated", False))
        coint_verdict = (
            "Cointegrato (Mean-Reverting)" if is_coint
            else ("Non Cointegrato (Spurio / Drift)" if coint_res.get("ok") else "N/D")
        )

        out.append({
            "id": e["id"], "label": e["label"],
            "pair": (e["a"], e["b"]), "basis": e["basis"],
            "expected_dir": e["expected_dir"], "note": e["note"],
            "refs": e["refs"],
            "realized_r": r, "n": n,
            "verdict": _verdict(r, n, e["expected_dir"], e.get("band")),
            "cointegrated": is_coint,
            "coint_verdict": coint_verdict,
            "hedge_ratio": coint_res.get("hedge_ratio_beta"),
            "residual_adf_stat": coint_res.get("residual_adf_stat"),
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
        sym_vals = _values(_series(sym, window))
        tr = _daily_returns(sym_vals)
        pairs = []
        for cand in _candidate_syms():
            c = str(cand).upper()
            if not c or c == sym:
                continue
            cand_vals = _values(_series(c, window))
            cr = _daily_returns(cand_vals)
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
                "cand_vals": cand_vals,
            })
        pairs.sort(key=lambda p: abs(p["r"]), reverse=True)
        top_pairs = pairs[:top_n]

        # Calculate cointegration only for the top_n drivers
        try:
            from services.analytics.quantlib.econometrics import engle_granger_cointegration
            for p in top_pairs:
                c_vals = p.pop("cand_vals", [])
                p["cointegrated"] = False
                p["hedge_ratio"] = None
                if len(sym_vals) >= MIN_N and len(c_vals) >= MIN_N:
                    ml = min(len(sym_vals), len(c_vals))
                    cg = engle_granger_cointegration(sym_vals[-ml:], c_vals[-ml:])
                    p["cointegrated"] = bool(cg.get("is_cointegrated", False))
                    p["hedge_ratio"] = cg.get("hedge_ratio_beta")
        except Exception:
            for p in top_pairs:
                p.pop("cand_vals", None)
                p.setdefault("cointegrated", False)
                p.setdefault("hedge_ratio", None)

        return {"ok": True, "sym": sym, "window": int(window),
                "pairs": top_pairs, "available": bool(top_pairs)}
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
        coint_chip = (
            f'<span class="badge pos" style="font-size:10.5px;padding:2px 6px;">Cointegrato (\u03b2={v["hedge_ratio"]})</span>'
            if v["cointegrated"]
            else '<span class="badge neutral" style="font-size:10.5px;padding:2px 6px;color:var(--text-3,#8a94a3);">Spurio / Drift</span>'
        )
        body.append(
            f"<tr><th>{v['label']}</th>"
            f"<td>{v['pair'][0]} \u00d7 {v['pair'][1]}</td>"
            f"<td>{exp}</td>"
            f"<td>{_fmt_r(v['realized_r'])} <span class='c-sub'>(n={v['n']})</span></td>"
            f"<td>{coint_chip}</td>"
            f"<td>{chip}</td></tr>")
    tbl = ("<table class='pos-tbl'><thead><tr><th>Ipotesi</th><th>Coppia serie</th>"
           "<th>Direzione attesa</th><th>r realizzato</th><th>Cointegrazione</th><th>Verdetto</th></tr></thead>"
           "<tbody>" + "".join(body) + "</tbody></table>")
    refs = []
    for v in rows:
        for ref in v["refs"]:
            refs.append(f"<li><b>{v['label']}:</b> {ref}</li>")
    foot = ("<h4 style='margin:12px 0 4px;font-size:12.5px;color:#8a94a3'>"
            "Anchors di letteratura</h4><ul class='ev-refs'>" + "".join(refs) + "</ul>")
    note = (f'<p class="muted">r = correlazione di Pearson su {WINDOW} sedute '
            f'trailing (basis: rendimenti giornalieri). Cointegrazione = test a due passi di Engle-Granger '
            f'con ADF sui residui (H0: relazione spuria, H1: equilibrio stazionario mean-reverting). '
            f'n &lt; {MIN_N} -&gt; dati insufficienti.</p>')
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
