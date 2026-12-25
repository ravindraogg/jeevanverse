import asyncio
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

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


_VALID_PLANS = {"SMART", "FAMILY", "SENIOR"}
_VALID_SUBMISSION_STATUSES = {
    "RECORDED",
    "SUBMITTED",
    "ACCEPTED",
    "APPROVED",
    "PARTIAL",
    "REJECTED",
    "QUERY",
    "PENDING",
    "PROCESSED",
}
# Session cache shared across client instances in the same worker process.
# Keyed by (endpoint, namespace, username); never contains credentials.
_SESSION_CACHE: dict[tuple[str, str, str, str], tuple[str, float, int]] = {}


def reset_session_cache() -> None:
    _SESSION_CACHE.clear()


def _xml(value: object) -> str:
    return escape(str(value), {'"': "&quot;", "'": "&apos;"})


class StarrSoapClient:
    """SOAP 1.1 client for Starr Health Core v1 with strict parsing and reconciliation."""

    def __init__(
        self,
        endpoint_url: str | None = None,
        namespace: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        s = get_settings()
        self.endpoint_url = (endpoint_url or s.soap_wsdl_url or "").strip()
        self.namespace = (namespace or s.soap_namespace or "").strip()
        self.username = username if username is not None else s.soap_username
        self.password = password if password is not None else s.soap_password
        self.timeout_seconds = timeout_seconds or s.soap_timeout_seconds
        self.max_retries = max(1, int(s.soap_max_retries))
        if not self.endpoint_url or not self.namespace:
            raise SoapError("CONFIG_MISSING", "SOAP endpoint/namespace is not configured")
        if not self.username or not self.password:
            raise SoapError("CONFIG_MISSING", "SOAP credentials are not configured")
        password_fingerprint = hashlib.sha256(self.password.encode("utf-8")).hexdigest()[:16]
        self._session_key = (self.endpoint_url, self.namespace, self.username, password_fingerprint)
        self._lock = asyncio.Lock()

    def _build_envelope(self, body_xml: str) -> str:
        return (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
            f'xmlns:v1="{_xml(self.namespace)}">'
            "<soapenv:Header/>"
            f"<soapenv:Body>{body_xml}</soapenv:Body>"
            "</soapenv:Envelope>"
        )

    def _parse_fault_or_root(self, xml_text: str) -> ET.Element:
        if not xml_text or not xml_text.strip():
            raise SoapError("EMPTY_RESPONSE", "SOAP endpoint returned an empty response", retryable=False)
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            raise SoapError("INVALID_XML", "SOAP response was not valid XML", retryable=False) from exc
        if root.tag.split("}")[-1] != "Envelope":
            raise SoapError("INVALID_ENVELOPE", "SOAP response is missing an Envelope", retryable=False)
        body = next((e for e in root if e.tag.split("}")[-1] == "Body"), None)
        if body is None:
            raise SoapError("INVALID_ENVELOPE", "SOAP response is missing a Body", retryable=False)
        for elem in body.iter():
            local = elem.tag.split("}")[-1].lower()
            if local in {"fault", "faultstring"}:
                fault_text = " ".join("".join(elem.itertext()).split()).strip()
                upper = fault_text.upper()
                if "SESSION_EXPIRED" in upper:
                    raise SoapError("SESSION_EXPIRED", fault_text, retryable=True)
                if "SYSTEM_BUSY" in upper:
                    raise SoapError("SYSTEM_BUSY", fault_text, retryable=True)
                if "POLICY_NOT_FOUND" in upper:
                    raise SoapError("POLICY_NOT_FOUND", fault_text, retryable=False)
                if "INVALID_REQUEST" in upper:
                    raise SoapError("INVALID_REQUEST", fault_text, retryable=False)
                raise SoapError("SOAP_FAULT", fault_text or "SOAP Fault", retryable=False)
        if len(list(body)) == 0:
            raise SoapError("EMPTY_BODY", "SOAP response Body is empty", retryable=False)
        return root

    @staticmethod
    def _find_text(root: ET.Element, local_name: str) -> str | None:
        for elem in root.iter():
            if elem.tag.split("}")[-1] == local_name:
                text = (elem.text or "").strip()
                return text
        return None

    async def _post_soap(self, action: str, body_xml: str) -> ET.Element:
        envelope = self._build_envelope(body_xml)
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"{self.namespace}/{action}"',
            "Accept": "text/xml",
        }
        timeout = httpx.Timeout(
            self.timeout_seconds,
            connect=min(5.0, self.timeout_seconds),
            read=self.timeout_seconds,
        )
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(self.endpoint_url, content=envelope, headers=headers)
        if resp.status_code >= 400:
            # A SOAP Fault often travels with HTTP 400/500; inspect it first.
            fault_codes = {
                "SESSION_EXPIRED",
                "SYSTEM_BUSY",
                "POLICY_NOT_FOUND",
                "INVALID_REQUEST",
                "SOAP_FAULT",
                "AUTH_FAILED",
            }
            if resp.text and resp.text.strip():
                try:
                    self._parse_fault_or_root(resp.text)
                except SoapError as exc:
                    if exc.code in fault_codes:
                        raise
            retryable = resp.status_code >= 500 or resp.status_code in {408, 429}
            code = "HTTP_5XX" if resp.status_code >= 500 else "HTTP_4XX"
            raise SoapError(code, f"SOAP HTTP {resp.status_code}", retryable=retryable)
        return self._parse_fault_or_root(resp.text)

    async def _ensure_session(self, force_refresh: bool = False) -> str:
        async with self._lock:
            now = asyncio.get_running_loop().time()
            cached = _SESSION_CACHE.get(self._session_key)
            if (
                not force_refresh
                and cached is not None
                and cached[0]
                and now < cached[1]
                and cached[2] < 23
            ):
                _SESSION_CACHE[self._session_key] = (cached[0], cached[1], cached[2] + 1)
                return cached[0]

            body = (
                f"<v1:Login><v1:Username>{_xml(self.username)}</v1:Username>"
                f"<v1:Password>{_xml(self.password)}</v1:Password></v1:Login>"
            )
            root = await self._post_soap("Login", body)
            token = self._find_text(root, "SessionToken")
            expires_raw = self._find_text(root, "ExpiresInSeconds")
            if not token or not expires_raw:
                raise SoapError("AUTH_FAILED", "SOAP Login response is missing session fields", retryable=False)
            try:
                expires_in = int(expires_raw)
            except ValueError as exc:
                raise SoapError("INVALID_RESPONSE", "SOAP Login ExpiresInSeconds is invalid", retryable=False) from exc
            if expires_in <= 0:
                raise SoapError("INVALID_RESPONSE", "SOAP Login ExpiresInSeconds must be positive", retryable=False)
            _SESSION_CACHE[self._session_key] = (token, now + max(30, expires_in - 20), 1)
            return token

    def _invalidate_session(self) -> None:
        _SESSION_CACHE.pop(self._session_key, None)

    async def _call_with_retry(self, action: str, body_builder, max_attempts: int | None = None) -> ET.Element:
        attempts = max_attempts or self.max_retries
        last_err: Exception | None = None
        for attempt in range(1, attempts + 1):
            force_refresh = attempt > 1 and isinstance(last_err, SoapError) and last_err.code == "SESSION_EXPIRED"
            if force_refresh:
                self._invalidate_session()
            try:
                token = await self._ensure_session(force_refresh=force_refresh)
                return await self._post_soap(action, body_builder(token))
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_err = SoapError("TRANSPORT_ERROR", f"SOAP {action} transport failure", retryable=True)
                _ = exc
            except SoapError as exc:
                last_err = exc
                if exc.code == "SESSION_EXPIRED":
                    self._invalidate_session()
                if not exc.retryable:
                    raise
            if attempt < attempts:
                delay = (0.5 * (2 ** (attempt - 1))) + (0.05 * attempt)
                await asyncio.sleep(delay)
        if isinstance(last_err, SoapError):
            raise SoapError("MAX_RETRIES", f"SOAP {action} failed after {attempts} attempts: {last_err.code}", retryable=True)
        raise SoapError("MAX_RETRIES", f"SOAP {action} failed after {attempts} attempts", retryable=True)

    async def get_policy(self, policy_number: str) -> SoapPolicyInfo:
        root = await self._call_with_retry(
            "GetPolicy",
            lambda tok: (
                f"<v1:GetPolicy><v1:SessionToken>{_xml(tok)}</v1:SessionToken>"
                f"<v1:PolicyNumber>{_xml(policy_number)}</v1:PolicyNumber></v1:GetPolicy>"
            ),
        )
        policy = self._find_text(root, "PolicyNumber") or ""
        plan = (self._find_text(root, "Plan") or "").upper()
        member_name = self._find_text(root, "MemberName") or ""
        age_raw = self._find_text(root, "Age")
        gender = self._find_text(root, "Gender") or ""
        dob = self._find_text(root, "DateOfBirth") or ""
        sum_raw = self._find_text(root, "SumInsured")
        start_date = self._find_text(root, "FirstPolicyStartDate") or ""
        if not policy or not plan or plan not in _VALID_PLANS or not member_name:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy response is missing required policy fields", retryable=False)
        try:
            age = int(age_raw) if age_raw is not None else -1
        except ValueError as exc:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy Age is invalid", retryable=False) from exc
        if age < 0:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy response is missing a valid Age", retryable=False)
        try:
            sum_insured = Decimal(sum_raw or "0")
        except InvalidOperation as exc:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy SumInsured is invalid", retryable=False) from exc
        if sum_insured <= 0:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy SumInsured must be positive", retryable=False)
        if not start_date:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy response is missing FirstPolicyStartDate", retryable=False)
        if not gender or not dob:
            raise SoapError("INVALID_RESPONSE", "SOAP GetPolicy response is missing member demographics", retryable=False)
        return SoapPolicyInfo(
            policy_number=policy,
            plan=plan,
            member_name=member_name,
            age=age,
            gender=gender,
            date_of_birth=dob,
            sum_insured=sum_insured,
            first_policy_start_date=start_date,
        )

    async def _submit_once(
        self,
        *,
        claim_id: str,
        decision: str,
        payable_amount: Decimal,
        remarks: str,
        request_id: str,
        token: str,
    ) -> ET.Element:
        body = (
            "<v1:SubmitClaimDecision>"
            f"<v1:SessionToken>{_xml(token)}</v1:SessionToken>"
            f"<v1:ClaimId>{_xml(claim_id)}</v1:ClaimId>"
            f"<v1:Decision>{_xml(decision.upper())}</v1:Decision>"
            f"<v1:PayableAmount>{_xml(payable_amount)}</v1:PayableAmount>"
            f"<v1:Remarks>{_xml(remarks)}</v1:Remarks>"
            f"<v1:RequestId>{_xml(request_id)}</v1:RequestId>"
            "</v1:SubmitClaimDecision>"
        )
        return await self._post_soap("SubmitClaimDecision", body)

    def _parse_submission(self, root: ET.Element) -> SoapSubmissionResult:
        reference = self._find_text(root, "ReferenceNumber") or ""
        status = (self._find_text(root, "Status") or "").upper()
        if not reference or not status:
            raise SoapError(
                "INVALID_RESPONSE",
                "SOAP SubmitClaimDecision response is missing ReferenceNumber or Status",
                retryable=False,
            )
        if status not in _VALID_SUBMISSION_STATUSES:
            raise SoapError("INVALID_RESPONSE", f"Unexpected SOAP submission status: {status}", retryable=False)
        return SoapSubmissionResult(reference_number=reference, status=status)

    async def submit_claim_decision(
        self,
        *,
        claim_id: str,
        decision: str,
        payable_amount: Decimal,
        remarks: str,
        request_id: str,
    ) -> SoapSubmissionResult:
        # Reconcile an existing request id before any retry (idempotent replay).
        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                token = await self._ensure_session(force_refresh=attempt > 1 and isinstance(last_err, SoapError) and last_err.code == "SESSION_EXPIRED")
                root = await self._submit_once(
                    claim_id=claim_id,
                    decision=decision,
                    payable_amount=payable_amount,
                    remarks=remarks,
                    request_id=request_id,
                    token=token,
                )
                return self._parse_submission(root)
            except (httpx.TimeoutException, httpx.TransportError):
                last_err = SoapError("TRANSPORT_ERROR", "SOAP SubmitClaimDecision transport failure", retryable=True)
            except SoapError as exc:
                last_err = exc
                if exc.code == "SESSION_EXPIRED":
                    self._invalidate_session()
                if not exc.retryable:
                    raise
            # Outcome is uncertain: query status before replaying the submission.
            try:
                status_res = await self.get_claim_status(claim_id)
                if status_res.reference_number:
                    return status_res
            except Exception:
                pass
            if attempt < self.max_retries:
                await asyncio.sleep((0.5 * (2 ** (attempt - 1))) + (0.05 * attempt))
        # Final reconciliation attempt before reporting failure.
        try:
            status_res = await self.get_claim_status(claim_id)
            if status_res.reference_number:
                return status_res
        except Exception:
            pass
        code = last_err.code if isinstance(last_err, SoapError) else "TRANSPORT_ERROR"
        raise SoapError("SUBMIT_UNCERTAIN", f"SOAP SubmitClaimDecision outcome uncertain after {self.max_retries} attempts ({code})", retryable=True)

    async def get_claim_status(self, claim_id: str) -> SoapSubmissionResult:
        root = await self._call_with_retry(
            "GetClaimStatus",
            lambda tok: (
                f"<v1:GetClaimStatus><v1:SessionToken>{_xml(tok)}</v1:SessionToken>"
                f"<v1:ClaimId>{_xml(claim_id)}</v1:ClaimId></v1:GetClaimStatus>"
            ),
        )
        amt_text = self._find_text(root, "PayableAmount")
        status = (self._find_text(root, "Status") or "").upper()
        reference = self._find_text(root, "ReferenceNumber") or ""
        if not status:
            raise SoapError("INVALID_RESPONSE", "SOAP GetClaimStatus response is missing Status", retryable=False)
        payable: Decimal | None = None
        if amt_text:
            try:
                payable = Decimal(amt_text)
            except InvalidOperation:
                payable = None
        return SoapSubmissionResult(reference_number=reference, status=status, payable_amount=payable)
