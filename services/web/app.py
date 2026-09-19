import glob, os
import datetime as dt
import pandas as pd
import httpx
import duckdb
from fastapi import FastAPI, Request
from schema.types import HealthDoc, SeriesRef, BarRow
import services.web.detail_sections as detail_sections
from services.web.tv import tv_widget_html
from services._util import sanitize_sym
ANALYTICS = os.environ.get("WORLDFIN_ANALYTICS", "http://127.0.0.1:8002")
LAKE = os.environ.get("WORLDFIN_LAKE", "lake")
app = FastAPI(title="web-gateway")

# Optional bearer-token auth (audit #3). Disabled unless WORLDFIN_AUTH_TOKEN is set,
# so the default local deployment stays open and backward-compatible.
_TOKEN = os.environ.get("WORLDFIN_AUTH_TOKEN", "")


@app.middleware("http")
async def _auth(request, call_next):
    if not _TOKEN or request.url.path == "/health":
        return await call_next(request)
    import hmac as _hmac
    auth = request.headers.get("authorization", "")
    ok = bool(auth) and _hmac.compare_digest(auth, "Bearer " + _TOKEN)
    if not ok:
        from fastapi.responses import JSONResponse
        return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    return await call_next(request)
def _lake_refs():
    con = duckdb.connect()
    out = []
    for f in glob.glob(os.path.join(LAKE, "*.parquet")):
        try:
            source, sym = os.path.basename(f)[:-8].split("_", 1)
            n = con.execute("SELECT count(*) FROM read_parquet(?)", [f]).fetchone()[0]
            out.append(SeriesRef(symbol=sym, source=source, rows=n))
        except Exception:
            pass
    return out
@app.get("/health", response_model=HealthDoc)
def health():
    return HealthDoc(service="web", ts=dt.datetime.utcnow().timestamp())
@app.get("/series", response_model=list[SeriesRef])
def series():
    try:
        r = httpx.get(f"{ANALYTICS}/features", timeout=5)
        r.raise_for_status()
        return [SeriesRef(**x) for x in r.json()]
    except Exception:
        return _lake_refs()
@app.get("/series/{sym}/preview", response_model=list[BarRow])
def preview(sym: str, n: int = 10):
    sym = sanitize_sym(sym) or str(sym)
    pat = os.path.join(LAKE, f"*_{sym.replace('/', '_').replace('^', '')}.parquet")
    fs = glob.glob(pat)
    if not fs:
        return []
    df = duckdb.execute(f"SELECT * FROM read_parquet(?) ORDER BY date DESC LIMIT {int(n)}", [fs[0]]).fetchdf()
    if "date" not in df.columns or len(df) == 0:
        return []
    df = df.iloc[::-1].reset_index(drop=True)
    recs = []
    for _, row in df.iterrows():
        d = {k: (None if pd.isna(row[k]) else row[k]) for k in ["date","open","high","low","close","volume"] if k in df.columns}
        recs. append(BarRow(**d))
    return recs

# ---- Dashboard (Part 1: Macro) -------------------------------------------
from fastapi.responses import HTMLResponse

_MACRO_LABELS = {
    "CPIAUCSL": ("CPI", "Consumer Price Index"),
    "FEDFUNDS": ("Fed Funds", "Effective FF rate %"),
    "UNRATE":   ("Unemployment", "Rate %"),
    "T10Y2Y":   ("10y-2y Spread", "Treasury yield gap"),
}
_MACRO_ORDER = ["CPIAUCSL", "FEDFUNDS", "UNRATE", "T10Y2Y"]
_EQUITY_HEADLINE = "SP500"

_DASH_CSS = """
:root{
  --bg:#f4f6f9;--panel:#ffffff;--line:#e3e8ef;--line2:#eef1f5;
  --tx:#1a202c;--mut:#6b7684;--head:#0b1220;
  --up:#0f9d58;--down:#d92d20;--acc:#1a56db;--eq:#2f6fed;
  --shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.08);
  --shadow-hi:0 4px 14px rgba(16,24,40,.10)
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--tx);
     font:13.5px/1.5 -apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
     -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
::selection{background:rgba(26,86,219,.18)}
a{color:inherit}

header{display:flex;align-items:center;gap:14px;padding:13px 24px;
       background:#fff;border-bottom:1px solid var(--line);
       box-shadow:0 1px 0 rgba(16,24,40,.03);position:relative;z-index:5}
header h1{font-size:19px;margin:0;font-weight:800;letter-spacing:.6px;color:var(--head)}
header .c-sub{color:var(--mut);font-size:11.5px;font-weight:500;
              text-transform:uppercase;letter-spacing:1.2px;
              padding-left:14px;border-left:1px solid var(--line)}
header .ts{color:var(--mut);font-size:11.5px;margin-left:auto;font-variant-numeric:tabular-nums}

main{padding:20px 24px 34px;max-width:1320px;margin:0 auto}

h2.sec{display:flex;align-items:center;gap:9px;font-size:11.5px;font-weight:700;
       text-transform:uppercase;letter-spacing:1.6px;color:#8a94a3;
       margin:26px 0 12px}
h2.sec::before{content:"";width:16px;height:2.5px;border-radius:2px;background:var(--acc)}

.grid{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(238px,1fr))}
.cols{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(340px,1fr))}

.card,.panel{background:var(--panel);border:1px solid var(--line);
             border-radius:12px;padding:15px 17px;box-shadow:var(--shadow)}
.panel h3{margin:0 0 10px;font-size:14.5px;font-weight:700;color:var(--head);
          letter-spacing:.1px}

.c-top{display:flex;align-items:baseline;gap:8px}
.c-sym{font-weight:700;color:var(--head);font-size:14.5px;letter-spacing:.2px}
.c-sub{color:var(--mut);font-size:11px;font-weight:500}
.c-val{font-size:27px;font-weight:800;margin:6px 0 0;letter-spacing:-.3px;
       color:var(--head);font-variant-numeric:tabular-nums;line-height:1.1}
.c-delta{font-size:12.5px;color:var(--mut);margin-bottom:8px;font-weight:600;
         font-variant-numeric:tabular-nums}
.c-delta.up{color:var(--up)} .c-delta.down{color:var(--down)}
.c-delta em{font-style:normal;opacity:.75;margin-left:5px;font-size:10.5px;font-weight:500}

.card svg,.panel svg{display:block;width:100%;height:auto;margin-top:8px}
.p-val{font-size:23px;font-weight:800;margin:2px 0 6px;color:var(--head);
       font-variant-numeric:tabular-nums;letter-spacing:-.2px}
.p-val .up{color:var(--up)} .p-val .down{color:var(--down)}
.c-date{color:var(--mut);font-size:10.5px;margin-top:8px;font-variant-numeric:tabular-nums;
        text-transform:uppercase;letter-spacing:.4px}

.panel.muted{border-style:dashed;background:#fbfcfe;color:var(--mut)}
.panel.muted h3{margin:0 0 4px;font-size:13.5px;color:#8a94a3}
.panel.muted p{margin:0;font-size:12.5px}

footer{color:var(--mut);font-size:11.5px;padding:16px 24px;border-top:1px solid var(--line)}

/* movers */
.mv-cols{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(280px,1fr))}
.mv-h{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:1.3px;margin-bottom:6px}
.mv-h.up{color:var(--up)} .mv-h.down{color:var(--down)}
.mv-row{display:flex;align-items:center;gap:10px;padding:7px 0;border-top:1px solid var(--line2);
        transition:background .1s}
a.mv-row:hover{background:#f6f9fc}
.mv-sym{font-weight:700;color:var(--head);width:58px;font-size:13px}
.mv-price{color:var(--tx);font-variant-numeric:tabular-nums;width:74px;text-align:right;font-size:12.5px}
.mv-pct{width:70px;text-align:right;font-weight:700;font-variant-numeric:tabular-nums;font-size:12.5px}
.mv-pct.up{color:var(--up)} .mv-pct.down{color:var(--down)}
.mv-row svg{flex:1;height:24px;min-width:60px;margin-top:0}

/* portfolio */
.pf-chips{display:flex;gap:9px;flex-wrap:wrap;margin-bottom:12px}
.pf-chip{border:1px solid var(--line);border-radius:9px;padding:7px 12px;font-size:11.5px;
         background:#fbfcfe;color:var(--mut)}
.pf-chip b{display:block;font-size:16px;margin-top:3px;color:var(--head);
           font-variant-numeric:tabular-nums;font-weight:800}
.pf-chip.up b{color:var(--up)} .pf-chip.down b{color:var(--down)}

/* tables */
.pos-tbl{width:100%;border-collapse:collapse;font-size:12.5px;margin-top:4px}
.pos-tbl th{text-align:right;color:var(--mut);font-weight:600;font-size:10px;
            text-transform:uppercase;letter-spacing:.7px;padding:6px 8px;
            border-bottom:1px solid var(--line)}
.pos-tbl th:first-child,.pos-tbl td:first-child{text-align:left}
.pos-tbl td{padding:7px 8px;border-top:1px solid var(--line2);text-align:right;
            font-variant-numeric:tabular-nums;color:var(--tx)}
.pos-side.long{color:var(--up);font-weight:700} .pos-side.short{color:var(--down);font-weight:700}

/* controls */
.wf-bar{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}
.wf-bar input,.wf-bar select{background:#fff;border:1px solid #d3dae3;color:var(--tx);
            border-radius:7px;padding:6px 9px;font-size:12.5px;transition:border-color .1s,box-shadow .1s}
.wf-bar input:focus,.wf-bar select:focus{outline:none;border-color:var(--acc);
            box-shadow:0 0 0 3px rgba(26,86,219,.14)}
.wf-btn{background:#fff;color:var(--head);border:1px solid #d3dae3;border-radius:7px;
        padding:6px 12px;font-size:12.5px;font-weight:600;cursor:pointer;transition:.1s}
.wf-btn:hover{border-color:var(--acc);color:var(--acc);background:#f4f8ff}

/* narrative */
.narr-grid{grid-template-columns:1fr;gap:16px;margin-top:8px}
.narr-panel h3{margin:0 0 8px;font-size:15px;color:var(--head);
               border-bottom:1px solid var(--line);padding-bottom:7px}
.narr-text{font-size:12.5px;line-height:1.65;color:#4b5563;margin:0 0 12px;max-width:78ch}
.narr-live{display:flex;gap:26px;flex-wrap:wrap;font-size:13px;padding:9px 12px;
           background:#f7f9fc;border-radius:8px;border:1px solid var(--line)}
.narr-live b{color:var(--head);font-weight:700;margin-right:6px}
.narr-cons{margin-top:8px;font-size:12px;font-weight:600;padding:4px 9px;
           border-radius:6px;display:inline-block}
.narr-cons.up{color:var(--up);background:rgba(15,157,88,.10)}
.narr-cons.down{color:var(--down);background:rgba(217,45,32,.10)}

/* scrollbars */
*::-webkit-scrollbar{width:10px;height:10px}
*::-webkit-scrollbar-thumb{background:#cbd3dd;border-radius:6px;border:2px solid var(--bg)}
"""

