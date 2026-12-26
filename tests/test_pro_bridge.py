"""Tests for WorldFin Open-Core bridge (`services/web/pro_bridge.py`)."""
from __future__ import annotations


def test_pro_bridge_disable_env(monkeypatch):
    from services.web import pro_bridge

    monkeypatch.setenv("WORLDFIN_DISABLE_PRO", "1")
    assert pro_bridge.is_pro_disabled() is True
    assert pro_bridge.is_pro_available() is False
    caps = pro_bridge.get_pro_capabilities()
    assert caps["ok"] is True
    assert caps["pro_available"] is False
    assert caps["pro_disabled"] is True
    assert all(v is False for v in caps["modules"].values())
    assert pro_bridge.load_pro_module("auth_waitlist") is None


def test_capabilities_endpoint_matches_bridge(monkeypatch):
    from fastapi.testclient import TestClient
    from services.web import pro_bridge
    from services.web.app import app

    client = TestClient(app)

    # Full mode (follows local environment)
    r = client.get("/api/capabilities")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert isinstance(body["pro_available"], bool)
    assert isinstance(body["modules"], dict)
    assert set(pro_bridge.PRO_MODULES).issubset(set(body["modules"].keys()))

    # Forced Core-only mode
    monkeypatch.setenv("WORLDFIN_DISABLE_PRO", "1")
    r_core = client.get("/api/capabilities")
    assert r_core.status_code == 200
    cbody = r_core.json()
    assert cbody["pro_available"] is False
    assert cbody["pro_disabled"] is True
