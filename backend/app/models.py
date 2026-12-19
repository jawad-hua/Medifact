"""MediFact AI database models (UUID primary keys, multi-tenant ownership checks in APIs)."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from .database import Base


def uid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- constants
ROLE_PATIENT = "patient"
ROLE_DOCTOR = "doctor"
ROLE_ADMIN = "admin"

VERIFY_PENDING = "pending"
VERIFY_VERIFIED = "verified"
VERIFY_REJECTED = "rejected"

RECORD_CATEGORIES = [
    "prescription",
    "lab_report",
    "medical_certificate",
    "radiology_report",
    "discharge_summary",
    "other",
]

PROCESSING_UPLOADED = "uploaded"
PROCESSING_OCR_UNAVAILABLE = "ocr_unavailable"
PROCESSING_NEEDS_REVIEW = "needs_review"
PROCESSING_VERIFIED = "verified"
PROCESSING_MANUAL = "manual"
PROCESSING_FAILED = "failed"

ACCESS_SCOPES = ["full_records", "specific_records"]


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=uid)
    email = Column(String(320), unique=True, nullable=False, index=True)
    google_sub = Column(String(255), unique=True, nullable=True)
    name = Column(String(200), nullable=True)
    picture_url = Column(String(1000), nullable=True)
    role = Column(String(20), nullable=False, default=ROLE_PATIENT, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
    failed_login_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    last_activity_at = Column(DateTime(timezone=True), nullable=True)
    preferred_language = Column(String(10), nullable=False, default="en")
    preferences = Column(JSON, nullable=True)

    patient_profile = relationship(
        "PatientProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    doctor_profile = relationship(
        "DoctorProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )


class PatientProfile(Base):
    __tablename__ = "patient_profiles"

    id = Column(String(36), primary_key=True, default=uid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    patient_code = Column(String(20), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=True)
    date_of_birth = Column(String(10), nullable=True)  # ISO yyyy-mm-dd, optional
    age_years = Column(Integer, nullable=True)
    gender = Column(String(30), nullable=True)
    blood_group = Column(String(10), nullable=True)
    phone = Column(String(40), nullable=True)
    city = Column(String(120), nullable=True)
    photo_url = Column(String(1000), nullable=True)
    emergency_contact_name = Column(String(200), nullable=True)
    emergency_contact_phone = Column(String(40), nullable=True)
    onboarding_complete = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="patient_profile")


class DoctorProfile(Base):
    __tablename__ = "doctor_profiles"

    id = Column(String(36), primary_key=True, default=uid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    doctor_code = Column(String(20), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=True)
    photo_url = Column(String(1000), nullable=True)
    qualification = Column(String(300), nullable=True)
    specialty = Column(String(200), nullable=True)
    pmdc_number = Column(String(80), unique=True, nullable=True, index=True)
    clinic_name = Column(String(200), nullable=True)
    clinic_address = Column(String(500), nullable=True)
    contact_phone = Column(String(40), nullable=True)
    contact_email = Column(String(320), nullable=True)
    experience_years = Column(Integer, nullable=True)
    consultation_hours = Column(String(500), nullable=True)
    verification_status = Column(String(20), nullable=False, default=VERIFY_PENDING, index=True)
    verification_notes = Column(Text, nullable=True)
    onboarding_complete = Column(Boolean, nullable=False, default=False)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_by = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = relationship("User", back_populates="doctor_profile")


class DoctorVerification(Base):
    __tablename__ = "doctor_verifications"

    id = Column(String(36), primary_key=True, default=uid)
    doctor_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(30), nullable=False)  # submitted / approved / rejected / resubmitted
    status = Column(String(20), nullable=False, default=VERIFY_PENDING)
    notes = Column(Text, nullable=True)
    performed_by = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class FamilyProfile(Base):
    __tablename__ = "family_profiles"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    member_code = Column(String(20), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=False)
    relation = Column(String(50), nullable=False)  # father, mother, spouse, child, other
    date_of_birth = Column(String(10), nullable=True)
    age_years = Column(Integer, nullable=True)
    gender = Column(String(30), nullable=True)
    blood_group = Column(String(10), nullable=True)
    is_minor = Column(Boolean, nullable=False, default=False)
    guardian_name = Column(String(200), nullable=True)
    guardian_consent = Column(Boolean, nullable=False, default=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (Index("ix_family_owner", "owner_user_id"),)


class MedicalRecord(Base):
    __tablename__ = "medical_records"

    id = Column(String(36), primary_key=True, default=uid)
    record_code = Column(String(24), unique=True, nullable=False, index=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(
        String(36), ForeignKey("family_profiles.id", ondelete="CASCADE"), nullable=True, index=True
    )
    category = Column(String(40), nullable=False, default="other", index=True)
    title = Column(String(300), nullable=False, default="Medical document")
    document_date = Column(String(10), nullable=True, index=True)
    uploaded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    processing_status = Column(String(30), nullable=False, default=PROCESSING_UPLOADED, index=True)
    extracted_text = Column(Text, nullable=True)  # original OCR/extracted text, preserved untouched
    ocr_meta = Column(JSON, nullable=True)
    ai_analysis = Column(JSON, nullable=True)  # raw AI/deterministic analysis
    verified_data = Column(JSON, nullable=True)  # patient/clinician confirmed structured data
    processing_message = Column(Text, nullable=True)
    source = Column(String(30), nullable=False, default="upload")  # upload / manual / doctor / consultation
    created_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = Column(DateTime(timezone=True), nullable=True)
    verified_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    record_date_source = Column(String(30), nullable=True)  # ai_extracted / patient / doctor
    is_deleted = Column(Boolean, nullable=False, default=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    documents = relationship(
        "MedicalDocument", back_populates="record", cascade="all, delete-orphan", order_by="MedicalDocument.created_at"
    )

    __table_args__ = (
        Index("ix_records_owner_family", "owner_user_id", "family_profile_id"),
        Index("ix_records_owner_date", "owner_user_id", "document_date"),
    )


class MedicalDocument(Base):
    __tablename__ = "medical_documents"

    id = Column(String(36), primary_key=True, default=uid)
    record_id = Column(String(36), ForeignKey("medical_records.id", ondelete="CASCADE"), nullable=False, index=True)
    filename_original = Column(String(400), nullable=False)
    storage_key = Column(String(500), nullable=False)  # opaque private storage key, never a public URL
    mime_type = Column(String(120), nullable=False)
    size_bytes = Column(Integer, nullable=False, default=0)
    sha256 = Column(String(64), nullable=False)
    page_count = Column(Integer, nullable=True)
    ocr_confidence = Column(Float, nullable=True)
    uploaded_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    record = relationship("MedicalRecord", back_populates="documents")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id = Column(String(36), primary_key=True, default=uid)
    prescription_code = Column(String(24), unique=True, nullable=False, index=True)
    record_id = Column(String(36), ForeignKey("medical_records.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    doctor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_name_text = Column(String(200), nullable=True)
    doctor_pmdc_text = Column(String(80), nullable=True)
    patient_name = Column(String(200), nullable=True)
    prescription_date = Column(String(10), nullable=True, index=True)
    status = Column(String(30), nullable=False, default="draft", index=True)
    # draft / awaiting_patient_confirmation / verified / signed / revised / completed / cancelled
    version = Column(Integer, nullable=False, default=1)
    parent_prescription_id = Column(String(36), ForeignKey("prescriptions.id", ondelete="SET NULL"), nullable=True)
    consultation_id = Column(String(36), ForeignKey("consultations.id", ondelete="SET NULL"), nullable=True)
    notes = Column(Text, nullable=True)
    follow_up_date = Column(String(10), nullable=True)
    signature_name = Column(String(200), nullable=True)
    signed_at = Column(DateTime(timezone=True), nullable=True)
    created_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by_role = Column(String(30), nullable=False, default="patient")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    items = relationship(
        "PrescriptionItem", back_populates="prescription", cascade="all, delete-orphan",
        order_by="PrescriptionItem.sort_order",
    )


class PrescriptionItem(Base):
    __tablename__ = "prescription_items"

    id = Column(String(36), primary_key=True, default=uid)
    prescription_id = Column(String(36), ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False, index=True)
    medicine_name = Column(String(200), nullable=False)
    strength = Column(String(80), nullable=True)
    dose = Column(String(80), nullable=True)
    frequency = Column(String(120), nullable=True)
    duration = Column(String(80), nullable=True)
    route = Column(String(80), nullable=True)
    special_instructions = Column(Text, nullable=True)
    uncertain_fields = Column(JSON, nullable=True)
    field_confidence = Column(JSON, nullable=True)
    source_text = Column(Text, nullable=True)
    verified = Column(Boolean, nullable=False, default=False)
    sort_order = Column(Integer, nullable=False, default=0)

    prescription = relationship("Prescription", back_populates="items")


class Medication(Base):
    __tablename__ = "medications"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    prescription_item_id = Column(
        String(36), ForeignKey("prescription_items.id", ondelete="SET NULL"), nullable=True, index=True
    )
    medicine_name = Column(String(200), nullable=False)
    strength = Column(String(80), nullable=True)
    dose = Column(String(80), nullable=True)
    frequency = Column(String(120), nullable=True)
    duration = Column(String(80), nullable=True)
    route = Column(String(80), nullable=True)
    special_instructions = Column(Text, nullable=True)
    start_date = Column(String(10), nullable=True)
    end_date = Column(String(10), nullable=True)
    status = Column(String(20), nullable=False, default="active", index=True)  # active/paused/completed/archived
    source = Column(String(40), nullable=False, default="prescription_verified")
    # prescription_verified / manual
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    schedules = relationship("MedicationSchedule", back_populates="medication", cascade="all, delete-orphan")


class MedicationSchedule(Base):
    __tablename__ = "medication_schedules"

    id = Column(String(36), primary_key=True, default=uid)
    medication_id = Column(String(36), ForeignKey("medications.id", ondelete="CASCADE"), nullable=False, index=True)
    slot = Column(String(20), nullable=False)  # morning / afternoon / evening / night / custom
    time_hm = Column(String(5), nullable=True)  # HH:MM, 24h, confirmed by patient
    label = Column(String(120), nullable=True)
    active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    medication = relationship("Medication", back_populates="schedules")


class MedicationAdherence(Base):
    __tablename__ = "medication_adherence"

    id = Column(String(36), primary_key=True, default=uid)
    schedule_id = Column(
        String(36), ForeignKey("medication_schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medication_id = Column(String(36), ForeignKey("medications.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    dose_date = Column(String(10), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="pending")  # pending/taken/missed/skipped
    taken_at = Column(DateTime(timezone=True), nullable=True)
    note = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (UniqueConstraint("schedule_id", "dose_date", name="uq_adherence_schedule_date"),)


class LaboratoryReport(Base):
    __tablename__ = "laboratory_reports"

    id = Column(String(36), primary_key=True, default=uid)
    record_id = Column(String(36), ForeignKey("medical_records.id", ondelete="SET NULL"), nullable=True, index=True)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    lab_name = Column(String(200), nullable=True)
    report_date = Column(String(10), nullable=True, index=True)
    summary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    results = relationship("LaboratoryResult", back_populates="report", cascade="all, delete-orphan")


class LaboratoryResult(Base):
    __tablename__ = "laboratory_results"

    id = Column(String(36), primary_key=True, default=uid)
    lab_report_id = Column(
        String(36), ForeignKey("laboratory_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    test_name = Column(String(200), nullable=False)
    test_name_normalized = Column(String(200), nullable=False, index=True)
    result_value = Column(String(100), nullable=True)
    unit = Column(String(60), nullable=True)
    reference_range = Column(String(100), nullable=True)
    abnormal_flag = Column(String(40), nullable=True)  # only flags printed on the report
    range_status = Column(String(20), nullable=True)  # Low/Normal/High/Unknown from printed numeric range only
    uncertain = Column(Boolean, nullable=False, default=False)
    source_text = Column(Text, nullable=True)

    report = relationship("LaboratoryReport", back_populates="results")


class Consultation(Base):
    __tablename__ = "consultations"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    patient_profile_id = Column(
        String(36), ForeignKey("patient_profiles.id", ondelete="SET NULL"), nullable=True
    )
    doctor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_profile_id = Column(
        String(36), ForeignKey("doctor_profiles.id", ondelete="SET NULL"), nullable=True, index=True
    )
    doctor_name = Column(String(200), nullable=True)
    consultation_date = Column(String(10), nullable=False, index=True)
    chief_complaint = Column(Text, nullable=True)
    relevant_history = Column(Text, nullable=True)
    examination_notes = Column(Text, nullable=True)
    assessment = Column(Text, nullable=True)  # clinician-confirmed assessment
    follow_up_instructions = Column(Text, nullable=True)
    follow_up_date = Column(String(10), nullable=True, index=True)
    status = Column(String(20), nullable=False, default="finalized")  # draft / finalized
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    notes = relationship("ConsultationNote", back_populates="consultation", cascade="all, delete-orphan")


class ConsultationNote(Base):
    __tablename__ = "consultation_notes"

    id = Column(String(36), primary_key=True, default=uid)
    consultation_id = Column(
        String(36), ForeignKey("consultations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    section = Column(String(60), nullable=False, default="note")
    content = Column(Text, nullable=False)
    author_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    consultation = relationship("Consultation", back_populates="notes")


class MedicalCondition(Base):
    __tablename__ = "medical_conditions"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    name = Column(String(200), nullable=False)
    diagnosed_date = Column(String(10), nullable=True)
    status = Column(String(20), nullable=False, default="active")  # active / resolved
    source = Column(String(30), nullable=False, default="patient_reported")  # patient_reported / clinician_confirmed
    notes = Column(Text, nullable=True)
    recorded_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Allergy(Base):
    __tablename__ = "allergies"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    allergen = Column(String(200), nullable=False)
    reaction = Column(String(300), nullable=True)
    severity = Column(String(30), nullable=True)
    source = Column(String(30), nullable=False, default="patient_reported")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class HealthActivity(Base):
    __tablename__ = "health_activities"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    activity_type = Column(String(40), nullable=False, index=True)
    # walking_minutes / exercise_minutes / sleep_hours / water_glasses / weight_kg / bp_systolic / bp_diastolic / heart_rate / observation
    value = Column(Float, nullable=True)
    unit = Column(String(30), nullable=True)
    note = Column(Text, nullable=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AccessPermission(Base):
    __tablename__ = "access_permissions"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    doctor_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_profile_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="SET NULL"), nullable=True)
    scope = Column(String(30), nullable=False, default="full_records")  # full_records / specific_records
    record_ids = Column(JSON, nullable=True)  # for specific_records
    grant_reason = Column(Text, nullable=True)
    granted_via = Column(String(20), nullable=False, default="manual")  # manual / invitation / qr
    granted_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=True)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id = Column(String(36), nullable=True)
    status = Column(String(20), nullable=False, default="active", index=True)  # active / revoked / expired
    created_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    __table_args__ = (Index("ix_permission_owner_doctor", "owner_user_id", "doctor_user_id"),)


class AccessAuditLog(Base):
    __tablename__ = "access_audit_logs"

    id = Column(String(36), primary_key=True, default=uid)
    permission_id = Column(String(36), ForeignKey("access_permissions.id", ondelete="SET NULL"), nullable=True)
    actor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_role = Column(String(20), nullable=True)
    action = Column(String(40), nullable=False, index=True)
    # permission_granted / permission_revoked / view_profile / view_record / download_document /
    # view_records_listing / access_denied / qr_created / qr_redeemed / qr_revoked / consultation_created / ...
    resource_type = Column(String(40), nullable=True)
    resource_id = Column(String(36), nullable=True)
    patient_owner_user_id = Column(String(36), nullable=True, index=True)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(300), nullable=True)
    detail = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class QRAccessToken(Base):
    __tablename__ = "qr_access_tokens"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    token_prefix = Column(String(10), nullable=False)
    scope = Column(String(30), nullable=False, default="specific_records")
    record_ids = Column(JSON, nullable=True)
    permission_minutes = Column(Integer, nullable=False, default=30)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    max_uses = Column(Integer, nullable=False, default=1)
    used_count = Column(Integer, nullable=False, default=0)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=uid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    body = Column(Text, nullable=True)
    kind = Column(String(30), nullable=False, default="system")
    link = Column(String(300), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class AIConversation(Base):
    __tablename__ = "ai_conversations"

    id = Column(String(36), primary_key=True, default=uid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role_context = Column(String(20), nullable=False, default="patient")
    title = Column(String(200), nullable=False, default="New conversation")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    messages = relationship("AIMessage", back_populates="conversation", cascade="all, delete-orphan",
                            order_by="AIMessage.created_at")


class AIMessage(Base):
    __tablename__ = "ai_messages"

    id = Column(String(36), primary_key=True, default=uid)
    conversation_id = Column(
        String(36), ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sender = Column(String(20), nullable=False)  # user / assistant
    content = Column(Text, nullable=False)
    language = Column(String(10), nullable=False, default="en")
    mode = Column(String(30), nullable=True)  # groq / local_retrieval
    agent_trace = Column(JSON, nullable=True)
    safety_flags = Column(JSON, nullable=True)
    disclaimer = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    conversation = relationship("AIConversation", back_populates="messages")
    sources = relationship("AIMessageSource", back_populates="message", cascade="all, delete-orphan")


class AIMessageSource(Base):
    __tablename__ = "ai_message_sources"

    id = Column(String(36), primary_key=True, default=uid)
    message_id = Column(String(36), ForeignKey("ai_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    record_id = Column(String(36), ForeignKey("medical_records.id", ondelete="SET NULL"), nullable=True)
    source_type = Column(String(40), nullable=False)  # medical_record / lab_report / prescription / medication / consultation / profile
    source_id = Column(String(36), nullable=True)
    label = Column(String(300), nullable=False)
    source_date = Column(String(30), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    message = relationship("AIMessage", back_populates="sources")


class AgentRun(Base):
    """Execution metadata only - deliberately does not store medical content."""

    __tablename__ = "agent_runs"

    id = Column(String(36), primary_key=True, default=uid)
    agent_name = Column(String(60), nullable=False, index=True)
    status = Column(String(20), nullable=False, default="ok")  # ok / fallback / error / blocked
    mode = Column(String(30), nullable=True)  # groq / deterministic / local_retrieval
    user_id = Column(String(36), nullable=True, index=True)
    record_id = Column(String(36), nullable=True, index=True)
    duration_ms = Column(Integer, nullable=True)
    detail = Column(String(500), nullable=True)  # non-sensitive summary only
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class DoctorInvitation(Base):
    __tablename__ = "doctor_invitations"

    id = Column(String(36), primary_key=True, default=uid)
    doctor_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_profile_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="SET NULL"), nullable=True)
    email = Column(String(320), nullable=False, index=True)
    patient_name = Column(String(200), nullable=True)
    invite_code = Column(String(20), unique=True, nullable=False, index=True)
    note = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending", index=True)  # pending/accepted/declined/cancelled/expired
    expires_at = Column(DateTime(timezone=True), nullable=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Appointment(Base):
    __tablename__ = "appointments"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True)
    doctor_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    doctor_profile_id = Column(String(36), ForeignKey("doctor_profiles.id", ondelete="SET NULL"), nullable=True)
    scheduled_at = Column(DateTime(timezone=True), nullable=False)
    reason = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="confirmed")  # requested/confirmed/completed/cancelled
    created_by_user_id = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class LabExplanation(Base):
    """Cached English/Urdu laboratory test explanations (avoids repeated AI calls)."""

    __tablename__ = "lab_explanations"

    id = Column(String(36), primary_key=True, default=uid)
    test_name_normalized = Column(String(200), nullable=False, index=True)
    language = Column(String(10), nullable=False, default="en")
    explanation = Column(Text, nullable=False)
    source = Column(String(30), nullable=False, default="deterministic")  # deterministic / groq / gemini / mockllm
    model = Column(String(120), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("test_name_normalized", "language", name="uq_lab_explanation_test_lang"),
    )


class LLMLog(Base):
    """Privacy-aware LLM metadata log: no patient text, prompts or completions are stored."""

    __tablename__ = "llm_logs"

    id = Column(String(36), primary_key=True, default=uid)
    provider = Column(String(30), nullable=False, index=True)
    model = Column(String(120), nullable=True)
    task = Column(String(30), nullable=True)  # reasoning / fast / vision
    prompt_name = Column(String(80), nullable=True, index=True)
    user_id = Column(String(36), nullable=True, index=True)
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    total_tokens = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    status = Column(String(20), nullable=False, default="ok")  # ok / error / fallback
    error_type = Column(String(80), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class RetrievalChunk(Base):
    """Encrypted document retrieval chunks used by BM25 search. Content is Fernet-encrypted at rest."""

    __tablename__ = "retrieval_chunks"

    id = Column(String(36), primary_key=True, default=uid)
    owner_user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_profile_id = Column(String(36), nullable=True, index=True)
    record_id = Column(String(36), ForeignKey("medical_records.id", ondelete="CASCADE"), nullable=True, index=True)
    source_type = Column(String(40), nullable=False, default="medical_record")
    source_id = Column(String(36), nullable=True)
    label = Column(String(300), nullable=True)
    chunk_index = Column(Integer, nullable=False, default=0)
    encrypted_content = Column(Text, nullable=False)
    content_hash = Column(String(64), nullable=False)
    token_count = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        Index("ix_chunks_owner_family", "owner_user_id", "family_profile_id"),
    )