_DASH_TEMPLATE = """<!doctype html><html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>worldfin · dashboard</title><style>__CSS__</style></head>
<body>
<header><h1>WORLDFIN</h1><span class="c-sub">macro decision layer</span>
<span class="ts">updated __NOW__</span></header>
<main>
  __ADD__
  <h2 class="sec">Macro</h2>
  <div class="grid">__CARDS__</div>
  <h2 class="sec">Indici · materie prime · crypto · FX</h2>
  __EQUITY____BREADTH__
  <h2 class="sec">Relazioni causali tra asset class</h2>
  __NARRATIVE__
  <h2 class="sec">Strategy</h2>
  <div class="cols">__MOVERS____POSITIONS__</div>
</main>
<footer>Source: local lake (parquet) \u00b7 paper-trading state: portfolio.json. Slice 2 of N.</footer>
</body></html>"""

def _fmt(v):
    if v is None:
        return "\u2014"
    try:
        f = float(v)
    except Exception:
        return str(v)
    if abs(f) >= 1000:
        return f"{f:,.1f}"
    if abs(f) >= 100:
        return f"{f:,.2f}"
    return (f"{f:.3f}").rstrip("0").rstrip(".") or "0"

def _sparkline_svg(series, width=760, height=150, color="#4fd1c5"):
    vals = [v for _, v in series if v is not None]
    if len(vals) < 2:
        return ""
    lo, hi = min(vals), max(vals)
    rng = (hi - lo) or 1.0
    n = len(series)
    pts = []
    for i, (_, v) in enumerate(series):
        if v is None:
            continue
        x = width * (i / (n - 1)) if n > 1 else 0
        y = height - ((v - lo) / rng) * (height - 12) - 6
        pts.append(f"{x:.1f},{y:.1f}")
    return ('<svg viewBox="0 0 %d %d" preserveAspectRatio="none">'
            '<polyline fill="none" stroke="%s" stroke-width="1.8" points="%s"/></svg>') \
        % (width, height, color, " ".join(pts))

def _macro_rows(sym, limit):
    pat = os.path.join(LAKE, f"*_{sym.replace('/', '_').replace('^', '')}.parquet")
    fs = glob.glob(pat)
    if not fs:
        return []
    df = duckdb.execute(
        f"SELECT date, close FROM read_parquet(?) ORDER BY date DESC LIMIT {int(limit)}",
        [fs[0]]).fetchdf()
    if "date" not in df.columns or len(df) == 0:
        return []
    df = df.iloc[::-1].reset_index(drop=True)
    out = []
    for _, r in df.iterrows():
        v = None if pd.isna(r["close"]) else float(r["close"])
        out.append((str(r["date"]), v))
    return out

_PRO_CSS = """
.pro{width:100%;height:auto;display:block}
.gl{stroke:#1b2735;stroke-width:1}
.ax{fill:#6b7a8c;font-size:11px;font-family:ui-monospace,Consolas,monospace}
.vu{fill:#2f9e6f}.vd{fill:#d05454}
.phead{display:flex;align-items:flex-end;gap:22px;flex-wrap:wrap;padding:18px 20px 8px}
.plast{font-size:34px;font-weight:700;line-height:1;color:#eaf1f8;letter-spacing:-.5px}
.pchg{font-size:15px;font-weight:600;margin-top:6px}
.up2{color:#39d98a}.dn2{color:#ff6b6b}
.pstat{display:flex;gap:20px;flex-wrap:wrap;margin-left:auto;padding-bottom:4px}
.pstat div{font-size:12px;color:#7f8ea0;line-height:1.5}
.pstat b{display:block;color:#cdd8e3;font-weight:600;font-size:13px}
.tf{display:flex;gap:6px;padding:6px 20px 14px;flex-wrap:wrap}
.tf a{font-size:12px;text-decoration:none;color:#9aa7b5;border:1px solid #223042;border-radius:6px;padding:5px 11px;font-weight:600}
.tf a.on{color:#eaf1f8;border-color:#4fd1c5;background:rgba(79,209,197,.1)}
.pwrap{padding:0 20px 22px}
"""


def _axnum(v):
    if v is None:
        return "\u2014"
    a = abs(v)
    if a >= 1000:
        return f"{v:,.0f}"
    if a >= 100:
        return f"{v:,.2f}"
    return f"{v:.3f}"


def _ohlcv(sym, limit=500):
    pat = os.path.join(LAKE, f"*_{sym.replace('/', '_').replace('^', '')}.parquet")
    fs = glob.glob(pat)
    if not fs:
        return []
    df = duckdb.execute(
        f"SELECT date, open, high, low, close, volume FROM read_parquet(?) ORDER BY date DESC LIMIT {int(limit)}",
        [fs[0]]).fetchdf()
    cols = set(df.columns)
    if "date" not in cols or len(df) == 0:
        return []
    df = df.iloc[::-1].reset_index(drop=True)

    def g(c):
        x = r.get(c, None)
        return None if (x is None or pd.isna(x)) else float(x)

    out = []
    for _, r in df.iterrows():
        out.append({"date": str(r["date"]), "open": g("open"), "high": g("high"),
                    "low": g("low"), "close": g("close"), "volume": g("volume")})
    return out


_LC_CDN = "https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js"
_LC_LOADED = False

def _lc_chart(rows, sym=""):
    """Render a professional candlestick + volume chart using TradingView lightweight-charts.
    Returns HTML: container div + CDN script (once) + inline init JS with embedded OHLCV JSON."""
    global _LC_LOADED
    import json as _json
    if not rows or len(rows) < 2:
        return '<div class="panel muted"><h3>Grafico</h3><p>Dati insufficienti.</p></div>'
    # Build the data arrays for lightweight-charts
    candles = []
    volumes = []
    for r in rows:
        if r.get("close") is None or r.get("open") is None:
            continue
        t = str(r["date"])
        # lightweight-charts v4 accepts "YYYY-MM-DD" strings for daily bars
        candles.append({"time": t, "open": round(float(r["open"]), 6),
                        "high": round(float(r.get("high") or r["close"]), 6),
                        "low": round(float(r.get("low") or r["close"]), 6),
                        "close": round(float(r["close"]), 6)})
        v = r.get("volume")
        if v is not None:
            prev_close = candles[-2]["close"] if len(candles) >= 2 else r["open"]
            up = float(r["close"]) >= prev_close
            volumes.append({"time": t, "value": round(float(v), 0),
                            "color": "rgba(15,157,88,.45)" if up else "rgba(217,45,32,.45)"})
    data_json = _json.dumps({"candles": candles, "volumes": volumes})
    cid = f"lc-{sym.replace('=','').replace('-','_').replace('/','') or 'x'}"
    script_tag = ''
    if not _LC_LOADED:
        script_tag = f'<script src="{_LC_CDN}"></script>'
        _LC_LOADED = True
    js_init = f'''
<script>
document.addEventListener("DOMContentLoaded", function() {{
  var el = document.getElementById("{cid}");
  if (!el || typeof LightweightCharts === "undefined") return;
  var data = {data_json};
  var opts = {{
    layout: {{ background: {{ color: "#0b1220" }}, textColor: "#cdd8e3",
              fontFamily: "-apple-system,Segoe UI,Roboto,sans-serif", fontSize: 12 }},
    grid: {{ vertLines: {{ color: "rgba(42,56,74,.35)" }}, horzLines: {{ color: "rgba(42,56,74,.35)" }} }},
    rightPriceScale: {{ borderColor: "#1b2735" }},
    timeScale: {{ borderColor: "#1b2735", timeVisible: true, secondsVisible: false }},
    crosshair: {{ mode: 0 }},
    width: el.clientWidth || 960,
    height: 480
  }};
  var chart = LightweightCharts.createChart(el, opts);
  var cs = chart.addSeries(LightweightCharts.CandlestickSeries, {{
    upColor: "#0f9d58", downColor: "#d92d20",
    borderUpColor: "#0f9d58", borderDownColor: "#d92d20",
    wickUpColor: "rgba(15,157,88,.6)", wickDownColor: "rgba(217,45,32,.6)"
  }});
  cs.setData(data.candles);
  if (data.volumes.length > 0) {{
    var vs = chart.addSeries(LightweightCharts.HistogramSeries, {{
      priceScaleId: "vol", priceFormat: {{ type: "volume" }}
    }});
    vs.setData(data.volumes);
    chart.priceScale("vol").applyOptions({{ scaleMargins: {{ top: 0.82, bottom: 0 }} }});
  }}
  chart.timeScale().fitContent();
  window.addEventListener("resize", function(){{ chart.applyOptions({{ width: el.clientWidth || 960 }}); }});
}});
</script>'''
    return (f'<div id="{cid}" style="width:100%;height:480px;border-radius:8px;overflow:hidden;'
            f'background:#0b1220;margin-top:12px"></div>{script_tag}{js_init}')


