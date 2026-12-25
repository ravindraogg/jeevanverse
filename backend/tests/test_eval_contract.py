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


def test_eval_endpoint_contract_network_false_downloads_files(client, monkeypatch):
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Patient Name: Anita Sharma\nAdmission Date: 2027-01-10\nDischarge Date: 2027-01-10\nDiagnosis: Cataract\nTotal Billed: 30000\n")
    pdf_bytes = doc.tobytes()

    async def fake_download(url: str, **kwargs):
        return pdf_bytes, "application/pdf"

    monkeypatch.setattr("app.api.eval.download_remote_file", fake_download)
    monkeypatch.setattr("app.api.eval.enqueue_claim_processing", lambda claim_id, job_id: None)

    resp = client.post(
        "/api/eval/claims",
        json={
            "claim_id": "EVAL-TEST-NONNET-001",
            "policy_number": "STH2400074",
            "files": ["https://example.com/bill.pdf"],
            "network": False,
        },
    )
    assert resp.status_code == 200
    assert "status_url" in resp.json()
    st = client.get("/api/eval/claims/EVAL-TEST-NONNET-001/status")
    assert st.status_code == 200
    assert st.json()["status"] == "queued"
    assert TestClient(app).get("/health/live").status_code == 200
