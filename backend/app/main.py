from contextlib import asynccontextmanager
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, claims, eval as eval_api, health, metrics, policies
from app.core.config import get_settings
from app.core.logging import configure_logging, correlation_id_ctx
from app.core.security import bootstrap_users
from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.services.policies.loader import ensure_policies_loaded

configure_logging()
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Production schemas are owned by Alembic migrations (`alembic upgrade head`).
    # Local SQLite/dev/test may bootstrap from metadata for developer convenience.
    if settings.database_url.startswith("sqlite") and settings.app_env.lower() not in {"production", "prod"}:
        Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        ensure_policies_loaded(db)
        bootstrap_users(db)
    finally:
        db.close()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_middleware(request: Request, call_next):
    cid = request.headers.get("X-Correlation-ID") or uuid.uuid4().hex
    token = correlation_id_ctx.set(cid)
    try:
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        correlation_id_ctx.reset(token)


app.include_router(health.router)
app.include_router(auth.router)
app.include_router(claims.router)
app.include_router(policies.router)
app.include_router(metrics.router)
app.include_router(eval_api.router)
