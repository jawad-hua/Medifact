from datetime import datetime, timedelta, timezone

import fitz

from app.config import settings
from app.database import SessionLocal
from app.models import AIConversation, MedicalRecord, User
from tests.conftest import (
    LAB_TEXT_1, LAB_TEXT_2, PATIENT_PAYLOAD, grant_by_doctor_code, make_doctor, make_patient, upload_and_verify_lab,
    upload_and_verify_rx, upload_rx,
)


def _pdf_text(content: bytes) -> str:
    doc = fitz.open(stream=content, filetype="pdf")
    text = "\n".join(page.get_text() for page in doc)
    doc.close()
    return text


def _full_patient(client, email="pdf.patient@example.com"):
    p = make_patient(client, email, PATIENT_PAYLOAD)
    upload_and_verify_rx(client, p["headers"])
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1, title="CBC January")
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_2, title="CBC May")
    rx = client.get("/api/patient/prescriptions", headers=p["headers"]).json()["items"][0]
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", headers=p["headers"], json={
        "items": [{"prescription_item_id": rx["items"][0]["id"],
                   "schedules": [{"slot": "morning", "time": "08:00"}, {"slot": "night", "time": "20:00"}]}],
    })
    assert r.status_code == 200, r.text
    return p


def test_patient_summary_pdf_is_real_and_includes_selected_sections(client):
    p = _full_patient(client)
    r = client.get("/api/patient/summary/pdf", headers=p["headers"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/pdf")
    assert "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"%PDF")
    text = _pdf_text(r.content)
    low = text.lower()
    assert "sara ahmed" in low
    assert "B+" in text
    assert "penicillin" in low and "hypothyroidism" in low
    assert "panadol" in low
    assert "hemoglobin" in low and "13.5" in text and "12.1" in text
    assert "medifact" in low
    assert "summary" in low
    # Honest labelling of sources / verification
    assert "patient-verified" in low or "patient verified" in low or "verified" in low

    # Section selection: excluding everything but profile removes other sections
    only_profile = client.get(
        "/api/patient/summary/pdf?allergies=false&conditions=false&medications=false&prescriptions=false"
        "&labs=false&timeline=false&consultations=false&records=false", headers=p["headers"])
    assert only_profile.status_code == 200
    txt2 = _pdf_text(only_profile.content).lower()
    assert "sara ahmed" in txt2
    assert "penicillin" not in txt2
    assert "panadol" not in txt2
    assert "hemoglobin" not in txt2

    # Nothing selected -> validation error
    none = client.get(
        "/api/patient/summary/pdf?profile=false&allergies=false&conditions=false&medications=false"
        "&prescriptions=false&labs=false&timeline=false&consultations=false&records=false", headers=p["headers"])
    assert none.status_code == 400

    # Family-profile summary contains only the family member
    fam = client.post("/api/patient/family", json={"full_name": "Ahmed Senior", "relation": "Father", "blood_group": "O+"},
                      headers=p["headers"]).json()
    client.post("/api/patient/records/manual", json={"category": "other", "title": "Father ECG note",
                                                     "notes": "Normal sinus rhythm", "family_profile_id": fam["id"]},
                headers=p["headers"])
    fam_pdf = client.get(f"/api/patient/summary/pdf?family_profile_id={fam['id']}", headers=p["headers"])
    assert fam_pdf.status_code == 200
    fam_txt = _pdf_text(fam_pdf.content).lower()
    assert "ahmed senior" in fam_txt and "father ecg note" in fam_txt
    assert "penicillin" not in fam_txt and "panadol" not in fam_txt
    # Another account cannot export my family profile
    other = make_patient(client, "pdf.other@example.com")
    assert client.get(f"/api/patient/summary/pdf?family_profile_id={fam['id']}", headers=other["headers"]).status_code == 404

    # Export is audited
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert sum(1 for a in audit if a["action"] == "export_summary_pdf") == 3


def test_data_export_contains_complete_own_data_only(client):
    p = _full_patient(client, "export.patient@example.com")
    other = make_patient(client, "export.other@example.com", PATIENT_PAYLOAD)
    upload_and_verify_rx(client, other["headers"])
    d = make_doctor(client, "dr.export@example.com")
    grant_by_doctor_code(client, p["headers"], d["profile"]["doctor_code"], scope="full_records")
    r = client.post("/api/patient/family", json={"full_name": "Ahmed Junior", "relation": "Son", "is_minor": True,
                                                 "guardian_name": "Sara Ahmed", "guardian_consent": True},
                    headers=p["headers"])
    assert r.status_code == 200, r.text
    # A minor family profile cannot be created without guardian consent
    assert client.post("/api/patient/family", json={"full_name": "No Consent", "relation": "Son", "is_minor": True},
                       headers=p["headers"]).status_code == 400
    client.post("/api/patient/activities", json={"activity_type": "walking_minutes", "value": 30}, headers=p["headers"])
    client.post("/api/ai/assistant", json={"question": "What is my blood group?"}, headers=p["headers"])

    r = client.get("/api/patient/export", headers=p["headers"])
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "")
    data = r.json()
    assert data["account"]["email"] == "export.patient@example.com"
    assert data["profile"]["full_name"] == "Sara Ahmed"
    assert [a["allergen"] for a in data["allergies"]] == ["Penicillin"]
    assert [c["name"] for c in data["conditions"]] == ["Hypothyroidism"]
    assert len(data["prescriptions"]) == 1 and len(data["labs"]) == 2
    assert len(data["records"]) == 3
    assert len(data["medications"]) == 1 and data["medications"][0]["medicine_name"] == "Panadol"
    assert len(data["activities"]) == 1
    assert len(data["family_profiles"]) == 1 and data["family_profiles"][0]["full_name"] == "Ahmed Junior"
    assert len(data["access_permissions"]) == 1 and data["access_permissions"][0]["status"] == "active"
    assert data["exported_at"]
    # no other patient's data, no internal password/secret fields
    blob = r.text.lower()
    assert "export.other@example.com" not in blob
    assert "password" not in blob and "secret" not in blob
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert any(a["action"] == "data_export" for a in audit)


def test_activities_validation_and_summary(client):
    p = make_patient(client, "act.patient@example.com")
    now = datetime.now(timezone.utc)
    assert client.post("/api/patient/activities", json={"activity_type": "walking_minutes", "value": 30,
                                                         "recorded_at": (now - timedelta(days=1)).isoformat()},
                       headers=p["headers"]).status_code == 200
    assert client.post("/api/patient/activities", json={"activity_type": "walking_minutes", "value": 20,
                                                         "recorded_at": now.isoformat()}, headers=p["headers"]).status_code == 200
    assert client.post("/api/patient/activities", json={"activity_type": "water_glasses", "value": 8},
                       headers=p["headers"]).status_code == 200
    obs = client.post("/api/patient/activities", json={"activity_type": "observation", "note": "Felt dizzy after lunch"},
                      headers=p["headers"])
    assert obs.status_code == 200 and obs.json()["value"] is None
    # validation
    assert client.post("/api/patient/activities", json={"activity_type": "walking_minutes"}, headers=p["headers"]).status_code == 400
    assert client.post("/api/patient/activities", json={"activity_type": "observation", "note": "  "},
                       headers=p["headers"]).status_code == 400
    assert client.post("/api/patient/activities", json={"activity_type": "sleep_hours", "value": 7,
                                                         "recorded_at": (now + timedelta(days=1)).isoformat()},
                       headers=p["headers"]).status_code == 400
    assert client.post("/api/patient/activities", json={"activity_type": "sleep_hours", "value": 7,
                                                         "family_profile_id": "nope"}, headers=p["headers"]).status_code == 404

    listed = client.get("/api/patient/activities", headers=p["headers"]).json()
    assert len(listed["items"]) == 4 and "not clinically verified" in listed["note"]
    walking = client.get("/api/patient/activities?activity_type=walking_minutes", headers=p["headers"]).json()["items"]
    assert len(walking) == 2 and all(w["unit"] == "min" and w["self_reported"] is True for w in walking)

    daily = client.get("/api/patient/activities/summary?period=daily", headers=p["headers"]).json()
    assert len(daily["buckets"]) == 14 and "not clinically verified" in daily["note"]
    assert daily["overall"]["walking_minutes"]["total"] == 50 and daily["overall"]["walking_minutes"]["count"] == 2
    assert daily["overall"]["water_glasses"]["total"] == 8
    today_bucket = daily["buckets"][-1]
    assert today_bucket["totals"]["walking_minutes"] == 20
    assert daily["buckets"][-2]["totals"]["walking_minutes"] == 30
    assert daily["buckets"][0]["totals"] == {}  # empty days are shown as gaps, not fabricated
    weekly = client.get("/api/patient/activities/summary?period=weekly", headers=p["headers"]).json()
    assert len(weekly["buckets"]) == 8
    assert client.get("/api/patient/activities/summary?period=yearly", headers=p["headers"]).status_code == 422

    # family scoping of activities
    fam = client.post("/api/patient/family", json={"full_name": "Ahmed Senior", "relation": "Father"}, headers=p["headers"]).json()
    client.post("/api/patient/activities", json={"activity_type": "weight_kg", "value": 78, "family_profile_id": fam["id"]},
                headers=p["headers"])
    prim = client.get("/api/patient/activities/summary", headers=p["headers"]).json()
    fam_sum = client.get(f"/api/patient/activities/summary?family_profile_id={fam['id']}", headers=p["headers"]).json()
    assert "weight_kg" not in prim["overall"] and "walking_minutes" not in fam_sum["overall"]
    assert fam_sum["overall"]["weight_kg"]["total"] == 78

    # delete: owner only
    other = make_patient(client, "act.other@example.com")
    act_id = listed["items"][0]["id"]
    assert client.delete(f"/api/patient/activities/{act_id}", headers=other["headers"]).status_code == 404
    assert client.delete(f"/api/patient/activities/{act_id}", headers=p["headers"]).status_code == 200
    assert client.delete(f"/api/patient/activities/{act_id}", headers=p["headers"]).status_code == 404
    assert len(client.get("/api/patient/activities", headers=p["headers"]).json()["items"]) == 3


def test_notifications_read_and_read_all(client):
    p = make_patient(client, "notif.patient@example.com")
    d = make_doctor(client, "dr.notif@example.com")
    grant_by_doctor_code(client, p["headers"], d["profile"]["doctor_code"], scope="full_records")
    client.post("/api/patient/access/grant", json={"doctor_code": d["profile"]["doctor_code"], "scope": "full_records"},
                headers=p["headers"])  # updates existing, still notifies doctor
    # patient has at least the doctor-arrival? no: patient only gets notifications from doctors actions; create one via appointment
    pcode = p["user"]["profile"]["patient_code"]
    at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    client.post("/api/doctor/appointments", json={"patient_code": pcode, "scheduled_at": at, "reason": "Checkup"},
                headers=d["headers"])
    n = client.get("/api/patient/notifications", headers=p["headers"]).json()
    assert n["unread"] == 1 and len(n["items"]) == 1
    nid = n["items"][0]["id"]
    other = make_patient(client, "notif.other@example.com")
    assert client.post(f"/api/patient/notifications/{nid}/read", headers=other["headers"]).status_code == 404
    assert client.post(f"/api/patient/notifications/{nid}/read", headers=p["headers"]).status_code == 200
    n = client.get("/api/patient/notifications?unread_only=true", headers=p["headers"]).json()
    assert n["unread"] == 0 and n["items"] == []
    assert client.post("/api/doctor/appointments", json={"patient_code": pcode, "scheduled_at": at, "reason": "Second"},
                       headers=d["headers"]).status_code == 200
    assert client.get("/api/doctor/notifications", headers=d["headers"]).json()["unread"] >= 1
    assert client.post("/api/doctor/notifications/read-all", headers=d["headers"]).status_code == 200
    assert client.get("/api/doctor/notifications", headers=d["headers"]).json()["unread"] == 0


def test_account_deletion_removes_everything_and_invalidates_access(client):
    p = _full_patient(client, "delete.patient@example.com")
    orig_code = client.get("/api/patient/profile", headers=p["headers"]).json()["profile"]["patient_code"]
    d = make_doctor(client, "dr.delete@example.com")
    grant_by_doctor_code(client, p["headers"], d["profile"]["doctor_code"], scope="full_records")
    client.post("/api/ai/assistant", json={"question": "What is my blood group?"}, headers=p["headers"])
    records = client.get("/api/patient/records", headers=p["headers"]).json()["items"]
    rec_dirs = [settings.storage_dir / "records" / r["id"] for r in records]
    assert all(d0.exists() for d0 in rec_dirs)
    user_id = p["user"]["id"]

    # Confirmation must be exact
    assert client.delete("/api/patient/account", headers=p["headers"]).status_code == 422
    r = client.request("DELETE", "/api/patient/account", json={"confirm": "delete"}, headers=p["headers"])
    assert r.status_code == 422

    r = client.request("DELETE", "/api/patient/account", json={"confirm": "DELETE"}, headers=p["headers"])
    assert r.status_code == 200 and r.json()["ok"] is True
    # files are gone
    assert not any(d0.exists() for d0 in rec_dirs)
    # token no longer works
    assert client.get("/api/patient/profile", headers=p["headers"]).status_code == 401
    # DB rows are removed and doctor access ends
    db = SessionLocal()
    try:
        assert db.get(User, user_id) is None
        assert db.query(MedicalRecord).filter(MedicalRecord.owner_user_id == user_id).count() == 0
        assert db.query(AIConversation).filter(AIConversation.user_id == user_id).count() == 0
    finally:
        db.close()
    assert client.get("/api/doctor/patients", headers=d["headers"]).json()["items"] == []
    assert client.get(f"/api/doctor/patients/{user_id}", headers=d["headers"]).status_code in (403, 404)
    # same email can register fresh; it is a new, empty account
    data = client.post("/api/auth/dev-login", json={"email": "delete.patient@example.com", "role": "patient"}).json()
    assert data["user"]["id"] != user_id
    from tests.conftest import auth
    fresh = auth(data["access_token"])
    # A brand-new account starts empty and must complete onboarding
    assert client.get("/api/patient/records", headers=fresh).json()["total"] == 0
    new_prof = client.get("/api/patient/profile", headers=fresh).json()["profile"]
    assert new_prof["full_name"] != "Sara Ahmed" and new_prof["patient_code"] != orig_code
    assert client.post("/api/patient/onboarding",
                       json={"full_name": "New Start", "gender": "Female"}, headers=fresh).status_code == 200
    assert client.get("/api/patient/records", headers=fresh).json()["total"] == 0
    assert client.get("/api/medications", headers=fresh).json()["items"] == []
    assert client.get("/api/patient/prescriptions", headers=fresh).json()["items"] == []
