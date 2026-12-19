from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import (
    ROLE_DOCTOR,
    ROLE_PATIENT,
    VERIFY_PENDING,
    VERIFY_REJECTED,
    VERIFY_VERIFIED,
    DoctorProfile,
    PatientProfile,
    User,
    utcnow,
)
from ..schemas import DevLoginRequest
from ..security import (
    COOKIE_NAME,
    check_account_lock,
    create_access_token,
    create_oauth_state,
    decode_token,
    get_current_user,
    register_failed_login,
    reset_login_attempts,
)
from ..services.codes import generate_doctor_code, generate_patient_code
from ..services.ocr import ocr_status
from . import auth_helpers

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _ensure_profiles(db: Session, user: User) -> None:
    if user.role == ROLE_PATIENT:
        if not db.query(PatientProfile).filter(PatientProfile.user_id == user.id).first():
            db.add(PatientProfile(
                user_id=user.id, patient_code=generate_patient_code(db),
                full_name=user.name, photo_url=user.picture_url, onboarding_complete=False,
            ))
            db.flush()
    elif user.role == ROLE_DOCTOR:
        if not db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first():
            db.add(DoctorProfile(
                user_id=user.id, doctor_code=generate_doctor_code(db), full_name=user.name,
                photo_url=user.picture_url, contact_email=user.email, verification_status=VERIFY_PENDING,
                onboarding_complete=False,
            ))
            db.flush()


def _session_response(db: Session, user: User, status_code: int = 200) -> JSONResponse:
    _ensure_profiles(db, user)
    db.commit()
    token = create_access_token(user)
    payload = auth_helpers.user_payload(db, user)
    response = JSONResponse(status_code=status_code, content={"access_token": token, "token_type": "bearer", "user": payload})
    response.set_cookie(
        key=COOKIE_NAME, value=token, httponly=True, samesite="lax", max_age=settings.access_token_expire_minutes * 60,
        secure=settings.frontend_url.startswith("https://"),
    )
    return response


@router.get("/config")
def auth_config():
    from ..services import ai_providers

    ai = ai_providers.ai_status()
    return {
        "google_oauth_enabled": bool(settings.google_client_id and settings.google_client_secret),
        "dev_login_enabled": settings.allow_dev_login,
        "groq_enabled": bool(settings.groq_api_key),
        "gemini_enabled": bool(settings.gemini_api_key),
        "mock_llm_enabled": settings.mock_ai_enabled,
        "ai_mode": ai["ai_mode"],
        "ai_providers": ai,
        "idle_timeout_minutes": settings.idle_timeout_minutes,
        "max_upload_mb": settings.max_upload_mb,
        "ocr": ocr_status(),
    }


@router.post("/dev-login")
def dev_login(body: DevLoginRequest, db: Session = Depends(get_db)):
    """Local development / synthetic testing login. Disabled when ALLOW_DEV_LOGIN=false."""
    if not settings.allow_dev_login:
        raise HTTPException(status_code=403, detail="Dev login is disabled on this server.")
    email = body.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if user:
        check_account_lock(user)
        if user.role != body.role:
            register_failed_login(db, user)
            raise HTTPException(
                status_code=409,
                detail=f"This email is already registered as a {user.role}. Use a different email for the {body.role} role.",
            )
        if not user.is_active:
            register_failed_login(db, user)
            raise HTTPException(status_code=403, detail="This account is inactive.")
        if body.name and not user.name:
            user.name = body.name
        reset_login_attempts(user)
    else:
        user = User(email=email, name=body.name or email.split("@")[0].title(), role=body.role, is_active=True)
        db.add(user)
        db.flush()
        reset_login_attempts(user)
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)
    return _session_response(db, user)


@router.get("/google/start")
def google_start(role: str = "patient"):
    if not (settings.google_client_id and settings.google_client_secret):
        raise HTTPException(
            status_code=503,
            detail="Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or use dev login locally (ALLOW_DEV_LOGIN=true).",
        )
    if role not in (ROLE_PATIENT, ROLE_DOCTOR):
        role = ROLE_PATIENT
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": create_oauth_state(role),
        "access_type": "online",
        "prompt": "select_account",
    }
    return RedirectResponse("https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params))


@router.get("/google/callback")
def google_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: Session = Depends(get_db)):
    def fail(message: str):
        return RedirectResponse(f"{settings.frontend_url}/login?error={httpx.QueryParams({'m': message})['m']}")

    if error:
        return fail("Google sign-in was cancelled.")
    if not code or not state:
        return fail("Missing Google authorization response.")
    if not (settings.google_client_id and settings.google_client_secret):
        return fail("Google OAuth is not configured on the server.")
    try:
        state_data = decode_token(state, "oauth_state")
    except HTTPException:
        return fail("Sign-in session expired. Please try again.")
    role = state_data.get("role", ROLE_PATIENT)
    try:
        token_resp = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=20,
        )
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        info_resp = httpx.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=20,
        )
        info_resp.raise_for_status()
        info = info_resp.json()
    except Exception:
        return fail("Could not complete Google sign-in. Please try again.")

    email = (info.get("email") or "").lower().strip()
    if not email or not info.get("email_verified", False):
        return fail("Google account email is not verified.")
    user = db.query(User).filter(User.email == email).first()
    if user:
        try:
            check_account_lock(user)
        except HTTPException as exc:
            return fail(exc.detail)
        if user.role != role:
            register_failed_login(db, user)
            return fail(f"This email is registered as a {user.role}. Sign in through the {user.role} portal instead.")
        if not user.is_active:
            register_failed_login(db, user)
            return fail("This account is inactive.")
        user.google_sub = info.get("sub") or user.google_sub
        user.picture_url = info.get("picture") or user.picture_url
        user.name = user.name or info.get("name")
        reset_login_attempts(user)
    else:
        user = User(
            email=email, google_sub=info.get("sub"), name=info.get("name"), picture_url=info.get("picture"),
            role=role, is_active=True,
        )
        db.add(user)
        db.flush()
        reset_login_attempts(user)
    user.last_login_at = utcnow()
    db.commit()
    db.refresh(user)
    _ensure_profiles(db, user)
    db.commit()
    token = create_access_token(user)
    response = RedirectResponse(f"{settings.frontend_url}/auth/callback?token={token}")
    response.set_cookie(
        key=COOKIE_NAME, value=token, httponly=True, samesite="lax", max_age=settings.access_token_expire_minutes * 60,
        secure=settings.frontend_url.startswith("https://"),
    )
    return response


@router.post("/logout")
def logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(COOKIE_NAME)
    return response


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_profiles(db, user)
    db.commit()
    return auth_helpers.user_payload(db, user)
