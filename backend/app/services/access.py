from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import (
    VERIFY_VERIFIED,
    AccessPermission,
    DoctorProfile,
    MedicalRecord,
    User,
    utcnow,
)
from ..security import membership_expired
from .audit import log_audit


def normalize_dt(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def active_permissions_for(db: Session, owner_user_id: str, family_profile_id: Optional[str] = None) -> list[AccessPermission]:
    q = db.query(AccessPermission).filter(
        AccessPermission.owner_user_id == owner_user_id,
        AccessPermission.status == "active",
    )
    if family_profile_id:
        q = q.filter(AccessPermission.family_profile_id == family_profile_id)
    else:
        q = q.filter(AccessPermission.family_profile_id.is_(None))
    perms = q.all()
    valid = []
    for p in perms:
        if membership_expired(p.expires_at):
            p.status = "expired"
            continue
        valid.append(p)
    return valid


def find_active_permission(
    db: Session, doctor_user_id: str, owner_user_id: str, family_profile_id: Optional[str] = None
) -> Optional[AccessPermission]:
    q = db.query(AccessPermission).filter(
        AccessPermission.owner_user_id == owner_user_id,
        AccessPermission.doctor_user_id == doctor_user_id,
        AccessPermission.status == "active",
    )
    if family_profile_id:
        q = q.filter(AccessPermission.family_profile_id == family_profile_id)
    else:
        q = q.filter(AccessPermission.family_profile_id.is_(None))
    for perm in q.all():
        if membership_expired(perm.expires_at):
            perm.status = "expired"
            continue
        return perm
    return None


def permission_allows_record(perm: AccessPermission, record: MedicalRecord) -> bool:
    if record.owner_user_id != perm.owner_user_id:
        return False
    if (record.family_profile_id or None) != (perm.family_profile_id or None):
        return False
    if perm.scope == "full_records":
        return True
    if perm.scope == "specific_records":
        return bool(perm.record_ids) and record.id in (perm.record_ids or [])
    return False


def require_verified_doctor(db: Session, doctor_user: User) -> DoctorProfile:
    profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == doctor_user.id).first()
    if not profile:
        raise HTTPException(status_code=403, detail="Complete your doctor profile before using clinical features.")
    if profile.verification_status != VERIFY_VERIFIED:
        raise HTTPException(
            status_code=403,
            detail="Your doctor credentials are pending verification. Clinical features are locked until an administrator verifies your account.",
        )
    return profile


def require_patient_access(
    db: Session,
    doctor_user: User,
    owner_user_id: str,
    *,
    family_profile_id: Optional[str] = None,
    action: str = "view_profile",
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    record: Optional[MedicalRecord] = None,
) -> AccessPermission:
    """Central doctor authorization check. Verifies doctor + active consent + record scope.

    Never trust IDs from the client: ownership, consent, expiry and scope are all re-checked here.
    """
    # Doctor must be verified to touch clinical data at all.
    try:
        require_verified_doctor(db, doctor_user)
    except HTTPException:
        log_audit(
            db, actor=doctor_user, action="access_denied", patient_owner_user_id=owner_user_id,
            resource_type=resource_type, resource_id=resource_id, detail="doctor not verified",
            ip_address=ip_address, user_agent=user_agent,
        )
        db.commit()
        raise

    perm = find_active_permission(db, doctor_user.id, owner_user_id, family_profile_id)
    if not perm:
        log_audit(
            db, actor=doctor_user, action="access_denied", patient_owner_user_id=owner_user_id,
            resource_type=resource_type, resource_id=resource_id,
            detail="no active patient consent" + (" for family profile" if family_profile_id else ""),
            ip_address=ip_address, user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(status_code=403, detail="You do not have active consent to access this patient's records.")

    if record is not None and not permission_allows_record(perm, record):
        log_audit(
            db, actor=doctor_user, action="access_denied", patient_owner_user_id=owner_user_id,
            permission_id=perm.id, resource_type=resource_type or "medical_record", resource_id=resource_id or record.id,
            detail="record outside granted scope", ip_address=ip_address, user_agent=user_agent,
        )
        db.commit()
        raise HTTPException(status_code=403, detail="This record is outside the scope the patient shared with you.")

    if record is None and resource_type == "medical_record" and resource_id:
        rec = db.get(MedicalRecord, resource_id)
        if rec and not permission_allows_record(perm, rec):
            log_audit(
                db, actor=doctor_user, action="access_denied", patient_owner_user_id=owner_user_id,
                permission_id=perm.id, resource_type="medical_record", resource_id=resource_id,
                detail="record outside granted scope", ip_address=ip_address, user_agent=user_agent,
            )
            db.commit()
            raise HTTPException(status_code=403, detail="This record is outside the scope the patient shared with you.")

    log_audit(
        db, actor=doctor_user, action=action, patient_owner_user_id=owner_user_id,
        permission_id=perm.id, resource_type=resource_type, resource_id=resource_id,
        ip_address=ip_address, user_agent=user_agent,
    )
    return perm


def add_client_context(request) -> dict:
    ip = None
    ua = None
    if request is not None:
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
    return {"ip_address": ip, "user_agent": ua}
