from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import fitz
import pytest
from sqlalchemy.exc import InvalidRequestError

from app.core.config import Settings, get_settings
from app.core.logging import redact_sensitive
from app.core.security import Actor, Role, create_session_token, hash_password, verify_password
from app.models.claims import AuditEvent, Claim, OfficerAction
from app.services.audit import record_audit_event, verify_audit_chain
from app.services.storage import (
    StorageService,
    UnsafeStorageKeyError,
    build_storage_key,
)


def _pdf_bytes(text: str = "FINAL BILL\nPatient: Test Patient\nTOTAL 100.00") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_config_has_no_hardcoded_secret_defaults(monkeypatch):
    for key in [
        "SECRET_KEY",
        "SOAP_USERNAME",
        "SOAP_PASSWORD",
        "BOOTSTRAP_USER_PASSWORD",
        "USE_LOCAL_QUEUE",
    ]:
        monkeypatch.delenv(key, raising=False)
    defaults = Settings(_env_file=None)
    assert defaults.secret_key == ""
    assert defaults.soap_username == ""
    assert defaults.soap_password == ""
    assert defaults.bootstrap_user_password == ""
    assert defaults.use_local_queue is False


def test_production_rejects_local_queue():
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="production", use_local_queue=True)


def test_password_hash_and_session_signing_roundtrip(client):
    encoded = hash_password("StrongTestPass-123")
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password("StrongTestPass-123", encoded)
    assert not verify_password("wrong", encoded)
    assert not verify_password("StrongTestPass-123", "corrupt")

    actor = Actor(user_id="u1", username="u", role=Role.OFFICER, tenant_id="tenant-a")
    token, ttl = create_session_token(actor)
    assert ttl >= 300
    client.cookies.clear()
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}tampered"}).status_code == 401


def test_real_login_and_role_protection(client, login_headers):
    client.cookies.clear()
    bad = client.post("/api/auth/login", json={"username": "claims.officer", "password": "wrong-password"})
    assert bad.status_code == 401
    resp = client.post(
        "/api/auth/login",
        json={"username": "claims.officer", "password": "TestPassphrase-123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["role"] == "officer"
    assert body["tenant_id"] == "starr-default"
    assert body["access_token"]
    assert "claims:read" in body["permissions"]

    officer = login_headers("officer")
    auditor = login_headers("auditor")
    admin = login_headers("integration_admin")
    assert client.get("/api/auth/me", headers=officer).status_code == 200
    assert client.get("/api/audit", headers=officer).status_code == 403
    assert client.get("/api/policies", headers=admin).status_code == 403
    assert client.post(
        "/api/claims/nonexistent/decision",
        headers=auditor,
        json={"decision": "approve", "reason": "not allowed"},
    ).status_code == 403
    assert client.get("/api/integrations/soap/deliveries", headers=auditor).status_code == 200


def test_server_derived_tenant_prevents_cross_tenant_claim_access(client, db_session):
    claim = Claim(
        claim_number="TENANT-ISOLATION-1",
        tenant_id="starr-default",
        policy_number="POL-TENANT",
        status="ready",
        proposed_decision="approve",
        payable_amount=Decimal("100.00"),
    )
    db_session.add(claim)
    db_session.commit()
    other_actor = Actor(user_id="other", username="other", role=Role.OFFICER, tenant_id="other-tenant")
    token, _ = create_session_token(other_actor)
    resp = client.get(
        f"/api/claims/{claim.id}",
        headers={"Authorization": f"Bearer {token}", "X-Demo-Tenant": "starr-default"},
    )
    assert resp.status_code == 404


def test_override_requires_senior_and_preserves_history(client, db_session, login_headers):
    claim = Claim(
        claim_number="OVERRIDE-TEST-1",
        tenant_id="starr-default",
        policy_number="POL-OVERRIDE",
        status="ready",
        proposed_decision="approve",
        payable_amount=Decimal("1000.00"),
        risk_level="low",
        soap_status="pending",
    )
    db_session.add(claim)
    db_session.commit()
    officer = login_headers("officer")
    senior = login_headers("senior_reviewer")

    accepted = client.post(
        f"/api/claims/{claim.id}/decision",
        headers=officer,
        json={"decision": "approve", "payable_amount": "1000.00", "reason": "Accept proposal"},
    )
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "decided"

    # Re-open scenario via another claim for override checks.
    claim2 = Claim(
        claim_number="OVERRIDE-TEST-2",
        tenant_id="starr-default",
        policy_number="POL-OVERRIDE",
        status="ready",
        proposed_decision="approve",
        payable_amount=Decimal("1000.00"),
        risk_level="low",
        soap_status="pending",
    )
    db_session.add(claim2)
    db_session.commit()
    denied = client.post(
        f"/api/claims/{claim2.id}/decision",
        headers=officer,
        json={"decision": "partial", "payable_amount": "500.00", "reason": "Officer tries override"},
    )
    assert denied.status_code == 403
    allowed = client.post(
        f"/api/claims/{claim2.id}/decision",
        headers=senior,
        json={"decision": "partial", "payable_amount": "500.00", "reason": "Senior override reason"},
    )
    assert allowed.status_code == 200
    actions = db_session.query(OfficerAction).filter(OfficerAction.claim_id == claim2.id).all()
    assert len(actions) == 1
    assert actions[0].is_override is True
    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.claim_id == claim2.id, AuditEvent.event_type == "officer_decision_override")
        .all()
    )
    assert len(events) == 1
    payload = events[0].payload_json
    assert payload["new_decision"] == "partial"
    assert payload["prior_decision"] == "approve"
    assert payload["reason"] == "Senior override reason"


