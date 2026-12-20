"""Seed MediFact with realistic, synthetic demo data (re-runnable).

    cd backend && source .venv/bin/activate
    python -m scripts.seed_demo --reset

How it works
------------
The script drives the real FastAPI app in-process through ``fastapi.testclient.TestClient`` (httpx)
with dev-login bearer tokens. Every record therefore passes the same validation, private storage,
text extraction/OCR, human-verification, encrypted retrieval-chunk and audit paths as real use.
Nothing clinical is inserted directly into the database, and encryption is never bypassed.

Direct ORM writes (time-shifting only, because the API deliberately rejects past values):
  * ``AccessPermission.expires_at`` of one grant is moved into the past to show an *expired* grant.
  * ``MedicalRecord.uploaded_at`` / ``created_at`` are aligned with each document's date so lists
    sort the way a year of real use would.
  * Older notifications are marked read through the API; no notification text is written directly.

``--reset`` removes only accounts whose email is in ``DEMO_EMAILS`` (all ``@medifact.example``):
patient accounts through ``DELETE /api/patient/account`` (which also deletes stored files), and
demo doctor accounts through the same ORM cascade the account deletion uses. Other users are never
touched. Running the script twice produces the same state.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from . import demo_content as C

REPO = Path(__file__).resolve().parents[2]
STATE_FILE = REPO / "demo_video" / "out" / "seed_state.json"


class SeedError(RuntimeError):
    pass


def _app():
    # Seeding performs a few hundred requests in a second; the per-IP limiter would throttle it.
    os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


class Api:
    """Tiny wrapper: bearer-token requests that fail loudly with the server's message."""

    def __init__(self, client, admin_key: str):
        self.c = client
        self.admin_key = admin_key

    def login(self, email: str, role: str, name: str) -> dict:
        r = self.c.post("/api/auth/dev-login", json={"email": email, "role": role, "name": name})
        self.c.cookies.clear()  # use explicit bearer tokens only; the session cookie would take precedence
        if r.status_code != 200:
            raise SeedError(f"dev-login failed for {email}: {r.status_code} {r.text}")
        data = r.json()
        return {"Authorization": f"Bearer {data['access_token']}", "_user": data["user"]}

    def req(self, method: str, path: str, h: dict | None = None, ok=(200, 201), **kw) -> Any:
        headers = {k: v for k, v in (h or {}).items() if not k.startswith("_")}
        r = self.c.request(method, path, headers=headers, **kw)
        if r.status_code not in ok:
            raise SeedError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
        ctype = r.headers.get("content-type", "")
        return r.json() if "json" in ctype else r.content

    def admin(self, method: str, path: str, **kw) -> Any:
        return self.req(method, path, {"X-Admin-Key": self.admin_key}, **kw)


# ---------------------------------------------------------------- reset
def reset_demo(api: Api) -> dict:
    from app.database import SessionLocal
    from app.models import User

    removed = {"patients": 0, "doctors": 0}
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.email.in_(C.DEMO_EMAILS)).all()
        found = [(u.email, u.role) for u in users]
    finally:
        db.close()
    for email, role in found:
        if role == "patient":
            h = api.login(email, "patient", "Demo")
            api.req("DELETE", "/api/patient/account", h, json={"confirm": "DELETE"})
            removed["patients"] += 1
    db = SessionLocal()
    try:
        for u in db.query(User).filter(User.email.in_(C.DEMO_EMAILS)).all():
            if u.role == "doctor":
                db.delete(u)
                removed["doctors"] += 1
        db.commit()
    finally:
        db.close()
    return removed


def demo_users_exist() -> bool:
    from app.database import SessionLocal
    from app.models import User

    db = SessionLocal()
    try:
        return db.query(User).filter(User.email.in_(C.DEMO_EMAILS)).count() > 0
    finally:
        db.close()


