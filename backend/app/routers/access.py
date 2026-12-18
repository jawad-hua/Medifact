from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import (
    VERIFY_VERIFIED,
    AccessAuditLog,
    AccessPermission,
    DoctorProfile,
    FamilyProfile,
    QRAccessToken,
    User,
    utcnow,
)
from ..schemas import AccessGrantRequest, GrantUpdateRequest, QRCreateRequest, QRRedeemRequest
from ..security import generate_opaque_token, hash_token, iso, require_doctor, require_patient
from ..services.access import add_client_context, require_verified_doctor
from ..services.audit import log_audit, notify
from ..services.patient_data import get_owned_family
from ..services.qr import make_qr_png_data_uri

router = APIRouter(prefix="/api/patient/access", tags=["access"])
doctor_router = APIRouter(prefix="/api/access", tags=["access"])


def _norm(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _effective_status(p: AccessPermission) -> str:
    if p.status == "active" and p.expires_at and _norm(p.expires_at) <= utcnow():
        return "expired"
    return p.status


def _doctor_for_permission(db: Session, p: AccessPermission) -> Optional[DoctorProfile]:
    if p.doctor_profile_id:
        d = db.get(DoctorProfile, p.doctor_profile_id)
        if d:
            return d
    return db.query(DoctorProfile).filter(DoctorProfile.user_id == p.doctor_user_id).first()


def _permission_dict(db: Session, p: AccessPermission, include_patient: bool = False) -> dict:
    d = _doctor_for_permission(db, p)
    owner = db.get(User, p.owner_user_id)
    fam = db.get(FamilyProfile, p.family_profile_id) if p.family_profile_id else None
    out = {
        "id": p.id, "owner_user_id": p.owner_user_id, "family_profile_id": p.family_profile_id,
        "family_member": {"id": fam.id, "full_name": fam.full_name, "relation": fam.relation} if fam else None,
        "doctor_user_id": p.doctor_user_id,
        "doctor": {
            "id": d.id if d else None, "doctor_code": d.doctor_code if d else None,
            "full_name": d.full_name if d else None, "specialty": d.specialty if d else None,
            "qualification": d.qualification if d else None, "clinic_name": d.clinic_name if d else None,
            "pmdc_number": d.pmdc_number if d else None, "photo_url": d.photo_url if d else None,
        },
        "scope": p.scope, "record_ids": p.record_ids or [], "grant_reason": p.grant_reason,
        "granted_via": p.granted_via, "granted_at": iso(p.granted_at), "expires_at": iso(p.expires_at),
        "revoked_at": iso(p.revoked_at), "status": _effective_status(p),
    }
    if include_patient:
        if fam:
            out["patient_label"] = f"{fam.full_name} ({fam.relation})"
            out["patient_code"] = fam.member_code
        else:
            pp = None
            if owner:
                from ..models import PatientProfile
                pp = db.query(PatientProfile).filter(PatientProfile.user_id == owner.id).first()
            out["patient_label"] = (pp.full_name if pp and pp.full_name else (owner.name if owner else None)) or "Patient"
            out["patient_code"] = pp.patient_code if pp else None
    return out


def _find_doctor(db: Session, body: AccessGrantRequest) -> DoctorProfile:
    d = None
    if body.doctor_code:
        d = db.query(DoctorProfile).filter(DoctorProfile.doctor_code == body.doctor_code.strip().upper()).first()
    elif body.pmdc_number:
        d = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == body.pmdc_number.strip().upper()).first()
    elif body.doctor_email:
        u = db.query(User).filter(User.email == body.doctor_email.lower().strip(), User.role == "doctor").first()
        if u:
            d = db.query(DoctorProfile).filter(DoctorProfile.user_id == u.id).first()
    if not d:
        raise HTTPException(status_code=404, detail="No doctor account matches the supplied doctor code, PMDC number or email.")
    if d.verification_status != VERIFY_VERIFIED:
        raise HTTPException(status_code=400, detail="This doctor is not verified yet. Records can only be shared with verified doctors.")
    return d


def _validate_shared_records(db: Session, user: User, scope: str, record_ids: Optional[list[str]], family_profile_id: Optional[str]) -> Optional[list[str]]:
    if scope != "specific_records":
        return None
    if not record_ids:
        raise HTTPException(status_code=400, detail="Select at least one record to share when using selected-records scope.")
    from ..models import MedicalRecord
    cleaned = []
    for rid in dict.fromkeys(record_ids):
        rec = db.get(MedicalRecord, rid)
        if not rec or rec.is_deleted or rec.owner_user_id != user.id:
            raise HTTPException(status_code=400, detail="One or more selected records do not belong to your account.")
        if (rec.family_profile_id or None) != (family_profile_id or None):
            raise HTTPException(status_code=400, detail="Selected records must belong to the same patient profile as the grant.")
        cleaned.append(rec.id)
    if not cleaned:
        raise HTTPException(status_code=400, detail="Select at least one record to share.")
    return cleaned


