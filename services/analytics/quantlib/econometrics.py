"""Econometric routines for macro series and pair analysis.

Implements:
- Augmented Dickey-Fuller (ADF) unit root test for stationarity
- Engle-Granger two-step cointegration test for macro/asset pairs
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Sequence, Tuple
import numpy as np


def adf_test(
    series: Sequence[float],
    max_lag: Optional[int] = None,
) -> Dict[str, Any]:
    """Augmented Dickey-Fuller unit root test.

    H0: Series has a unit root (non-stationary).
    H1: Series is stationary.
    """
    y = np.asarray([float(x) for x in series if x is not None and math.isfinite(float(x))], dtype=float)
    n = len(y)
    if n < 15:
        return {"ok": False, "reason": "insufficient_sample_size", "n": n}

    # Use statsmodels if available, otherwise native OLS fallback
    try:
        import warnings
        from statsmodels.tsa.stattools import adfuller
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            stat, pval, usedlag, nobs, crit, _ = adfuller(y, maxlag=max_lag, regression="c")
        return {
            "ok": True,
            "statistic": round(float(stat), 4),
            "p_value": round(float(pval), 5),
            "is_stationary": bool(pval < 0.05),
            "used_lag": int(usedlag),
            "n_obs": int(nobs),
            "critical_values": {k: round(float(v), 3) for k, v in crit.items()},
        }
    except Exception:
        pass

    # Native fallback regression: dy_t = alpha + beta*y_{t-1} + sum(gamma_i * dy_{t-i}) + eps
    dy = np.diff(y)
    n_dy = len(dy)
    lag = 1 if max_lag is None else max(1, min(max_lag, 5))
    if n_dy <= lag + 2:
        return {"ok": False, "reason": "series_too_short_for_lags"}

    Y_dep = dy[lag:]
    X_mat = [np.ones(len(Y_dep)), y[lag : lag + len(Y_dep)]]
    for i in range(1, lag + 1):
        X_mat.append(dy[lag - i : lag - i + len(Y_dep)])
    X = np.column_stack(X_mat)

    try:
        beta, residuals, rank, s = np.linalg.lstsq(X, Y_dep, rcond=None)
        pred = X @ beta
        res = Y_dep - pred
        sigma2 = np.sum(res**2) / (len(Y_dep) - X.shape[1])
        cov = sigma2 * np.linalg.inv(X.T @ X)
        se_gamma = math.sqrt(max(cov[1, 1], 1e-12))
        t_stat = beta[1] / se_gamma

        # Standard MacKinnon critical value approximations for N>50 with constant
        crit = {"1%": -3.43, "5%": -2.86, "10%": -2.57}
        is_stat = t_stat < crit["5%"]
        # Approximate p-value
        p_val = 0.01 if t_stat < crit["1%"] else (0.05 if t_stat < crit["5%"] else (0.10 if t_stat < crit["10%"] else 0.50))

        return {
            "ok": True,
            "statistic": round(float(t_stat), 4),
            "p_value": float(p_val),
            "is_stationary": bool(is_stat),
            "used_lag": lag,
            "n_obs": len(Y_dep),
            "critical_values": crit,
        }
    except Exception as e:
        return {"ok": False, "reason": f"regression_error:{e}"}


def engle_granger_cointegration(
    y_series: Sequence[float],
    x_series: Sequence[float],
) -> Dict[str, Any]:
    """Engle-Granger 2-step cointegration test.

    Step 1: OLS regression y = alpha + beta * x + residual
    Step 2: ADF test on residuals to determine if spread is stationary (I(0)).
    """
    pairs = [(float(a), float(b)) for a, b in zip(y_series, x_series)
             if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b))]
    if len(pairs) < 20:
        return {"ok": False, "reason": "insufficient_aligned_observations", "n": len(pairs)}

    y = np.array([p[0] for p in pairs])
    x = np.array([p[1] for p in pairs])

    # Step 1: OLS
    X = np.column_stack([np.ones(len(x)), x])
    try:
        coeffs, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
        alpha, beta = float(coeffs[0]), float(coeffs[1])
        residuals = y - (alpha + beta * x)
    except Exception as e:
        return {"ok": False, "reason": f"ols_fit_error:{e}"}

    # Step 2: ADF on residuals
    adf_res = adf_test(residuals)
    if not adf_res.get("ok"):
        return {"ok": False, "reason": f"adf_residual_error:{adf_res.get('reason')}"}

    stat = adf_res["statistic"]
    # Cointegration critical values with 2 variables (Engle & Yoo 1987)
    crit = {"1%": -3.90, "5%": -3.34, "10%": -3.04}
    is_coint = stat < crit["5%"]

    return {
        "ok": True,
        "is_cointegrated": is_coint,
        "hedge_ratio_beta": round(beta, 4),
        "intercept_alpha": round(alpha, 4),
        "residual_adf_stat": round(stat, 4),
        "critical_values": crit,
        "n_obs": len(pairs),
        "verdict": "COINTEGRATED (Mean-Reverting Spread)" if is_coint else "NOT COINTEGRATED (Spurious or Drifting)",
    }