def _card(sym, limit=60):
    rows = _macro_rows(sym, limit)
    label, sub = _MACRO_LABELS.get(sym, (sym, ""))
    if not rows:
        return f'<div class="card"><div class="c-sym">{label}</div>' \
               f'<div class="c-val">no data</div></div>'
    last = rows[-1][1]
    prev = rows[-2][1] if len(rows) > 1 else None
    delta = (last - prev) if (last is not None and prev is not None) else None
    dcls = "up" if (delta or 0) > 0 else ("down" if (delta or 0) < 0 else "")
    dtxt = f"{delta:+.2f}" if delta is not None else "\u2014"
    spark = _sparkline_svg(rows, width=240, height=64)
    return (f'<div class="card"><div class="c-top"><span class="c-sym">{label}</span>'
            f'<span class="c-sub">{sub or sym}</span></div>'
            f'<div class="c-val">{_fmt(last)}</div>'
            f'<div class="c-delta {dcls}">{dtxt}<em>vs prev</em></div>'
            f'{spark}<div class="c-date">last {rows[-1][0]}</div></div>')

def _equity_panel(limit=120):
    rows = _macro_rows(_EQUITY_HEADLINE, limit)
    if not rows:
        return '<div class="panel"><h3>S&amp;P 500</h3><p>no data</p></div>'
    last = rows[-1][1]
    prev = rows[-2][1] if len(rows) > 1 else None
    delta = (last - prev) if (last is not None and prev is not None) else None
    dcls = "up" if (delta or 0) > 0 else ("down" if (delta or 0) < 0 else "")
    dtxt = f"{delta:+.2f}" if delta is not None else "\u2014"
    big = _sparkline_svg(rows, width=760, height=180, color="#5b9dff")
    return (f'<div class="panel"><h3>S&amp;P 500 <span class="c-sub">equity index</span></h3>'
            f'<div class="p-val">{_fmt(last)} <span class="{dcls}">{dtxt}</span></div>{big}'
            f'<div class="c-date">last {rows[-1][0]}</div></div>')

def _movers(limit=20, top_n=8):
    """Live movers: last-session % change across the equity basket in the lake.

    Each row carries a sparkline of the trailing sessions ("andamenti dei giorni
    passati"). Returns HTML for the Movers panel, or an empty state if no equity
    coverage is present yet."""
    cands = []
    for f in glob.glob(os.path.join(LAKE, "yahoo_*.parquet")):
        sym = os.path.basename(f)[len("yahoo_"):-8]
        rows = _macro_rows(sym, limit)
        if len(rows) < 2:
            continue
        last, prev = rows[-1][1], rows[-2][1]
        if last is None or prev in (None, 0):
            continue
        pct = (last - prev) / abs(prev) * 100.0
        cands.append((sym, last, pct, rows))
    if not cands:
        return _empty_state("Movers / ticker consigliati",
                            "Nessuna copertura equity nel lake \u2014 esegui un pull per popolarla.")
    gainers = sorted([c for c in cands if c[2] > 0], key=lambda x: -x[2])[:top_n]
    losers = sorted([c for c in cands if c[2] < 0], key=lambda x: x[2])[:top_n]

    def _row(sym, last, pct, rows):
        cls = "up" if pct > 0 else "down"
        col = "#3fd07a" if pct > 0 else "#ff6b6b"
        spark = _sparkline_svg(rows[-limit:], width=120, height=24, color=col)
        return (f'<a class="mv-row" href="/t/{sym}" style="text-decoration:none;color:inherit"><span class="mv-sym">{sym}</span>'
                f'<span class="mv-price">{last:,.2f}</span>'
                f'<span class="mv-pct {cls}">{pct:+.2f}%</span>{spark}</a>')

    last_date = max(c[3][-1][0] for c in cands)
    g = "".join(_row(*c) for c in gainers) or '<div class="mv-row"><span class="c-sub">\u2014</span></div>'
    l = "".join(_row(*c) for c in losers) or '<div class="mv-row"><span class="c-sub">\u2014</span></div>'
    return (f'<div class="panel"><h3>Movers della giornata '
            f'<span class="c-sub">variazione % ultima sessione \u00b7 basket equity</span></h3>'
            f'<div class="mv-cols"><div><div class="mv-h up">Gainers</div>{g}</div>'
            f'<div><div class="mv-h down">Losers</div>{l}</div></div>'
            f'<div class="c-date">last session {last_date} \u00b7 sparkline = ultime {limit} sedute</div></div>')


def _empty_state(title, note):
    return (f'<div class="panel muted"><h3>{title}</h3><p>{note}</p></div>')

# ---- Virtual portfolio / paper trading (Part 2) ---------------------------
import json
from pydantic import BaseModel, Field
from typing import Optional
PORTFOLIO = os.environ.get("WORLDFIN_PORTFOLIO", os.path.join(LAKE, "portfolio.json"))
DEFAULT_CASH = float(os.environ.get("WORLDFIN_START_CASH", "100000"))

def _pf_load():
    try:
        with open(PORTFOLIO) as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            raise ValueError
        d.setdefault("cash", DEFAULT_CASH)
        d.setdefault("starting_cash", d.get("starting_cash", d["cash"]))
        d.setdefault("realized_pnl", 0.0)
        d.setdefault("positions", [])
        d.setdefault("trades", [])
        return d
    except Exception:
        return {"cash": DEFAULT_CASH, "starting_cash": DEFAULT_CASH,
                "realized_pnl": 0.0, "positions": [], "trades": []}

def _pf_save(d):
    os.makedirs(os.path.dirname(PORTFOLIO) or ".", exist_ok=True)
    tmp = PORTFOLIO + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(d, fh, indent=1)
    os.replace(tmp, PORTFOLIO)

def _last_close(sym):
    rows = _macro_rows(sym, 2)
    if not rows or rows[-1][1] is None:
        return None
    return float(rows[-1][1])

def _pf_marks(d):
    tot_unreal = 0.0
    for p in d["positions"]:
        mark = _last_close(p["symbol"])
        p["mark"] = mark
        if mark is None:
            p["unrealized_pnl"] = None
            continue
        pnl = (mark - p["entry_price"]) * p["qty"] * (1 if p["side"] == "long" else -1)
        p["unrealized_pnl"] = round(pnl, 2)
        tot_unreal += pnl
    d["_equity"] = round(d["cash"] + tot_unreal, 2)
    return d

def _pf_snapshot():
    d = _pf_marks(_pf_load())
    return {"cash": round(d["cash"], 2), "starting_cash": d["starting_cash"],
            "equity": d["_equity"], "realized_pnl": round(d.get("realized_pnl", 0.0), 2),
            "unrealized_pnl": round(d["_equity"] - d["cash"], 2),
            "positions": d["positions"], "trades_n": len(d.get("trades", []))}

@app.get("/portfolio")
def portfolio():
    return _pf_snapshot()

@app.post("/portfolio/reset")
def portfolio_reset(cash: float = DEFAULT_CASH):
    d = {"cash": cash, "starting_cash": cash, "realized_pnl": 0.0,
         "positions": [], "trades": []}
    _pf_save(d)
    return _pf_snapshot()

class TradeIn(BaseModel):
    symbol: str
    qty: float = Field(gt=0)
    side: str = "long"

@app.post("/trade")
def trade(t: TradeIn):
    sym = t.symbol.strip().upper()
    qty = abs(float(t.qty))
    side = "short" if str(t.side).lower().startswith("s") else "long"
    mark = _last_close(sym)
    if mark is None:
        return {"ok": False, "error": f"no price coverage for {sym} in the lake"}
    d = _pf_load()
    notional = qty * mark
    if side == "long" and notional > d["cash"] + 1e-6:
        return {"ok": False, "error": f"insufficient cash ({d['cash']:.2f} < {notional:.2f})"}
    pos = next((p for p in d["positions"] if p["symbol"] == sym and p["side"] == side), None)
    if pos:
        tot = pos["qty"] + qty
        pos["entry_price"] = (pos["entry_price"] * pos["qty"] + mark * qty) / tot
        pos["qty"] = round(tot, 6)
    else:
        d["positions"].append({"symbol": sym, "side": side, "qty": qty,
                               "entry_price": mark,
                               "opened_at": dt.datetime.utcnow().isoformat()})
    d["cash"] = round(d["cash"] - (notional if side == "long" else -notional), 2)
    d["trades"].append({"ts": dt.datetime.utcnow().isoformat(), "action": "open",
                        "symbol": sym, "side": side, "qty": qty, "price": mark})
    _pf_save(d)
    return {"ok": True, **_pf_snapshot()}

