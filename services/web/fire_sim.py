"""
WorldFin FIRE Portfolio & Multi-Scenario Simulation Engine.

Provides:
- SQLite persistence for custom & preset FIRE ETF portfolios (lake/fire_portfolios.db).
- Portfolio look-through analyzer: weighted TER, dividend yield, historical
  return/volatility/covariance, blended asset classes, sectors, geography,
  and aggregated top underlying holdings.
- Multi-simulation engine:
  1. Deterministic projection (Nominal Gross, Nominal Net of Costs, Real
     Purchasing Power, Post-Tax Liquidation, Fee+Inflation Drag, FIRE & Coast
     FIRE milestones).
  2. Vectorized Monte Carlo (1,000 stochastic paths -> P10/P25/P50/P75/P90,
     FIRE attainment probability, final wealth distribution).
  3. Post-FIRE 30-year Decumulation stress test (inflation-adjusted withdrawals
     with SWR survival probability).
  4. Real Historical PAC Backtest on overlapping ETF monthly total returns.
  5. Multi-Scenario & Fee Drag Comparison (Bear/Stagflation, Conservative, Base,
     Bull, and Expensive Bank Fund 1.8% TER vs Low-Cost ETF Portfolio).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import math
import os
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from services.web.fire_etf import get_etf_profile

logger = logging.getLogger("worldfin.fire_sim")

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_LAKE_DIR = os.path.join(_REPO_ROOT, "lake")
_DB_PATH = os.path.join(_LAKE_DIR, "fire_portfolios.db")
_CPI_CACHE: Optional[Dict[str, float]] = None


def get_historical_cpi_rates() -> Dict[str, float]:
    """Compute real historical 10y and 20y US CPI CAGR from lake/fred_CPIAUCSL.parquet."""
    global _CPI_CACHE
    if _CPI_CACHE is not None:
        return _CPI_CACHE
    out = {"cpi_10y": 3.34, "cpi_20y": 2.50}
    cpi_path = os.path.join(_LAKE_DIR, "fred_CPIAUCSL.parquet")
    try:
        if os.path.exists(cpi_path):
            df = pd.read_parquet(cpi_path).sort_values("date")
            cols = [c for c in df.columns if c != "date"]
            if cols and len(df) >= 24:
                col = cols[0]
                df["date"] = pd.to_datetime(df["date"])
                df = df.dropna(subset=["date", col])
                lv = float(df.iloc[-1][col])
                ld = df.iloc[-1]["date"]
                for key, yrs in (("cpi_10y", 10), ("cpi_20y", 20)):
                    sub = df[df["date"] >= ld - pd.DateOffset(years=yrs)]
                    if len(sub) >= 2:
                        sv = float(sub.iloc[0][col])
                        span_yrs = max(1.0, (ld - sub.iloc[0]["date"]).days / 365.25)
                        if sv > 0 and lv > 0:
                            out[key] = round((((lv / sv) ** (1.0 / span_yrs)) - 1.0) * 100.0, 2)
    except Exception as e:
        logger.debug("CPI lake read fallback: %s", e)
    _CPI_CACHE = out
    return out

_DEFAULT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "fire_vwce_chill",
        "name": "VWCE & Chill (100% Azionario Globale)",
        "description": "Portafoglio minimalista a un solo ETF globale ad accumulazione (Sviluppati + Emergenti). Massima semplicità e TER contenuto.",
        "is_preset": 1,
        "allocations": [
            {"symbol": "VWCE.DE", "weight_pct": 100.0},
        ],
        "sim_config": {
            "initial_capital": 10000,
            "monthly_contribution": 600,
            "contribution_growth_pct": 2.0,
            "horizon_years": 25,
            "inflation_pct": 2.5,
            "broker_fee_monthly": 2.0,
            "annual_bollo_pct": 0.20,
            "tax_rate_pct": 26.0,
            "current_age": 30,
            "monthly_expenses_today": 2000,
            "swr_pct": 4.0,
            "return_mode": "historical",
        },
    },
    {
        "id": "fire_core_80_20",
        "name": "Core Europeo 80/20 (SWDA + EIMI + AGGH)",
        "description": "Classico portafoglio Lazy 80% Azionario (70% Sviluppati + 10% Emergenti) e 20% Obbligazionario Globale EUR Hedged.",
        "is_preset": 1,
        "allocations": [
            {"symbol": "SWDA.MI", "weight_pct": 70.0},
            {"symbol": "EIMI.MI", "weight_pct": 10.0},
            {"symbol": "AGGH.MI", "weight_pct": 20.0},
        ],
        "sim_config": {
            "initial_capital": 15000,
            "monthly_contribution": 800,
            "contribution_growth_pct": 2.0,
            "horizon_years": 25,
            "inflation_pct": 2.5,
            "broker_fee_monthly": 2.5,
            "annual_bollo_pct": 0.20,
            "tax_rate_pct": 26.0,
            "current_age": 32,
            "monthly_expenses_today": 2200,
            "swr_pct": 3.8,
            "return_mode": "historical",
        },
    },
    {
        "id": "fire_all_weather",
        "name": "All-Weather Difensivo (Azioni + Bond + Oro)",
        "description": "Portafoglio bilanciato anti-inflazione: 55% Azionario Globale, 30% Obbligazionario Hedged, 15% Oro fisico per ridurre i drawdown.",
        "is_preset": 1,
        "allocations": [
            {"symbol": "VWCE.DE", "weight_pct": 55.0},
            {"symbol": "AGGH.MI", "weight_pct": 30.0},
            {"symbol": "SGLD.MI", "weight_pct": 15.0},
        ],
        "sim_config": {
            "initial_capital": 25000,
            "monthly_contribution": 750,
            "contribution_growth_pct": 2.5,
            "horizon_years": 20,
            "inflation_pct": 2.5,
            "broker_fee_monthly": 2.5,
            "annual_bollo_pct": 0.20,
            "tax_rate_pct": 26.0,
            "current_age": 35,
            "monthly_expenses_today": 2000,
            "swr_pct": 4.0,
            "return_mode": "historical",
        },
    },
    {
        "id": "fire_dividend_cashflow",
        "name": "Dividend & Growth FIRE (VHYL + SWDA + XEON)",
        "description": "Mix orientato al cashflow da dividendi globali (50%), crescita MSCI World (35%) e riserva monetaria €STR (15%).",
        "is_preset": 1,
        "allocations": [
            {"symbol": "VHYL.MI", "weight_pct": 50.0},
            {"symbol": "SWDA.MI", "weight_pct": 35.0},
            {"symbol": "XEON.DE", "weight_pct": 15.0},
        ],
        "sim_config": {
            "initial_capital": 30000,
            "monthly_contribution": 900,
            "contribution_growth_pct": 2.0,
            "horizon_years": 20,
            "inflation_pct": 2.5,
            "broker_fee_monthly": 2.0,
            "annual_bollo_pct": 0.20,
            "tax_rate_pct": 26.0,
            "current_age": 35,
            "monthly_expenses_today": 2200,
            "swr_pct": 4.0,
            "return_mode": "historical",
        },
    },
]


def _get_conn() -> sqlite3.Connection:
    os.makedirs(_LAKE_DIR, exist_ok=True)
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_fire_db() -> None:
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS fire_portfolios (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                description TEXT,
                is_preset INTEGER NOT NULL DEFAULT 0,
                allocations_json TEXT NOT NULL,
                sim_config_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        now = dt.datetime.utcnow().isoformat()
        for p in _DEFAULT_PRESETS:
            row = conn.execute("SELECT id FROM fire_portfolios WHERE id = ?", (p["id"],)).fetchone()
            if not row:
                conn.execute(
                    """
                    INSERT INTO fire_portfolios (id, name, description, is_preset, allocations_json, sim_config_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        p["id"],
                        p["name"],
                        p["description"],
                        int(p.get("is_preset", 1)),
                        json.dumps(p["allocations"]),
                        json.dumps(p["sim_config"]),
                        now,
                        now,
                    ),
                )
        conn.commit()


