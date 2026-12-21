"""Dashboard intelligence and macro market aggregation for worldfin.

Calculates:
  * Live Index Quotes: S&P 500, NASDAQ, VIX, US 10Y Treasury Yield.
  * Real Fear & Greed Index (0-100) with 4 local weighted pillars:
      1. Market Momentum (S&P 500 vs 125-day SMA) - 30%
      2. Market Volatility (VIX vs 50-day SMA) - 25%
      3. Stock Market Breadth (% of lake universe above 50-day SMA) - 25%
      4. Safe Haven Demand (Stock 20-day returns vs Bond 20-day returns) - 20%
  * Market Sentiment (Bullish / Neutral / Bearish) with contextual explanation.
  * Real Top Movers (gainers and losers across the tracked universe).
  * Watchlist performance tracking.

Never raises; returns protected envelopes on error.
"""
from __future__ import annotations

import os
import glob
import json
import logging
from typing import Any, Dict

import time

logger = logging.getLogger("worldfin.dashboard")

_DASH_CACHE = {"ts": 0.0, "data": {}}

def _lake_dir() -> str:
    d = os.environ.get("WORLDFIN_LAKE")
    if not d:
        try:
            from services.lake_db import LAKE
            d = LAKE
        except Exception:
            d = os.path.join(os.getcwd(), "lake")
    return d


def _fetch_cnn_fear_and_greed() -> Dict[str, Any] | None:
    """Fetch official live CNN Fear & Greed Index from CNN Dataviz endpoint.
    Returns parsed dictionary or None on timeout/error.
    """
    try:
        import httpx
        url = "https://production.dataviz.cnn.io/index/fearandgreed/graphdata"
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Referer": "https://edition.cnn.com/markets/fear-and-greed",
        }
        r = httpx.get(url, headers=headers, timeout=4.0)
        if r.status_code == 200:
            d = r.json()
            fg = d.get("fear_and_greed")
            if fg and "score" in fg:
                score = round(float(fg["score"]), 1)
                rating = str(fg.get("rating") or "").lower()
                rating_map = {
                    "extreme fear": ("Paura Estrema", "neg"),
                    "fear": ("Paura", "warn"),
                    "neutral": ("Neutro", "neutral"),
                    "greed": ("Avidità", "pos"),
                    "extreme greed": ("Avidità Estrema", "pos"),
                }
                label, cls = rating_map.get(rating, ("Neutro", "neutral"))
                if not label:
                    if score <= 24.0:
                        label, cls = "Paura Estrema", "neg"
                    elif score <= 44.0:
                        label, cls = "Paura", "warn"
                    elif score <= 55.0:
                        label, cls = "Neutro", "neutral"
                    elif score <= 74.0:
                        label, cls = "Avidità", "pos"
                    else:
                        label, cls = "Avidità Estrema", "pos"

                return {
                    "score": score,
                    "label": label,
                    "class": cls,
                    "source": "CNN Business Live",
                    "previous_close": round(float(fg.get("previous_close", 0)), 1),
                    "previous_1_week": round(float(fg.get("previous_1_week", 0)), 1),
                    "previous_1_month": round(float(fg.get("previous_1_month", 0)), 1),
                    "previous_1_year": round(float(fg.get("previous_1_year", 0)), 1),
                    "components": {
                        "market_momentum": round(float(d.get("market_momentum_sp500", {}).get("score", 0)), 1),
                        "stock_price_strength": round(float(d.get("stock_price_strength", {}).get("score", 0)), 1),
                        "stock_price_breadth": round(float(d.get("stock_price_breadth", {}).get("score", 0)), 1),
                        "put_call_options": round(float(d.get("put_call_options", {}).get("score", 0)), 1),
                        "market_volatility": round(float(d.get("market_volatility_vix", {}).get("score", 0)), 1),
                        "junk_bond_demand": round(float(d.get("junk_bond_demand", {}).get("score", 0)), 1),
                        "safe_haven_demand": round(float(d.get("safe_haven_demand", {}).get("score", 0)), 1),
                    }
                }
    except Exception as e:
        logger.warning("CNN Fear & Greed fetch failed, using lake fallback: %s", e)
    return None