class CloseIn(BaseModel):
    symbol: str
    qty: Optional[float] = None  # partial close; default full

@app.post("/trade/close")
def trade_close(c: CloseIn):
    sym = c.symbol.strip().upper()
    d = _pf_load()
    pos = next((p for p in d["positions"] if p["symbol"] == sym), None)
    if not pos:
        return {"ok": False, "error": f"no open position for {sym}"}
    mark = _last_close(sym)
    if mark is None:
        return {"ok": False, "error": f"no price coverage for {sym} in the lake"}
    qty = pos["qty"] if c.qty is None else min(abs(float(c.qty)), pos["qty"])
    pnl = (mark - pos["entry_price"]) * qty * (1 if pos["side"] == "long" else -1)
    d["cash"] = round(d["cash"] + (qty * mark if pos["side"] == "long" else -qty * mark), 2)
    d["realized_pnl"] = round(d.get("realized_pnl", 0.0) + pnl, 2)
    pos["qty"] = round(pos["qty"] - qty, 6)
    if pos["qty"] <= 1e-9:
        d["positions"].remove(pos)
    d["trades"].append({"ts": dt.datetime.utcnow().isoformat(), "action": "close",
                        "symbol": sym, "side": pos["side"], "qty": qty, "price": mark,
                        "pnl": round(pnl, 2)})
    _pf_save(d)
    return {"ok": True, **_pf_snapshot()}

def _pos_panel():
    s = _pf_snapshot()
    def _cls(v):
        return "up" if (v or 0) > 0 else ("down" if (v or 0) < 0 else "")
    chips = (
        f'<div class="pf-chip">Equity<b>{_fmt(s["equity"])}</b></div>'
        f'<div class="pf-chip { _cls(s["unrealized_pnl"]) }">Unrealized<b>{s["unrealized_pnl"]:+,.2f}</b></div>'
        f'<div class="pf-chip { _cls(s["realized_pnl"]) }">Realized<b>{s["realized_pnl"]:+,.2f}</b></div>'
        f'<div class="pf-chip">Cash<b>{_fmt(s["cash"])}</b></div>')
    if not s["positions"]:
        rows = ('<tr><td colspan="6" style="text-align:left;color:var(--mut)">'
                'Nessuna posizione aperta \u2014 usa il pannello qui sotto per una simulazione a mano.</td></tr>')
    else:
        rows = ""
        for p in s["positions"]:
            upnl = p.get("unrealized_pnl")
            ucell = f'{upnl:+,.2f}' if upnl is not None else '\u2014'
            mcell = _fmt(p.get("mark")) if p.get("mark") is not None else '\u2014'
            rows += (f'<tr><td>{p["symbol"]}</td>'
                     f'<td class="pos-side {p["side"]}">{p["side"]}</td>'
                     f'<td>{p["qty"]:,.0f}</td>'
                     f'<td>{_fmt(p["entry_price"])}</td><td>{mcell}</td>'
                     f'<td class="{ _cls(upnl) }">{ucell} '
                     f'<button class="wf-btn" onclick="closePos(\'{p["symbol"]}\')">chiudi</button></td></tr>')
    table = (f'<table class="pos-tbl"><thead><tr><th>Simbolo</th><th>Lato</th>'
             f'<th>Qty</th><th>Ingresso</th><th>Mark</th><th>P&L latente</th></tr></thead>'
             f'<tbody>{rows}</tbody></table>')
    controls = (
        '<div class="wf-bar">'
        '<input id="wf-sym" placeholder="SIMBOLO" style="width:90px">'
        '<input id="wf-qty" type="number" min="1" step="any" value="10" style="width:74px">'
        '<select id="wf-side"><option value="long">LONG</option><option value="short">SHORT</option></select>'
        '<button class="wf-btn" onclick="openPos()">apri posizione</button>'
        '<span style="flex:1"></span>'
        '<input id="wf-cash" type="number" min="0" step="any" value="100000" style="width:104px" title="cash iniziale">'
        '<button class="wf-btn" onclick="resetPf()">reset portafoglio</button>'
        '</div>')
    script = (
        '<script>async function _wfj(j,u){const r=await fetch(u,{method:"POST",'
        'headers:{"Content-Type":"application/json"},body:JSON.stringify(j)});return r.json();}'
        'function openPos(){var s=document.getElementById("wf-sym").value.trim().toUpperCase();'
        'var q=parseFloat(document.getElementById("wf-qty").value);var sd=document.getElementById("wf-side").value;'
        'if(!s||!(q>0)){alert("simbolo e qty validi richiesti");return}'
        '_wfj({symbol:s,qty:q,side:sd},"/trade").then(function(d){if(!d.ok)alert(d.error);else location.reload();});}'
        'function closePos(sym){if(!confirm("Chiudi "+sym+"?"))return;'
        '_wfj({symbol:sym},"/trade/close").then(function(d){if(!d.ok)alert(d.error);else location.reload();});}'
        'function resetPf(){var c=parseFloat(document.getElementById("wf-cash").value)||100000;'
        'if(!confirm("Resetta portafoglio a "+c+"?"))return;'
        'fetch("/portfolio/reset?cash="+c,{method:"POST"}).then(function(){location.reload();});}'
        '</script>')
    return (f'<div class="panel"><h3>Posizioni aperte \u00b7 P&L '
            f'<span class="c-sub">paper trading \u00b7 non margined</span></h3>'
            f'{chips}{table}{controls}{script}</div>')


# ---------------------------------------------------------------------------
# Section A3 — ticker JSON endpoints (all GET, sanitized sym, offline-safe).
# OHLCV/seasonality/fundamentals/drivers are backed by real lake data; news is
# populated by services.web.news with local-LLM sentiment and neutral fallback.
# None may raise -> never 500.
# ---------------------------------------------------------------------------
def _fundamentals(sym):
    """A4 fundamentals envelope via services.web.fundamentals (never raises)."""
    from services.web.fundamentals import fundamentals as _f
    return _f(sym)


@app.get("/tick/{sym}/ohlcv")
def tick_ohlcv(sym: str, limit: int = 500):
    sym = sanitize_sym(sym) or str(sym)
    try:
        return {"ok": True, "sym": sym, "rows": _ohlcv(sym, limit=limit)}
    except Exception as e:
        return {"ok": False, "sym": sym, "rows": [], "error": type(e).__name__}


@app.get("/tick/{sym}/fundamentals")
def tick_fundamentals(sym: str):
    sym = sanitize_sym(sym) or str(sym)
    try:
        return {"ok": True, **_fundamentals(sym)}
    except Exception as e:
        return {"ok": False, "sym": sym, "category": None,
                "quote": {}, "profile": {"available": False}, "error": type(e).__name__}


@app.get("/tick/{sym}/fairvalue")
def tick_fairvalue(sym: str):
    sym = sanitize_sym(str(sym)) or str(sym)
    try:
        from services.web import fair_value as _fvm
        return _fvm.fair_value(sym.upper())
    except Exception as e:  # noqa: BLE001 - mai un 500 da questa route
        return {"available": False, "reason": type(e).__name__}


def _fund_envelope(sym):
    """Envelope per-simbolo da lake/fund (output del pull edgar). Lazy pull se assente.

    Mai alza: nessun ticker riceve mai i dati di un altro simbolo; assenza => ok:false.
    """
    import json as _json
    sym = str(sym).upper()
    try:
        from services.ingestion.pullers.edgar import _fund_dir, pull as _edgar_pull
    except Exception:  # noqa: BLE001 - modulo non disponibile: degrada
        return {"ok": False, "sym": sym, "reason": "no_fundamentals",
                "ttm": {}, "ratios": {}, "instant": {}, "history": {}}
    path = os.path.join(_fund_dir(), sym + ".json")

    def _read():
        try:
            d = _json.load(open(path, "r", encoding="utf-8"))
            if isinstance(d, dict) and (d.get("ttm") or d.get("ratios") or d.get("history")):
                return d
        except Exception:  # noqa: BLE001 - file assente/corrotto
            pass
        return None

    env = _read()
    if env is None:
        try:
            for _sym, _st, _rows in (_edgar_pull([sym]) or []):
                break
            env = _read()
        except Exception:  # noqa: BLE001 - pull fallito: degrada
            env = None
    if not env:
        return {"ok": False, "sym": sym, "reason": "no_fundamentals",
                "ttm": {}, "ratios": {}, "instant": {}, "history": {}}
    return {"ok": True, "sym": sym, "pulled_at": env.get("pulled_at"),
            "ttm": env.get("ttm") or {}, "ratios": env.get("ratios") or {},
            "instant": env.get("instant") or {}, "history": env.get("history") or {}}