# ---------------------------------------------------------------- helpers
def _upload(api: Api, h: dict, path: Path, category: str, title: str, family_id: str | None = None) -> dict:
    mime = "application/pdf" if path.suffix == ".pdf" else "image/png"
    data = {"category": category, "title": title}
    if family_id:
        data["family_profile_id"] = family_id
    return api.req("POST", "/api/patient/records/upload", h, files={"file": (path.name, path.read_bytes(), mime)}, data=data)


def _rx_verified(rx: dict, today: date) -> dict:
    return {
        "doctor_name": rx["doctor"], "doctor_pmdc": rx["pmdc"],
        "patient_name": "Bilal Ahmed" if rx["key"].startswith("bilal") else C.PATIENT["full_name"],
        "prescription_date": C.d(rx["days_ago"], today),
        "medicines": [
            {"medicine_name": n, "strength": s, "dose": dose, "frequency": f, "duration": du, "route": ro,
             "special_instructions": ins}
            for n, s, dose, f, du, ro, ins in rx["medicines"]
        ],
        "notes": rx["notes"],
    }


def _lab_verified(lab: dict, today: date) -> dict:
    return {
        "lab_name": lab["lab"]["name"], "report_date": C.d(lab["days_ago"], today),
        "results": [
            {"test_name": t, "result_value": v, "unit": u, "reference_range": rng, "abnormal_flag": flag or None}
            for t, v, u, rng, flag in lab["results"]
        ],
        "summary": f"{len(lab['results'])} results verified by the patient from the printed report.",
    }


def _verify(api: Api, h: dict, rec_id: str, category: str, date_iso: str, data: dict) -> dict:
    return api.req("POST", f"/api/patient/records/{rec_id}/verify", h,
                   json={"category": category, "document_date": date_iso, "verified_data": data})


