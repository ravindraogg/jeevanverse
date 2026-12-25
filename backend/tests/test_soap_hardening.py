import xml.etree.ElementTree as ET
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.core_adapter.soap_client import SoapError, StarrSoapClient, reset_session_cache

ENDPOINT = "https://soap.example.test/core"
NS = "http://starrhealth.example/core/v1"


def _envelope(body: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        f'xmlns:core="{NS}">'
        f"<soapenv:Body>{body}</soapenv:Body></soapenv:Envelope>"
    )


def _login_xml(token: str = "tok-1") -> str:
    return _envelope(
        "<core:LoginResponse><core:SessionToken>"
        f"{token}</core:SessionToken><core:ExpiresInSeconds>300</core:ExpiresInSeconds>"
        "</core:LoginResponse>"
    )


def _fault_xml(code: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
        "<soapenv:Body><soapenv:Fault><faultcode>soap:Server</faultcode>"
        f"<faultstring>{code}</faultstring></soapenv:Fault></soapenv:Body>"
        "</soapenv:Envelope>"
    )


def _submit_xml(ref: str = "REF-1", status: str = "RECORDED") -> str:
    return _envelope(
        f"<core:SubmitClaimDecisionResponse><core:ReferenceNumber>{ref}</core:ReferenceNumber>"
        f"<core:Status>{status}</core:Status></core:SubmitClaimDecisionResponse>"
    )


def _status_xml(ref: str = "REF-1", status: str = "RECORDED", payable: str = "100.00") -> str:
    return _envelope(
        f"<core:GetClaimStatusResponse><core:Status>{status}</core:Status>"
        f"<core:ReferenceNumber>{ref}</core:ReferenceNumber>"
        f"<core:PayableAmount>{payable}</core:PayableAmount></core:GetClaimStatusResponse>"
    )


def _client(password: str = "test-pass") -> StarrSoapClient:
    return StarrSoapClient(
        endpoint_url=ENDPOINT,
        namespace=NS,
        username="test-user",
        password=password,
        timeout_seconds=5.0,
    )


@pytest.mark.asyncio
async def test_xml_escaping_and_soap_headers(monkeypatch):
    monkeypatch.setattr("app.services.core_adapter.soap_client.asyncio.sleep", AsyncMock())
    client = StarrSoapClient(
        endpoint_url=ENDPOINT,
        namespace=NS,
        username='user<&"\'',
        password="pass>1&2",
        timeout_seconds=5.0,
    )
    captured: list[tuple[str, str, dict]] = []

    async def fake_post(self, url, content=None, headers=None, **kwargs):
        captured.append((url, content, headers or {}))
        ET.fromstring(content)  # Every request must be well-formed XML.
        action = (headers or {}).get("SOAPAction", "")
        if "Login" in action:
            login_root = ET.fromstring(content)
            username = next(e.text for e in login_root.iter() if e.tag.endswith("Username"))
            password = next(e.text for e in login_root.iter() if e.tag.endswith("Password"))
            assert username == 'user<&"\''
            assert password == "pass>1&2"
            return httpx.Response(200, text=_login_xml())
        submit_root = ET.fromstring(content)
        remarks = next(e.text for e in submit_root.iter() if e.tag.endswith("Remarks"))
        req_id = next(e.text for e in submit_root.iter() if e.tag.endswith("RequestId"))
        assert remarks == 'Special <tag> & "quote" \'apos\''
        assert req_id == "req<&1"
        return httpx.Response(200, text=_submit_xml())

    with patch.object(httpx.AsyncClient, "post", fake_post):
        result = await client.submit_claim_decision(
            claim_id="CLM<1>",
            decision="approve",
            payable_amount=Decimal("100.00"),
            remarks='Special <tag> & "quote" \'apos\'',
            request_id="req<&1",
        )
    assert result.reference_number == "REF-1"
    assert len(captured) == 2
    for _, _, headers in captured:
        assert headers["Content-Type"] == "text/xml; charset=utf-8"
        assert headers["SOAPAction"].startswith(f'"{NS}/')
    assert "<v1:ClaimId>CLM&lt;1&gt;</v1:ClaimId>" in captured[1][1]
    assert "<soapenv:Header" in captured[0][1] and "<soapenv:Body>" in captured[0][1]


@pytest.mark.asyncio
async def test_strict_parsing_empty_malformed_missing_fields():
    client = _client()
    for xml, expected in [
        ("", "EMPTY_RESPONSE"),
        ("not xml <<", "INVALID_XML"),
        ('<?xml version="1.0"?><Wrong/>', "INVALID_ENVELOPE"),
        ('<?xml version="1.0"?><Envelope xmlns="urn:x"><Header/></Envelope>', "INVALID_ENVELOPE"),
        (_envelope("<EmptyResponse/>"), "AUTH_FAILED"),
    ]:
        async def fake_post(self, url, content=None, headers=None, **kwargs):
            return httpx.Response(200, text=xml)

        with patch.object(httpx.AsyncClient, "post", fake_post):
            with pytest.raises(SoapError) as exc:
                await client.get_claim_status("CLM001")
            assert exc.value.code == expected

    # Login response missing token is rejected.
    async def missing_login(self, url, content=None, headers=None, **kwargs):
        return httpx.Response(200, text=_envelope("<LoginResponse><ExpiresInSeconds>300</ExpiresInSeconds></LoginResponse>"))

    with patch.object(httpx.AsyncClient, "post", missing_login):
        with pytest.raises(SoapError) as exc:
            await client.get_claim_status("CLM001")
        assert exc.value.code == "AUTH_FAILED"

    # GetPolicy missing required demographics is rejected, never defaulted.
    responses = iter(
        [
            httpx.Response(200, text=_login_xml()),
            httpx.Response(
                200,
                text=_envelope(
                    "<core:GetPolicyResponse><core:Policy>"
                    "<core:PolicyNumber>P1</core:PolicyNumber><core:Plan>SMART</core:Plan>"
                    "<core:MemberName>Asha</core:MemberName><core:Age>45</core:Age>"
                    "<core:SumInsured>500000</core:SumInsured>"
                    "<core:FirstPolicyStartDate>2024-01-01</core:FirstPolicyStartDate>"
                    "</core:Policy></core:GetPolicyResponse>"
                ),
            ),
        ]
    )

    async def fake_seq(self, url, content=None, headers=None, **kwargs):
        return next(responses)

    with patch.object(httpx.AsyncClient, "post", fake_seq):
        with pytest.raises(SoapError) as exc:
            await client.get_policy("P1")
        assert exc.value.code == "INVALID_RESPONSE"


