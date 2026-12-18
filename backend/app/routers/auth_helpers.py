"""Serialization helpers shared by routers."""
from typing import Optional

from sqlalchemy.orm import Session

from ..models import (
    ROLE_DOCTOR,
    ROLE_PATIENT,
    VERIFY_PENDING,
    VERIFY_REJECTED,
    VERIFY_VERIFIED,
    DoctorProfile,
    PatientProfile,
    User,
)
from ..security import iso


def patient_profile_dict(p: Optional[PatientProfile]) -> Optional[dict]:
    if not p:
        return None
    return {
        "id": p.id, "patient_code": p.patient_code, "full_name": p.full_name, "date_of_birth": p.date_of_birth,
        "age_years": p.age_years, "gender": p.gender, "blood_group": p.blood_group, "phone": p.phone,
        "city": p.city, "photo_url": p.photo_url, "emergency_contact_name": p.emergency_contact_name,
        "emergency_contact_phone": p.emergency_contact_phone, "onboarding_complete": p.onboarding_complete,
        "updated_at": iso(p.updated_at),
    }


def doctor_profile_dict(d: Optional[DoctorProfile]) -> Optional[dict]:
    if not d:
        return None
    return {
        "id": d.id, "doctor_code": d.doctor_code, "full_name": d.full_name, "photo_url": d.photo_url,
        "qualification": d.qualification, "specialty": d.specialty, "pmdc_number": d.pmdc_number,
        "clinic_name": d.clinic_name, "clinic_address": d.clinic_address, "contact_phone": d.contact_phone,
        "contact_email": d.contact_email, "experience_years": d.experience_years,
        "consultation_hours": d.consultation_hours, "verification_status": d.verification_status,
        "verification_notes": d.verification_notes, "onboarding_complete": d.onboarding_complete,
        "submitted_at": iso(d.submitted_at), "reviewed_at": iso(d.reviewed_at),
        "updated_at": iso(d.updated_at),
    }


def user_payload(db: Session, user: User) -> dict:
    profile = None
    onboarding_complete = False
    verification_status = None
    if user.role == ROLE_PATIENT:
        p = db.query(PatientProfile).filter(PatientProfile.user_id == user.id).first()
        profile = patient_profile_dict(p)
        onboarding_complete = bool(p and p.onboarding_complete)
    elif user.role == ROLE_DOCTOR:
        d = db.query(DoctorProfile).filter(DoctorProfile.user_id == user.id).first()
        profile = doctor_profile_dict(d)
        onboarding_complete = bool(d and d.onboarding_complete)
        verification_status = d.verification_status if d else VERIFY_PENDING
    return {
        "id": user.id, "email": user.email, "name": user.name, "picture_url": user.picture_url,
        "role": user.role, "onboarding_complete": onboarding_complete,
        "verification_status": verification_status, "profile": profile,
        "created_at": iso(user.created_at),
    }


__all__ = ["patient_profile_dict", "doctor_profile_dict", "user_payload"]
