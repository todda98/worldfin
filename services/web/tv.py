"""worldfin -> TradingView symbol mapping + widget builder.

TradingView uses its own ticker vocabulary (OIL, GOLD, EURUSD, BTCUSD...),
not the Yahoo/Stooq/lake symbols (CL=F, GC=F, EURUSD=X, BTC-USD...).
This module maps the lake catalog onto TV symbols and returns the embed
markup for the advanced-chart widget.

Only symbols with a *confident* TV symbol are mapped; everything else keeps
the lightweight-charts fallback (data already in the lake).
"""
from __future__ import annotations

# Map of known lake symbols -> TradingView symbol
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


def tv_widget_html(sym: str, *, container: str = "tv-chart", height: int = 460) -> str:
    """Return a self-contained TradingView advanced-chart widget block, or '' if unmapped.

    The advanced-chart widget loads its OWN data from TradingView (needs an
    internet connection). The ticker page's JS attempts this widget first and
    falls back to the self-hosted lightweight-charts when TradingView is not
    reachable. If the symbol is not mapped, returns '' (fallback used directly).
    """
    tv = tv_symbol(sym)
    if not tv:
        return ""
    container_id = f"{container}-{_slug(sym)}"
    return (
        f'<div id="{container_id}" style="height:{height}px;width:100%"></div>'
        f'<script type="text/javascript" src="https://s3.tradingview.com/external-embedding/'
        f'embed-widget-advanced-chart.js" async></script>'
        f'<script type="text/javascript">'
        f'  window.__TV__ = {{ container: "{container_id}", symbol: "{tv}" }};'
        f'</script>'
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