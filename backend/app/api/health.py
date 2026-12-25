import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.services.storage import StorageService

router = APIRouter(tags=["health"])


@router.get("/health/live")
def health_live() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
def health_ready(db: Session = Depends(get_db)) -> JSONResponse:
    settings = get_settings()
    checks: dict[str, dict] = {}

    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"ok": True, "driver": db.bind.dialect.name if db.bind is not None else "unknown"}
    except Exception as exc:
        checks["database"] = {"ok": False, "error": type(exc).__name__}

    try:
        storage = StorageService()
        probe_key = f"health/readiness-{uuid.uuid4().hex}"
        storage.put_bytes(probe_key, b"ok", "text/plain")
        read_back = storage.get_bytes(probe_key)
        storage.delete(probe_key)
        checks["storage"] = {
            "ok": read_back == b"ok",
            "mode": "s3" if storage._s3 is not None else "local",
        }
    except Exception as exc:
        checks["storage"] = {"ok": False, "error": type(exc).__name__}

    if settings.use_local_queue:
        checks["queue"] = {"ok": True, "mode": "local-dev"}
    else:
        try:
            import redis

            client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
            pong = client.ping()
            checks["queue"] = {"ok": bool(pong), "mode": "redis-celery"}
        except Exception as exc:
            checks["queue"] = {"ok": False, "mode": "redis-celery", "error": type(exc).__name__}

    ready = all(v.get("ok") for v in checks.values())
    payload = {
        "status": "ready" if ready else "not_ready",
        "dependencies": checks,
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)
