"""Enhanced per-symbol detail sections for the worldfin web UI.

Self-contained analytics built on top of app._macro_rows (the same parquet-backed
price accessor used by the dashboard). Pure-python statistics; no extra deps.
Imported lazily by services.web.app inside the /t/{sym} route, so there is no
circular-import problem at module load time.
"""
import math

_ROWS = None


def _rows():
    """Lazily bind app._macro_rows(sym, limit) -> ascending [(date_str, close|None)]."""
    global _ROWS
    if _ROWS is None:
        from services.web.app import _macro_rows as _r
        _ROWS = _r
    return _ROWS


def _closes(sym, limit=20000):
    out = []
    for _d, v in _rows()(sym, limit):
        if v is not None:
            out.append(v)
    return out


def _mean(xs):
    return sum(xs) / len(xs) if xs else None


def _stdev(xs):
    if len(xs) < 2:
        return None
    m = _mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def _skew(xs):
    if len(xs) < 3:
        return None
    m = _mean(xs)
    s = _stdev(xs) or 0.0
    if not s:
        return None
    n = len(xs)
    return (n / ((n - 1) * (n - 2))) * sum(((x - m) / s) ** 3 for x in xs)


def _kurt(xs):
    if len(xs) < 4:
        return None
    m = _mean(xs)
    s = _stdev(xs) or 0.0
    if not s:
        return None
    n = len(xs)
    a = sum(((x - m) / s) ** 4 for x in xs)
    return ((n * (n + 1)) / ((n - 1) * (n - 2) * (n - 3))) * a - (3.0 * (n - 1) ** 2) / ((n - 2) * (n - 3))


def _pearson(a, b):
    n = min(len(a), len(b))
    if n < 3:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = _mean(a), _mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = math.sqrt(sum((x - ma) ** 2 for x in a))
    db = math.sqrt(sum((y - mb) ** 2 for y in b))
    if not da or not db:
        return None
    return num / (da * db)


def _daily_returns(closes):
    r = []
    for i in range(1, len(closes)):
        if closes[i - 1]:
            r.append(closes[i] / closes[i - 1] - 1.0)
    return r


def _fmt(v, nd=2):
    if v is None:
        return "\u2014"
    try:
        return f"{v:.{nd}f}"
    except Exception:
        return str(v)


def _num(v):
    """Coerce to float or None (NaN-safe)."""
    try:
        if v is None:
            return None
        f = float(v)
        import math as _m
        return None if _m.isnan(f) else f
    except Exception:
        return None


def _axnum(v):
    """Axis/numeric display formatting (magnitude-scaled)."""
    if v is None:
        return "\u2014"
    a = abs(v)
    if a >= 1000:
        return f"{v:,.0f}"
    if a >= 100:
        return f"{v:,.2f}"
    return f"{v:.3f}"


def _pct(v, nd=2):
    return ("\u2014" if v is None else f"{v * 100:+.{nd}f}%")


def _panel(title, body_html):
    return (f'<div class="panel"><h3>{title}</h3>'
            + (body_html or '<p class="muted">Nessun dato disponibile.</p>') + '</div>')



_PROFILE = {
    "BTC-USD": ("Criptovaluta", "Prezzo spot Bitcoin/USD. Misura il valore di mercato di 1 BTC in dollari; asset digitale decentralizzato, riferimento del settore crypto."),
    "ETH-USD": ("Criptovaluta", "Prezzo spot Ethereum/USD. Seconda cripto per capitalizzazione; nativa della maggiore piattaforma smart-contract."),
    "SOL-USD": ("Criptovaltura".replace("valtura","valuta"), "Prezzo spot Solana/USD. Criptovaluta ad alta beta rispetto a BTC."),
    "XRP-USD": ("Criptovaluta", "Prezzo spot XRP/USD. Token nato per pagamenti transfrontalieri; forte correlazione con flussi crypto."),
    "CL=F": ("Commodity \u00b7 energia", "Future leggero sul greggio WTI (USD/barile). Proxy del costo energetico globale e dell'appetito di rischio industriale."),
    "NG=F": ("Commodity \u00b7 energia", "Future sul gas naturale Henry Hub (USD/MMBtu). Energia a volatilita estrema, sensibile a clima e stoccaggio."),
    "HG=F": ("Commodity \u00b7 energia", "Future sul riscaldamento leggero (gasolio) NY (USD/galone)."),
    "GC=F": ("Commodity \u00b7 metalli", "Future sull'oro COMEX (USD/oncia). Valuta rifugio e copertura anti-inflazione; spesso inverso al rischio."),
    "SI=F": ("Commodity \u00b7 metalli", "Future sull'argento COMEX (USD/oncia). Oro ad alta beta + uso industriale (fotovoltaico)."),
    "HG2": ("x", ""),
    "BZ=F": ("Commodity \u00b7 agricolo", "Future sul mais CBOT (cent/bushel). Proxy costo agro e catena alimentare."),
    "ZW=F": ("Commodity \u00b7 agricolo", "Future sul frumento CBOT (cent/bushel). Sensibile a meteo, raccolti e geopolitica cereali."),
    "EURUSD=X": ("FX", "Cambio EUR/USD. Forza dell'euro vs dollaro; sintetizza differenziale tassi Fed/ECB e flussi di rischio."),
    "GBPUSD=X": ("FX", "Cambio GBP/USD. Sterlina vs dollaro; sensibile a ciclo UK e risk sentiment."),
    "USDJPY=X": ("FX", "Cambio USD/JPY. Dollaro vs yen; proxy del carry trade e dello spread tassi BoJ/Fed."),
    "USDCNY=X": ("FX", "Cambio USD/CNY. Dollaro vs yuan; indicatore di pressione su Cina e flussi capitali emergenti."),
}

