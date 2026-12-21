"""Public SSR SEO pages, sitemap.xml, robots.txt, and Open Graph assets for WorldFin.space."""

from __future__ import annotations

import datetime as dt
import html
import json
import urllib.parse
from typing import Any, Dict, List, Optional


BASE_URL = "https://worldfin.space"


def build_og_svg() -> str:
    """Return a crisp 1200x630 SVG social card for Open Graph / Twitter previews."""
    return """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#07090e"/>
      <stop offset="55%" stop-color="#0e131f"/>
      <stop offset="100%" stop-color="#090d16"/>
    </linearGradient>
    <linearGradient id="accent" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="50%" stop-color="#4f8cff"/>
      <stop offset="100%" stop-color="#a855f7"/>
    </linearGradient>
    <radialGradient id="glow" cx="50%" cy="20%" r="60%">
      <stop offset="0%" stop-color="rgba(79,140,255,0.28)"/>
      <stop offset="100%" stop-color="rgba(79,140,255,0)"/>
    </radialGradient>
  </defs>
  <rect width="1200" height="630" fill="url(#bg)"/>
  <rect width="1200" height="630" fill="url(#glow)"/>
  <rect x="64" y="64" width="68" height="68" rx="16" fill="url(#accent)"/>
  <path d="M80 112 L94 90 L106 104 L118 82" fill="none" stroke="#ffffff" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="152" y="108" fill="#ffffff" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="38" font-weight="800" letter-spacing="-0.8">WorldFin<tspan fill="#38bdf8">.space</tspan></text>
  <rect x="64" y="172" width="380" height="36" rx="18" fill="rgba(56,189,248,0.12)" stroke="rgba(56,189,248,0.35)"/>
  <text x="84" y="196" fill="#38bdf8" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="16" font-weight="700" letter-spacing="1.2">QUANTITATIVE INTELLIGENCE TERMINAL</text>
  <text x="64" y="286" fill="#ffffff" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="60" font-weight="800" letter-spacing="-1.5">Institutional analysis,</text>
  <text x="64" y="360" fill="url(#accent)" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="60" font-weight="800" letter-spacing="-1.5">finally transparent.</text>
  <text x="64" y="432" fill="#94a3b8" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="25">Multi-Model DCF Fair Value · Smart Money Concepts · 10Y Seasonality</text>
  <text x="64" y="472" fill="#94a3b8" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="25">Altman Z / Piotroski F · US Congress Stock Trades · BYOK AI Analyst</text>
  <rect x="64" y="528" width="1072" height="2" fill="rgba(255,255,255,0.1)"/>
  <text x="64" y="566" fill="#cbd5e1" font-family="JetBrains Mono,Consolas,monospace" font-size="20">https://worldfin.space</text>
  <text x="1136" y="566" text-anchor="end" fill="#10b981" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="20" font-weight="700">PUBLIC ACCESS · FREE TERMINAL</text>
</svg>"""


def build_robots_txt() -> str:
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Allow: /stock/\n"
        "Allow: /t/\n"
        "Allow: /political-trades\n"
        "Allow: /methodology\n"
        "Allow: /evidence\n"
        "Disallow: /api/\n"
        "Disallow: /admin/\n"
        f"Sitemap: {BASE_URL}/sitemap.xml\n"
    )


def build_sitemap_xml(symbols: List[str]) -> str:
    today = dt.datetime.utcnow().strftime("%Y-%m-%d")
    urls: List[tuple[str, str, str]] = [
        (f"{BASE_URL}/", "daily", "1.0"),
        (f"{BASE_URL}/political-trades", "daily", "0.9"),
        (f"{BASE_URL}/methodology", "weekly", "0.8"),
        (f"{BASE_URL}/evidence", "weekly", "0.7"),
    ]
    seen = set()
    for raw_sym in symbols:
        sym = str(raw_sym or "").strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        encoded = urllib.parse.quote(sym, safe=".-")
        urls.append((f"{BASE_URL}/stock/{encoded}", "daily", "0.8"))
        if len(urls) >= 1000:
            break

    items_xml = "\n".join(
        f"  <url>\n"
        f"    <loc>{html.escape(loc)}</loc>\n"
        f"    <lastmod>{today}</lastmod>\n"
        f"    <changefreq>{freq}</changefreq>\n"
        f"    <priority>{prio}</priority>\n"
        f"  </url>"
        for loc, freq, prio in urls
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{items_xml}\n"
        "</urlset>\n"
    )