@router.get("")
def list_grants(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rows = db.query(AccessPermission).filter(AccessPermission.owner_user_id == user.id).order_by(
        AccessPermission.granted_at.desc()).all()
    items = [_permission_dict(db, p) for p in rows]
    active = sum(1 for i in items if i["status"] == "active")
    return {"items": items, "active_count": active}


@router.get("/doctors")
def list_verified_doctors(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rows = db.query(DoctorProfile).filter(DoctorProfile.verification_status == VERIFY_VERIFIED).order_by(
        DoctorProfile.full_name.asc()).all()
    return {"items": [
        {"id": d.id, "doctor_code": d.doctor_code, "full_name": d.full_name, "specialty": d.specialty,
         "qualification": d.qualification, "clinic_name": d.clinic_name, "clinic_address": d.clinic_address,
         "consultation_hours": d.consultation_hours, "pmdc_number": d.pmdc_number}
        for d in rows
    ]}


@router.post("/grant")
def grant_access(body: AccessGrantRequest, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    if body.family_profile_id:
        get_owned_family(db, user.id, body.family_profile_id)
    doctor = _find_doctor(db, body)
    record_ids = _validate_shared_records(db, user, body.scope, body.record_ids, body.family_profile_id)
    expires = _norm(body.expires_at)
    if expires and expires <= utcnow():
        raise HTTPException(status_code=400, detail="Access expiry must be in the future.")
    now = utcnow()
    existing = db.query(AccessPermission).filter(
        AccessPermission.owner_user_id == user.id, AccessPermission.doctor_user_id == doctor.user_id,
        AccessPermission.family_profile_id == body.family_profile_id if body.family_profile_id else AccessPermission.family_profile_id.is_(None),
        AccessPermission.status == "active",
    ).first()
    if existing and not (existing.expires_at and _norm(existing.expires_at) <= now):
        existing.scope = body.scope
        existing.record_ids = record_ids
        existing.expires_at = expires
        existing.grant_reason = body.reason
        existing.granted_via = "manual"
        perm = existing
        action = "permission_updated"
    else:
        perm = AccessPermission(
            owner_user_id=user.id, family_profile_id=body.family_profile_id, doctor_user_id=doctor.user_id,
            doctor_profile_id=doctor.id, scope=body.scope, record_ids=record_ids, grant_reason=body.reason,
            granted_via="manual", expires_at=expires, status="active", created_by_user_id=user.id,
        )
        db.add(perm)
        db.flush()
        action = "permission_granted"
    log_audit(db, actor=user, action=action, patient_owner_user_id=user.id, permission_id=perm.id,
              resource_type="access_permission", resource_id=perm.id,
              detail=f"doctor={doctor.id}; scope={body.scope}; records={len(record_ids) if record_ids else 'all'}; expires={iso(expires)}",
              **add_client_context(request))
    notify(db, doctor.user_id, "A patient shared medical records with you",
           f"Access granted ({body.scope.replace('_', ' ')}). Review the patient under My Patients.", kind="access",
           link=f"/doctor/patients/{user.id}{'?family_profile_id=' + body.family_profile_id if body.family_profile_id else ''}")
    db.commit()
    db.refresh(perm)
    return _permission_dict(db, perm)


@router.patch("/{permission_id}")
def update_grant(permission_id: str, body: GrantUpdateRequest, request: Request,
                 user: User = Depends(require_patient), db: Session = Depends(get_db)):
    perm = db.get(AccessPermission, permission_id)
    if not perm or perm.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Permission not found.")
    if _effective_status(perm) != "active":
        raise HTTPException(status_code=409, detail="This permission is no longer active.")
    new_scope = body.scope or perm.scope
    new_ids = body.record_ids if body.record_ids is not None else (perm.record_ids or [])
    if new_scope == "specific_records":
        new_ids = _validate_shared_records(db, user, new_scope, new_ids, perm.family_profile_id)
    else:
        new_ids = None
    perm.scope = new_scope
    perm.record_ids = new_ids
    if body.expires_at is not None:
        exp = _norm(body.expires_at)
        if exp <= utcnow():
            raise HTTPException(status_code=400, detail="Access expiry must be in the future.")
        perm.expires_at = exp
    log_audit(db, actor=user, action="permission_updated", patient_owner_user_id=user.id, permission_id=perm.id,
              resource_type="access_permission", resource_id=perm.id, detail=f"scope={perm.scope}",
              **add_client_context(request))
    db.commit()
    db.refresh(perm)
    return _permission_dict(db, perm)


@router.post("/{permission_id}/revoke")
def revoke_grant(permission_id: str, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    perm = db.get(AccessPermission, permission_id)
    if not perm or perm.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Permission not found.")
    if perm.status == "revoked":
        return _permission_dict(db, perm)
    perm.status = "revoked"
    perm.revoked_at = utcnow()
    perm.revoked_by_user_id = user.id
    log_audit(db, actor=user, action="permission_revoked", patient_owner_user_id=user.id, permission_id=perm.id,
              resource_type="access_permission", resource_id=perm.id, **add_client_context(request))
    notify(db, perm.doctor_user_id, "Patient revoked record access",
           "You no longer have access to this patient's shared medical records.", kind="access", link="/doctor/patients")
    db.commit()
    db.refresh(perm)
    return _permission_dict(db, perm)


@router.get("/audit")
def access_audit(limit: int = Query(200, ge=1, le=500), permission_id: Optional[str] = None,
                 user: User = Depends(require_patient), db: Session = Depends(get_db)):
    q = db.query(AccessAuditLog).filter(AccessAuditLog.patient_owner_user_id == user.id)
    if permission_id:
        q = q.filter(AccessAuditLog.permission_id == permission_id)
    rows = q.order_by(AccessAuditLog.created_at.desc()).limit(limit).all()
    doctor_cache: dict[str, str] = {}
    items = []
    for r in rows:
        label = "System"
        if r.actor_user_id == user.id:
            label = "You"
        elif r.actor_user_id:
            if r.actor_user_id not in doctor_cache:
                d = db.query(DoctorProfile).filter(DoctorProfile.user_id == r.actor_user_id).first()
                doctor_cache[r.actor_user_id] = (d.full_name if d else "Clinician/User")
            label = doctor_cache[r.actor_user_id] or "Clinician/User"
        items.append({
            "id": r.id, "action": r.action, "actor_role": r.actor_role, "actor_label": label,
            "permission_id": r.permission_id, "resource_type": r.resource_type, "resource_id": r.resource_id,
            "detail": r.detail, "created_at": iso(r.created_at),
        })
    return {"items": items}


# ------------------------------------------------------------------ QR sharing (short-lived, revocable)
@router.post("/qr")
def create_qr(body: QRCreateRequest, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    if body.family_profile_id:
        get_owned_family(db, user.id, body.family_profile_id)
    record_ids = _validate_shared_records(db, user, body.scope, body.record_ids, body.family_profile_id)
    token = generate_opaque_token(24)
    now = utcnow()
    qr = QRAccessToken(
        owner_user_id=user.id, family_profile_id=body.family_profile_id, token_hash=hash_token(token),
        token_prefix=token[:6], scope=body.scope, record_ids=record_ids, permission_minutes=body.permission_minutes,
        expires_at=now + timedelta(minutes=body.expires_in_minutes), max_uses=body.max_uses, used_count=0,
    )
    db.add(qr)
    db.flush()
    log_audit(db, actor=user, action="qr_created", patient_owner_user_id=user.id, resource_type="qr_token",
              resource_id=qr.id, detail=f"scope={body.scope}; expires_in={body.expires_in_minutes}m; max_uses={body.max_uses}",
              **add_client_context(request))
    db.commit()
    redeem_url = f"{settings.frontend_url}/access/qr?token={token}"
    return {
        "id": qr.id, "token": token, "token_prefix": qr.token_prefix, "qr_data_uri": make_qr_png_data_uri(redeem_url),
        "redeem_url": redeem_url, "scope": qr.scope, "record_ids": qr.record_ids or [],
        "expires_at": iso(qr.expires_at), "permission_minutes": qr.permission_minutes, "max_uses": qr.max_uses,
        "note": "The QR code contains only a short-lived random token - no medical data. It must be redeemed by a verified doctor "
                "after signing in, and you can revoke it at any time. The resulting doctor access expires automatically.",
    }


@router.get("/qr")
def list_qr(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rows = db.query(QRAccessToken).filter(QRAccessToken.owner_user_id == user.id).order_by(QRAccessToken.created_at.desc()).limit(50).all()
    now = utcnow()
    out = []
    for q in rows:
        status = "revoked" if q.revoked_at else "used" if q.used_count >= q.max_uses else "expired" if _norm(q.expires_at) <= now else "active"
        out.append({
            "id": q.id, "token_prefix": q.token_prefix, "scope": q.scope, "record_ids": q.record_ids or [],
            "expires_at": iso(q.expires_at), "max_uses": q.max_uses, "used_count": q.used_count,
            "revoked_at": iso(q.revoked_at), "status": status, "created_at": iso(q.created_at),
            "family_profile_id": q.family_profile_id,
        })
    return {"items": out}


@router.post("/qr/{qr_id}/revoke")
def revoke_qr(qr_id: str, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    q = db.get(QRAccessToken, qr_id)
    if not q or q.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="QR token not found.")
    if not q.revoked_at:
        q.revoked_at = utcnow()
        log_audit(db, actor=user, action="qr_revoked", patient_owner_user_id=user.id, resource_type="qr_token", resource_id=q.id,
                  **add_client_context(request))
    db.commit()
    return {"ok": True}


@doctor_router.post("/qr/redeem")
def redeem_qr(body: QRRedeemRequest, request: Request, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = require_verified_doctor(db, user)
    token = (body.token or "").strip()
    if not token:
        raise HTTPException(status_code=400, detail="Missing QR token.")
    qr = db.query(QRAccessToken).filter(QRAccessToken.token_hash == hash_token(token)).first()
    now = utcnow()
    if not qr:
        raise HTTPException(status_code=404, detail="Invalid or expired QR code.")
    if qr.revoked_at:
        raise HTTPException(status_code=410, detail="This QR code has been revoked by the patient.")
    if _norm(qr.expires_at) <= now:
        raise HTTPException(status_code=410, detail="This QR code has expired.")
    if qr.used_count >= qr.max_uses:
        raise HTTPException(status_code=410, detail="This QR code has already been used the maximum number of times.")
    owner = db.get(User, qr.owner_user_id)
    if not owner or owner.role != "patient":
        raise HTTPException(status_code=404, detail="Invalid QR code.")
    if qr.family_profile_id:
        get_owned_family(db, owner.id, qr.family_profile_id)
    record_ids = qr.record_ids or []
    if qr.scope == "specific_records":
        from ..models import MedicalRecord
        valid = []
        for rid in record_ids:
            rec = db.get(MedicalRecord, rid)
            if rec and not rec.is_deleted and rec.owner_user_id == owner.id and (rec.family_profile_id or None) == (qr.family_profile_id or None):
                valid.append(rec.id)
        if not valid:
            raise HTTPException(status_code=410, detail="The records shared through this QR code are no longer available.")
        record_ids = valid

    expires = now + timedelta(minutes=qr.permission_minutes)
    existing = db.query(AccessPermission).filter(
        AccessPermission.owner_user_id == owner.id, AccessPermission.doctor_user_id == user.id,
        AccessPermission.status == "active",
        AccessPermission.family_profile_id == qr.family_profile_id if qr.family_profile_id else AccessPermission.family_profile_id.is_(None),
    ).first()
    if existing and not (existing.expires_at and _norm(existing.expires_at) <= now):
        perm = existing
        if qr.scope == "full_records":
            perm.scope = "full_records"
            perm.record_ids = None
        elif perm.scope == "specific_records":
            perm.record_ids = sorted(set(perm.record_ids or []) | set(record_ids))
        perm.expires_at = max(_norm(perm.expires_at) or expires, expires)
        perm.granted_via = "qr"
    else:
        perm = AccessPermission(
            owner_user_id=owner.id, family_profile_id=qr.family_profile_id, doctor_user_id=user.id,
            doctor_profile_id=d.id, scope=qr.scope, record_ids=record_ids if qr.scope == "specific_records" else None,
            grant_reason="QR code sharing (short-lived)", granted_via="qr", expires_at=expires,
            status="active", created_by_user_id=owner.id,
        )
        db.add(perm)
        db.flush()
    qr.used_count += 1
    log_audit(db, actor=user, action="qr_redeemed", patient_owner_user_id=owner.id, permission_id=perm.id,
              resource_type="qr_token", resource_id=qr.id, detail=f"doctor={d.id}; scope={perm.scope}",
              **add_client_context(request))
    log_audit(db, actor=user, action="permission_granted", patient_owner_user_id=owner.id, permission_id=perm.id,
              resource_type="access_permission", resource_id=perm.id, detail="via QR code; short-lived",
              **add_client_context(request))
    notify(db, owner.id, f"{d.full_name or 'A doctor'} accessed your records via QR code",
           f"Access is limited to {perm.scope.replace('_', ' ')} and expires at {iso(perm.expires_at)}. You can revoke it under Doctor Access.",
           kind="access", link="/patient/doctor-access")
    db.commit()
    db.refresh(perm)
    return _permission_dict(db, perm, include_patient=True)