def get_dashboard_summary() -> Dict[str, Any]:
    """Compute complete dynamic dashboard summary from lake parquets. Never raises."""
    now = time.time()
    if _DASH_CACHE["data"] and (now - _DASH_CACHE["ts"] < 45.0):
        return _DASH_CACHE["data"]
    try:
        import duckdb
    except ImportError:
        logger.error("duckdb not available")
        return {"ok": False, "reason": "duckdb_missing"}

    con = duckdb.connect()
    ld = _lake_dir()

    # 1. Major Market Indices (S&P 500, NASDAQ, VIX, US 10Y)
    sp_curr, sp_chg, sp_pct, sp_score = 0.0, 0.0, 0.0, 50.0
    nasdaq_curr, nasdaq_chg, nasdaq_pct = 0.0, 0.0, 0.0
    vix_curr, vix_chg, vix_pct, vix_score = 17.0, 0.0, 0.0, 50.0
    dgs10_curr, dgs10_chg, safe_haven_score = 4.5, 0.0, 50.0

    # S&P 500 (^GSPC)
    sp_path = os.path.join(ld, "yahoo_GSPC.parquet")
    if os.path.exists(sp_path):
        try:
            df_sp = con.execute("SELECT date, close FROM read_parquet(?) ORDER BY date DESC LIMIT 150", [sp_path]).df()
            if len(df_sp) >= 2:
                sp_curr = float(df_sp.iloc[0]["close"])
                sp_prev = float(df_sp.iloc[1]["close"])
                sp_chg = round(sp_curr - sp_prev, 2)
                sp_pct = round((sp_chg / sp_prev) * 100.0, 2)

                sma125 = float(df_sp.iloc[:min(125, len(df_sp))]["close"].mean())
                if sma125 > 0:
                    diff_pct = (sp_curr - sma125) / sma125 * 100.0
                    sp_score = max(5.0, min(95.0, 50.0 + diff_pct * 4.5))
        except Exception as e:
            logger.warning("Error reading S&P 500 parquet: %s", e)

    # NASDAQ (^IXIC)
    nasdaq_path = os.path.join(ld, "yahoo_IXIC.parquet")
    if os.path.exists(nasdaq_path):
        try:
            df_nas = con.execute("SELECT date, close FROM read_parquet(?) ORDER BY date DESC LIMIT 5", [nasdaq_path]).df()
            if len(df_nas) >= 2:
                nasdaq_curr = float(df_nas.iloc[0]["close"])
                nas_prev = float(df_nas.iloc[1]["close"])
                nasdaq_chg = round(nasdaq_curr - nas_prev, 2)
                nasdaq_pct = round((nasdaq_chg / nas_prev) * 100.0, 2)
        except Exception as e:
            logger.warning("Error reading NASDAQ parquet: %s", e)

    # VIX (^VIX)
    vix_path = os.path.join(ld, "yahoo_VIX.parquet")
    if os.path.exists(vix_path):
        try:
            df_vix = con.execute("SELECT date, close FROM read_parquet(?) ORDER BY date DESC LIMIT 60", [vix_path]).df()
            if len(df_vix) >= 2:
                vix_curr = float(df_vix.iloc[0]["close"])
                vix_prev = float(df_vix.iloc[1]["close"])
                vix_chg = round(vix_curr - vix_prev, 2)
                vix_pct = round((vix_chg / vix_prev) * 100.0, 2)

                sma50_vix = float(df_vix.iloc[:min(50, len(df_vix))]["close"].mean())
                if sma50_vix > 0:
                    vix_diff = (sma50_vix - vix_curr) / sma50_vix * 100.0
                    vix_score = max(5.0, min(95.0, 50.0 + vix_diff * 2.2))
        except Exception as e:
            logger.warning("Error reading VIX parquet: %s", e)

    # US 10Y Yield (DGS10)
    dgs10_path = os.path.join(ld, "fred_DGS10.parquet")
    if os.path.exists(dgs10_path):
        try:
            df_b = con.execute("SELECT date, close FROM read_parquet(?) ORDER BY date DESC LIMIT 30", [dgs10_path]).df()
            if len(df_b) >= 2:
                dgs10_curr = float(df_b.iloc[0]["close"])
                dgs_prev = float(df_b.iloc[1]["close"])
                dgs10_chg = round(dgs10_curr - dgs_prev, 2)
                b_diff = dgs10_curr - float(df_b.iloc[-1]["close"])
                safe_haven_score = max(10.0, min(90.0, 50.0 + b_diff * 35.0))
        except Exception as e:
            logger.warning("Error reading DGS10 parquet: %s", e)

    # 2. Market Breadth (% of stocks in lake above 50 DMA)
    stocks = glob.glob(os.path.join(ld, "yahoo_*.parquet"))
    above_50 = 0
    total_valid = 0
    movers_list = []

    for s_file in stocks[:120]:
        base = os.path.basename(s_file).replace("yahoo_", "").replace(".parquet", "")
        if base in ["GSPC", "IXIC", "DJI", "VIX", "BTC-USD", "ETH-USD", "CL=F", "GC=F", "EURUSD=X", "GBPUSD=X", "USDJPY=X", "USDCNY=X"]:
            continue
        try:
            df_s = con.execute("SELECT date, close, volume FROM read_parquet(?) ORDER BY date DESC LIMIT 55", [s_file]).df()
            if len(df_s) >= 2:
                c0 = float(df_s.iloc[0]["close"])
                c1 = float(df_s.iloc[1]["close"])
                vol = float(df_s.iloc[0]["volume"]) if "volume" in df_s.columns else 0.0
                chg_p = ((c0 - c1) / c1) * 100.0 if c1 > 0 else 0.0
                movers_list.append({"sym": base, "price": round(c0, 2), "pct": round(chg_p, 2), "vol": vol})

                if len(df_s) >= 50:
                    sma50 = float(df_s.iloc[:50]["close"].mean())
                    if c0 > sma50:
                        above_50 += 1
                    total_valid += 1
        except Exception:
            continue

    breadth_pct = round((above_50 / total_valid * 100.0) if total_valid > 0 else 50.0, 1)
    breadth_score = max(5.0, min(95.0, breadth_pct))

    # 3. Composite Fear & Greed Index (Live CNN Business with local lake fallback)
    cnn_fg = _fetch_cnn_fear_and_greed()
    if cnn_fg:
        fg_score = cnn_fg["score"]
        fg_label = cnn_fg["label"]
        fg_class = cnn_fg["class"]
        fg_components = cnn_fg["components"]
        fg_source = cnn_fg["source"]
    else:
        fg_score = round(sp_score * 0.30 + vix_score * 0.25 + breadth_score * 0.25 + safe_haven_score * 0.20, 1)
        if fg_score >= 75.0:
            fg_label, fg_class = "Avidità Estrema", "pos"
        elif fg_score >= 56.0:
            fg_label, fg_class = "Avidità", "pos"
        elif fg_score >= 45.0:
            fg_label, fg_class = "Neutro", "neutral"
        elif fg_score >= 25.0:
            fg_label, fg_class = "Paura", "warn"
        else:
            fg_label, fg_class = "Paura Estrema", "neg"
        fg_components = {
            "market_momentum": round(sp_score, 1),
            "market_volatility": round(vix_score, 1),
            "stock_breadth": round(breadth_score, 1),
            "safe_haven": round(safe_haven_score, 1)
        }
        fg_source = "Local Lake Engine"

    # 4. Market Sentiment & Contextual Explanation
    # Incorporates Fear & Greed to stay coherent with market state
    sentiment_score = round(breadth_pct * 0.35 + sp_score * 0.30 + (100.0 - vix_score) * 0.15 + fg_score * 0.20, 1)
    if fg_score <= 40.0:
        sent_label = "Bearish / Prudenza"
        sent_class = "warn" if fg_score >= 25.0 else "neg"
        sent_text = (
            f"Fase di Paura (Fear & Greed CNN a {fg_score:.0f}/100): ampiezza compressa sul NYSE "
            f"e cautela sui massimi storici, con VIX a {vix_curr:.1f} e flussi orientati alla gestione del rischio."
        )
    elif sentiment_score >= 60.0:
        sent_label = "Bullish"
        sent_class = "pos"
        sent_text = (
            f"Forte impostazione rialzista: il {breadth_pct:.0f}% dei titoli quota sopra la SMA a 50gg, "
            f"l'S&P 500 estende il momentum sopra la media a 125gg e la volatilità resta controllata (VIX a {vix_curr:.1f})."
        )
    elif sentiment_score <= 40.0:
        sent_label = "Bearish"
        sent_class = "neg"
        sent_text = (
            f"Pressione ribassista: ampiezza debole con solo il {breadth_pct:.0f}% dei titoli sopra la SMA 50, "
            f"volatilità elevata (VIX a {vix_curr:.1f}) e deflussi difensivi verso Treasury."
        )
    else:
        sent_label = "Neutro / Consolidamento"
        sent_class = "neutral"
        sent_text = (
            f"Mercato in fase di consolidamento: S&P 500 vicino alla media a 125gg, VIX stabile a {vix_curr:.1f}, "
            f"ampiezza titoli equilibrata ({breadth_pct:.0f}% sopra SMA 50)."
        )

    # 5. Top Movers (Gainers & Losers)
    movers_list.sort(key=lambda x: x["pct"], reverse=True)
    top_gainers = movers_list[:5]
    top_losers = sorted(movers_list[-5:], key=lambda x: x["pct"])

    # 6. Real Watchlist performance
    wl_path = os.path.join(ld, "watchlist.json")
    watchlist_items = []
    if os.path.exists(wl_path):
        try:
            with open(wl_path, "r", encoding="utf-8") as fh:
                wl_data = json.load(fh)
            target_syms = wl_data.get("symbols", []) if isinstance(wl_data, dict) else (wl_data if isinstance(wl_data, list) else [])
            sym_map = {m["sym"]: m for m in movers_list}
            for s in target_syms:
                s_u = str(s).upper().strip()
                if s_u in sym_map:
                    watchlist_items.append(sym_map[s_u])
                else:
                    pr = 0.0
                    pc = 0.0
                    try:
                        from services.web.external_pulls import live_quote_fast
                        q = live_quote_fast(s_u)
                        if q and q.get("ok") and q.get("regular_price"):
                            pr = float(q["regular_price"])
                            pc = float(q.get("regular_pct") or 0.0)
                    except Exception:
                        pass
                    watchlist_items.append({"sym": s_u, "price": pr, "pct": pc, "vol": 0})
        except Exception as e:
            logger.warning("Error reading watchlist: %s", e)

    if not watchlist_items:
        # Default prominent watchlist
        def_syms = ["AMD", "NVDA", "AAPL", "MSFT", "META", "TSLA"]
        sym_map = {m["sym"]: m for m in movers_list}
        for s in def_syms:
            if s in sym_map:
                watchlist_items.append(sym_map[s])

    res = {
        "ok": True,
        "indices": {
            "sp500": {"name": "S&P 500", "price": round(sp_curr, 2), "chg": sp_chg, "pct": sp_pct},
            "nasdaq": {"name": "NASDAQ", "price": round(nasdaq_curr, 2), "chg": nasdaq_chg, "pct": nasdaq_pct},
            "vix": {"name": "VIX", "price": round(vix_curr, 2), "chg": vix_chg, "pct": vix_pct, "sub": "volatilità sotto controllo" if vix_curr < 20 else "volatilità elevata"},
            "us10y": {"name": "US 10Y", "price": round(dgs10_curr, 2), "chg": dgs10_chg, "pct": 0.0}
        },
        "fear_and_greed": {
            "score": fg_score,
            "label": fg_label,
            "class": fg_class,
            "source": fg_source,
            "components": fg_components
        },
        "sentiment": {
            "score": sentiment_score,
            "label": sent_label,
            "class": sent_class,
            "summary": sent_text
        },
        "top_gainers": top_gainers,
        "top_losers": top_losers,
        "watchlist": watchlist_items
    }
    _DASH_CACHE["ts"] = now
    _DASH_CACHE["data"] = res
    return res