@app.get("/tick/{sym}/financials")
def tick_financials(sym: str):
    try:
        return _fund_envelope(sanitize_sym(str(sym)) or sym)
    except Exception as e:  # noqa: BLE001 - mai un 500 da questa route
        return {"ok": False, "sym": sym, "reason": type(e).__name__,
                "ttm": {}, "ratios": {}, "instant": {}, "history": {}}


@app.get("/tick/{sym}/ratios")
def tick_ratios(sym: str):
    try:
        e = _fund_envelope(sanitize_sym(str(sym)) or sym)
        return {"ok": True, "sym": sym, "pulled_at": e.get("pulled_at"),
                "ratios": e.get("ratios") or {}, "ttm": e.get("ttm") or {}}
    except Exception as e:  # noqa: BLE001 - mai un 500 da questa route
        return {"ok": False, "sym": sym, "reason": type(e).__name__, "ratios": {}}


@app.get("/tick/{sym}/seasonality")
def tick_seasonality(sym: str, years: int = 10):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.lake_db import fetch_monthly
        from services.web.seasonality import compute_seasonality
        closes = fetch_monthly(sym)
        return {"ok": True, "sym": sym, **compute_seasonality(closes, years=years)}
    except Exception as e:
        return {"ok": False, "sym": sym, "heatmap": {}, "monthly_mean": {},
                "best_month": None, "worst_month": None, "current": None,
                "error": type(e).__name__}


@app.get("/tick/{sym}/pattern")
def tick_pattern(sym: str, k: int = 21, horizon: int = 21):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.lake_db import read_prices
        from services.web.pattern import compute_pattern
        rows = read_prices(sym, limit=3000)
        recs = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows or [])
        closes = [r.get("close") for r in recs]
        dates = [str(r.get("date", ""))[:10] for r in recs]
        res = compute_pattern(closes, dates=dates, k=k, horizon=horizon)
        res["sym"] = sym
        return {"ok": True, **res}
    except Exception as e:
        return {"ok": False, "sym": sym, "robustness": 0, "probability": None,
                "expected_range": None, "scenario_bull": None, "scenario_bear": None,
                "top_matches": [], "error": type(e).__name__}


@app.get("/tick/{sym}/news")
def tick_news(sym: str, limit: int = 8):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.web.news import news_for
        return news_for(sym, limit=limit)
    except Exception as e:  # noqa: BLE001 - never a 500; neutral envelope fallback
        return {"ok": False, "sym": sym, "items": [], "llm": {"available": False},
                "error": type(e).__name__}


_RANGE_DAYS = {"1M": 21, "3M": 63, "6M": 126, "1Y": 252}
_TIMEFRAME_DAYS = {"1M": 21, "3M": 63, "6M": 126}


@app.get("/tick/{sym}/obos")
def tick_obos(sym: str, range: str = "6M"):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.web.obos import obos
        return obos(sym, range_key=range)
    except Exception as e:  # noqa: BLE001 - neutral envelope fallback
        return {"ok": False, "sym": sym, "latest": {}, "series": {},
                "thresholds": obos_thresholds(), "error": type(e).__name__}


def obos_thresholds():
    from services.web.obos import THRESHOLDS
    return {k: dict(v) for k, v in THRESHOLDS.items()}


@app.get("/tick/{sym}/fair-value")
def tick_fair_value(sym: str):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.web.fair_value import fair_value
        return fair_value(sym)
    except Exception as e:  # noqa: BLE001 - neutral envelope fallback
        return {"ok": False, "sym": sym, "methods": [], "error": type(e).__name__}


@app.get("/tick/{sym}/pattern")
def tick_pattern(sym: str, timeframe: str = "3M"):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.web.pattern import pattern as _pattern_fn
        return _pattern_fn(sym, timeframe=timeframe)
    except Exception as e:  # noqa: BLE001 - neutral envelope fallback
        return {"ok": False, "sym": sym, "matches": [], "error": type(e).__name__}


@app.get("/calendar/earnings")
def calendar_earnings(symbols: str = "", date_from: str = "", date_to: str = "",
                      limit: int = 50):
    try:
        from services.web.calendar import earnings
        return earnings(symbols, date_from=date_from or None, date_to=date_to or None,
                        limit=limit)
    except Exception as e:  # noqa: BLE001 - neutral envelope fallback
        return {"ok": False, "items": [], "error": type(e).__name__}


@app.get("/tick/{sym}/drivers")
def tick_drivers(sym: str):
    sym = sanitize_sym(sym) or str(sym)
    try:
        from services.web.correlation_evidence import drivers_for
        return drivers_for(sym)
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "sym": sym, "pairs": [], "available": False,
                "error": type(e).__name__}


_SPA_HTML = r"C:\Users\Matteo\worldfin\frontend\deepseek_html_20260916_ba86fd.html"


@app.get("/", response_class=HTMLResponse)
@app.get("/")
def dashboard():
    if os.path.exists(_SPA_HTML):
        try:
            with open(_SPA_HTML, encoding="utf-8") as _f:
                return HTMLResponse(_f.read(), headers={"Cache-Control": "no-store, max-age=0"})
        except Exception:
            pass
    now = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    sy = _syms()
    tape = " &nbsp; ".join(sy[:18]) or ""
    try:
        html = (_tpl("dashboard.html")
                .replace("__CSS__", _css_all())
                .replace("__NOW__", now)
                .replace("__SYMS__", "".join('<option value="%s">' % s for s in sy))
                .replace("__TAPE__", tape)
                .replace("__CARDS__", _macro_grid(60))
                .replace("__EQUITY__", _equity_panel(120)).replace("__BREADTH__", _market_breadth())
                .replace("__NARRATIVE__", _narrative_panels())
                .replace("__MOVERS__", _movers())
                .replace("__POSITIONS__", _pos_panel()))
    except Exception:
        html = "<!doctype html><html><body style='background:#0b0e13;color:#c9d4e3;font-family:monospace'>worldfin</body></html>"
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


def _obos_html(sym):
    try:
        import html as _h
        from services.web import obos as _ob
        d = _ob.obos(sym)
        if not d.get("available"):
            return "<div class='note'>storia insufficiente per OBOS</div>"
        labels = [("rsi14", "RSI(14)"), ("stoch_k", "Stocastico %K"), ("stoch_d", "Stocastico %D"),
                  ("williams_r", "Williams %R"), ("cci20", "CCI(20)")]
        rows = ""
        for key, lab in labels:
            v = (d.get("values") or {}).get(key)
            rows += "<tr><td>%s</td><td class='num'>%s</td></tr>" % (
                lab, "%.1f" % v if isinstance(v, (int, float)) else "N/A")
        return ("<table class='kv'>" + rows + "</table>"
                "<div class='obosv'>%s</div>" % _h.escape(str(d.get("verdict"))))
    except Exception:
        return "<div class='note'>OBOS non disponibile</div>"


def _fv_html(sym):
    try:
        import html as _h
        from services._util import guess_category
        if guess_category(sym) != "equity":
            return "<div class='note'>fair value riservato alle equity</div>"
        from services.web import fair_value as _fvm
        d = _fvm.fair_value(sym)
        if not d.get("available"):
            return "<div class='note'>fair value non computabile (%s)</div>" % _h.escape(str(d.get("reason")))
        rows = ""
        for m in d.get("methods") or []:
            rows += ("<tr><td>%s</td><td class='num'>$%s</td><td class='num'>%+.1f%%</td></tr>"
                     % (_h.escape(m["label"]), format(m["value"], ","), m["delta_pct"]))
        return ("<table class='kv'><tr><th>Metodo</th><th>Fair value</th><th>Delta</th></tr>"
                + rows + "</table>"
                "<div class='obosv'>Composito: $%s (%+.1f%%) &mdash; %s</div>"
                % (format(d["fair_value"], ","), d["delta_pct"], _h.escape(str(d.get("verdict")))))
    except Exception:
        return "<div class='note'>fair value non disponibile</div>"


