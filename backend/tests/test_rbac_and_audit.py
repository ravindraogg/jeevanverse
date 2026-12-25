def test_rbac_blocks_auditor_from_deciding_and_allows_audit_log(client, login_headers):
    auditor_headers = login_headers("auditor")
    me = client.get("/api/auth/me", headers=auditor_headers)
    assert me.status_code == 200
    assert me.json()["role"] == "auditor"
    assert "audit:read" in me.json()["permissions"]

    audit_res = client.get("/api/audit", headers=auditor_headers)
    assert audit_res.status_code == 200

    officer_headers = login_headers("officer")
    officer_audit = client.get("/api/audit", headers=officer_headers)
    assert officer_audit.status_code == 403

    # Auditor cannot submit officer decision.
    dec = client.post(
        "/api/claims/nonexistent/decision",
        headers=auditor_headers,
        json={"decision": "approve", "reason": "Unauthorized test"},
    )
    assert dec.status_code == 403

    # Integration admin can list SOAP deliveries; officer cannot.
    admin_deliv = client.get("/api/integrations/soap/deliveries", headers=login_headers("integration_admin"))
    assert admin_deliv.status_code == 200
    officer_deliv = client.get("/api/integrations/soap/deliveries", headers=officer_headers)
    assert officer_deliv.status_code == 403


def test_demo_role_header_no_longer_authenticates(client):
    client.cookies.clear()
    for path in ["/api/auth/me", "/api/claims", "/api/policies", "/api/audit"]:
        resp = client.get(
            path,
            headers={
                "X-Demo-Role": "auditor",
                "X-Demo-User": "spoofed",
                "X-Demo-Tenant": "other-tenant",
            },
        )
        assert resp.status_code == 401, path
