"""Authentication, authorization and per-user data isolation."""

from __future__ import annotations

import pytest

from .conftest import ADMIN, CSRF, FIXTURES, new_client, wait_for

PUBLIC = {("GET", "/api/health"), ("GET", "/api/auth/config"), ("POST", "/api/auth/register"),
          ("POST", "/api/auth/login"), ("POST", "/api/auth/logout")}
OPEN_PATHS = {"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}


def _fill(path: str) -> str:
    import re

    return re.sub(r"\{[^}]+\}", "x", path)


def test_every_api_route_requires_sign_in(client, anon):
    """Guards against a new endpoint being added without authentication."""
    from app.main import app

    checked = 0
    for path, ops in app.openapi()["paths"].items():  # the OpenAPI document lists every route, however it was mounted
        if not path.startswith("/api"):
            continue
        for method in sorted(m.upper() for m in ops if m.upper() in {"GET", "POST", "PUT", "PATCH", "DELETE"}):
            if (method, path) in PUBLIC:
                continue
            r = anon.request(method, _fill(path))
            assert r.status_code == 401, f"{method} {path} answered {r.status_code} without a session"
            checked += 1
    assert checked > 40


def test_first_account_is_the_administrator(client):
    me = client.get("/api/auth/me").json()
    assert me["email"] == ADMIN["email"] and me["role"] == "admin" and me["is_active"] is True
    assert "password" not in str(me).lower() or "password_hash" not in me


def test_config_is_public_and_reports_state(anon):
    cfg = anon.get("/api/auth/config").json()
    assert cfg["first_user"] is False and cfg["allow_registration"] is True and cfg["min_password_length"] >= 8


def test_sign_up_validation(anon):
    ok = {"name": "Sam", "email": "sam@example.com", "password": "long-enough-pw1"}
    for bad, expect in [({"email": "nope"}, 422), ({"name": "  "}, 422), ({"password": "short"}, 422),
                        ({"password": "password"}, 422), ({"email": ADMIN["email"]}, 409)]:
        r = anon.post("/api/auth/register", json={**ok, **bad})
        assert r.status_code == expect, (bad, r.text)


def test_sign_up_sets_a_hardened_cookie_and_makes_a_member():
    from app.main import app

    c = new_client(app)
    r = c.post("/api/auth/register", json={"name": "Cookie  Monster", "email": "Cookie@Example.com", "password": "om-nom-nom-123"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["role"] == "member" and body["user"]["name"] == "Cookie Monster"
    assert body["user"]["email"] == "cookie@example.com"  # normalised
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "scanwise_session=" in cookie
    assert c.get("/api/auth/me").json()["email"] == "cookie@example.com"


def test_passwords_are_never_stored_or_returned_in_the_clear(client):
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        u = db.query(User).filter(User.email == ADMIN["email"]).one()
        assert ADMIN["password"] not in u.password_hash and u.password_hash.startswith("scrypt$")
    assert "password" not in client.get("/api/users").text.lower()


def test_login_wrong_password_and_unknown_user_look_the_same(anon):
    a = anon.post("/api/auth/login", json={"email": ADMIN["email"], "password": "wrong-password-1"})
    b = anon.post("/api/auth/login", json={"email": "ghost@example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    assert "scanwise_session" not in a.headers.get("set-cookie", "")


def test_login_and_logout_round_trip():
    from app.main import app

    c = new_client(app)
    assert c.get("/api/auth/me").status_code == 401
    r = c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"
    assert c.get("/api/auth/me").status_code == 200
    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401


def test_bearer_token_works_without_cookies_or_csrf_header():
    from fastapi.testclient import TestClient

    from app.main import app

    token = new_client(app).post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]}).json()["token"]
    api = TestClient(app)  # no cookie jar contents, no X-Requested-With
    assert api.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert api.post("/api/clients", json={"name": "Via token"}, headers={"Authorization": f"Bearer {token}"}).status_code == 201
    assert api.get("/api/auth/me", headers={"Authorization": "Bearer not.a.token"}).status_code == 401


def test_cookie_writes_need_the_csrf_header():
    from fastapi.testclient import TestClient

    from app.main import app

    c = TestClient(app)  # deliberately no X-Requested-With
    r = c.post("/api/auth/login", json={"email": ADMIN["email"], "password": ADMIN["password"]})
    assert r.status_code == 403  # forged cross-site sign-in refused
    signed_in = new_client(app, ADMIN)
    forged = TestClient(app, cookies=signed_in.cookies)
    assert forged.get("/api/clients").status_code == 200  # reads are fine
    assert forged.post("/api/clients", json={"name": "Forged"}).status_code == 403
    assert forged.post("/api/clients", json={"name": "Real"}, headers=CSRF).status_code == 201


def test_repeated_failures_lock_the_account_temporarily(make_user):
    from app.main import app

    victim = make_user("lockme")
    c = new_client(app)
    for _ in range(5):
        assert c.post("/api/auth/login", json={"email": "lockme@example.com", "password": "bad-guess-000"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "lockme@example.com", "password": "another-long-pass1"})
    assert r.status_code == 429 and "Retry-After" in r.headers  # even the right password waits
    assert victim.get("/api/auth/me").status_code == 200  # an existing session is unaffected


# ------------------------------------------------------------------ authorization
def test_members_cannot_use_admin_endpoints(make_user):
    bob = make_user("bob")
    assert bob.get("/api/users").status_code == 403
    assert bob.post("/api/users", json={"name": "X", "email": "x@example.com", "password": "long-enough-pw1"}).status_code == 403
    me = bob.get("/api/auth/me").json()
    assert bob.patch(f"/api/users/{me['id']}", json={"role": "admin"}).status_code == 403  # no self-promotion
    assert bob.get("/api/auth/me").json()["role"] == "member"


def test_admin_manages_users(client, make_user):
    carol = make_user("carol")
    listing = client.get("/api/users").json()["items"]
    row = next(u for u in listing if u["email"] == "carol@example.com")
    assert row["role"] == "member"

    made = client.post("/api/users", json={"name": "Dan", "email": "dan@example.com", "password": "long-enough-pw1", "role": "member"})
    assert made.status_code == 201
    assert client.post("/api/users", json={"name": "Dan", "email": "dan@example.com", "password": "long-enough-pw1"}).status_code == 409
    dan = new_client(__import__("app.main", fromlist=["app"]).app, {"name": "Dan", "email": "dan@example.com", "password": "long-enough-pw1"})
    assert dan.get("/api/auth/me").status_code == 200

    # disabling signs the user out immediately and blocks new sign-ins
    assert client.patch(f"/api/users/{row['id']}", json={"is_active": False}).json()["is_active"] is False
    assert carol.get("/api/auth/me").status_code == 401
    r = new_client(__import__("app.main", fromlist=["app"]).app).post(
        "/api/auth/login", json={"email": "carol@example.com", "password": "another-long-pass1"})
    assert r.status_code == 403
    client.patch(f"/api/users/{row['id']}", json={"is_active": True})
    assert new_client(__import__("app.main", fromlist=["app"]).app).post(
        "/api/auth/login", json={"email": "carol@example.com", "password": "another-long-pass1"}).status_code == 200

    # promotion takes effect (and the old session is replaced)
    assert client.patch(f"/api/users/{row['id']}", json={"role": "admin"}).json()["role"] == "admin"
    assert client.patch(f"/api/users/{row['id']}", json={"role": "member"}).json()["role"] == "member"
    assert client.patch("/api/users/nope", json={"role": "member"}).status_code == 404
    assert client.patch(f"/api/users/{row['id']}", json={"role": "owner"}).status_code == 422


def test_the_last_administrator_cannot_be_removed(client):
    me = client.get("/api/auth/me").json()
    assert client.patch(f"/api/users/{me['id']}", json={"role": "member"}).status_code == 409
    assert client.patch(f"/api/users/{me['id']}", json={"is_active": False}).status_code == 409
    assert client.get("/api/auth/me").json()["role"] == "admin"


def test_admin_can_reset_a_password(client, make_user):
    from app.main import app

    make_user("erin")
    erin = next(u for u in client.get("/api/users").json()["items"] if u["email"] == "erin@example.com")
    assert client.post(f"/api/users/{erin['id']}/reset-password", json={"new_password": "short"}).status_code == 422
    assert client.post(f"/api/users/{erin['id']}/reset-password", json={"new_password": "brand-new-pass-9"}).status_code == 204
    c = new_client(app)
    assert c.post("/api/auth/login", json={"email": "erin@example.com", "password": "another-long-pass1"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "erin@example.com", "password": "brand-new-pass-9"}).status_code == 200


def test_changing_password_signs_out_other_sessions(make_user):
    from app.main import app

    first = make_user("frank")
    second = new_client(app)
    second.post("/api/auth/login", json={"email": "frank@example.com", "password": "another-long-pass1"})
    assert second.get("/api/auth/me").status_code == 200
    assert first.post("/api/auth/change-password", json={"current_password": "wrong", "new_password": "fresh-password-77"}).status_code == 403
    assert first.post("/api/auth/change-password", json={"current_password": "another-long-pass1", "new_password": "x"}).status_code == 422
    assert first.post("/api/auth/change-password", json={"current_password": "another-long-pass1", "new_password": "fresh-password-77"}).status_code == 200
    assert first.get("/api/auth/me").status_code == 200  # this browser stays signed in
    assert second.get("/api/auth/me").status_code == 401  # the other one does not


def test_profile_update(make_user):
    gina = make_user("gina")
    r = gina.patch("/api/auth/me", json={"name": "Gina Q", "email": "gina.q@example.com"})
    assert r.status_code == 200 and r.json()["email"] == "gina.q@example.com"
    assert gina.patch("/api/auth/me", json={"email": ADMIN["email"]}).status_code == 409


def test_expired_and_tampered_tokens_are_rejected(client):
    import jwt as pyjwt

    from app.auth.security import create_token
    from app.config import get_settings
    from app.main import app

    me = client.get("/api/auth/me").json()
    from fastapi.testclient import TestClient

    c = TestClient(app)
    good = create_token(me["id"], 0)
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {good}"}).status_code == 200
    expired = pyjwt.encode({"sub": me["id"], "tv": 0, "exp": 1}, get_settings().signing_key, algorithm="HS256")
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401
    forged = pyjwt.encode({"sub": me["id"], "tv": 0, "exp": 9999999999}, "not-the-secret", algorithm="HS256")
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    unsigned = pyjwt.encode({"sub": me["id"], "tv": 0, "exp": 9999999999}, "", algorithm="none")
    assert c.get("/api/auth/me", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401


# ------------------------------------------------------------------ data isolation
def test_clients_are_private_to_their_owner(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    mine = alice.post("/api/clients", json={"name": "Alice's Customer", "email": "cust@alice.test"}).json()
    assert bob.get(f"/api/clients/{mine['id']}").status_code == 404
    assert bob.patch(f"/api/clients/{mine['id']}", json={"name": "hijacked"}).status_code == 404
    assert bob.delete(f"/api/clients/{mine['id']}").status_code == 404
    assert all(i["id"] != mine["id"] for i in bob.get("/api/clients", params={"q": "alice"}).json()["items"])
    assert alice.get(f"/api/clients/{mine['id']}").json()["name"] == "Alice's Customer"
    assert alice.delete(f"/api/clients/{mine['id']}").status_code == 204


def test_price_book_is_private_to_its_owner(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    item = alice.post("/api/pricebook", json={"name": "Alice Secret Widget", "rate": "12.50", "currency": "USD", "unit": "each"}).json()
    iid = item["id"]
    assert bob.get(f"/api/pricebook/{iid}").status_code == 404
    assert bob.patch(f"/api/pricebook/{iid}", json={"name": "Alice Secret Widget", "rate": "0.01"}).status_code == 404
    assert bob.delete(f"/api/pricebook/{iid}").status_code == 404
    assert "Secret Widget" not in bob.get("/api/pricebook").text
    assert "Secret Widget" not in bob.get("/api/pricebook/export", params={"format": "json"}).text
    # duplicate detection must not leak other people's items either
    assert bob.post("/api/pricebook/check-duplicates", json={"name": "Alice Secret Widget"}).json() == []
    assert alice.post("/api/pricebook/check-duplicates", json={"name": "Alice Secret Widget"}).json()[0]["item_id"] == iid
    # bulk operations only touch your own rows
    assert bob.post("/api/pricebook/bulk-delete", json={"ids": [iid]}).json() == {"deleted": 0}
    assert bob.post("/api/pricebook/bulk-category", json={"ids": [iid], "category": "Pwned"}).json() == {"updated": 0}
    assert alice.get(f"/api/pricebook/{iid}").json()["category"] != "Pwned"
    # a commit can't "update" someone else's item, and can't link to their documents
    decision = {"data": {"name": "Bob widget", "rate": "1.00", "source_document_id": "someone-elses-doc"}, "action": "update", "target_id": iid}
    assert bob.post("/api/pricebook/commit", json={"decisions": [decision]}).json() == {"created": 1, "updated": 0, "skipped": 0}
    assert alice.get(f"/api/pricebook/{iid}").json()["name"] == "Alice Secret Widget"
    assert alice.get(f"/api/pricebook/{iid}").json()["rate"] == "12.50"
    alice.delete(f"/api/pricebook/{iid}")


def test_settings_are_per_user(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    s = alice.get("/api/settings").json()
    alice.put("/api/settings", json={**s, "date_order": "MDY", "llm_mode": "off"})
    assert alice.get("/api/settings").json()["date_order"] == "MDY"
    assert bob.get("/api/settings").json()["date_order"] == "DMY"
    assert bob.get("/api/settings").json()["llm_mode"] != "off"


def test_documents_are_private_to_their_owner(make_user):
    alice, bob = make_user("alice"), make_user("bob")
    with open(FIXTURES / "sample_invoice_inr.png", "rb") as fh:
        up = alice.post("/api/documents", files=[("files", ("alice-invoice.png", fh, "image/png"))])
    assert up.status_code == 201
    doc_id = up.json()["documents"][0]["id"]
    wait_for(alice, doc_id)
    d = alice.get(f"/api/documents/{doc_id}").json()
    page_url = d["pages"][0]["image_url"]
    item_id = d["extraction"]["line_items"][0]["id"]

    paths = [("GET", f"/api/documents/{doc_id}"), ("GET", f"/api/documents/{doc_id}/status"),
             ("GET", f"/api/documents/{doc_id}/audit"), ("GET", f"/api/documents/{doc_id}/source"),
             ("GET", f"/api/documents/{doc_id}/pages/1/tokens"), ("GET", page_url),
             ("GET", f"/api/documents/{doc_id}/pages/1/image?variant=original"),
             ("GET", f"/api/documents/{doc_id}/export?format=json"), ("GET", f"/api/documents/{doc_id}/export?format=pdf"),
             ("POST", f"/api/documents/{doc_id}/recalculate"), ("POST", f"/api/documents/{doc_id}/reprocess"),
             ("POST", f"/api/documents/{doc_id}/approve"), ("POST", f"/api/documents/{doc_id}/taxes"),
             ("POST", f"/api/documents/{doc_id}/line-items"), ("DELETE", f"/api/documents/{doc_id}/line-items/{item_id}"),
             ("PATCH", f"/api/documents/{doc_id}/extraction"), ("DELETE", f"/api/documents/{doc_id}")]
    for method, path in paths:
        body = {"updates": [], "verify": []} if method == "PATCH" else ({} if method == "POST" else None)  # valid bodies, so only access control can say no
        r = bob.request(method, path, json=body)
        assert r.status_code == 404, f"bob {method} {path} -> {r.status_code}"
    assert bob.post("/api/pricebook/stage", json={"document_id": doc_id}).status_code == 404

    assert doc_id not in bob.get("/api/documents").text and doc_id not in bob.get("/api/dashboard").text
    assert bob.get("/api/dashboard").json()["total_documents"] == 0
    assert bob.get("/api/line-items").json()["total"] == 0
    assert "alice-invoice" not in bob.get("/api/documents", params={"q": "alice"}).text
    # alice is unaffected, and even uploading the same file doesn't reveal her copy to bob
    assert alice.get(f"/api/documents/{doc_id}").status_code == 200
    assert alice.get(page_url).status_code == 200
    with open(FIXTURES / "sample_invoice_inr.png", "rb") as fh:
        again = bob.post("/api/documents", files=[("files", ("copy.png", fh, "image/png"))]).json()
    assert again["duplicates"] == {}
    wait_for(bob, again["documents"][0]["id"])
    assert alice.get("/api/dashboard").json()["total_documents"] >= 1


def test_the_system_page_and_options_need_a_session(anon, client):
    assert anon.get("/api/system").status_code == 401 and anon.get("/api/options").status_code == 401
    assert client.get("/api/system").status_code == 200 and client.get("/api/options").status_code == 200


def test_migration_adds_ownership_and_can_roll_back(tmp_path, monkeypatch):
    """0003 upgrades a pre-accounts database in place and downgrades cleanly."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect, text

    from app.config import BACKEND_DIR

    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0002")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO clients (id,name,source,created_at,updated_at) VALUES ('c1','Old','manual','2026-01-01','2026-01-01')"))
    command.upgrade(cfg, "0003")
    cols = {c["name"] for c in inspect(eng).get_columns("clients")}
    assert "owner_id" in cols and "users" in inspect(eng).get_table_names()
    with eng.begin() as c:
        assert c.execute(text("SELECT owner_id FROM clients WHERE id='c1'")).scalar() is None  # adopted by the first admin later
    command.downgrade(cfg, "0002")
    assert "owner_id" not in {c["name"] for c in inspect(eng).get_columns("clients")}
    eng.dispose()
