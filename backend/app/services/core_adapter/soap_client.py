import asyncio
from dataclasses import dataclass
from decimal import Decimal
import random
import time
import xml.etree.ElementTree as ET

import httpx

from app.core.config import get_settings


class SoapError(Exception):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


@dataclass
class SoapPolicyInfo:
    policy_number: str
    plan: str
    member_name: str
    age: int
    gender: str
    date_of_birth: str
    sum_insured: Decimal
    first_policy_start_date: str


@dataclass
class SoapSubmissionResult:
    reference_number: str
    status: str
    payable_amount: Decimal | None = None


class StarrSoapClient:
    """SOAP 1.1 client for Starr Health Core v1 with session caching, retry, and reconciliation."""

    def __init__(
        self,
        endpoint_url: str | None = None,
        namespace: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        s = get_settings()
        self.endpoint_url = endpoint_url or s.soap_wsdl_url
        self.namespace = namespace or s.soap_namespace
        self.username = username or s.soap_username
        self.password = password or s.soap_password
        self.timeout_seconds = timeout_seconds or s.soap_timeout_seconds

        self._session_token: str | None = None
        self._session_expires_at: float = 0.0
        self._session_calls: int = 0
        self._lock = asyncio.Lock()

    def _build_envelope(self, body_xml: str) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:v1="{self.namespace}">'
            "<soapenv:Header/>"
            f"<soapenv:Body>{body_xml}</soapenv:Body>"
            "</soapenv:Envelope>"
        )

    def _parse_fault_or_root(self, xml_text: str) -> ET.Element:
        root = ET.fromstring(xml_text)
        for elem in root.iter():
            if elem.tag.endswith("Fault") or elem.tag.endswith("faultstring"):
                fault_text = "".join(elem.itertext()).strip()
                upper = fault_text.upper()
                if "SESSION_EXPIRED" in upper:
                    raise SoapError("SESSION_EXPIRED", fault_text, retryable=True)
                if "SYSTEM_BUSY" in upper:
                    raise SoapError("SYSTEM_BUSY", fault_text, retryable=True)
                if "POLICY_NOT_FOUND" in upper:
                    raise SoapError("POLICY_NOT_FOUND", fault_text, retryable=False)
                if "INVALID_REQUEST" in upper:
                    raise SoapError("INVALID_REQUEST", fault_text, retryable=False)
                raise SoapError("SOAP_FAULT", fault_text, retryable=False)
        return root

    @staticmethod
    def _find_text(root: ET.Element, local_name: str) -> str | None:
        for elem in root.iter():
            if elem.tag.split("}")[-1] == local_name:
                return elem.text
        return None

    async def _post_soap(self, action: str, body_xml: str) -> ET.Element:
        envelope = self._build_envelope(body_xml)
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{self.namespace}/{action}"',
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(self.endpoint_url, content=envelope, headers=headers)
        if resp.status_code >= 500:
            raise SoapError("HTTP_5XX", f"SOAP HTTP {resp.status_code}", retryable=True)
        return self._parse_fault_or_root(resp.text)

    async def _ensure_session(self, force_refresh: bool = False) -> str:
        async with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._session_token
                and now < self._session_expires_at
                and self._session_calls < 23
            ):
                self._session_calls += 1
                return self._session_token

            body = (
                f"<v1:Login><v1:Username>{self.username}</v1:Username>"
                f"<v1:Password>{self.password}</v1:Password></v1:Login>"
            )
            root = await self._post_soap("Login", body)
            token = self._find_text(root, "SessionToken")
            expires_raw = self._find_text(root, "ExpiresInSeconds") or "300"
            if not token:
                raise SoapError("AUTH_FAILED", "No SessionToken returned by SOAP Login", retryable=False)
            self._session_token = token
            self._session_expires_at = now + max(30, int(expires_raw) - 20)
            self._session_calls = 1
            return token

    async def _call_with_retry(self, action: str, body_builder, max_attempts: int = 3) -> ET.Element:
        last_err: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            token = await self._ensure_session(force_refresh=(attempt > 1 and isinstance(last_err, SoapError) and last_err.code == "SESSION_EXPIRED"))
            try:
                return await self._post_soap(action, body_builder(token))
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_err = exc
            except SoapError as exc:
                last_err = exc
                if not exc.retryable:
                    raise
            if attempt < max_attempts:
                delay = (0.5 * (2 ** (attempt - 1))) + random.uniform(0.05, 0.25)
                await asyncio.sleep(delay)
        raise SoapError("MAX_RETRIES", f"SOAP {action} failed after {max_attempts} attempts: {last_err}", retryable=True)

    async def get_policy(self, policy_number: str) -> SoapPolicyInfo:
        root = await self._call_with_retry(
            "GetPolicy",
            lambda tok: (
                f"<v1:GetPolicy><v1:SessionToken>{tok}</v1:SessionToken>"
                f"<v1:PolicyNumber>{policy_number}</v1:PolicyNumber></v1:GetPolicy>"
            ),
        )
        return SoapPolicyInfo(
            policy_number=self._find_text(root, "PolicyNumber") or policy_number,
            plan=(self._find_text(root, "Plan") or "SMART").upper(),
            member_name=self._find_text(root, "MemberName") or "",
            age=int(self._find_text(root, "Age") or 0),
            gender=self._find_text(root, "Gender") or "",
            date_of_birth=self._find_text(root, "DateOfBirth") or "",
            sum_insured=Decimal(self._find_text(root, "SumInsured") or "0"),
            first_policy_start_date=self._find_text(root, "FirstPolicyStartDate") or "",
        )

    async def submit_claim_decision(
        self,
        *,
        claim_id: str,
        decision: str,
        payable_amount: Decimal,
        remarks: str,
        request_id: str,
    ) -> SoapSubmissionResult:
        try:
            root = await self._call_with_retry(
                "SubmitClaimDecision",
                lambda tok: (
                    f"<v1:SubmitClaimDecision>"
                    f"<v1:SessionToken>{tok}</v1:SessionToken>"
                    f"<v1:ClaimId>{claim_id}</v1:ClaimId>"
                    f"<v1:Decision>{decision.upper()}</v1:Decision>"
                    f"<v1:PayableAmount>{payable_amount}</v1:PayableAmount>"
                    f"<v1:Remarks>{remarks}</v1:Remarks>"
                    f"<v1:RequestId>{request_id}</v1:RequestId>"
                    f"</v1:SubmitClaimDecision>"
                ),
            )
            return SoapSubmissionResult(
                reference_number=self._find_text(root, "ReferenceNumber") or "",
                status=self._find_text(root, "Status") or "SUBMITTED",
            )
        except SoapError:
            # Reconcile before failing if submission outcome was uncertain
            try:
                status_res = await self.get_claim_status(claim_id)
                if status_res.reference_number:
                    return status_res
            except Exception:
                pass
            raise

    async def get_claim_status(self, claim_id: str) -> SoapSubmissionResult:
        root = await self._call_with_retry(
            "GetClaimStatus",
            lambda tok: (
                f"<v1:GetClaimStatus><v1:SessionToken>{tok}</v1:SessionToken>"
                f"<v1:ClaimId>{claim_id}</v1:ClaimId></v1:GetClaimStatus>"
            ),
        )
        amt_text = self._find_text(root, "PayableAmount")
        return SoapSubmissionResult(
            reference_number=self._find_text(root, "ReferenceNumber") or "",
            status=self._find_text(root, "Status") or "UNKNOWN",
            payable_amount=Decimal(amt_text) if amt_text else None,
        )
