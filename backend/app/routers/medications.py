from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    LaboratoryReport,
    LaboratoryResult,
    Medication,
    MedicationAdherence,
    MedicationSchedule,
    Prescription,
    PrescriptionItem,
    User,
    utcnow,
)
from ..config import settings
from ..schemas import (
    AdherenceRequest,
    ManualMedicationRequest,
    MedicationFromPrescriptionRequest,
    MedicationStatusUpdate,
)
from ..security import require_patient
from ..services.extractors import parse_date_flexible
from ..services.medications import (
    build_medication_calendar,
    build_today_schedule,
    mark_missed_doses,
    medication_dict,
    today_iso,
)
from ..services.patient_data import family_filter, get_owned_family

router = APIRouter(prefix="/api/medications", tags=["medications"])

VALID_SLOTS = {"morning", "afternoon", "evening", "night", "custom"}


def _check_family(db: Session, user: User, family_profile_id: Optional[str]) -> None:
    if family_profile_id:
        get_owned_family(db, user.id, family_profile_id)


def _validate_schedules(schedules) -> list[dict]:
    if not schedules:
        raise HTTPException(status_code=400, detail="At least one schedule slot is required. Times are never assumed automatically.")
    out = []
    seen = set()
    for s in schedules:
        if s.slot not in VALID_SLOTS:
            raise HTTPException(status_code=400, detail="Invalid schedule slot.")
        key = (s.slot, s.time)
        if key in seen:
            continue
        seen.add(key)
        out.append({"slot": s.slot, "time": s.time, "label": s.label})
    return out


def _validate_date_opt(value: Optional[str], field: str) -> Optional[str]:
    if not value:
        return None
    parsed = parse_date_flexible(value)
    if not parsed:
        raise HTTPException(status_code=400, detail=f"Invalid {field}. Use YYYY-MM-DD.")
    return parsed


def _med_with_schedules(db: Session, med_id: str) -> dict:
    m = db.get(Medication, med_id)
    scheds = db.query(MedicationSchedule).filter(MedicationSchedule.medication_id == m.id).order_by(
        MedicationSchedule.created_at.asc()).all()
    return medication_dict(m, scheds)


