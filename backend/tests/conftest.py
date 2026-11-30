"""Test configuration: isolated data dir + database, no vision provider, one worker."""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

_TMP = tempfile.mkdtemp(prefix="scanwise-test-")
os.environ["DATA_DIR"] = _TMP
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP, 'test.db').as_posix()}"
os.environ["LLM_PROVIDER"] = "none"
os.environ["WORKER_CONCURRENCY"] = "1"
for key in ("OPENAI_API_KEY", "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "NVIDIA_API_KEY", "COMPATIBLE_BASE_URL"):
    os.environ.pop(key, None)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FIXTURES = Path(__file__).resolve().parent / "fixtures"


ADMIN = {"name": "Test Admin", "email": "admin@example.com", "password": "correct-horse-battery"}
CSRF = {"X-Requested-With": "XMLHttpRequest"}  # what the web app sends on every call


def new_client(app, credentials: dict | None = None):
    """A TestClient (own cookie jar). With credentials it signs up, or signs in if the account exists."""
    from fastapi.testclient import TestClient

    c = TestClient(app, headers=CSRF)
    if credentials:
        r = c.post("/api/auth/register", json=credentials)
        if r.status_code == 409:
            r = c.post("/api/auth/login", json={"email": credentials["email"], "password": credentials["password"]})
        assert r.status_code in (200, 201), r.text
    return c


@pytest.fixture(scope="session")
def client():
    """Signed in as the administrator (the first account created is always the admin)."""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, headers=CSRF) as c:
        r = c.post("/api/auth/register", json=ADMIN)
        assert r.status_code == 201, r.text
        yield c


@pytest.fixture(scope="session")
def make_user(client):
    """Factory: make_user("bob") -> a signed-in TestClient for a fresh member account."""
    from app.main import app

    def make(tag: str):
        return new_client(app, {"name": f"User {tag}", "email": f"{tag}@example.com", "password": "another-long-pass1"})

    return make


@pytest.fixture(scope="session")
def anon():
    """A client with no session at all."""
    from app.main import app

    return new_client(app)


def wait_for(client, doc_id: str, timeout: float = 180.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get(f"/api/documents/{doc_id}/status").json()
        if s["status"] not in ("queued", "processing"):
            return s
        time.sleep(0.25)
    raise AssertionError(f"document {doc_id} did not finish within {timeout}s")


@pytest.fixture(scope="session")
def settings():
    from app.config import get_settings

    return get_settings()


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from app.auth.security import login_throttle

    login_throttle.clear()
    yield


@pytest.fixture(autouse=True)
def _forget_endpoint_capabilities():
    """Providers remember what an endpoint rejected (per process); tests must not leak that to each other."""
    from app.pipeline.llm import providers

    providers._CAPS.clear()
    yield
    providers._CAPS.clear()
