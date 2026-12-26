"""Deterministic golden unit tests for Fair Value, Solidity, and Grounding Gate."""
from __future__ import annotations

import json
import os
import tempfile

import pytest


def _write_fund_fixture(folder: str, sym: str, payload: dict) -> None:
    with open(os.path.join(folder, f"{sym}.json"), "w", encoding="utf-8") as fh:
        json.dump(payload, fh)


def test_fair_value_is_dynamic_and_no_benchmark_bypass(monkeypatch):
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    fv = pytest.importorskip("services.web.fair_value")

    with tempfile.TemporaryDirectory() as tmp:
        _write_fund_fixture(tmp, "AAPL", {
            "ttm": {
                "eps_diluted": 6.0,
                "revenue": 400e9,
                "op_income": 120e9,
                "net_income": 95e9,
                "fcf": 100e9,
                "rd": 30e9,
                "beta": 1.2,
            },
            "instant": {
                "shares_outstanding": 15e9,
                "debt_total": 100e9,
                "cash": 60e9,
                "equity": 70e9,
            },
            "history": {
                "revenue_annual": [{"end": "2022", "val": 360e9}, {"end": "2023", "val": 380e9}, {"end": "2024", "val": 400e9}],
                "net_income_annual": [{"end": "2022", "val": 80e9}, {"end": "2023", "val": 88e9}, {"end": "2024", "val": 95e9}],
                "eps_diluted_annual": [{"end": "2022", "val": 5.0}, {"end": "2023", "val": 5.5}, {"end": "2024", "val": 6.0}],
                "cfo_annual": [{"end": "2024", "val": 110e9}],
                "capex_annual": [{"end": "2024", "val": 10e9}],
            },
            "ratios": {},
        })
        monkeypatch.setenv("WORLDFIN_FUND", tmp)
        monkeypatch.setattr(fv, "_last_close", lambda sym, allow_network=True: 200.0)
        monkeypatch.setattr(fv, "_risk_free_rate", lambda: 0.042)
        monkeypatch.setattr(fv, "_universe", lambda: [])

        res = fv.fair_value("AAPL")
        assert res["available"] is True
        assert res["source"] == "sec_edgar_dynamic"
        # Old hardcoded BENCHMARKS["AAPL"]["avg"] was 175.32 — dynamic output must be computed from fixture
        assert res["fair_value"] != 175.32
        method_names = {m["method"] for m in res["methods"]}
        assert {"dcf", "lynch", "eva", "ev_sales"} <= method_names
        assert all(m["value"] > 0 for m in res["methods"])


def test_fair_value_missing_price_returns_unavailable(monkeypatch):
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    fv = pytest.importorskip("services.web.fair_value")

    monkeypatch.setattr(fv, "_last_close", lambda sym, allow_network=True: None)
    res = fv.fair_value("TSLA")
    # Must NEVER silently substitute 150.0 as a fake price
    assert res["available"] is False
    assert res["reason"] == "no_price_data"


def test_fair_value_skips_unprofitable_methods_instead_of_fabricating(monkeypatch):
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    fv = pytest.importorskip("services.web.fair_value")

    with tempfile.TemporaryDirectory() as tmp:
        _write_fund_fixture(tmp, "LOSSCO", {
            "ttm": {
                "eps_diluted": -2.5,
                "revenue": 1e9,
                "op_income": -200e6,
                "net_income": -250e6,
                "fcf": -150e6,
            },
            "instant": {
                "shares_outstanding": 100e6,
                "debt_total": 50e6,
                "cash": 200e6,
                "equity": 400e6,
            },
            "history": {
                "revenue_annual": [{"end": "2022", "val": 1.2e9}, {"end": "2023", "val": 1.1e9}, {"end": "2024", "val": 1.0e9}],
            },
            "ratios": {},
        })
        monkeypatch.setenv("WORLDFIN_FUND", tmp)
        monkeypatch.setattr(fv, "_last_close", lambda sym, allow_network=True: 12.0)
        monkeypatch.setattr(fv, "_universe", lambda: [])

        res = fv.fair_value("LOSSCO")
        skipped = res.get("skipped_methods") or {}
        assert "dcf" in skipped
        assert "lynch" in skipped
        assert skipped["dcf"] == "non_positive_or_missing_fcf"
        assert skipped["lynch"] == "non_positive_eps_or_growth"


