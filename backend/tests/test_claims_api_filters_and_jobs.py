from datetime import UTC, datetime, timedelta
import uuid

from app.core.security import Actor, Role, create_session_token
from app.models.claims import Claim, ProcessingJob


def _make_claim(db, **overrides):
    now = overrides.pop("created_at", datetime.now(UTC))
    claim = Claim(
        id=uuid.uuid4().hex,
        claim_number=overrides.pop("claim_number", f"CLM-{uuid.uuid4().hex[:10]}"),
        tenant_id=overrides.pop("tenant_id", "starr-default"),
        policy_number=overrides.pop("policy_number", "STH2400074"),
        plan_code=overrides.pop("plan_code", "SMART"),
        claim_type=overrides.pop("claim_type", "inpatient"),
        status=overrides.pop("status", "ready"),
        proposed_decision=overrides.pop("proposed_decision", "approve"),
        final_decision=overrides.pop("final_decision", None),
        payable_amount=overrides.pop("payable_amount", None),
        total_billed=overrides.pop("total_billed", None),
        patient_name=overrides.pop("patient_name", "Test Patient"),
        risk_level=overrides.pop("risk_level", "low"),
        soap_status=overrides.pop("soap_status", "not_pushed"),
        created_at=now,
        updated_at=now,
        **overrides,
    )
    db.add(claim)
    db.commit()
    return claim


def test_claims_summary_filters_pagination_and_jobs_endpoint(
    client, login_headers, db_session
):
    headers = login_headers("officer")
    marker = uuid.uuid4().hex[:8]
    old = _make_claim(
        db_session,
        claim_number=f"OLD-{marker}",
        risk_level="high",
        claim_type="daycare",
        soap_status="failed",
        patient_name=f"Searchable {marker}",
        created_at=datetime.now(UTC) - timedelta(days=10),
    )
    recent = _make_claim(
        db_session,
        claim_number=f"NEW-{marker}",
        risk_level="low",
        claim_type="inpatient",
        soap_status="RECORDED",
        status="needs_review",
        created_at=datetime.now(UTC),
    )
    _make_claim(
        db_session,
        claim_number=f"OTHER-{marker}",
        tenant_id="another-tenant",
        risk_level="high",
        patient_name=f"Other {marker}",
    )
    job = ProcessingJob(
        claim_id=recent.id,
        idempotency_key=f"test-{uuid.uuid4().hex}",
        status="ready",
        current_stage="completed",
        stage_timings_json={"ocr_and_classification": 0.2, "adjudication": 0.1},
        queued_at=datetime.now(UTC),
        started_at=datetime.now(UTC),
        finished_at=datetime.now(UTC),
        max_retries=3,
        replay_count=0,
    )
    db_session.add(job)
    db_session.commit()

    summary = client.get("/api/claims/summary", headers=headers)
    assert summary.status_code == 200, summary.text
    body = summary.json()
    assert body["total_claims"] >= 2
    assert body["high_risk_count"] >= 1
    assert body["by_risk"].get("high", 0) >= 1
    assert "another-tenant" not in str(body)

    filtered = client.get(
        "/api/claims",
        headers=headers,
        params={
            "search": marker,
            "risk_level": "high",
            "claim_type": "daycare",
            "soap_status": "failed",
            "date_from": (datetime.now(UTC) - timedelta(days=20)).date().isoformat(),
            "date_to": (datetime.now(UTC) + timedelta(days=1)).date().isoformat(),
        },
    )
    assert filtered.status_code == 200, filtered.text
    items = filtered.json()["items"]
    assert [c["id"] for c in items] == [old.id]

    recent_only = client.get(
        "/api/claims",
        headers=headers,
        params={"search": marker, "date_from": (datetime.now(UTC) - timedelta(days=2)).date().isoformat()},
    )
    assert recent_only.status_code == 200
    assert [c["id"] for c in recent_only.json()["items"]] == [recent.id]

    bad_date = client.get("/api/claims?date_from=not-a-date", headers=headers)
    assert bad_date.status_code == 400

    paged = client.get(
        "/api/claims",
        headers=headers,
        params={"search": marker, "page": 1, "page_size": 1},
    )
    assert paged.status_code == 200
    assert len(paged.json()["items"]) == 1
    assert paged.json()["total"] == 2

    jobs = client.get(f"/api/claims/{recent.id}/jobs", headers=headers)
    assert jobs.status_code == 200, jobs.text
    job_rows = jobs.json()
    assert job_rows[0]["id"] == job.id
    assert job_rows[0]["status"] == "ready"
    assert job_rows[0]["stage_timings"]["adjudication"] == 0.1

    # A token for another tenant cannot read this claim's jobs.
    other_token, _ = create_session_token(
        Actor(
            user_id="other-user",
            username="other.manager",
            role=Role.OPS_MANAGER,
            tenant_id="another-tenant",
        )
    )
    other = client.get(
        f"/api/claims/{recent.id}/jobs",
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert other.status_code == 404


def test_integration_admin_blocked_from_claims_summary(client, login_headers):
    headers = login_headers("integration_admin")
    assert client.get("/api/claims/summary", headers=headers).status_code == 403
