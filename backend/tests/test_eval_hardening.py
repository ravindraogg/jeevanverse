import asyncio
from io import BytesIO
import socket

import fitz
import httpx
import pytest
from PIL import Image

from app.models.claims import Claim, ProcessingJob
from app.services.evaluation import url_safety
from app.services.evaluation.url_safety import UnsafeUrlError, download_remote_file, validate_remote_url
from app.services.ingestion.validation import InvalidDocumentError, validate_document_bytes


def _pdf_bytes(pages: int = 1, text: str = "FINAL BILL\nPatient: Test Patient\nTOTAL 100.00") -> bytes:
    doc = fitz.open()
    for _ in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _png_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (20, 20), "white").save(buf, format="PNG")
    return buf.getvalue()


def test_validate_document_bytes_rejects_unsafe_and_mismatched_files():
    pdf = _pdf_bytes()
    assert validate_document_bytes(pdf, filename="bill.pdf", declared_content_type="application/pdf")[1] == "application/pdf"
    png = _png_bytes()
    assert validate_document_bytes(png, filename="id.png", declared_content_type="image/png")[1] == "image/png"

    cases = [
        (b"", "empty.pdf", "application/pdf", 1024),
        (pdf, "bill.exe", "application/pdf", 1024),
        (pdf, "bill.png", "application/pdf", 1024),
        (pdf, "bill.pdf", "image/png", 1024),
        (b"PK\x03\x04archive", "bill.pdf", "application/pdf", 1024),
        (pdf, "bill.pdf", "application/pdf", 10),
        (b"%PDF-1.7 corrupt", "bad.pdf", "application/pdf", 1024),
    ]
    for data, name, ctype, max_bytes in cases:
        with pytest.raises(InvalidDocumentError):
            validate_document_bytes(data, filename=name, declared_content_type=ctype, max_bytes=max_bytes)

    too_many = _pdf_bytes(pages=51)
    with pytest.raises(InvalidDocumentError):
        validate_document_bytes(too_many, filename="many.pdf", declared_content_type="application/pdf")

    with pytest.raises(InvalidDocumentError):
        validate_document_bytes(
            b"\x89PNG\r\n\x1a\nnot-a-real-png",
            filename="bad.png",
            declared_content_type="image/png",
        )


def _fake_getaddrinfo(addresses):
    def _impl(host, port, *args, **kwargs):
        if host in addresses:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in addresses[host]]
        if host in {"127.0.0.1", "169.254.169.254", "10.0.0.5", "100.64.0.1", "::1"}:
            return [(socket.AF_INET if ":" not in host else socket.AF_INET6, socket.SOCK_STREAM, 6, "", (host, port))]
        raise socket.gaierror("no such host")

    return _impl


def test_url_validation_blocks_non_public_and_credential_urls(monkeypatch):
    monkeypatch.setattr(
        url_safety.socket,
        "getaddrinfo",
        _fake_getaddrinfo({"public.example": ["93.184.216.34"], "mixed.example": ["93.184.216.34", "10.0.0.5"]}),
    )
    assert validate_remote_url("https://public.example/file.pdf") == "https://public.example/file.pdf"
    bad_urls = [
        "http://127.0.0.1/x.pdf",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal.pdf",
        "http://100.64.0.1/cgnat.pdf",
        "http://[::1]/loopback.pdf",
        "https://mixed.example/file.pdf",
        "https://user:pass@public.example/file.pdf",
        "ftp://public.example/file.pdf",
        "file:///etc/passwd",
        "https://public.example:99999/file.pdf",
    ]
    for bad in bad_urls:
        with pytest.raises(UnsafeUrlError):
            validate_remote_url(bad)


@pytest.mark.asyncio
async def test_download_pins_validated_ip_and_preserves_host(monkeypatch):
    monkeypatch.setattr(
        url_safety.socket,
        "getaddrinfo",
        _fake_getaddrinfo({"public.example": ["93.184.216.34"]}),
    )
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.headers.get("host"), request.url.path))
        return httpx.Response(200, content=_pdf_bytes(), headers={"content-type": "application/pdf"})

    data, ctype = await download_remote_file(
        "https://public.example/bill.pdf?x=1",
        max_bytes=1024 * 1024,
        timeout=5,
        transport=httpx.MockTransport(handler),
    )
    assert data.startswith(b"%PDF")
    assert ctype == "application/pdf"
    assert seen == [("93.184.216.34", "public.example", "/bill.pdf")]


