"""Offline smoke tests for core WorldFin modules and the FastAPI gateway."""
from __future__ import annotations

import os
import tempfile

import pytest


def test_sanitize_sym():
    from services._util import guess_category, sanitize_sym

    assert sanitize_sym("AAPL") == "AAPL"
    assert sanitize_sym("BRK-B") == "BRK-B"
    assert ".." not in sanitize_sym("../../../etc/passwd")
    assert "/" not in sanitize_sym("../../../etc/passwd")
    assert sanitize_sym("") == ""
    assert len(sanitize_sym("A" * 50)) == 24
    assert guess_category("CL=F") == "commodity"
    assert guess_category("BTC-USD") == "crypto"
    assert guess_category("EURUSD=X") == "fx"
    assert guess_category("CPIAUCSL") == "macro"
    assert guess_category("NVDA") == "equity"


def test_quantlib_imports():
    from services.analytics.quantlib import econometrics, rates, risk, volatility

    assert all(m is not None for m in (econometrics, rates, risk, volatility))


def test_i18n_translate_helpers(monkeypatch):
    from services.web import i18n_translate

    assert i18n_translate._URL.startswith("https://")
    assert not i18n_translate._eligible("12345")
    assert not i18n_translate._eligible("!")
    assert i18n_translate._eligible("Revenue growth accelerated")
    # Unknown language returns input unchanged without hitting the network
    assert i18n_translate.translate_texts(["Hello world"], "xx") == ["Hello world"]
    # SHA-256 cache key is 64 hex chars
    assert len(i18n_translate._key("hello", "en")) == 64


def test_web_app_health_and_security_headers(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("WORLDFIN_LAKE", tmp)
        from fastapi.testclient import TestClient
        from services.web.app import app

        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
        assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_i18n_endpoint_rate_limit(monkeypatch):
    from fastapi.testclient import TestClient
    from services.web import app as web_app

    web_app._I18N_RATE_BUCKETS.clear()
    monkeypatch.setattr(web_app, "_I18N_RATE_MAX", 2)
    client = TestClient(web_app.app)

    # Use unknown language so no external network call is made
    r1 = client.post("/i18n/translate", json={"texts": ["Hello"], "lang": "xx"})
    r2 = client.post("/i18n/translate", json={"texts": ["Hello"], "lang": "xx"})
    r3 = client.post("/i18n/translate", json={"texts": ["Hello"], "lang": "xx"})
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r3.status_code == 429
    web_app._I18N_RATE_BUCKETS.clear()


def test_ttl_cache_and_hsts_header():
    from fastapi.testclient import TestClient
    from services.web import app as web_app

    calls = {"n": 0}

    def _fn():
        calls["n"] += 1
        return {"ok": True, "val": 42}

    web_app._RESP_CACHE.clear()
    assert web_app._ttl_cached("test:key", 60.0, _fn) == {"ok": True, "val": 42}
    assert web_app._ttl_cached("test:key", 60.0, _fn) == {"ok": True, "val": 42}
    assert calls["n"] == 1
    web_app._RESP_CACHE.clear()

    client = TestClient(web_app.app)
    r_https = client.get("/health", headers={"X-Forwarded-Proto": "https"})
    assert r_https.status_code == 200
    assert "max-age=" in r_https.headers.get("Strict-Transport-Security", "")
    r_http = client.get("/health")
    assert "Strict-Transport-Security" not in r_http.headers


def test_frontend_ux_polish_present():
    with open("frontend/WorldFin.html", "r", encoding="utf-8") as f:
        html = f.read()
    assert 'src="https://s3.tradingview.com/tv.js" defer' in html
    assert "document.write(" not in html
    assert 'role="tablist"' in html
    assert "wfToast" in html
    assert "wf-cmdk-backdrop" in html
    assert "/static/premium_theme.css" in html


def test_obos_wilder_and_seasonality_meta():
    import pytest
    from services.web.obos import obos
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()

    d = obos("AAPL")
    if d.get("available"):
        assert d.get("method") == "wilder_14"
        assert isinstance(d.get("summary"), dict)
        assert "heat_score" in d["summary"]
        assert "insight" in d["summary"]
    else:
        assert d.get("reason") in {"insufficient_history", "no_data", "missing"}

    seasonality = pytest.importorskip("services.web.seasonality")
    sample = [
        {"ymd": "2024-01", "close": 100.0},
        {"ymd": "2024-02", "close": 105.0},
        {"ymd": "2024-03", "close": 102.0},
    ]
    s = seasonality.compute_seasonality(sample, years=10)
    assert s["ok"] is True
    assert "meta" in s
    assert s["meta"]["last_sync_ymd"] == "2024-03"


def test_kpi_fill_i18n_safe():
    with open("frontend/WorldFin.html", "r", encoding="utf-8") as f:
        html = f.read()
    assert 'data-wf-label="Miglior mese"' in html
    assert 'data-wf-label="Peggior mese"' in html
    assert 'data-wf-label="Win rate"' in html
    assert 'data-wf-label="Mese corrente"' in html
    assert "labs[i].getAttribute('data-wf-label')" in html


def test_fire_sim_no_duplicate_pac_date_and_decumulation_fields():
    import pandas as pd
    from services.web.fire_sim import _simulate_historical_pac, _simulate_monte_carlo

    idx = [f"2024-{m:02d}" for m in range(1, 13)]
    df = pd.DataFrame({"TEST": [0.01] * 12}, index=idx)
    res = _simulate_historical_pac(
        aligned_df=df,
        norm_allocs=[{"symbol": "TEST", "weight_norm": 1.0}],
        initial_capital=10000.0,
        monthly_contribution=500.0,
        broker_fee_monthly=0.0,
        annual_bollo_pct=0.2,
        inflation_pct=2.0,
    )
    assert res["available"] is True
    dates = [pt["date"] for pt in res["series"]]
    assert len(dates) == len(set(dates))

    mc = _simulate_monte_carlo(
        initial_capital=10000.0,
        monthly_contribution=500.0,
        contribution_growth_pct=0.0,
        horizon_years=10,
        gross_return_pct=7.0,
        vol_ann_pct=15.0,
        ter_pct=0.2,
        annual_bollo_pct=0.2,
        broker_fee_monthly=0.0,
        inflation_pct=2.0,
        monthly_expenses_today=2000.0,
        swr_pct=4.0,
        n_sims=200,
    )
    assert "implied_swr_pct" in mc["decumulation"]
    assert "fire_reached_at_p50" in mc["decumulation"]
