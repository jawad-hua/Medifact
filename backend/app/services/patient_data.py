"""Aggregates a single owned profile's data (primary patient or one family member).

All functions require owner_user_id + optional family_profile_id so two family
members' histories can never be mixed.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models import (
    Allergy,
    Appointment,
    Consultation,
    FamilyProfile,
    LaboratoryReport,
    LaboratoryResult,
    MedicalCondition,
    MedicalRecord,
    Medication,
    MedicationSchedule,
    PatientProfile,
    Prescription,
    User,
    utcnow,
)


def family_filter(query, model, owner_user_id: str, family_profile_id: Optional[str]):
    query = query.filter(model.owner_user_id == owner_user_id)
    if family_profile_id:
        query = query.filter(model.family_profile_id == family_profile_id)
    else:
        query = query.filter(model.family_profile_id.is_(None))
    return query


def get_owned_family(db: Session, owner_user_id: str, family_profile_id: Optional[str]) -> Optional[FamilyProfile]:
    if not family_profile_id:
        return None
    fam = db.get(FamilyProfile, family_profile_id)
    if not fam or fam.owner_user_id != owner_user_id:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Family profile not found.")
    return fam


def collect_patient_context(db: Session, owner_user_id: str, family_profile_id: Optional[str] = None) -> dict:
    owner = db.get(User, owner_user_id)
    fam = get_owned_family(db, owner_user_id, family_profile_id)
    primary = db.query(PatientProfile).filter(PatientProfile.user_id == owner_user_id).first()

    if fam:
        profile = {
            "profile_id": fam.id,
            "profile_type": "family",
            "patient_code": fam.member_code,
            "full_name": fam.full_name,
            "relation": fam.relation,
            "date_of_birth": fam.date_of_birth,
            "age_years": fam.age_years,
            "gender": fam.gender,
            "blood_group": fam.blood_group,
            "city": None,
            "phone": None,
            "is_minor": fam.is_minor,
            "guardian_name": fam.guardian_name,
        }
    else:
        profile = {
            "profile_id": primary.id if primary else None,
            "profile_type": "primary",
            "patient_code": primary.patient_code if primary else None,
            "full_name": (primary.full_name if primary and primary.full_name else (owner.name if owner else None)),
            "date_of_birth": primary.date_of_birth if primary else None,
            "age_years": primary.age_years if primary else None,
            "gender": primary.gender if primary else None,
            "blood_group": primary.blood_group if primary else None,
            "city": primary.city if primary else None,
            "phone": primary.phone if primary else None,
            "emergency_contact_name": primary.emergency_contact_name if primary else None,
            "emergency_contact_phone": primary.emergency_contact_phone if primary else None,
        }

    allergies = family_filter(db.query(Allergy), Allergy, owner_user_id, family_profile_id).order_by(Allergy.created_at.desc()).all()
    conditions = family_filter(db.query(MedicalCondition), MedicalCondition, owner_user_id, family_profile_id).order_by(MedicalCondition.created_at.desc()).all()

    medications = family_filter(db.query(Medication), Medication, owner_user_id, family_profile_id).order_by(Medication.created_at.desc()).all()
    meds_out = []
    for m in medications:
        schedules = db.query(MedicationSchedule).filter(MedicationSchedule.medication_id == m.id, MedicationSchedule.active.is_(True)).all()
        meds_out.append({
            "id": m.id,
            "medicine_name": m.medicine_name,
            "strength": m.strength,
            "dose": m.dose,
            "frequency": m.frequency,
            "duration": m.duration,
            "route": m.route,
            "special_instructions": m.special_instructions,
            "start_date": m.start_date,
            "end_date": m.end_date,
            "status": m.status,
            "source": m.source,
            "prescription_item_id": m.prescription_item_id,
            "schedules": [
                {"id": s.id, "slot": s.slot, "time": s.time_hm, "label": s.label} for s in schedules
            ],
            "created_at": m.created_at,
        })

    prescriptions = family_filter(db.query(Prescription), Prescription, owner_user_id, family_profile_id).order_by(
        Prescription.prescription_date.desc(), Prescription.created_at.desc()
    ).all()
    prescriptions_out = []
    for p in prescriptions:
        if p.status not in ("verified", "signed", "completed", "revised"):
            continue
        prescriptions_out.append({
            "id": p.id,
            "code": p.prescription_code,
            "record_id": p.record_id,
            "prescription_date": p.prescription_date,
            "doctor_name": p.doctor_name_text,
            "status": p.status,
            "version": p.version,
            "notes": p.notes,
            "follow_up_date": p.follow_up_date,
            "signed_at": p.signed_at,
            "items": [
                {
                    "id": i.id, "medicine_name": i.medicine_name, "strength": i.strength, "dose": i.dose,
                    "frequency": i.frequency, "duration": i.duration, "route": i.route,
                    "special_instructions": i.special_instructions,
                    "field_confidence": i.field_confidence, "source_text": i.source_text,
                }
                for i in p.items
            ],
        })

    labs = family_filter(db.query(LaboratoryReport), LaboratoryReport, owner_user_id, family_profile_id).order_by(
        LaboratoryReport.report_date.desc(), LaboratoryReport.created_at.desc()
    ).all()
    labs_out = []
    for lab in labs:
        results = db.query(LaboratoryResult).filter(LaboratoryResult.lab_report_id == lab.id).all()
        labs_out.append({
            "id": lab.id,
            "record_id": lab.record_id,
            "lab_name": lab.lab_name,
            "report_date": lab.report_date,
            "summary": lab.summary,
            "results": [
                {
                    "id": r.id, "test_name": r.test_name, "test_name_normalized": r.test_name_normalized,
                    "result_value": r.result_value, "unit": r.unit, "reference_range": r.reference_range,
                    "abnormal_flag": r.abnormal_flag, "range_status": r.range_status, "uncertain": r.uncertain,
                }
                for r in results
            ],
        })

    consultations = family_filter(db.query(Consultation), Consultation, owner_user_id, family_profile_id).filter(
        Consultation.status == "finalized"
    ).order_by(Consultation.consultation_date.desc(), Consultation.created_at.desc()).all()
    consult_out = [
        {
            "id": c.id, "consultation_date": c.consultation_date, "doctor_name": c.doctor_name,
            "chief_complaint": c.chief_complaint, "assessment": c.assessment,
            "examination_notes": c.examination_notes, "relevant_history": c.relevant_history,
            "follow_up_instructions": c.follow_up_instructions, "follow_up_date": c.follow_up_date,
        }
        for c in consultations
    ]

    records = family_filter(db.query(MedicalRecord), MedicalRecord, owner_user_id, family_profile_id).filter(
        MedicalRecord.is_deleted.is_(False)
    ).order_by(MedicalRecord.document_date.desc(), MedicalRecord.uploaded_at.desc()).all()
    records_out = [
        {
            "id": r.id, "record_code": r.record_code, "category": r.category, "title": r.title,
            "document_date": r.document_date, "uploaded_at": r.uploaded_at, "processing_status": r.processing_status,
            "source": r.source, "verified_data": r.verified_data, "ai_analysis": r.ai_analysis,
            "extracted_text": r.extracted_text, "verified_at": r.verified_at,
        }
        for r in records
    ]

    now = utcnow()
    appts = family_filter(db.query(Appointment), Appointment, owner_user_id, family_profile_id).filter(
        Appointment.status.in_(["requested", "confirmed"]),
        Appointment.scheduled_at >= now - timedelta(hours=12),
    ).order_by(Appointment.scheduled_at.asc()).all()
    appointments_out = [
        {"id": a.id, "scheduled_at": a.scheduled_at, "reason": a.reason, "status": a.status} for a in appts
    ]

    return {
        "owner": owner,
        "profile": profile,
        "allergies": [
            {"id": a.id, "allergen": a.allergen, "reaction": a.reaction, "severity": a.severity, "source": a.source}
            for a in allergies
        ],
        "conditions": [
            {"id": c.id, "name": c.name, "diagnosed_date": c.diagnosed_date, "status": c.status,
             "source": c.source, "notes": c.notes}
            for c in conditions
        ],
        "medications": meds_out,
        "prescriptions": prescriptions_out,
        "labs": labs_out,
        "consultations": consult_out,
        "records": records_out,
        "appointments": appointments_out,
    }


def mark_expired_permissions(db: Session) -> None:
    from ..models import AccessPermission

    for p in db.query(AccessPermission).filter(AccessPermission.status == "active").all():
        exp = p.expires_at
        if exp is not None:
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp <= utcnow():
                p.status = "expired"
