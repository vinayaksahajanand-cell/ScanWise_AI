"""There is no sign-in: every request runs as one built-in local user."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_api_works_without_signing_in(client):
    assert client.get("/api/dashboard").status_code == 200
    assert client.get("/api/documents").status_code == 200
    assert client.get("/api/settings").status_code == 200


def test_sign_in_endpoints_are_gone(client):
    for method, path in (("post", "/api/auth/login"), ("post", "/api/auth/register"), ("get", "/api/auth/me"), ("get", "/api/users")):
        assert getattr(client, method)(path).status_code == 404, path


def test_writes_without_the_csrf_header_are_refused():
    from app.main import app

    with TestClient(app) as bare:  # no X-Requested-With: what a forged cross-site post looks like
        assert bare.get("/api/settings").status_code == 200
        assert bare.put("/api/settings", json={}).status_code == 403
        assert bare.delete("/api/documents/nope").status_code == 403


def test_one_local_user_owns_everything(client):
    from app.db import SessionLocal
    from app.models import User

    client.get("/api/dashboard")
    with SessionLocal() as db:
        users = db.query(User).all()
    assert len(users) == 1 and users[0].role == "admin" and users[0].email == "local@scanwise.local"