_PREFIX_RULES = [
    (lambda s: s.endswith("=F"), "Commodity \u00b7 future", "Contratto futures su materia prima/energia/metalli. Misura il prezzo a termine del sottostante; usato per copertura e scommessa sul ciclo economico."),
    (lambda s: s.endswith("-USD") or s in ("BTC-USD","ETH-USD"), "Criptovaluta", "Prezzo spot di una criptovaluta vs USD. Misura il valore di mercato dell'asset digitale."),
    (lambda s: s.endswith("=X"), "FX", "Cambio valutario. Misura quante unita della valuta quotata servono per 1 dollaro; sintetizza differenziali tassi e rischio."),
]


def _classify(sym):
    if sym in _PROFILE and _PROFILE[sym][0] != "x":
        return _PROFILE[sym]
    for pred, kind, what in _PREFIX_RULES:
        try:
            if pred(sym):
                return (kind, what)
        except Exception:
            pass
    return ("Strumento finanziario", "Serie di prezzo non catalogata nel profilo curato. Misura il valore di mercato quotato del sottostante; verifica la fonte prima di usarla come segnale.")


def statistics_html(sym):
    closes = _closes(sym)
    if len(closes) < 2:
        return _panel("Statistiche", '<p class="muted">Dati insufficienti per statistiche tecniche.</p>')
    rets = _daily_returns(closes)
    last = closes[-1]
    hi52, lo52 = max(closes), min(closes)
    sma20 = sum(closes[-20:]) / min(20, len(closes))
    sma50 = sum(closes[-50:]) / min(50, len(closes)) if len(closes) >= 50 else None
    sma200 = sum(closes[-200:]) / min(200, len(closes)) if len(closes) >= 200 else None

    def _rsi(period=14):
        if len(closes) <= period:
            return None
        gains, losses = [], []
        for i in range(len(closes) - period, len(closes)):
            ch = closes[i] - closes[i - 1]
            gains.append(max(ch, 0.0))
            losses.append(max(-ch, 0.0))
        ag = sum(gains) / period
        al = sum(losses) / period
        if al == 0:
            return 100.0
        return 100.0 - 100.0 / (1.0 + ag / al)

    def _ema(vals, span):
        k = 2.0 / (span + 1)
        e = vals[0]
        for v in vals[1:]:
            e = v * k + e * (1 - k)
        return e

    macd_line = None
    if len(closes) >= 26:
        ema12 = _ema(list(closes), 12)
        ema26 = _ema(list(closes), 26)
        macd_line = ema12 - ema26
    dist_hi = last / hi52 - 1.0 if hi52 else None
    dist_lo = last / lo52 - 1.0 if lo52 else None

    rows = [
        ("Ultimo prezzo", _fmt(last)),
        ("Media mobile 20/50/200", f"{_fmt(sma20)} / {_fmt(sma50)} / {_fmt(sma200)}"),
        ("RSI(14)", _fmt(_rsi(), 1)),
        ("MACD(12,26) linea", _fmt(macd_line, 3)),
        ("Volatilita giornaliera (stdev)", _pct(_stdev(rets), 3)),
        ("Volatilita annualizzata", _pct((_stdev(rets) or 0) * math.sqrt(252))),
        ("Skewness rend. giornaliere", _fmt(_skew(rets), 3)),
        ("Kurtosi (excess)", _fmt(_kurt(rets), 3)),
        ("Massimo / minimo periodo", f"{_fmt(hi52)} / {_fmt(lo52)}"),
        ("Distanza da max/min", f"{_pct(dist_hi)} / {_pct(dist_lo)}"),
    ]
    tbl = "<table class='pos-tbl'><tbody>"
    for k, v in rows:
        tbl += f"<tr><th>{k}</th><td>{v}</td></tr>"
    tbl += "</tbody></table>"

    basket = [s for s in ("BTC-USD", "CL=F", "GC=F", "NVDA") if s != sym]
    corr_rows = []
    base_r = _daily_returns(closes)
    for b in basket:
        bc = _closes(b)
        if len(bc) < 3:
            continue
        c = _pearson(base_r, _daily_returns(bc))
        corr_rows.append((b, _fmt(c, 3) if c is not None else "\u2014"))
    extra = ""
    if corr_rows:
        extra = ("<h4>Correlazione rendimenti giornalieri</h4><table class='pos-tbl'><tbody>"
                 + "".join(f"<tr><th>{b}</th><td>{v}</td></tr>" for b, v in corr_rows)
                 + "</tbody></table>")
    return _panel("Statistiche", tbl + extra)


