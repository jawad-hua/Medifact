"""Tests for the synthetic demo seed script (backend/scripts/seed_demo.py).

Runs against the temporary test database configured in conftest.py.
"""
from datetime import datetime

from app.config import settings
from app.database import SessionLocal
from app.models import (
    AccessPermission, DoctorProfile, LaboratoryReport, MedicalRecord, Medication, Prescription, User,
)
from scripts import demo_content as C
from scripts.seed_demo import Api, reset_demo, seed

from .conftest import make_patient


def _counts() -> dict:
    db = SessionLocal()
    try:
        return {
            "users": db.query(User).count(),
            "records": db.query(MedicalRecord).count(),
            "prescriptions": db.query(Prescription).count(),
            "labs": db.query(LaboratoryReport).count(),
            "medications": db.query(Medication).count(),
            "grants": db.query(AccessPermission).count(),
        }
    finally:
        db.close()


def test_seed_counts_states_idempotency_and_safe_reset(client, tmp_path):
    # A real (non-demo) user that must survive every reset.
    other = make_patient(client, email="real.user@example.com")
    client.cookies.clear()

    api = Api(client, settings.admin_api_key)
    state = seed(api, docs_dir=tmp_path / "docs", verbose=False, state_file=tmp_path / "state.json")
    counts = state["counts"]

    # counts per entity
    assert counts["records"] == 10          # 4 prescriptions + 4 labs + discharge + signed e-prescription
    assert counts["bilal_records"] == 3
    assert counts["lab_reports"] == 4
    assert counts["prescriptions"] == 4
    assert counts["medications"] == 6
    assert counts["access_grants"] == 3
    assert counts["doctor_consultations"] == 2
    assert counts["doctor_prescriptions"] == 1
    assert counts["doctor_appointments"] == 1
    assert counts["doctor_invitations"] == 1
    assert counts["conversations"] == 1
    assert counts["notifications"] >= 5
    assert counts["activities"] >= 180
    assert 75 <= state["adherence_taken_pct"] <= 92
    assert state["qr_token"]

    db = SessionLocal()
    try:
        # verified doctor + pending doctor
        imran = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == C.DOCTOR["pmdc_number"]).one()
        sana = db.query(DoctorProfile).filter(DoctorProfile.pmdc_number == C.PENDING_DOCTOR["pmdc_number"]).one()
        assert imran.verification_status == "verified"
        assert sana.verification_status == "pending"
        # exactly one uploaded record stays pending verification
        ayesha = db.query(User).filter(User.email == C.PATIENT_EMAIL).one()
        pending = db.query(MedicalRecord).filter(
            MedicalRecord.owner_user_id == ayesha.id, MedicalRecord.source == "upload",
            MedicalRecord.processing_status != "verified").all()
        assert [r.id for r in pending] == [state["pending_record_id"]]
        statuses = sorted(
            ("expired" if p.expires_at and p.status == "active" and p.expires_at.replace(tzinfo=None) < datetime.utcnow()
             else p.status)
            for p in db.query(AccessPermission).filter(AccessPermission.owner_user_id == ayesha.id))
        assert statuses == ["active", "expired", "revoked"]
    finally:
        db.close()

    first = _counts()

    # re-running with reset gives the same state (no duplicates)
    removed = reset_demo(api)
    assert removed == {"patients": 2, "doctors": 2}
    seed(api, docs_dir=tmp_path / "docs", verbose=False, state_file=tmp_path / "state.json")
    assert _counts() == first

    # reset removes only demo data
    reset_demo(api)
    db = SessionLocal()
    try:
        emails = {u.email for u in db.query(User).all()}
        assert emails == {"real.user@example.com"}
        assert db.query(MedicalRecord).filter(MedicalRecord.owner_user_id != other["user"]["id"]).count() == 0
    finally:
        db.close()
