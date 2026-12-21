"""Yield curve modeling via the Nelson-Siegel parametric model.

y(t) = beta0 + beta1 * ((1 - exp(-t/lambda)) / (t/lambda)) + beta2 * (((1 - exp(-t/lambda)) / (t/lambda)) - exp(-t/lambda))

- beta0: Level (long-term asymptotic rate)
- beta1: Slope (short-term component: -beta1 represents curve steepness)
- beta2: Curvature (medium-term hump)
- lambda: Scale / decay parameter governing where curvature peaks
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
from scipy.optimize import minimize


def nelson_siegel_point(t: float, beta0: float, beta1: float, beta2: float, lmbda: float) -> float:
    """Evaluate Nelson-Siegel yield for maturity t (in years)."""
    if t <= 0:
        return beta0 + beta1
    tau = t / max(lmbda, 1e-4)
    factor1 = (1.0 - math.exp(-tau)) / tau
    factor2 = factor1 - math.exp(-tau)
    return beta0 + beta1 * factor1 + beta2 * factor2


def fit_nelson_siegel(
    maturities: Sequence[float],
    yields: Sequence[float],
) -> Dict[str, Any]:
    """Fit Nelson-Siegel yield curve on observed (maturity_years, yield_pct) points.

    Example inputs:
      maturities = [0.25, 1.0, 2.0, 5.0, 10.0, 30.0]
      yields = [5.25, 4.80, 4.30, 4.05, 4.20, 4.45]
    """
    pts = [(float(m), float(y)) for m, y in zip(maturities, yields)
           if m is not None and y is not None and math.isfinite(float(m)) and math.isfinite(float(y)) and float(m) > 0]
    if len(pts) < 4:
        return {"ok": False, "reason": "insufficient_points_min_4", "n": len(pts)}

    mats = np.array([p[0] for p in pts])
    yds = np.array([p[1] for p in pts])

    # Initial guess
    b0_init = float(yds[-1]) # Long end
    b1_init = float(yds[0] - yds[-1]) # Short end minus long end
    b2_init = float(2.0 * np.mean(yds) - (yds[0] + yds[-1]))
    lmbda_init = 2.0

    def objective(params):
        b0, b1, b2, lmbda = params
        if lmbda <= 0.05 or lmbda > 15.0:
            return 1e6
        pred = np.array([nelson_siegel_point(m, b0, b1, b2, lmbda) for m in mats])
        return np.sum((yds - pred) ** 2)

    res = minimize(
        objective,
        x0=[b0_init, b1_init, b2_init, lmbda_init],
        bounds=[(0.0, 30.0), (-20.0, 20.0), (-30.0, 30.0), (0.1, 10.0)],
        method="L-BFGS-B"
    )

    if not res.success:
        return {"ok": False, "reason": f"optimization_failed:{res.message}"}

    b0, b1, b2, lmbda = [float(x) for x in res.x]
    residuals = yds - np.array([nelson_siegel_point(m, b0, b1, b2, lmbda) for m in mats])
    rmse = math.sqrt(float(np.mean(residuals**2)))

    # Compute a standard synthetic curve from 1m to 30y
    eval_tenors = [0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 20.0, 30.0]
    curve = [{"tenor_years": t, "rate": round(nelson_siegel_point(t, b0, b1, b2, lmbda), 3)} for t in eval_tenors]

    slope = round(-b1, 3) # inverted if negative, normal if positive
    regime = "Normal (Upward Sloping)" if slope > 0.2 else ("Inverted" if slope < -0.2 else "Flat")

    return {
        "ok": True,
        "parameters": {
            "beta0_level": round(b0, 4),
            "beta1_slope": round(b1, 4),
            "beta2_curvature": round(b2, 4),
            "lambda_decay": round(lmbda, 4),
        },
        "rmse": round(rmse, 4),
        "curve_regime": regime,
        "slope_10y_minus_short": slope,
        "curve": curve,
        "fitted_points": [{"maturity": float(m), "observed": float(y), "fitted": round(float(nelson_siegel_point(m, b0, b1, b2, lmbda)), 3)}
                          for m, y in zip(mats, yds)]
    }
