"""Full unit verification for Starr Health Core v1 SOAP adapter (items 1-9)."""

from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.core_adapter.soap_client import StarrSoapClient

ENDPOINT = "https://soap.example.test/core"
NS = "http://starrhealth.example/core/v1"


def _login_xml(token: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:core="{NS}">'
        f"<soapenv:Body><core:LoginResponse><core:SessionToken>{token}</core:SessionToken>"
        "<core:ExpiresInSeconds>300</core:ExpiresInSeconds></core:LoginResponse></soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _fault_xml(code: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
        f"<soapenv:Body><soapenv:Fault><faultcode>soap:Server</faultcode><faultstring>{code}</faultstring></soapenv:Fault></soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _submit_xml(ref: str, status: str = "RECORDED") -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:core="{NS}">'
        f"<soapenv:Body><core:SubmitClaimDecisionResponse><core:ReferenceNumber>{ref}</core:ReferenceNumber>"
        f"<core:Status>{status}</core:Status></core:SubmitClaimDecisionResponse></soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _status_xml(ref: str, status: str, payable: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:core="{NS}">'
        f"<soapenv:Body><core:GetClaimStatusResponse><core:Status>{status}</core:Status>"
        f"<core:ReferenceNumber>{ref}</core:ReferenceNumber><core:PayableAmount>{payable}</core:PayableAmount>"
        "</core:GetClaimStatusResponse></soapenv:Body></soapenv:Envelope>"
    )


@pytest.mark.asyncio
async def test_envelope_headers_and_auth():
    client = StarrSoapClient(endpoint_url=ENDPOINT, namespace=NS, username="test-soap-user", password="test-soap-pass")
    captured = []

    async def fake_post(self, url, content=None, headers=None, **kwargs):
        captured.append((url, content, headers))
        if "Login" in (headers or {}).get("SOAPAction", ""):
            return httpx.Response(200, text=_login_xml("tok-1"))
        return httpx.Response(200, text=_status_xml("REF-001", "APPROVED", "51300"))

    with patch.object(httpx.AsyncClient, "post", fake_post):
        res = await client.get_claim_status("CLM001")

    assert res.reference_number == "REF-001"
    assert len(captured) == 2
    login_url, login_body, login_hdrs = captured[0]
    assert login_url == ENDPOINT
    assert login_hdrs["Content-Type"] == "text/xml; charset=utf-8"
    assert login_hdrs["SOAPAction"] == f'"{NS}/Login"'
    assert "<soapenv:Envelope" in login_body and "<v1:Username>test-soap-user</v1:Username>" in login_body
    _, status_body, status_hdrs = captured[1]
    assert status_hdrs["SOAPAction"] == f'"{NS}/GetClaimStatus"'
    assert "<v1:SessionToken>tok-1</v1:SessionToken>" in status_body


@pytest.mark.asyncio
async def test_session_expiry_auto_renewal():
    client = StarrSoapClient(endpoint_url=ENDPOINT, namespace=NS, username="test-soap-user", password="test-soap-pass")
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=_login_xml("tok-expired")),
            httpx.Response(200, text=_fault_xml("SESSION_EXPIRED")),
            httpx.Response(200, text=_login_xml("tok-fresh")),
            httpx.Response(200, text=_status_xml("REF-RENEW", "APPROVE", "51300")),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        res = await client.get_claim_status("CLM001")

    assert res.reference_number == "REF-RENEW"
    assert mock_post.call_count == 4


@pytest.mark.asyncio
async def test_timeout_retry_and_reconciliation():
    client = StarrSoapClient(endpoint_url=ENDPOINT, namespace=NS, username="test-soap-user", password="test-soap-pass")
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=_login_xml("tok-1")),
            httpx.ReadTimeout("timeout"),
            httpx.ReadTimeout("timeout"),
            httpx.ReadTimeout("timeout"),
            httpx.Response(200, text=_status_xml("REF-RECON-99", "RECORDED", "51300")),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        res = await client.submit_claim_decision(
            claim_id="CLM001",
            decision="approve",
            payable_amount=Decimal("51300"),
            remarks="Verified",
            request_id="req-idem-1",
        )
    assert res.reference_number == "REF-RECON-99"
    assert res.status == "RECORDED"


@pytest.mark.asyncio
async def test_idempotent_duplicate_submission_same_request_id():
    client = StarrSoapClient(endpoint_url=ENDPOINT, namespace=NS, username="test-soap-user", password="test-soap-pass")
    seen_req_ids: dict[str, str] = {}

    async def fake_post(self, url, content=None, headers=None, **kwargs):
        action = (headers or {}).get("SOAPAction", "")
        if "Login" in action:
            return httpx.Response(200, text=_login_xml("tok-1"))
        if "SubmitClaimDecision" in action:
            req_id = content.split("<v1:RequestId>")[1].split("</v1:RequestId>")[0]
            ref = seen_req_ids.setdefault(req_id, f"REF-{len(seen_req_ids)+1}")
            return httpx.Response(200, text=_submit_xml(ref))
        return httpx.Response(200, text=_status_xml("REF-1", "RECORDED", "51300"))

    with patch.object(httpx.AsyncClient, "post", fake_post):
        r1 = await client.submit_claim_decision(
            claim_id="CLM001", decision="approve", payable_amount=Decimal("51300"),
            remarks="Initial", request_id="same-key-123",
        )
        r2 = await client.submit_claim_decision(
            claim_id="CLM001", decision="approve", payable_amount=Decimal("51300"),
            remarks="Duplicate retry", request_id="same-key-123",
        )
    assert r1.reference_number == r2.reference_number == "REF-1"
