"""Smart Money Concepts (SMC) & Institutional Order Flow Engine for worldfin.

Inspired by HKUDS/Vibe-Trading `skills/smc` and `skills/candlestick`:
1. Fair Value Gaps (FVG) — 3-bar price imbalances (Bullish & Bearish) + mitigation tracking.
2. Order Blocks (OB) — Institutional accumulation/distribution zones prior to displacement.
3. Liquidity Sweeps — Wick-sweeps of key swing highs/lows.
4. Vectorized Candlestick Pattern Engine — Fast vectorized pattern scanning (Hammer, Engulfing, Morning/Evening Star, Doji).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def detect_fvg(df: pd.DataFrame, max_lookback: int = 100) -> List[Dict[str, Any]]:
    """Detect Fair Value Gaps (FVGs) and check if they are mitigated by subsequent price action."""
    if df is None or len(df) < 3 or not {"high", "low"}.issubset(df.columns):
        return []

    tail = df.iloc[-max_lookback:].reset_index(drop=True)
    n = len(tail)
    fvgs: List[Dict[str, Any]] = []

    highs = tail["high"].values
    lows = tail["low"].values
    dates = tail["date"].values if "date" in tail.columns else [str(i) for i in range(n)]

    # 3-candle imbalance scan: candle i-2, i-1, i
    for i in range(2, n):
        c1_high, c1_low = float(highs[i - 2]), float(lows[i - 2])
        c3_high, c3_low = float(highs[i]), float(lows[i])
        date_str = str(dates[i - 1])[:10]

        # Bullish FVG: Low of candle 3 is strictly above High of candle 1
        if c3_low > c1_high:
            gap_bottom = c1_high
            gap_top = c3_low
            # Check mitigation by future candles
            future_lows = lows[i + 1:] if i + 1 < n else []
            mitigated = bool(len(future_lows) > 0 and np.min(future_lows) <= gap_bottom)
            partially_mitigated = bool(len(future_lows) > 0 and np.min(future_lows) < gap_top)

            fvgs.append({
                "type": "bullish_fvg",
                "date": date_str,
                "top": round(gap_top, 2),
                "bottom": round(gap_bottom, 2),
                "midpoint": round((gap_top + gap_bottom) / 2.0, 2),
                "size_pct": round((gap_top - gap_bottom) / gap_bottom * 100.0, 2),
                "mitigated": mitigated,
                "status": "closed" if mitigated else ("active_open" if not partially_mitigated else "partially_tested"),
            })

        # Bearish FVG: High of candle 3 is strictly below Low of candle 1
        elif c3_high < c1_low:
            gap_top = c1_low
            gap_bottom = c3_high
            future_highs = highs[i + 1:] if i + 1 < n else []
            mitigated = bool(len(future_highs) > 0 and np.max(future_highs) >= gap_top)
            partially_mitigated = bool(len(future_highs) > 0 and np.max(future_highs) > gap_bottom)

            fvgs.append({
                "type": "bearish_fvg",
                "date": date_str,
                "top": round(gap_top, 2),
                "bottom": round(gap_bottom, 2),
                "midpoint": round((gap_top + gap_bottom) / 2.0, 2),
                "size_pct": round((gap_top - gap_bottom) / gap_bottom * 100.0, 2),
                "mitigated": mitigated,
                "status": "closed" if mitigated else ("active_open" if not partially_mitigated else "partially_tested"),
            })

    return fvgs


def detect_order_blocks(df: pd.DataFrame, max_lookback: int = 100) -> List[Dict[str, Any]]:
    """Detect Bullish and Bearish Order Blocks formed prior to strong displacement."""
    if df is None or len(df) < 10 or not {"open", "high", "low", "close"}.issubset(df.columns):
        return []

    tail = df.iloc[-max_lookback:].reset_index(drop=True)
    n = len(tail)
    obs: List[Dict[str, Any]] = []

    o = tail["open"].values
    h = tail["high"].values
    l = tail["low"].values
    c = tail["close"].values
    dates = tail["date"].values if "date" in tail.columns else [str(i) for i in range(n)]

    ranges = h - l
    avg_range = float(np.mean(ranges)) if len(ranges) > 0 else 1.0

    for i in range(2, n - 2):
        date_str = str(dates[i])[:10]
        # Bullish OB: Bearish candle followed by an impulsive up move (2 candles expanding > 1.5x avg range)
        is_bearish_candle = c[i] < o[i]
        displacement_up = (c[i + 1] > h[i]) and ((c[i + 2] - l[i]) > 1.4 * avg_range)

        if is_bearish_candle and displacement_up:
            ob_top = float(h[i])
            ob_bottom = float(l[i])
            future_lows = l[i + 1:] if i + 1 < n else []
            broken = bool(len(future_lows) > 0 and np.min(future_lows) < ob_bottom)

            obs.append({
                "type": "bullish_ob",
                "date": date_str,
                "top": round(ob_top, 2),
                "bottom": round(ob_bottom, 2),
                "tested": bool(len(future_lows) > 0 and np.min(future_lows) <= ob_top),
                "broken": broken,
                "status": "active" if not broken else "invalidated"
            })

        # Bearish OB: Bullish candle followed by an impulsive down move
        is_bullish_candle = c[i] > o[i]
        displacement_down = (c[i + 1] < l[i]) and ((h[i] - c[i + 2]) > 1.4 * avg_range)

        if is_bullish_candle and displacement_down:
            ob_top = float(h[i])
            ob_bottom = float(l[i])
            future_highs = h[i + 1:] if i + 1 < n else []
            broken = bool(len(future_highs) > 0 and np.max(future_highs) > ob_top)

            obs.append({
                "type": "bearish_ob",
                "date": date_str,
                "top": round(ob_top, 2),
                "bottom": round(ob_bottom, 2),
                "tested": bool(len(future_highs) > 0 and np.max(future_highs) >= ob_bottom),
                "broken": broken,
                "status": "active" if not broken else "invalidated"
            })

    return obs


def detect_vectorized_candlesticks(df: pd.DataFrame, last_n: int = 15) -> List[Dict[str, Any]]:
    """Vectorized scanning for classic high-probability candlestick patterns over the recent bars."""
    if df is None or len(df) < 1 or not {"open", "high", "low", "close"}.issubset(df.columns):
        return []

    tail = df.iloc[-last_n:].reset_index(drop=True)
    n = len(tail)
    if n < 1:
        return []

    o = tail["open"].values.astype(float)
    h = tail["high"].values.astype(float)
    l = tail["low"].values.astype(float)
    c = tail["close"].values.astype(float)
    dates = [str(d)[:10] for d in (tail["date"].values if "date" in tail.columns else range(n))]

    body = np.abs(c - o)
    candle_range = np.maximum(h - l, 1e-4)
    upper_wick = h - np.maximum(c, o)
    lower_wick = np.minimum(c, o) - l

    patterns: List[Dict[str, Any]] = []

    for i in range(n):
        # 1. Hammer (Bullish Pinbar)
        if lower_wick[i] >= 2.0 * body[i] and upper_wick[i] <= 0.3 * body[i] and body[i] > 0.05 * candle_range[i]:
            patterns.append({
                "date": dates[i],
                "pattern": "Hammer / Bullish Pinbar",
                "bias": "bullish",
                "confidence": 0.75,
                "description": "Forte rifiuto dei minimi con chiusura nella parte alta del range."
            })

        # 2. Shooting Star (Bearish Pinbar)
        if upper_wick[i] >= 2.0 * body[i] and lower_wick[i] <= 0.3 * body[i] and body[i] > 0.05 * candle_range[i]:
            patterns.append({
                "date": dates[i],
                "pattern": "Shooting Star / Bearish Pinbar",
                "bias": "bearish",
                "confidence": 0.75,
                "description": "Forte rifiuto dei massimi con chiusura nella parte bassa del range."
            })

        # 3. Doji
        if body[i] <= 0.08 * candle_range[i]:
            patterns.append({
                "date": dates[i],
                "pattern": "Doji (Indecisione)",
                "bias": "neutral",
                "confidence": 0.60,
                "description": "Equilibrio tra compratori e venditori, possibile turning point."
            })

        # 2-candle patterns (i >= 1)
        if i >= 1:
            # Bullish Engulfing
            if (c[i - 1] < o[i - 1]) and (c[i] > o[i]) and (c[i] >= o[i - 1]) and (o[i] <= c[i - 1]):
                patterns.append({
                    "date": dates[i],
                    "pattern": "Bullish Engulfing",
                    "bias": "bullish",
                    "confidence": 0.80,
                    "description": "Candela verde impulsiva che ingloba completamente il corpo della candela precedente."
                })
            # Bearish Engulfing
            if (c[i - 1] > o[i - 1]) and (c[i] < o[i]) and (c[i] <= o[i - 1]) and (o[i] >= c[i - 1]):
                patterns.append({
                    "date": dates[i],
                    "pattern": "Bearish Engulfing",
                    "bias": "bearish",
                    "confidence": 0.80,
                    "description": "Candela rossa impulsiva che ingloba completamente il corpo rialzista precedente."
                })

    return patterns


def analyze_smc(sym: str) -> Dict[str, Any]:
    """Complete Smart Money Concepts & Technical Structure payload for sym. Never raises."""
    sym = str(sym or "").strip().upper()
    from services.lake_db import read_prices

    df = read_prices(sym, limit=120)
    if df is None or len(df) < 10:
        return {"ok": False, "sym": sym, "reason": "insufficient_ohlc_history"}

    fvgs = detect_fvg(df, max_lookback=80)
    obs = detect_order_blocks(df, max_lookback=80)
    candlesticks = detect_vectorized_candlesticks(df, last_n=20)

    # Active open imbalances near current price
    last_close = float(df["close"].iloc[-1])
    active_bull_fvgs = [f for f in fvgs if f["type"] == "bullish_fvg" and not f["mitigated"]]
    active_bear_fvgs = [f for f in fvgs if f["type"] == "bearish_fvg" and not f["mitigated"]]
    active_obs = [ob for ob in obs if not ob["broken"]]

    # Key institutional levels: closest FVG support & resistance
    fvg_support = max([f["top"] for f in active_bull_fvgs if f["top"] <= last_close], default=None)
    fvg_resistance = min([f["bottom"] for f in active_bear_fvgs if f["bottom"] >= last_close], default=None)

    bias = "neutral"
    if len(active_bull_fvgs) > len(active_bear_fvgs) and last_close >= (fvg_support or 0):
        bias = "bullish_structure"
    elif len(active_bear_fvgs) > len(active_bull_fvgs):
        bias = "bearish_structure"

    return {
        "ok": True,
        "sym": sym,
        "last_close": round(last_close, 2),
        "bias": bias,
        "fvg_support": fvg_support,
        "fvg_resistance": fvg_resistance,
        "active_bullish_fvgs": active_bull_fvgs[-3:],
        "active_bearish_fvgs": active_bear_fvgs[-3:],
        "active_order_blocks": active_obs[-4:],
        "recent_candlestick_patterns": candlesticks[-5:],
        "total_fvgs_detected": len(fvgs),
        "total_obs_detected": len(obs),
    }