@app.get("/t/{sym}")
def ticker(sym: str, w: int = 0):
    sym = sanitize_sym(sym) or str(sym)
    rows_all = _ohlcv(sym)
    label = (_MACRO_LABELS.get(sym) or _MACRO_LABELS.get(sym.upper()) or (sym.upper(), ""))[0]
    last = rows_all[-1] if rows_all else None
    prev = rows_all[-2] if len(rows_all) > 1 else None
    chg = pct = None
    if last and last.get("close") is not None and prev and prev.get("close"):
        chg = last["close"] - prev["close"]
        pct = chg / prev["close"] * 100
    big = _axnum(last.get("close")) if last else "N/A"
    chg_txt = (f"{chg:+.2f}" if chg is not None else "N/A") + ((f"&nbsp;{pct:+.2f}%") if pct is not None else "")
    cls = "up2" if (chg or 0) > 0 else ("dn2" if (chg or 0) < 0 else "")
    stats_html = ""
    if last and last.get("open") is not None:
        voltxt = (f"{last['volume']:,.0f}" if last.get("volume") else "N/A")
        stats_html = ('<div class="tstat">'
                      f'<div>Open<b>{_axnum(last.get("open"))}</b></div>'
                      f'<div>High<b>{_axnum(last.get("high"))}</b></div>'
                      f'<div>Low<b>{_axnum(last.get("low"))}</b></div>'
                      f'<div>Vol<b>{voltxt}</b></div></div>')
    try:
        init_rows = rows_all[-(w if w > 0 else 64):]
        tv = tv_widget_html(sym)
        # Exclusive by construction: mapped symbols emit ONLY the official TV embed;
        # unmapped emit ONLY the self-hosted region. Exactly one chart surface exists per
        # symbol, so no client-side race or CDN timing can ever stack two charts.
        _fb_div = ('<div data-chart style="border:1px solid var(--border);border-radius:8px;'
                   'margin-bottom:14px"><div class="skel" style="height:460px">caricamento chart…</div></div>')
        fallback_chart = "" if tv else _fb_div
        html = (_tpl("ticker.html")
                .replace("__CSS__", _css_all())
                .replace("__SYMJS__", _jsonq(sym))
                .replace("__INITJSON__", json.dumps({"ohlcv": [_jrow(r) for r in init_rows]}, default=str))
                .replace("__LABEL__", label)
                .replace("__BIG__", big).replace("__CHGTXT__", chg_txt).replace("__CLS__", cls)
                .replace("__STATS__", stats_html)
                                .replace("__SEASON__", detail_sections.seasonality_html(sym))
                                .replace("__FIN__", detail_sections.financials_html(sym))
                                .replace("__OBOS__", _obos_html(sym))
                                .replace("__FV__", _fv_html(sym))
                                .replace("__FALLBACKCHART__", fallback_chart)
                                .replace("__TVWIDGET__", tv)
                                # Version-bust the two chart-critical script fetches so a page refresh can never be
                                # satisfied from an old cached copy (static assets otherwise carry only Last-Modified/ETag).
                                .replace('"/static/app.js"', '"/static/app.js?v=%d"' % _vtoken("app.js"))
                                .replace('"/static/lightweight-charts.standalone.production.js"',
                                        '"/static/lightweight-charts.standalone.production.js?v=%d"'
                                        % _vtoken("lightweight-charts.standalone.production.js")))
    except Exception:
        html = ("<!doctype html><html><body style='background:#0b0e13;color:#c9d4e3;font-family:monospace'>"
                f"worldfin {label} N/A</body></html>")
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


INGESTION = os.environ.get("WORLDFIN_INGESTION", "http://127.0.0.1:8001")


def _live_quote(sym):
    """Last close via Yahoo chart (range=5d) — mark fallback when the symbol has no
    lake coverage yet."""
    try:
        import requests
        ua = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/120 Safari/537.36"),
              "Accept": "application/json"}
        r = requests.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d",
            headers=ua, timeout=12)
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        ts = res["timestamp"]
        q = res["indicators"]["quote"][0]["close"]
        for i in range(len(ts) - 1, -1, -1):
            if q[i] is not None:
                return dt.datetime.utcfromtimestamp(ts[i]).strftime("%Y-%m-%d"), float(q[i])
    except Exception:
        pass
    return None


_CATALOG_FALLBACK = {
    "macro": [("CPIAUCSL", "CPI"), ("FEDFUNDS", "Fed Funds"), ("UNRATE", "Unemployment"),
              ("T10Y2Y", "10y-2y spread")],
    "index": [("GSPC", "S&P 500"), ("IXIC", "Nasdaq Comp"), ("DJI", "Dow Jones"), ("VIX", "VIX")],
    "commodity": [("CL=F", "WTI crude"), ("BZ=F", "Brent"), ("GC=F", "Gold"),
                  ("SI=F", "Silver"), ("HG=F", "Copper")],
    "crypto": [("BTC-USD", "Bitcoin"), ("ETH-USD", "Ethereum")],
    "fx": [("EURUSD=X", "EUR/USD"), ("USDJPY=X", "USD/JPY")],
}


def _catalog_local(category):
    return [{"symbol": s, "label": l, "category": category}
            for (s, l) in _CATALOG_FALLBACK.get((category or "").lower(), [])]


_ADD_JS = (
    '<script>function _sug(){var c=document.getElementById("add-cat").value;'
    'fetch("/catalog?category="+encodeURIComponent(c)).then(function(r){return r.json();}).then(function(d){'
    'var el=document.getElementById("add-sug");el.innerHTML="";'
    '(d||[]).forEach(function(x){var o=document.createElement("option");o.value=x.symbol;o.label=x.label;el.appendChild(o);});'
    '}).catch(function(){});}'
    'document.addEventListener("DOMContentLoaded",function(){document.getElementById("add-cat").addEventListener("change",_sug);_sug();});'
    'async function addSym(){var s=document.getElementById("add-sym").value.trim().toUpperCase();'
    'var c=document.getElementById("add-cat").value;var st=document.getElementById("add-st");'
    'if(!s){st.textContent="inserisci un simbolo";return}'
    'st.textContent="aggiungo "+s+"...";'
    'var r=await fetch("/add",{method:"POST",headers:{"Content-Type":"application/json"},'
    'body:JSON.stringify({symbol:s,category:c})});var d=await r.json();'
    'st.textContent=d.ok?("ok · "+(d.rows||0)+" righe"):("errore: "+(d.error||""));'
    'if(d.ok)setTimeout(function(){location.reload();},700);}'
    '</script>')


def _add_panel():
    cats = [("macro", "Macro"), ("index", "Indici"), ("commodity", "Materie prime"),
            ("crypto", "Crypto"), ("fx", "FX"), ("equity", "Equity")]
    opts = "".join(f'<option value="{v}">{l}</option>' for v, l in cats)
    return ('<div class="panel"><h3>Aggiungi dati / ricerca '
            '<span class="c-sub">estendi la copertura per categoria</span></h3>'
            '<div class="wf-bar">'
            f'<select id="add-cat">{opts}</select>'
            '<input id="add-sym" list="add-sug" placeholder="simbolo o ticker" style="width:150px">'
            '<datalist id="add-sug"></datalist>'
            '<button class="wf-btn" onclick="addSym()">aggiungi</button>'
            '<span id="add-st" class="c-sub"></span></div>' + _ADD_JS + '</div>')


class AddIn(BaseModel):
    symbol: str
    category: str = "equity"


@app.get("/catalog")
def catalog(category: str = ""):
    try:
        r = httpx.get(f"{INGESTION}/catalog", params={"category": category}, timeout=6)
        r.raise_for_status()
        return r.json()
    except Exception:
        return _catalog_local(category)


@app.post("/add")
@app.post("/add")
def add(ain: AddIn, request: Request):
    sym = sanitize_sym(str(getattr(ain, "symbol", "") or "").strip()).upper()
    if not sym:
        return {"ok": False, "error": "bad_symbol"}
    cat = (getattr(ain, "category", None) or request.query_params.get("cat") or "").lower() or guess_category(sym)
    res = _resolve_core(sym, cat)
    out = dict(res)
    out["ok"] = bool(out.get("exists")) or bool(out.get("just_downloaded"))
    out["watchlist_added"] = _wl_add(sym)
    out["watchlist"] = _wl_get()
    return out


# ---- Narrative / causal relationship panels ---------------------------------

_NARRATIVE_PAIRS = [
    {
        "title": "Materie prime \u2194 Obbligazioni",
        "symbols": ["CL=F", "DGS10"],
        "labels": ["WTI Crude (proxy commodities)", "US 10Y yield (bond prices inverse)"],
        "text": (
            "Quando i prezzi delle materie prime salgono \u2014 spesso per crescita economica e domanda pi\u00f9 alta, "
            "che alimenta l'inflazione \u2014 i prezzi obbligazionari tendono a scendere (rendimenti in rialzo). "
            "Il meccanismo: inflazione crescente spinge le banche centrali ad alzare i tassi; titoli esistenti con coupon "
            "pi\u00f9 bassi diventano meno attraenti, quindi il loro prezzo cala. In sintesi: materie prime \u2191 \u21d2 bond yields \u2191, "
            "bond prices \u2193."
        ),
        "direction": ("up", "up"),  # commodities up -> yields up
    },
    {
        "title": "Equity \u2194 Dollaro / FX",
        "symbols": ["SP500", "EURUSD=X"],
        "labels": ["S&P 500 (risk appetite)", "EUR/USD (DXY inverse)"],
        "text": (
            "In regime risk-on: gli investitori cercano rendimento e comprano equity; il dollaro tende a rafforzarsi "
            "(capitali verso USA, carry trade). EUR/USD scende. In risk-off: fuga verso safe-haven \u2014 equity \u2193, "
            "dollaro pu\u00f2 salire (safe haven) oppure indebolirsi se la causa \u00e8 recessione USA. La relazione pi\u00f9 stabile: "
            "equity \u2191 \u21d2 EUR/USD \u2193 (DXY up)."
        ),
        "direction": ("up", "down"),  # equity up -> EURUSD down
    },
    {
        "title": "Energia (petrolio) \u2194 Inflazione attesa (CPI)",
        "symbols": ["CL=F", "CPIAUCSL"],
        "labels": ["WTI Crude oil", "US CPI level"],
        "text": (
            "Il petrolio \u00e8 il principale input energetico dell'economia. Un rialzo sostenuto del greggio si trasmette "
            "ai prezzi al consumo con lag di 1\u20133 mesi (benzina, trasporti, energia industriale). CPI risente soprattutto "
            "della componente energetica e dei costi logistici. Petrolio \u2191 sostenuto \u21d2 CPI \u2191 (passthrough con lag)."
        ),
        "direction": ("up", "up"),  # oil up -> CPI up
    },
    {
        "title": "Oro \u2194 Tassi reali (DGS10 \u2212 CPI)",
        "symbols": ["GC=F", "DGS10"],
        "labels": ["Gold spot", "US 10Y nominal yield (proxy real rate)"],
        "text": (
            "L'oro non paga cedola: il suo costo opportunità \u00e8 il tasso reale. Quando i tassi reali salgono "
            "(nominal up, inflation down o flat), detenere oro diventa meno attraente \u2192 prezzo \u2193. "
            "Viceversa, tassi reali in calo (o negativi) spingono domanda per oro come riserva di valore. "
            "Relazione dominante: real yield \u2191 \u21d2 gold \u2193.",
        ),
        "direction": ("down", "up"),  # gold down when yields up
    },
    {
        "title": "Curva dei tassi (10y\u20132y) \u2194 Equity",
        "symbols": ["T10Y2Y", "SP500"],
        "labels": ["US 10y-2y spread", "S&P 500"],
        "text": (
            "La pendenza della curva \u00e8 il segnale macro pi\u00f9 seguito per crescita/recessione. Curva ripida (spread positivo): "
            "mercato prezza espansione, margini corporate in miglioramento \u21d2 equity \u2191. Inversione (spread negativo): "
            "storicamente precede recessioni di 6\u201318 mesi \u21d2 equity sotto pressione. Non \u00e8 meccanico, ma il segnale "
            "di regime: spread \u2193 \u21d2 risk-off su duration e equity.",
        ),
        "direction": ("up", "up"),  # curve steep -> equities up
    },
    {
        "title": "Materie prime \u2194 FX mercati emergenti",
        "symbols": ["CL=F", "USDCNY=X"],
        "labels": ["WTI Crude (commodity proxy)", "USD/CNY (EM terms of trade)"],
        "text": (
            "Paesi esportatori di commodities (Cina, Brasile, Russia, Golfo): quando i prezzi delle materie prime salgono, "
            "la bilancia commerciale migliora \u2192 domanda per valuta locale \u2192 apprezzamento. USD/CNY scende. "
            "Viceversa: commodity crash \u21d2 conto corrente in deficit \u21d2 pressione deprezzatoria sulla valuta EM. "
            "Commodities \u2191 \u21d2 USD/CNY \u2193 (terms of trade).",
        ),
        "direction": ("up", "down"),  # commodities up -> USDCNY down
    },
]


