"""worldfin -> TradingView symbol mapping + widget builder.

TradingView uses its own ticker vocabulary (OIL, GOLD, EURUSD, BTCUSD...),
not the Yahoo/Stooq/lake symbols (CL=F, GC=F, EURUSD=X, BTC-USD...).
This module maps the lake catalog onto TV symbols and returns the embed
markup for the advanced-chart widget.

Only symbols with a *confident* TV symbol are mapped; everything else keeps
the lightweight-charts fallback (data already in the lake).
"""
from __future__ import annotations
import json

#  Map of known lake symbols -> TradingView symbol
TV_MAP = {
    # --- equity (same symbol works on TV) ---
    "AAPL": "AAPL", "MSFT": "MSFT", "NVDA": "NVDA", "AMZN": "AMZN",
    "GOOGL": "GOOGL", "TSLA": "TSLA",
    # --- indices ---
    "GSPC": "SPX", "IXIC": "IXIC",
    # --- crypto ---
    "BTC-USD": "BTCUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD",
    "XRP-USD": "XRPUSD",
    # --- fx ---
    "EURUSD=X": "EURUSD", "GBPUSD=X": "GBPUSD", "USDJPY=X": "USDJPY",
    "USDCNY=X": "USDCNY",
    # --- commodity futures (TV friendly codes) ---
    "CL=F": "OIL", "GC=F": "GOLD", "SI=F": "SILVER", "NG=F": "NATGAS",
    "BZ=F": "BRENTOIL", "HG=F": "COPPER", "ZW=F": "WHEAT",
}


def tv_symbol(sym: str) -> str | None:
    """Return the TradingView symbol for a lake symbol, or None if unknown."""
    if not sym:
        return None
    return TV_MAP.get(str(sym).upper())


def tv_widget_html(sym: str, *, height: int = 800) -> str:
    """Return the official TradingView advanced-chart embed markup, or '' if unmapped.

    Uses the vendor's sanctioned pattern: settings are embedded as JSON inside the
    loading <script> tag (the loader parses its own script textContent), yielding a
    single properly-configured widget for the correct symbol with no settings-parse
    errors. No window.__TV__ hook is emitted, so client-side chart logic stays inert.
    """
    tv = tv_symbol(sym)
    if not tv:
        return ""
    settings = {
        "symbol": tv,
        "interval": "D",
        "timezone": "Etc/UTC",
        "theme": "dark",
        "style": 1,
        "locale": "en",
        "withdateranges": True,
    }
    return (
        '<div class="tradingview-widget-container" '
        f'style="height:{height}px;width:100%;margin-bottom:14px">'
        f'<div class="tradingview-widget-container__widget" style="min-height:{height}px"></div>'
        '<script type="text/javascript" src="https://s3.tradingview.com/external-embedding/'
        'embed-widget-advanced-chart.js" async>'
        + json.dumps(settings, separators=(",", ":"))
        + "</script></div>"
    )


def _slug(sym: str) -> str:
    out = []
    for ch in (sym or ""):
        out.append(ch if ch.isalnum() else "-")
    return "".join(out).strip("-")[:30] or "x"


# Tests (pytest, see handoff #T9/#B)
if __name__ == "__main__":
    for s in ["CL=F", "BTC-USD", "EURUSD=X", "AAPL", "ZZZ"]:
        print(f"{s:<12} -> {tv_symbol(s)}")