from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, EmailStr, Field


class DevLoginRequest(BaseModel):
    email: EmailStr
    role: Literal["patient", "doctor"] = "patient"
    name: Optional[str] = None


class AllergyIn(BaseModel):
    allergen: str = Field(min_length=1, max_length=200)
    reaction: Optional[str] = None
    severity: Optional[str] = None


class ConditionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    diagnosed_date: Optional[str] = None
    notes: Optional[str] = None
    status: Optional[str] = "active"


class PatientOnboardingRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=200)
    date_of_birth: Optional[str] = Field(default=None, max_length=10)
    age_years: Optional[int] = Field(default=None, ge=0, le=130)
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    photo_url: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
    known_allergies: Optional[list[AllergyIn]] = None
    existing_conditions: Optional[list[ConditionIn]] = None


class PatientProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    age_years: Optional[int] = Field(default=None, ge=0, le=130)
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    photo_url: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
    known_allergies: Optional[list[AllergyIn]] = None
    existing_conditions: Optional[list[ConditionIn]] = None


class RecordVerifyRequest(BaseModel):
    category: Optional[str] = None
    title: Optional[str] = None
    document_date: Optional[str] = None
    verified_data: dict[str, Any]


class RecordUpdateRequest(BaseModel):
    title: Optional[str] = None
    category: Optional[str] = None
    document_date: Optional[str] = None


class ManualRecordRequest(BaseModel):
    category: str = "other"
    title: str = Field(min_length=1, max_length=300)
    document_date: Optional[str] = None
    notes: Optional[str] = None
    verified_data: Optional[dict[str, Any]] = None
    family_profile_id: Optional[str] = None


class ScheduleIn(BaseModel):
    slot: Literal["morning", "afternoon", "evening", "night", "custom"] = "morning"
    time: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    label: Optional[str] = None


class MedicationConfirmItem(BaseModel):
    prescription_item_id: str
    schedules: list[ScheduleIn] = Field(min_length=1)
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class MedicationFromPrescriptionRequest(BaseModel):
    items: list[MedicationConfirmItem] = Field(min_length=1)
    confirm_verified_instructions: bool = True


class ManualMedicationRequest(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=200)
    strength: Optional[str] = None
    dose: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    route: Optional[str] = None
    special_instructions: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    schedules: list[ScheduleIn] = Field(min_length=1)
    family_profile_id: Optional[str] = None


class MedicationStatusUpdate(BaseModel):
    status: Literal["active", "paused", "completed", "archived"]


class AdherenceRequest(BaseModel):
    schedule_id: str
    dose_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: Literal["pending", "taken", "missed", "skipped"]
    taken_at: Optional[datetime] = None
    note: Optional[str] = None


class AccessGrantRequest(BaseModel):
    doctor_code: Optional[str] = None
    pmdc_number: Optional[str] = None
    doctor_email: Optional[str] = None
    scope: Literal["full_records", "specific_records"] = "full_records"
    record_ids: Optional[list[str]] = None
    family_profile_id: Optional[str] = None
    expires_at: Optional[datetime] = None
    reason: Optional[str] = None


class GrantUpdateRequest(BaseModel):
    scope: Optional[Literal["full_records", "specific_records"]] = None
    record_ids: Optional[list[str]] = None
    expires_at: Optional[datetime] = None


class QRCreateRequest(BaseModel):
    scope: Literal["full_records", "specific_records"] = "specific_records"
    record_ids: Optional[list[str]] = None
    family_profile_id: Optional[str] = None
    expires_in_minutes: int = Field(default=10, ge=1, le=1440)
    permission_minutes: int = Field(default=30, ge=1, le=10080)
    max_uses: int = Field(default=1, ge=1, le=10)


class QRRedeemRequest(BaseModel):
    token: str


class FamilyProfileRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    relation: str = Field(min_length=1, max_length=50)
    date_of_birth: Optional[str] = None
    age_years: Optional[int] = Field(default=None, ge=0, le=130)
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    is_minor: bool = False
    guardian_name: Optional[str] = None
    guardian_consent: bool = False
    notes: Optional[str] = None


class FamilyProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    relation: Optional[str] = None
    date_of_birth: Optional[str] = None
    age_years: Optional[int] = Field(default=None, ge=0, le=130)
    gender: Optional[str] = None
    blood_group: Optional[str] = None
    is_minor: Optional[bool] = None
    guardian_name: Optional[str] = None
    guardian_consent: Optional[bool] = None
    notes: Optional[str] = None


class ActivityRequest(BaseModel):
    activity_type: Literal[
        "walking_minutes", "exercise_minutes", "sleep_hours", "water_glasses",
        "weight_kg", "bp_systolic", "bp_diastolic", "heart_rate", "observation",
    ]
    value: Optional[float] = None
    unit: Optional[str] = None
    note: Optional[str] = None
    recorded_at: Optional[datetime] = None
    family_profile_id: Optional[str] = None


class DoctorOnboardingRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=200)
    photo_url: Optional[str] = None
    qualification: Optional[str] = None
    specialty: Optional[str] = None
    pmdc_number: Optional[str] = None
    clinic_name: Optional[str] = None
    clinic_address: Optional[str] = None
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    experience_years: Optional[int] = Field(default=None, ge=0, le=70)
    consultation_hours: Optional[str] = None


class DoctorProfileUpdate(DoctorOnboardingRequest):
    pass


class DoctorReviewRequest(BaseModel):
    status: Literal["verified", "rejected"]
    notes: Optional[str] = None


class DiagnosisIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    notes: Optional[str] = None


class ConsultationCreate(BaseModel):
    family_profile_id: Optional[str] = None
    consultation_date: Optional[str] = None
    chief_complaint: Optional[str] = None
    relevant_history: Optional[str] = None
    examination_notes: Optional[str] = None
    assessment: Optional[str] = None
    follow_up_instructions: Optional[str] = None
    follow_up_date: Optional[str] = None
    diagnoses: list[DiagnosisIn] = []
    status: Literal["draft", "finalized"] = "finalized"


class ConsultationUpdate(BaseModel):
    chief_complaint: Optional[str] = None
    relevant_history: Optional[str] = None
    examination_notes: Optional[str] = None
    assessment: Optional[str] = None
    follow_up_instructions: Optional[str] = None
    follow_up_date: Optional[str] = None
    status: Optional[Literal["draft", "finalized"]] = None


class ConsultationNoteCreate(BaseModel):
    section: str = "note"
    content: str = Field(min_length=1)


class PrescriptionItemIn(BaseModel):
    medicine_name: str = Field(min_length=1, max_length=200)
    strength: Optional[str] = None
    dose: Optional[str] = None
    frequency: Optional[str] = None
    duration: Optional[str] = None
    route: Optional[str] = None
    special_instructions: Optional[str] = None


class PrescriptionCreateRequest(BaseModel):
    consultation_id: Optional[str] = None
    prescription_date: Optional[str] = None
    notes: Optional[str] = None
    follow_up_date: Optional[str] = None
    items: list[PrescriptionItemIn] = Field(min_length=1)


class PrescriptionSignRequest(BaseModel):
    signature_name: str = Field(min_length=2, max_length=200)
    confirm: bool = True


class InvitationCreateRequest(BaseModel):
    email: EmailStr
    patient_name: Optional[str] = None
    note: Optional[str] = None


class InvitationRespondRequest(BaseModel):
    accept: bool = True
    grant_access: bool = True
    scope: Literal["full_records", "specific_records"] = "full_records"
    record_ids: Optional[list[str]] = None
    expires_at: Optional[datetime] = None


class AppointmentCreateRequest(BaseModel):
    patient_code: Optional[str] = None
    patient_email: Optional[EmailStr] = None
    family_profile_id: Optional[str] = None
    scheduled_at: datetime
    reason: Optional[str] = None


class AppointmentStatusUpdate(BaseModel):
    status: Literal["requested", "confirmed", "completed", "cancelled"]


class AIAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: Optional[str] = None
    language: Literal["en", "ur"] = "en"
    family_profile_id: Optional[str] = None


class AccountDeleteRequest(BaseModel):
    confirm: Literal["DELETE"]


class PatientPreferencesUpdate(BaseModel):
    preferred_language: Optional[Literal["en", "ur"]] = None
    preferences: Optional[dict[str, Any]] = None