def _row_to_portfolio(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"] or "",
        "is_preset": bool(row["is_preset"]),
        "allocations": json.loads(row["allocations_json"]),
        "sim_config": json.loads(row["sim_config_json"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def list_fire_portfolios() -> List[Dict[str, Any]]:
    init_fire_db()
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM fire_portfolios ORDER BY is_preset DESC, updated_at DESC"
        ).fetchall()
        return [_row_to_portfolio(r) for r in rows]


def save_fire_portfolio(
    name: str,
    allocations: List[Dict[str, Any]],
    sim_config: Dict[str, Any],
    description: str = "",
    portfolio_id: Optional[str] = None,
) -> Dict[str, Any]:
    init_fire_db()
    clean_name = str(name or "").strip()[:120]
    if not clean_name:
        raise ValueError("Il nome del portafoglio è obbligatorio.")
    if not allocations:
        raise ValueError("Inserisci almeno un ETF nel portafoglio.")

    now = dt.datetime.utcnow().isoformat()
    pid = str(portfolio_id or "").strip()

    with _get_conn() as conn:
        if pid:
            existing = conn.execute("SELECT * FROM fire_portfolios WHERE id = ?", (pid,)).fetchone()
            if existing and not bool(existing["is_preset"]):
                conn.execute(
                    """
                    UPDATE fire_portfolios
                    SET name = ?, description = ?, allocations_json = ?, sim_config_json = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (clean_name, description, json.dumps(allocations), json.dumps(sim_config), now, pid),
                )
                conn.commit()
                updated = conn.execute("SELECT * FROM fire_portfolios WHERE id = ?", (pid,)).fetchone()
                return _row_to_portfolio(updated)

        new_id = f"fire_custom_{uuid.uuid4().hex[:10]}"
        conn.execute(
            """
            INSERT INTO fire_portfolios (id, name, description, is_preset, allocations_json, sim_config_json, created_at, updated_at)
            VALUES (?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (new_id, clean_name, description, json.dumps(allocations), json.dumps(sim_config), now, now),
        )
        conn.commit()
        created = conn.execute("SELECT * FROM fire_portfolios WHERE id = ?", (new_id,)).fetchone()
        return _row_to_portfolio(created)


def delete_fire_portfolio(portfolio_id: str) -> bool:
    init_fire_db()
    with _get_conn() as conn:
        row = conn.execute("SELECT is_preset FROM fire_portfolios WHERE id = ?", (portfolio_id,)).fetchone()
        if not row:
            return False
        if bool(row["is_preset"]):
            raise ValueError("I portafogli preset di sistema non possono essere eliminati.")
        conn.execute("DELETE FROM fire_portfolios WHERE id = ?", (portfolio_id,))
        conn.commit()
        return True


def _normalize_allocations(allocations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    cleaned = []
    for a in allocations or []:
        sym = str(a.get("symbol") or "").strip().upper()
        w = float(a.get("weight_pct") or 0.0)
        if sym and w > 0:
            cleaned.append({
                "symbol": sym,
                "weight_pct": w,
                "ter_pct": a.get("ter_pct"),
                "expected_return_pct": a.get("expected_return_pct"),
            })
    if not cleaned:
        raise ValueError("Nessun ETF valido con peso > 0%.")
    tot = sum(x["weight_pct"] for x in cleaned)
    for x in cleaned:
        x["weight_norm"] = x["weight_pct"] / tot
        x["weight_pct_norm"] = round(x["weight_norm"] * 100.0, 2)
    return cleaned


def analyze_portfolio_etfs(allocations: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Fetch JustETF profiles for every constituent ETF and compute:
    - Weighted TER, Dividend Yield, Expected CAGR & Volatility
    - Look-through Asset Allocation, Sector Breakdown, Geography Breakdown,
      and Aggregated Top Holdings across all ETFs
    - Common overlapping monthly return DataFrame for historical PAC backtest
      and covariance matrix estimation.
    """
    norm_allocs = _normalize_allocations(allocations)
    profiles: Dict[str, Dict[str, Any]] = {}
    for item in norm_allocs:
        sym = item["symbol"]
        if sym not in profiles:
            profiles[sym] = get_etf_profile(sym)

    weighted_ter = 0.0
    weighted_div_yield = 0.0
    weighted_dist_div_yield = 0.0
    weighted_cagr = 0.0
    weighted_5y_cagr = 0.0
    weighted_10y_cagr = 0.0
    weighted_15y_cagr = 0.0
    weighted_20y_cagr = 0.0
    weighted_max_cagr = 0.0
    weighted_years_hist = 0.0
    weighted_vol_indep = 0.0
    weighted_5y_vol = 0.0
    weighted_10y_vol = 0.0
    weighted_15y_vol = 0.0
    weighted_20y_vol = 0.0

    blended_assets = {"equity": 0.0, "bond": 0.0, "cash": 0.0, "other": 0.0}
    blended_sectors: Dict[str, float] = {}
    blended_geo: Dict[str, float] = {}
    blended_holdings: Dict[str, Dict[str, Any]] = {}

    constituents_summary = []
    series_dict: Dict[str, pd.Series] = {}

    for item in norm_allocs:
        sym = item["symbol"]
        w = item["weight_norm"]
        prof = profiles[sym]
        ident = prof.get("identity") or {}
        costs = prof.get("costs_structure") or {}
        perf = prof.get("performance") or {}
        comp = prof.get("composition") or {}

        ter = float(item["ter_pct"]) if item.get("ter_pct") is not None else float(costs.get("ter_pct") or 0.25)
        dy = float(costs.get("dividend_yield_pct") or 0.0)
        cagr = float(item["expected_return_pct"]) if item.get("expected_return_pct") is not None else float(perf.get("expected_cagr_pct") or 7.5)
        max_cagr = float(perf.get("ret_max_cagr_pct")) if perf.get("ret_max_cagr_pct") is not None else cagr
        cagr_5y = float(perf.get("ret_5y_cagr_pct")) if perf.get("ret_5y_cagr_pct") is not None else max_cagr
        cagr_10y = float(perf.get("ret_10y_cagr_pct")) if perf.get("ret_10y_cagr_pct") is not None else max_cagr
        cagr_15y = float(perf.get("ret_15y_cagr_pct")) if perf.get("ret_15y_cagr_pct") is not None else max_cagr
        cagr_20y = float(perf.get("ret_20y_cagr_pct")) if perf.get("ret_20y_cagr_pct") is not None else max_cagr
        yrs_h = float(perf.get("years_history") or 0.0)
        vol = float(perf.get("expected_vol_pct") or 15.0)
        vol_5y = float(perf.get("vol_5y_pct")) if perf.get("vol_5y_pct") is not None else vol
        vol_10y = float(perf.get("vol_10y_pct")) if perf.get("vol_10y_pct") is not None else vol
        vol_15y = float(perf.get("vol_15y_pct")) if perf.get("vol_15y_pct") is not None else vol
        vol_20y = float(perf.get("vol_20y_pct")) if perf.get("vol_20y_pct") is not None else vol

        weighted_ter += w * ter
        weighted_div_yield += w * dy
        if str(costs.get("distribution") or "").lower().startswith("dist"):
            weighted_dist_div_yield += w * dy
        weighted_cagr += w * cagr
        weighted_5y_cagr += w * cagr_5y
        weighted_10y_cagr += w * cagr_10y
        weighted_15y_cagr += w * cagr_15y
        weighted_20y_cagr += w * cagr_20y
        weighted_max_cagr += w * max_cagr
        weighted_years_hist += w * yrs_h
        weighted_vol_indep += w * vol
        weighted_5y_vol += w * vol_5y
        weighted_10y_vol += w * vol_10y
        weighted_15y_vol += w * vol_15y
        weighted_20y_vol += w * vol_20y

        # Asset classes
        aa = comp.get("asset_allocation") or {}
        for k in blended_assets:
            blended_assets[k] += w * float(aa.get(k) or 0.0)

        # Sectors
        for sec in comp.get("sector_weights") or []:
            sname = sec.get("sector") or sec.get("key") or "Altro"
            blended_sectors[sname] = blended_sectors.get(sname, 0.0) + w * float(sec.get("weight_pct") or 0.0)

        # Geography
        for geo in comp.get("geography_weights") or []:
            rname = geo.get("region") or "Altro"
            blended_geo[rname] = blended_geo.get(rname, 0.0) + w * float(geo.get("weight_pct") or 0.0)

        # Look-through top holdings
        for h in comp.get("top_holdings") or []:
            hsym = str(h.get("symbol") or h.get("name") or "").upper()
            if not hsym:
                continue
            contrib = w * float(h.get("weight_pct") or 0.0)
            if hsym not in blended_holdings:
                blended_holdings[hsym] = {"symbol": hsym, "name": h.get("name") or hsym, "weight_pct": 0.0}
            blended_holdings[hsym]["weight_pct"] += contrib

        # Monthly returns series
        m_list = prof.get("monthly_returns") or []
        if len(m_list) >= 6:
            s = pd.Series(
                [float(x["ret"]) for x in m_list],
                index=[str(x["date"]) for x in m_list],
                name=sym,
            )
            # deduplicate index if any
            s = s[~s.index.duplicated(keep="last")]
            series_dict[sym] = s

        constituents_summary.append({
            "symbol": sym,
            "isin": ident.get("isin", "N/D"),
            "name": ident.get("name", sym),
            "category": ident.get("category", "ETF"),
            "asset_class": ident.get("asset_class", "Equity"),
            "currency": ident.get("currency", "EUR"),
            "distribution": costs.get("distribution", "N/D"),
            "replication": costs.get("replication", "N/D"),
            "weight_pct": item["weight_pct_norm"],
            "ter_pct": round(ter, 3),
            "dividend_yield_pct": round(dy, 2),
            "expected_cagr_pct": round(cagr, 2),
            "expected_vol_pct": round(vol, 2),
            "ret_1y_pct": perf.get("ret_1y_pct"),
            "ret_5y_cagr_pct": perf.get("ret_5y_cagr_pct"),
            "max_drawdown_pct": perf.get("max_drawdown_pct"),
            "years_history": perf.get("years_history", 0.0),
            "price": (prof.get("quote") or {}).get("price"),
        })

    # Compute true portfolio volatility using historical covariance when overlapping series exist
    aligned_df = pd.DataFrame()
    portfolio_vol_ann = weighted_vol_indep
    hist_port_cagr = None
    hist_sharpe = None

    if series_dict:
        # Align on common months across all ETFs with data
        syms_with_data = [c["symbol"] for c in constituents_summary if c["symbol"] in series_dict]
        if syms_with_data:
            df_join = pd.concat([series_dict[s] for s in syms_with_data], axis=1, join="inner").dropna()
            if len(df_join) >= 12:
                aligned_df = df_join
                # Weights re-normalized across available historical series for cov calculation
                w_map = {x["symbol"]: x["weight_norm"] for x in norm_allocs}
                w_vec = np.array([w_map[s] for s in syms_with_data], dtype=float)
                w_vec = w_vec / w_vec.sum()
                cov_m = np.cov(df_join.values.T, ddof=1)
                if cov_m.ndim == 0:
                    port_var_m = float(cov_m) * (w_vec[0] ** 2)
                else:
                    port_var_m = float(w_vec @ cov_m @ w_vec)
                if np.isfinite(port_var_m) and port_var_m >= 0:
                    portfolio_vol_ann = math.sqrt(port_var_m) * math.sqrt(12.0) * 100.0
                # Historical blended CAGR over common period
                port_m = df_join.values @ w_vec
                cum_factor = float(np.prod(1.0 + port_m))
                n_m = len(port_m)
                if cum_factor > 0 and n_m >= 12:
                    hist_port_cagr = ((cum_factor ** (12.0 / n_m)) - 1.0) * 100.0
                    hist_sharpe = (hist_port_cagr - 3.0) / portfolio_vol_ann if portfolio_vol_ann > 0.1 else 0.0

    # Format look-through breakdowns
    sectors_sorted = sorted(
        [{"sector": k, "weight_pct": round(v, 2)} for k, v in blended_sectors.items() if v > 0.1],
        key=lambda x: x["weight_pct"],
        reverse=True,
    )
    geo_sorted = sorted(
        [{"region": k, "weight_pct": round(v, 2)} for k, v in blended_geo.items() if v > 0.1],
        key=lambda x: x["weight_pct"],
        reverse=True,
    )
    holdings_sorted = sorted(
        [{"symbol": v["symbol"], "name": v["name"], "weight_pct": round(v["weight_pct"], 2)} for v in blended_holdings.values()],
        key=lambda x: x["weight_pct"],
        reverse=True,
    )[:12]

    return {
        "constituents": constituents_summary,
        "weighted_ter_pct": round(weighted_ter, 3),
        "weighted_dividend_yield_pct": round(weighted_div_yield, 2),
        "weighted_dist_dividend_yield_pct": round(weighted_dist_div_yield, 2),
        "weighted_cagr_pct": round(weighted_cagr, 2),
        "weighted_max_cagr_pct": round(weighted_max_cagr, 2),
        "window_cagrs": {
            "5y": round(weighted_5y_cagr, 2),
            "10y": round(weighted_10y_cagr, 2),
            "15y": round(weighted_15y_cagr, 2),
            "20y": round(weighted_20y_cagr, 2),
            "max": round(weighted_max_cagr, 2),
        },
        "window_vols": {
            "5y": round(weighted_5y_vol, 2),
            "10y": round(weighted_10y_vol, 2),
            "15y": round(weighted_15y_vol, 2),
            "20y": round(weighted_20y_vol, 2),
            "max": round(portfolio_vol_ann, 2),
        },
        "weighted_years_history": round(weighted_years_hist, 1),
        "portfolio_vol_pct": round(portfolio_vol_ann, 2),
        "hist_common_cagr_pct": round(hist_port_cagr, 2) if hist_port_cagr is not None else None,
        "hist_sharpe": round(hist_sharpe, 2) if hist_sharpe is not None else None,
        "lookthrough": {
            "asset_allocation": {k: round(v, 2) for k, v in blended_assets.items()},
            "sectors": sectors_sorted,
            "geography": geo_sorted,
            "top_holdings": holdings_sorted,
        },
        "_aligned_df": aligned_df,
        "_norm_allocs": norm_allocs,
    }


def _simulate_deterministic(
    initial_capital: float,
    monthly_contribution: float,
    contribution_growth_pct: float,
    horizon_years: int,
    gross_return_pct: float,
    ter_pct: float,
    annual_bollo_pct: float,
    broker_fee_monthly: float,
    inflation_pct: float,
    tax_rate_pct: float,
    monthly_expenses_today: float,
    swr_pct: float,
    current_age: Optional[int],
) -> Dict[str, Any]:
    """Run exact month-by-month deterministic accumulation projection."""
    months = max(12, int(horizon_years) * 12)
    r_gross_ann = float(gross_return_pct) / 100.0
    r_gross_m = (1.0 + max(-0.90, r_gross_ann)) ** (1.0 / 12.0) - 1.0
    ongoing_fee_ann = max(0.0, (float(ter_pct) + float(annual_bollo_pct)) / 100.0)
    fee_m = ongoing_fee_ann / 12.0
    infl_ann = max(-0.05, float(inflation_pct) / 100.0)
    contrib_grow_ann = float(contribution_growth_pct) / 100.0
    tax_rate = max(0.0, min(0.60, float(tax_rate_pct) / 100.0))
    swr = max(0.01, float(swr_pct) / 100.0)

    fire_target_real = (float(monthly_expenses_today) * 12.0) / swr if monthly_expenses_today > 0 else 0.0
    lean_target_real = fire_target_real * 0.75
    fat_target_real = fire_target_real * 1.50

    bal_gross = float(initial_capital)
    bal_net = float(initial_capital)
    contributed_nom = float(initial_capital)
    direct_fees_paid = 0.0
    ter_paid_cum = 0.0
    bollo_paid_cum = 0.0
    broker_paid_cum = 0.0

    # Net real annual rate for Coast FIRE calculation
    net_nom_ann = (1.0 + r_gross_ann) * (1.0 - ongoing_fee_ann) - 1.0
    net_real_ann = ((1.0 + net_nom_ann) / (1.0 + infl_ann)) - 1.0

    yearly_rows = [
        {
            "year": 0,
            "age": current_age,
            "contributed_nom": round(contributed_nom, 2),
            "nominal_gross": round(bal_gross, 2),
            "nominal_net": round(bal_net, 2),
            "real_net": round(bal_net, 2),
            "after_tax_real": round(bal_net, 2),
            "fee_drag_cum": 0.0,
            "direct_fees_cum": 0.0,
            "fire_target_real": round(fire_target_real, 2),
            "fire_target_nom": round(fire_target_real, 2),
            "monthly_income_real": round((bal_net * swr) / 12.0, 2),
        }
    ]

    fire_year = None
    lean_fire_year = None
    fat_fire_year = None
    coast_fire_year = 0 if (fire_target_real > 0 and net_real_ann > -0.5 and bal_net >= fire_target_real / ((1.0 + net_real_ann) ** horizon_years)) else None

    for m in range(1, months + 1):
        yr_idx = (m - 1) // 12
        t_years = m / 12.0
        infl_factor = (1.0 + infl_ann) ** t_years

        step_contrib = float(monthly_contribution) * ((1.0 + contrib_grow_ann) ** yr_idx)
        broker_fee = min(step_contrib, max(0.0, float(broker_fee_monthly))) if step_contrib > 0 else 0.0
        invested_contrib = max(0.0, step_contrib - broker_fee)

        # Gross path (no TER, no bollo, no broker fees)
        bal_gross = (bal_gross + step_contrib) * (1.0 + r_gross_m)

        # Net path (with broker fee, TER, and bollo)
        bal_before_fees = (bal_net + invested_contrib) * (1.0 + r_gross_m)
        m_ter = bal_before_fees * (float(ter_pct) / 100.0 / 12.0)
        m_bollo = bal_before_fees * (float(annual_bollo_pct) / 100.0 / 12.0)
        bal_net = max(0.0, bal_before_fees - m_ter - m_bollo)

        contributed_nom += step_contrib
        broker_paid_cum += broker_fee
        ter_paid_cum += m_ter
        bollo_paid_cum += m_bollo
        direct_fees_paid = broker_paid_cum + ter_paid_cum + bollo_paid_cum

        real_net = bal_net / infl_factor
        if fire_target_real > 0:
            if lean_fire_year is None and real_net >= lean_target_real:
                lean_fire_year = round(t_years, 2)
            if fire_year is None and real_net >= fire_target_real:
                fire_year = round(t_years, 2)
            if fat_fire_year is None and real_net >= fat_target_real:
                fat_fire_year = round(t_years, 2)
            rem_years = max(0.0, horizon_years - t_years)
            coast_needed_real = fire_target_real / ((1.0 + net_real_ann) ** rem_years) if (1.0 + net_real_ann) > 0.01 else fire_target_real
            if coast_fire_year is None and real_net >= coast_needed_real:
                coast_fire_year = round(t_years, 2)

        if m % 12 == 0:
            yr = m // 12
            gain_nom = max(0.0, bal_net - contributed_nom)
            after_tax_nom = bal_net - gain_nom * tax_rate
            after_tax_real = after_tax_nom / infl_factor
            yearly_rows.append({
                "year": yr,
                "age": (current_age + yr) if current_age is not None else None,
                "contributed_nom": round(contributed_nom, 2),
                "nominal_gross": round(bal_gross, 2),
                "nominal_net": round(bal_net, 2),
                "real_net": round(real_net, 2),
                "after_tax_real": round(after_tax_real, 2),
                "fee_drag_cum": round(max(0.0, bal_gross - bal_net), 2),
                "direct_fees_cum": round(direct_fees_paid, 2),
                "fire_target_real": round(fire_target_real, 2),
                "fire_target_nom": round(fire_target_real * infl_factor, 2),
                "monthly_income_real": round((real_net * swr) / 12.0, 2),
            })

    final = yearly_rows[-1]
    coast_today_real = (
        round(fire_target_real / ((1.0 + net_real_ann) ** horizon_years), 2)
        if fire_target_real > 0 and (1.0 + net_real_ann) > 0.01
        else None
    )

    return {
        "yearly": yearly_rows,
        "summary": {
            "net_nominal_rate_pct": round(net_nom_ann * 100.0, 2),
            "net_real_rate_pct": round(net_real_ann * 100.0, 2),
            "final_contributed_nom": final["contributed_nom"],
            "final_nominal_gross": final["nominal_gross"],
            "final_nominal_net": final["nominal_net"],
            "final_real_net": final["real_net"],
            "final_after_tax_real": final["after_tax_real"],
            "total_fee_drag_nom": final["fee_drag_cum"],
            "total_direct_fees_nom": final["direct_fees_cum"],
            "ter_paid_nom": round(ter_paid_cum, 2),
            "bollo_paid_nom": round(bollo_paid_cum, 2),
            "broker_paid_nom": round(broker_paid_cum, 2),
            "inflation_erosion_nom": round(max(0.0, final["nominal_net"] - final["real_net"]), 2),
            "monthly_income_real": final["monthly_income_real"],
            "fire_target_real": round(fire_target_real, 2),
            "lean_fire_target_real": round(lean_target_real, 2),
            "fat_fire_target_real": round(fat_target_real, 2),
            "coast_fire_today_real": coast_today_real,
            "years_to_fire": fire_year,
            "years_to_lean_fire": lean_fire_year,
            "years_to_fat_fire": fat_fire_year,
            "years_to_coast_fire": coast_fire_year,
            "fire_age": round(current_age + fire_year, 1) if (current_age is not None and fire_year is not None) else None,
        },
    }


def _simulate_monte_carlo(
    initial_capital: float,
    monthly_contribution: float,
    contribution_growth_pct: float,
    horizon_years: int,
    gross_return_pct: float,
    vol_ann_pct: float,
    ter_pct: float,
    annual_bollo_pct: float,
    broker_fee_monthly: float,
    inflation_pct: float,
    monthly_expenses_today: float,
    swr_pct: float,
    decumulation_years: int = 30,
    n_sims: int = 1000,
) -> Dict[str, Any]:
    """Vectorized Monte Carlo for accumulation + post-FIRE decumulation stress test."""
    rng = np.random.default_rng(42)
    n_sims = max(200, min(3000, int(n_sims)))
    months = max(12, int(horizon_years) * 12)

    r_gross_ann = max(-0.50, float(gross_return_pct) / 100.0)
    vol_ann = max(0.005, float(vol_ann_pct) / 100.0)
    mu_m = math.log(1.0 + r_gross_ann) / 12.0
    sigma_m = vol_ann / math.sqrt(12.0)

    ongoing_fee_m = max(0.0, (float(ter_pct) + float(annual_bollo_pct)) / 100.0) / 12.0
    infl_ann = max(-0.05, float(inflation_pct) / 100.0)
    contrib_grow_ann = float(contribution_growth_pct) / 100.0
    swr = max(0.01, float(swr_pct) / 100.0)
    fire_target_real = (float(monthly_expenses_today) * 12.0) / swr if monthly_expenses_today > 0 else 0.0

    # Generate all monthly return shocks: shape (n_sims, months)
    shocks = rng.normal(loc=mu_m, scale=sigma_m, size=(n_sims, months))
    ret_factors = np.exp(shocks) * (1.0 - ongoing_fee_m)

    bal = np.full(n_sims, float(initial_capital), dtype=float)
    yearly_percentiles = [
        {
            "year": 0,
            "p10_real": round(float(initial_capital), 2),
            "p25_real": round(float(initial_capital), 2),
            "p50_real": round(float(initial_capital), 2),
            "p75_real": round(float(initial_capital), 2),
            "p90_real": round(float(initial_capital), 2),
            "p50_nom": round(float(initial_capital), 2),
        }
    ]

    for m in range(1, months + 1):
        yr_idx = (m - 1) // 12
        step_contrib = float(monthly_contribution) * ((1.0 + contrib_grow_ann) ** yr_idx)
        broker_fee = min(step_contrib, max(0.0, float(broker_fee_monthly))) if step_contrib > 0 else 0.0
        invested = max(0.0, step_contrib - broker_fee)

        bal = np.maximum(0.0, (bal + invested) * ret_factors[:, m - 1])

        if m % 12 == 0:
            yr = m // 12
            infl_factor = (1.0 + infl_ann) ** yr
            real_bal = bal / infl_factor
            p10, p25, p50, p75, p90 = np.percentile(real_bal, [10, 25, 50, 75, 90])
            p50_nom = float(np.percentile(bal, 50))
            yearly_percentiles.append({
                "year": yr,
                "p10_real": round(float(p10), 2),
                "p25_real": round(float(p25), 2),
                "p50_real": round(float(p50), 2),
                "p75_real": round(float(p75), 2),
                "p90_real": round(float(p90), 2),
                "p50_nom": round(p50_nom, 2),
            })

    final_real = bal / ((1.0 + infl_ann) ** horizon_years)
    fire_prob = float(np.mean(final_real >= fire_target_real) * 100.0) if fire_target_real > 0 else 100.0

    # Histogram of final real wealth (10 buckets clipped at P98 for readability)
    clip_hi = max(1000.0, float(np.percentile(final_real, 98)))
    clipped = np.clip(final_real, 0.0, clip_hi)
    counts, edges = np.histogram(clipped, bins=10)
    histogram = [
        {
            "range_label": f"€{int(edges[i]/1000)}k–{int(edges[i+1]/1000)}k",
            "count": int(counts[i]),
            "pct": round(float(counts[i]) / n_sims * 100.0, 1),
        }
        for i in range(len(counts))
    ]

    # Phase 2: Post-FIRE Decumulation Stress Test (starting from P50 real wealth or FIRE target)
    dec_years = max(10, min(50, int(decumulation_years)))
    dec_months = dec_years * 12
    start_dec_real = float(np.percentile(final_real, 50))
    if start_dec_real <= 0:
        start_dec_real = max(1000.0, fire_target_real)

    # Monthly real withdrawal based on user's monthly_expenses_today (or SWR of start_dec_real)
    monthly_wd_real = float(monthly_expenses_today) if monthly_expenses_today > 0 else (start_dec_real * swr / 12.0)

    # Real stochastic return factor (already deflated by monthly inflation)
    infl_m = (1.0 + infl_ann) ** (1.0 / 12.0)
    dec_shocks = rng.normal(loc=mu_m, scale=sigma_m, size=(n_sims, dec_months))
    dec_real_factors = (np.exp(dec_shocks) * (1.0 - ongoing_fee_m)) / infl_m

    dec_bal = np.full(n_sims, start_dec_real, dtype=float)
    dec_yearly = [
        {
            "year": 0,
            "p10_real": round(start_dec_real, 2),
            "p50_real": round(start_dec_real, 2),
            "p90_real": round(start_dec_real, 2),
            "survival_pct": 100.0,
        }
    ]
    for m in range(1, dec_months + 1):
        dec_bal = np.where(dec_bal > 0, np.maximum(0.0, (dec_bal - monthly_wd_real) * dec_real_factors[:, m - 1]), 0.0)
        if m % 12 == 0:
            yr = m // 12
            p10, p50, p90 = np.percentile(dec_bal, [10, 50, 90])
            surv = float(np.mean(dec_bal > 0) * 100.0)
            dec_yearly.append({
                "year": yr,
                "p10_real": round(float(p10), 2),
                "p50_real": round(float(p50), 2),
                "p90_real": round(float(p90), 2),
                "survival_pct": round(surv, 1),
            })

    return {
        "n_sims": n_sims,
        "yearly": yearly_percentiles,
        "fire_probability_pct": round(fire_prob, 1),
        "final_real_percentiles": {
            "p10": yearly_percentiles[-1]["p10_real"],
            "p25": yearly_percentiles[-1]["p25_real"],
            "p50": yearly_percentiles[-1]["p50_real"],
            "p75": yearly_percentiles[-1]["p75_real"],
            "p90": yearly_percentiles[-1]["p90_real"],
        },
        "histogram": histogram,
        "decumulation": {
            "years": dec_years,
            "starting_real_capital": round(start_dec_real, 2),
            "monthly_withdrawal_real": round(monthly_wd_real, 2),
            "implied_swr_pct": round((monthly_wd_real * 12.0 / start_dec_real) * 100.0, 2) if start_dec_real > 0 else None,
            "fire_reached_at_p50": bool(fire_target_real > 0 and start_dec_real >= fire_target_real),
            "survival_rate_pct": dec_yearly[-1]["survival_pct"],
            "yearly": dec_yearly,
        },
    }


def _simulate_historical_pac(
    aligned_df: pd.DataFrame,
    norm_allocs: List[Dict[str, Any]],
    initial_capital: float,
    monthly_contribution: float,
    broker_fee_monthly: float,
    annual_bollo_pct: float,
    inflation_pct: float,
) -> Dict[str, Any]:
    """Run an actual month-by-month DCA/PAC backtest on overlapping ETF total returns."""
    if aligned_df is None or aligned_df.empty or len(aligned_df) < 12:
        return {"available": False, "reason": "Serie storiche sovrapposte insufficienti (< 12 mesi)."}

    cols = list(aligned_df.columns)
    w_map = {x["symbol"]: x["weight_norm"] for x in norm_allocs}
    w_vec = np.array([w_map[c] for c in cols], dtype=float)
    w_vec = w_vec / w_vec.sum()

    dates = list(aligned_df.index)
    # Historical ETF total returns already reflect each ETF's TER; apply broker fee + bollo
    bollo_m = max(0.0, float(annual_bollo_pct) / 100.0) / 12.0
    infl_m = (1.0 + max(-0.05, float(inflation_pct) / 100.0)) ** (1.0 / 12.0)

    # Annual rebalancing simulation on constituent asset buckets
    buckets = np.full(len(cols), 0.0, dtype=float) + float(initial_capital) * w_vec
    contributed = float(initial_capital)
    infl_cum = 1.0

    series = [
        {
            "date": "START",
            "contributed": round(contributed, 2),
            "nominal_value": round(float(buckets.sum()), 2),
            "real_value": round(float(buckets.sum()), 2),
        }
    ]

    vals_nom = [float(buckets.sum())]
    # Also track pure lump-sum normalized growth to compute realized CAGR & max drawdown cleanly
    ls_val = 100.0
    ls_series = [100.0]

    for i, dt_str in enumerate(dates):
        r_vec = aligned_df.iloc[i].values.astype(float)
        port_r = float(np.dot(r_vec, w_vec))
        ls_val *= (1.0 + port_r) * (1.0 - bollo_m)
        ls_series.append(ls_val)

        broker_fee = min(float(monthly_contribution), max(0.0, float(broker_fee_monthly))) if monthly_contribution > 0 else 0.0
        invested = max(0.0, float(monthly_contribution) - broker_fee)

        # Add monthly contribution according to target weights, then apply month returns & bollo
        buckets = (buckets + invested * w_vec) * (1.0 + r_vec) * (1.0 - bollo_m)
        buckets = np.maximum(0.0, buckets)
        contributed += float(monthly_contribution)
        infl_cum *= infl_m

        # Rebalance annually
        if (i + 1) % 12 == 0:
            tot_b = float(buckets.sum())
            buckets = tot_b * w_vec

        tot_nom = float(buckets.sum())
        tot_real = tot_nom / infl_cum
        vals_nom.append(tot_nom)

        series.append({
            "date": dt_str,
            "contributed": round(contributed, 2),
            "nominal_value": round(tot_nom, 2),
            "real_value": round(tot_real, 2),
        })

    n_months = len(dates)
    ls_arr = np.array(ls_series, dtype=float)
    peaks = np.maximum.accumulate(ls_arr)
    max_dd = float(np.min((ls_arr / peaks) - 1.0) * 100.0)
    realized_cagr = (((ls_arr[-1] / ls_arr[0]) ** (12.0 / n_months)) - 1.0) * 100.0
    final_nom = series[-1]["nominal_value"]
    final_real = series[-1]["real_value"]
    gain_pct = ((final_nom / contributed) - 1.0) * 100.0 if contributed > 0 else 0.0

    return {
        "available": True,
        "start_date": dates[0],
        "end_date": dates[-1],
        "months": n_months,
        "years": round(n_months / 12.0, 1),
        "total_contributed": round(contributed, 2),
        "final_nominal": round(final_nom, 2),
        "final_real": round(final_real, 2),
        "pac_gain_pct": round(gain_pct, 2),
        "realized_cagr_pct": round(realized_cagr, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "series": series,
    }


def run_fire_simulation(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute full FIRE & ETF multi-simulation suite.
    """
    allocations = payload.get("allocations") or []
    analysis = analyze_portfolio_etfs(allocations)

    initial_capital = max(0.0, float(payload.get("initial_capital") if payload.get("initial_capital") is not None else 10000.0))
    monthly_contribution = max(0.0, float(payload.get("monthly_contribution") if payload.get("monthly_contribution") is not None else 500.0))
    contribution_growth_pct = float(payload.get("contribution_growth_pct") if payload.get("contribution_growth_pct") is not None else 2.0)
    horizon_years = max(1, min(60, int(payload.get("horizon_years") if payload.get("horizon_years") is not None else 25)))

    cpi_rates = get_historical_cpi_rates()
    inflation_mode = str(payload.get("inflation_mode") or "custom").lower()
    if inflation_mode == "cpi_10y":
        inflation_pct = float(cpi_rates["cpi_10y"])
    elif inflation_mode == "cpi_20y":
        inflation_pct = float(cpi_rates["cpi_20y"])
    else:
        inflation_pct = float(payload.get("inflation_pct") if payload.get("inflation_pct") is not None else 2.5)

    broker_fee_monthly = max(0.0, float(payload.get("broker_fee_monthly") if payload.get("broker_fee_monthly") is not None else 2.0))
    annual_bollo_pct = max(0.0, float(payload.get("annual_bollo_pct") if payload.get("annual_bollo_pct") is not None else 0.20))
    tax_rate_pct = max(0.0, float(payload.get("tax_rate_pct") if payload.get("tax_rate_pct") is not None else 26.0))
    monthly_expenses_today = max(0.0, float(payload.get("monthly_expenses_today") if payload.get("monthly_expenses_today") is not None else 2000.0))
    swr_pct = max(1.0, min(12.0, float(payload.get("swr_pct") if payload.get("swr_pct") is not None else 4.0)))
    decumulation_years = max(10, min(50, int(payload.get("decumulation_years") if payload.get("decumulation_years") is not None else 30)))

    raw_age = payload.get("current_age")
    current_age = int(raw_age) if raw_age not in (None, "", 0) else None

    ter_mode = str(payload.get("ter_mode") or "auto").lower()
    if ter_mode == "custom" and payload.get("ter_override_pct") not in (None, ""):
        ter_pct = max(0.0, float(payload["ter_override_pct"]))
    elif payload.get("ter_override_pct") not in (None, "") and ter_mode != "auto":
        ter_pct = max(0.0, float(payload["ter_override_pct"]))
    else:
        ter_pct = analysis["weighted_ter_pct"]

    # Annual fiscal drag on distributing ETFs (dividends taxed before reinvestment during PAC)
    dist_div_yield = float(analysis.get("weighted_dist_dividend_yield_pct") or 0.0)
    div_tax_drag_pct = round(dist_div_yield * (tax_rate_pct / 100.0), 3)
    effective_ter_plus_div_drag = ter_pct + div_tax_drag_pct
    return_mode = str(payload.get("return_mode") or "historical_10y").lower()
    win_cagrs = analysis.get("window_cagrs") or {}
    win_vols = analysis.get("window_vols") or {}
    if return_mode == "custom" and payload.get("custom_return_pct") not in (None, ""):
        gross_return_pct = float(payload["custom_return_pct"])
    elif return_mode == "historical_5y":
        gross_return_pct = float(win_cagrs.get("5y", analysis["weighted_cagr_pct"]))
    elif return_mode in ("historical_10y", "historical"):
        gross_return_pct = float(win_cagrs.get("10y", analysis["weighted_cagr_pct"]))
    elif return_mode == "historical_15y":
        gross_return_pct = float(win_cagrs.get("15y", analysis["weighted_max_cagr_pct"]))
    elif return_mode == "historical_20y":
        gross_return_pct = float(win_cagrs.get("20y", analysis["weighted_max_cagr_pct"]))
    elif return_mode == "historical_max":
        gross_return_pct = analysis["weighted_max_cagr_pct"]
    elif return_mode == "prudent":
        # Long-term equilibrium estimate capped by asset-class look-through
        aa = analysis["lookthrough"]["asset_allocation"]
        eq_w = float(aa.get("equity") or 0.0) / 100.0
        bd_w = float(aa.get("bond") or 0.0) / 100.0
        ca_w = float(aa.get("cash") or 0.0) / 100.0
        ot_w = float(aa.get("other") or 0.0) / 100.0
        eq_ret = eq_w * 7.5 + bd_w * 3.2 + ca_w * 2.5 + ot_w * 5.0
        gross_return_pct = min(max(eq_ret, 2.0), 9.0)
    else:
        gross_return_pct = analysis["weighted_cagr_pct"]

    if return_mode == "custom" and payload.get("custom_vol_pct") not in (None, ""):
        vol_ann_pct = float(payload["custom_vol_pct"])
    elif return_mode == "historical_5y":
        vol_ann_pct = float(win_vols.get("5y", analysis["portfolio_vol_pct"]))
    elif return_mode in ("historical_10y", "historical"):
        vol_ann_pct = float(win_vols.get("10y", analysis["portfolio_vol_pct"]))
    elif return_mode == "historical_15y":
        vol_ann_pct = float(win_vols.get("15y", analysis["portfolio_vol_pct"]))
    elif return_mode == "historical_20y":
        vol_ann_pct = float(win_vols.get("20y", analysis["portfolio_vol_pct"]))
    else:
        vol_ann_pct = analysis["portfolio_vol_pct"]

    # 1. Base deterministic simulation
    det = _simulate_deterministic(
        initial_capital=initial_capital,
        monthly_contribution=monthly_contribution,
        contribution_growth_pct=contribution_growth_pct,
        horizon_years=horizon_years,
        gross_return_pct=gross_return_pct,
        ter_pct=effective_ter_plus_div_drag,
        annual_bollo_pct=annual_bollo_pct,
        broker_fee_monthly=broker_fee_monthly,
        inflation_pct=inflation_pct,
        tax_rate_pct=tax_rate_pct,
        monthly_expenses_today=monthly_expenses_today,
        swr_pct=swr_pct,
        current_age=current_age,
    )

    # 2. Monte Carlo & Post-FIRE Decumulation
    mc = _simulate_monte_carlo(
        initial_capital=initial_capital,
        monthly_contribution=monthly_contribution,
        contribution_growth_pct=contribution_growth_pct,
        horizon_years=horizon_years,
        gross_return_pct=gross_return_pct,
        vol_ann_pct=vol_ann_pct,
        ter_pct=effective_ter_plus_div_drag,
        annual_bollo_pct=annual_bollo_pct,
        broker_fee_monthly=broker_fee_monthly,
        inflation_pct=inflation_pct,
        monthly_expenses_today=monthly_expenses_today,
        swr_pct=swr_pct,
        decumulation_years=decumulation_years,
        n_sims=int(payload.get("n_sims") or 1000),
    )

    # 3. Historical PAC Backtest
    hist_pac = _simulate_historical_pac(
        aligned_df=analysis["_aligned_df"],
        norm_allocs=analysis["_norm_allocs"],
        initial_capital=initial_capital,
        monthly_contribution=monthly_contribution,
        broker_fee_monthly=broker_fee_monthly,
        annual_bollo_pct=annual_bollo_pct,
        inflation_pct=inflation_pct,
    )

    # 4. Multi-Scenario & Cost Comparison Matrix
    # Expensive active bank fund benchmark (1.80% TER + 2% entry load simulated via higher broker fee)
    bank_entry_fee_m = monthly_contribution * 0.02
    bank_det = _simulate_deterministic(
        initial_capital=initial_capital * 0.98,
        monthly_contribution=monthly_contribution,
        contribution_growth_pct=contribution_growth_pct,
        horizon_years=horizon_years,
        gross_return_pct=gross_return_pct,
        ter_pct=1.80 + div_tax_drag_pct,
        annual_bollo_pct=annual_bollo_pct,
        broker_fee_monthly=max(broker_fee_monthly, bank_entry_fee_m),
        inflation_pct=inflation_pct,
        tax_rate_pct=tax_rate_pct,
        monthly_expenses_today=monthly_expenses_today,
        swr_pct=swr_pct,
        current_age=current_age,
    )
    stag_det = _simulate_deterministic(
        initial_capital=initial_capital,
        monthly_contribution=monthly_contribution,
        contribution_growth_pct=contribution_growth_pct,
        horizon_years=horizon_years,
        gross_return_pct=max(0.5, gross_return_pct - 2.5),
        ter_pct=effective_ter_plus_div_drag,
        annual_bollo_pct=annual_bollo_pct,
        broker_fee_monthly=broker_fee_monthly,
        inflation_pct=inflation_pct + 1.5,
        tax_rate_pct=tax_rate_pct,
        monthly_expenses_today=monthly_expenses_today,
        swr_pct=swr_pct,
        current_age=current_age,
    )
    bull_det = _simulate_deterministic(
        initial_capital=initial_capital,
        monthly_contribution=monthly_contribution,
        contribution_growth_pct=contribution_growth_pct,
        horizon_years=horizon_years,
        gross_return_pct=gross_return_pct + 2.0,
        ter_pct=effective_ter_plus_div_drag,
        annual_bollo_pct=annual_bollo_pct,
        broker_fee_monthly=broker_fee_monthly,
        inflation_pct=max(1.0, inflation_pct - 0.5),
        tax_rate_pct=tax_rate_pct,
        monthly_expenses_today=monthly_expenses_today,
        swr_pct=swr_pct,
        current_age=current_age,
    )

    scenarios = [
        {
            "key": "stagflation",
            "label": "Stress Test / Stagflazione",
            "assumption": f"Rend. {max(0.5, gross_return_pct-2.5):.1f}% · Infl. {inflation_pct+1.5:.1f}%",
            "final_real_net": stag_det["summary"]["final_real_net"],
            "final_nominal_net": stag_det["summary"]["final_nominal_net"],
            "monthly_income_real": stag_det["summary"]["monthly_income_real"],
            "years_to_fire": stag_det["summary"]["years_to_fire"],
        },
        {
            "key": "mc_p25",
            "label": "Monte Carlo Prudente (P25)",
            "assumption": f"25° percentile su {mc['n_sims']} simulazioni",
            "final_real_net": mc["final_real_percentiles"]["p25"],
            "final_nominal_net": None,
            "monthly_income_real": round((mc["final_real_percentiles"]["p25"] * (swr_pct / 100.0)) / 12.0, 2),
            "years_to_fire": None,
        },
        {
            "key": "base",
            "label": "Scenario Base Atteso",
            "assumption": f"Rend. {gross_return_pct:.2f}% · TER {ter_pct:.2f}% · Infl. {inflation_pct:.1f}%",
            "final_real_net": det["summary"]["final_real_net"],
            "final_nominal_net": det["summary"]["final_nominal_net"],
            "monthly_income_real": det["summary"]["monthly_income_real"],
            "years_to_fire": det["summary"]["years_to_fire"],
        },
        {
            "key": "bull",
            "label": "Scenario Favorevole (+2%)",
            "assumption": f"Rend. {gross_return_pct+2.0:.1f}% · Infl. {max(1.0, inflation_pct-0.5):.1f}%",
            "final_real_net": bull_det["summary"]["final_real_net"],
            "final_nominal_net": bull_det["summary"]["final_nominal_net"],
            "monthly_income_real": bull_det["summary"]["monthly_income_real"],
            "years_to_fire": bull_det["summary"]["years_to_fire"],
        },
        {
            "key": "bank_fund",
            "label": "Fondo Bancario Attivo (TER 1.80% + 2% ingr.)",
            "assumption": "Confronto costi gestione attiva vs ETF",
            "final_real_net": bank_det["summary"]["final_real_net"],
            "final_nominal_net": bank_det["summary"]["final_nominal_net"],
            "monthly_income_real": bank_det["summary"]["monthly_income_real"],
            "years_to_fire": bank_det["summary"]["years_to_fire"],
        },
    ]

    fee_savings_vs_bank_real = round(
        max(0.0, det["summary"]["final_real_net"] - bank_det["summary"]["final_real_net"]), 2
    )

    return {
        "ok": True,
        "inputs": {
            "initial_capital": initial_capital,
            "monthly_contribution": monthly_contribution,
            "contribution_growth_pct": contribution_growth_pct,
            "horizon_years": horizon_years,
            "inflation_pct": round(inflation_pct, 2),
            "inflation_mode": inflation_mode,
            "cpi_rates": cpi_rates,
            "ter_pct": round(ter_pct, 3),
            "ter_mode": ter_mode,
            "div_tax_drag_pct": div_tax_drag_pct,
            "annual_bollo_pct": annual_bollo_pct,
            "broker_fee_monthly": broker_fee_monthly,
            "tax_rate_pct": tax_rate_pct,
            "gross_return_pct": round(gross_return_pct, 2),
            "vol_ann_pct": round(vol_ann_pct, 2),
            "monthly_expenses_today": monthly_expenses_today,
            "swr_pct": swr_pct,
            "current_age": current_age,
            "return_mode": return_mode,
        },
        "portfolio": {
            "constituents": analysis["constituents"],
            "weighted_ter_pct": analysis["weighted_ter_pct"],
            "weighted_dividend_yield_pct": analysis["weighted_dividend_yield_pct"],
            "weighted_cagr_pct": analysis["weighted_cagr_pct"],
            "weighted_max_cagr_pct": analysis["weighted_max_cagr_pct"],
            "window_cagrs": analysis["window_cagrs"],
            "window_vols": analysis["window_vols"],
            "weighted_years_history": analysis["weighted_years_history"],
            "portfolio_vol_pct": analysis["portfolio_vol_pct"],
            "hist_common_cagr_pct": analysis["hist_common_cagr_pct"],
            "hist_sharpe": analysis["hist_sharpe"],
            "lookthrough": analysis["lookthrough"],
        },
        "deterministic": det,
        "monte_carlo": mc,
        "historical_backtest": hist_pac,
        "scenarios": scenarios,
        "bank_comparison": {
            "etf_yearly_real": [r["real_net"] for r in det["yearly"]],
            "bank_yearly_real": [r["real_net"] for r in bank_det["yearly"]],
            "years": [r["year"] for r in det["yearly"]],
            "etf_final_real": det["summary"]["final_real_net"],
            "bank_final_real": bank_det["summary"]["final_real_net"],
            "savings_real": fee_savings_vs_bank_real,
        },
    }
