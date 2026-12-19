import hashlib
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    RECORD_CATEGORIES,
    VERIFY_PENDING,
    VERIFY_REJECTED,
    VERIFY_VERIFIED,
    AccessAuditLog,
    AccessPermission,
    Allergy,
    Appointment,
    Consultation,
    ConsultationNote,
    DoctorInvitation,
    DoctorProfile,
    DoctorVerification,
    FamilyProfile,
    LaboratoryReport,
    MedicalCondition,
    MedicalDocument,
    MedicalRecord,
    Medication,
    Notification,
    PatientProfile,
    Prescription,
    PrescriptionItem,
    User,
    utcnow,
)
from ..schemas import (
    AppointmentCreateRequest,
    AppointmentStatusUpdate,
    ConsultationCreate,
    ConsultationNoteCreate,
    ConsultationUpdate,
    DoctorOnboardingRequest,
    DoctorProfileUpdate,
    InvitationCreateRequest,
    PrescriptionCreateRequest,
    PrescriptionItemIn,
    PrescriptionSignRequest,
)
from ..security import get_current_user, iso, require_doctor
from ..services.access import active_permissions_for, add_client_context, find_active_permission, require_patient_access, require_verified_doctor
from ..services.agents import build_doctor_brief, run_document_pipeline
from ..services.audit import log_audit, notify
from ..services.codes import generate_invite_code, generate_prescription_code, generate_record_code
from ..services.extractors import parse_date_flexible
from ..services.medications import today_iso
from ..services.ocr import extract_text_from_file
from ..services.patient_data import collect_patient_context, get_owned_family
from ..services.pdf import build_prescription_pdf, build_summary_pdf
from ..services.storage import read_upload, safe_filename, storage
from .auth_helpers import doctor_profile_dict, patient_profile_dict
from .patient import (
    CATEGORY_LABELS,
    STATUS_LABELS,
    build_timeline,
    lab_report_dict,
    prescription_dict,
    record_detail,
    record_summary,
)

router = APIRouter(prefix="/api/doctor", tags=["doctor"])
public_router = APIRouter(prefix="/api", tags=["doctor-prescriptions"])
public_router_alt = APIRouter(prefix="/api/prescriptions", tags=["prescriptions"])


# ------------------------------------------------------------------ helpers
def _get_doctor(db: Session, user: User) -> DoctorProfile:
    d = db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first()
    if not d:
        raise HTTPException(status_code=409, detail="Doctor profile not initialised. Please sign in again.")
    return d


def _verified(db: Session, user: User) -> DoctorProfile:
    return require_verified_doctor(db, user)


def _require_doctor_onboarded(db: Session, user: User) -> DoctorProfile:
    d = _get_doctor(db, user)
    if not d.onboarding_complete:
        raise HTTPException(status_code=409, detail="Complete your doctor profile and submit it for verification first.")
    return d


def _validate_date(value: Optional[str], field: str = "date") -> Optional[str]:
    if value is None or str(value).strip() == "":
        return None
    parsed = parse_date_flexible(value)
    if not parsed:
        raise HTTPException(status_code=400, detail=f"Invalid {field}. Use YYYY-MM-DD format.")
    return parsed


def _patient_exists(db: Session, patient_id: str, family_profile_id: Optional[str] = None) -> User:
    p = db.get(User, patient_id)
    if not p or p.role != "patient":
        raise HTTPException(status_code=404, detail="Patient not found.")
    if family_profile_id:
        get_owned_family(db, patient_id, family_profile_id)
    return p


def _consult_dict(db: Session, c: Consultation) -> dict:
    patient_user = db.get(User, c.owner_user_id)
    notes = db.query(ConsultationNote).filter(ConsultationNote.consultation_id == c.id).order_by(ConsultationNote.created_at.asc()).all()
    fam = db.get(FamilyProfile, c.family_profile_id) if c.family_profile_id else None
    rx = db.query(Prescription).filter(Prescription.consultation_id == c.id).order_by(Prescription.created_at.desc()).all()
    return {
        "id": c.id, "owner_user_id": c.owner_user_id, "family_profile_id": c.family_profile_id,
        "patient_label": (fam.full_name + f" ({fam.relation})") if fam else (patient_user.name if patient_user else "Patient"),
        "patient_profile_id": c.patient_profile_id, "doctor_user_id": c.doctor_user_id,
        "doctor_name": c.doctor_name, "consultation_date": c.consultation_date,
        "chief_complaint": c.chief_complaint, "relevant_history": c.relevant_history,
        "examination_notes": c.examination_notes, "assessment": c.assessment,
        "follow_up_instructions": c.follow_up_instructions, "follow_up_date": c.follow_up_date,
        "status": c.status, "created_at": iso(c.created_at), "updated_at": iso(c.updated_at),
        "notes": [{"id": n.id, "section": n.section, "content": n.content, "created_at": iso(n.created_at),
                   "author_user_id": n.author_user_id} for n in notes],
        "prescriptions": [{"id": p.id, "prescription_code": p.prescription_code, "status": p.status, "version": p.version}
                          for p in rx],
    }


def _filtered_ctx(ctx: dict, perm: AccessPermission) -> dict:
    if perm.scope == "full_records":
        return ctx
    allowed = set(perm.record_ids or [])
    records = [r for r in ctx["records"] if r["id"] in allowed]
    allowed_rec = {r["id"] for r in records}
    return {
        **ctx,
        "records": records,
        "prescriptions": [p for p in ctx["prescriptions"] if p.get("record_id") in allowed_rec],
        "labs": [l for l in ctx["labs"] if l.get("record_id") in allowed_rec],
        "medications": [], "conditions": [], "allergies": [], "consultations": [], "appointments": [],
    }


def _require_full_scope(perm: AccessPermission, feature: str) -> None:
    if perm.scope != "full_records":
        raise HTTPException(
            status_code=403,
            detail=f"{feature} requires the patient to share full records with you. Their current consent is limited to selected records.",
        )