@router.get("")
def list_medications(family_profile_id: Optional[str] = None, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    meds = family_filter(db.query(Medication), Medication, user.id, family_profile_id).order_by(
        Medication.created_at.desc()).all()
    order = {"active": 0, "paused": 1, "completed": 2, "archived": 3}
    meds = sorted(meds, key=lambda m: (order.get(m.status, 9), m.created_at), reverse=False)
    return {"items": [_med_with_schedules(db, m.id) for m in meds]}


@router.get("/today")
def today_schedule(date: Optional[str] = None, family_profile_id: Optional[str] = None,
                   user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    dose_date = _validate_date_opt(date, "date") or today_iso()
    items = build_today_schedule(db, user.id, family_profile_id, on_date=dose_date)
    db.commit()
    counts = {"taken": 0, "missed": 0, "skipped": 0, "pending": 0}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {
        "date": dose_date, "items": items, "counts": counts,
        "note": "Only the schedule slots you explicitly confirmed are shown. Unrecorded doses are automatically marked missed 3 hours after their scheduled time.",
    }


@router.post("/missed-sweep")
def run_missed_sweep(family_profile_id: Optional[str] = None, user: User = Depends(require_patient),
                     db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    changed = mark_missed_doses(db, user.id, family_profile_id)
    db.commit()
    return {"ok": True, "marked_missed": changed,
            "grace_hours": settings.missed_dose_grace_hours}


@router.get("/calendar.ics")
def medication_calendar(
    days: int = Query(90, ge=1, le=365),
    family_profile_id: Optional[str] = None,
    user: User = Depends(require_patient),
    db: Session = Depends(get_db),
):
    _check_family(db, user, family_profile_id)
    mark_missed_doses(db, user.id, family_profile_id)
    db.commit()
    ics = build_medication_calendar(db, user.id, family_profile_id, days=days)
    filename = "medifact-medications.ics"
    return Response(
        content=ics, media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/from-prescription/{prescription_id}")
def create_from_prescription(prescription_id: str, body: MedicationFromPrescriptionRequest,
                             user: User = Depends(require_patient), db: Session = Depends(get_db)):
    rx = db.get(Prescription, prescription_id)
    if not rx or rx.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Prescription not found.")
    if rx.status not in ("verified", "signed"):
        raise HTTPException(status_code=409, detail="Medications can only be created from a verified or doctor-signed prescription.")
    if not body.confirm_verified_instructions:
        raise HTTPException(status_code=400, detail="You must confirm that you have reviewed the medicine instructions.")
    _check_family(db, user, rx.family_profile_id)
    items_by_id = {i.id: i for i in rx.items}
    created = []
    for ci in body.items:
        item = items_by_id.get(ci.prescription_item_id)
        if not item:
            raise HTTPException(status_code=400, detail="Prescription item does not belong to this prescription.")
        existing = db.query(Medication).filter(
            Medication.prescription_item_id == item.id, Medication.owner_user_id == user.id,
            Medication.status.in_(["active", "paused"]),
        ).first()
        if existing:
            raise HTTPException(status_code=409, detail=f"An active medication schedule already exists for {item.medicine_name}.")
        schedules = _validate_schedules(ci.schedules)
        start_date = _validate_date_opt(ci.start_date, "start date") or rx.prescription_date or today_iso()
        end_date = _validate_date_opt(ci.end_date, "end date")
        if end_date and end_date < start_date:
            raise HTTPException(status_code=400, detail="End date cannot be before the start date.")
        med = Medication(
            owner_user_id=user.id, family_profile_id=rx.family_profile_id, prescription_item_id=item.id,
            medicine_name=item.medicine_name, strength=item.strength, dose=item.dose, frequency=item.frequency,
            duration=item.duration, route=item.route, special_instructions=item.special_instructions,
            start_date=start_date, end_date=end_date, status="active", source="prescription_verified",
        )
        db.add(med)
        db.flush()
        for s in schedules:
            db.add(MedicationSchedule(medication_id=med.id, slot=s["slot"], time_hm=s["time"], label=s["label"], active=True))
        db.flush()
        created.append(_med_with_schedules(db, med.id))
    db.commit()
    return {"items": created}


@router.post("/manual")
def create_manual_medication(body: ManualMedicationRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, body.family_profile_id)
    schedules = _validate_schedules(body.schedules)
    start_date = _validate_date_opt(body.start_date, "start date") or today_iso()
    end_date = _validate_date_opt(body.end_date, "end date")
    if end_date and end_date < start_date:
        raise HTTPException(status_code=400, detail="End date cannot be before the start date.")
    med = Medication(
        owner_user_id=user.id, family_profile_id=body.family_profile_id, prescription_item_id=None,
        medicine_name=body.medicine_name.strip(), strength=body.strength, dose=body.dose, frequency=body.frequency,
        duration=body.duration, route=body.route, special_instructions=body.special_instructions,
        start_date=start_date, end_date=end_date, status="active", source="manual",
    )
    db.add(med)
    db.flush()
    for s in schedules:
        db.add(MedicationSchedule(medication_id=med.id, slot=s["slot"], time_hm=s["time"], label=s["label"], active=True))
    db.commit()
    return _med_with_schedules(db, med.id)


@router.patch("/{medication_id}/status")
def update_medication_status(medication_id: str, body: MedicationStatusUpdate, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    med = db.get(Medication, medication_id)
    if not med or med.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Medication not found.")
    med.status = body.status
    if body.status in ("completed", "archived"):
        db.query(MedicationSchedule).filter(MedicationSchedule.medication_id == med.id).update({"active": False})
    elif body.status == "active":
        db.query(MedicationSchedule).filter(MedicationSchedule.medication_id == med.id).update({"active": True})
    db.commit()
    return _med_with_schedules(db, med.id)


@router.delete("/{medication_id}")
def delete_manual_medication(medication_id: str, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    med = db.get(Medication, medication_id)
    if not med or med.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Medication not found.")
    if med.source != "manual":
        raise HTTPException(status_code=409, detail="Prescription-derived medications cannot be deleted; pause, complete or archive them instead so the verified instruction is preserved.")
    db.query(MedicationAdherence).filter(MedicationAdherence.medication_id == med.id).delete()
    db.delete(med)
    db.commit()
    return {"ok": True}


@router.post("/adherence")
def record_adherence(body: AdherenceRequest, user: User = Depends(require_patient), db: Session = Depends(get_db)):
    sched = db.get(MedicationSchedule, body.schedule_id)
    if not sched:
        raise HTTPException(status_code=404, detail="Schedule slot not found.")
    med = db.get(Medication, sched.medication_id)
    if not med or med.owner_user_id != user.id:
        raise HTTPException(status_code=404, detail="Schedule slot not found.")
    dose_date = _validate_date_opt(body.dose_date, "dose date")
    if dose_date > (datetime.now(timezone.utc).date() + timedelta(days=1)).isoformat():
        raise HTTPException(status_code=400, detail="Cannot record adherence for a future date.")
    taken_at = None
    if body.status == "taken":
        taken_at = body.taken_at or utcnow()
        if taken_at.tzinfo is None:
            taken_at = taken_at.replace(tzinfo=timezone.utc)
        if taken_at > utcnow() + timedelta(minutes=10):
            raise HTTPException(status_code=400, detail="Taken time cannot be in the future.")
    row = db.query(MedicationAdherence).filter(
        MedicationAdherence.schedule_id == sched.id, MedicationAdherence.dose_date == dose_date).first()
    if not row:
        row = MedicationAdherence(
            schedule_id=sched.id, medication_id=med.id, owner_user_id=user.id, dose_date=dose_date,
        )
        db.add(row)
    row.status = body.status
    row.taken_at = taken_at
    row.note = body.note
    row.recorded_at = utcnow()
    db.commit()
    db.refresh(row)
    return {
        "id": row.id, "schedule_id": row.schedule_id, "medication_id": row.medication_id, "dose_date": row.dose_date,
        "status": row.status, "taken_at": row.taken_at.isoformat() if row.taken_at else None, "note": row.note,
    }


@router.get("/adherence")
def get_adherence(date_from: Optional[str] = None, date_to: Optional[str] = None, family_profile_id: Optional[str] = None,
                  user: User = Depends(require_patient), db: Session = Depends(get_db)):
    _check_family(db, user, family_profile_id)
    mark_missed_doses(db, user.id, family_profile_id)
    db.commit()
    q = db.query(MedicationAdherence).filter(MedicationAdherence.owner_user_id == user.id)
    if date_from:
        q = q.filter(MedicationAdherence.dose_date >= _validate_date_opt(date_from, "date_from"))
    if date_to:
        q = q.filter(MedicationAdherence.dose_date <= _validate_date_opt(date_to, "date_to"))
    rows = q.order_by(MedicationAdherence.dose_date.desc(), MedicationAdherence.recorded_at.desc()).all()
    if family_profile_id:
        med_ids = {m.id for m in family_filter(db.query(Medication), Medication, user.id, family_profile_id).all()}
        rows = [r for r in rows if r.medication_id in med_ids]
    else:
        med_ids = {m.id for m in family_filter(db.query(Medication), Medication, user.id, None).all()}
        rows = [r for r in rows if r.medication_id in med_ids]
    meds = {m.id: m for m in db.query(Medication).filter(Medication.owner_user_id == user.id).all()}
    counts = {"taken": 0, "missed": 0, "skipped": 0, "pending": 0}
    for r in rows:
        counts[r.status] = counts.get(r.status, 0) + 1
    denom = counts["taken"] + counts["missed"] + counts["skipped"]
    percent = round(100 * counts["taken"] / denom, 1) if denom else None
    return {
        "items": [
            {
                "id": r.id, "schedule_id": r.schedule_id, "medication_id": r.medication_id,
                "medicine_name": meds[r.medication_id].medicine_name if r.medication_id in meds else None,
                "dose_date": r.dose_date, "status": r.status,
                "taken_at": r.taken_at.isoformat() if r.taken_at else None, "note": r.note,
            }
            for r in rows
        ],
        "summary": {**counts, "recorded_doses": len(rows), "adherence_percent": percent,
                    "note": "Adherence is calculated only from doses you recorded. Pending doses are excluded from the percentage."},
    }