_SEO_BASE_CSS = """
:root{
  --bg:#08090b; --surface:#0e1013; --surface2:#14171b; --border:#1f242a;
  --text:#f2f4f7; --text2:#a3aab4; --muted:#6b7280; --accent:#4f8cff;
  --cyan:#38bdf8; --pos:#10b981; --neg:#f43f5e; --warn:#f59e0b;
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;line-height:1.55;-webkit-font-smoothing:antialiased}
a{color:var(--cyan);text-decoration:none}
a:hover{text-decoration:underline}
.topbar{position:sticky;top:0;z-index:20;background:rgba(8,9,11,0.88);backdrop-filter:blur(12px);border-bottom:1px solid var(--border);padding:12px 20px}
.topbar-in{max-width:1160px;margin:0 auto;display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-weight:800;font-size:17px;color:#fff;text-decoration:none}
.brand-mark{width:28px;height:28px;border-radius:7px;background:linear-gradient(135deg,#38bdf8,#4f8cff,#8b5cf6);display:grid;place-items:center;font-size:13px;font-weight:800;color:#fff}
.navlinks{display:flex;align-items:center;gap:16px;font-size:13px;color:var(--text2);flex-wrap:wrap}
.cta{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:8px;background:linear-gradient(135deg,#38bdf8,#2563eb);color:#fff;font-weight:700;font-size:13px;text-decoration:none}
.cta:hover{text-decoration:none;opacity:0.93}
.wrap{max-width:1160px;margin:0 auto;padding:24px 20px 56px}
.crumb{font-size:12px;color:var(--muted);margin-bottom:14px}
.hero{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:22px;margin-bottom:18px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:16px}
.hero h1{margin:0 0 6px;font-size:clamp(22px,3.2vw,32px);line-height:1.2;letter-spacing:-0.02em}
.price-box{text-align:right}
.price-big{font-size:30px;font-weight:800;font-variant-numeric:tabular-nums}
.chg-pos{color:var(--pos);font-weight:700}
.chg-neg{color:var(--neg);font-weight:700}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px;margin-bottom:18px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px}
.card h2{margin:0 0 12px;font-size:16px;font-weight:700;border-bottom:1px solid var(--border);padding-bottom:8px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:8px 10px;border-bottom:1px solid var(--border);text-align:left}
th{color:var(--text2);font-size:11px;text-transform:uppercase;letter-spacing:0.05em}
.num{text-align:right;font-variant-numeric:tabular-nums}
.obosv{margin-top:10px;padding:8px 10px;border-radius:8px;background:var(--surface2);font-weight:700;font-size:13px;color:var(--cyan)}
.note{color:var(--muted);font-size:13px}
.pill-row{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.pill{padding:5px 10px;border-radius:999px;background:var(--surface2);border:1px solid var(--border);font-size:12px;color:var(--text2)}
.footer{margin-top:36px;padding-top:18px;border-top:1px solid var(--border);font-size:12px;color:var(--muted);display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px}
"""


def _topbar_html(cta_href: str, cta_label: str) -> str:
    return f"""<header class="topbar">
  <div class="topbar-in">
    <a class="brand" href="/">
      <span class="brand-mark">W</span>
      <span>WorldFin<span style="color:#38bdf8">.space</span></span>
    </a>
    <nav class="navlinks">
      <a href="/">Terminale Live</a>
      <a href="/political-trades">Political Trades</a>
      <a href="/methodology">Metodologia</a>
      <a href="/evidence">Evidenza Econometrica</a>
    </nav>
    <a class="cta" href="{html.escape(cta_href)}">{html.escape(cta_label)}</a>
  </div>
</header>"""


