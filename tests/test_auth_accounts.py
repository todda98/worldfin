"""Unit & API tests for PBKDF2 email/password accounts and the /welcome page."""
from __future__ import annotations

import os
import tempfile

import pytest


def test_welcome_page_served():
    import pytest
    from fastapi.testclient import TestClient
    from services.web import app as app_mod

    client = TestClient(app_mod.app)
    r = client.get("/welcome")
    assert r.status_code == 200
    assert "Create Free Account" in r.text
    assert "/auth?tab=register" in r.text
    assert "Continue as Guest" not in r.text

    # Dedicated /auth page
    r_auth = client.get("/auth")
    assert r_auth.status_code == 200
    assert "Create Account" in r_auth.text
    assert "Sign In" in r_auth.text

    if not getattr(app_mod, "_HAS_PRO_AUTH", False):
        pytest.skip("Pro auth module not installed in Open-Source Core")

    # Root and ?guest=1 both redirect unauthenticated visitors to /welcome
    r_root = client.get("/", follow_redirects=False)
    assert r_root.status_code == 302
    assert r_root.headers.get("location") == "/welcome"

    r_guest = client.get("/?guest=1", follow_redirects=False)
    assert r_guest.status_code == 302
    assert r_guest.headers.get("location") == "/welcome"


def test_user_register_login_and_status(monkeypatch):
    from fastapi.testclient import TestClient
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    aw = pytest.importorskip("services.web.auth_waitlist")
    from services.web.app import app

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db_path = os.path.join(tmp, "test_access.db")
        monkeypatch.setattr(aw, "_DB_PATH", db_path)
        notified = []
        monkeypatch.setattr(aw, "dispatch_new_user_notification", lambda *args: notified.append(args))
        aw._FAILED_REDEEMS.clear()
        aw.init_auth_db()

        client = TestClient(app)

        # Short password rejected
        r_bad = client.post("/api/auth/register", json={"email": "new@example.com", "password": "123", "display_name": "New"})
        assert r_bad.status_code == 400

        # Valid registration succeeds and issues wf_session cookie
        r_reg = client.post("/api/auth/register", json={"email": "new@example.com", "password": "StrongPassword123!", "display_name": "Alex"})
        assert r_reg.status_code == 200
        assert r_reg.json()["ok"] is True
        assert r_reg.json()["is_admin"] is False
        assert "wf_session" in r_reg.cookies
        assert len(notified) == 1
        assert notified[0][0] == "new@example.com"

        # Duplicate email rejected
        r_dup = client.post("/api/auth/register", json={"email": "new@example.com", "password": "StrongPassword123!"})
        assert r_dup.status_code == 409

        # Status confirms authenticated member
        r_st = client.get("/api/auth/status")
        assert r_st.status_code == 200
        assert r_st.json()["authenticated"] is True
        assert r_st.json()["is_admin"] is False

        # Wrong password rejected
        r_wrong = client.post("/api/auth/login", json={"email": "new@example.com", "password": "WrongPassword!"})
        assert r_wrong.status_code == 401

        # Correct password succeeds
        r_ok = client.post("/api/auth/login", json={"email": "new@example.com", "password": "StrongPassword123!"})
        assert r_ok.status_code == 200
        assert r_ok.json()["ok"] is True
        aw._FAILED_REDEEMS.clear()
