from fastapi.testclient import TestClient

from app.main import app


def test_rbac_blocks_auditor_from_deciding_and_allows_audit_log():
    with TestClient(app) as client:
        me = client.get("/api/auth/me", headers={"X-Demo-Role": "auditor"})
        assert me.status_code == 200
        assert me.json()["role"] == "auditor"
        assert "audit:read" in me.json()["permissions"]

        audit_res = client.get("/api/audit", headers={"X-Demo-Role": "auditor"})
        assert audit_res.status_code == 200

        # Officer cannot read global audit log
        officer_audit = client.get("/api/audit", headers={"X-Demo-Role": "officer"})
        assert officer_audit.status_code == 403

        # Auditor cannot submit officer decision
        dec = client.post(
            "/api/claims/nonexistent/decision",
            headers={"X-Demo-Role": "auditor"},
            json={"decision": "approve", "reason": "Unauthorized test"},
        )
        assert dec.status_code == 403

        # Integration admin can list SOAP deliveries; officer cannot
        admin_deliv = client.get("/api/integrations/soap/deliveries", headers={"X-Demo-Role": "integration_admin"})
        assert admin_deliv.status_code == 200
        officer_deliv = client.get("/api/integrations/soap/deliveries", headers={"X-Demo-Role": "officer"})
        assert officer_deliv.status_code == 403