def _footer_html() -> str:
    popular = ["AAPL", "NVDA", "MSFT", "TSLA", "AMZN", "META", "GOOGL", "BTC-USD", "GC=F"]
    links = " ".join(
        f'<a class="pill" href="/stock/{urllib.parse.quote(s, safe=".-")}">{html.escape(s)}</a>'
        for s in popular
    )
    return f"""<div class="card" style="margin-top:20px;">
  <h2>Analisi Quantitative Popolari su WorldFin</h2>
  <div class="pill-row">{links}</div>
</div>
<footer class="footer">
  <div>&copy; 2026 WorldFin.space &middot; Analisi finanziaria quantitativa trasparente. I contenuti hanno scopo esclusivamente informativo e non costituiscono consulenza finanziaria.</div>
  <div>Contatti: <a href="mailto:info@worldfin.space">info@worldfin.space</a> &middot; <a href="/methodology">Metodologia &amp; Disclaimer</a></div>
</footer>"""


def render_stock_seo_page(
    sym: str,
    label: str,
    ohlcv_rows: List[Dict[str, Any]],
    fv_html: str,
    obos_html: str,
    season_html: str,
    fin_html: str,
    solidity_data: Optional[Dict[str, Any]] = None,
) -> str:
    sym_u = sym.upper().strip()
    sym_enc = urllib.parse.quote(sym_u, safe=".-")
    canonical = f"{BASE_URL}/stock/{sym_enc}"
    terminal_link = f"/#/instrument/{sym_enc}"

    last = ohlcv_rows[-1] if ohlcv_rows else None
    prev = ohlcv_rows[-2] if len(ohlcv_rows) > 1 else None
    price_str = "N/A"
    chg_str = ""
    chg_cls = ""
    if last and last.get("close") is not None:
        close_v = float(last["close"])
        price_str = f"${close_v:,.2f}"
        if prev and prev.get("close"):
            prev_v = float(prev["close"])
            diff = close_v - prev_v
            pct = (diff / prev_v) * 100.0 if prev_v else 0.0
            chg_str = f"{diff:+.2f} ({pct:+.2f}%)"
            chg_cls = "chg-pos" if diff >= 0 else "chg-neg"

    stats_cells = ""
    if last:
        stats_cells = (
            f'<div class="pill-row">'
            f'<span class="pill">Open: <b>${float(last.get("open") or 0):,.2f}</b></span>'
            f'<span class="pill">High: <b>${float(last.get("high") or 0):,.2f}</b></span>'
            f'<span class="pill">Low: <b>${float(last.get("low") or 0):,.2f}</b></span>'
            f'<span class="pill">Volume: <b>{int(last.get("volume") or 0):,}</b></span>'
            f'<span class="pill">Data: <b>{html.escape(str(last.get("date") or "")[:10])}</b></span>'
            f"</div>"
        )

    solidity_html = '<div class="note">Metriche di solidità di bilancio disponibili nel terminale per le azioni USA.</div>'
    if isinstance(solidity_data, dict) and solidity_data.get("ok"):
        az = solidity_data.get("altman_z") or {}
        pf = solidity_data.get("piotroski_f") or {}
        bm = solidity_data.get("beneish_m") or {}
        solidity_html = (
            "<table>"
            f"<tr><td>Altman Z-Score (Rischio Default)</td><td class='num'><b>{html.escape(str(az.get('score', 'N/A')))}</b></td><td>{html.escape(str(az.get('badge', '')))}</td></tr>"
            f"<tr><td>Piotroski F-Score (Salute Contabile)</td><td class='num'><b>{html.escape(str(pf.get('text', 'N/A')))}</b></td><td>{html.escape(str(pf.get('badge', '')))}</td></tr>"
            f"<tr><td>Beneish M-Score (Qualità Utili)</td><td class='num'><b>{html.escape(str(bm.get('score', 'N/A')))}</b></td><td>{html.escape(str(bm.get('badge', '')))}</td></tr>"
            "</table>"
        )

    title = f"{sym_u} ({label}) — Fair Value DCF, Stagionalità & Analisi Quantitativa | WorldFin"
    desc = (
        f"Analisi quantitativa completa di {sym_u} ({label}): prezzo {price_str}, "
        f"Fair Value multi-modello (DCF 2-Stage, Peter Lynch, EVA), oscillatori OBOS (RSI, Stocastico, CCI), "
        f"stagionalità storica a 10 anni e solidità di bilancio Altman/Piotroski su WorldFin."
    )

    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": title,
            "description": desc,
            "url": canonical,
            "isPartOf": {"@type": "WebSite", "name": "WorldFin", "url": BASE_URL},
            "breadcrumb": {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "WorldFin", "item": BASE_URL},
                    {"@type": "ListItem", "position": 2, "name": f"{sym_u} Analysis", "item": canonical},
                ],
            },
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}" />
<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1" />
<link rel="canonical" href="{html.escape(canonical)}" />
<meta name="google-site-verification" content="FGVgv_ufMZHZD_yL2SCWF3suiZlobVHrFpGDGC98x54" />
<meta property="og:type" content="website" />
<meta property="og:site_name" content="WorldFin" />
<meta property="og:title" content="{html.escape(title)}" />
<meta property="og:description" content="{html.escape(desc)}" />
<meta property="og:url" content="{html.escape(canonical)}" />
<meta property="og:image" content="{BASE_URL}/og-image.svg" />
<meta name="twitter:card" content="summary_large_image" />
<meta name="twitter:title" content="{html.escape(title)}" />
<meta name="twitter:description" content="{html.escape(desc)}" />
<meta name="twitter:image" content="{BASE_URL}/og-image.svg" />
<script type="application/ld+json">{ld_json}</script>
<style>{_SEO_BASE_CSS}</style>
</head>
<body>
{_topbar_html(terminal_link, f"Apri {sym_u} nel Terminale →")}
<main class="wrap">
  <div class="crumb"><a href="/">WorldFin</a> &rsaquo; Mercati &rsaquo; <span>{html.escape(sym_u)}</span></div>
  <section class="hero">
    <div>
      <h1>{html.escape(sym_u)} &mdash; {html.escape(label)}</h1>
      <p style="margin:0;color:var(--text2);font-size:14px;">Scheda quantitativa pubblica: Fair Value DCF, Solidità aziendale, Oscillatori Momentum e Stagionalità decennale.</p>
      {stats_cells}
    </div>
    <div class="price-box">
      <div class="price-big">{html.escape(price_str)}</div>
      <div class="{chg_cls}">{html.escape(chg_str)}</div>
      <div style="margin-top:10px;">
        <a class="cta" href="{html.escape(terminal_link)}">Grafici SMC &amp; AI Analyst →</a>
      </div>
    </div>
  </section>

  <div class="grid">
    <section class="card">
      <h2>Fair Value Intrinseco (4 Modelli)</h2>
      {fv_html}
    </section>
    <section class="card">
      <h2>Solidità di Bilancio (Z / F / M Score)</h2>
      {solidity_html}
    </section>
    <section class="card">
      <h2>Oscillatori OBOS &amp; Momentum</h2>
      {obos_html}
    </section>
    <section class="card">
      <h2>Stagionalità Storica</h2>
      {season_html}
    </section>
  </div>

  <section class="card">
    <h2>Fondamentali &amp; Profilo Societario</h2>
    {fin_html}
  </section>

  {_footer_html()}