@pytest.mark.asyncio
async def test_fault_handling_http_errors_and_system_busy_retry(monkeypatch):
    monkeypatch.setattr("app.services.core_adapter.soap_client.asyncio.sleep", AsyncMock())
    client = _client()
    client.max_retries = 1

    # Non-retryable policy fault fails immediately after login + one call.
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=_login_xml()),
            httpx.Response(400, text=_fault_xml("POLICY_NOT_FOUND")),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        with pytest.raises(SoapError) as exc:
            await client.get_policy("MISSING")
        assert exc.value.code == "POLICY_NOT_FOUND"
        assert exc.value.retryable is False
        assert mock_post.call_count == 2

    # HTTP 500 with a SYSTEM_BUSY fault remains retryable, bounded by max_retries.
    reset_session_cache()
    client.max_retries = 2
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=_login_xml()),
            httpx.Response(500, text=_fault_xml("SYSTEM_BUSY")),
            httpx.Response(500, text=_fault_xml("SYSTEM_BUSY")),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        with pytest.raises(SoapError) as exc:
            await client.get_claim_status("CLM001")
        assert exc.value.code == "MAX_RETRIES"
        assert exc.value.retryable is True
        assert mock_post.call_count == 3

    # HTTP 401 without a SOAP fault is non-retryable HTTP_4XX.
    reset_session_cache()
    client.max_retries = 3
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=_login_xml()),
            httpx.Response(401, text="Unauthorized"),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        with pytest.raises(SoapError) as exc:
            await client.get_claim_status("CLM001")
        assert exc.value.code == "HTTP_4XX"
        assert exc.value.retryable is False


@pytest.mark.asyncio
async def test_session_reuse_refresh_and_password_isolation(monkeypatch):
    monkeypatch.setattr("app.services.core_adapter.soap_client.asyncio.sleep", AsyncMock())
    actions: list[str] = []
    counter = {"logins": 0}

    async def fake_post(self, url, content=None, headers=None, **kwargs):
        action = (headers or {}).get("SOAPAction", "").rstrip('"').rsplit("/", 1)[-1]
        actions.append(action)
        if action == "Login":
            counter["logins"] += 1
            return httpx.Response(200, text=_login_xml(f"tok-{counter['logins']}"))
        return httpx.Response(200, text=_status_xml())

    with patch.object(httpx.AsyncClient, "post", fake_post):
        client1 = _client(password="same-pass")
        client2 = _client(password="same-pass")
        await client1.get_claim_status("CLM001")
        await client2.get_claim_status("CLM001")
        assert counter["logins"] == 1
        assert actions == ["Login", "GetClaimStatus", "GetClaimStatus"]

        client3 = _client(password="different-pass")
        await client3.get_claim_status("CLM001")
        assert counter["logins"] == 2

        # Two consecutive sessions can be forced to refresh if needed.
        await client1._ensure_session(force_refresh=True)
        assert counter["logins"] == 3


@pytest.mark.asyncio
async def test_get_claim_status_reconciles_before_replay_with_stable_request_id(monkeypatch):
    monkeypatch.setattr("app.services.core_adapter.soap_client.asyncio.sleep", AsyncMock())
    client = _client()
    actions: list[str] = []
    submitted_request_ids: list[str] = []

    async def fake_post(self, url, content=None, headers=None, **kwargs):
        action = (headers or {}).get("SOAPAction", "").rstrip('"').rsplit("/", 1)[-1]
        actions.append(action)
        if action == "Login":
            return httpx.Response(200, text=_login_xml())
        if action == "SubmitClaimDecision":
            req_id = next(
                e.text for e in ET.fromstring(content).iter() if e.tag.endswith("RequestId")
            )
            submitted_request_ids.append(req_id)
            if len(submitted_request_ids) == 1:
                raise httpx.ReadTimeout("response lost")
            return httpx.Response(200, text=_submit_xml("REF-STABLE", "RECORDED"))
        if action == "GetClaimStatus":
            return httpx.Response(200, text=_status_xml("", "UNKNOWN", "0"))
        raise AssertionError(action)

    with patch.object(httpx.AsyncClient, "post", fake_post):
        result = await client.submit_claim_decision(
            claim_id="CLM-UNCERTAIN",
            decision="approve",
            payable_amount=Decimal("100.00"),
            remarks="test",
            request_id="stable-id-123",
        )
    assert result.reference_number == "REF-STABLE"
    assert submitted_request_ids == ["stable-id-123", "stable-id-123"]
    assert actions == ["Login", "SubmitClaimDecision", "GetClaimStatus", "SubmitClaimDecision"]
