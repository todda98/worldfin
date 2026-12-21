"""Price-forecast layer for worldfin web (:8003).

Backs GET /tick/{sym}/forecast?days=N.

Engines, in order of preference:
  * momentum/volatility extrapolation ("drift-vol") — mean path from recent realized drift,
    band from realized volatility; prob_up via normal CDF; never flat by construction;
  * naive drift extrapolation — extreme fallback if even that fails.

Contract (always returned, never raises):
  ok -> {ok:True, sym, model, horizon_days, last_close, direction, prob_up,
         history:[{date,close}], forecast:[{date,h,mean,p10,p90}]}
  fail -> {ok:False, reason[, note]}

The forecast is an ESTIMATE: it always ships with its p10/p90 confidence band,
never a bare number. Inputs come exclusively from the lake (real data only).
"""

from __future__ import annotations

import math
import warnings
from datetime import date as _date, timedelta

MIN_POINTS = 35      # below this the history is called insufficient
MAX_HORIZON = 250    # endpoint cap on days ahead
HIST_TAIL = 180      # how many real closes to echo back in `history`
FLAT_BAND_PCT = 0.25 # |delta| below this -> direction "flat"


def _finite(x) -> bool:
    try:
        return x is not None and math.isfinite(float(x))
    except Exception:
        return False


def _closes(sym):
    """[(date_str, close_float)] ascending from the lake; [] when unavailable."""
    from services.lake_db import read_prices

    df = read_prices(str(sym), limit=500)
    if df is None or not len(df):
        return []
    out = []
    for _, row in df.iterrows():
        c = row.get("close")
        d = row.get("date")
        try:
            cf = float(c)
        except Exception:
            continue
        if not math.isfinite(cf) or cf <= 0:
            continue
        out.append((str(d)[:10] if d is not None else "", cf))
    return out


def _naive_drift(vals, horizon):
    """Extreme fallback: extrapolate mean recent daily return, widening band."""
    last = vals[-1]
    rets = [vals[i] / vals[i - 1] - 1.0 for i in range(max(1, len(vals) - 60), len(vals))]
    mu = sum(rets) / max(1, len(rets))
    if len(rets) > 3:
        sd = math.sqrt(sum((r - mu) ** 2 for r in rets) / len(rets))
    else:
        sd = abs(mu) + 0.01
    pts, level = [], last
    for t in range(1, horizon + 1):
        level *= (1.0 + mu) ** t
        half = max(0.5 * last, 1.28 * sd * math.sqrt(t) * max(level, last))
        pts.append((level, level - half, level + half))
    T = float(horizon)
    prob_up = min(1.0, max(0.0, _phi(mu * T / (max(sd, 1e-4) * math.sqrt(T)))))
    return "naive_drift", pts, prob_up


def _arima(vals, horizon):
    """ARIMA(1,1,1) on closes -> (model_tag, [(mean,p10,p90), ...]); raises on failure."""
    from statsmodels.tsa.arima.model import ARIMA

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        res = ARIMA(vals, order=(1, 1, 1)).fit()
    fc = res.get_forecast(steps=horizon)
    mean = list(fc.predicted_mean)
    lo, hi = zip(*fc.conf_int(alpha=0.20))  # 80% band -> p10/p90
    pts = [(m, max(0.0, l), h) for m, l, h in zip(mean, lo, hi)]
    return "arima", pts


