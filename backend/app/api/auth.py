"""Sign up, sign in, sign out, profile, and admin user management."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.auth.deps import CSRF_HEADER, get_current_user, require_admin
from app.auth.security import (
    COOKIE_NAME, burn_password_check, create_token, hash_password, login_throttle, needs_rehash, password_problem,
    verify_password,
)
from app.config import get_settings
from app.db import get_db
from app.models import AuditEvent, Client, Document, PriceBookItem, User, iso_utc

log = logging.getLogger("scanwise.auth")
router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
ROLES = ("admin", "member")


# --------------------------------------------------------------------------- helpers
def user_dict(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "is_active": u.is_active,
            "created_at": iso_utc(u.created_at), "last_login_at": iso_utc(u.last_login_at)}


def _clean_email(v: str) -> str:
    v = (v or "").strip().lower()
    if not v or len(v) > 255 or not EMAIL.match(v):
        raise ValueError("Enter a valid email address")
    return v


def _clean_name(v: str) -> str:
    v = re.sub(r"\s+", " ", v or "").strip()
    if not v:
        raise ValueError("Name is required")
    if len(v) > 120:
        raise ValueError("Name is too long (max 120 characters)")
    return v


def _check_password(pw: str) -> str:
    problem = password_problem(pw)
    if problem:
        raise HTTPException(422, problem)
    return pw


def _set_cookie(response: Response, user: User) -> str:
    s = get_settings()
    token = create_token(user.id, user.token_version)
    response.set_cookie(COOKIE_NAME, token, max_age=s.session_hours * 3600, httponly=True, samesite="lax",
                        secure=s.cookie_secure, path="/")
    return token


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="lax", secure=get_settings().cookie_secure)


def _csrf(request: Request) -> None:
    """Sign-in/up are unauthenticated, but still refuse forged cross-site posts (login CSRF)."""
    if request.headers.get(CSRF_HEADER, "").lower() != "xmlhttprequest" and not request.headers.get("authorization"):
        raise HTTPException(403, "Cross-site request blocked")


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _is_first_user(db: Session) -> bool:
    return (db.query(func.count(User.id)).scalar() or 0) == 0


def _admin_count(db: Session) -> int:
    return db.query(func.count(User.id)).filter(User.role == "admin", User.is_active.is_(True)).scalar() or 0


def _create_user(db: Session, email: str, name: str, password: str, role: str) -> User:
    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, name=name, password_hash=hash_password(password), role=role)
    db.add(user)
    db.flush()
    db.add(AuditEvent(entity_type="user", entity_id=user.id, action="created", detail=f"role: {role}"))
    return user


# --------------------------------------------------------------------------- schemas
class RegisterIn(BaseModel):
    name: str
    email: str
    password: str

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("email")
    @classmethod
    def _e(cls, v: str) -> str:
        return _clean_email(v)


class LoginIn(BaseModel):
    email: str
    password: str


class ProfilePatch(BaseModel):
    name: str | None = None
    email: str | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)

    @field_validator("email")
    @classmethod
    def _e(cls, v: str | None) -> str | None:
        return None if v is None else _clean_email(v)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


# --------------------------------------------------------------------------- public endpoints
@router.get("/config", summary="What the sign-in screens need to know (public)")
def auth_config(db: Session = Depends(get_db)):
    s = get_settings()
    first = _is_first_user(db)
    return {"first_user": first, "allow_registration": first or s.allow_registration, "min_password_length": s.min_password_length}


@router.post("/register", status_code=201, summary="Create an account (the first account becomes the administrator)")
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _csrf(request)
    s = get_settings()
    first = _is_first_user(db)
    if not first and not s.allow_registration:
        raise HTTPException(403, "Sign-up is disabled. Ask an administrator to create your account.")
    _check_password(body.password)
    user = _create_user(db, body.email, body.name, body.password, "admin" if first else "member")
    if first:
        # Adopt everything that existed before accounts did, so upgrading an install loses nothing.
        for model in (Document, PriceBookItem, Client):
            db.execute(update(model).where(model.owner_id.is_(None)).values(owner_id=user.id))
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    token = _set_cookie(response, user)
    return {"user": user_dict(user), "token": token}


@router.post("/login", summary="Sign in; sets the session cookie and also returns a bearer token for API clients")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _csrf(request)
    email = (body.email or "").strip().lower()
    key = f"{email}|{_client_ip(request)}"
    wait = login_throttle.retry_after(key)
    if wait:
        raise HTTPException(429, f"Too many failed attempts. Try again in {max(1, wait // 60)} minute(s).",
                            headers={"Retry-After": str(wait)})
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        burn_password_check(body.password)
        ok = False
    else:
        ok = verify_password(body.password, user.password_hash)
    if not ok or user is None:
        login_throttle.fail(key)
        raise HTTPException(401, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(403, "This account has been disabled. Contact an administrator.")
    login_throttle.reset(key)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    token = _set_cookie(response, user)
    return {"user": user_dict(user), "token": token}


@router.post("/logout", status_code=204, summary="Sign out of this browser")
def logout():
    resp = Response(status_code=204)
    _clear_cookie(resp)
    return resp


# --------------------------------------------------------------------------- the signed-in user
@router.get("/me", summary="The signed-in user")
def me(user: User = Depends(get_current_user)):
    return user_dict(user)


@router.patch("/me", summary="Update your name or email")
def update_me(body: ProfilePatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.email and body.email != user.email:
        if db.query(User.id).filter(User.email == body.email, User.id != user.id).first():
            raise HTTPException(409, "An account with this email already exists")
        user.email = body.email
    if body.name:
        user.name = body.name
    db.commit()
    return user_dict(user)


@router.post("/change-password", summary="Change your password (signs out your other sessions)")
def change_password(body: ChangePasswordIn, request: Request, response: Response,
                    user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    key = f"pw|{user.id}|{_client_ip(request)}"
    wait = login_throttle.retry_after(key)
    if wait:
        raise HTTPException(429, "Too many failed attempts. Try again later.", headers={"Retry-After": str(wait)})
    if not verify_password(body.current_password, user.password_hash):
        login_throttle.fail(key)
        raise HTTPException(403, "Current password is incorrect")
    login_throttle.reset(key)
    _check_password(body.new_password)
    user.password_hash = hash_password(body.new_password)
    user.token_version += 1  # every other session is signed out
    db.add(AuditEvent(entity_type="user", entity_id=user.id, action="password_changed"))
    db.commit()
    _set_cookie(response, user)
    return {"ok": True}


@router.post("/logout-everywhere", status_code=204, summary="Sign out of every browser and device")
def logout_everywhere(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.token_version += 1
    db.commit()
    resp = Response(status_code=204)
    _clear_cookie(resp)
    return resp


# --------------------------------------------------------------------------- administration
class UserCreate(BaseModel):
    name: str
    email: str
    password: str
    role: str = "member"

    @field_validator("name")
    @classmethod
    def _n(cls, v: str) -> str:
        return _clean_name(v)

    @field_validator("email")
    @classmethod
    def _e(cls, v: str) -> str:
        return _clean_email(v)

    @field_validator("role")
    @classmethod
    def _role(cls, v: str) -> str:
        if v not in ROLES:
            raise ValueError("role must be admin or member")
        return v


class UserPatch(BaseModel):
    name: str | None = None
    role: str | None = None
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v: str | None) -> str | None:
        return None if v is None else _clean_name(v)

    @field_validator("role")
    @classmethod
    def _r(cls, v: str | None) -> str | None:
        if v is not None and v not in ROLES:
            raise ValueError("role must be admin or member")
        return v


class PasswordReset(BaseModel):
    new_password: str


def _target(db: Session, user_id: str) -> User:
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    return u


@users_router.get("", summary="List users (admin)")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.query(User).order_by(User.created_at.asc()).all()
    counts = dict(db.query(Document.owner_id, func.count(Document.id)).group_by(Document.owner_id).all())
    return {"items": [{**user_dict(u), "document_count": counts.get(u.id, 0)} for u in rows]}


@users_router.post("", status_code=201, summary="Create a user (admin)")
def create_user(body: UserCreate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _check_password(body.password)
    u = _create_user(db, body.email, body.name, body.password, body.role)
    db.add(AuditEvent(entity_type="user", entity_id=u.id, action="created_by_admin", detail=admin.email))
    db.commit()
    return user_dict(u)


@users_router.patch("/{user_id}", summary="Change a user's name, role or access (admin)")
def patch_user(user_id: str, body: UserPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = _target(db, user_id)
    losing_admin = u.role == "admin" and u.is_active and (body.role == "member" or body.is_active is False)
    if losing_admin:
        if u.id == admin.id:
            raise HTTPException(409, "You can't remove your own administrator access or disable your own account")
        if _admin_count(db) <= 1:
            raise HTTPException(409, "At least one active administrator is required")
    changes = []
    if body.name is not None and body.name != u.name:
        u.name = body.name
        changes.append("name")
    if body.role is not None and body.role != u.role:
        u.role = body.role
        u.token_version += 1
        changes.append(f"role={body.role}")
    if body.is_active is not None and body.is_active != u.is_active:
        u.is_active = body.is_active
        u.token_version += 1
        changes.append("enabled" if body.is_active else "disabled")
    if changes:
        db.add(AuditEvent(entity_type="user", entity_id=u.id, action="updated_by_admin", detail=f"{admin.email}: {', '.join(changes)}"))
    db.commit()
    return user_dict(u)


@users_router.post("/{user_id}/reset-password", status_code=204, summary="Set a new password for a user (admin)")
def reset_password(user_id: str, body: PasswordReset, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = _target(db, user_id)
    _check_password(body.new_password)
    u.password_hash = hash_password(body.new_password)
    u.token_version += 1
    db.add(AuditEvent(entity_type="user", entity_id=u.id, action="password_reset_by_admin", detail=admin.email))
    db.commit()
    return Response(status_code=204)