def _backdate_records(rec_dates: dict[str, str]) -> None:
    """Time-shift upload timestamps to the document date (API sets them to 'now')."""
    from app.database import SessionLocal
    from app.models import MedicalRecord

    db = SessionLocal()
    try:
        for rid, iso in rec_dates.items():
            rec = db.get(MedicalRecord, rid)
            if rec:
                ts = datetime.combine(date.fromisoformat(iso), time(10, 30), tzinfo=timezone.utc)
                rec.uploaded_at = ts
                rec.created_at = ts
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------- seed
def seed(api: Api, docs_dir: Path | None = None, today: date | None = None, verbose: bool = True,
         state_file: Path | None = STATE_FILE) -> dict:
    from .make_demo_docs import DEFAULT_OUT, generate

    today = today or date.today()
    rnd = random.Random(20261220)
    docs = generate(docs_dir or DEFAULT_OUT, today)
    log = print if verbose else (lambda *a, **k: None)
    state: dict[str, Any] = {"today": today.isoformat()}

    # ---- doctors
    log("• Doctors")
    dh = api.login(C.DOCTOR_EMAIL, "doctor", "Dr. " + C.DOCTOR["full_name"])
    dprof = api.req("POST", "/api/doctor/onboarding", dh, json=C.DOCTOR)["profile"]
    api.admin("POST", f"/api/admin/doctors/{dprof['id']}/review",
              json={"status": "verified", "notes": "Synthetic demo doctor - credentials reviewed (fictional PMDC number)."})
    sh = api.login(C.PENDING_DOCTOR_EMAIL, "doctor", "Dr. " + C.PENDING_DOCTOR["full_name"])
    sprof = api.req("POST", "/api/doctor/onboarding", sh, json=C.PENDING_DOCTOR)["profile"]
    state.update(doctor_profile_id=dprof["id"], doctor_code=dprof.get("doctor_code"),
                 pending_doctor_profile_id=sprof["id"])

    # ---- patient + family
    log("• Patient Ayesha Khan + family member Bilal Ahmed")
    ph = api.login(C.PATIENT_EMAIL, "patient", C.PATIENT["full_name"])
    patient_user_id = ph["_user"]["id"]
    api.req("POST", "/api/patient/onboarding", ph, json=C.PATIENT)
    fam = api.req("POST", "/api/patient/family", ph, json=C.FAMILY)
    fam_id = fam["id"]
    api.req("PATCH", "/api/patient/preferences", ph, json={"preferred_language": "en",
                                                              "preferences": {"summary_language": "bilingual", "assistant_language": "en"}})
    profile = api.req("GET", "/api/patient/profile", ph)
    patient_code = (profile.get("profile") or profile).get("patient_code")
    state.update(patient_user_id=patient_user_id, family_profile_id=fam_id, patient_code=patient_code)

    # onboarding demo patient: logged in once, onboarding intentionally not completed
    api.login(C.ONBOARDING_EMAIL, "patient", "New Patient")

    # ---- records
    log("• Uploading and verifying documents through the real upload + verification paths")
    rec_dates: dict[str, str] = {}
    rx_ids: dict[str, str] = {}
    rec_ids: dict[str, str] = {}
    for rx in C.PRESCRIPTIONS:
        rec = _upload(api, ph, docs[rx["key"]], "prescription", rx["title"])
        iso = C.d(rx["days_ago"], today)
        rec_dates[rec["id"]] = iso
        rec_ids[rx["key"]] = rec["id"]
        if rx.get("pending"):
            state["pending_record_id"] = rec["id"]
            continue
        done = _verify(api, ph, rec["id"], "prescription", iso, _rx_verified(rx, today))
        rx_ids[rx["key"]] = (done.get("prescription") or {}).get("id")
    for lab in C.LABS:
        rec = _upload(api, ph, docs[lab["key"]], "lab_report", lab["title"])
        iso = C.d(lab["days_ago"], today)
        rec_dates[rec["id"]] = iso
        rec_ids[lab["key"]] = rec["id"]
        _verify(api, ph, rec["id"], "lab_report", iso, _lab_verified(lab, today))
    rec = _upload(api, ph, docs["discharge"], "discharge_summary", C.DISCHARGE["title"])
    iso = C.d(C.DISCHARGE["days_ago"], today)
    rec_dates[rec["id"]] = iso
    rec_ids["discharge"] = rec["id"]
    _verify(api, ph, rec["id"], "discharge_summary", iso, {
        "summary": "3-day admission for high blood sugar with dehydration after a viral illness. Discharged stable; "
                   "continue usual diabetes and blood pressure medicines; follow up in 1 week.",
        "hospital": C.DISCHARGE["hospital"],
    })

    # Bilal (family member)
    rec = _upload(api, ph, docs["bilal_rx"], "prescription", C.BILAL_RX["title"], fam_id)
    iso = C.d(C.BILAL_RX["days_ago"], today)
    rec_dates[rec["id"]] = iso
    done = _verify(api, ph, rec["id"], "prescription", iso, _rx_verified(C.BILAL_RX, today))
    rx_ids["bilal_rx"] = (done.get("prescription") or {}).get("id")
    rec = _upload(api, ph, docs["bilal_lab"], "lab_report", C.BILAL_LAB["title"], fam_id)
    rec_ids["bilal_lab"] = rec["id"]
    iso = C.d(C.BILAL_LAB["days_ago"], today)
    rec_dates[rec["id"]] = iso
    _verify(api, ph, rec["id"], "lab_report", iso, _lab_verified(C.BILAL_LAB, today))
    manual = api.req("POST", "/api/patient/records/manual", ph, json={
        "category": "other", "title": "Eye check-up note (manual entry)", "document_date": C.d(90, today),
        "notes": "Reading glasses updated. Mild cataract changes noted by optometrist. Synthetic demo entry.",
        "family_profile_id": fam_id,
    })
    rec_dates[manual["id"]] = C.d(90, today)
    _backdate_records(rec_dates)
    state["record_ids"] = rec_ids

    # ---- medications (from verified prescriptions, explicit schedules)
    log("• Medications with explicit schedules")
    def rx_items(rx_id: str) -> dict[str, dict]:
        detail = api.req("GET", f"/api/patient/prescriptions/{rx_id}", ph)
        items = detail.get("items") or (detail.get("prescription") or {}).get("items") or []
        return {i["medicine_name"]: i for i in items}

    def from_rx(rx_key: str, name: str, schedules: list[dict], start_days: int, end_days: int | None = None) -> dict:
        item = rx_items(rx_ids[rx_key])[name]
        body = {"items": [{"prescription_item_id": item["id"], "schedules": schedules,
                           "start_date": C.d(start_days, today),
                           "end_date": C.d(end_days, today) if end_days is not None else None}],
                "confirm_verified_instructions": True}
        return api.req("POST", f"/api/medications/from-prescription/{rx_ids[rx_key]}", ph, json=body)["items"][0]

    concor5 = from_rx("rx1", "Concor", [{"slot": "morning", "time": "08:00", "label": "Before breakfast"}], 300, 121)
    api.req("PATCH", f"/api/medications/{concor5['id']}/status", ph, json={"status": "completed"})
    glucophage = from_rx("rx2", "Glucophage", [{"slot": "morning", "time": "08:30", "label": "After breakfast"},
                                               {"slot": "evening", "time": "20:30", "label": "After dinner"}], 120)
    concor10 = from_rx("rx2", "Concor", [{"slot": "morning", "time": "08:00", "label": "Before breakfast"}], 120)
    lipitor = from_rx("rx2", "Lipitor", [{"slot": "night", "time": "22:00", "label": "At bedtime"}], 120)
    augmentin = from_rx("rx3", "Augmentin", [{"slot": "morning", "time": "09:00", "label": "After breakfast"},
                                             {"slot": "evening", "time": "21:00", "label": "After dinner"}], 62, 58)
    api.req("PATCH", f"/api/medications/{augmentin['id']}/status", ph, json={"status": "completed"})
    panadol = from_rx("rx3", "Panadol", [{"slot": "custom", "time": "14:00", "label": "Only when needed (fever or pain)"}], 62)
    api.req("PATCH", f"/api/medications/{panadol['id']}/status", ph, json={"status": "paused"})
    bilal_med_item = rx_items(rx_ids["bilal_rx"])["Norvasc"]
    api.req("POST", f"/api/medications/from-prescription/{rx_ids['bilal_rx']}", ph, json={
        "items": [{"prescription_item_id": bilal_med_item["id"],
                   "schedules": [{"slot": "morning", "time": "09:00", "label": "After breakfast"}],
                   "start_date": C.d(45, today)}], "confirm_verified_instructions": True})

    # ---- adherence: ~21 days at ~85 %, today's later doses left pending
    log("• Adherence history")
    active = [glucophage, concor10, lipitor]
    now_utc = datetime.now(timezone.utc)
    adherence_count = 0
    statuses: list[str] = []
    for days_ago in range(21, -1, -1):
        dose_day = today - timedelta(days=days_ago)
        for med in active:
            for s in med["schedules"]:
                if days_ago == 0:
                    hh, mm = map(int, s["time"].split(":"))
                    due = datetime.combine(dose_day, time(hh, mm), tzinfo=timezone.utc)
                    if due > now_utc - timedelta(minutes=30) or s["time"] >= "20:00":
                        continue  # stays pending so "mark as taken" can be shown live
                    status = "taken"
                else:
                    roll = rnd.random()
                    status = "taken" if roll < 0.85 else ("missed" if roll < 0.95 else "skipped")
                statuses.append(status)
                body = {"schedule_id": s["id"], "dose_date": dose_day.isoformat(), "status": status}
                if status == "taken":
                    hh, mm = map(int, s["time"].split(":"))
                    taken = datetime.combine(dose_day, time(hh, mm), tzinfo=timezone.utc) + timedelta(minutes=rnd.randint(0, 40))
                    body["taken_at"] = min(taken, now_utc).isoformat()
                elif status == "skipped":
                    body["note"] = "Skipped - fasting for blood test" if rnd.random() < 0.5 else "Skipped - travelling"
                api.req("POST", "/api/medications/adherence", ph, json=body)
                adherence_count += 1
    state["adherence_taken_pct"] = round(100 * statuses.count("taken") / max(1, len(statuses)), 1)

    # ---- activities (30 days)
    log("• 30 days of health activities")
    activity_count = 0
    weight = 74.0
    for days_ago in range(29, -1, -1):
        day = today - timedelta(days=days_ago)
        at = lambda h, m=0: datetime.combine(day, time(h, m), tzinfo=timezone.utc).isoformat()  # noqa: E731
        weight += rnd.uniform(-0.25, 0.15)
        entries = [
            ("walking_minutes", rnd.choice([20, 25, 30, 30, 35, 40, 45, 15]), "min", at(13)),
            ("sleep_hours", round(rnd.uniform(5.8, 7.9), 1), "h", at(2)),
            ("water_glasses", rnd.randint(5, 9), "glasses", at(15)),
            ("bp_systolic", rnd.randint(124, 142), "mmHg", at(3)),
            ("bp_diastolic", rnd.randint(78, 90), "mmHg", at(3)),
            ("heart_rate", rnd.randint(66, 84), "bpm", at(3)),
        ]
        if days_ago % 3 == 0:
            entries.append(("weight_kg", round(weight, 1), "kg", at(2, 30)))
        for kind, value, unit, ts in entries:
            if datetime.fromisoformat(ts) > now_utc:
                ts = now_utc.isoformat()
            api.req("POST", "/api/patient/activities", ph,
                    json={"activity_type": kind, "value": value, "unit": unit, "recorded_at": ts})
            activity_count += 1
    for days_ago in (12, 5):
        api.req("POST", "/api/patient/activities", ph, json={
            "activity_type": "walking_minutes", "value": 30, "unit": "min", "note": "Synthetic demo entry",
            "recorded_at": datetime.combine(today - timedelta(days=days_ago), time(14), tzinfo=timezone.utc).isoformat(),
            "family_profile_id": fam_id})
        activity_count += 1

    # ---- doctor access: expired, revoked, active; QR; audit entries
    log("• Doctor access grants, QR token and audit trail")
    soon = (now_utc + timedelta(days=1)).isoformat()
    expired = api.req("POST", "/api/patient/access/grant", ph, json={
        "doctor_code": dprof["doctor_code"], "scope": "full_records", "expires_at": soon,
        "reason": "Second opinion before Ramadan (synthetic)"})
    from app.database import SessionLocal
    from app.models import AccessPermission

    db = SessionLocal()
    try:
        perm = db.get(AccessPermission, expired["id"])
        perm.granted_at = now_utc - timedelta(days=200)
        perm.expires_at = now_utc - timedelta(days=170)  # time-shift: API only accepts future expiry
        db.commit()
    finally:
        db.close()
    revoked = api.req("POST", "/api/patient/access/grant", ph, json={
        "doctor_code": dprof["doctor_code"], "family_profile_id": fam_id, "scope": "specific_records",
        "record_ids": [rec_ids["bilal_lab"]], "reason": "Share one lab report (synthetic)"})
    api.req("POST", f"/api/patient/access/{revoked['id']}/revoke", ph)
    active_grant = api.req("POST", "/api/patient/access/grant", ph, json={
        "doctor_code": dprof["doctor_code"], "scope": "full_records",
        "expires_at": (now_utc + timedelta(days=90)).isoformat(), "reason": "Ongoing diabetes and BP care"})
    qr = api.req("POST", "/api/patient/access/qr", ph, json={
        "scope": "full_records", "expires_in_minutes": 1440, "permission_minutes": 120, "max_uses": 3})
    state.update(active_grant_id=active_grant["id"], qr_token=qr["token"], qr_redeem_url=qr["redeem_url"])

    # doctor activity (creates audit entries: profile/records viewed)
    pid = patient_user_id
    api.req("GET", f"/api/doctor/patients/{pid}", dh)
    api.req("GET", f"/api/doctor/patients/{pid}/records", dh)
    api.req("GET", f"/api/doctor/patients/{pid}/records/{rec_ids['lab4']}", dh)

    # ---- consultations, signed prescription, appointment, invitation
    log("• Consultations, signed e-prescription, appointment and invitation")
    c1 = api.req("POST", f"/api/doctor/patients/{pid}/consultations", dh, json={
        "consultation_date": C.d(120, today), "chief_complaint": "Home BP readings above 140/90 for two weeks.",
        "relevant_history": "Type 2 diabetes and hypertension (patient-reported). Penicillin allergy.",
        "examination_notes": "BP 146/92 mmHg, pulse 78/min, BMI 28.",
        "assessment": "Blood pressure above target on current dose.",
        "follow_up_instructions": "Concor increased to 10 mg by the doctor. Keep a home BP log.",
        "follow_up_date": C.d(30, today), "status": "finalized"})
    api.req("POST", f"/api/doctor/consultations/{c1['id']}/notes", dh,
            json={"section": "plan", "content": "Repeat HbA1c and lipid profile before next visit."})
    c2 = api.req("POST", f"/api/doctor/patients/{pid}/consultations", dh, json={
        "consultation_date": C.d(26, today), "chief_complaint": "Routine diabetes follow-up with new lab results.",
        "relevant_history": "HbA1c improved from 7.8% to 6.6% over the year (patient-verified lab reports).",
        "examination_notes": "BP 132/84 mmHg, weight 73.4 kg.",
        "assessment": "Diabetes and blood pressure improving on current medicines.",
        "follow_up_instructions": "Continue current medicines. Walk 30 minutes daily.",
        "follow_up_date": C.d(-64, today), "status": "finalized"})
    api.req("POST", f"/api/doctor/consultations/{c2['id']}/notes", dh,
            json={"section": "note", "content": "Patient keeps a good medicine log in MediFact."})
    draft = api.req("POST", f"/api/doctor/consultations/{c2['id']}/prescriptions", dh, json={
        "prescription_date": C.d(26, today), "follow_up_date": C.d(-64, today),
        "notes": "Continue current medicines. Synthetic demo e-prescription.",
        "items": [
            {"medicine_name": "Glucophage", "strength": "500mg", "dose": "1 tablet", "frequency": "1+0+1",
             "duration": "3 months", "route": "oral", "special_instructions": "after meal"},
            {"medicine_name": "Concor", "strength": "10mg", "dose": "1 tablet", "frequency": "1+0+0",
             "duration": "3 months", "route": "oral", "special_instructions": "morning"},
            {"medicine_name": "Lipitor", "strength": "10mg", "dose": "1 tablet", "frequency": "0+0+1",
             "duration": "3 months", "route": "oral", "special_instructions": "at night"},
        ]})
    signed = api.req("POST", f"/api/doctor/prescriptions/{draft['id']}/sign", dh,
                     json={"signature_name": C.DOCTOR_SIGNATURE, "confirm": True})
    appt_at = datetime.combine(today + timedelta(days=5), time(12, 0), tzinfo=timezone.utc).isoformat()
    api.req("POST", "/api/doctor/appointments", dh, json={
        "patient_code": patient_code, "scheduled_at": appt_at, "reason": "3-month diabetes and BP review"})
    inv = api.req("POST", "/api/doctor/invitations", dh, json={
        "email": C.INVITE_EMAIL, "patient_name": "Zara Malik (fictional)", "note": "Please share your recent lab reports."})
    state.update(consultation_ids=[c1["id"], c2["id"]], signed_prescription_id=signed["id"], invitation_code=inv["invite_code"])

    # ---- assistant: one saved conversation with two cited answers
    log("• Assistant conversation")
    a1 = api.req("POST", "/api/ai/assistant", ph, json={"question": "What is my latest cholesterol result?"})
    a2 = api.req("POST", "/api/ai/assistant", ph, json={
        "question": "Who prescribed Concor 10mg?", "conversation_id": a1["conversation_id"]})
    state.update(conversation_id=a1["conversation_id"], assistant_sources=[len(a1["sources"]), len(a2["sources"])])

    # ---- notifications: keep the 5 newest unread, mark older ones read
    notes = api.req("GET", "/api/patient/notifications", ph)
    items = notes if isinstance(notes, list) else (notes.get("items") or notes.get("notifications") or [])
    for n in items[5:]:
        if not n.get("read_at") and not n.get("is_read"):
            api.req("POST", f"/api/patient/notifications/{n['id']}/read", ph)
    for n in items[1:5:2]:
        api.req("POST", f"/api/patient/notifications/{n['id']}/read", ph)

    # ---- summary
    counts = summarize(api, ph, dh, fam_id)
    counts["adherence_entries"] = adherence_count
    counts["activities"] = activity_count
    state["counts"] = counts
    if state_file:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        state_file.write_text(json.dumps(state, indent=2))
    return state