def _pct_change(sym, lookback=20):
    """Return % change over trailing `lookback` sessions for a symbol in the lake."""
    rows = _macro_rows(sym, lookback + 1)
    if len(rows) < 2:
        return None
    last = rows[-1][1]
    old = rows[0][1]  # oldest in window
    if last is None or old in (None, 0):
        return None
    return (last - old) / abs(old) * 100.0


def _narrative_panels():
    """Build the qualitative causal-relationship panels with live readings."""
    blocks = []
    for pair in _NARRATIVE_PAIRS:
        sym_a, sym_b = pair["symbols"]
        label_a, label_b = pair["labels"]
        pct_a = _pct_change(sym_a)
        pct_b = _pct_change(sym_b)
        val_a = _last_close(sym_a)
        val_b = _last_close(sym_b)

        # Determine consistency with the stated direction
        consistent_cls = ""
        consistent_txt = ""
        if pct_a is not None and pct_b is not None:
            dir_a, dir_b = pair["direction"]
            a_up = pct_a > 0.5
            b_up = pct_b > 0.5
            expected_b_up = (dir_b == "up")
            if dir_a == "up":
                consistent = a_up and ((b_up and expected_b_up) or (not b_up and not expected_b_up))
            else:
                consistent = (not a_up) and ((b_up and expected_b_up) or (not b_up and not expected_b_up))
            if consistent:
                consistent_cls = "up"
                consistent_txt = "\u2713 coerente con il meccanismo descritto"
            else:
                consistent_cls = "down"
                consistent_txt = "\u2717 divergente \u2014 verificare regime/contesto"

        def _reading(val, pct):
            if val is None:
                return '<span class="c-sub">no data</span>'
            vtxt = f"{val:,.2f}"
            if pct is not None:
                cls = "up" if pct > 0 else ("down" if pct < 0 else "")
                return f'{vtxt} <span class="{cls}">{pct:+.1f}%</span> <em class="c-sub">20s</em>'
            return vtxt

        block = (
            f'<div class="panel narr-panel">'
            f'<h3>{pair["title"]}</h3>'
            f'<p class="narr-text">{pair["text"]}</p>'
            f'<div class="narr-live">'
            f'<span><b>{label_a}</b>: {_reading(val_a, pct_a)}</span>'
            f'<span><b>{label_b}</b>: {_reading(val_b, pct_b)}</span>'
            f'</div>'
            + (f'<div class="narr-cons {consistent_cls}">{consistent_txt}</div>' if consistent_txt else '')
            + '</div>'
        )
        blocks.append(block)
    return '<div class="grid narr-grid">' + "".join(blocks) + '</div>'


def _macro_grid(limit=60):
    seen = []

    def add_sym(sym):
        if sym not in seen:
            seen.append(sym)

    for s in _MACRO_ORDER:
        add_sym(s)
    for f in glob.glob(os.path.join(LAKE, "fred_*.parquet")):
        sym = os.path.basename(f)[len("fred_"):-8]
        if sym not in _MACRO_LABELS and sym not in seen:
            add_sym(sym)
    return "".join(_card(s, limit) for s in seen)


def _market_breadth(limit=90):
    buckets = {}
    known = {}
    for cat, items in _CATALOG_FALLBACK.items():
        bset = set()
        for s, l in items:
            bset.add(s)
            known[s] = l
        buckets[cat] = bset
    present = []
    for f in glob.glob(os.path.join(LAKE, "mkt_*.parquet")):
        sym = os.path.basename(f)[len("mkt_"):-8]
        rows = _macro_rows(sym, limit)
        if len(rows) < 2:
            continue
        last, prev = rows[-1][1], rows[-2][1]
        if last is None or not prev:
            continue
        pct = (last - prev) / abs(prev) * 100.0
        present.append((sym, known.get(sym, sym), last, pct, rows))
    groups = {}
    for item in present:
        cat = next((c for c, sset in buckets.items() if item[0] in sset), "altro")
        groups.setdefault(cat, []).append(item)
    order = ["index", "commodity", "crypto", "fx", "altro"]
    titles = {"index": "Indici", "commodity": "Materie prime", "crypto": "Crypto",
              "fx": "FX", "altro": "Altro"}
    if not present:
        return _empty_state("Market breadth",
                            "Nessuna copertura indici/materie prime/crypto/FX nel lake — aggiungila dal pannello qui sopra.")
    blocks = []
    for cat in order:
        items = groups.get(cat)
        if not items:
            continue
        items.sort(key=lambda x: -abs(x[3]))
        rows_html = ""
        for sym, label, last, pct, rows in items:
            cls = "up" if pct > 0 else "down"
            col = "#3fd07a" if pct > 0 else "#ff6b6b"
            rows_html += (f'<a class="mv-row" href="/t/{sym}" style="text-decoration:none;color:inherit">'
                          f'<span class="mv-sym">{sym}</span>'
                          f'<span class="c-sub" style="flex:1;min-width:70px">{label}</span>'
                          f'<span class="mv-price">{last:,.2f}</span>'
                          f'<span class="mv-pct {cls}">{pct:+.2f}%</span></a>')
        blocks.append(f'<div><div class="mv-h">{titles[cat]}</div>{rows_html}</div>')
    last_date = max(x[4][-1][0] for x in present)
    return (f'<div class="panel"><h3>Indici · materie prime · crypto · FX '
            f'<span class="c-sub">variazione % ultima sessione</span></h3>'
            f'<div class="mv-cols">{"".join(blocks)}</div>'
            f'<div class="c-date">last session {last_date}</div></div>')


_orig_last_close = _last_close


def _mark(sym):
    v = _orig_last_close(sym)
    if v is not None:
        return v
    q = _live_quote(sym)
    return None if q is None else q[1]


_last_close = _mark

# ---- Download-on-demand + watchlist + static/templates wiring -------------
import math as _m
import threading as _th
import importlib.util as _ilu
from services._util import guess_category

def _load_local(rel):
    p = os.path.normpath(os.path.join(os.path.dirname(__file__), rel))
    spec = _ilu.spec_from_file_location("wf_" + os.path.basename(p)[:-3], p)
    m = _ilu.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

try:
    from services.web import watchlist as _wlmod
except Exception:
    try:
        from . import watchlist as _wlmod
    except Exception:
        _wlmod = None

_WL_PATH = os.path.join(LAKE, "watchlist.json")

def _wl_get():
    try:
        return _wlmod.get(_WL_PATH)
    except Exception:
        return []

def _wl_add(s):
    try:
        return bool(_wlmod.add(s, _WL_PATH))
    except Exception:
        return False

def _wl_rem(s):
    try:
        return bool(_wlmod.remove(s, _WL_PATH))
    except Exception:
        return False

_INFLIGHT = set()
_GLOCK = _th.Lock()
_GSEM = _th.BoundedSemaphore(2)

def _sc(v):
    if v is None:
        return None
    try:
        if isinstance(v, float) and not _m.isfinite(v):
            return None
    except Exception:
        pass
    tn = type(v).__name__
    if "Timestamp" in tn or "datetime" in tn or "Date" in tn:
        try:
            return pd.Timestamp(v).strftime("%Y-%m-%d")
        except Exception:
            return str(v)[:10]
    return v

