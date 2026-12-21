"""Volatility estimation methods from quantitative finance.

Implements:
- Close-to-Close (classical sample standard deviation)
- Parkinson (high-low range estimator, 5x more efficient than close-to-close)
- Garman-Klass (OHLC range estimator, up to 8x more efficient)
- Yang-Zhang (minimum-variance unbiased estimator handling overnight jumps and continuous drift)
"""
from __future__ import annotations

import math
from typing import Any, List, Optional, Sequence, Tuple, Union
import numpy as np


def close_to_close_volatility(
    closes: Sequence[float],
    annualize: bool = True,
    periods: int = 252,
) -> Optional[float]:
    """Classic close-to-close realized volatility."""
    vals = [float(x) for x in closes if x is not None and math.isfinite(float(x)) and float(x) > 0]
    if len(vals) < 3:
        return None
    rets = np.diff(np.log(vals))
    std = float(np.std(rets, ddof=1))
    if not math.isfinite(std):
        return None
    return std * math.sqrt(periods) if annualize else std


def parkinson_volatility(
    highs: Sequence[float],
    lows: Sequence[float],
    annualize: bool = True,
    periods: int = 252,
) -> Optional[float]:
    """Parkinson (1980) range volatility estimator using High and Low prices."""
    if len(highs) != len(lows) or len(highs) < 3:
        return None
    h = np.asarray(highs, dtype=float)
    l = np.asarray(lows, dtype=float)
    mask = (h > 0) & (l > 0) & (h >= l) & np.isfinite(h) & np.isfinite(l)
    h, l = h[mask], l[mask]
    if len(h) < 3:
        return None
    hl_ratio = np.log(h / l)
    sigma2 = (1.0 / (4.0 * math.log(2.0) * len(h))) * np.sum(hl_ratio**2)
    if sigma2 <= 0 or not math.isfinite(sigma2):
        return None
    vol = math.sqrt(sigma2)
    return vol * math.sqrt(periods) if annualize else vol


def garman_klass_volatility(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    annualize: bool = True,
    periods: int = 252,
) -> Optional[float]:
    """Garman-Klass (1980) OHLC volatility estimator."""
    n = len(opens)
    if not (len(highs) == len(lows) == len(closes) == n) or n < 3:
        return None
    o = np.asarray(opens, dtype=float)
    h = np.asarray(highs, dtype=float)
    l = np.asarray(lows, dtype=float)
    c = np.asarray(closes, dtype=float)

    mask = (o > 0) & (h > 0) & (l > 0) & (c > 0) & (h >= l) & np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
    o, h, l, c = o[mask], h[mask], l[mask], c[mask]
    if len(o) < 3:
        return None

    log_hl = np.log(h / l)
    log_co = np.log(c / o)
    term1 = 0.5 * (log_hl**2)
    term2 = (2.0 * math.log(2.0) - 1.0) * (log_co**2)
    sigma2 = np.mean(term1 - term2)
    if sigma2 <= 0 or not math.isfinite(sigma2):
        return None
    vol = math.sqrt(sigma2)
    return vol * math.sqrt(periods) if annualize else vol


def yang_zhang_volatility(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    annualize: bool = True,
    periods: int = 252,
) -> Optional[float]:
    """Yang-Zhang (2000) volatility estimator.

    Accounts for overnight jumps and continuous trading drift.
    Minimum-variance unbiased estimator.
    """
    n = len(opens)
    if not (len(highs) == len(lows) == len(closes) == n) or n < 4:
        return None
    o = np.asarray(opens, dtype=float)
    h = np.asarray(highs, dtype=float)
    l = np.asarray(lows, dtype=float)
    c = np.asarray(closes, dtype=float)

    mask = (o > 0) & (h > 0) & (l > 0) & (c > 0) & (h >= l) & np.isfinite(o) & np.isfinite(h) & np.isfinite(l) & np.isfinite(c)
    o, h, l, c = o[mask], h[mask], l[mask], c[mask]
    n = len(o)
    if n < 4:
        return None

    # Overnight return: log(open_t / close_{t-1})
    o_ret = np.log(o[1:] / c[:-1])
    # Open-to-close return: log(close_t / open_t)
    c_ret = np.log(c[1:] / o[1:])
    # Rogers-Satchell component
    u = np.log(h[1:] / o[1:])
    d = np.log(l[1:] / o[1:])
    c_sub = np.log(c[1:] / o[1:])
    rs = u * (u - c_sub) + d * (d - c_sub)

    var_o = float(np.var(o_ret, ddof=1))
    var_c = float(np.var(c_ret, ddof=1))
    var_rs = float(np.mean(rs))

    k = 0.34 / (1.34 + (n + 1) / (n - 1))
    sigma2 = var_o + k * var_c + (1.0 - k) * var_rs
    if sigma2 <= 0 or not math.isfinite(sigma2):
        # Fallback to Garman-Klass or close-to-close
        return garman_klass_volatility(o, h, l, c, annualize=annualize, periods=periods)

    vol = math.sqrt(sigma2)
    return vol * math.sqrt(periods) if annualize else vol


def estimate_realized_volatility(
    df_or_bars: Any,
    prefer: str = "yang_zhang",
    annualize: bool = True,
    periods: int = 252,
) -> Optional[float]:
    """Dispatcher to calculate best possible realized volatility given available columns."""
    if df_or_bars is None:
        return None

    # Support pandas DataFrame
    if hasattr(df_or_bars, "columns"):
        cols = set(c.lower() for c in df_or_bars.columns)
        if {"open", "high", "low", "close"}.issubset(cols):
            o = df_or_bars["open"].values
            h = df_or_bars["high"].values
            l = df_or_bars["low"].values
            c = df_or_bars["close"].values
            if prefer == "yang_zhang":
                v = yang_zhang_volatility(o, h, l, c, annualize=annualize, periods=periods)
                if v is not None:
                    return v
            v = garman_klass_volatility(o, h, l, c, annualize=annualize, periods=periods)
            if v is not None:
                return v
        if {"high", "low"}.issubset(cols):
            v = parkinson_volatility(df_or_bars["high"].values, df_or_bars["low"].values, annualize=annualize, periods=periods)
            if v is not None:
                return v
        if "close" in cols:
            return close_to_close_volatility(df_or_bars["close"].values, annualize=annualize, periods=periods)

    # Support list of dicts or list of tuples
    if isinstance(df_or_bars, Sequence) and len(df_or_bars) > 0:
        first = df_or_bars[0]
        if isinstance(first, dict):
            keys = set(k.lower() for k in first.keys())
            if {"open", "high", "low", "close"}.issubset(keys):
                o = [b.get("open") for b in df_or_bars]
                h = [b.get("high") for b in df_or_bars]
                l = [b.get("low") for b in df_or_bars]
                c = [b.get("close") for b in df_or_bars]
                v = yang_zhang_volatility(o, h, l, c, annualize=annualize, periods=periods)
                if v is not None:
                    return v
            if "close" in keys:
                return close_to_close_volatility([b.get("close") for b in df_or_bars], annualize=annualize, periods=periods)
        elif isinstance(first, (int, float)):
            return close_to_close_volatility(df_or_bars, annualize=annualize, periods=periods)

    return None