</main>
</body>
</html>"""


def render_political_trades_seo_page(trades_data: Dict[str, Any]) -> str:
    canonical = f"{BASE_URL}/political-trades"
    title = "US Congress & Nancy Pelosi Stock Trades Tracker (STOCK Act) | WorldFin"
    desc = (
        "Monitoraggio pubblico in tempo reale delle operazioni azionarie dichiarate dai membri del Congresso USA "
        "(Nancy Pelosi, Senato e Camera) secondo lo STOCK Act su WorldFin."
    )
    trades = (trades_data or {}).get("trades") or []
    rows_html = ""
    for tr in trades[:60]:
        sym = str(tr.get("symbol") or "").upper()
        sym_link = f'<a href="/stock/{urllib.parse.quote(sym, safe=".-")}"><b>{html.escape(sym)}</b></a>' if sym else "-"
        tx = str(tr.get("tx_type") or tr.get("tx_type_label") or "")
        tx_cls = "chg-pos" if "BUY" in tx.upper() else ("chg-neg" if "SELL" in tx.upper() else "")
        rows_html += (
            "<tr>"
            f"<td>{html.escape(str(tr.get('filing_date') or tr.get('tx_date') or ''))}</td>"
            f"<td><b>{html.escape(str(tr.get('politician') or ''))}</b><br><span style='font-size:11px;color:var(--muted)'>{html.escape(str(tr.get('party') or ''))} &middot; {html.escape(str(tr.get('chamber') or ''))}</span></td>"
            f"<td>{sym_link}</td>"
            f"<td class='{tx_cls}'>{html.escape(tx)}</td>"
            f"<td>{html.escape(str(tr.get('amount_range') or ''))}</td>"
            f"<td>{html.escape(str(tr.get('owner') or ''))}</td>"
            "</tr>"
        )
    if not rows_html:
        rows_html = "<tr><td colspan='6' class='note'>Nessuna operazione disponibile al momento.</td></tr>"

    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Dataset",
            "name": title,
            "description": desc,
            "url": canonical,
            "creator": {"@type": "Organization", "name": "WorldFin", "url": BASE_URL},
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}" />
<meta name="robots" content="index, follow" />
<link rel="canonical" href="{canonical}" />
<meta name="google-site-verification" content="FGVgv_ufMZHZD_yL2SCWF3suiZlobVHrFpGDGC98x54" />
<meta property="og:type" content="website" />
<meta property="og:site_name" content="WorldFin" />
<meta property="og:title" content="{html.escape(title)}" />
<meta property="og:description" content="{html.escape(desc)}" />
<meta property="og:url" content="{canonical}" />
<meta property="og:image" content="{BASE_URL}/og-image.svg" />
<meta name="twitter:card" content="summary_large_image" />
<script type="application/ld+json">{ld_json}</script>
<style>{_SEO_BASE_CSS}</style>
</head>
<body>
{_topbar_html("/#/political", "Apri Tracker Interattivo →")}
<main class="wrap">
  <div class="crumb"><a href="/">WorldFin</a> &rsaquo; Flussi Istituzionali &rsaquo; <span>Political Trades</span></div>
  <section class="hero">
    <div>
      <h1>US Congress &amp; Nancy Pelosi Stock Trades</h1>
      <p style="margin:0;color:var(--text2);font-size:14px;">Dichiarazioni ufficiali STOCK Act (Form PTR) della Camera e del Senato USA, aggiornate e collegabili alle schede quantitative dei titoli.</p>
    </div>
    <a class="cta" href="/#/political">Filtra nel Terminale →</a>
  </section>
  <section class="card" style="overflow-x:auto;">
    <h2>Ultime Operazioni Dichiarate ({len(trades)})</h2>
    <table>
      <thead>
        <tr><th>Data Filing</th><th>Politico</th><th>Ticker</th><th>Operazione</th><th>Controvalore</th><th>Titolare</th></tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
  </section>
  {_footer_html()}
</main>
</body>
</html>"""


