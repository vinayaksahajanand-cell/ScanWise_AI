"""FastAPI dependencies for the (single-user) request context.

ScanWise has no sign-in: every request runs as one built-in local user, who owns all data. That user is the
oldest active administrator if accounts already exist (so documents scanned before sign-in was removed stay
visible), otherwise a "Local user" is created on first use and adopts any ownerless data.

Writes must still carry ``X-Requested-With: XMLHttpRequest`` (the web app sends it on every call). Without a
login, that header is the only thing stopping another website open in your browser from posting to the API
(a cross-site page can't add a custom header without a CORS preflight, and CORS only allows our own origins).
"""

from __future__ import annotations

import secrets

from fastapi import Depends, HTTPException, Request
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Client, Document, PriceBookItem, User

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"
LOCAL_EMAIL = "local@scanwise.local"


def _csrf_ok(request: Request) -> bool:
    return request.headers.get(CSRF_HEADER, "").lower() == "xmlhttprequest"


def _find(db: Session) -> User | None:
    users = db.query(User).filter(User.is_active.is_(True)).order_by(User.created_at.asc()).all()
    return next((u for u in users if u.role == "admin"), users[0] if users else None)


def local_user(db: Session) -> User:
    user = _find(db)
    if user is not None:
        return user
    user = User(email=LOCAL_EMAIL, name="Local user", role="admin", password_hash="!" + secrets.token_hex(16))  # "!" never verifies
    db.add(user)
    try:
        db.flush()
        for model in (Document, PriceBookItem, Client):  # adopt anything that predates accounts
            db.execute(update(model).where(model.owner_id.is_(None)).values(owner_id=user.id))
        db.commit()
    except IntegrityError:  # two first requests raced; the other one created it
        db.rollback()
        user = _find(db)
        if user is None:
            raise
    return user


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    if request.method in UNSAFE_METHODS and not _csrf_ok(request):
        raise HTTPException(403, "Cross-site request blocked")
    return local_user(db)


def require_admin(user: User = Depends(get_current_user)) -> User:
    return user