def summarize(api: Api, ph: dict, dh: dict, fam_id: str) -> dict:
    def n(x):
        if isinstance(x, list):
            return len(x)
        for k in ("items", "records", "results", "notifications", "reports", "permissions", "conversations", "data"):
            if isinstance(x.get(k), list):
                return len(x[k])
        return 0

    return {
        "records": n(api.req("GET", "/api/patient/records", ph, params={"limit": 100})),
        "bilal_records": n(api.req("GET", "/api/patient/records", ph, params={"family_profile_id": fam_id, "limit": 100})),
        "prescriptions": n(api.req("GET", "/api/patient/prescriptions", ph)),
        "lab_reports": n(api.req("GET", "/api/patient/labs", ph)),
        "medications": n(api.req("GET", "/api/medications", ph)),
        "access_grants": n(api.req("GET", "/api/patient/access", ph)),
        "notifications": n(api.req("GET", "/api/patient/notifications", ph)),
        "conversations": n(api.req("GET", "/api/ai/conversations", ph)),
        "doctor_consultations": n(api.req("GET", "/api/doctor/consultations", dh)),
        "doctor_prescriptions": n(api.req("GET", "/api/doctor/prescriptions", dh)),
        "doctor_appointments": n(api.req("GET", "/api/doctor/appointments", dh)),
        "doctor_invitations": n(api.req("GET", "/api/doctor/invitations", dh)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seed synthetic MediFact demo data.")
    ap.add_argument("--reset", action="store_true", help="delete demo accounts (only @medifact.example demo emails) first")
    ap.add_argument("--reset-only", action="store_true", help="delete demo accounts and stop")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    from app.config import settings

    with _app() as client:
        api = Api(client, settings.admin_api_key)
        if args.reset or args.reset_only:
            removed = reset_demo(api)
            print(f"Reset: removed {removed['patients']} demo patient(s) and {removed['doctors']} demo doctor(s).")
            if args.reset_only:
                return 0
        elif demo_users_exist():
            print("Demo accounts already exist. Re-run with --reset to rebuild them (only demo accounts are removed).")
            return 1
        state = seed(api, verbose=not args.quiet)

    print("\nSeed complete (synthetic data only).")
    for k, v in state["counts"].items():
        print(f"  {k:22s} {v}")
    print(f"  adherence taken        {state['adherence_taken_pct']}%")
    print("\nDemo logins (dev login):")
    print(f"  patient          {C.PATIENT_EMAIL}")
    print(f"  doctor verified  {C.DOCTOR_EMAIL}")
    print(f"  doctor pending   {C.PENDING_DOCTOR_EMAIL}")
    print(f"  onboarding       {C.ONBOARDING_EMAIL}")
    print(f"  admin key        (ADMIN_API_KEY from backend/.env)")
    print(f"\nState for the demo recorder: {STATE_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