# ------------------------------------------------------------------ profile / onboarding
def _apply_doctor_fields(db: Session, doctor: DoctorProfile, body: DoctorOnboardingRequest) -> list[str]:
    credential_fields = ["full_name", "qualification", "specialty", "pmdc_number", "clinic_name"]
    changed_credentials = []
    given = body.model_dump(exclude_unset=True)
    new_pmdc = given.get("pmdc_number")
    if new_pmdc:
        new_pmdc = new_pmdc.strip().upper()
        other = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == new_pmdc, DoctorProfile.id != doctor.id).first()
        if other:
            raise HTTPException(status_code=409, detail="This PMDC registration number is already registered to another account.")
        given["pmdc_number"] = new_pmdc
    for field, value in given.items():
        if value is None:
            continue
        if field in credential_fields and getattr(doctor, field) != value:
            changed_credentials.append(field)
        setattr(doctor, field, value.strip() if isinstance(value, str) else value)
    return changed_credentials


@router.get("/profile")
def get_doctor_profile(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _get_doctor(db, user)
    history = db.query(DoctorVerification).filter(DoctorVerification.doctor_id == d.id).order_by(
        DoctorVerification.created_at.desc()).all()
    return {
        "profile": doctor_profile_dict(d), "email": user.email,
        "verification_history": [
            {"id": h.id, "action": h.action, "status": h.status, "notes": h.notes, "performed_by": h.performed_by,
             "created_at": iso(h.created_at)} for h in history
        ],
    }


def _submit_for_verification(db: Session, doctor: DoctorProfile) -> tuple[bool, list[str]]:
    required = {
        "full_name": doctor.full_name, "qualification": doctor.qualification, "specialty": doctor.specialty,
        "pmdc_number": doctor.pmdc_number, "clinic_name": doctor.clinic_name,
        "contact_phone": doctor.contact_phone or doctor.contact_email,
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        return False, missing
    doctor.onboarding_complete = True
    doctor.verification_status = VERIFY_PENDING
    doctor.verification_notes = None
    doctor.submitted_at = utcnow()
    doctor.reviewed_at = None
    doctor.reviewed_by = None
    had_prev = db.query(DoctorVerification).filter(DoctorVerification.doctor_id == doctor.id).count() > 0
    db.add(DoctorVerification(
        doctor_id=doctor.id, action="resubmitted" if had_prev else "submitted", status=VERIFY_PENDING,
        notes="Submitted for credential review.",
    ))
    return True, []


@router.post("/onboarding")
def doctor_onboarding(body: DoctorOnboardingRequest, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _get_doctor(db, user)
    was_verified = d.verification_status == VERIFY_VERIFIED
    changed = _apply_doctor_fields(db, d, body)
    ok, missing = _submit_for_verification(db, d)
    if not ok:
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Please complete the required fields before submitting: " + ", ".join(m.replace("_", " ") for m in missing),
        )
    if was_verified and not changed:
        # Re-submitting without changing credentials keeps verified status.
        d.verification_status = VERIFY_VERIFIED
        d.verification_notes = None
    db.commit()
    db.refresh(d)
    return {"profile": doctor_profile_dict(d), "submitted": True}


@router.patch("/profile")
def update_doctor_profile(body: DoctorProfileUpdate, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _get_doctor(db, user)
    was_verified = d.verification_status == VERIFY_VERIFIED
    changed = _apply_doctor_fields(db, d, body)
    if changed and was_verified:
        d.verification_status = VERIFY_PENDING
        d.verification_notes = "Credentials were updated and require re-verification."
        d.submitted_at = utcnow()
        d.reviewed_at = None
        d.reviewed_by = None
        db.add(DoctorVerification(
            doctor_id=d.id, action="resubmitted", status=VERIFY_PENDING,
            notes="Credential fields changed: " + ", ".join(changed),
        ))
    db.commit()
    db.refresh(d)
    return {"profile": doctor_profile_dict(d), "reverification_required": bool(changed and was_verified)}


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def doctor_dashboard(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _get_doctor(db, user)
    base = {
        "doctor": doctor_profile_dict(d), "verified": d.verification_status == VERIFY_VERIFIED,
        "onboarding_complete": d.onboarding_complete,
    }
    if d.verification_status != VERIFY_VERIFIED:
        base["message"] = (
            "Your credentials are pending review. Clinical features (patients, records, consultations, prescriptions) "
            "are locked until an administrator verifies your PMDC details."
            if d.onboarding_complete else "Complete your doctor onboarding to submit your credentials for verification."
        )
        return {**base, "stats": None}

    all_perms = db.query(AccessPermission).filter(AccessPermission.doctor_user_id == user.id, AccessPermission.status == "active").all()
    valid_perms = []
    for p in all_perms:
        exp = p.expires_at
        if exp is not None:
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= utcnow():
                p.status = "expired"
                continue
        valid_perms.append(p)
    patient_keys = {(p.owner_user_id, p.family_profile_id or None) for p in valid_perms}
    pending_invites = db.query(DoctorInvitation).filter(DoctorInvitation.doctor_user_id == user.id, DoctorInvitation.status == "pending").count()

    consults = db.query(Consultation).filter(Consultation.doctor_user_id == user.id).order_by(
        Consultation.consultation_date.desc(), Consultation.created_at.desc()).all()
    recent_consults = consults[:5]
    today = today_iso()
    follow_ups = [c for c in consults if c.status == "finalized" and c.follow_up_date and c.follow_up_date >= today]
    follow_ups.sort(key=lambda c: c.follow_up_date)

    now = utcnow()
    appts = db.query(Appointment).filter(Appointment.doctor_user_id == user.id).all()
    upcoming_appts = []
    for a in appts:
        at = a.scheduled_at if a.scheduled_at.tzinfo else a.scheduled_at.replace(tzinfo=timezone.utc)
        if a.status in ("requested", "confirmed") and at >= now - timedelta(hours=6):
            upcoming_appts.append((at, a))
    upcoming_appts.sort(key=lambda x: x[0])

    recent_access_logs = db.query(AccessAuditLog).filter(
        AccessAuditLog.actor_user_id == user.id,
        AccessAuditLog.action.in_(["view_profile", "view_record", "download_document"]),
    ).order_by(AccessAuditLog.created_at.desc()).limit(12).all()

    def _patient_label(owner_id: str, family_id: Optional[str]) -> str:
        if family_id:
            fam = db.get(FamilyProfile, family_id)
            return f"{fam.full_name} ({fam.relation})" if fam else "Family member"
        pp = db.query(PatientProfile).filter(PatientProfile.user_id == owner_id).first()
        u = db.get(User, owner_id)
        return (pp.full_name if pp and pp.full_name else (u.name if u else None)) or "Patient"

    authorized_patients = []
    for owner_id, fam_id in patient_keys:
        if not db.get(User, owner_id):
            continue
        authorized_patients.append({
            "owner_user_id": owner_id, "family_profile_id": fam_id,
            "patient_label": _patient_label(owner_id, fam_id),
        })

    rx_recent = db.query(Prescription).filter(Prescription.doctor_user_id == user.id).order_by(
        Prescription.created_at.desc()).limit(5).all()
    notifs = db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(8).all()
    unread = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()
    db.commit()  # persist expired permissions

    return {
        **base,
        "stats": {
            "authorized_patients": len(authorized_patients),
            "pending_invitations": pending_invites,
            "total_consultations": len(consults),
            "pending_follow_ups": len(follow_ups),
            "upcoming_appointments": len(upcoming_appts),
            "unread_notifications": unread,
        },
        "recent_consultations": [_consult_dict(db, c) for c in recent_consults],
        "recently_accessed": [
            {"id": l.id, "action": l.action, "patient_label": _patient_label(l.patient_owner_user_id, None) if l.patient_owner_user_id else "Patient",
             "resource_type": l.resource_type, "resource_id": l.resource_id, "created_at": iso(l.created_at)}
            for l in recent_access_logs
        ],
        "pending_follow_ups": [_consult_dict(db, c) for c in follow_ups[:6]],
        "upcoming_appointments": [
            {"id": a.id, "scheduled_at": a.scheduled_at.isoformat() if getattr(a.scheduled_at, "tzinfo", None) else a.scheduled_at.isoformat() + "Z",
             "reason": a.reason, "status": a.status, "patient_label": _patient_label(a.owner_user_id, a.family_profile_id)}
            for _at, a in upcoming_appts[:6]
        ],
        "recent_prescriptions": [prescription_dict(p) for p in rx_recent],
        "notifications": [
            {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "link": n.link,
             "created_at": iso(n.created_at), "read_at": iso(n.read_at)} for n in notifs
        ],
    }


# ------------------------------------------------------------------ patients & invitations
@router.post("/invitations")
def create_invitation(body: InvitationCreateRequest, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    email = body.email.lower().strip()
    existing_user = db.query(User).filter(User.email == email).first()
    if existing_user and existing_user.role == "doctor":
        raise HTTPException(status_code=400, detail="This email belongs to a doctor account, not a patient.")
    pending = db.query(DoctorInvitation).filter(
        DoctorInvitation.doctor_user_id == user.id, DoctorInvitation.email == email, DoctorInvitation.status == "pending").first()
    if pending:
        raise HTTPException(status_code=409, detail="A pending invitation already exists for this email.")
    inv = DoctorInvitation(
        doctor_user_id=user.id, doctor_profile_id=d.id, email=email, patient_name=body.patient_name,
        invite_code=generate_invite_code(db), note=body.note, status="pending",
        expires_at=utcnow() + timedelta(days=14),
    )
    db.add(inv)
    db.flush()
    if existing_user and existing_user.role == "patient":
        notify(db, existing_user.id, f"Invitation from {d.full_name or 'a doctor'}",
               "A doctor has invited you to connect on MediFact AI. Review the invitation and choose whether to share your records.",
               kind="access", link="/patient/doctor-access?tab=invitations")
    log_audit(db, actor=user, action="invitation_created", patient_owner_user_id=existing_user.id if existing_user else None,
              resource_type="invitation", resource_id=inv.id, detail=f"invited {email}")
    db.commit()
    return {
        "id": inv.id, "invite_code": inv.invite_code, "email": inv.email, "patient_name": inv.patient_name,
        "note": inv.note, "status": inv.status, "expires_at": iso(inv.expires_at), "created_at": iso(inv.created_at),
        "share_instructions": "The patient signs in with this email address and accepts the invitation under Doctor Access. "
                              "No records are shared until the patient explicitly grants access.",
    }


@router.get("/invitations")
def list_invitations(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rows = db.query(DoctorInvitation).filter(DoctorInvitation.doctor_user_id == user.id).order_by(
        DoctorInvitation.created_at.desc()).all()
    return {"items": [
        {"id": i.id, "invite_code": i.invite_code, "email": i.email, "patient_name": i.patient_name,
         "note": i.note, "status": i.status, "expires_at": iso(i.expires_at), "responded_at": iso(i.responded_at),
         "created_at": iso(i.created_at)} for i in rows
    ]}


@router.get("/patients")
def list_patients(q: Optional[str] = None, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    all_perms = db.query(AccessPermission).filter(AccessPermission.doctor_user_id == user.id, AccessPermission.status == "active").all()
    items = []
    seen = set()
    for p in all_perms:
        exp = p.expires_at
        if exp is not None:
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= utcnow():
                p.status = "expired"
                continue
        key = (p.owner_user_id, p.family_profile_id or None)
        if key in seen:
            continue
        seen.add(key)
        if p.family_profile_id:
            fam = db.get(FamilyProfile, p.family_profile_id)
            if not fam:
                continue
            label, code = fam.full_name, fam.member_code
            relation = fam.relation
        else:
            pp = db.query(PatientProfile).filter(PatientProfile.user_id == p.owner_user_id).first()
            pu = db.get(User, p.owner_user_id)
            if not pu:
                continue
            label = (pp.full_name if pp and pp.full_name else pu.name) or "Patient"
            code = pp.patient_code if pp else None
            relation = None
        consults = db.query(Consultation).filter(
            Consultation.owner_user_id == p.owner_user_id, Consultation.doctor_user_id == user.id,
            Consultation.family_profile_id == p.family_profile_id if p.family_profile_id else Consultation.family_profile_id.is_(None),
        ).order_by(Consultation.consultation_date.desc()).all()
        item = {
            "owner_user_id": p.owner_user_id, "family_profile_id": p.family_profile_id,
            "patient_label": label, "patient_code": code, "relation": relation,
            "permission_id": p.id, "scope": p.scope, "granted_at": iso(p.granted_at),
            "expires_at": iso(p.expires_at), "granted_via": p.granted_via,
            "consultation_count": len(consults),
            "last_consultation_date": consults[0].consultation_date if consults else None,
        }
        if q:
            needle = q.lower().strip()
            hay = f"{label} {code or ''} {(relation or '')}".lower()
            if needle not in hay:
                continue
        items.append(item)
    items.sort(key=lambda x: (x["patient_label"] or "").lower())
    db.commit()
    return {"items": items}


@router.get("/patients/{patient_id}")
def get_patient_overview(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                         user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _patient_exists(db, patient_id, family_profile_id)
    ctx_meta = add_client_context(request)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="view_profile",
                                  resource_type="patient_profile", resource_id=patient_id, **ctx_meta)
    ctx = collect_patient_context(db, patient_id, family_profile_id)
    ctx = _filtered_ctx(ctx, perm)
    db.commit()
    return {
        "permission": {"id": perm.id, "scope": perm.scope, "record_ids": perm.record_ids or [],
                       "expires_at": iso(perm.expires_at), "granted_at": iso(perm.granted_at)},
        "profile": ctx["profile"], "allergies": ctx["allergies"], "conditions": ctx["conditions"],
        "medications": ctx["medications"],
        "prescriptions": ctx["prescriptions"], "labs": ctx["labs"], "consultations": ctx["consultations"],
        "records": [{
            "id": r["id"], "record_code": r["record_code"], "category": r["category"], "title": r["title"],
            "document_date": r["document_date"], "processing_status": r["processing_status"],
            "status_label": STATUS_LABELS.get(r["processing_status"], r["processing_status"]),
            "uploaded_at": r["uploaded_at"], "source": r["source"],
        } for r in ctx["records"]],
        "appointments": [{"id": a["id"], "scheduled_at": a["scheduled_at"].isoformat() if a["scheduled_at"] else None,
                          "reason": a["reason"], "status": a["status"]} for a in ctx["appointments"]],
    }


@router.get("/patients/{patient_id}/records")
def doctor_list_records(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                        q: Optional[str] = None, category: Optional[str] = None,
                        user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="view_records_listing",
                                  resource_type="records_listing", **add_client_context(request))
    query = db.query(MedicalRecord).filter(MedicalRecord.owner_user_id == patient_id, MedicalRecord.is_deleted.is_(False))
    query = query.filter(MedicalRecord.family_profile_id == family_profile_id) if family_profile_id else query.filter(MedicalRecord.family_profile_id.is_(None))
    if perm.scope == "specific_records":
        allowed = perm.record_ids or []
        if not allowed:
            db.commit()
            return {"items": [], "total": 0, "scope": perm.scope}
        query = query.filter(MedicalRecord.id.in_(allowed))
    if category and category in RECORD_CATEGORIES:
        query = query.filter(MedicalRecord.category == category)
    rows = query.order_by(MedicalRecord.document_date.desc(), MedicalRecord.uploaded_at.desc()).all()
    items = [record_summary(r) for r in rows]
    if q:
        needle = q.lower().strip()
        def hay(r: dict) -> str:
            return f"{r['title']} {r['category']} {r['record_code']} {r.get('document_date') or ''}".lower()
        items = [r for r in items if needle in hay(r)]
    db.commit()
    return {"items": items, "total": len(items), "scope": perm.scope}


@router.get("/patients/{patient_id}/records/{record_id}")
def doctor_get_record(patient_id: str, record_id: str, request: Request, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    rec = db.get(MedicalRecord, record_id)
    if not rec or rec.is_deleted or rec.owner_user_id != patient_id:
        raise HTTPException(status_code=404, detail="Record not found.")
    perm = require_patient_access(db, user, patient_id, family_profile_id=rec.family_profile_id, action="view_record",
                                  resource_type="medical_record", resource_id=rec.id, record=rec,
                                  **add_client_context(request))
    db.commit()
    data = record_detail(db, rec)
    data["scope"] = perm.scope
    return data


@router.get("/patients/{patient_id}/records/{record_id}/documents/{doc_id}")
def doctor_download_document(patient_id: str, record_id: str, doc_id: str, request: Request,
                             user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    rec = db.get(MedicalRecord, record_id)
    if not rec or rec.is_deleted or rec.owner_user_id != patient_id:
        raise HTTPException(status_code=404, detail="Record not found.")
    require_patient_access(db, user, patient_id, family_profile_id=rec.family_profile_id, action="download_document",
                           resource_type="medical_document", resource_id=doc_id, record=rec, **add_client_context(request))
    doc = next((d for d in rec.documents if d.id == doc_id), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = storage.path(doc.storage_key)
    db.commit()
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename_original, content_disposition_type="inline",
                        headers={"Cache-Control": "private, no-store"})


@router.get("/patients/{patient_id}/timeline")
def doctor_patient_timeline(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                            user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="view_timeline",
                                  resource_type="timeline", **add_client_context(request))
    entries = build_timeline(db, patient_id, family_profile_id)
    if perm.scope == "specific_records":
        allowed = set(perm.record_ids or [])
        my_consults = {c.id for c in db.query(Consultation).filter(
            Consultation.owner_user_id == patient_id, Consultation.doctor_user_id == user.id).all()}
        entries = [
            e for e in entries
            if (e.get("record_id") and e["record_id"] in allowed)
            or (e["type"] == "consultation" and e["key"].split(":", 1)[1] in my_consults)
        ]
    db.commit()
    return {"items": entries[:200], "total": len(entries), "scope": perm.scope}


@router.get("/patients/{patient_id}/labs")
def doctor_patient_labs(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                        user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="view_labs",
                                  resource_type="labs", **add_client_context(request))
    ctx = _filtered_ctx(collect_patient_context(db, patient_id, family_profile_id), perm)
    db.commit()
    return {"items": ctx["labs"], "scope": perm.scope}


@router.get("/patients/{patient_id}/prescriptions")
def doctor_patient_prescriptions(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                                 user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="view_prescriptions",
                                  resource_type="prescriptions", **add_client_context(request))
    ctx = _filtered_ctx(collect_patient_context(db, patient_id, family_profile_id), perm)
    db.commit()
    return {"items": ctx["prescriptions"], "scope": perm.scope}


@router.get("/patients/{patient_id}/consultations")
def doctor_patient_consultations(patient_id: str, family_profile_id: Optional[str] = None,
                                 user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    _patient_exists(db, patient_id, family_profile_id)
    if not find_active_permission(db, user.id, patient_id, family_profile_id):
        raise HTTPException(status_code=403, detail="You do not have active consent to access this patient's records.")
    q = db.query(Consultation).filter(Consultation.owner_user_id == patient_id, Consultation.family_profile_id == family_profile_id if family_profile_id else Consultation.family_profile_id.is_(None))
    if not family_profile_id:
        q = db.query(Consultation).filter(Consultation.owner_user_id == patient_id, Consultation.family_profile_id.is_(None))
    rows = q.order_by(Consultation.consultation_date.desc(), Consultation.created_at.desc()).all()
    return {"items": [_consult_dict(db, c) for c in rows]}


# ------------------------------------------------------------------ consultations
@router.post("/patients/{patient_id}/consultations")
def create_consultation(patient_id: str, body: ConsultationCreate, request: Request,
                        user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    patient_user = _patient_exists(db, patient_id, body.family_profile_id)
    require_patient_access(db, user, patient_id, family_profile_id=body.family_profile_id, action="consultation_created",
                           resource_type="consultation", **add_client_context(request))
    profile = db.query(PatientProfile).filter(PatientProfile.user_id == patient_id).first()
    fam = db.get(FamilyProfile, body.family_profile_id) if body.family_profile_id else None
    c = Consultation(
        owner_user_id=patient_id, family_profile_id=body.family_profile_id,
        patient_profile_id=None if fam else (profile.id if profile else None),
        doctor_user_id=user.id, doctor_profile_id=d.id,
        doctor_name=(d.full_name if not (d.full_name or "").lower().startswith("dr") else d.full_name),
        consultation_date=_validate_date(body.consultation_date, "consultation date") or today_iso(),
        chief_complaint=body.chief_complaint, relevant_history=body.relevant_history,
        examination_notes=body.examination_notes, assessment=body.assessment,
        follow_up_instructions=body.follow_up_instructions,
        follow_up_date=_validate_date(body.follow_up_date, "follow-up date"),
        status=body.status,
    )
    db.add(c)
    db.flush()
    for diag in body.diagnoses:
        name = diag.name.strip()
        if not name:
            continue
        db.add(MedicalCondition(
            owner_user_id=patient_id, family_profile_id=body.family_profile_id, name=name,
            diagnosed_date=c.consultation_date, status="active", source="clinician_confirmed",
            notes=diag.notes, recorded_by_user_id=user.id,
        ))
    if body.status == "finalized":
        notify(db, patient_id, f"New consultation record from {d.full_name or 'your doctor'}",
               f"Consultation dated {c.consultation_date} has been added to your medical timeline.",
               kind="consultation", link="/patient/timeline")
    log_audit(db, actor=user, action="consultation_created", patient_owner_user_id=patient_id,
              resource_type="consultation", resource_id=c.id, detail=f"status={c.status}",
              ip_address=request.client.host if request.client else None)
    db.commit()
    db.refresh(c)
    return _consult_dict(db, c)


@router.get("/consultations")
def list_consultations(limit: int = Query(100, ge=1, le=500), user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rows = db.query(Consultation).filter(Consultation.doctor_user_id == user.id).order_by(
        Consultation.consultation_date.desc(), Consultation.created_at.desc()).limit(limit).all()
    return {"items": [_consult_dict(db, c) for c in rows]}


@router.get("/consultations/{consultation_id}")
def get_consultation(consultation_id: str, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    c = db.get(Consultation, consultation_id)
    if not c or c.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Consultation not found.")
    return _consult_dict(db, c)


@router.patch("/consultations/{consultation_id}")
def update_consultation(consultation_id: str, body: ConsultationUpdate, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    c = db.get(Consultation, consultation_id)
    if not c or c.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Consultation not found.")
    for field in ("chief_complaint", "relevant_history", "examination_notes", "assessment", "follow_up_instructions", "status"):
        val = getattr(body, field)
        if val is not None:
            setattr(c, field, val)
    if body.follow_up_date is not None:
        c.follow_up_date = _validate_date(body.follow_up_date, "follow-up date")
    db.commit()
    db.refresh(c)
    return _consult_dict(db, c)


@router.post("/consultations/{consultation_id}/notes")
def add_consultation_note(consultation_id: str, body: ConsultationNoteCreate, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    c = db.get(Consultation, consultation_id)
    if not c or c.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Consultation not found.")
    note = ConsultationNote(consultation_id=c.id, section=body.section, content=body.content, author_user_id=user.id)
    db.add(note)
    db.commit()
    return {"id": note.id, "section": note.section, "content": note.content, "created_at": iso(note.created_at)}


# ------------------------------------------------------------------ doctor-uploaded documents
@router.post("/patients/{patient_id}/documents")
async def doctor_upload_document(
    patient_id: str,
    request: Request,
    file: UploadFile = File(...),
    category: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    document_date: Optional[str] = Form(None),
    family_profile_id: Optional[str] = Form(None),
    user: User = Depends(require_doctor),
    db: Session = Depends(get_db),
):
    d = _verified(db, user)
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id,
                                  action="document_uploaded", resource_type="medical_record",
                                  **add_client_context(request))
    if category and category not in RECORD_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category.")
    date_val = _validate_date(document_date, "document date")
    data, mime = await read_upload(file)
    filename = safe_filename(file.filename)
    rec = MedicalRecord(
        record_code=generate_record_code(db), owner_user_id=patient_id, family_profile_id=family_profile_id,
        category=category or "other", title=(title or "").strip() or filename, document_date=date_val,
        processing_status="uploaded", source="doctor", created_by_user_id=user.id,
    )
    db.add(rec)
    db.flush()
    doc_id = str(uuid.uuid4())
    key = storage.save_bytes(rec.id, filename, data, mime, doc_id)
    db.add(MedicalDocument(
        id=doc_id, record_id=rec.id, filename_original=filename, storage_key=key, mime_type=mime,
        size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), uploaded_by_user_id=user.id,
    ))
    db.flush()
    text_info = extract_text_from_file(storage.path(key), mime)
    pages = text_info.get("pages")
    text = (text_info.get("text") or "").strip()
    rec.extracted_text = text or None
    rec.ocr_meta = {"method": text_info.get("method"), "pages": pages, "warning": text_info.get("warning")}
    if pages:
        rec.documents[0].page_count = pages
    if text:
        analysis = run_document_pipeline(db, text=text, category_hint=category, user_id=user.id, record_id=rec.id)
        rec.ai_analysis = analysis
        rec.processing_status = "needs_review"
        detected = analysis.get("detected_category") or "other"
        if not category and detected != "other":
            rec.category = detected
            if not (title or "").strip():
                rec.title = f"{CATEGORY_LABELS.get(detected, detected)}: {filename}"
        rec.processing_message = f"Uploaded by clinician {d.full_name or ''}. Extracted content is awaiting review."
    else:
        rec.processing_status = "ocr_unavailable"
        rec.processing_message = text_info.get("warning") or "No readable text extracted."
    notify(db, patient_id, f"{d.full_name or 'Your doctor'} uploaded a document",
           f"'{rec.title}' was added to your medical records.", kind="record", link=f"/patient/records/{rec.id}")
    db.commit()
    db.refresh(rec)
    detail = record_detail(db, rec)
    detail["scope"] = perm.scope
    return detail


@router.post("/patients/{patient_id}/ai-summary")
def doctor_ai_summary(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                      user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    _patient_exists(db, patient_id, family_profile_id)
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="ai_summary",
                                  resource_type="summary", **add_client_context(request))
    _require_full_scope(perm, "An AI-assisted consultation brief")
    result = build_doctor_brief(db, user, patient_id, family_profile_id)
    db.commit()
    if family_profile_id:
        fam = db.get(FamilyProfile, family_profile_id)
        result["patient_label"] = f"{fam.full_name} ({fam.relation})" if fam else result.get("patient_label")
    return result


@router.get("/patients/{patient_id}/summary/pdf")
def doctor_summary_pdf(patient_id: str, request: Request, family_profile_id: Optional[str] = None,
                       language: str = "en", user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    _patient_exists(db, patient_id, family_profile_id)
    lang = (language or "en").lower()
    if lang not in ("en", "ur", "bilingual"):
        raise HTTPException(status_code=400, detail="language must be one of: en, ur, bilingual.")
    perm = require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="export_summary_pdf",
                                  resource_type="summary_pdf", **add_client_context(request))
    _require_full_scope(perm, "Downloading the full medical summary")
    pdf_bytes = build_summary_pdf(db, patient_id, family_profile_id=family_profile_id,
                                  generated_by=f"Dr. {d.full_name} (MediFact AI doctor portal)", language=lang)
    db.commit()
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="medifact-patient-summary-{lang}.pdf"',
                             "Cache-Control": "private, no-store"})


# ------------------------------------------------------------------ doctor prescriptions
def _create_prescription_record(db: Session, rx: Prescription, patient_label: str) -> MedicalRecord:
    meds = [
        {"medicine_name": i.medicine_name, "strength": i.strength, "dose": i.dose, "frequency": i.frequency,
         "duration": i.duration, "route": i.route, "special_instructions": i.special_instructions}
        for i in rx.items
    ]
    rec = MedicalRecord(
        record_code=generate_record_code(db), owner_user_id=rx.owner_user_id, family_profile_id=rx.family_profile_id,
        category="prescription", title=f"Prescription {rx.prescription_code} — {rx.doctor_name_text or 'Doctor'}",
        document_date=rx.prescription_date, processing_status="verified", source="doctor",
        created_by_user_id=rx.doctor_user_id, verified_at=utcnow(), verified_by_user_id=rx.doctor_user_id,
        record_date_source="doctor",
        verified_data={
            "doctor_name": rx.doctor_name_text, "doctor_pmdc": rx.doctor_pmdc_text, "patient_name": patient_label,
            "prescription_date": rx.prescription_date, "medicines": meds, "notes": rx.notes,
            "follow_up_date": rx.follow_up_date, "prescription_code": rx.prescription_code,
            "prescription_status": "signed", "version": rx.version, "source": "doctor_signed",
        },
        processing_message=f"Electronically signed by {rx.signature_name} on {rx.signed_at:%Y-%m-%d %H:%M UTC}.",
    )
    db.add(rec)
    db.flush()
    rx.record_id = rec.id
    return rec


def _prescription_patient_label(rx: Prescription, db: Session) -> str:
    if rx.family_profile_id:
        fam = db.get(FamilyProfile, rx.family_profile_id)
        if fam:
            return f"{fam.full_name} ({fam.relation})"
    pp = db.query(PatientProfile).filter(PatientProfile.user_id == rx.owner_user_id).first()
    return (pp.full_name if pp and pp.full_name else rx.patient_name) or "Patient"


def _make_draft_prescription(db: Session, doctor_user: User, d: DoctorProfile, patient_id: str, body: PrescriptionCreateRequest,
                             *, parent: Optional[Prescription] = None, family_profile_id: Optional[str] = None) -> Prescription:
    if body.consultation_id:
        consult = db.get(Consultation, body.consultation_id)
        if not consult or consult.doctor_user_id != doctor_user.id or consult.owner_user_id != patient_id:
            raise HTTPException(status_code=400, detail="Consultation not found for this doctor and patient.")
        if (consult.family_profile_id or None) != (family_profile_id or None):
            raise HTTPException(status_code=400, detail="Consultation belongs to a different patient profile.")
    profile = db.query(PatientProfile).filter(PatientProfile.user_id == patient_id).first()
    fam = db.get(FamilyProfile, family_profile_id) if family_profile_id else None
    version = 1
    if parent is not None:
        version = parent.version + 1
    doctor_name = d.full_name if (d.full_name or "").lower().startswith("dr") else f"Dr. {d.full_name}"
    rx = Prescription(
        prescription_code=generate_prescription_code(db), owner_user_id=patient_id, family_profile_id=family_profile_id,
        doctor_user_id=doctor_user.id, doctor_name_text=doctor_name, doctor_pmdc_text=d.pmdc_number,
        patient_name=fam.full_name if fam else (profile.full_name if profile else None),
        prescription_date=_validate_date(body.prescription_date, "prescription date") or (
            db.get(Consultation, body.consultation_id).consultation_date if body.consultation_id else today_iso()
        ),
        status="draft", version=version, parent_prescription_id=parent.id if parent else None,
        consultation_id=body.consultation_id or (parent.consultation_id if parent else None),
        notes=body.notes, follow_up_date=_validate_date(body.follow_up_date, "follow-up date"),
        created_by_user_id=doctor_user.id, created_by_role="doctor",
    )
    db.add(rx)
    db.flush()
    for idx, item in enumerate(body.items):
        name = (item.medicine_name or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail=f"Medicine #{idx + 1} is missing a name.")
        db.add(PrescriptionItem(
            prescription_id=rx.id, medicine_name=name, strength=(item.strength or "").strip() or None,
            dose=(item.dose or "").strip() or None, frequency=(item.frequency or "").strip() or None,
            duration=(item.duration or "").strip() or None, route=(item.route or "").strip() or None,
            special_instructions=(item.special_instructions or "").strip() or None, verified=False, sort_order=idx,
        ))
    db.flush()
    return rx


@router.post("/patients/{patient_id}/prescriptions")
def create_prescription(patient_id: str, body: PrescriptionCreateRequest, request: Request,
                        family_profile_id: Optional[str] = None, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    _patient_exists(db, patient_id, family_profile_id)
    require_patient_access(db, user, patient_id, family_profile_id=family_profile_id, action="prescription_draft_created",
                           resource_type="prescription", **add_client_context(request))
    rx = _make_draft_prescription(db, user, d, patient_id, body, family_profile_id=family_profile_id)
    log_audit(db, actor=user, action="prescription_draft_created", patient_owner_user_id=patient_id,
              resource_type="prescription", resource_id=rx.id)
    db.commit()
    db.refresh(rx)
    return prescription_dict(rx)


@router.post("/consultations/{consultation_id}/prescriptions")
def create_prescription_for_consultation(consultation_id: str, body: PrescriptionCreateRequest, request: Request,
                                         user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    consult = db.get(Consultation, consultation_id)
    if not consult or consult.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Consultation not found.")
    require_patient_access(db, user, consult.owner_user_id, family_profile_id=consult.family_profile_id,
                           action="prescription_draft_created", resource_type="prescription", **add_client_context(request))
    body.consultation_id = consultation_id
    rx = _make_draft_prescription(db, user, d, consult.owner_user_id, body, family_profile_id=consult.family_profile_id)
    log_audit(db, actor=user, action="prescription_draft_created", patient_owner_user_id=consult.owner_user_id,
              resource_type="prescription", resource_id=rx.id)
    db.commit()
    db.refresh(rx)
    return prescription_dict(rx)


def _doctor_owned_rx(db: Session, user: User, prescription_id: str) -> Prescription:
    rx = db.get(Prescription, prescription_id)
    if not rx or rx.created_by_role != "doctor" or rx.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Prescription not found.")
    return rx


@router.get("/prescriptions/{prescription_id}")
def get_doctor_prescription(prescription_id: str, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rx = _doctor_owned_rx(db, user, prescription_id)
    data = prescription_dict(rx)
    data["patient_label"] = _prescription_patient_label(rx, db)
    data["patient_id"] = rx.owner_user_id
    return data


@router.patch("/prescriptions/{prescription_id}")
def update_prescription_draft(prescription_id: str, body: PrescriptionCreateRequest, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rx = _doctor_owned_rx(db, user, prescription_id)
    if rx.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft prescriptions can be edited. Use 'Create new version' to revise a signed prescription.")
    rx.prescription_date = _validate_date(body.prescription_date, "prescription date") or rx.prescription_date
    rx.notes = body.notes
    rx.follow_up_date = _validate_date(body.follow_up_date, "follow-up date")
    for item in list(rx.items):
        db.delete(item)
    db.flush()
    for idx, item in enumerate(body.items):
        name = (item.medicine_name or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail=f"Medicine #{idx + 1} is missing a name.")
        db.add(PrescriptionItem(
            prescription_id=rx.id, medicine_name=name, strength=(item.strength or "").strip() or None,
            dose=(item.dose or "").strip() or None, frequency=(item.frequency or "").strip() or None,
            duration=(item.duration or "").strip() or None, route=(item.route or "").strip() or None,
            special_instructions=(item.special_instructions or "").strip() or None, verified=False, sort_order=idx,
        ))
    db.commit()
    db.refresh(rx)
    return prescription_dict(rx)


@router.post("/prescriptions/{prescription_id}/revise")
def revise_prescription(prescription_id: str, body: PrescriptionCreateRequest, request: Request,
                        user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    original = _doctor_owned_rx(db, user, prescription_id)
    if original.status == "draft":
        raise HTTPException(status_code=409, detail="This prescription is still a draft; edit it directly instead.")
    require_patient_access(db, user, original.owner_user_id, family_profile_id=original.family_profile_id,
                           action="prescription_revised", resource_type="prescription", resource_id=original.id,
                           **add_client_context(request))
    # find latest version in this chain
    latest = original
    while True:
        child = db.query(Prescription).filter(Prescription.parent_prescription_id == latest.id).order_by(
            Prescription.version.desc()).first()
        if not child:
            break
        latest = child
    if latest.status == "draft":
        raise HTTPException(status_code=409, detail="A newer draft revision already exists. Edit or sign that draft instead.")
    body.consultation_id = body.consultation_id or latest.consultation_id
    rx = _make_draft_prescription(db, user, d, latest.owner_user_id, body, parent=latest,
                                  family_profile_id=latest.family_profile_id)
    log_audit(db, actor=user, action="prescription_revised", patient_owner_user_id=latest.owner_user_id,
              resource_type="prescription", resource_id=rx.id, detail=f"new draft v{rx.version} from v{latest.version}")
    db.commit()
    db.refresh(rx)
    return prescription_dict(rx)


@router.post("/prescriptions/{prescription_id}/sign")
def sign_prescription(prescription_id: str, body: PrescriptionSignRequest, request: Request,
                      user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    rx = _doctor_owned_rx(db, user, prescription_id)
    if rx.status != "draft":
        raise HTTPException(status_code=409, detail="Only a draft prescription can be signed.")
    if not body.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required before signing.")
    # consent must still be active at signing time
    require_patient_access(db, user, rx.owner_user_id, family_profile_id=rx.family_profile_id, action="prescription_signed",
                           resource_type="prescription", resource_id=rx.id, **add_client_context(request))
    expected_name = (d.full_name or "").strip()
    expected_with_title = expected_name if expected_name.lower().startswith("dr") else f"Dr. {expected_name}"
    if body.signature_name.strip().lower() not in {expected_name.lower(), expected_with_title.lower()}:
        raise HTTPException(status_code=400, detail="Signature name must match your registered doctor name exactly.")
    if not rx.items:
        raise HTTPException(status_code=400, detail="Cannot sign a prescription without medicines.")
    rx.signature_name = expected_with_title
    rx.signed_at = utcnow()
    rx.status = "signed"
    # supersede earlier signed versions in the chain
    parent_id = rx.parent_prescription_id
    while parent_id:
        prev = db.get(Prescription, parent_id)
        if not prev:
            break
        if prev.status == "signed":
            prev.status = "revised"
        parent_id = prev.parent_prescription_id
    for item in rx.items:
        item.verified = True
    rec = _create_prescription_record(db, rx, _prescription_patient_label(rx, db))
    notify(db, rx.owner_user_id, f"New prescription from {rx.doctor_name_text}",
           f"Prescription {rx.prescription_code} (version {rx.version}) has been signed and added to your medical records.",
           kind="prescription", link=f"/patient/records/{rec.id}")
    db.commit()
    db.refresh(rx)
    data = prescription_dict(rx)
    data["patient_label"] = _prescription_patient_label(rx, db)
    return data


@router.get("/prescriptions")
def list_doctor_prescriptions(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rows = db.query(Prescription).filter(Prescription.doctor_user_id == user.id).order_by(
        Prescription.created_at.desc()).limit(200).all()
    out = []
    for rx in rows:
        d = prescription_dict(rx)
        d["patient_label"] = _prescription_patient_label(rx, db)
        out.append(d)
    return {"items": out}


@public_router_alt.get("/{prescription_id}/pdf")
def prescription_pdf(prescription_id: str, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rx = db.get(Prescription, prescription_id)
    if not rx:
        raise HTTPException(status_code=404, detail="Prescription not found.")
    if user.role == "doctor":
        if rx.doctor_user_id != user.id:
            raise HTTPException(status_code=403, detail="This prescription belongs to another doctor.")
    elif user.role == "patient":
        if rx.owner_user_id != user.id:
            raise HTTPException(status_code=403, detail="Not authorised.")
    else:
        raise HTTPException(status_code=403, detail="Not authorised.")
    pdf_bytes = build_prescription_pdf(db, rx)
    db.commit()
    safe_code = rx.prescription_code.replace("/", "-")
    return Response(content=pdf_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{safe_code}.pdf"', "Cache-Control": "private, no-store"})


# ------------------------------------------------------------------ appointments
@router.post("/appointments")
def create_appointment(body: AppointmentCreateRequest, request: Request, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    d = _verified(db, user)
    if not body.patient_code and not body.patient_email:
        raise HTTPException(status_code=400, detail="Provide the patient's patient code or email.")
    patient_user = None
    if body.patient_code:
        pp = db.query(PatientProfile).filter(PatientProfile.patient_code == body.patient_code.strip().upper()).first()
        if pp:
            patient_user = db.get(User, pp.user_id)
    if not patient_user and body.patient_email:
        patient_user = db.query(User).filter(User.email == body.patient_email.lower(), User.role == "patient").first()
    if not patient_user:
        raise HTTPException(status_code=404, detail="No patient account matches the supplied code/email.")
    _patient_exists(db, patient_user.id, body.family_profile_id)
    require_patient_access(db, user, patient_user.id, family_profile_id=body.family_profile_id, action="appointment_created",
                           resource_type="appointment", **add_client_context(request))
    at = body.scheduled_at if body.scheduled_at.tzinfo else body.scheduled_at.replace(tzinfo=timezone.utc)
    if at <= utcnow() - timedelta(minutes=5):
        raise HTTPException(status_code=400, detail="Appointment time must be in the future.")
    appt = Appointment(owner_user_id=patient_user.id, family_profile_id=body.family_profile_id,
                       doctor_user_id=user.id, doctor_profile_id=d.id, scheduled_at=at, reason=body.reason,
                       status="confirmed", created_by_user_id=user.id)
    db.add(appt)
    db.flush()
    notify(db, patient_user.id, f"Appointment scheduled with {d.full_name or 'your doctor'}",
           f"{at.strftime('%Y-%m-%d %H:%M UTC')}{' — ' + body.reason if body.reason else ''}", kind="appointment",
           link="/patient/overview")
    if body.family_profile_id:
        fam = db.get(FamilyProfile, body.family_profile_id)
        label = f"{fam.full_name} ({fam.relation})" if fam else "Patient"
    else:
        pp = db.query(PatientProfile).filter(PatientProfile.user_id == patient_user.id).first()
        label = (pp.full_name if pp and pp.full_name else patient_user.name) or "Patient"
    db.commit()
    return {"id": appt.id, "scheduled_at": at.isoformat(), "reason": appt.reason, "status": appt.status,
            "owner_user_id": patient_user.id, "family_profile_id": body.family_profile_id, "patient_label": label}


@router.get("/appointments")
def list_appointments(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    rows = db.query(Appointment).filter(Appointment.doctor_user_id == user.id).order_by(Appointment.scheduled_at.desc()).all()
    out = []
    for a in rows:
        label = None
        if a.family_profile_id:
            fam = db.get(FamilyProfile, a.family_profile_id)
            label = f"{fam.full_name} ({fam.relation})" if fam else None
        else:
            pp = db.query(PatientProfile).filter(PatientProfile.user_id == a.owner_user_id).first()
            pu = db.get(User, a.owner_user_id)
            label = (pp.full_name if pp and pp.full_name else (pu.name if pu else None)) or "Patient"
        out.append({"id": a.id, "scheduled_at": a.scheduled_at.isoformat(), "reason": a.reason, "status": a.status,
                    "owner_user_id": a.owner_user_id, "family_profile_id": a.family_profile_id, "patient_label": label})
    return {"items": out}


@router.patch("/appointments/{appointment_id}")
def update_appointment(appointment_id: str, body: AppointmentStatusUpdate, user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    _verified(db, user)
    appt = db.get(Appointment, appointment_id)
    if not appt or appt.doctor_user_id != user.id:
        raise HTTPException(status_code=404, detail="Appointment not found.")
    appt.status = body.status
    notify(db, appt.owner_user_id, "Appointment updated", f"Your appointment status is now: {body.status}.", kind="appointment",
           link="/patient/overview")
    db.commit()
    return {"id": appt.id, "status": appt.status}


@router.get("/notifications")
def doctor_notifications(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    rows = db.query(Notification).filter(Notification.user_id == user.id).order_by(Notification.created_at.desc()).limit(50).all()
    return {"items": [{"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "link": n.link,
                       "created_at": iso(n.created_at), "read_at": iso(n.read_at)} for n in rows],
            "unread": db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()}


@router.post("/notifications/read-all")
def doctor_notifications_read(user: User = Depends(require_doctor), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).update({"read_at": utcnow()})
    db.commit()
    return {"ok": True}