def test_solidity_golden_altman_and_piotroski(monkeypatch):
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    sol = pytest.importorskip("services.web.solidity")

    with tempfile.TemporaryDirectory() as tmp:
        _write_fund_fixture(tmp, "GOODCO", {
            "ttm": {
                "revenue": 100e9,
                "net_income": 20e9,
                "op_income": 25e9,
                "fcf": 22e9,
                "cogs": 50e9,
            },
            "instant": {
                "assets": 100e9,
                "liabilities": 40e9,
                "equity": 60e9,
                "current_assets": 50e9,
                "current_liab": 20e9,
                "debt_total": 15e9,
                "shares_outstanding": 1e9,
            },
            "ratios": {
                "current_ratio": 2.5,
                "gross_margin_pct": 50.0,
            },
            "history": {},
        })
        monkeypatch.setenv("WORLDFIN_FUND", tmp)
        monkeypatch.setattr(sol, "_last_close", lambda sym: 100.0)

        res = sol.compute_solidity("GOODCO")
        assert res["ok"] is True
        # Expected Altman Z:
        # X1 = (50-20)/100 = 0.30 -> 1.2*0.30 = 0.36
        # X2 = max(60*0.7, 20*3.0)/100 = 0.60 -> 1.4*0.60 = 0.84
        # X3 = 25/100 = 0.25 -> 3.3*0.25 = 0.825
        # X4 = (1e9*100)/40e9 = 2.50 -> 0.6*2.50 = 1.50
        # X5 = 100/100 = 1.00 -> 0.999*1.00 = 0.999
        # Total = 4.524 -> 4.52
        assert res["altman_z"]["score"] == pytest.approx(4.52, abs=0.02)
        assert res["altman_z"]["class"] == "pos"
        # All 9 Piotroski criteria pass for GOODCO
        assert res["piotroski_f"]["score"] == 9
        assert res["beneish_m"]["score"] < -1.78


def test_grounding_field_aware_rejects_unrelated_match():
    from services.web.grounding import verify_grounding

    context = {
        "pe_ratio": 28.5,
        "rsi14": 15.0,
        "altman_z": {"score": 8.94},
        "price": 231.45,
    }
    # Hallucinated P/E of 15.0 MUST be rejected even though 15.0 exists as rsi14
    bad = verify_grounding("The stock trades at a P/E of 15.0.", context)
    assert bad["grounded"] is False
    assert bad["score"] == 0.0
    assert bad["claims_detail"][0]["match_type"] == "field_mismatch"

    # Correct P/E and price and Altman Z MUST pass with field_exact
    good = verify_grounding("Price is $231.45, P/E of 28.5, Altman Z 8.94.", context)
    assert good["grounded"] is True
    assert good["score"] == 1.0
    assert all(c["match_type"] == "field_exact" for c in good["claims_detail"])


def test_bull_bear_360_real_signals_and_oversold_accuracy(monkeypatch):
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    aa = pytest.importorskip("services.web.ai_advisor")

    monkeypatch.setattr(aa, "_gather_asset_intelligence", lambda sym: {
        "price": 150.0, "change_pct": -2.5, "rsi": 18.0, "fair_value_discount": 10.0, "season_win_rate": 65.0, "trend_30d": "DOWN"
    })
    import services.web.news as news_mod

    monkeypatch.setattr(news_mod, "fetch_ticker_news", lambda sym, limit=8: [
        {"title": "Nvidia faces new chip export curbs and China tariff risk", "publisher": "Reuters"},
        {"title": "Nvidia data center demand beats expectations", "publisher": "Bloomberg"},
    ])
    monkeypatch.setattr(aa, "_compute_atr_levels", lambda sym, price: {"atr": 5.0, "swing_low": 140.0, "swing_high": 170.0})

    res = aa.run_bull_bear_debate("NVDA", lang="en")
    assert res["ok"] is True
    assert res["provider"] == "quant_360_v2"
    assert {"macro", "geopolitics", "seasonality", "news"} <= set(res["pillars"].keys())
    assert res["balance"]["bull_weight_pct"] + res["balance"]["bear_weight_pct"] == 100
    assert res["pillars"]["geopolitics"]["status"] in ("Elevated Risk", "High Risk")
    bull_text = " ".join(res["bull"]["key_points"]) + " " + res["bull"]["thesis"]
    assert "dynamic equilibrium" not in bull_text.lower()
    assert res["grounding"]["total_claims"] >= 1
    assert res["synthesizer"]["recommended_stop_loss"] < 150.0
