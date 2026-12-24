from fastapi.testclient import TestClient

from app.main import app
from app.services.evaluation.url_safety import UnsafeUrlError, validate_remote_url


def test_ssrf_blocks_loopback_and_metadata():
    for bad in [
        "http://127.0.0.1/secret.pdf",
        "http://169.254.169.254/latest/meta-data/",
        "file:///etc/passwd",
    ]:
        try:
            validate_remote_url(bad)
            assert False, f"Expected UnsafeUrlError for {bad}"
        except UnsafeUrlError:
            pass


def test_eval_endpoint_contract_no_network():
    with TestClient(app) as client:
        resp = client.post(
            "/api/eval/claims",
            json={
                "claim_id": "EVAL-TEST-001",
                "policy_number": "STH2400074",
                "files": ["https://example.com/bill.pdf"],
                "network": False,
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "status_url" in data

        st = client.get("/api/eval/claims/EVAL-TEST-001/status")
        assert st.status_code == 200
        st_data = st.json()
        assert st_data["status"] in ("queued", "processing", "ready", "failed")
