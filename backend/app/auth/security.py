"""Password hashing, session tokens and sign-in throttling. No secrets are ever logged or returned."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import jwt

from app.config import get_settings

# --------------------------------------------------------------------------- passwords
# scrypt from the standard library (memory-hard, no extra dependency). The parameters are stored in
# each hash, so they can be raised later and old hashes still verify (and get upgraded on sign-in).
_N, _R, _P = 2**15, 8, 1
_MAXMEM = 64 * 1024 * 1024


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode("ascii")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, maxmem=_MAXMEM, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, dk = stored.split("$")
        if scheme != "scrypt":
            return False
        want = base64.b64decode(dk)
        got = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             maxmem=_MAXMEM * 4, dklen=len(want))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got, want)


def needs_rehash(stored: str) -> bool:
    try:
        _, n, r, p, *_ = stored.split("$")
        return (int(n), int(r), int(p)) != (_N, _R, _P)
    except ValueError:
        return True


_DUMMY_HASH = hash_password("scanwise-timing-equaliser")


def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so an unknown email can't be told apart by response time."""
    verify_password(password, _DUMMY_HASH)


def password_problem(password: str) -> str | None:
    """Return a reason the password is unacceptable, or None."""
    n = get_settings().min_password_length
    if len(password) < n:
        return f"Password must be at least {n} characters"
    if len(password) > 128:
        return "Password must be at most 128 characters"
    if password.strip() == "":
        return "Password can't be blank"
    if password.lower() in {"password", "password1", "12345678", "123456789", "qwertyui", "iloveyou", "11111111"}:
        return "That password is too common"
    return None


# --------------------------------------------------------------------------- session tokens
ALGORITHM = "HS256"
COOKIE_NAME = "scanwise_session"


def create_token(user_id: str, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": user_id, "tv": token_version, "iat": now, "exp": now + timedelta(hours=s.session_hours)},
        s.signing_key, algorithm=ALGORITHM,
    )


def decode_token(token: str) -> tuple[str, int] | None:
    """Return (user_id, token_version) for a valid, unexpired token; otherwise None."""
    try:
        data = jwt.decode(token, get_settings().signing_key, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
        return str(data["sub"]), int(data.get("tv", 0))
    except (jwt.PyJWTError, ValueError, TypeError):
        return None


# --------------------------------------------------------------------------- sign-in throttle
class LoginThrottle:
    """In-memory failed-attempt counter per (email, ip). Fine for one process; use Redis behind several."""

    def __init__(self) -> None:
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        window = get_settings().login_lock_minutes * 60
        hits = [t for t in self._fails.get(key, []) if now - t < window]
        if hits:
            self._fails[key] = hits
        else:
            self._fails.pop(key, None)
        return hits

    def retry_after(self, key: str) -> int:
        """Seconds the caller must wait, or 0 if sign-in is allowed."""
        s = get_settings()
        now = time.monotonic()
        with self._lock:
            hits = self._recent(key, now)
            if len(hits) >= s.login_max_attempts:
                return max(1, int(s.login_lock_minutes * 60 - (now - hits[0])))
        return 0

    def fail(self, key: str) -> None:
        with self._lock:
            self._recent(key, time.monotonic())
            self._fails.setdefault(key, []).append(time.monotonic())
            if len(self._fails) > 10_000:  # bound memory under a spray of random emails
                self._fails.pop(next(iter(self._fails)))

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._fails.clear()


login_throttle = LoginThrottle()