@pytest.mark.asyncio
async def test_download_enforces_size_type_status_and_timeouts(monkeypatch):
    monkeypatch.setattr(
        url_safety.socket,
        "getaddrinfo",
        _fake_getaddrinfo({"public.example": ["93.184.216.34"]}),
    )
    url = "https://public.example/bill.pdf"

    def big_length(request):
        return httpx.Response(200, content=b"%PDF-" + b"x" * 100, headers={"content-type": "application/pdf", "content-length": "1000"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=100, timeout=5, transport=httpx.MockTransport(big_length))

    def streaming_big(request):
        return httpx.Response(200, content=b"%PDF-" + b"x" * 1000, headers={"content-type": "application/pdf"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=100, timeout=5, transport=httpx.MockTransport(streaming_big))

    def bad_type(request):
        return httpx.Response(200, content=b"<html>no</html>", headers={"content-type": "text/html"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=1000, timeout=5, transport=httpx.MockTransport(bad_type))

    def not_found(request):
        return httpx.Response(404, content=b"missing")

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=1000, timeout=5, transport=httpx.MockTransport(not_found))

    def empty(request):
        return httpx.Response(200, content=b"", headers={"content-type": "application/pdf"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=1000, timeout=5, transport=httpx.MockTransport(empty))

    def timeout(request):
        raise httpx.ReadTimeout("timed out", request=request)

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(url, max_bytes=1000, timeout=1, transport=httpx.MockTransport(timeout))


@pytest.mark.asyncio
async def test_download_revalidates_redirects_and_blocks_private_downgrade_and_loops(monkeypatch):
    monkeypatch.setattr(
        url_safety.socket,
        "getaddrinfo",
        _fake_getaddrinfo(
            {
                "public.example": ["93.184.216.34"],
                "other.example": ["93.184.216.35"],
            }
        ),
    )
    seen_hosts = []

    def redirect_private(request):
        seen_hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": "http://127.0.0.1/secret.pdf"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(
            "https://public.example/start.pdf",
            max_bytes=1000,
            timeout=5,
            transport=httpx.MockTransport(redirect_private),
        )

    def redirect_downgrade(request):
        return httpx.Response(302, headers={"location": "http://public.example/file.pdf"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(
            "https://public.example/start.pdf",
            max_bytes=1000,
            timeout=5,
            transport=httpx.MockTransport(redirect_downgrade),
        )

    def redirect_public(request):
        seen_hosts.append((request.url.host, request.headers.get("host")))
        if request.headers.get("host") == "public.example":
            return httpx.Response(302, headers={"location": "https://other.example/final.pdf"})
        return httpx.Response(200, content=_pdf_bytes(), headers={"content-type": "application/pdf"})

    data, _ = await download_remote_file(
        "https://public.example/start.pdf",
        max_bytes=10000,
        timeout=5,
        transport=httpx.MockTransport(redirect_public),
    )
    assert data.startswith(b"%PDF")
    assert ("93.184.216.35", "other.example") in seen_hosts

    def redirect_loop(request):
        return httpx.Response(302, headers={"location": "https://public.example/start.pdf"})

    with pytest.raises(UnsafeUrlError):
        await download_remote_file(
            "https://public.example/start.pdf",
            max_bytes=1000,
            timeout=5,
            max_redirects=1,
            transport=httpx.MockTransport(redirect_loop),
        )


def test_eval_isolation_idempotency_conflict_and_status(client, db_session, monkeypatch):
    import app.api.eval as eval_api

    monkeypatch.setattr(eval_api, "enqueue_claim_processing", lambda claim_id, job_id: None)

    async def fake_download(url, **kwargs):
        return _pdf_bytes(), "application/pdf"

    monkeypatch.setattr(eval_api, "download_remote_file", fake_download)
    client.cookies.clear()

    # A normal seeded claim id/claim number must not collide with eval namespace.
    normal = Claim(
        claim_number="CLM001",
        tenant_id="starr-default",
        policy_number="STH2400074",
        status="ready",
        proposed_decision="approve",
        payable_amount=100,
    )
    if not db_session.query(Claim).filter(Claim.claim_number == "CLM001").first():
        db_session.add(normal)
        db_session.commit()

    payload = {
        "claim_id": "CLM001",
        "policy_number": "STH2400074",
        "files": ["https://public.example/bill.pdf"],
        "network": True,
    }
    first = client.post("/api/eval/claims", json=payload)
    assert first.status_code == 200, first.text
    status_url = first.json()["status_url"]
    duplicate = client.post("/api/eval/claims", json=payload)
    assert duplicate.status_code == 200
    assert duplicate.json()["status_url"] == status_url

    st = client.get(status_url)
    assert st.status_code == 200
    assert st.json()["status"] in {"queued", "processing", "ready", "failed"}
    assert st.json()["status"] == "queued"

    conflict_payload = dict(payload, policy_number="STH2400075")
    conflict = client.post("/api/eval/claims", json=conflict_payload)
    assert conflict.status_code == 409

    eval_claims = (
        db_session.query(Claim)
        .filter(Claim.tenant_id == "eval-isolated", Claim.eval_claim_id == "CLM001")
        .all()
    )
    assert len(eval_claims) == 1
    assert eval_claims[0].claim_number != "CLM001"
    assert eval_claims[0].claim_number.startswith("EVAL-")
    # Normal seeded/created claim is untouched and eval status didn't resolve it.
    normal_after = db_session.query(Claim).filter(Claim.claim_number == "CLM001").first()
    assert normal_after is not None and normal_after.tenant_id == "starr-default"

    jobs = db_session.query(ProcessingJob).filter(ProcessingJob.claim_id == eval_claims[0].id).all()
    assert len(jobs) == 1


def test_eval_optional_token_and_network_false_no_side_effects(client, db_session, monkeypatch):
    import app.api.eval as eval_api

    settings = eval_api.get_settings()
    monkeypatch.setattr(settings, "eval_api_token", "eval-token-only-test")
    client.cookies.clear()
    before = db_session.query(Claim).filter(Claim.tenant_id == "eval-isolated").count()
    resp = client.post(
        "/api/eval/claims",
        json={
            "claim_id": "TOKEN-TEST-1",
            "policy_number": "STH2400074",
            "files": ["https://public.example/bill.pdf"],
            "network": False,
        },
    )
    assert resp.status_code == 401
    no_network = client.post(
        "/api/eval/claims",
        headers={"Authorization": "Bearer eval-token-only-test"},
        json={
            "claim_id": "TOKEN-TEST-2",
            "policy_number": "STH2400074",
            "files": ["https://public.example/bill.pdf"],
            "network": False,
        },
    )
    assert no_network.status_code == 400
    assert db_session.query(Claim).filter(Claim.tenant_id == "eval-isolated").count() == before
