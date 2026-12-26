"""Tests for server-side desktop license verification (/api/license/verify)."""
from __future__ import annotations

import os
import tempfile


def test_license_verify_flow(monkeypatch):
    import pytest
    from fastapi.testclient import TestClient
    from services.web import pro_bridge
    pro_bridge.install_pro_aliases()
    aw = pytest.importorskip("services.web.auth_waitlist")
    from services.web.app import app

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db_path = os.path.join(tmp, "lic_access.db")
        monkeypatch.setattr(aw, "_DB_PATH", db_path)
        aw._FAILED_REDEEMS.clear()
        aw.init_auth_db()
        aw._migrate_auth_db()

        with aw._get_db() as conn:
            conn.execute(
                "INSERT INTO access_keys (key_code, label, is_admin, max_uses, used_count, is_active, expires_at, max_devices) "
                "VALUES ('WF-PRO-TEST1', 'Test Pro', 0, -1, 0, 1, 0, 1)"
            )
            conn.execute(
                "INSERT INTO access_keys (key_code, label, is_admin, max_uses, used_count, is_active, expires_at, max_devices) "
                "VALUES ('WF-PRO-OFF', 'Revoked Key', 0, -1, 0, 0, 0, 2)"
            )
            conn.commit()

        client = TestClient(app)

        # Invalid key
        r_bad = client.post("/api/license/verify", json={"key": "WF-NOPE", "machine_id": "m1"})
        assert r_bad.status_code == 401

        # Revoked key
        r_off = client.post("/api/license/verify", json={"key": "WF-PRO-OFF", "machine_id": "m1"})
        assert r_off.status_code == 403

        # First device succeeds and returns signed lease
        r_ok = client.post("/api/license/verify", json={"key": "WF-PRO-TEST1", "machine_id": "device_a"})
        assert r_ok.status_code == 200
        d = r_ok.json()
        assert d["valid"] is True
        assert d["tier"] == "pro"
        assert d["used_devices"] == 1
        assert "." in d["lease_token"]

        # Same device re-verify succeeds without consuming a second slot
        r_same = client.post("/api/license/verify", json={"key": "WF-PRO-TEST1", "machine_id": "device_a"})
        assert r_same.status_code == 200
        assert r_same.json()["used_devices"] == 1

        # Second device blocked because max_devices=1
        r_lim = client.post("/api/license/verify", json={"key": "WF-PRO-TEST1", "machine_id": "device_b"})
        assert r_lim.status_code == 403
        aw._FAILED_REDEEMS.clear()
