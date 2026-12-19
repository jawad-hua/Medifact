import calendar
import hashlib
import io
import uuid
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Optional
from xml.sax.saxutils import escape as _xml_escape

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import Text, cast, func, or_
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    RECORD_CATEGORIES,
    Allergy,
    Appointment,
    Consultation,
    FamilyProfile,
    HealthActivity,
    LaboratoryReport,
    LaboratoryResult,
    MedicalCondition,
    MedicalDocument,
    MedicalRecord,
    Medication,
    MedicationSchedule,
    Notification,
    PatientProfile,
    Prescription,
    PrescriptionItem,
    User,
    utcnow,
)
from ..schemas import (
    AccountDeleteRequest,
    ActivityRequest,
    AllergyIn,
    ConditionIn,
    FamilyProfileRequest,
    FamilyProfileUpdate,
    InvitationRespondRequest,
    ManualRecordRequest,
    PatientOnboardingRequest,
    PatientPreferencesUpdate,
    PatientProfileUpdate,
    RecordUpdateRequest,
    RecordVerifyRequest,
)
from ..security import iso, require_patient
from ..services.agents import build_context_items, run_document_pipeline
from ..services.audit import log_audit, notify
from ..services.codes import generate_member_code, generate_prescription_code, generate_record_code
from ..services.extractors import compute_range_status, normalize_test_name, parse_date_flexible
from ..services.lab_explanations import get_lab_explanation
from ..services.medications import build_today_schedule, medication_dict, today_iso
from ..services.ocr import extract_text_from_file
from ..services.patient_data import collect_patient_context, family_filter, get_owned_family
from ..services.pdf import DEFAULT_SECTIONS, build_summary_pdf
from ..services.retrieval import retrieve_medical, sync_patient_chunks, sync_record_chunks
from ..services.storage import read_upload, safe_filename, storage
from .auth_helpers import patient_profile_dict

router = APIRouter(prefix="/api/patient", tags=["patient"])

STATUS_LABELS = {
    "verified": "Patient-verified",
    "manual": "Patient-reported manual entry",
    "needs_review": "Awaiting patient verification",
    "ocr_unavailable": "OCR unavailable - awaiting manual entry",
    "uploaded": "Processing",
    "failed": "Processing failed",
}

CATEGORY_LABELS = {
    "prescription": "Prescription",
    "lab_report": "Laboratory report",
    "medical_certificate": "Medical certificate",
    "radiology_report": "Radiology report",
    "discharge_summary": "Discharge summary",
    "other": "Other document",
}


# ------------------------------------------------------------------ helpers
def _get_profile(db: Session, user: User) -> PatientProfile:
    profile = db.query(PatientProfile).filter(PatientProfile.user_id == user.id).first()
    if not profile:
        raise HTTPException(status_code=409, detail="Patient profile is not initialised. Please sign in again.")
    return profile


def _validate_category(category: Optional[str], *, allow_none: bool = False) -> Optional[str]:
    if category in (None, "", "auto"):
        return None if allow_none else "other"
    if category not in RECORD_CATEGORIES:
        raise HTTPException(status_code=400, detail=f"Invalid record category. Allowed: {', '.join(RECORD_CATEGORIES)}")
    return category


def _validate_date(value: Optional[str], field: str = "date") -> Optional[str]:
    if value is None or str(value).strip() == "":
        return None
    parsed = parse_date_flexible(value)
    if not parsed:
        raise HTTPException(status_code=400, detail=f"Invalid {field}. Use YYYY-MM-DD format.")
    return parsed


def _check_family(db: Session, user: User, family_profile_id: Optional[str]) -> None:
    if family_profile_id:
        get_owned_family(db, user.id, family_profile_id)


def _owned_record(db: Session, user: User, record_id: str) -> MedicalRecord:
    rec = db.get(MedicalRecord, record_id)
    if not rec or rec.is_deleted or rec.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Record not found.")
    return rec


def _doc_dict(d: MedicalDocument) -> dict:
    return {
        "id": d.id, "filename_original": d.filename_original, "mime_type": d.mime_type,
        "size_bytes": d.size_bytes, "page_count": d.page_count,
        "ocr_confidence": d.ocr_confidence, "sha256": d.sha256, "created_at": iso(d.created_at),
    }


def _find_duplicate_document(db: Session, user: User, sha256: str, family_profile_id: Optional[str]):
    q = db.query(MedicalDocument).join(MedicalRecord, MedicalRecord.id == MedicalDocument.record_id).filter(
        MedicalRecord.owner_user_id == user.id,
        MedicalRecord.is_deleted.is_(False),
        MedicalDocument.sha256 == sha256,
    )
    if family_profile_id:
        q = q.filter(MedicalRecord.family_profile_id == family_profile_id)
    else:
        q = q.filter(MedicalRecord.family_profile_id.is_(None))
    return q.first()


def _sync_patient_chunks(db: Session, user: User, family_profile_id: Optional[str]) -> None:
    try:
        db.flush()
        ctx = collect_patient_context(db, user.id, family_profile_id)
        items = build_context_items(ctx)
        sync_patient_chunks(db, user.id, family_profile_id, items)
    except Exception:
        # Retrieval indexing must never block saving verified records.
        pass


def _sanitize_ocr_meta(meta: Optional[dict]) -> Optional[dict]:
    if not isinstance(meta, dict):
        return meta
    clean = dict(meta)
    dual = clean.get("dual_ocr")
    if isinstance(dual, dict):
        clean["dual_ocr"] = {
            k: v for k, v in dual.items() if k not in ("original", "processed")
        } | {
            "original_confidence": (dual.get("original") or {}).get("confidence") if isinstance(dual.get("original"), dict) else dual.get("original_confidence"),
            "processed_confidence": (dual.get("processed") or {}).get("confidence") if isinstance(dual.get("processed"), dict) else dual.get("processed_confidence"),
        }
    return clean


def prescription_dict(p: Prescription) -> dict:
    return {
        "id": p.id, "prescription_code": p.prescription_code, "record_id": p.record_id,
        "owner_user_id": p.owner_user_id, "family_profile_id": p.family_profile_id,
        "doctor_user_id": p.doctor_user_id, "doctor_name": p.doctor_name_text, "doctor_pmdc": p.doctor_pmdc_text,
        "patient_name": p.patient_name, "prescription_date": p.prescription_date, "status": p.status,
        "version": p.version, "parent_prescription_id": p.parent_prescription_id,
        "consultation_id": p.consultation_id, "notes": p.notes, "follow_up_date": p.follow_up_date,
        "signature_name": p.signature_name, "signed_at": iso(p.signed_at),
        "created_by_role": p.created_by_role, "created_at": iso(p.created_at), "updated_at": iso(p.updated_at),
        "items": [
            {
                "id": i.id, "medicine_name": i.medicine_name, "strength": i.strength, "dose": i.dose,
                "frequency": i.frequency, "duration": i.duration, "route": i.route,
                "special_instructions": i.special_instructions, "uncertain_fields": i.uncertain_fields or [],
                "field_confidence": i.field_confidence, "source_text": i.source_text,
                "verified": i.verified, "sort_order": i.sort_order,
            }
            for i in p.items
        ],
    }


def lab_report_dict(db: Session, lab: LaboratoryReport) -> dict:
    results = db.query(LaboratoryResult).filter(LaboratoryResult.lab_report_id == lab.id).all()
    return {
        "id": lab.id, "record_id": lab.record_id, "family_profile_id": lab.family_profile_id,
        "lab_name": lab.lab_name, "report_date": lab.report_date, "summary": lab.summary,
        "created_at": iso(lab.created_at),
        "results": [
            {
                "id": r.id, "test_name": r.test_name, "test_name_normalized": r.test_name_normalized,
                "result_value": r.result_value, "unit": r.unit, "reference_range": r.reference_range,
                "abnormal_flag": r.abnormal_flag, "range_status": r.range_status,
                "uncertain": r.uncertain, "source_text": r.source_text,
            }
            for r in results
        ],
    }


def record_summary(rec: MedicalRecord) -> dict:
    analysis = rec.ai_analysis or {}
    return {
        "id": rec.id, "record_code": rec.record_code, "category": rec.category,
        "category_label": CATEGORY_LABELS.get(rec.category, rec.category), "title": rec.title,
        "document_date": rec.document_date, "uploaded_at": iso(rec.uploaded_at),
        "processing_status": rec.processing_status,
        "status_label": STATUS_LABELS.get(rec.processing_status, rec.processing_status),
        "source": rec.source, "family_profile_id": rec.family_profile_id,
        "verified_at": iso(rec.verified_at),
        "ai_mode": analysis.get("mode") if isinstance(analysis, dict) else None,
        "requires_review": rec.processing_status in ("needs_review", "ocr_unavailable", "uploaded"),
        "warning_count": len(analysis.get("warnings", [])) if isinstance(analysis, dict) else 0,
        "documents": [_doc_dict(d) for d in rec.documents],
    }


def record_detail(db: Session, rec: MedicalRecord) -> dict:
    data = record_summary(rec)
    rx = db.query(Prescription).filter(Prescription.record_id == rec.id).first()
    lab = db.query(LaboratoryReport).filter(LaboratoryReport.record_id == rec.id).first()
    data.update({
        "extracted_text": rec.extracted_text, "ocr_meta": rec.ocr_meta,
        "processing_message": rec.processing_message,
        "ai_analysis": rec.ai_analysis, "verified_data": rec.verified_data,
        "record_date_source": rec.record_date_source,
        "prescription": prescription_dict(rx) if rx else None,
        "lab_report": lab_report_dict(db, lab) if lab else None,
        "verified_by": rec.verified_by_user_id,
    })
    if rec.family_profile_id:
        fam = db.get(FamilyProfile, rec.family_profile_id)
        data["family_member"] = {"id": fam.id, "full_name": fam.full_name, "relation": fam.relation} if fam else None
    return data