def profile_html(sym):
    kind, what = _classify(sym)
    closes = _closes(sym)
    span = f"{len(closes)} osservazioni" if closes else "nessun dato"
    body = (f"<p><b>Categoria:</b> {kind}</p>"
            f'<p class="muted">{what}</p>'
            f"<p><b>Copertura storica:</b> {span}</p>")
    return _panel("Profilo / cosa misura", body)



# ============================================================================
# Stagionalit&agrave; / Financial  (richieste da app.py:697-698 per ogni ticker)
# Self-contained e failure-safe: su qualsiasi errore restituiscono "" (sezione
# omessa), mai un'eccezione che porti la pagina a 500.
# ============================================================================

def _monthly_table(sym, mode):
    """Tabella rendimenti mensili (12 mesi). mode='season' aggiunge colonna Div."""
    try:
        from services.lake_db import fetch_monthly as _fm
    except Exception:
        return ""
    try:
        rows = _fm(sym) or []
    except Exception:
        return ""
    closes, labels = [], []
    for r in reversed(rows[-12:]):
        if not isinstance(r, dict):
            continue
        c = _num(r.get("close"))
        lbl = str(r.get("ymd") or r.get("date") or "")[:7]
        closes.append(c)
        labels.append(lbl)
    rets = []
    for i in range(len(closes)):
        if i == 0:
            rets.append(None)
        else:
            try:
                rets.append((closes[i] / closes[i - 1] - 1.0) * 100.0)
            except Exception:
                rets.append(None)
    if sum(1 for x in rets if x is not None) < 2:
        return ""
    cols = ["Mese", "Ret %", "Bar"] + (["Div"] if mode == "season" else [])
    rows_html = []
    mx = max((abs(x) for x in rets if x is not None), default=1.0) or 1.0
    for i, lbl in enumerate(labels):
        rv = rets[i]
        cls = ""
        bar = "&nbsp;"
        div = ""
        if rv is not None:
            cls = ' class="up"' if rv >= 0 else ' class="dn"'
            w = max(2, int(abs(rv) / mx * 100))
            colr = "#3ecf8e" if rv >= 0 else "#ff6b7a"
            bar = f'<span style="display:inline-block;width:{w}px;height:9px;background:{colr};border-radius:2px"></span>'
            div = _axnum(rv) + "%"
        cells = [f"<td>{lbl}</td>", f"<td{cls}>{div if rv is not None else '&nbsp;'}</td>", f"<td style='text-align:right'>{bar}</td>"]
        rows_html.append("<tr>" + "".join(cells) + "</tr>")
    head = "<tr>" + "".join(f"<th>{c}</th>" for c in cols) + "</tr>"
    return ("<table>" + head + "".join(rows_html) + "</table>")


def seasonality_html(sym):
    """Sezione 'Stagionalit&agrave;': pattern stagionale dei rendimenti mensili."""
    t = _monthly_table(sym, "season")
    if not t:
        return ""
    desc = ("Pattern stagionale dei rendimenti mensili (12 mesi) &mdash; guida al timing e alla gestione del rischio sul titolo.")
    return ('<div class="sec"><h2>Stagionalit&agrave;</h2><p class="sdesc">' + desc + '</p>' + t + '</div>')


def financials_html(sym):
    """Sezione 'Financial': serie storica dei rendimenti mensili (12 mesi)."""
    t = _monthly_table(sym, "fin")
    if not t:
        return ""
    desc = ("Rendimenti mensili (12 mesi) &mdash; serie storica dei rendimenti del titolo.")
    return ('<div class="sec"><h2>Financial</h2><p class="sdesc">' + desc + '</p>' + t + '</div>')
