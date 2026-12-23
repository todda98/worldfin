"""Overbought/oversold composite from local OHLCV history (spec section 3B).

RSI-14, stochastic %K/%D(14,3), Williams %R(14) and CCI(20) computed in-memory
on trailing closes and OHLC bars; a majority vote yields the verdict.
Includes rolling time-series for chart rendering. Never raises.
"""
from __future__ import annotations
import math
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


THRESHOLDS = {
    "rsi14": {"overbought": 70, "oversold": 30},
    "stoch_k": {"overbought": 80, "oversold": 20},
    "stoch_d": {"overbought": 80, "oversold": 20},
    "cci20": {"overbought": 100, "oversold": -100},
    "williams_r": {"overbought": -20, "oversold": -80},
}

_RANGES = {"3M": 63, "6M": 126, "1Y": 252}


def obos(sym: str, range_key: Optional[str] = None) -> Dict[str, Any]:
    """Composite OBOS verdict for sym with full historical series for charts. Never raises."""
    try:
        from services.lake_db import read_prices
        n_limit = _RANGES.get(range_key or "6M", 126) + 40
        df = read_prices(sym, limit=n_limit)
        if df is None or len(df) < 25:
            return {"available": False, "reason": "insufficient_history", "verdict": None, "values": {}}

        c = pd.to_numeric(df["close"], errors="coerce")
        h = pd.to_numeric(df["high"] if "high" in df.columns else df["close"], errors="coerce")
        l = pd.to_numeric(df["low"] if "low" in df.columns else df["close"], errors="coerce")
        dates = [str(d)[:10] for d in df["date"]]

        # 1. Wilder's RSI (14) — matches TradingView / Bloomberg / Yahoo standard
        diff = c.diff()
        gain = diff.clip(lower=0)
        loss = -diff.clip(upper=0)
        avg_g = gain.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
        avg_l = loss.ewm(alpha=1.0 / 14.0, min_periods=14, adjust=False).mean()
        rs = avg_g / avg_l.replace(0, np.nan)
        rsi_raw = 100.0 - (100.0 / (1.0 + rs))
        # When avg_loss == 0 and avg_gain > 0 -> RSI is 100 (extreme overbought), not 50
        rsi_raw = np.where((avg_l == 0) & (avg_g > 0), 100.0,
                  np.where((avg_l == 0) & (avg_g == 0), 50.0, rsi_raw))
        rsi = pd.Series(rsi_raw, index=c.index).fillna(50.0).round(1)

        # 2. Stochastic %K (14) & %D (3)
        h14 = h.rolling(14).max()
        l14 = l.rolling(14).min()
        denom = (h14 - l14).replace(0, np.nan)
        stoch_k = (100.0 * (c - l14) / denom).fillna(50.0).round(1)
        stoch_d = stoch_k.rolling(3).mean().fillna(50.0).round(1)

        # 3. Williams %R (14) — range 0 to -100
        williams_r = (-100.0 * (h14 - c) / denom).fillna(-50.0).round(1)

        # 4. CCI (20)
        tp = (h + l + c) / 3.0
        ma = tp.rolling(20).mean()
        mad = tp.rolling(20).apply(lambda x: np.abs(x - x.mean()).mean(), raw=True)
        cci = ((tp - ma) / (0.015 * mad.replace(0, np.nan))).fillna(0.0).round(1)

        # Latest values
        vals = {
            "rsi14": float(rsi.iloc[-1]),
            "stoch_k": float(stoch_k.iloc[-1]),
            "stoch_d": float(stoch_d.iloc[-1]),
            "williams_r": float(williams_r.iloc[-1]),
            "cci20": float(cci.iloc[-1]),
        }

        # Sub-labels with institutional context
        r_val = vals["rsi14"]
        k_val = vals["stoch_k"]
        w_val = vals["williams_r"]
        c_val = vals["cci20"]

        labels = {
            "rsi14": "Ipercomprato (>70)" if r_val >= 70 else ("Ipervenduto (<30)" if r_val <= 30 else "Fascia Neutra (30-70)"),
            "stoch_k": "Ipercomprato (>80)" if k_val >= 80 else ("Ipervenduto (<20)" if k_val <= 20 else "Fascia Neutra (20-80)"),
            "williams_r": "Ipercomprato (>-20)" if w_val >= -20 else ("Ipervenduto (<-80)" if w_val <= -80 else "Fascia Neutra (-80/-20)"),
            "cci20": "Forte Ipercomprato (>+100)" if c_val >= 100 else ("Forte Ipervenduto (<-100)" if c_val <= -100 else "Range Normale (-100/+100)"),
        }

        # Consensus Voting
        votes = total = 0
        for name, v in vals.items():
            if name == "stoch_d":
                continue
            total += 1
            ob = THRESHOLDS[name]["overbought"]
            os_ = THRESHOLDS[name]["oversold"]
            if v >= ob:
                votes += 1
            elif v <= os_:
                votes -= 1

        verdict = ("OVERBOUGHT" if votes >= 2 else ("OVERSOLD" if votes <= -2 else "NEUTRALE"))

        # Synthetic actionable summary (0-100 pressure score, momentum slope, crossover)
        rsi_delta_5d = round(float(rsi.iloc[-1] - rsi.iloc[-6]), 1) if len(rsi) >= 6 else 0.0
        stoch_cross = "Rialzista (%K > %D)" if vals["stoch_k"] > vals["stoch_d"] else ("Ribassista (%K < %D)" if vals["stoch_k"] < vals["stoch_d"] else "Neutro")
        # Composite 0-100 heat score (0 = extreme oversold, 100 = extreme overbought)
        cci_norm = max(0.0, min(100.0, 50.0 + (c_val / 4.0)))
        wr_norm = max(0.0, min(100.0, 100.0 + w_val))
        heat_score = round((r_val + k_val + wr_norm + cci_norm) / 4.0, 1)

        if verdict == "OVERSOLD":
            insight = f"Forte pressione ribassista ({abs(votes)}/{total} oscillatori in ipervenduto, heat {heat_score:.0f}/100): potenziale area di rimbalzo tecnico."
        elif verdict == "OVERBOUGHT":
            insight = f"Estensione rialzista elevata ({votes}/{total} oscillatori in ipercomprato, heat {heat_score:.0f}/100): possibile consolidamento o presa di profitto."
        elif votes == 1:
            insight = f"Momentum leggermente tirato al rialzo (heat {heat_score:.0f}/100, ΔRSI 5g: {rsi_delta_5d:+.1f})."
        elif votes == -1:
            insight = f"Momentum leggermente debole (heat {heat_score:.0f}/100, ΔRSI 5g: {rsi_delta_5d:+.1f})."
        else:
            insight = f"Condizione di equilibrio tecnico (heat {heat_score:.0f}/100, ΔRSI 5g: {rsi_delta_5d:+.1f}, Stocastico {stoch_cross.lower()})."

        # Time series history for charts (trailing N periods)
        win_size = min(len(df), _RANGES.get(range_key or "6M", 126))
        hist_dates = dates[-win_size:]
        hist_rsi = [float(x) for x in rsi.iloc[-win_size:]]
        hist_stoch_k = [float(x) for x in stoch_k.iloc[-win_size:]]
        hist_stoch_d = [float(x) for x in stoch_d.iloc[-win_size:]]
        hist_closes = [float(x) for x in c.iloc[-win_size:]]

        return {
            "ok": True,
            "sym": sym,
            "available": True,
            "method": "wilder_14",
            "values": vals,
            "labels": labels,
            "verdict": verdict,
            "votes": votes,
            "summary": {
                "heat_score": heat_score,
                "votes": votes,
                "total_indicators": total,
                "rsi_delta_5d": rsi_delta_5d,
                "stoch_signal": stoch_cross,
                "insight": insight,
            },
            "history": {
                "dates": hist_dates,
                "rsi": hist_rsi,
                "stoch_k": hist_stoch_k,
                "stoch_d": hist_stoch_d,
                "closes": hist_closes,
            }
        }
    except Exception as e:
        return {"ok": False, "sym": sym, "available": False, "error": str(e), "values": {}, "labels": {}}

