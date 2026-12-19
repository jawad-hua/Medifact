import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import ROLE_DOCTOR, ROLE_PATIENT, User, utcnow

ALGORITHM = "HS256"
COOKIE_NAME = "medifact_session"


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.id,
        "role": user.role,
        "email": user.email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
        "typ": "access",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def decode_token(token: str, expected_type: str = "access") -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please sign in again.")
    except jwt.PyJWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session token.")
    if payload.get("typ") != expected_type:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type.")
    return payload


def create_oauth_state(role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "role": role if role in (ROLE_PATIENT, ROLE_DOCTOR) else ROLE_PATIENT,
        "nonce": secrets.token_urlsafe(16),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=10)).timestamp()),
        "typ": "oauth_state",
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def _extract_token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    cookie = request.cookies.get(COOKIE_NAME)
    return cookie or None


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def check_account_lock(user: User, now: Optional[datetime] = None) -> None:
    locked_until = _as_utc(user.locked_until)
    if locked_until and locked_until > (now or utcnow()):
        remaining = int((locked_until - (now or utcnow())).total_seconds() // 60) + 1
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Account temporarily locked after too many failed login attempts. Try again in about {remaining} minute(s).",
        )


def register_failed_login(db: Session, user: User, now: Optional[datetime] = None) -> int:
    now = now or utcnow()
    if user.locked_until and _as_utc(user.locked_until) <= now:
        user.locked_until = None
        user.failed_login_attempts = 0
    attempts = (user.failed_login_attempts or 0) + 1
    user.failed_login_attempts = attempts
    if attempts >= settings.max_failed_login_attempts:
        user.locked_until = now + timedelta(minutes=settings.lockout_minutes)
        user.failed_login_attempts = 0
    db.commit()
    return attempts


def reset_login_attempts(user: User) -> None:
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_activity_at = utcnow()


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _extract_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    payload = decode_token(token, "access")
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account not found or inactive.")
    now = utcnow()
    last_activity = _as_utc(user.last_activity_at)
    idle_limit = timedelta(minutes=max(1, settings.idle_timeout_minutes))
    if last_activity is not None and now - last_activity > idle_limit:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity. Please sign in again.",
        )
    if last_activity is None or (now - last_activity).total_seconds() > 60:
        user.last_activity_at = now
        db.commit()
    return user


def require_patient(user: User = Depends(get_current_user)) -> User:
    if user.role != ROLE_PATIENT:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Patient account required.")
    return user


def require_doctor(user: User = Depends(get_current_user)) -> User:
    if user.role != ROLE_DOCTOR:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Doctor account required.")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator account required.")
    return user


def iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def membership_expired(expires_at: Optional[datetime]) -> bool:
    if expires_at is None:
        return False
    exp = expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    return exp <= utcnow()
