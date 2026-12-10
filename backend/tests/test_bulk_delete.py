"""Deleting several documents at once: selected ids, or everything matching a filter."""

from __future__ import annotations

from app.db import SessionLocal
from app.models import Document, User


def _make(n: int, status: str = "ready", prefix: str = "bulk") -> list[str]:
    from app.auth.deps import local_user

    with SessionLocal() as db:
        owner = local_user(db).id
        docs = [Document(owner_id=owner, filename=f"{prefix}-{i}.png", status=status) for i in range(n)]
        db.add_all(docs)
        db.commit()
        return [d.id for d in docs]


def _exists(doc_id: str) -> bool:
    with SessionLocal() as db:
        return db.get(Document, doc_id) is not None


def test_delete_selected_ids(client):
    a, b, c = _make(3)
    r = client.post("/api/documents/bulk-delete", json={"ids": [a, b, "missing"]})
    assert r.status_code == 200 and r.json() == {"deleted": 2, "skipped": 0}
    assert not _exists(a) and not _exists(b) and _exists(c)


def test_delete_all_matching_a_filter_only(client):
    keep = _make(2, status="approved", prefix="keep")
    gone = _make(3, status="failed", prefix="gone")
    r = client.post("/api/documents/bulk-delete", json={"all": True, "status": "failed", "q": "gone-"})
    assert r.json()["deleted"] == 3
    assert not any(_exists(i) for i in gone) and all(_exists(i) for i in keep)


def test_documents_being_processed_are_skipped(client):
    (busy,) = _make(1, status="processing", prefix="busy")
    r = client.post("/api/documents/bulk-delete", json={"ids": [busy]})
    assert r.json() == {"deleted": 0, "skipped": 1} and _exists(busy)


def test_ambiguous_requests_are_rejected(client):
    assert client.post("/api/documents/bulk-delete", json={}).status_code == 422
    assert client.post("/api/documents/bulk-delete", json={"ids": ["x"], "all": True}).status_code == 422
    assert client.post("/api/documents/bulk-delete", json={"ids": []}).json() == {"deleted": 0, "skipped": 0}