def _phi(x) -> float:
    """Standard normal CDF."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _drift_vol(vals, horizon, df=None):
    """Momentum extrapolation with realized-vol band -> (tag, [(mean,p10,p90)...], prob_up)."""
    last = vals[-1]
    rets = [math.log(b / a) for a, b in zip(vals[-22:-1], vals[-21:])]
    if len(rets) < 5 or not all(math.isfinite(r) and r > -0.99 for r in rets):
        raise ValueError("insufficient_return_history")
    mu = sum(rets) / len(rets)

    sd = None
    tag = "drift-vol"
    if df is not None:
        try:
            from services.analytics.quantlib.volatility import estimate_realized_volatility
            # Calculate non-annualized daily volatility
            tail_df = df.iloc[-30:] if len(df) >= 30 else df
            yz_sd = estimate_realized_volatility(tail_df, prefer="yang_zhang", annualize=False)
            if yz_sd is not None and math.isfinite(yz_sd) and yz_sd > 0.001:
                sd = float(yz_sd)
                tag = "drift-vol (Yang-Zhang)"
        except Exception:
            sd = None

    if sd is None:
        sd = max(math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)), 0.005)
    else:
        sd = max(sd, 0.005)

    z9, z1 = 1.2816, -1.2816
    pts = []
    for t in range(1, horizon + 1):
        med = mu * t - 0.5 * sd ** 2 * t
        pts.append((last * math.exp(med + sd ** 2 * t),
                    max(0.0, last * math.exp(med + z1 * sd * math.sqrt(t))),
                    last * math.exp(med + z9 * sd * math.sqrt(t))))
    T = float(horizon)
    prob_up = min(1.0, max(0.0, _phi((mu * T - 0.5 * sd ** 2 * T) / (sd * math.sqrt(T)))))
    return tag, pts, prob_up


def forecast(sym: str, horizon_days=30):
    """Forecast closes `horizon_days` ahead from lake history. Never raises."""
    sym = str(sym or "").strip().upper()
    try:
        horizon = max(1, min(int(horizon_days), MAX_HORIZON))
    except Exception:
        return {"ok": False, "sym": sym, "reason": f"invalid_horizon:{horizon_days!r}"}

    from services.lake_db import read_prices
    df_prices = read_prices(sym, limit=500)
    hist = []
    if df_prices is not None and len(df_prices) > 0 and "close" in df_prices.columns:
        for _, row in df_prices.iterrows():
            c = row.get("close")
            d = row.get("date")
            try:
                cf = float(c)
            except Exception:
                continue
            if not math.isfinite(cf) or cf <= 0:
                continue
            hist.append((str(d)[:10] if d is not None else "", cf))
    else:
        hist = _closes(sym)

    if len(hist) < MIN_POINTS:
        return {
            "ok": False,
            "sym": sym,
            "reason": "insufficient_history",
            "note": f"storia insufficiente per la previsione (punti disponibili: {len(hist)}, minimi: {MIN_POINTS})",
        }

    dates = [d for d, _ in hist]
    vals = [c for _, c in hist]
    last_close = vals[-1]

    model_tag, pts, prob_up = None, None, None
    try:
        model_tag, pts, prob_up = _drift_vol(vals, horizon, df=df_prices)
    except Exception:
        pass
    if pts is None:
        try:
            model_tag, pts, prob_up = _naive_drift(vals, horizon)
        except Exception as e:
            return {"ok": False, "sym": sym, "reason": f"forecast_failed:{type(e).__name__}"}

    try:
        _anchor = _date.fromisoformat(dates[-1])
    except Exception:
        _anchor = None

    forecast_pts = []
    for t, (m, lo, hi) in enumerate(pts, start=1):
        if not all(_finite(x) for x in (m, lo, hi)):
            return {"ok": False, "sym": sym, "reason": "non_finite_forecast"}
        forecast_pts.append({
            "date": (_anchor + timedelta(days=t)).isoformat() if _anchor else dates[-1],  # true future date, day-per-day
            "h": t,
            "mean": round(float(m), 2),
            "p10": round(max(0.0, float(lo)), 2),
            "p90": round(float(hi), 2),
        })

    if prob_up is None or not math.isfinite(prob_up):
        prob_up = 0.5
    delta_pct = (forecast_pts[-1]["mean"] - last_close) / last_close * 100.0
    direction = "up" if delta_pct > FLAT_BAND_PCT else ("down" if delta_pct < -FLAT_BAND_PCT else "flat")

    return {
        "ok": True,
        "sym": sym,
        "model": model_tag,
        "horizon_days": horizon,
        "last_close": round(last_close, 4),
        "direction": direction,
        "prob_up": round(prob_up, 3),
        "history": [{"date": d, "close": round(c, 2)} for d, c in hist[-HIST_TAIL:]],
        "forecast": forecast_pts,
    }
