# SOAP Core Contract (`Starr Health Core v1`)

## Endpoint
- **Base URL:** `https://d1zpa9eaxy19y4.cloudfront.net`
- **SOAP 1.1 Endpoint:** `POST https://d1zpa9eaxy19y4.cloudfront.net/core`
- **Required Headers:**
  - `Content-Type: text/xml; charset=utf-8`
  - `SOAPAction: "http://starrhealth.example/core/v1/<OperationName>"`
- **Namespace:** `http://starrhealth.example/core/v1`
- **Note:** `GET /` and `GET /?wsdl` return plain-text service documentation (not an XML WSDL document). The adapter therefore constructs and parses SOAP 1.1 XML envelopes directly.

## Credentials & Session Lifecycle
- **Credentials:** supplied only through deployment environment / secret manager (`SOAP_USERNAME`, `SOAP_PASSWORD`); no shared credential is stored in the repository.
- **Session expiry:** `300` seconds (5 minutes) or `25` calls.
- **Latency:** Responses take 2 to 6 seconds.

## Operations
1. **`Login(Username, Password) -> SessionToken, ExpiresInSeconds`**
   - Request elements: `Username`, `Password`
   - Response elements: `SessionToken`, `ExpiresInSeconds`
2. **`GetPolicy(SessionToken, PolicyNumber) -> Policy`**
   - Response fields: `PolicyNumber`, `Plan` (`SMART` | `FAMILY` | `SENIOR`), `MemberName`, `Age`, `Gender`, `DateOfBirth`, `SumInsured`, `FirstPolicyStartDate`
3. **`SubmitClaimDecision(SessionToken, ClaimId, Decision, PayableAmount, Remarks, RequestId) -> ReferenceNumber, Status`**
   - `Decision`: `APPROVE` | `PARTIAL` | `REJECT` | `QUERY`
   - `RequestId`: Idempotency key; repeating the same `RequestId` returns the first result.
4. **`GetClaimStatus(SessionToken, ClaimId) -> Status, ReferenceNumber, PayableAmount`**

## Faults & Error Handling
- `SESSION_EXPIRED`: Re-authenticate via `Login` and retry.
- `SYSTEM_BUSY`: Transient error; retry with exponential backoff and jitter.
- `POLICY_NOT_FOUND`: Non-retryable domain error.
- `INVALID_REQUEST`: Non-retryable validation error.
- **Timeouts:** If `SubmitClaimDecision` times out, call `GetClaimStatus` to reconcile before replaying with the same `RequestId`.
