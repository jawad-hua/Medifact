from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from ..models import (
    FamilyProfile,
    Medication,
    MedicationAdherence,
    MedicationSchedule,
    PatientProfile,
    User,
    utcnow,
)
from .patient_data import family_filter, get_owned_family

SLOTS = ["morning", "afternoon", "evening", "night", "custom"]


def today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def medication_dict(m: Medication, schedules: Optional[list[MedicationSchedule]] = None) -> dict:
    if schedules is None:
        schedules = [s for s in m.schedules if s.active]
    return {
        "id": m.id, "medicine_name": m.medicine_name, "strength": m.strength, "dose": m.dose,
        "frequency": m.frequency, "duration": m.duration, "route": m.route,
        "special_instructions": m.special_instructions, "start_date": m.start_date, "end_date": m.end_date,
        "status": m.status, "source": m.source, "prescription_item_id": m.prescription_item_id,
        "family_profile_id": m.family_profile_id,
        "schedules": [
            {"id": s.id, "slot": s.slot, "time": s.time_hm, "label": s.label, "active": s.active} for s in schedules
        ],
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def _parse_hm(hm: Optional[str]):
    if not hm:
        return None
    try:
        h, mi = hm.split(":")
        return time(int(h), int(mi))
    except Exception:
        return None


def build_today_schedule(
    db: Session, owner_user_id: str, family_profile_id: Optional[str] = None, on_date: Optional[str] = None
) -> list[dict]:
    """Compute today's doses from active schedules and recorded adherence.

    No dose is ever assumed: only schedules the patient explicitly created appear.
    """
    dose_date = on_date or today_iso()
    q = family_filter(db.query(Medication), Medication, owner_user_id, family_profile_id).filter(
        Medication.status == "active"
    )
    meds = q.all()
    med_by_id = {m.id: m for m in meds}
    if not meds:
        return []
    scheds = db.query(MedicationSchedule).filter(
        MedicationSchedule.medication_id.in_(list(med_by_id.keys())), MedicationSchedule.active.is_(True)
    ).all()
    adh = db.query(MedicationAdherence).filter(
        MedicationAdherence.owner_user_id == owner_user_id, MedicationAdherence.dose_date == dose_date
    ).all()
    adh_map = {(a.schedule_id, a.dose_date): a for a in adh}
    now = datetime.now(timezone.utc)
    today = now.date()
    slot_order = {s: i for i, s in enumerate(SLOTS)}
    out = []
    for s in scheds:
        m = med_by_id[s.medication_id]
        if m.start_date and dose_date < m.start_date:
            continue
        if m.end_date and dose_date > m.end_date:
            continue
        a = adh_map.get((s.id, dose_date))
        status = a.status if a else "pending"
        scheduled_dt = None
        is_overdue = False
        t = _parse_hm(s.time_hm)
        if t:
            scheduled_dt = datetime.combine(today, t, tzinfo=timezone.utc)
            if status == "pending" and scheduled_dt < now:
                is_overdue = True
        out.append({
            "schedule_id": s.id, "medication_id": m.id, "medicine_name": m.medicine_name,
            "strength": m.strength, "dose": m.dose, "frequency": m.frequency, "duration": m.duration,
            "route": m.route, "special_instructions": m.special_instructions,
            "slot": s.slot, "time": s.time_hm, "label": s.label, "status": status,
            "is_overdue": is_overdue, "taken_at": a.taken_at.isoformat() if a and a.taken_at else None,
            "note": a.note if a else None, "source": m.source, "family_profile_id": m.family_profile_id,
            "start_date": m.start_date, "end_date": m.end_date, "dose_date": dose_date,
        })
    out.sort(key=lambda d: (d["time"] or "99:99", slot_order.get(d["slot"], 9), d["medicine_name"].lower()))
    return out


def validate_family_scope(db: Session, owner_user_id: str, family_profile_id: Optional[str]) -> Optional[FamilyProfile]:
    return get_owned_family(db, owner_user_id, family_profile_id)
