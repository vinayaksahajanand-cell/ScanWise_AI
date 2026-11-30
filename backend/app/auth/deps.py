"""FastAPI dependencies that authenticate requests and enforce roles.

Browsers authenticate with an httpOnly session cookie; scripts and API clients may send
``Authorization: Bearer <token>`` instead (the token comes from POST /api/auth/login).
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.security import COOKIE_NAME, decode_token
from app.db import get_db
from app.models import User

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_HEADER = "x-requested-with"


def _token_from(request: Request) -> tuple[str | None, bool]:
    """(token, came_from_cookie)"""
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer ") and auth[7:].strip():
        return auth[7:].strip(), False
    return request.cookies.get(COOKIE_NAME), True


def _csrf_ok(request: Request) -> bool:
    """CSRF defence in depth on top of SameSite=Lax cookies.

    A cookie-authenticated write must carry a custom header. A cross-site page can't add one without a CORS
    preflight, and the CORS policy only allows our own origins, so forged form posts and fetches are rejected.
    """
    return request.headers.get(CSRF_HEADER, "").lower() == "xmlhttprequest"


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token, from_cookie = _token_from(request)
    unauthorized = HTTPException(401, "Not signed in", headers={"WWW-Authenticate": "Bearer"})
    if not token:
        raise unauthorized
    decoded = decode_token(token)
    if decoded is None:
        raise unauthorized
    user = db.get(User, decoded[0])
    if user is None or not user.is_active or user.token_version != decoded[1]:
        raise unauthorized
    if from_cookie and request.method in UNSAFE_METHODS and not _csrf_ok(request):
        raise HTTPException(403, "Cross-site request blocked")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Administrator access required")
    return user