def test_storage_generated_keys_and_traversal_blocked(tmp_path):
    key = build_storage_key("claims/abc/raw", "../../evil name.PDF")
    assert "/evil" not in key and ".." not in key
    assert key.startswith("claims/abc/raw/") and key.endswith(".pdf")

    with pytest.raises(UnsafeStorageKeyError):
        build_storage_key("../escape", "x.pdf")

    storage = StorageService()
    for bad in [
        "../outside.txt",
        "..\\outside.txt",
        "/absolute/path.txt",
        "C://windows/path.txt",
        "claims/../../outside.txt",
        "claims/\x00bad.txt",
        "\\\\server\\share\\file.txt",
    ]:
        with pytest.raises(UnsafeStorageKeyError):
            storage.put_bytes(bad, b"secret")
        with pytest.raises(UnsafeStorageKeyError):
            storage.get_bytes(bad)

    good = build_storage_key("tests/safe", "file.pdf")
    storage.put_bytes(good, b"proof")
    assert storage.get_bytes(good) == b"proof"
    storage.delete(good)
    assert not (Path(storage._local_root) / good).exists()


def test_upload_with_traversal_filename_is_stored_safely(client, login_headers, db_session, monkeypatch):
    import app.api.claims as claims_api

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", lambda claim_id, job_id: None)
    officer = login_headers("officer")
    pdf = _pdf_bytes()
    resp = client.post(
        "/api/claims",
        headers=officer,
        data={"policy_number": "POL-SAFE-1", "claim_type": "inpatient"},
        files=[("files", ("../../outside/evil..pdf", BytesIO(pdf), "application/pdf"))],
    )
    assert resp.status_code == 201, resp.text
    claim_id = resp.json()["id"]
    from app.models.claims import Document

    docs = db_session.query(Document).filter(Document.claim_id == claim_id).all()
    assert len(docs) == 1
    assert docs[0].filename == "evil..pdf"
    assert ".." not in docs[0].storage_key and "evil" not in docs[0].storage_key
    assert docs[0].storage_key.startswith(f"claims/{claim_id}/raw/")
    assert Path(StorageService()._local_root, *docs[0].storage_key.split("/")).exists()


def test_upload_rejects_invalid_signature_and_archive(client, login_headers, db_session, monkeypatch):
    import app.api.claims as claims_api

    monkeypatch.setattr(claims_api, "enqueue_claim_processing", lambda claim_id, job_id: None)
    officer = login_headers("officer")
    before = db_session.query(Claim).count()
    for filename, content, ctype in [
        ("fake.pdf", b"not a pdf", "application/pdf"),
        ("archive.zip", b"PK\x03\x04payload", "application/zip"),
        ("wrong.png", _pdf_bytes(), "image/png"),
    ]:
        resp = client.post(
            "/api/claims",
            headers=officer,
            data={"policy_number": "POL-BAD-1", "claim_type": "inpatient"},
            files=[("files", (filename, BytesIO(content), ctype))],
        )
        assert resp.status_code == 400, filename
    assert db_session.query(Claim).count() == before


def test_audit_log_is_hash_chained_redacted_and_append_only(db_session):
    tenant = "audit-chain-test"
    e1 = record_audit_event(
        db_session,
        event_type="test_event",
        actor_id="actor-1",
        actor_role="officer",
        tenant_id=tenant,
        payload={"password": "should-redact", "note": "ok"},
    )
    e2 = record_audit_event(
        db_session,
        event_type="test_event_2",
        actor_id="actor-1",
        actor_role="officer",
        tenant_id=tenant,
        payload={"note": "second"},
    )
    db_session.commit()
    assert e1.payload_json["password"] == "[REDACTED]"
    assert e2.prev_hash == e1.event_hash
    valid, err = verify_audit_chain(db_session, tenant)
    assert valid, err
    assert redact_sensitive('{"patient_name": "Secret Name", "token": "abc"}') == (
        '{"patient_name": "[REDACTED]", "token": "[REDACTED]"}'
    )
    e1.payload_json = {"tampered": True}
    with pytest.raises((RuntimeError, InvalidRequestError)):
        db_session.commit()
    db_session.rollback()
