import atexit
import os
import shutil
import tempfile

import pytest

_TMP_DIR = tempfile.mkdtemp(prefix="jeevanverse-tests-")
_DB_PATH = os.path.join(_TMP_DIR, "test_claims.db")
_STORAGE_PATH = os.path.join(_TMP_DIR, "storage")

# Configure isolated test dependencies BEFORE application modules read settings.
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH.replace(os.sep, '/')}"
os.environ["LOCAL_STORAGE_DIR"] = _STORAGE_PATH
os.environ["USE_LOCAL_QUEUE"] = "true"
os.environ["SECRET_KEY"] = "pytest-only-signing-secret-0123456789abcdef0123456789"
os.environ["BOOTSTRAP_USER_PASSWORD"] = "TestPassphrase-123"
os.environ["SOAP_WSDL_URL"] = ""
os.environ["SOAP_USERNAME"] = ""
os.environ["SOAP_PASSWORD"] = ""
os.environ["EVAL_API_TOKEN"] = ""
os.environ["LLM_PROVIDER"] = "local"
os.environ["GEMINI_API_KEY"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["OCR_BACKEND"] = "none"
os.environ["CORS_ORIGINS"] = "http://localhost:3000"


def _cleanup() -> None:
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


atexit.register(_cleanup)


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def db_session_factory():
    from app.db.session import SessionLocal

    return SessionLocal


@pytest.fixture()
def db_session(db_session_factory):
    session = db_session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def login_headers(client):
    def _login(role: str = "officer") -> dict[str, str]:
        usernames = {
            "officer": "claims.officer",
            "senior_reviewer": "senior.reviewer",
            "ops_manager": "ops.manager",
            "integration_admin": "integration.admin",
            "auditor": "compliance.auditor",
        }
        username = usernames[role]
        resp = client.post(
            "/api/auth/login",
            json={"username": username, "password": "TestPassphrase-123"},
        )
        assert resp.status_code == 200, resp.text
        token = resp.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}

    return _login


@pytest.fixture(autouse=True)
def _reset_soap_sessions():
    from app.services.core_adapter.soap_client import reset_session_cache

    reset_session_cache()
    yield
    reset_session_cache()
