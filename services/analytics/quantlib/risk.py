"""Risk metrics: Value at Risk (VaR) and Expected Shortfall (CVaR).

Implements:
- Historical VaR & CVaR (empirical quantiles)
- Parametric VaR & CVaR (Gaussian)
- Cornish-Fisher VaR (adjusted for skewness and kurtosis fat tails)
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence
import numpy as np
from scipy.stats import norm, skew, kurtosis


def historical_var(
    returns: Sequence[float],
    confidence: float = 0.95,
) -> Optional[float]:
    """Historical Value at Risk. Returns positive percentage loss (e.g. 0.025 = 2.5% loss)."""
    r = np.asarray([float(x) for x in returns if x is not None and math.isfinite(float(x))], dtype=float)
    if len(r) < 10:
        return None
    alpha = (1.0 - confidence) * 100.0
    q = np.percentile(r, alpha)
    return round(float(-q), 4)


def expected_shortfall(
    returns: Sequence[float],
    confidence: float = 0.95,
) -> Optional[float]:
    """Expected Shortfall (Conditional VaR). Average loss beyond VaR threshold."""
    r = np.asarray([float(x) for x in returns if x is not None and math.isfinite(float(x))], dtype=float)
    if len(r) < 10:
        return None
    alpha = (1.0 - confidence) * 100.0
    q = np.percentile(r, alpha)
    tail = r[r <= q]
    if len(tail) == 0:
        return round(float(-q), 4)
    return round(float(-np.mean(tail)), 4)


def parametric_var(
    returns: Sequence[float],
    confidence: float = 0.95,
    method: str = "cornish_fisher",
) -> Optional[float]:
    """Parametric VaR. Supports 'gaussian' and 'cornish_fisher' (tail-corrected)."""
    r = np.asarray([float(x) for x in returns if x is not None and math.isfinite(float(x))], dtype=float)
    if len(r) < 10:
        return None

    mu = float(np.mean(r))
    sigma = float(np.std(r, ddof=1))
    if sigma <= 1e-9:
        return 0.0

    z = norm.ppf(confidence)

    if method == "gaussian":
        var = z * sigma - mu
        return round(float(max(0.0, var)), 4)

    # Cornish-Fisher expansion for skew and excess kurtosis
    s = float(skew(r))
    k = float(kurtosis(r)) # Fisher definition: normal is 0.0

    z_cf = (
        z
        + (z**2 - 1.0) * s / 6.0
        + (z**3 - 3.0 * z) * k / 24.0
        - (2.0 * z**3 - 5.0 * z) * (s**2) / 36.0
    )
    var_cf = z_cf * sigma - mu
    return round(float(max(0.0, var_cf)), 4)


def portfolio_risk_profile(
    returns: Sequence[float],
    portfolio_value: float = 100000.0,
) -> Dict[str, Any]:
    """Full risk breakdown across 95% and 99% confidence horizons."""
    r = [float(x) for x in returns if x is not None and math.isfinite(float(x))]
    if len(r) < 10:
        return {"ok": False, "reason": "insufficient_return_points"}

    var_95_hist = historical_var(r, 0.95)
    var_99_hist = historical_var(r, 0.99)
    cvar_95 = expected_shortfall(r, 0.95)
    cvar_99 = expected_shortfall(r, 0.99)
    var_95_cf = parametric_var(r, 0.95, method="cornish_fisher")

    return {
        "ok": True,
        "n_obs": len(r),
        "mean_daily_return": round(float(np.mean(r)), 5),
        "daily_volatility": round(float(np.std(r, ddof=1)), 5),
        "annualized_volatility": round(float(np.std(r, ddof=1) * math.sqrt(252)), 4),
        "var_95_hist_pct": var_95_hist,
        "var_95_hist_usd": round(var_95_hist * portfolio_value, 2) if var_95_hist is not None else None,
        "var_99_hist_pct": var_99_hist,
        "var_99_hist_usd": round(var_99_hist * portfolio_value, 2) if var_99_hist is not None else None,
        "cvar_95_pct": cvar_95,
        "cvar_95_usd": round(cvar_95 * portfolio_value, 2) if cvar_95 is not None else None,
        "cvar_99_pct": cvar_99,
        "var_95_cornish_fisher_pct": var_95_cf,
    }