def _jrow(r):
    return {k: _sc(v) for k, v in r.items()}

def _dump(x):
    for mname in ("model_dump", "dict"):
        f = getattr(x, mname, None)
        if callable(f):
            try:
                return f()
            except Exception:
                pass
    return dict(x)

def _jsonq(s):
    return json.dumps(str(s))[1:-1]

def _tpl(name):
    with open(os.path.join(os.path.dirname(__file__), "templates", name), encoding="utf-8") as f:
        return f.read()

def _vtoken(fname):
    """mtime-based version token for cache-busting chart-critical static fetches."""
    return int(os.path.getmtime(os.path.join(os.path.dirname(__file__), "static", fname)))


def _css_all():
    base = os.path.join(os.path.dirname(__file__), "static")
    out = []
    for fn in ("base.css", "pro.css", "app.css"):
        try:
            with open(os.path.join(base, fn), encoding="utf-8") as f:
                out.append(f.read())
        except Exception:
            pass
    return "\n".join(out)

def _syms():
    try:
        return [s.symbol for s in series()]
    except Exception:
        return []

def _resolve_core(sym, cat):
    try:
        bars = preview(sym, n=10)
        if bars:
            return {"exists": True, "rows": [_jrow(_dump(b)) for b in bars]}
    except Exception:
        pass
    with _GLOCK:
        if sym in _INFLIGHT:
            return {"exists": False, "reason": "in_flight"}
        _INFLIGHT.add(sym)
    got = False
    try:
        got = _GSEM.acquire(blocking=False)
        if not got:
            return {"exists": False, "reason": "busy"}
        r = httpx.post(f"{INGESTION}/pull/symbol", json={"symbol": sym, "category": cat}, timeout=300)
        d = {}
        try:
            if r.status_code == 200:
                d = r.json()
        except Exception:
            pass
        if d.get("ok"):
            return {"exists": True, "just_downloaded": True, "rows": d.get("rows", 0)}
        return {"exists": False, "reason": "not_found"}
    except Exception:
        return {"exists": False, "reason": "error"}
    finally:
        if got:
            _GSEM.release()
        with _GLOCK:
            _INFLIGHT.discard(sym)

@app.get("/resolve/{sym}")
def resolve(sym: str, cat: str = ""):
    c = (cat or "").lower() or guess_category(sym)
    return _resolve_core(sanitize_sym(str(sym).strip()).upper(), c)

@app.api_route("/watchlist", methods=["GET", "POST", "DELETE"])
async def watchlist(request: Request):
    if request.method == "GET":
        return {"symbols": _wl_get()}
    sym = ""
    try:
        body = await request.json()
        sym = str(body.get("symbol") or "") if isinstance(body, dict) else ""
    except Exception:
        pass
    sym = (sym or request.query_params.get("sym") or "").strip().upper()
    ok = _wl_add(sym) if request.method == "POST" else _wl_rem(sym)
    return {"ok": bool(ok), "symbols": _wl_get()}

try:
    from starlette.staticfiles import StaticFiles as _SF
    app.mount("/static", _SF(directory=os.path.join(os.path.dirname(__file__), "static")), name="static")
except Exception:
    pass


# ---------------------------------------------------------------------------
# Per-company augmentation endpoints (spec §4.2/§7) — appended 2026-09-18.
# Every computation is scoped to the requested company's own lake series/data;
# pulls are lazy with TTL caches and degrade gracefully, never a 500.
from services.web import screener as _scr          # noqa: E402
from services.web import external_pulls as _xp     # noqa: E402


@app.get("/tick/{sym}/obos")
def tick_obos(sym):
    from services.web.obos import obos
    try:
        return obos(str(sym))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "sym": sym, "error": type(e).__name__}


@app.get("/screen/obos")
def screen_obos(rsi_min=None, rsi_max=None, limit=50):
    try:
        return _scr.obos_screen(rsi_min, rsi_max, int(limit))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/screener/query")
def screener_query(market_cap_min=None, pe_max=None, rsi_min=None, rsi_max=None,
                   sort=None, direction=None, limit=None):
    body = {k: v for k, v in dict(market_cap_min=market_cap_min, pe_max=pe_max,
                                 rsi_min=rsi_min, rsi_max=rsi_max, sort=sort,
                                 dir=direction, limit=limit).items() if v not in (None, "")}
    try:
        return _scr.screener_query(body)
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/rankings")
def rankings():
    try:
        return _scr.rankings()
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/tick/{sym}/insider")
def tick_insider(sym, range="90d"):
    try:
        return _xp.insider_pull(str(sym), _xp._days(range))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "sym": sym, "error": type(e).__name__}


@app.get("/screen/insider")
def screen_insider(min_net_buy=None, days=90):
    try:
        return _xp.insider_screen(min_net_buy, int(days))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/calendar/earnings")
def calendar_earnings(symbols=None, days=30):
    try:
        return _xp.earnings_calendar(symbols, int(days))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/tick/{sym}/political")
def tick_political(sym, range="90d"):
    try:
        return _xp.political_pull(str(sym), _xp._days(range))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "sym": sym, "error": type(e).__name__}


@app.get("/news/sentiment")
def news_sentiment(symbols=None, window="7d"):
    from services.web.news import fetch_ticker_news
    from services.web.screener import universe as _uni
    syms = ([s.strip().upper() for s in str(symbols).split(",") if s.strip()]
            if symbols else _uni())
    out, errs = [], []
    for sym in syms[:25]:
        try:
            items = fetch_ticker_news(sym, limit=10) or []
        except Exception as e:  # noqa: BLE001 - never a 500
            errs.append("%s:%s" % (sym, type(e).__name__))
            continue
        scored = []
        for it in items if isinstance(items, list) else []:
            txt = ("%s %s" % (((it.get("title") if isinstance(it, dict) else str(it)) or ""),
                              ((it.get("summary") if isinstance(it, dict) else "") or "")))
            sc, lab = _scr.sentiment_score(txt)
            scored.append({"text": txt[:200], "score": sc, "label": lab})
        mean = round(sum(x["score"] for x in scored) / len(scored), 3) if scored else None
        out.append({"sym": sym, "n_headlines": len(scored), "mean_score": mean,
                    "bullish": sum(1 for x in scored if x["label"] == "bullish"),
                    "bearish": sum(1 for x in scored if x["label"] == "bearish"),
                    "headlines": scored[:8]})
    return {"ok": True, "rows": out, "meta": {"errors": errs}}


@app.post("/news/summarize")
def news_summarize(payload: dict):
    try:
        return _scr.extractive_summary(str((payload or {}).get("text") or ""))
    except Exception as e:  # noqa: BLE001 - never a 500
        return {"ok": False, "error": type(e).__name__}


@app.get("/screen/pattern")
def screen_pattern(min_robustness=None, limit=25):
    import json as _json
    import time as _time
    from pathlib import Path as _P
    disk = _P(__file__).resolve().parents[2] / "lake" / "screen_pattern.json"
    try:
        if disk.exists():
            c = _json.loads(disk.read_text())
            if _time.time() - float(c.get("pulled_at", 0)) < 6 * 3600:
                return {k: v for k, v in c.items() if k != "pulled_at"}
    except Exception:
        pass
    from services.web.pattern import compute_pattern
    from services.web.screener import _closes as _cl, universe as _uni2
    rows, partial = [], False
    deadline = _time.monotonic() + 30
    for sym in _uni2():
        closes = _cl(sym)
        if not closes:
            continue
        try:
            d = compute_pattern(closes, k=21, horizon=21) or {}
        except Exception:  # noqa: BLE001 - never a 500
            continue
        rows.append({"sym": sym, "robustness": d.get("robustness"),
                     "probability": d.get("probability"),
                     "scenario_bull": d.get("scenario_bull"),
                     "scenario_bear": d.get("scenario_bear")})
        if _time.monotonic() > deadline:
            partial = True
            break
    if min_robustness not in (None, ""):
        try:
            v = float(min_robustness)
            rows = [r for r in rows if r.get("robustness") is not None and r["robustness"] >= v]
        except Exception:
            pass
    rows.sort(key=lambda r: -(r.get("robustness") or 0))
    out = {"ok": True, "rows": rows[:max(1, int(limit))], "meta": {"partial": partial}}
    if not partial:
        try:
            disk.write_text(_json.dumps({"pulled_at": _time.time(), **out}))
        except Exception:
            pass
    return out


@app.get("/screen/seasonality")
def screen_seasonality(month=None, min_win_rate=None, limit=25):
    from services.web.seasonality import compute_seasonality
    from services.web.screener import _closes as _cl3, universe as _uni3
    rows = []
    for sym in _uni3():
        closes = _cl3(sym)
        if not closes:
            continue
        try:
            d = compute_seasonality(closes) or {}
        except Exception:  # noqa: BLE001 - never a 500
            continue
        rows.append({"sym": sym, "best_month": d.get("best_month"),
                     "worst_month": d.get("worst_month")})
    if month not in (None, ""):
        rows = [r for r in rows if str(r.get("best_month")).lower().startswith(str(month).lower())]
    rows.sort(key=lambda r: str(r.get("sym")))
    return {"ok": True, "rows": rows[:max(1, int(limit))],
            "meta": {"note": "min_win_rate requires per-month win stats; coarse filter only"}}