def _add_audit_patient(db: Session, request: Request, user: User, action: str, **kw):
    log_audit(
        db, actor=user, action=action, patient_owner_user_id=user.id,
        ip_address=request.client.host if request and request.client else None,
        user_agent=request.headers.get("user-agent") if request else None, **kw,
    )


# ------------------------------------------------------------------ profile
@router.get("/profile")
def get_profile(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    profile = _get_profile(db, user)
    ctx = collect_patient_context(db, user.id)
    return {"profile": patient_profile_dict(profile), "allergies": ctx["allergies"], "conditions": ctx["conditions"],
            "email": user.email, "picture_url": user.picture_url}


def _save_profile_fields(profile: PatientProfile, body) -> None:
    for field in (
        "full_name", "date_of_birth", "age_years", "gender", "blood_group", "phone", "city", "photo_url",
        "emergency_contact_name", "emergency_contact_phone",
    ):
        if hasattr(body, field) and getattr(body, field) is not None or (hasattr(body, field) and body.model_fields_set and field in body.model_fields_set and getattr(body, field) is None):
            value = getattr(body, field)
            if field == "date_of_birth" and value not in (None, ""):
                value = _validate_date(value, "date of birth")
            setattr(profile, field, value)
    if body.gender is not None:
        profile.gender = body.gender.strip() or None
    if profile.full_name is not None:
        profile.full_name = profile.full_name.strip() or None


def _replace_allergies(db: Session, user: User, allergies: list[AllergyIn], family_profile_id: Optional[str] = None) -> None:
    q = db.query(Allergy).filter(Allergy.owner_user_id == user.id)
    q = q.filter(Allergy.family_profile_id == family_profile_id) if family_profile_id else q.filter(Allergy.family_profile_id.is_(None))
    for row in q.all():
        db.delete(row)
    db.flush()
    seen = set()
    for a in allergies:
        name = a.allergen.strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        db.add(Allergy(owner_user_id=user.id, family_profile_id=family_profile_id, allergen=name,
                       reaction=a.reaction, severity=a.severity, source="patient_reported"))


def _replace_conditions(db: Session, user: User, conditions: list[ConditionIn], family_profile_id: Optional[str] = None) -> None:
    q = db.query(MedicalCondition).filter(MedicalCondition.owner_user_id == user.id, MedicalCondition.source == "patient_reported")
    q = q.filter(MedicalCondition.family_profile_id == family_profile_id) if family_profile_id else q.filter(MedicalCondition.family_profile_id.is_(None))
    for row in q.all():
        db.delete(row)
    db.flush()
    seen = set()
    for c in conditions:
        name = c.name.strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        db.add(MedicalCondition(
            owner_user_id=user.id, family_profile_id=family_profile_id, name=name,
            diagnosed_date=_validate_date(c.diagnosed_date, "diagnosis date") if c.diagnosed_date else None,
            notes=c.notes, status=c.status or "active", source="patient_reported", recorded_by_user_id=user.id,
        ))


def _patient_completion(profile: PatientProfile) -> dict:
    checks = {
        "full_name": bool(profile.full_name),
        "dob_or_age": bool(profile.date_of_birth or profile.age_years is not None),
        "gender": bool(profile.gender),
        "blood_group": bool(profile.blood_group),
        "phone": bool(profile.phone),
        "city": bool(profile.city),
        "emergency_contact": bool(profile.emergency_contact_phone or profile.emergency_contact_name),
        "photo": bool(profile.photo_url),
    }
    missing = [k for k, v in checks.items() if not v]
    return {"percent": round(100 * sum(checks.values()) / len(checks)), "checks": checks, "missing": missing}


@router.post("/onboarding")
def patient_onboarding(body: PatientOnboardingRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    profile = _get_profile(db, user)
    _save_profile_fields(profile, body)
    if body.known_allergies is not None:
        _replace_allergies(db, user, body.known_allergies)
    if body.existing_conditions is not None:
        _replace_conditions(db, user, body.existing_conditions)
    if profile.full_name and (profile.date_of_birth or profile.age_years is not None) and profile.gender:
        profile.onboarding_complete = True
    db.commit()
    db.refresh(profile)
    ctx = collect_patient_context(db, user.id)
    return {"profile": patient_profile_dict(profile), "allergies": ctx["allergies"], "conditions": ctx["conditions"],
            "completion": _patient_completion(profile)}


@router.patch("/profile")
def update_profile(body: PatientProfileUpdate, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    profile = _get_profile(db, user)
    _save_profile_fields(profile, body)
    if body.known_allergies is not None:
        _replace_allergies(db, user, body.known_allergies)
    if body.existing_conditions is not None:
        _replace_conditions(db, user, body.existing_conditions)
    if profile.full_name and (profile.date_of_birth or profile.age_years is not None) and profile.gender:
        profile.onboarding_complete = True
    db.commit()
    db.refresh(profile)
    ctx = collect_patient_context(db, user.id)
    return {"profile": patient_profile_dict(profile), "allergies": ctx["allergies"], "conditions": ctx["conditions"],
            "completion": _patient_completion(profile)}


# ------------------------------------------------------------------ dashboard
@router.get("/dashboard")
def dashboard(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    profile = _get_profile(db, user)
    ctx = collect_patient_context(db, user.id)
    today = today_iso()
    doses = build_today_schedule(db, user.id)
    upcoming = [d for d in doses if d["status"] == "pending"]
    recent_labs = ctx["labs"][:3]
    recent_visits = ctx["consultations"][:3]
    active_prescriptions = [p for p in ctx["prescriptions"] if p["status"] in ("verified", "signed")]
    verified_records = [r for r in ctx["records"] if r["processing_status"] == "verified"]
    pending_review = [r for r in ctx["records"] if r["processing_status"] in ("needs_review", "ocr_unavailable")]
    since = (datetime.now(timezone.utc) - timedelta(days=7))
    acts = family_filter(db.query(HealthActivity), HealthActivity, user.id, None).filter(
        HealthActivity.recorded_at >= since
    ).all()
    activity_summary = {}
    for a in acts:
        bucket = activity_summary.setdefault(a.activity_type, {"total": 0.0, "count": 0, "unit": a.unit})
        if a.value is not None:
            bucket["total"] = round(bucket["total"] + a.value, 2)
        bucket["count"] += 1
    unread_notifs = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()
    unread_list = db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).order_by(
        Notification.created_at.desc()).limit(5).all()
    from ..services.access import active_permissions_for
    perms = active_permissions_for(db, user.id)
    db.commit()  # persist any expired-permission status updates
    taken_today = sum(1 for d in doses if d["status"] == "taken")
    return {
        "patient": patient_profile_dict(profile),
        "completion": _patient_completion(profile),
        "stats": {
            "total_records": len(ctx["records"]),
            "verified_records": len(verified_records),
            "pending_review": len(pending_review),
            "active_prescriptions": len(active_prescriptions),
            "active_medications": sum(1 for m in ctx["medications"] if m["status"] == "active"),
            "today_doses_total": len(doses),
            "today_doses_taken": taken_today,
            "upcoming_reminders": len(upcoming),
            "lab_reports": len(ctx["labs"]),
            "consultations": len(ctx["consultations"]),
            "family_profiles": db.query(FamilyProfile).filter(FamilyProfile.owner_user_id == user.id).count(),
            "active_doctor_grants": len(perms),
            "unread_notifications": unread_notifs,
        },
        "today_schedule": doses,
        "upcoming_reminders": [d for d in upcoming if d.get("time")][:6],
        "recent_labs": [
            {"id": l["id"], "record_id": l["record_id"], "lab_name": l["lab_name"], "report_date": l["report_date"],
             "result_count": len(l["results"]),
             "flagged_count": sum(1 for r in l["results"] if r.get("abnormal_flag") in ("High", "Low", "Abnormal", "Positive", "Reactive"))}
            for l in recent_labs
        ],
        "recent_visits": [
            {"id": c["id"], "consultation_date": c["consultation_date"], "doctor_name": c["doctor_name"],
             "chief_complaint": c["chief_complaint"], "assessment": c["assessment"]}
            for c in recent_visits
        ],
        "recent_records": [
            {"id": r["id"], "record_code": r["record_code"], "title": r["title"], "category": r["category"],
             "document_date": r["document_date"], "processing_status": r["processing_status"]}
            for r in ctx["records"][:5]
        ],
        "activity_summary_7d": activity_summary,
        "appointments": [
            {"id": a["id"], "scheduled_at": a["scheduled_at"].isoformat() if a["scheduled_at"] else None,
             "reason": a["reason"], "status": a["status"]}
            for a in ctx["appointments"]
        ],
        "notifications": [
            {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "link": n.link,
             "created_at": iso(n.created_at), "read_at": iso(n.read_at)}
            for n in unread_list
        ],
        "today": today,
        "conditions": ctx["conditions"],
        "allergies": ctx["allergies"],
    }


# ------------------------------------------------------------------ records: upload / manual / list
@router.post("/records/check-duplicate")
async def check_duplicate_document(
    file: UploadFile = File(...),
    family_profile_id: Optional[str] = Form(None),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    data, _mime = await read_upload(file)
    digest = hashlib.sha256(data).hexdigest()
    existing = _find_duplicate_document(db, user, digest, family_profile_id)
    if not existing:
        return {"is_duplicate": False, "sha256": digest, "existing": None}
    rec = db.get(MedicalRecord, existing.record_id)
    return {
        "is_duplicate": True, "sha256": digest,
        "existing": {
            "record_id": existing.record_id, "document_id": existing.id,
            "record_code": rec.record_code if rec else None,
            "title": rec.title if rec else None,
            "uploaded_at": iso(existing.created_at),
        },
    }


@router.post("/records/upload")
async def upload_record(
    request: Request,
    file: UploadFile = File(...),
    category: Optional[str] = Form(None),
    title: Optional[str] = Form(None),
    document_date: Optional[str] = Form(None),
    family_profile_id: Optional[str] = Form(None),
    force: bool = Form(False),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    hint = _validate_category(category, allow_none=True)
    date_val = _validate_date(document_date, "document date")
    data, mime = await read_upload(file)
    filename = safe_filename(file.filename)
    digest = hashlib.sha256(data).hexdigest()
    duplicate = _find_duplicate_document(db, user, digest, family_profile_id)
    if duplicate and not force:
        existing_rec = db.get(MedicalRecord, duplicate.record_id)
        raise HTTPException(
            status_code=409,
            detail=(
                "Duplicate document detected (identical SHA-256 fingerprint). This file is already stored as "
                f"record {existing_rec.record_code if existing_rec else duplicate.record_id}"
                f"{' — ' + existing_rec.title if existing_rec and existing_rec.title else ''}. "
                "Submit again with force=true to keep another copy."
            ),
        )

    rec = MedicalRecord(
        record_code=generate_record_code(db), owner_user_id=user.id, family_profile_id=family_profile_id,
        category=hint or "other", title=(title or "").strip() or filename, document_date=date_val,
        processing_status="uploaded", source="upload", created_by_user_id=user.id,
    )
    db.add(rec)
    db.flush()

    doc_id = str(uuid.uuid4())
    key = storage.save_bytes(rec.id, filename, data, mime, doc_id)
    doc = MedicalDocument(
        id=doc_id, record_id=rec.id, filename_original=filename, storage_key=key, mime_type=mime,
        size_bytes=len(data), sha256=digest, uploaded_by_user_id=user.id,
    )
    db.add(doc)
    db.flush()

    text_info = extract_text_from_file(storage.path(key), mime, db=db, user_id=user.id)
    pages = text_info.get("pages")
    if pages:
        doc.page_count = pages
    doc.ocr_confidence = text_info.get("confidence")
    rec.extracted_text = text_info.get("text") or None
    rec.ocr_meta = {
        "method": text_info.get("method"), "pages": pages, "warning": text_info.get("warning"),
        "confidence": text_info.get("confidence"),
        "details": _sanitize_ocr_meta(text_info.get("ocr_meta")),
        "duplicate_forced": bool(duplicate and force),
    }
    text = (text_info.get("text") or "").strip()

    if text:
        analysis = run_document_pipeline(db, text=text, category_hint=hint, user_id=user.id, record_id=rec.id, ocr_meta=rec.ocr_meta)
        rec.ai_analysis = analysis
        rec.processing_status = "needs_review"
        detected = analysis.get("detected_category") or "other"
        if not hint and detected != "other":
            rec.category = detected
            if not (title or "").strip():
                rec.title = f"{CATEGORY_LABELS.get(detected, detected)}: {filename}"
        fields = analysis.get("fields") or {}
        extracted_date = fields.get("prescription_date") if detected == "prescription" else fields.get("report_date") or fields.get("document_date")
        if not rec.document_date and extracted_date:
            rec.document_date = extracted_date
            rec.record_date_source = "ai_extracted"
        confidence_note = ""
        if text_info.get("confidence") is not None:
            confidence_note = f" OCR confidence: {round(text_info['confidence'] * 100)}%."
        rec.processing_message = (
            f"Text extracted ({text_info.get('method')}).{confidence_note} AI/deterministic analysis completed and requires your verification "
            f"before anything is saved as verified medical information."
        )
    else:
        warning = text_info.get("warning") or "No readable text could be extracted."
        rec.processing_status = "ocr_unavailable"
        rec.processing_message = warning
    sync_record_chunks(db, rec)
    _sync_patient_chunks(db, user, family_profile_id)
    _add_audit_patient(db, request, user, "record_uploaded", resource_type="medical_record", resource_id=rec.id)
    db.commit()
    db.refresh(rec)
    return record_detail(db, rec)


@router.post("/records/manual")
def create_manual_record(body: ManualRecordRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, body.family_profile_id)
    category = _validate_category(body.category)
    date_val = _validate_date(body.document_date, "document date")
    rec = MedicalRecord(
        record_code=generate_record_code(db), owner_user_id=user.id, family_profile_id=body.family_profile_id,
        category=category, title=body.title.strip(), document_date=date_val, processing_status="manual",
        source="manual", created_by_user_id=user.id, verified_by_user_id=user.id, verified_at=utcnow(),
    )
    db.add(rec)
    db.flush()
    verify_payload = body.verified_data or {}
    if body.notes:
        verify_payload.setdefault("summary", body.notes)
    if category in ("prescription", "lab_report") and (
        verify_payload.get("medicines") or verify_payload.get("results")
    ):
        _apply_verified_data(db, rec, verify_payload, user, category)
    else:
        rec.verified_data = {"summary": verify_payload.get("summary") or body.notes, **verify_payload}
    rec.processing_message = "Manually entered by the patient (patient-reported; not clinically verified)."
    sync_record_chunks(db, rec)
    _sync_patient_chunks(db, user, body.family_profile_id)
    db.commit()
    db.refresh(rec)
    return record_detail(db, rec)


def _apply_verified_data(db: Session, rec: MedicalRecord, fields: dict[str, Any], user: User, category: str) -> None:
    """Convert patient-confirmed structured data into Prescription/Lab records."""
    fields = dict(fields or {})
    if category == "prescription":
        meds_raw = fields.get("medicines")
        if not isinstance(meds_raw, list):
            raise HTTPException(status_code=400, detail="Prescription verification requires a 'medicines' list.")
        ai_fields = {k: v for k, v in ((rec.ai_analysis or {}).get("fields") or {}).items()}
        ai_meds = ai_fields.get("medicines") if isinstance(ai_fields.get("medicines"), list) else []
        ai_by_name = {
            str(m.get("medicine_name") or "").strip().lower(): m
            for m in ai_meds if isinstance(m, dict)
        }
        clean_meds = []
        for idx, m in enumerate(meds_raw):
            if not isinstance(m, dict):
                continue
            name = str(m.get("medicine_name") or "").strip()
            if not name:
                raise HTTPException(status_code=400, detail=f"Medicine #{idx + 1} is missing a medicine name.")
            ai_med = ai_by_name.get(name.lower()) or (ai_meds[idx] if idx < len(ai_meds) and isinstance(ai_meds[idx], dict) else {})
            field_conf = m.get("field_confidence")
            if not isinstance(field_conf, dict):
                field_conf = ai_med.get("field_confidence") if isinstance(ai_med.get("field_confidence"), dict) else None
            source_text = m.get("source_text") or m.get("source_line") or ai_med.get("source_text") or ai_med.get("source_line")
            clean_meds.append({
                "medicine_name": name[:200],
                "strength": (str(m["strength"]).strip() or None) if m.get("strength") else None,
                "dose": (str(m["dose"]).strip() or None) if m.get("dose") else None,
                "frequency": (str(m["frequency"]).strip() or None) if m.get("frequency") else None,
                "duration": (str(m["duration"]).strip() or None) if m.get("duration") else None,
                "route": (str(m["route"]).strip() or None) if m.get("route") else None,
                "special_instructions": (str(m["special_instructions"]).strip() or None) if m.get("special_instructions") else None,
                "field_confidence": field_conf,
                "source_text": str(source_text)[:500] if source_text else None,
            })
        if not clean_meds:
            raise HTTPException(status_code=400, detail="At least one medicine with a name is required.")
        rx_date = _validate_date(fields.get("prescription_date"), "prescription date") or rec.document_date
        fields.update({
            "doctor_name": (str(fields["doctor_name"]).strip() or None) if fields.get("doctor_name") else None,
            "prescription_date": rx_date,
            "medicines": clean_meds,
            "field_confidence": fields.get("field_confidence") or ai_fields.get("field_confidence") or {},
            "field_confidence_scores": fields.get("field_confidence_scores") or ai_fields.get("field_confidence_scores") or {},
            "field_sources": fields.get("field_sources") or ai_fields.get("field_sources") or {},
        })
        rx = db.query(Prescription).filter(Prescription.record_id == rec.id, Prescription.owner_user_id == user.id).first()
        if rx and rx.created_by_role != "patient":
            raise HTTPException(status_code=409, detail="This record is linked to a clinician-issued prescription and cannot be overwritten.")
        if not rx:
            rx = Prescription(
                prescription_code=generate_prescription_code(db), record_id=rec.id, owner_user_id=user.id,
                family_profile_id=rec.family_profile_id, created_by_role="patient", created_by_user_id=user.id,
            )
            db.add(rx)
            db.flush()
        else:
            for item in list(rx.items):
                db.delete(item)
            db.flush()
        rx.doctor_name_text = fields.get("doctor_name")
        rx.doctor_pmdc_text = fields.get("doctor_pmdc")
        rx.patient_name = fields.get("patient_name")
        rx.prescription_date = rx_date
        rx.notes = fields.get("notes")
        rx.follow_up_date = _validate_date(fields.get("follow_up_date"), "follow-up date") if fields.get("follow_up_date") else None
        rx.status = "verified"
        for idx, m in enumerate(clean_meds):
            db.add(PrescriptionItem(
                prescription_id=rx.id, medicine_name=m["medicine_name"], strength=m["strength"], dose=m["dose"],
                frequency=m["frequency"], duration=m["duration"], route=m["route"],
                special_instructions=m["special_instructions"], verified=True, sort_order=idx,
                field_confidence=m.get("field_confidence"), source_text=m.get("source_text"),
            ))
        rec.document_date = fields.get("prescription_date") or rec.document_date
    elif category == "lab_report":
        results_raw = fields.get("results")
        if not isinstance(results_raw, list):
            raise HTTPException(status_code=400, detail="Laboratory verification requires a 'results' list.")
        clean_results = []
        allowed_flags = {"high": "High", "low": "Low", "normal": "Normal", "abnormal": "Abnormal",
                         "positive": "Positive", "negative": "Negative", "reactive": "Reactive", "non-reactive": "Non-reactive"}
        for idx, r in enumerate(results_raw):
            if not isinstance(r, dict):
                continue
            name = str(r.get("test_name") or "").strip()
            if not name:
                raise HTTPException(status_code=400, detail=f"Result #{idx + 1} is missing a test name.")
            value = r.get("result_value")
            value = str(value).strip() if value is not None else ""
            if value == "":
                raise HTTPException(status_code=400, detail=f"Result '{name}' is missing a value.")
            flag_raw = str(r.get("abnormal_flag") or "").strip().lower()
            flag = allowed_flags.get(flag_raw)
            if flag_raw and not flag:
                raise HTTPException(status_code=400, detail=f"Invalid abnormal flag '{r.get('abnormal_flag')}' for '{name}'.")
            ref_range = (str(r["reference_range"]).strip()[:100] or None) if r.get("reference_range") else None
            clean_results.append({
                "test_name": name[:200], "test_name_normalized": normalize_test_name(name)[:200],
                "result_value": value[:100],
                "unit": (str(r["unit"]).strip()[:60] or None) if r.get("unit") else None,
                "reference_range": ref_range,
                "abnormal_flag": flag,
                "range_status": r.get("range_status") or compute_range_status(value[:100], ref_range),
                "source_text": str(r.get("source_text"))[:400] if r.get("source_text") else None,
            })
        if not clean_results:
            raise HTTPException(status_code=400, detail="At least one laboratory result is required.")
        lab_date = _validate_date(fields.get("report_date"), "report date") or rec.document_date
        fields.update({"report_date": lab_date, "results": clean_results})
        lab = db.query(LaboratoryReport).filter(LaboratoryReport.record_id == rec.id, LaboratoryReport.owner_user_id == user.id).first()
        if not lab:
            lab = LaboratoryReport(record_id=rec.id, owner_user_id=user.id, family_profile_id=rec.family_profile_id)
            db.add(lab)
            db.flush()
        else:
            for r in list(lab.results):
                db.delete(r)
            db.flush()
        lab.lab_name = str(fields["lab_name"]).strip()[:200] if fields.get("lab_name") else None
        lab.report_date = lab_date
        lab.summary = fields.get("summary") or (
            f"Lab report dated {lab_date or 'unknown date'}: {len(clean_results)} verified result(s)."
        )
        for r in clean_results:
            db.add(LaboratoryResult(
                lab_report_id=lab.id, test_name=r["test_name"], test_name_normalized=r["test_name_normalized"],
                result_value=r["result_value"], unit=r["unit"], reference_range=r["reference_range"],
                abnormal_flag=r["abnormal_flag"], range_status=r.get("range_status"),
                uncertain=False, source_text=r.get("source_text"),
            ))
        rec.document_date = lab_date or rec.document_date
    else:
        fields.setdefault("summary", "")
    rec.verified_data = fields


@router.post("/records/{record_id}/verify")
def verify_record(record_id: str, body: RecordVerifyRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rec = _owned_record(db, user, record_id)
    new_category = _validate_category(body.category) if body.category else rec.category
    if new_category not in RECORD_CATEGORIES:
        raise HTTPException(status_code=400, detail="Invalid category.")
    if body.document_date is not None:
        rec.document_date = _validate_date(body.document_date, "document date")
    if body.title:
        rec.title = body.title.strip()[:300]
    rec.category = new_category
    _apply_verified_data(db, rec, body.verified_data, user, new_category)
    rec.processing_status = "verified"
    rec.verified_at = utcnow()
    rec.verified_by_user_id = user.id
    rec.record_date_source = "patient"
    rec.processing_message = "Verified by the patient. Original extracted text and AI proposal are preserved separately."
    if new_category in ("prescription", "lab_report"):
        verify_note = (
            "You can now confirm medicine instructions in Medications to create a schedule."
            if new_category == "prescription" else "Your laboratory results are saved and available for trends."
        )
        notify(db, user.id, "Record verified", f"'{rec.title}' was verified. {verify_note}", kind="record",
               link=f"/patient/records/{rec.id}")
    db.flush()
    sync_record_chunks(db, rec)
    _sync_patient_chunks(db, user, rec.family_profile_id)
    db.commit()
    db.refresh(rec)
    return record_detail(db, rec)


@router.patch("/records/{record_id}")
def update_record(record_id: str, body: RecordUpdateRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rec = _owned_record(db, user, record_id)
    if body.title is not None:
        rec.title = body.title.strip()[:300] or rec.title
    if body.category is not None:
        rec.category = _validate_category(body.category)
    if body.document_date is not None:
        rec.document_date = _validate_date(body.document_date, "document date")
    sync_record_chunks(db, rec)
    _sync_patient_chunks(db, user, rec.family_profile_id)
    db.commit()
    db.refresh(rec)
    return record_detail(db, rec)


@router.get("/records")
def list_records(
    category: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    q: Optional[str] = None,
    doctor: Optional[str] = None,
    lab: Optional[str] = None,
    medicine: Optional[str] = None,
    family_profile_id: Optional[str] = None,
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    query = family_filter(db.query(MedicalRecord), MedicalRecord, user.id, family_profile_id).filter(
        MedicalRecord.is_deleted.is_(False)
    )
    if category:
        query = query.filter(MedicalRecord.category == _validate_category(category))
    if date_from:
        query = query.filter(MedicalRecord.document_date >= _validate_date(date_from, "date_from"))
    if date_to:
        query = query.filter(MedicalRecord.document_date <= _validate_date(date_to, "date_to"))

    json_text = func.lower(func.coalesce(cast(MedicalRecord.verified_data, Text), "") + " " +
                           func.coalesce(cast(MedicalRecord.ai_analysis, Text), "") + " " +
                           func.coalesce(cast(MedicalRecord.extracted_text, Text), "") + " " +
                           func.coalesce(MedicalRecord.title, ""))
    if q:
        needle = f"%{q.lower().strip()}%"
        query = query.filter(or_(func.lower(MedicalRecord.title).like(needle),
                                 func.lower(MedicalRecord.record_code).like(needle), json_text.like(needle)))
    for term, param in ((doctor, doctor), (lab, lab), (medicine, medicine)):
        if term:
            query = query.filter(json_text.like(f"%{term.lower().strip()}%"))

    total = query.count()
    rows = query.order_by(MedicalRecord.document_date.desc(), MedicalRecord.uploaded_at.desc()).offset(
        (page - 1) * limit).limit(limit).all()
    return {"items": [record_summary(r) for r in rows], "total": total, "page": page, "limit": limit}


@router.get("/records/{record_id}")
def get_record(record_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rec = _owned_record(db, user, record_id)
    return record_detail(db, rec)


@router.get("/records/{record_id}/documents/{doc_id}")
def download_document(record_id: str, doc_id: str, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rec = _owned_record(db, user, record_id)
    doc = next((d for d in rec.documents if d.id == doc_id), None)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    path = storage.path(doc.storage_key)
    _add_audit_patient(db, request, user, "download_document", resource_type="medical_document", resource_id=doc.id)
    db.commit()
    return FileResponse(path, media_type=doc.mime_type, filename=doc.filename_original, content_disposition_type="inline",
                        headers={"Cache-Control": "private, no-store"})


@router.delete("/records/{record_id}")
def delete_record(record_id: str, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rec = _owned_record(db, user, record_id)
    doctor_rx = db.query(Prescription).filter(Prescription.record_id == rec.id, Prescription.created_by_role == "doctor").first()
    if doctor_rx:
        raise HTTPException(status_code=409, detail="This record is a signed prescription issued by a doctor and is part of your medical history; it cannot be deleted here.")
    # Remove linked patient-derived structured data for this document, then the original files.
    for rx in db.query(Prescription).filter(Prescription.record_id == rec.id, Prescription.owner_user_id == user.id).all():
        db.delete(rx)
    for lab in db.query(LaboratoryReport).filter(LaboratoryReport.record_id == rec.id, LaboratoryReport.owner_user_id == user.id).all():
        db.delete(lab)
    for d in list(rec.documents):
        storage.delete(d.storage_key)
    storage.delete_record_dir(rec.id)
    _add_audit_patient(db, request, user, "record_deleted", resource_type="medical_record", resource_id=rec.id,
                       detail=f"deleted record {rec.record_code}")
    db.delete(rec)
    db.flush()
    _sync_patient_chunks(db, user, rec.family_profile_id)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ prescriptions
@router.get("/prescriptions")
def list_prescriptions(family_profile_id: Optional[str] = None, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    q = family_filter(db.query(Prescription), Prescription, user.id, family_profile_id).order_by(
        Prescription.prescription_date.desc(), Prescription.created_at.desc())
    return {"items": [prescription_dict(p) for p in q.all()]}


@router.get("/prescriptions/{prescription_id}")
def get_prescription(prescription_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    p = db.get(Prescription, prescription_id)
    if not p or p.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Prescription not found.")
    return prescription_dict(p)


# ------------------------------------------------------------------ timeline
def build_timeline(db: Session, owner_user_id: str, family_profile_id: Optional[str] = None) -> list[dict]:
    entries: list[dict] = []
    records = family_filter(db.query(MedicalRecord), MedicalRecord, owner_user_id, family_profile_id).filter(
        MedicalRecord.is_deleted.is_(False)).all()
    record_ids = {r.id for r in records}
    for r in records:
        author = "Clinician" if r.source == "doctor" or r.created_by_user_id not in (None, owner_user_id) else "Patient"
        entries.append({
            "key": f"record:{r.id}", "type": "record", "category": r.category, "date": r.document_date or r.uploaded_at.date().isoformat(),
            "title": r.title, "subtitle": f"{CATEGORY_LABELS.get(r.category, r.category)} • {r.record_code}",
            "source": "Patient upload" if r.source == "upload" else "Manual entry" if r.source == "manual" else "Clinician",
            "author": author,
            "verification_status": r.processing_status,
            "verification_label": STATUS_LABELS.get(r.processing_status, r.processing_status),
            "record_id": r.id,
        })
    for p in family_filter(db.query(Prescription), Prescription, owner_user_id, family_profile_id).all():
        if p.record_id in record_ids:
            continue
        if p.status == "draft":
            continue
        entries.append({
            "key": f"rx:{p.id}", "type": "prescription", "category": "prescription",
            "date": p.prescription_date or p.created_at.date().isoformat(), "title": f"Prescription {p.prescription_code}",
            "subtitle": " • ".join(i.medicine_name for i in p.items)[:200] or "No items", "source": "Clinician prescription",
            "author": p.doctor_name_text or ("Doctor" if p.created_by_role == "doctor" else "Patient"),
            "verification_status": "clinician_confirmed" if p.status == "signed" else "patient_verified",
            "verification_label": "Clinician-signed" if p.status == "signed" else "Patient-verified", "record_id": p.record_id,
        })
    for lab in family_filter(db.query(LaboratoryReport), LaboratoryReport, owner_user_id, family_profile_id).all():
        if lab.record_id in record_ids:
            continue
        entries.append({
            "key": f"lab:{lab.id}", "type": "lab_report", "category": "lab_report",
            "date": lab.report_date or lab.created_at.date().isoformat(), "title": f"Laboratory report — {lab.lab_name or 'Laboratory'}",
            "subtitle": f"{len(lab.results)} result(s)", "source": "Patient upload", "author": "Patient",
            "verification_status": "verified", "verification_label": "Patient-verified", "record_id": lab.record_id,
        })
    for c in family_filter(db.query(Consultation), Consultation, owner_user_id, family_profile_id).filter(Consultation.status == "finalized").all():
        entries.append({
            "key": f"consult:{c.id}", "type": "consultation", "category": "consultation", "date": c.consultation_date,
            "title": f"Consultation — {c.doctor_name or 'Clinician'}",
            "subtitle": (c.chief_complaint or c.assessment or "Consultation")[:200],
            "source": "Doctor consultation", "author": c.doctor_name or "Clinician",
            "verification_status": "clinician_confirmed", "verification_label": "Clinician-confirmed", "record_id": None,
        })
    for cond in family_filter(db.query(MedicalCondition), MedicalCondition, owner_user_id, family_profile_id).all():
        entries.append({
            "key": f"condition:{cond.id}", "type": "condition", "category": "condition",
            "date": cond.diagnosed_date or cond.created_at.date().isoformat(), "title": cond.name,
            "subtitle": "Medical condition" + (f" — {cond.notes}" if cond.notes else ""),
            "source": "Patient profile" if cond.source == "patient_reported" else "Doctor consultation",
            "author": "Patient" if cond.source == "patient_reported" else "Clinician",
            "verification_status": cond.source,
            "verification_label": "Patient-reported" if cond.source == "patient_reported" else "Clinician-confirmed",
            "record_id": None,
        })
    for a in family_filter(db.query(Allergy), Allergy, owner_user_id, family_profile_id).all():
        entries.append({
            "key": f"allergy:{a.id}", "type": "allergy", "category": "allergy", "date": a.created_at.date().isoformat(),
            "title": f"Allergy recorded: {a.allergen}", "subtitle": f"{a.reaction or 'reaction not stated'} • {a.severity or 'severity not stated'}",
            "source": "Patient profile", "author": "Patient", "verification_status": "patient_reported",
            "verification_label": "Patient-reported", "record_id": None,
        })
    entries.sort(key=lambda e: (e["date"] or "0000-00-00", e["key"]), reverse=True)
    return entries


@router.get("/timeline")
def get_timeline(
    year: Optional[int] = None, entry_type: Optional[str] = None, q: Optional[str] = None,
    family_profile_id: Optional[str] = None, limit: int = Query(200, ge=1, le=500),
    user: User = Depends(require_patient), db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    entries = build_timeline(db, user.id, family_profile_id)
    if year:
        entries = [e for e in entries if (e["date"] or "").startswith(str(year))]
    if entry_type:
        entries = [e for e in entries if e["type"] == entry_type or e["category"] == entry_type]
    if q:
        needle = q.lower().strip()
        entries = [e for e in entries if needle in f"{e['title']} {e['subtitle']} {e['source']} {e['author']}".lower()]
    years = sorted({(e["date"] or "")[:4] for e in build_timeline(db, user.id, family_profile_id) if e["date"]}, reverse=True)
    return {"items": entries[:limit], "total": len(entries), "years": years}


# ------------------------------------------------------------------ labs
@router.get("/labs")
def list_labs(family_profile_id: Optional[str] = None, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    ctx = collect_patient_context(db, user.id, family_profile_id)
    return {"items": ctx["labs"]}


@router.get("/labs/explain")
def explain_lab_test(
    test_name: str = Query(..., min_length=1, max_length=200),
    language: str = Query("en"),
    family_profile_id: Optional[str] = None,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    ctx = collect_patient_context(db, user.id, family_profile_id)
    key = normalize_test_name(test_name)
    result = None
    for lab in ctx["labs"]:
        for r in lab["results"]:
            if r["test_name_normalized"] == key or key in r["test_name_normalized"] or r["test_name_normalized"] in key:
                result = r
                break
        if result:
            break
    if result is None:
        raise HTTPException(status_code=404, detail="No laboratory result with that test name was found in your records.")
    return get_lab_explanation(
        db, test_name=result["test_name"], result=result,
        language="ur" if language == "ur" else "en", owner_user_id=user.id,
    )


@router.get("/labs/trends")
def lab_trends(test_name: Optional[str] = None, family_profile_id: Optional[str] = None,
               user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    ctx = collect_patient_context(db, user.id, family_profile_id)
    available: dict[str, dict] = {}
    for lab in ctx["labs"]:
        for r in lab["results"]:
            key = r["test_name_normalized"]
            slot = available.setdefault(key, {"test_name": r["test_name"], "test_name_normalized": key, "count": 0, "units": set()})
            slot["count"] += 1
            if r.get("unit"):
                slot["units"].add(r["unit"])
    tests = [
        {"test_name": v["test_name"], "test_name_normalized": k, "count": v["count"], "units": sorted(v["units"])}
        for k, v in sorted(available.items())
    ]
    if not test_name:
        return {"tests": tests}
    key = normalize_test_name(test_name)
    points = []
    for lab in ctx["labs"]:
        for r in lab["results"]:
            if r["test_name_normalized"] == key:
                points.append({
                    "date": lab.get("report_date"), "value": r.get("result_value"), "unit": r.get("unit"),
                    "reference_range": r.get("reference_range"), "abnormal_flag": r.get("abnormal_flag"),
                    "range_status": r.get("range_status"),
                    "lab_name": lab.get("lab_name"), "report_id": lab["id"], "record_id": lab.get("record_id"),
                })
    points.sort(key=lambda p: (p["date"] or "", p["report_id"]))
    units = sorted({p["unit"] for p in points if p["unit"]})
    limitation = None
    series: list[dict] = []
    incompatible: list[dict] = []
    if len(points) < 2:
        limitation = "Only one measurement is on file for this test; a trend needs at least two results."
        incompatible = points
    elif len(units) > 1:
        limitation = (f"Results use different units ({', '.join(units)}), so they are not directly comparable. "
                      "They are shown separately and no trend line is drawn.")
        incompatible = points
    else:
        unit = units[0] if units else None
        for p in points:
            try:
                numeric = float(p["value"])
            except (TypeError, ValueError):
                incompatible.append(p)
                continue
            if unit is None or (p["unit"] or "").strip().lower() != unit.strip().lower():
                incompatible.append(p)
                continue
            series.append({**p, "numeric_value": numeric})
        if len(series) < 2:
            limitation = "Fewer than two numeric results share the same unit and date, so no trend can be drawn."
    return {
        "test_name": test_name, "normalized": key, "points": points, "units": units,
        "comparable": len(series) >= 2 and len(units) <= 1, "series": series,
        "incompatible": incompatible, "limitation": limitation,
        "note": "Comparison is only made between results with the same test name and identical units. Flags are those printed on the reports.",
    }


# ------------------------------------------------------------------ activities
ACTIVITY_UNITS = {
    "walking_minutes": "min", "exercise_minutes": "min", "sleep_hours": "h", "water_glasses": "glasses",
    "weight_kg": "kg", "bp_systolic": "mmHg", "bp_diastolic": "mmHg", "heart_rate": "bpm", "observation": "",
}
ACTIVITY_LABELS = {
    "walking_minutes": "Walking", "exercise_minutes": "Exercise", "sleep_hours": "Sleep", "water_glasses": "Water intake",
    "weight_kg": "Weight", "bp_systolic": "BP systolic", "bp_diastolic": "BP diastolic", "heart_rate": "Heart rate",
    "observation": "Observation",
}


def activity_dict(a: HealthActivity) -> dict:
    return {
        "id": a.id, "activity_type": a.activity_type, "label": ACTIVITY_LABELS.get(a.activity_type, a.activity_type),
        "value": a.value, "unit": a.unit, "note": a.note, "recorded_at": iso(a.recorded_at),
        "family_profile_id": a.family_profile_id, "self_reported": True,
    }


@router.get("/activities")
def list_activities(activity_type: Optional[str] = None, date_from: Optional[str] = None, date_to: Optional[str] = None,
                    family_profile_id: Optional[str] = None, limit: int = Query(100, ge=1, le=500),
                    user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    q = family_filter(db.query(HealthActivity), HealthActivity, user.id, family_profile_id)
    if activity_type:
        q = q.filter(HealthActivity.activity_type == activity_type)
    if date_from:
        start = datetime.fromisoformat(_validate_date(date_from, "date_from")).replace(tzinfo=timezone.utc)
        q = q.filter(HealthActivity.recorded_at >= start)
    if date_to:
        end = datetime.fromisoformat(_validate_date(date_to, "date_to")).replace(tzinfo=timezone.utc) + timedelta(days=1)
        q = q.filter(HealthActivity.recorded_at < end)
    rows = q.order_by(HealthActivity.recorded_at.desc()).limit(limit).all()
    return {"items": [activity_dict(a) for a in rows], "note": "Self-reported wellness information; not clinically verified."}


@router.post("/activities")
def create_activity(body: ActivityRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, body.family_profile_id)
    if body.activity_type != "observation" and body.value is None:
        raise HTTPException(status_code=400, detail="A numeric value is required for this activity type.")
    if body.activity_type == "observation" and not (body.note or "").strip():
        raise HTTPException(status_code=400, detail="Please enter an observation note.")
    recorded_at = body.recorded_at or utcnow()
    if recorded_at.tzinfo is None:
        recorded_at = recorded_at.replace(tzinfo=timezone.utc)
    if recorded_at > utcnow() + timedelta(minutes=10):
        raise HTTPException(status_code=400, detail="Recorded time cannot be in the future.")
    a = HealthActivity(
        owner_user_id=user.id, family_profile_id=body.family_profile_id, activity_type=body.activity_type,
        value=body.value, unit=body.unit or ACTIVITY_UNITS.get(body.activity_type), note=body.note,
        recorded_at=recorded_at,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return activity_dict(a)


@router.delete("/activities/{activity_id}")
def delete_activity(activity_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    a = db.get(HealthActivity, activity_id)
    if not a or a.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Activity not found.")
    db.delete(a)
    db.commit()
    return {"ok": True}


@router.get("/activities/summary")
def activities_summary(period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
                       family_profile_id: Optional[str] = None, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    now = utcnow()
    if period == "daily":
        start = now - timedelta(days=13)
    elif period == "weekly":
        start = now - timedelta(weeks=8)
    else:
        start = now - timedelta(days=365)
    rows = family_filter(db.query(HealthActivity), HealthActivity, user.id, family_profile_id).filter(
        HealthActivity.recorded_at >= start).order_by(HealthActivity.recorded_at.asc()).all()

    buckets: dict[str, dict] = {}
    def bucket_for(dt: datetime) -> tuple[str, str]:
        if period == "daily":
            return dt.date().isoformat(), dt.date().isoformat()
        if period == "weekly":
            monday = dt.date() - timedelta(days=dt.date().weekday())
            return monday.isoformat(), f"Week of {monday.isoformat()}"
        return dt.strftime("%Y-%m"), dt.strftime("%b %Y")

    # pre-fill empty buckets so charts show gaps honestly
    if period == "daily":
        for i in range(14):
            d = (now - timedelta(days=13 - i)).date().isoformat()
            buckets[d] = {"key": d, "label": d, "totals": {}, "count": 0}
    elif period == "weekly":
        for i in range(8):
            d = now - timedelta(weeks=7 - i)
            monday = (d - timedelta(days=d.weekday())).date()
            buckets.setdefault(monday.isoformat(), {"key": monday.isoformat(), "label": f"Week of {monday.isoformat()}", "totals": {}, "count": 0})
    else:
        y, m = now.year, now.month
        for _ in range(12):
            key = f"{y:04d}-{m:02d}"
            buckets[key] = {"key": key, "label": datetime(y, m, 1).strftime("%b %Y"), "totals": {}, "count": 0}
            m -= 1
            if m == 0:
                m, y = 12, y - 1

    overall: dict[str, dict] = {}
    for a in rows:
        dt = a.recorded_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        key, _label = bucket_for(dt)
        b = buckets.setdefault(key, {"key": key, "label": key, "totals": {}, "count": 0})
        b["count"] += 1
        if a.value is not None:
            b["totals"][a.activity_type] = round(b["totals"].get(a.activity_type, 0) + a.value, 2)
            ov = overall.setdefault(a.activity_type, {"total": 0.0, "count": 0, "unit": a.unit,
                                                      "label": ACTIVITY_LABELS.get(a.activity_type, a.activity_type)})
            ov["total"] = round(ov["total"] + a.value, 2)
            ov["count"] += 1
        else:
            ov = overall.setdefault(a.activity_type, {"total": 0.0, "count": 0, "unit": a.unit,
                                                      "label": ACTIVITY_LABELS.get(a.activity_type, a.activity_type)})
            ov["count"] += 1
    return {
        "period": period, "buckets": sorted(buckets.values(), key=lambda x: x["key"]), "overall": overall,
        "note": "Self-reported wellness data. It is kept separate from clinician-confirmed medical records and is not clinically verified.",
    }


# ------------------------------------------------------------------ family profiles
def family_dict(f: FamilyProfile) -> dict:
    return {
        "id": f.id, "member_code": f.member_code, "full_name": f.full_name, "relation": f.relation,
        "date_of_birth": f.date_of_birth, "age_years": f.age_years, "gender": f.gender,
        "blood_group": f.blood_group, "is_minor": f.is_minor, "guardian_name": f.guardian_name,
        "guardian_consent": f.guardian_consent, "notes": f.notes, "created_at": iso(f.created_at),
    }


@router.get("/family")
def list_family(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rows = db.query(FamilyProfile).filter(FamilyProfile.owner_user_id == user.id).order_by(FamilyProfile.created_at.asc()).all()
    return {"items": [family_dict(f) for f in rows]}


@router.post("/family")
def create_family(body: FamilyProfileRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    if body.is_minor and not (body.guardian_consent and (body.guardian_name or "").strip()):
        raise HTTPException(status_code=400, detail="For a minor profile, guardian name and explicit guardian consent are required.")
    age = body.age_years
    if age is None and body.date_of_birth:
        try:
            dob = datetime.fromisoformat(_validate_date(body.date_of_birth, "date of birth"))
            today = datetime.now(timezone.utc).date()
            age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        except Exception:
            age = None
    is_minor = body.is_minor or (age is not None and age < 18)
    if is_minor and not (body.guardian_consent and (body.guardian_name or "").strip()):
        raise HTTPException(status_code=400, detail="For a minor profile, guardian name and explicit guardian consent are required.")
    f = FamilyProfile(
        owner_user_id=user.id, member_code=generate_member_code(db), full_name=body.full_name.strip(),
        relation=body.relation.strip(), date_of_birth=_validate_date(body.date_of_birth, "date of birth") if body.date_of_birth else None,
        age_years=age, gender=body.gender, blood_group=body.blood_group, is_minor=is_minor,
        guardian_name=body.guardian_name, guardian_consent=body.guardian_consent, notes=body.notes,
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return family_dict(f)


@router.patch("/family/{family_id}")
def update_family(family_id: str, body: FamilyProfileUpdate, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    f = get_owned_family(db, user.id, family_id)
    for field in ("full_name", "relation", "age_years", "gender", "blood_group", "is_minor", "guardian_name", "guardian_consent", "notes"):
        if getattr(body, field) is not None:
            setattr(f, field, getattr(body, field))
    if body.date_of_birth is not None:
        f.date_of_birth = _validate_date(body.date_of_birth, "date of birth")
    if f.is_minor and not (f.guardian_consent and (f.guardian_name or "").strip()):
        raise HTTPException(status_code=400, detail="For a minor profile, guardian name and explicit guardian consent are required.")
    db.commit()
    db.refresh(f)
    return family_dict(f)


@router.delete("/family/{family_id}")
def delete_family(family_id: str, confirm: bool = False, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    f = get_owned_family(db, user.id, family_id)
    if not confirm:
        raise HTTPException(status_code=400, detail="Pass confirm=true to delete this family profile and its records.")
    from ..models import AccessPermission, QRAccessToken
    for model in (Medication, HealthActivity, MedicalCondition, Allergy, Consultation, Appointment, AccessPermission, QRAccessToken):
        q = db.query(model).filter(model.owner_user_id == user.id, model.family_profile_id == family_id)
        for row in q.all():
            db.delete(row)
    for rec in db.query(MedicalRecord).filter(MedicalRecord.owner_user_id == user.id, MedicalRecord.family_profile_id == family_id).all():
        for d in list(rec.documents):
            storage.delete(d.storage_key)
        storage.delete_record_dir(rec.id)
        for rx in db.query(Prescription).filter(Prescription.record_id == rec.id).all():
            db.delete(rx)
        for lab in db.query(LaboratoryReport).filter(LaboratoryReport.record_id == rec.id).all():
            db.delete(lab)
        db.delete(rec)
    for rx in db.query(Prescription).filter(Prescription.owner_user_id == user.id, Prescription.family_profile_id == family_id).all():
        db.delete(rx)
    for lab in db.query(LaboratoryReport).filter(LaboratoryReport.owner_user_id == user.id, LaboratoryReport.family_profile_id == family_id).all():
        db.delete(lab)
    db.delete(f)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ invitations from doctors
@router.get("/invitations")
def list_invitations(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    from ..models import DoctorInvitation, DoctorProfile
    rows = db.query(DoctorInvitation).filter(DoctorInvitation.email == user.email.lower()).order_by(
        DoctorInvitation.created_at.desc()).all()
    out = []
    for inv in rows:
        doctor = db.get(DoctorProfile, inv.doctor_profile_id) if inv.doctor_profile_id else None
        expired = False
        if inv.expires_at:
            exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
            expired = inv.status == "pending" and exp <= utcnow()
        out.append({
            "id": inv.id, "invite_code": inv.invite_code, "patient_name": inv.patient_name, "note": inv.note,
            "status": inv.status, "created_at": iso(inv.created_at), "expires_at": iso(inv.expires_at),
            "doctor": {"id": doctor.id, "full_name": doctor.full_name, "specialty": doctor.specialty,
                       "clinic_name": doctor.clinic_name, "verification_status": doctor.verification_status} if doctor else None,
            "expired": expired,
        })
    return {"items": out}


@router.post("/invitations/{invitation_id}/respond")
def respond_invitation(invitation_id: str, body: InvitationRespondRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    from ..models import AccessPermission, DoctorInvitation, DoctorProfile
    inv = db.get(DoctorInvitation, invitation_id)
    if not inv or inv.email.lower() != user.email.lower():
        raise HTTPException(status_code=404, detail="Invitation not found.")
    if inv.status != "pending":
        raise HTTPException(status_code=409, detail=f"This invitation is already {inv.status}.")
    if inv.expires_at:
        exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=timezone.utc)
        if exp <= utcnow():
            inv.status = "expired"
            db.commit()
            raise HTTPException(status_code=409, detail="This invitation has expired.")
    inv.responded_at = utcnow()
    if not body.accept:
        inv.status = "declined"
        notify(db, inv.doctor_user_id, "Invitation declined", "The invited patient declined the invitation.", kind="access", link="/doctor/patients")
        db.commit()
        return {"status": "declined"}
    inv.status = "accepted"
    perm_out = None
    if body.grant_access:
        doctor = db.get(DoctorProfile, inv.doctor_profile_id) if inv.doctor_profile_id else None
        if not doctor or doctor.verification_status != "verified":
            db.commit()
            raise HTTPException(status_code=409, detail="This doctor is not verified, so records cannot be shared yet. You may accept the invitation without granting access.")
        record_ids = body.record_ids or []
        if body.scope == "specific_records":
            if not record_ids:
                raise HTTPException(status_code=400, detail="Select at least one record to share.")
            for rid in record_ids:
                rec = _owned_record(db, user, rid)
                if rec.family_profile_id:
                    raise HTTPException(status_code=400, detail="Family member records require a separate explicit share for that family profile.")
        expires = body.expires_at
        if expires and expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires and expires <= utcnow():
            raise HTTPException(status_code=400, detail="Access expiry must be in the future.")
        perm = AccessPermission(
            owner_user_id=user.id, family_profile_id=None, doctor_user_id=doctor.user_id, doctor_profile_id=doctor.id,
            scope=body.scope, record_ids=record_ids if body.scope == "specific_records" else None,
            grant_reason="Accepted doctor invitation with explicit record sharing", granted_via="invitation",
            expires_at=expires, created_by_user_id=user.id,
        )
        db.add(perm)
        db.flush()
        log_audit(db, actor=user, action="permission_granted", patient_owner_user_id=user.id, permission_id=perm.id,
                  resource_type="access_permission", resource_id=perm.id, detail=f"via invitation; scope={body.scope}")
        notify(db, doctor.user_id, "Patient accepted invitation and shared records",
               "A patient accepted your invitation and granted record access within the selected scope.", kind="access",
               link=f"/doctor/patients/{user.id}")
        perm_out = {"id": perm.id, "scope": perm.scope, "expires_at": iso(perm.expires_at)}
    notify(db, inv.doctor_user_id, "Invitation accepted", "The invited patient accepted your invitation.", kind="access", link="/doctor/patients")
    db.commit()
    return {"status": "accepted", "permission": perm_out}


# ------------------------------------------------------------------ notifications
@router.get("/notifications")
def list_notifications(unread_only: bool = False, limit: int = Query(50, ge=1, le=200),
                        user: User = Depends(require_patient), db: Session = Depends(get_db)):
    q = db.query(Notification).filter(Notification.user_id == user.id)
    if unread_only:
        q = q.filter(Notification.read_at.is_(None))
    rows = q.order_by(Notification.created_at.desc()).limit(limit).all()
    return {"items": [
        {"id": n.id, "title": n.title, "body": n.body, "kind": n.kind, "link": n.link,
         "created_at": iso(n.created_at), "read_at": iso(n.read_at)} for n in rows
    ], "unread": db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).count()}


@router.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    n = db.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(status_code=404, detail="Notification not found.")
    if not n.read_at:
        n.read_at = utcnow()
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_notifications_read(user: User = Depends(require_patient), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.read_at.is_(None)).update({"read_at": utcnow()})
    db.commit()
    return {"ok": True}


@router.get("/search")
def search_records(
    q: str = Query(..., min_length=1, max_length=500),
    family_profile_id: Optional[str] = None,
    limit: int = Query(10, ge=1, le=50),
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    """Intent detection + SQL retrieval + BM25 over encrypted patient chunks (owner-scoped)."""
    _check_family(db, user, family_profile_id)
    ctx = collect_patient_context(db, user.id, family_profile_id)
    items = build_context_items(ctx)
    info = retrieve_medical(db, user.id, family_profile_id, q, items=items, limit=limit)
    results = []
    for r in info["results"][:limit]:
        results.append({
            "source_type": r.get("source_type"), "source_id": r.get("source_id"), "record_id": r.get("record_id"),
            "label": r.get("label"), "date": r.get("date") or None,
            "snippet": (r.get("text") or "")[:600],
            "score": r.get("score"), "retrieval": r.get("retrieval"),
        })
    db.commit()  # persist encrypted chunk sync
    return {
        "query": q, "intent": info["intent"], "results": results,
        "sql_hits": len(info["sql_results"]), "bm25_hits": len(info["bm25_results"]),
        "chunk_count": info["chunk_count"],
        "note": "Results are matched from your own records only. Matching text is not a diagnosis; verify against original documents.",
    }


@router.get("/insights")
def medical_record_insights(family_profile_id: Optional[str] = None, user: User = Depends(require_patient),
                            db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    ctx = collect_patient_context(db, user.id, family_profile_id)
    mark_missed = 0
    today_doses = build_today_schedule(db, user.id, family_profile_id)
    db.commit()
    verified = [r for r in ctx["records"] if r["processing_status"] in ("verified", "manual")]
    pending = [r for r in ctx["records"] if r["processing_status"] in ("needs_review", "ocr_unavailable", "uploaded", "failed")]
    labs = ctx["labs"]
    flagged_results = [
        {"test_name": r["test_name"], "result_value": r.get("result_value"), "unit": r.get("unit"),
         "reference_range": r.get("reference_range"), "abnormal_flag": r.get("abnormal_flag"),
         "range_status": r.get("range_status"), "report_date": lab.get("report_date"), "report_id": lab["id"]}
        for lab in labs for r in lab["results"]
        if r.get("abnormal_flag") in ("High", "Low", "Abnormal", "Positive", "Reactive")
        or r.get("range_status") in ("High", "Low")
    ]
    pending_labs = [
        {"test_name": r["test_name"], "report_date": lab.get("report_date")}
        for lab in labs for r in lab["results"] if r.get("uncertain")
    ]
    active_meds = [m for m in ctx["medications"] if m["status"] == "active"]
    data_gaps = []
    if not ctx["profile"].get("blood_group"):
        data_gaps.append("Blood group not recorded in profile.")
    if not ctx["allergies"]:
        data_gaps.append("No allergies recorded (absence of a record does not confirm no allergies).")
    if pending:
        data_gaps.append(f"{len(pending)} uploaded record(s) await your verification.")
    if pending_labs:
        data_gaps.append(f"{len(pending_labs)} laboratory result(s) are marked uncertain (missing unit/reference range).")
    return {
        "summary": {
            "records_total": len(ctx["records"]), "records_verified": len(verified), "records_pending": len(pending),
            "prescriptions": len(ctx["prescriptions"]), "active_medications": len(active_meds),
            "lab_reports": len(labs), "lab_results": sum(len(l["results"]) for l in labs),
            "flagged_results": len(flagged_results), "consultations": len(ctx["consultations"]),
            "allergies": len(ctx["allergies"]), "conditions": len(ctx["conditions"]),
            "today_doses_total": len(today_doses),
            "today_doses_taken": sum(1 for d in today_doses if d["status"] == "taken"),
            "today_doses_missed": sum(1 for d in today_doses if d["status"] == "missed"),
        },
        "flagged_lab_results": flagged_results[:50],
        "uncertain_lab_results": pending_labs[:50],
        "active_medications": [
            {"id": m["id"], "medicine_name": m["medicine_name"], "strength": m.get("strength"),
             "dose": m.get("dose"), "frequency": m.get("frequency"), "source": m["source"],
             "schedules": m["schedules"]}
            for m in active_meds
        ],
        "recent_records": [
            {"id": r["id"], "record_code": r["record_code"], "title": r["title"], "category": r["category"],
             "document_date": r["document_date"], "processing_status": r["processing_status"],
             "verification_label": "Patient-verified" if r["processing_status"] == "verified" else (
                 "Patient-reported" if r["processing_status"] == "manual" else "Awaiting verification")}
            for r in ctx["records"][:10]
        ],
        "data_gaps": data_gaps,
        "note": "Deterministic summary of your own records. Flags and range status come from the uploaded reports; "
                "this is not a diagnosis. Discuss abnormal results with a qualified clinician.",
    }


# ------------------------------------------------------------------ summary PDF / export / delete account
@router.get("/summary/pdf")
def summary_pdf(
    request: Request,
    profile: bool = True, allergies: bool = True, conditions: bool = True, medications: bool = True,
    prescriptions: bool = True, labs: bool = True, timeline: bool = True, consultations: bool = True,
    records: bool = True, family_profile_id: Optional[str] = None,
    language: str = Query("en"),
    user: User = Depends(require_patient), db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    include = {
        "profile": profile, "allergies": allergies, "conditions": conditions, "medications": medications,
        "prescriptions": prescriptions, "labs": labs, "timeline": timeline, "consultations": consultations,
        "records": records,
    }
    if not any(include.values()):
        raise HTTPException(status_code=400, detail="Select at least one section to include in the summary.")
    lang = (language or "en").lower()
    if lang not in ("en", "ur", "bilingual"):
        raise HTTPException(status_code=400, detail="language must be one of: en, ur, bilingual.")
    prof = _get_profile(db, user)
    pdf_bytes = build_summary_pdf(
        db, user.id, family_profile_id=family_profile_id, include=include,
        generated_by=f"Patient self-service ({prof.full_name or user.email})",
        language=lang,
    )
    _add_audit_patient(db, request, user, "export_summary_pdf", resource_type="summary_pdf",
                       detail=f"include={','.join(k for k, v in include.items() if v)}; language={lang}")
    db.commit()
    return Response(
        content=pdf_bytes, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="medifact-medical-summary-{lang}.pdf"',
                 "Cache-Control": "private, no-store"},
    )


def _build_export_payload(db: Session, user: User) -> dict:
    ctx = collect_patient_context(db, user.id)
    families = db.query(FamilyProfile).filter(FamilyProfile.owner_user_id == user.id).all()
    family_data = []
    for f in families:
        fctx = collect_patient_context(db, user.id, f.id)
        family_data.append({**family_dict(f), "allergies": fctx["allergies"], "conditions": fctx["conditions"],
                            "medications": fctx["medications"], "prescriptions": fctx["prescriptions"],
                            "labs": fctx["labs"], "consultations": fctx["consultations"],
                            "records": [{k: v for k, v in r.items() if k != "extracted_text"} for r in fctx["records"]]})
    acts = family_filter(db.query(HealthActivity), HealthActivity, user.id, None).order_by(HealthActivity.recorded_at.desc()).all()
    from ..models import AccessPermission
    perms = db.query(AccessPermission).filter(AccessPermission.owner_user_id == user.id).all()
    return {
        "exported_at": iso(utcnow()), "account": {"email": user.email, "role": user.role},
        "profile": ctx["profile"], "allergies": ctx["allergies"], "conditions": ctx["conditions"],
        "medications": [{k: v for k, v in m.items() if k != "created_at"} for m in ctx["medications"]],
        "prescriptions": ctx["prescriptions"], "labs": ctx["labs"], "consultations": ctx["consultations"],
        "records": [{**{k: v for k, v in r.items() if k != "extracted_text"}, "extracted_text": r.get("extracted_text")}
                    for r in ctx["records"]],
        "activities": [activity_dict(a) for a in acts], "family_profiles": family_data,
        "access_permissions": [{"id": p.id, "doctor_user_id": p.doctor_user_id, "family_profile_id": p.family_profile_id,
                                "scope": p.scope, "record_ids": p.record_ids, "status": p.status,
                                "granted_at": iso(p.granted_at), "expires_at": iso(p.expires_at)} for p in perms],
        "note": "This export contains your personal health data. Store it securely.",
    }


@router.get("/export")
def export_data(request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    export = _build_export_payload(db, user)
    _add_audit_patient(db, request, user, "data_export", resource_type="account")
    db.commit()
    return JSONResponse(content=jsonable_encoder(export),
                        headers={"Content-Disposition": 'attachment; filename="medifact-data-export.json"'})


@router.get("/export/archive")
def export_archive(request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    """Complete data portability: JSON export + every original uploaded document in a ZIP archive."""
    export = _build_export_payload(db, user)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("medifact-data-export.json", json.dumps(jsonable_encoder(export), indent=2, ensure_ascii=False))
        manifest = []
        records = db.query(MedicalRecord).filter(
            MedicalRecord.owner_user_id == user.id, MedicalRecord.is_deleted.is_(False)
        ).order_by(MedicalRecord.uploaded_at.asc()).all()
        for rec in records:
            for doc in rec.documents:
                try:
                    data_bytes = storage.read_bytes(doc.storage_key)
                except HTTPException:
                    manifest.append({"record_code": rec.record_code, "filename": doc.filename_original,
                                     "status": "missing_from_storage"})
                    continue
                safe_name = safe_filename(doc.filename_original)
                arcname = f"files/{rec.record_code}/{doc.id[:8]}-{safe_name}"
                zf.writestr(arcname, data_bytes)
                manifest.append({
                    "record_code": rec.record_code, "record_title": rec.title, "category": rec.category,
                    "document_id": doc.id, "filename": doc.filename_original, "archive_path": arcname,
                    "mime_type": doc.mime_type, "size_bytes": doc.size_bytes, "sha256": doc.sha256,
                    "family_profile_id": rec.family_profile_id, "status": "included",
                })
        zf.writestr("files-manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    _add_audit_patient(db, request, user, "data_export_archive", resource_type="account",
                       detail=f"files={len(manifest)}")
    db.commit()
    return Response(
        content=buf.getvalue(), media_type="application/zip",
        headers={
            "Content-Disposition": 'attachment; filename="medifact-complete-export.zip"',
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/preferences")
def get_preferences(user: User = Depends(require_patient)):
    return {
        "preferred_language": user.preferred_language or "en",
        "preferences": user.preferences or {},
        "available_languages": [
            {"code": "en", "label": "English"},
            {"code": "ur", "label": "اردو (Urdu)"},
        ],
        "supported": {
            "ui_languages": ["en", "ur"],
            "pdf_languages": ["en", "ur", "bilingual"],
            "note": "Language preference affects default summary PDF and assistant language suggestions; you can override per request.",
        },
    }


@router.patch("/preferences")
def update_preferences(body: PatientPreferencesUpdate, user: User = Depends(require_patient),
                       db: Session = Depends(get_db)):
    if body.preferred_language is not None:
        user.preferred_language = body.preferred_language
    if body.preferences is not None:
        current = dict(user.preferences or {})
        current.update(body.preferences)
        user.preferences = current
    db.commit()
    db.refresh(user)
    return get_preferences(user)


@router.delete("/account")
def delete_account(body: AccountDeleteRequest, request: Request, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    if body.confirm != "DELETE":
        raise HTTPException(status_code=400, detail="Confirmation text must be exactly DELETE.")
    records = db.query(MedicalRecord).filter(MedicalRecord.owner_user_id == user.id).all()
    for rec in records:
        for d in list(rec.documents):
            storage.delete(d.storage_key)
        storage.delete_record_dir(rec.id)
    log_audit(db, actor=user, action="account_deleted", patient_owner_user_id=user.id,
              ip_address=request.client.host if request.client else None, detail="patient account deletion requested and executed")
    db.delete(user)
    db.commit()
    response = JSONResponse({"ok": True, "message": "Account and associated records deleted."})
    response.delete_cookie("medifact_session")
    return response
