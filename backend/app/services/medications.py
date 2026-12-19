from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from uuid import uuid4

from sqlalchemy.orm import Session

from ..config import settings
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


def mark_missed_doses(
    db: Session,
    owner_user_id: str,
    family_profile_id: Optional[str] = None,
    *,
    now: Optional[datetime] = None,
    grace_hours: Optional[int] = None,
) -> int:
    """Automatically mark unrecorded doses as missed `grace_hours` (default 3) after schedule time.

    Only active medications and explicitly patient-confirmed active schedules are
    considered. Taken/skipped/missed rows are never overwritten. Dates considered are
    yesterday and today (UTC) to cover doses crossing midnight.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    grace = timedelta(hours=settings.missed_dose_grace_hours if grace_hours is None else grace_hours)
    today = now.date()
    dates = [today - timedelta(days=1), today]
    meds = family_filter(db.query(Medication), Medication, owner_user_id, family_profile_id).filter(
        Medication.status == "active"
    ).all()
    if not meds:
        return 0
    med_by_id = {m.id: m for m in meds}
    schedules = db.query(MedicationSchedule).filter(
        MedicationSchedule.medication_id.in_(list(med_by_id.keys())), MedicationSchedule.active.is_(True)
    ).all()
    if not schedules:
        return 0
    date_strs = [d.isoformat() for d in dates]
    existing = db.query(MedicationAdherence).filter(
        MedicationAdherence.owner_user_id == owner_user_id,
        MedicationAdherence.dose_date.in_(date_strs),
    ).all()
    adh_map = {(a.schedule_id, a.dose_date): a for a in existing}
    created = 0
    for s in schedules:
        t = _parse_hm(s.time_hm)
        if not t:
            continue
        m = med_by_id[s.medication_id]
        for d in dates:
            dose_date = d.isoformat()
            if m.start_date and dose_date < m.start_date:
                continue
            if m.end_date and dose_date > m.end_date:
                continue
            scheduled_dt = datetime.combine(d, t, tzinfo=timezone.utc)
            if now < scheduled_dt + grace:
                continue
            # Never mark a dose missed if the schedule was created after that dose was due.
            sched_created = s.created_at
            if sched_created is not None:
                if sched_created.tzinfo is None:
                    sched_created = sched_created.replace(tzinfo=timezone.utc)
                if sched_created > scheduled_dt:
                    continue
            row = adh_map.get((s.id, dose_date))
            if row is None:
                row = MedicationAdherence(
                    schedule_id=s.id, medication_id=m.id, owner_user_id=owner_user_id,
                    dose_date=dose_date, status="missed", recorded_at=now,
                    note="Auto-marked missed 3 hours after the scheduled time (no dose recorded).",
                )
                db.add(row)
                adh_map[(s.id, dose_date)] = row
                created += 1
            elif row.status == "pending":
                row.status = "missed"
                row.recorded_at = now
                row.note = "Auto-marked missed 3 hours after the scheduled time (no dose recorded)."
                created += 1
    if created:
        db.flush()
    return created


def _ics_escape(value: str) -> str:
    return (value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _ics_fold(line: str) -> str:
    # RFC 5545 line folding at 75 octets (ASCII-safe approximation).
    if len(line) <= 75:
        return line
    out = [line[:75]]
    rest = line[75:]
    while rest:
        out.append(" " + rest[:74])
        rest = rest[74:]
    return "\r\n".join(out)


def build_medication_calendar(
    db: Session,
    owner_user_id: str,
    family_profile_id: Optional[str] = None,
    *,
    days: int = 90,
    now: Optional[datetime] = None,
) -> str:
    """Generate an RFC 5545 .ics calendar for active, explicitly confirmed medication schedules."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    start_day = now.date()
    end_day = start_day + timedelta(days=max(1, min(365, days)))
    meds = family_filter(db.query(Medication), Medication, owner_user_id, family_profile_id).filter(
        Medication.status == "active"
    ).all()
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MediFact AI//Medication Schedule//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:MediFact AI Medication Schedule",
        "X-WR-TIMEZONE:Asia/Karachi",
        "BEGIN:VTIMEZONE",
        "TZID:Asia/Karachi",
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0500",
        "TZOFFSETTO:+0500",
        "TZNAME:PKT",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]
    dtstamp = now.strftime("%Y%m%dT%H%M%SZ")
    events = 0
    for m in meds:
        schedules = db.query(MedicationSchedule).filter(
            MedicationSchedule.medication_id == m.id, MedicationSchedule.active.is_(True)
        ).all()
        for s in schedules:
            t = _parse_hm(s.time_hm)
            if not t:
                continue
            first_day = start_day
            if m.start_date:
                try:
                    md = date.fromisoformat(m.start_date)
                    if md > first_day:
                        first_day = md
                except ValueError:
                    pass
            last_day = end_day
            if m.end_date:
                try:
                    ed = date.fromisoformat(m.end_date)
                    if ed < last_day:
                        last_day = ed + timedelta(days=1)
                except ValueError:
                    pass
            if first_day > end_day or last_day <= start_day:
                continue
            dtstart = datetime.combine(first_day, t)
            until = datetime.combine(min(end_day, last_day), time(23, 59, 59))
            if last_day <= first_day:
                continue
            summary = f"Medication: {m.medicine_name} {m.strength or ''}".strip()
            desc_parts = [
                f"Schedule slot: {s.slot}" + (f" ({s.label})" if s.label else ""),
                f"Dose: {m.dose or 'not stated'}; Frequency: {m.frequency or 'not stated'}",
                f"Instructions: {m.special_instructions or 'none stated'}",
                f"Source: {'patient-confirmed verified prescription' if m.source == 'prescription_verified' else 'patient-reported manual entry'}",
                "Reminder from a patient-confirmed schedule. This is not medical advice; do not change doses without your clinician.",
            ]
            lines.extend([
                "BEGIN:VEVENT",
                f"UID:{s.id}-{uuid4().hex[:8]}@medifact.ai",
                f"DTSTAMP:{dtstamp}",
                f"DTSTART;TZID=Asia/Karachi:{dtstart.strftime('%Y%m%dT%H%M%S')}",
                "DURATION:PT15M",
                f"RRULE:FREQ=DAILY;UNTIL={until.strftime('%Y%m%dT%H%M%S')}",
                _ics_fold("SUMMARY:" + _ics_escape(summary)),
                _ics_fold("DESCRIPTION:" + _ics_escape(" | ".join(desc_parts))),
                "BEGIN:VALARM",
                "TRIGGER:-PT10M",
                "ACTION:DISPLAY",
                _ics_fold("DESCRIPTION:" + _ics_escape(summary)),
                "END:VALARM",
                "END:VEVENT",
            ])
            events += 1
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


def build_today_schedule(
    db: Session, owner_user_id: str, family_profile_id: Optional[str] = None, on_date: Optional[str] = None
) -> list[dict]:
    """Compute today's doses from active schedules and recorded adherence.

    No dose is ever assumed: only schedules the patient explicitly created appear.
    Unrecorded doses are automatically marked missed 3 hours after their scheduled time.
    """
    dose_date = on_date or today_iso()
    now = datetime.now(timezone.utc)
    # Auto-mark missed doses only for dates that are not in the future.
    try:
        target = date.fromisoformat(dose_date)
        today = now.date()
        lookback = max(0, (today - target).days)
        if lookback <= 1:
            mark_missed_doses(db, owner_user_id, family_profile_id, now=now)
    except ValueError:
        pass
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
