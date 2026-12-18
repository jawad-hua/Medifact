import secrets

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import VERIFY_PENDING, VERIFY_REJECTED, VERIFY_VERIFIED, DoctorProfile, DoctorVerification, User, utcnow
from ..schemas import DoctorReviewRequest
from ..services.audit import notify
from .auth_helpers import doctor_profile_dict

router = APIRouter(prefix="/api/admin", tags=["admin"])


def require_admin_key(x_admin_key: str | None = Header(default=None)):
    """Development-friendly admin gate using a shared secret header.

    In production, put this behind SSO/reverse-proxy auth; the admin role is not
    self-assignable through registration.
    """
    if not x_admin_key or not secrets.compare_digest(x_admin_key, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="Invalid admin key.")
    return True


@router.get("/doctors")
def list_doctors(status: str | None = None, _: bool = Depends(require_admin_key), db: Session = Depends(get_db)):
    q = db.query(DoctorProfile)
    if status in (VERIFY_PENDING, VERIFY_VERIFIED, VERIFY_REJECTED):
        q = q.filter(DoctorProfile.verification_status == status)
    out = []
    for d in q.order_by(DoctorProfile.created_at.desc()).all():
        user = db.get(User, d.user_id)
        item = doctor_profile_dict(d)
        item["email"] = user.email if user else None
        out.append(item)
    return {"items": out}


@router.post("/doctors/{doctor_id}/review")
def review_doctor(doctor_id: str, body: DoctorReviewRequest, _: bool = Depends(require_admin_key), db: Session = Depends(get_db)):
    doctor = db.get(DoctorProfile, doctor_id)
    if not doctor:
        raise HTTPException(status_code=404, detail="Doctor profile not found.")
    hospital = getattr(settings, "hospital_admin_label", "MediFact Admin")
    doctor.verification_status = body.status
    doctor.verification_notes = body.notes
    doctor.reviewed_at = utcnow()
    doctor.reviewed_by = hospital
    if body.status == VERIFY_VERIFIED:
        doctor.onboarding_complete = True
    db.add(DoctorVerification(
        doctor_id=doctor.id, action="approved" if body.status == VERIFY_VERIFIED else "rejected",
        status=body.status, notes=body.notes, performed_by=hospital,
    ))
    if body.status == VERIFY_VERIFIED:
        notify(
            db, doctor.user_id, "Your doctor account is verified",
            "Your PMDC credentials have been reviewed. Clinical features are now unlocked.",
            kind="verification", link="/doctor/overview",
        )
    else:
        notify(
            db, doctor.user_id, "Doctor verification was not approved",
            (body.notes or "Please review your submitted credentials and resubmit.") + " Clinical features remain locked.",
            kind="verification", link="/doctor/profile",
        )
    db.commit()
    return doctor_profile_dict(doctor)