def render_methodology_seo_page() -> str:
    canonical = f"{BASE_URL}/methodology"
    title = "Metodologia Quantitativa, Modelli DCF & Trasparenza | WorldFin"
    desc = (
        "Come funzionano i modelli quantitativi di WorldFin: Fair Value DCF a 2 stadi, Formula di Peter Lynch, "
        "EVA, Smart Money Concepts (FVG/OB/BOS), Altman Z-Score, Piotroski F-Score, Beneish M-Score e curva dei tassi Nelson-Siegel."
    )
    ld_json = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": title,
            "description": desc,
            "url": canonical,
            "publisher": {"@type": "Organization", "name": "WorldFin", "url": BASE_URL},
        },
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}" />
<meta name="robots" content="index, follow" />
<link rel="canonical" href="{canonical}" />
<meta name="google-site-verification" content="FGVgv_ufMZHZD_yL2SCWF3suiZlobVHrFpGDGC98x54" />
<meta property="og:type" content="article" />
<meta property="og:site_name" content="WorldFin" />
<meta property="og:title" content="{html.escape(title)}" />
<meta property="og:description" content="{html.escape(desc)}" />
<meta property="og:url" content="{canonical}" />
<meta property="og:image" content="{BASE_URL}/og-image.svg" />
<script type="application/ld+json">{ld_json}</script>
<style>{_SEO_BASE_CSS}</style>
</head>
<body>
{_topbar_html("/", "Apri Terminale WorldFin →")}
<main class="wrap">
  <div class="crumb"><a href="/">WorldFin</a> &rsaquo; Documentazione &rsaquo; <span>Metodologia</span></div>
  <section class="hero">
    <div>
      <h1>Metodologia Quantitativa &amp; Trasparenza</h1>
      <p style="margin:0;color:var(--text2);font-size:14px;">Tutti i calcoli di WorldFin sono deterministici, riproducibili su dati storici locali e separati dai modelli linguistici AI (BYOK).</p>
    </div>
    <a class="cta" href="/">Esplora i Mercati →</a>
  </section>
  <div class="grid">
    <article class="card">
      <h2>1. Fair Value Multi-Modello</h2>
      <p class="note" style="color:var(--text2)">La stima intrinseca combina quattro approcci indipendenti: <b>2-Stage Discounted Cash Flow (DCF)</b>, <b>Formula di Peter Lynch</b> (PEG-adjusted growth valuation), <b>Economic Value Added (EVA)</b> rispetto al WACC e multiplo <b>EV/Sales</b> normalizzato sul settore.</p>
    </article>
    <article class="card">
      <h2>2. Solidità di Bilancio &amp; Qualità Utili</h2>
      <p class="note" style="color:var(--text2)">Valutazione contabile rigorosa tramite <b>Altman Z-Score</b> (probabilità di distress finanziario), <b>Piotroski F-Score</b> (9 criteri su profittabilità, leva e efficienza) e <b>Beneish M-Score</b> per individuare potenziali anomalie negli utili.</p>
    </article>
    <article class="card">
      <h2>3. Smart Money Concepts &amp; Momentum</h2>
      <p class="note" style="color:var(--text2)">Rilevamento algoritmico di <b>Fair Value Gaps (FVG)</b>, <b>Order Blocks (OB)</b> e <b>Break of Structure (BOS)</b>, combinato con consenso OBOS su RSI (14), Stocastico (%K/%D), Williams %R e CCI (20).</p>
    </article>
    <article class="card">
      <h2>4. Stagionalità, k-NN &amp; Curva Nelson-Siegel</h2>
      <p class="note" style="color:var(--text2)">Matrice stagionale mensile su 10 anni, ricerca di pattern frattali analoghi tramite <b>k-Nearest Neighbors</b> e fitting parametrico <b>Nelson-Siegel</b> sulla curva dei Treasury USA (spread 10Y-2Y e regime macro).</p>
    </article>
    <article class="card">
      <h2>5. AI Analyst BYOK (Bring Your Own Key)</h2>
      <p class="note" style="color:var(--text2)">La piattaforma pubblica è gratuita e usa il motore quantitativo locale deterministico. Chi desidera sintesi LLM personalizzate (Google Gemini, DeepSeek, OpenRouter) può collegare la propria API Key salvata localmente nel browser, senza condividerla con il server.</p>
    </article>
    <article class="card">
      <h2>6. Disclaimer Finanziario &amp; Contatti</h2>
      <p class="note" style="color:var(--text2)">WorldFin è uno strumento di ricerca quantitativa e informazione statistica. Non fornisce consulenza finanziaria personalizzata né sollecitazione al pubblico risparmio. Contatto: <a href="mailto:info@worldfin.space">info@worldfin.space</a>.</p>
    </article>
  </div>
  {_footer_html()}
</main>
</body>
</html>"""
