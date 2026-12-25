from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.services.core_adapter.soap_client import StarrSoapClient


@pytest.mark.asyncio
async def test_soap_session_refresh_and_get_policy():
    endpoint = "https://soap.example.test/core"
    client = StarrSoapClient(
        endpoint_url=endpoint,
        namespace="http://starrhealth.example/core/v1",
        username="test-soap-user",
        password="test-soap-pass",
        timeout_seconds=5.0,
    )

    login_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:core="http://starrhealth.example/core/v1">'
        "<soapenv:Body><core:LoginResponse><core:SessionToken>tok-1</core:SessionToken>"
        "<core:ExpiresInSeconds>300</core:ExpiresInSeconds></core:LoginResponse></soapenv:Body>"
        "</soapenv:Envelope>"
    )
    policy_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
        'xmlns:core="http://starrhealth.example/core/v1">'
        "<soapenv:Body><core:GetPolicyResponse><core:Policy>"
        "<core:PolicyNumber>STH2400074</core:PolicyNumber>"
        "<core:Plan>SMART</core:Plan>"
        "<core:MemberName>Geeta Menon</core:MemberName>"
        "<core:Age>52</core:Age>"
        "<core:Gender>F</core:Gender>"
        "<core:DateOfBirth>1974-03-09</core:DateOfBirth>"
        "<core:SumInsured>500000</core:SumInsured>"
        "<core:FirstPolicyStartDate>2024-01-20</core:FirstPolicyStartDate>"
        "</core:Policy></core:GetPolicyResponse></soapenv:Body></soapenv:Envelope>"
    )

    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(200, text=login_xml),
            httpx.Response(200, text=policy_xml),
        ]
    )
    with patch.object(httpx.AsyncClient, "post", mock_post):
        pol = await client.get_policy("STH2400074")
        assert pol.plan == "SMART"
        assert pol.member_name == "Geeta Menon"
        assert pol.sum_insured == Decimal("500000")
