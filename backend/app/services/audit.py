from datetime import UTC, datetime
import hashlib
import json

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.core.logging import correlation_id_ctx
from app.models.claims import AuditEvent

_GENESIS_HASH = "GENESIS"
_REDACT_KEYS = {
    "password",
    "session_token",
    "token",
    "access_token",
    "secret",
    "secret_key",
    "api_key",
    "authorization",
    "cookie",
    "soap_password",
}


def _redact(value):
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in _REDACT_KEYS else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _event_hash(prev_hash: str, payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(f"{prev_hash}|{canonical}".encode("utf-8")).hexdigest()


def _utc_iso(dt: datetime) -> str:
    return dt.replace(tzinfo=None).isoformat(timespec="microseconds")


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_id: str,
    actor_role: str,
    claim_id: str | None = None,
    tenant_id: str = "starr-default",
    payload: dict | None = None,
) -> AuditEvent:
    previous = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    prev_hash = previous.event_hash if previous and previous.event_hash else _GENESIS_HASH
    now = datetime.now(UTC)
    clean_payload = _redact(payload or {})
    event = AuditEvent(
        claim_id=claim_id,
        tenant_id=tenant_id,
        actor_id=actor_id,
        actor_role=actor_role,
        event_type=event_type,
        correlation_id=correlation_id_ctx.get(),
        payload_json=clean_payload,
        prev_hash=prev_hash,
        created_at=now,
        event_hash=_event_hash(
            prev_hash,
            {
                "event_type": event_type,
                "actor_id": actor_id,
                "actor_role": actor_role,
                "claim_id": claim_id,
                "tenant_id": tenant_id,
                "correlation_id": correlation_id_ctx.get(),
                "payload": clean_payload,
                "created_at": _utc_iso(now),
            },
        ),
    )
    db.add(event)
    db.flush()
    return event


def verify_audit_chain(db: Session, tenant_id: str) -> tuple[bool, str | None]:
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.tenant_id == tenant_id)
        .order_by(AuditEvent.created_at.asc())
        .all()
    )
    expected_prev = _GENESIS_HASH
    for event in events:
        if event.event_hash is None:
            # Legacy pre-remediation rows have no hash chain; continue after them.
            expected_prev = _GENESIS_HASH
            continue
        if event.prev_hash and event.prev_hash != expected_prev:
            return False, f"Broken chain before audit event {event.id}"
        expected = _event_hash(
            event.prev_hash or _GENESIS_HASH,
            {
                "event_type": event.event_type,
                "actor_id": event.actor_id,
                "actor_role": event.actor_role,
                "claim_id": event.claim_id,
                "tenant_id": event.tenant_id,
                "correlation_id": event.correlation_id,
                "payload": event.payload_json,
                "created_at": _utc_iso(event.created_at),
            },
        )
        if event.event_hash != expected:
            return False, f"Hash mismatch at audit event {event.id}"
        expected_prev = event.event_hash
    return True, None


@event.listens_for(AuditEvent, "before_update")
def _audit_no_update(_mapper, _connection, _target):
    raise RuntimeError("Audit events are append-only and cannot be updated")


@event.listens_for(AuditEvent, "before_delete")
def _audit_no_delete(_mapper, _connection, _target):
    raise RuntimeError("Audit events are append-only and cannot be deleted")
