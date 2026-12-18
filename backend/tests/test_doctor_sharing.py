from datetime import datetime, timedelta, timezone

from app.database import SessionLocal
from app.models import AccessPermission, QRAccessToken, utcnow
from tests.conftest import (
    ADMIN_KEY, LAB_TEXT_1, LAB_TEXT_2, PATIENT_PAYLOAD, RX_VERIFIED, auth, grant_by_doctor_code, make_doctor,
    make_patient, make_pdf, upload_and_verify_lab, upload_and_verify_rx, upload_rx,
)


def _future(days: int = 3) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def test_consent_flow_consultation_prescription_signing_and_revocation(client):
    p = make_patient(client, "sara.flow@example.com", PATIENT_PAYLOAD)
    d = make_doctor(client, "dr.flow@example.com")
    pid = p["user"]["id"]
    dcode = d["profile"]["doctor_code"]

    # Without consent the doctor sees nothing and the denial is audited
    assert client.get("/api/doctor/patients", headers=d["headers"]).json()["items"] == []
    assert client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).status_code == 403
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert any(a["action"] == "access_denied" and a["actor_role"] == "doctor" for a in audit)

    # Patient uploads verified records before sharing
    rx_rec = upload_and_verify_rx(client, p["headers"])
    lab_rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    rx_doc_id = rx_rec["documents"][0]["id"]
    lab_doc_id = lab_rec["documents"][0]["id"]

    # Doctor directory shows only verified doctors
    doctors = client.get("/api/patient/access/doctors", headers=p["headers"]).json()["items"]
    assert [x["doctor_code"] for x in doctors] == [dcode]

    # Grant full access
    perm = grant_by_doctor_code(client, p["headers"], dcode, scope="full_records", reason="Second opinion",
                                expires_at=_future(7))
    assert perm["status"] == "active" and perm["granted_via"] == "manual"
    assert perm["doctor"]["full_name"] == "Ayesha Khan"
    assert perm["granted_at"] and perm["expires_at"]
    grants = client.get("/api/patient/access", headers=p["headers"]).json()
    assert grants["active_count"] == 1

    # Doctor now sees the patient
    patients = client.get("/api/doctor/patients", headers=d["headers"]).json()["items"]
    assert len(patients) == 1 and patients[0]["owner_user_id"] == pid and patients[0]["scope"] == "full_records"
    dash = client.get("/api/doctor/dashboard", headers=d["headers"]).json()
    assert dash["stats"]["authorized_patients"] == 1

    overview = client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).json()
    assert overview["profile"]["full_name"] == "Sara Ahmed"
    assert overview["profile"]["blood_group"] == "B+"
    assert [a["allergen"] for a in overview["allergies"]] == ["Penicillin"]
    assert {r["id"] for r in overview["records"]} == {rx_rec["id"], lab_rec["id"]}
    assert len(overview["prescriptions"]) == 1 and len(overview["labs"]) == 1

    listing = client.get(f"/api/doctor/patients/{pid}/records", headers=d["headers"]).json()
    assert listing["total"] == 2 and listing["scope"] == "full_records"
    detail = client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}", headers=d["headers"]).json()
    assert detail["verified_data"]["medicines"]
    dl = client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}/documents/{rx_doc_id}", headers=d["headers"])
    assert dl.status_code == 200 and dl.content.startswith(b"%PDF")
    labs = client.get(f"/api/doctor/patients/{pid}/labs", headers=d["headers"]).json()
    assert len(labs["items"]) == 1
    timeline = client.get(f"/api/doctor/patients/{pid}/timeline", headers=d["headers"]).json()
    assert timeline["items"]

    # Consultation with diagnosis becomes a clinician-confirmed condition on patient side
    r = client.post(f"/api/doctor/patients/{pid}/consultations", headers=d["headers"], json={
        "chief_complaint": "Recurrent headache for 2 weeks",
        "relevant_history": "No trauma. Desk job, poor sleep.",
        "examination_notes": "BP 120/80, no focal deficit.",
        "assessment": "Tension-type headache; monitor.",
        "follow_up_instructions": "Hydration, sleep hygiene, review in 2 weeks.",
        "follow_up_date": "2026-12-30",
        "diagnoses": [{"name": "Tension-type headache", "notes": "Clinical impression"}],
    })
    assert r.status_code == 200, r.text
    consult = r.json()
    assert consult["status"] == "finalized" and consult["doctor_name"] == "Ayesha Khan"
    assert consult["consultation_date"]
    notes = client.post(f"/api/doctor/consultations/{consult['id']}/notes", json={"section": "plan", "content": "Lifestyle advice given"},
                        headers=d["headers"])
    assert notes.status_code == 200
    r = client.patch(f"/api/doctor/consultations/{consult['id']}", json={"assessment": "Tension-type headache (updated)"},
                     headers=d["headers"])
    assert r.json()["assessment"].endswith("(updated)")

    conds = client.get("/api/patient/profile", headers=p["headers"]).json()["conditions"]
    assert any(c["name"] == "Tension-type headache" and c["source"] == "clinician_confirmed" for c in conds)
    tl = client.get("/api/patient/timeline", headers=p["headers"]).json()["items"]
    assert any(e["type"] == "consultation" and e["record_id"] is None for e in tl)
    assert any(e["type"] == "condition" and e["verification_label"] == "Clinician-confirmed" for e in tl)
    p_notes = client.get("/api/patient/notifications", headers=p["headers"]).json()["items"]
    assert any("consultation" in n["title"].lower() for n in p_notes)

    # Doctor drafts a prescription; nothing is visible to the patient yet
    rx_body = {
        "consultation_id": consult["id"], "prescription_date": "2026-12-17",
        "notes": "Take with water. Return if symptoms worsen.",
        "follow_up_date": "2026-12-30",
        "items": [
            {"medicine_name": "Paracetamol", "strength": "500mg", "dose": "1 tablet", "frequency": "1+0+1",
             "duration": "5 days", "route": "oral", "special_instructions": "after meals"},
            {"medicine_name": "Amitriptyline", "strength": "10mg", "dose": "1 tablet", "frequency": "0+0+1",
             "duration": "14 days", "route": "oral", "special_instructions": "at night"},
        ],
    }
    r = client.post(f"/api/doctor/consultations/{consult['id']}/prescriptions", json=rx_body, headers=d["headers"])
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["status"] == "draft" and draft["version"] == 1 and draft["record_id"] is None
    assert draft["doctor_name"] == "Dr. Ayesha Khan" and draft["doctor_pmdc"] == d["profile"]["pmdc_number"]
    assert [i["medicine_name"] for i in draft["items"]] == ["Paracetamol", "Amitriptyline"]
    assert all(i["verified"] is False for i in draft["items"])
    assert len(client.get("/api/patient/records", headers=p["headers"]).json()["items"]) == 2  # no draft record
    # editing a draft replaces its items and keeps it a draft
    edited = dict(rx_body)
    edited["notes"] = "Take after food."
    edited["items"] = rx_body["items"] + [{"medicine_name": "Omeprazole", "strength": "20mg", "dose": "1 capsule",
                                           "frequency": "1+0+0", "duration": "14 days", "route": "oral",
                                           "special_instructions": "before breakfast"}]
    r = client.patch(f"/api/doctor/prescriptions/{draft['id']}", json=edited, headers=d["headers"])
    assert r.status_code == 200 and len(r.json()["items"]) == 3 and r.json()["status"] == "draft"
    assert r.json()["notes"] == "Take after food."
    # cannot create medication schedules from a draft
    r = client.post(f"/api/medications/from-prescription/{draft['id']}", headers=p["headers"], json={
        "items": [{"prescription_item_id": draft["items"][0]["id"], "schedules": [{"slot": "morning", "time": "08:00"}]}]})
    assert r.status_code in (404, 400, 409)

    # Signing requires exact signature match and explicit confirmation
    assert client.post(f"/api/doctor/prescriptions/{draft['id']}/sign", json={"signature_name": "Someone Else"},
                       headers=d["headers"]).status_code == 400
    assert client.post(f"/api/doctor/prescriptions/{draft['id']}/sign", json={"signature_name": "Ayesha Khan", "confirm": False},
                       headers=d["headers"]).status_code == 400
    r = client.post(f"/api/doctor/prescriptions/{draft['id']}/sign", json={"signature_name": "Dr. Ayesha Khan", "confirm": True},
                    headers=d["headers"])
    assert r.status_code == 200, r.text
    signed = r.json()
    assert signed["status"] == "signed" and signed["signed_at"] and signed["signature_name"] == "Dr. Ayesha Khan"
    assert signed["record_id"] and all(i["verified"] for i in signed["items"])
    # signed prescription cannot be edited or re-signed
    assert client.patch(f"/api/doctor/prescriptions/{draft['id']}", json=edited, headers=d["headers"]).status_code == 409
    assert client.post(f"/api/doctor/prescriptions/{draft['id']}/sign", json={"signature_name": "Dr. Ayesha Khan"},
                       headers=d["headers"]).status_code == 409

    # Patient now sees a doctor-signed record (source doctor, verified)
    p_records = client.get("/api/patient/records", headers=p["headers"]).json()
    assert p_records["total"] == 3
    signed_rec = client.get(f"/api/patient/records/{signed['record_id']}", headers=p["headers"]).json()
    assert signed_rec["source"] == "doctor" and signed_rec["processing_status"] == "verified"
    assert signed_rec["verified_data"]["prescription_status"] == "signed"
    assert signed_rec["prescription"]["status"] == "signed"
    assert len(signed_rec["verified_data"]["medicines"]) == 3
    tl_items = client.get("/api/patient/timeline", headers=p["headers"]).json()["items"]
    assert any(e["type"] == "record" and e["category"] == "prescription" and e["record_id"] == signed["record_id"]
               and e["source"] == "Clinician" for e in tl_items)
    p_notes = client.get("/api/patient/notifications", headers=p["headers"]).json()["items"]
    assert any("prescription" in n["title"].lower() for n in p_notes)

    # Patient may now create medication schedules from the signed prescription (explicit slots only)
    r = client.post(f"/api/medications/from-prescription/{signed['id']}", headers=p["headers"], json={
        "items": [{"prescription_item_id": signed["items"][0]["id"], "schedules": [{"slot": "morning", "time": "08:00"}]}],
    })
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["source"] == "prescription_verified"
    assert r.json()["items"][0]["medicine_name"] == "Paracetamol"

    # Prescription PDF available to doctor and patient, not to other users
    pdf_d = client.get(f"/api/prescriptions/{signed['id']}/pdf", headers=d["headers"])
    assert pdf_d.status_code == 200 and pdf_d.content.startswith(b"%PDF")
    pdf_p = client.get(f"/api/prescriptions/{signed['id']}/pdf", headers=p["headers"])
    assert pdf_p.status_code == 200 and pdf_p.content.startswith(b"%PDF")
    other_p = make_patient(client, "other.rx@example.com")
    other_d = make_doctor(client, "dr.other@example.com")
    assert client.get(f"/api/prescriptions/{signed['id']}/pdf", headers=other_p["headers"]).status_code == 403
    assert client.get(f"/api/prescriptions/{signed['id']}/pdf", headers=other_d["headers"]).status_code == 403

    # Revision: new draft version 2; signing v2 marks v1 as revised, original record preserved
    rev_body = dict(edited)
    rev_body["items"] = edited["items"][:2]
    rev_body["notes"] = "Amitriptyline stopped; two medicines only."
    r = client.post(f"/api/doctor/prescriptions/{signed['id']}/revise", json=rev_body, headers=d["headers"])
    assert r.status_code == 200, r.text
    v2 = r.json()
    assert v2["status"] == "draft" and v2["version"] == 2 and v2["parent_prescription_id"] == signed["id"]
    assert len(v2["items"]) == 2
    # original is still signed until v2 is signed
    assert client.get(f"/api/doctor/prescriptions/{signed['id']}", headers=d["headers"]).json()["status"] == "signed"
    # cannot create a second revision while a draft exists
    assert client.post(f"/api/doctor/prescriptions/{signed['id']}/revise", json=rev_body, headers=d["headers"]).status_code == 409
    r = client.post(f"/api/doctor/prescriptions/{v2['id']}/sign", json={"signature_name": "Dr. Ayesha Khan"}, headers=d["headers"])
    assert r.status_code == 200, r.text
    v2s = r.json()
    assert v2s["status"] == "signed" and v2s["record_id"] and v2s["record_id"] != signed["record_id"]
    v1_after = client.get(f"/api/doctor/prescriptions/{signed['id']}", headers=d["headers"]).json()
    assert v1_after["status"] == "revised"
    # both versions remain as separate records for audit; patient still has full history
    assert client.get("/api/patient/records", headers=p["headers"]).json()["total"] == 4
    v1_rec = client.get(f"/api/patient/records/{signed['record_id']}", headers=p["headers"]).json()
    assert v1_rec["verified_data"]["prescription_status"] == "signed"
    assert client.get(f"/api/patient/prescriptions/{signed['id']}", headers=p["headers"]).json()["status"] == "revised"
    assert client.get(f"/api/patient/prescriptions/{v2s['id']}", headers=p["headers"]).json()["status"] == "signed"

    # Patient audit shows the doctor's recorded actions with human-readable actor
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    actions = {a["action"] for a in audit}
    assert {"permission_granted", "view_profile", "view_records_listing", "view_record", "download_document",
            "view_timeline", "view_labs", "consultation_created", "prescription_draft_created",
            "prescription_signed", "prescription_revised"} <= actions
    doc_entries = [a for a in audit if a["actor_role"] == "doctor"]
    assert doc_entries and all(a["actor_label"] == "Ayesha Khan" for a in doc_entries)

    # Revoke -> doctor immediately loses all access
    r = client.post(f"/api/patient/access/{perm['id']}/revoke", headers=p["headers"])
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert client.get("/api/doctor/patients", headers=d["headers"]).json()["items"] == []
    assert client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}/documents/{lab_doc_id}", headers=d["headers"]).status_code == 403
    assert client.post(f"/api/doctor/patients/{pid}/consultations", json={"chief_complaint": "x"}, headers=d["headers"]).status_code == 403
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert "permission_revoked" in {a["action"] for a in audit}
    assert sum(1 for a in audit if a["action"] == "access_denied") >= 2


def test_specific_records_scope_restricts_access(client):
    p = make_patient(client, "scope.patient@example.com", PATIENT_PAYLOAD)
    d = make_doctor(client, "dr.scope@example.com")
    pid, dcode = p["user"]["id"], d["profile"]["doctor_code"]
    rx_rec = upload_and_verify_rx(client, p["headers"])
    lab_rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    lab2 = upload_and_verify_lab(client, p["headers"], LAB_TEXT_2)

    # Validation errors before a grant exists
    assert client.post("/api/patient/access/grant", json={"doctor_code": "DR-NOPE", "scope": "full_records"},
                       headers=p["headers"]).status_code == 404
    assert client.post("/api/patient/access/grant", json={"doctor_code": dcode, "scope": "specific_records",
                                                          "record_ids": []}, headers=p["headers"]).status_code == 400
    other = make_patient(client, "scope.other@example.com")
    other_rec = upload_rx(client, other["headers"])
    assert client.post("/api/patient/access/grant", json={"doctor_code": dcode, "scope": "specific_records",
                                                          "record_ids": [other_rec["id"]]}, headers=p["headers"]).status_code == 400
    assert client.post("/api/patient/access/grant", json={"doctor_code": dcode, "scope": "full_records",
                                                          "expires_at": (utcnow() - timedelta(hours=1)).isoformat()},
                       headers=p["headers"]).status_code == 400

    perm = grant_by_doctor_code(client, p["headers"], dcode, scope="specific_records", record_ids=[lab_rec["id"]])
    assert perm["scope"] == "specific_records" and perm["record_ids"] == [lab_rec["id"]]

    # Doctor only sees the shared lab record
    listing = client.get(f"/api/doctor/patients/{pid}/records", headers=d["headers"]).json()
    assert listing["scope"] == "specific_records"
    assert [r["id"] for r in listing["items"]] == [lab_rec["id"]]
    overview = client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).json()
    assert [r["id"] for r in overview["records"]] == [lab_rec["id"]]
    assert overview["prescriptions"] == [] and len(overview["labs"]) == 1
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}", headers=d["headers"]).status_code == 200
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}/documents/{lab_rec['documents'][0]['id']}",
                      headers=d["headers"]).status_code == 200
    # unshared records are denied (and logged)
    assert client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}/documents/{rx_rec['documents'][0]['id']}",
                      headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab2['id']}", headers=d["headers"]).status_code == 403
    tl = client.get(f"/api/doctor/patients/{pid}/timeline", headers=d["headers"]).json()["items"]
    assert all(e["type"] in ("lab_report", "record") for e in tl)
    assert all(e.get("record_id") == lab_rec["id"] for e in tl)
    assert len(client.get(f"/api/doctor/patients/{pid}/prescriptions", headers=d["headers"]).json()["items"]) == 0
    # features requiring the complete record are blocked on a partial share
    r = client.post(f"/api/doctor/patients/{pid}/ai-summary", headers=d["headers"])
    assert r.status_code == 403 and "full" in r.json()["detail"].lower()
    assert client.get(f"/api/doctor/patients/{pid}/summary/pdf", headers=d["headers"]).status_code == 403
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert sum(1 for a in audit if a["action"] == "access_denied" and "scope" in (a["detail"] or "")) >= 2

    # Doctor AI summary works when full access is granted
    r = client.patch(f"/api/patient/access/{perm['id']}", json={"scope": "full_records"}, headers=p["headers"])
    assert r.status_code == 200 and r.json()["record_ids"] == []
    listing = client.get(f"/api/doctor/patients/{pid}/records", headers=d["headers"]).json()
    assert listing["total"] == 3
    assert client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}", headers=d["headers"]).status_code == 200
    r = client.post(f"/api/doctor/patients/{pid}/ai-summary", headers=d["headers"])
    assert r.status_code == 200, r.text
    brief = r.json()
    assert brief["mode"] == "deterministic" and "CLINICIAN REVIEW BRIEF" in brief["content"]
    assert "Sara Ahmed" in brief["patient_label"] and brief["sources"]
    assert "not a diagnosis" in brief["content"].lower()
    pdf = client.get(f"/api/doctor/patients/{pid}/summary/pdf", headers=d["headers"])
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    # narrowing scope again works and rejects foreign records
    r = client.patch(f"/api/patient/access/{perm['id']}", json={"scope": "specific_records", "record_ids": [rx_rec["id"]]},
                     headers=p["headers"])
    assert r.status_code == 200 and r.json()["record_ids"] == [rx_rec["id"]]
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}", headers=d["headers"]).status_code == 403
    assert client.patch(f"/api/patient/access/{perm['id']}", json={"scope": "specific_records", "record_ids": [other_rec["id"]]},
                        headers=p["headers"]).status_code == 400
    # cannot grant to an unverified doctor
    d_unv = make_doctor(client, "dr.unverified.share@example.com", verify=False)
    r = client.post("/api/patient/access/grant", json={"doctor_code": d_unv["profile"]["doctor_code"], "scope": "full_records"},
                    headers=p["headers"])
    assert r.status_code == 400 and "not verified" in r.json()["detail"].lower()


def test_expired_permission_is_denied_and_shown_as_expired(client):
    p = make_patient(client, "expiry@example.com")
    d = make_doctor(client, "dr.expiry@example.com")
    perm = grant_by_doctor_code(client, p["headers"], d["profile"]["doctor_code"], scope="full_records", expires_at=_future(1))
    db = SessionLocal()
    row = db.get(AccessPermission, perm["id"])
    row.expires_at = utcnow() - timedelta(minutes=5)
    db.commit()
    db.close()
    assert client.get(f"/api/doctor/patients/{p['user']['id']}", headers=d["headers"]).status_code == 403
    grants = client.get("/api/patient/access", headers=p["headers"]).json()
    assert grants["active_count"] == 0 and grants["items"][0]["status"] == "expired"
    # revoked/expired permission cannot be patched back to life
    assert client.patch(f"/api/patient/access/{perm['id']}", json={"scope": "full_records"}, headers=p["headers"]).status_code == 409


def test_invitation_flow_accept_decline_and_consent_required(client):
    p = make_patient(client, "invited.patient@example.com", PATIENT_PAYLOAD)
    d = make_doctor(client, "dr.inviter@example.com")
    other_d = make_doctor(client, "dr.inviter2@example.com")
    pid = p["user"]["id"]
    lab_rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    rx_rec = upload_and_verify_rx(client, p["headers"])

    # Only verified doctors can invite; doctor email is rejected; duplicates are rejected
    d_unv = make_doctor(client, "dr.unverified.inv@example.com", verify=False)
    assert client.post("/api/doctor/invitations", json={"email": "invited.patient@example.com"},
                       headers=d_unv["headers"]).status_code == 403
    assert client.post("/api/doctor/invitations", json={"email": "dr.inviter2@example.com"}, headers=d["headers"]).status_code == 400
    r = client.post("/api/doctor/invitations", json={"email": "invited.patient@example.com", "patient_name": "Sara",
                                                     "note": "Please connect so I can review your records."}, headers=d["headers"])
    assert r.status_code == 200, r.text
    inv = r.json()
    assert inv["status"] == "pending" and inv["invite_code"]
    assert client.post("/api/doctor/invitations", json={"email": "invited.patient@example.com"},
                       headers=d["headers"]).status_code == 409

    # Invitation alone shares nothing
    assert client.get("/api/doctor/patients", headers=d["headers"]).json()["items"] == []
    assert client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).status_code == 403
    p_inv = client.get("/api/patient/invitations", headers=p["headers"]).json()["items"]
    assert len(p_inv) == 1
    assert p_inv[0]["id"] == inv["id"] and p_inv[0]["doctor"]["full_name"] == "Ayesha Khan"
    assert p_inv[0]["status"] == "pending" and p_inv[0]["expired"] is False

    # Another patient cannot respond to someone else's invitation
    stranger = make_patient(client, "stranger.inv@example.com")
    assert client.post(f"/api/patient/invitations/{inv['id']}/respond", json={"accept": True},
                       headers=stranger["headers"]).status_code == 404

    # Accepting with specific_records requires selecting records; then creates consent explicitly
    assert client.post(f"/api/patient/invitations/{inv['id']}/respond",
                       json={"accept": True, "grant_access": True, "scope": "specific_records", "record_ids": []},
                       headers=p["headers"]).status_code == 400
    r = client.post(f"/api/patient/invitations/{inv['id']}/respond",
                    json={"accept": True, "grant_access": True, "scope": "specific_records",
                          "record_ids": [lab_rec["id"]], "expires_at": _future(5)}, headers=p["headers"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "accepted" and out["permission"]["scope"] == "specific_records"
    inv_after = client.get("/api/doctor/invitations", headers=d["headers"]).json()["items"][0]
    assert inv_after["status"] == "accepted" and inv_after["responded_at"]
    # cannot respond twice
    assert client.post(f"/api/patient/invitations/{inv['id']}/respond", json={"accept": True},
                       headers=p["headers"]).status_code == 409
    # Doctor got a notification and sees only the shared record
    notes = client.get("/api/doctor/notifications", headers=d["headers"]).json()["items"]
    assert any("accepted" in n["title"].lower() for n in notes)
    patients = client.get("/api/doctor/patients", headers=d["headers"]).json()["items"]
    assert len(patients) == 1 and patients[0]["scope"] == "specific_records"
    assert [r["id"] for r in client.get(f"/api/doctor/patients/{pid}/records", headers=d["headers"]).json()["items"]] == [lab_rec["id"]]
    assert client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}", headers=d["headers"]).status_code == 403
    grants = client.get("/api/patient/access", headers=p["headers"]).json()
    assert grants["items"][0]["granted_via"] == "invitation"

    # Second doctor: patient accepts without granting access -> no permission, no patient visibility
    inv2 = client.post("/api/doctor/invitations", json={"email": "invited.patient@example.com"},
                       headers=other_d["headers"]).json()
    r = client.post(f"/api/patient/invitations/{inv2['id']}/respond",
                    json={"accept": True, "grant_access": False}, headers=p["headers"])
    assert r.status_code == 200 and r.json()["permission"] is None
    assert client.get("/api/doctor/patients", headers=other_d["headers"]).json()["items"] == []

    # Third flow: decline notifies the doctor
    d3 = make_doctor(client, "dr.inviter3@example.com")
    inv3 = client.post("/api/doctor/invitations", json={"email": "invited.patient@example.com"}, headers=d3["headers"]).json()
    r = client.post(f"/api/patient/invitations/{inv3['id']}/respond", json={"accept": False}, headers=p["headers"])
    assert r.status_code == 200 and r.json()["status"] == "declined"
    assert client.get("/api/doctor/patients", headers=d3["headers"]).json()["items"] == []
    notes3 = client.get("/api/doctor/notifications", headers=d3["headers"]).json()["items"]
    assert any("declined" in n["title"].lower() for n in notes3)

    # Invitation to an email that registers later works
    d4 = make_doctor(client, "dr.inviter4@example.com")
    inv4 = client.post("/api/doctor/invitations", json={"email": "future.patient@example.com"}, headers=d4["headers"]).json()
    future = make_patient(client, "future.patient@example.com")
    f_inv = client.get("/api/patient/invitations", headers=future["headers"]).json()["items"]
    assert [i["id"] for i in f_inv] == [inv4["id"]]
    r = client.post(f"/api/patient/invitations/{inv4['id']}/respond",
                    json={"accept": True, "grant_access": True, "scope": "full_records"}, headers=future["headers"])
    assert r.status_code == 200 and r.json()["permission"]["scope"] == "full_records"
    assert len(client.get("/api/doctor/patients", headers=d4["headers"]).json()["items"]) == 1


def test_qr_sharing_short_lived_single_use_and_revocable(client):
    p = make_patient(client, "qr.patient@example.com")
    d = make_doctor(client, "dr.qr1@example.com")
    d2 = make_doctor(client, "dr.qr2@example.com")
    d_unv = make_doctor(client, "dr.qr.unverified@example.com", verify=False)
    pid, d2code = p["user"]["id"], d2["profile"]["doctor_code"]
    lab_rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    rx_rec = upload_and_verify_rx(client, p["headers"])
    other = make_patient(client, "qr.other@example.com")
    other_rec = upload_rx(client, other["headers"])

    # Validation
    assert client.post("/api/patient/access/qr", json={"scope": "specific_records", "record_ids": []},
                       headers=p["headers"]).status_code == 400
    assert client.post("/api/patient/access/qr", json={"scope": "specific_records", "record_ids": [other_rec["id"]]},
                       headers=p["headers"]).status_code == 400

    r = client.post("/api/patient/access/qr", json={
        "scope": "specific_records", "record_ids": [lab_rec["id"]], "expires_in_minutes": 10,
        "permission_minutes": 30, "max_uses": 1,
    }, headers=p["headers"])
    assert r.status_code == 200, r.text
    qr = r.json()
    assert qr["qr_data_uri"].startswith("data:image/png;base64,")
    assert qr["redeem_url"].endswith(f"/access/qr?token={qr['token']}")
    assert "no medical data" in qr["note"]
    # The QR image / URL holds only an opaque token; DB stores only its hash
    db = SessionLocal()
    row = db.get(QRAccessToken, qr["id"])
    assert row.token_hash != qr["token"] and qr["token"] not in row.token_hash
    assert row.record_ids == [lab_rec["id"]]
    db.close()

    # Unverified doctors and bad tokens cannot redeem
    assert client.post("/api/access/qr/redeem", json={"token": qr["token"]}, headers=d_unv["headers"]).status_code == 403
    assert client.post("/api/access/qr/redeem", json={"token": "not-a-real-token"}, headers=d["headers"]).status_code == 404
    assert client.post("/api/access/qr/redeem", json={"token": ""}, headers=d["headers"]).status_code == 400
    patients = make_patient(client, "qr.bystander@example.com")
    assert client.post("/api/access/qr/redeem", json={"token": qr["token"]}, headers=patients["headers"]).status_code == 403

    # Verified doctor redeems: scoped, expiring consent is created
    r = client.post("/api/access/qr/redeem", json={"token": qr["token"]}, headers=d["headers"])
    assert r.status_code == 200, r.text
    perm = r.json()
    assert perm["granted_via"] == "qr" and perm["scope"] == "specific_records"
    assert perm["record_ids"] == [lab_rec["id"]] and perm["patient_label"] == "Qr.Patient"
    assert perm["expires_at"]
    exp = datetime.fromisoformat(perm["expires_at"].replace("Z", "+00:00"))
    assert exp > datetime.now(timezone.utc)
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}", headers=d["headers"]).status_code == 200
    assert client.get(f"/api/doctor/patients/{pid}/records/{rx_rec['id']}", headers=d["headers"]).status_code == 403
    # Single-use token cannot be redeemed again
    r = client.post("/api/access/qr/redeem", json={"token": qr["token"]}, headers=d2["headers"])
    assert r.status_code == 410 and "maximum number of times" in r.json()["detail"]
    qr_list = client.get("/api/patient/access/qr", headers=p["headers"]).json()["items"]
    assert qr_list[0]["status"] == "used" and qr_list[0]["used_count"] == 1
    assert "qr_redeemed" in {a["action"] for a in client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]}
    assert any("QR" in n["title"] for n in client.get("/api/patient/notifications", headers=p["headers"]).json()["items"])

    # Revoked token cannot be redeemed
    r = client.post("/api/patient/access/qr", json={"scope": "specific_records", "record_ids": [lab_rec["id"]], "max_uses": 2},
                    headers=p["headers"])
    qr2 = r.json()
    assert client.post(f"/api/patient/access/qr/{qr2['id']}/revoke", headers=p["headers"]).status_code == 200
    r = client.post("/api/access/qr/redeem", json={"token": qr2["token"]}, headers=d2["headers"])
    assert r.status_code == 410 and "revoked" in r.json()["detail"]
    # Another patient cannot revoke my QR
    assert client.post(f"/api/patient/access/qr/{qr2['id']}/revoke", headers=other["headers"]).status_code == 404

    # Expired token cannot be redeemed
    r = client.post("/api/patient/access/qr", json={"scope": "specific_records", "record_ids": [lab_rec["id"]]},
                    headers=p["headers"])
    qr3 = r.json()
    db = SessionLocal()
    row = db.get(QRAccessToken, qr3["id"])
    row.expires_at = utcnow() - timedelta(minutes=1)
    db.commit()
    db.close()
    r = client.post("/api/access/qr/redeem", json={"token": qr3["token"]}, headers=d2["headers"])
    assert r.status_code == 410 and "expired" in r.json()["detail"]
    statuses = {q["id"]: q["status"] for q in client.get("/api/patient/access/qr", headers=p["headers"]).json()["items"]}
    assert statuses[qr2["id"]] == "revoked" and statuses[qr3["id"]] == "expired"

    # QR whose shared record was deleted cannot be redeemed
    r = client.post("/api/patient/access/qr", json={"scope": "specific_records", "record_ids": [rx_rec["id"]]},
                    headers=p["headers"])
    qr4 = r.json()
    assert client.delete(f"/api/patient/records/{rx_rec['id']}", headers=p["headers"]).status_code == 200
    r = client.post("/api/access/qr/redeem", json={"token": qr4["token"]}, headers=d2["headers"])
    assert r.status_code == 410

    # Full-records QR merges scope for an existing QR-granted doctor
    r = client.post("/api/patient/access/qr", json={"scope": "full_records", "max_uses": 2}, headers=p["headers"])
    qr5 = r.json()
    r = client.post("/api/access/qr/redeem", json={"token": qr5["token"]}, headers=d["headers"])
    assert r.status_code == 200 and r.json()["scope"] == "full_records"
    assert client.get(f"/api/doctor/patients/{pid}/records/{lab_rec['id']}", headers=d["headers"]).status_code == 200
    r = client.post("/api/access/qr/redeem", json={"token": qr5["token"]}, headers=d2["headers"])
    assert r.status_code == 200 and r.json()["scope"] == "full_records"
    assert r.json()["patient_label"] == "Qr.Patient"


def test_family_profile_sharing_is_separate_and_explicit(client):
    p = make_patient(client, "family.owner@example.com", PATIENT_PAYLOAD)
    d = make_doctor(client, "dr.family@example.com")
    pid, dcode = p["user"]["id"], d["profile"]["doctor_code"]
    r = client.post("/api/patient/family", json={"full_name": "Ahmed Senior", "relation": "Father", "gender": "Male",
                                                 "age_years": 64, "blood_group": "O+"}, headers=p["headers"])
    assert r.status_code == 200, r.text
    fam = r.json()
    assert fam["member_code"].startswith("FM-")

    # One primary record, one family record
    prim = client.post("/api/patient/records/manual", json={"category": "other", "title": "Primary checkup note",
                                                             "notes": "Primary patient only"}, headers=p["headers"]).json()
    fam_rec = client.post("/api/patient/records/manual", json={"category": "other", "title": "Father ECG note",
                                                               "notes": "Family member record",
                                                               "family_profile_id": fam["id"]}, headers=p["headers"]).json()
    assert fam_rec["family_profile_id"] == fam["id"]
    fam_rx = upload_and_verify_rx(client, p["headers"], extra={"family_profile_id": fam["id"]})
    assert fam_rx["family_profile_id"] == fam["id"]
    # family listing shows only family records
    prim_list = client.get("/api/patient/records", headers=p["headers"]).json()["items"]
    assert {r["id"] for r in prim_list} == {prim["id"]}
    fam_list = client.get(f"/api/patient/records?family_profile_id={fam['id']}", headers=p["headers"]).json()["items"]
    assert {r["id"] for r in fam_list} == {fam_rec["id"], fam_rx["id"]}

    # Granting full access to the primary profile does NOT expose the family profile
    perm = grant_by_doctor_code(client, p["headers"], dcode, scope="full_records")
    patients = client.get("/api/doctor/patients", headers=d["headers"]).json()["items"]
    assert len(patients) == 1 and patients[0]["family_profile_id"] is None
    prim_overview = client.get(f"/api/doctor/patients/{pid}", headers=d["headers"]).json()
    assert {r["id"] for r in prim_overview["records"]} == {prim["id"]}
    assert client.get(f"/api/doctor/patients/{pid}/records/{fam_rec['id']}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}?family_profile_id={fam['id']}", headers=d["headers"]).status_code == 403

    # Separate explicit grant for the family profile
    r = client.post("/api/patient/access/grant", json={"doctor_code": dcode, "scope": "specific_records",
                                                         "record_ids": [fam_rec["id"]], "family_profile_id": fam["id"]},
                    headers=p["headers"])
    assert r.status_code == 200, r.text
    fam_perm = r.json()
    assert fam_perm["family_profile_id"] == fam["id"] and fam_perm["family_member"]["full_name"] == "Ahmed Senior"
    # family + primary records must be granted separately (mixed grant rejected)
    assert client.post("/api/patient/access/grant", json={"doctor_code": dcode, "scope": "specific_records",
                                                            "record_ids": [prim["id"]], "family_profile_id": fam["id"]},
                       headers=p["headers"]).status_code == 400
    patients = client.get("/api/doctor/patients", headers=d["headers"]).json()["items"]
    assert len(patients) == 2
    fam_item = next(x for x in patients if x["family_profile_id"] == fam["id"])
    assert fam_item["patient_label"] == "Ahmed Senior" and fam_item["relation"] == "Father"
    ov = client.get(f"/api/doctor/patients/{pid}?family_profile_id={fam['id']}", headers=d["headers"]).json()
    assert ov["profile"]["full_name"] == "Ahmed Senior" and ov["profile"]["profile_type"] == "family"
    assert [r["id"] for r in ov["records"]] == [fam_rec["id"]]
    assert ov["prescriptions"] == []
    assert client.get(f"/api/doctor/patients/{pid}/records/{fam_rec['id']}", headers=d["headers"]).status_code == 200
    assert client.get(f"/api/doctor/patients/{pid}/records/{fam_rx['id']}", headers=d["headers"]).status_code == 403
    # primary permission still does not expose family rx
    assert client.get(f"/api/doctor/patients/{pid}/records/{prim['id']}", headers=d["headers"]).status_code == 200

    # Revoking the family permission keeps primary access intact
    assert client.post(f"/api/patient/access/{fam_perm['id']}/revoke", headers=p["headers"]).status_code == 200
    assert client.get(f"/api/doctor/patients/{pid}/records/{fam_rec['id']}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{pid}/records/{prim['id']}", headers=d["headers"]).status_code == 200
    patients = client.get("/api/doctor/patients", headers=d["headers"]).json()["items"]
    assert [x["family_profile_id"] for x in patients] == [None]

    # Patient cannot attach a record to another account's family id
    other = make_patient(client, "family.other@example.com")
    assert client.post("/api/patient/records/manual", json={"category": "other", "title": "x", "family_profile_id": fam["id"]},
                       headers=other["headers"]).status_code == 404
    # Primary patient timeline does not leak family entries
    tl_primary = client.get("/api/patient/timeline", headers=p["headers"]).json()["items"]
    assert all("Father" not in (e["title"] or "") for e in tl_primary)
    tl_family = client.get(f"/api/patient/timeline?family_profile_id={fam['id']}", headers=p["headers"]).json()["items"]
    assert any("Father" in (e["title"] or "") for e in tl_family)


def test_appointments_doctor_uploaded_documents_and_cross_doctor_isolation(client):
    p = make_patient(client, "appt.patient@example.com", PATIENT_PAYLOAD)
    d1 = make_doctor(client, "dr.one@example.com")
    d2 = make_doctor(client, "dr.two@example.com")
    pid, d1code, d2code = p["user"]["id"], d1["profile"]["doctor_code"], d2["profile"]["doctor_code"]
    pcode = p["user"]["profile"]["patient_code"]
    grant_by_doctor_code(client, p["headers"], d1code, scope="full_records")
    grant_by_doctor_code(client, p["headers"], d2code, scope="full_records")

    # Appointment validation
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert client.post("/api/doctor/appointments", json={"patient_code": pcode, "scheduled_at": past},
                       headers=d1["headers"]).status_code == 400
    assert client.post("/api/doctor/appointments", json={"patient_code": "PT-NOPE", "scheduled_at": _future()},
                       headers=d1["headers"]).status_code == 404
    assert client.post("/api/doctor/appointments", json={"scheduled_at": _future()},
                       headers=d1["headers"]).status_code == 400
    at = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    r = client.post("/api/doctor/appointments", json={"patient_code": pcode, "scheduled_at": at.isoformat(),
                                                      "reason": "Review headache"}, headers=d1["headers"])
    assert r.status_code == 200, r.text
    appt = r.json()
    assert appt["status"] == "confirmed" and appt["patient_label"] == "Sara Ahmed"
    assert any("Appointment" in n["title"] for n in client.get("/api/patient/notifications", headers=p["headers"]).json()["items"])
    dash = client.get("/api/patient/dashboard", headers=p["headers"]).json()
    assert len(dash["appointments"]) == 1 and dash["appointments"][0]["status"] == "confirmed"
    listed = client.get("/api/doctor/appointments", headers=d1["headers"]).json()["items"]
    assert len(listed) == 1 and listed[0]["id"] == appt["id"]
    assert client.get("/api/doctor/appointments", headers=d2["headers"]).json()["items"] == []
    assert client.patch(f"/api/doctor/appointments/{appt['id']}", json={"status": "completed"},
                        headers=d2["headers"]).status_code == 404
    assert client.patch(f"/api/doctor/appointments/{appt['id']}", json={"status": "completed"},
                        headers=d1["headers"]).json()["status"] == "completed"
    # completed appointments no longer count as upcoming on the patient dashboard
    assert client.get("/api/patient/dashboard", headers=p["headers"]).json()["appointments"] == []

    # Doctor uploads a document into the patient's records: stays "needs_review" for patient confirmation
    r = client.post(f"/api/doctor/patients/{pid}/documents", headers=d1["headers"],
                    files={"file": ("referral.pdf", make_pdf(["Referral Letter", "To: Neurology", "Suspected migraine"]), "application/pdf")},
                    data={"category": "other", "title": "Neurology referral", "document_date": "2026-12-17"})
    assert r.status_code == 200, r.text
    drec = r.json()
    assert drec["source"] == "doctor" and drec["processing_status"] == "needs_review"
    assert drec["category"] == "other" and "Neurology" in drec["extracted_text"]
    assert drec["verified_data"] is None and drec["ai_analysis"]["requires_review"] is True
    assert client.get(f"/api/patient/records/{drec['id']}", headers=p["headers"]).status_code == 200
    assert any("uploaded" in n["title"].lower() for n in client.get("/api/patient/notifications", headers=p["headers"]).json()["items"])
    # unverified doctors cannot upload documents
    d_unv = make_doctor(client, "dr.unverified.up@example.com", verify=False)
    assert client.post(f"/api/doctor/patients/{pid}/documents", headers=d_unv["headers"],
                       files={"file": ("x.pdf", make_pdf(["x"]), "application/pdf")}).status_code == 403

    # Cross-doctor isolation on consultations and prescriptions
    consult = client.post(f"/api/doctor/patients/{pid}/consultations", json={"chief_complaint": "Headache"},
                          headers=d1["headers"]).json()
    draft = client.post(f"/api/doctor/patients/{pid}/prescriptions", headers=d1["headers"], json={
        "items": [{"medicine_name": "Paracetamol", "strength": "500mg"}]}).json()
    assert client.get(f"/api/doctor/consultations/{consult['id']}", headers=d2["headers"]).status_code == 404
    assert client.patch(f"/api/doctor/consultations/{consult['id']}", json={"assessment": "hijack"},
                        headers=d2["headers"]).status_code == 404
    assert client.post(f"/api/doctor/consultations/{consult['id']}/notes", json={"content": "x"},
                       headers=d2["headers"]).status_code == 404
    assert client.get(f"/api/doctor/prescriptions/{draft['id']}", headers=d2["headers"]).status_code == 404
    assert client.patch(f"/api/doctor/prescriptions/{draft['id']}", json={"items": [{"medicine_name": "X"}]},
                        headers=d2["headers"]).status_code == 404
    assert client.post(f"/api/doctor/prescriptions/{draft['id']}/sign", json={"signature_name": "Dr. Two"},
                       headers=d2["headers"]).status_code == 404
    assert client.get("/api/doctor/consultations", headers=d2["headers"]).json()["items"] == []
    assert client.get("/api/doctor/prescriptions", headers=d2["headers"]).json()["items"] == []
    # d2 cannot see the doctor-uploaded doc under a scope it doesn't have? d2 has full, so can see; verify d1 isolation only on authorship
    assert client.get("/api/doctor/consultations", headers=d1["headers"]).json()["items"][0]["id"] == consult["id"]
    # Prescription for a patient without consent is rejected
    stranger = make_patient(client, "appt.stranger@example.com")
    assert client.post(f"/api/doctor/patients/{stranger['user']['id']}/prescriptions",
                       json={"items": [{"medicine_name": "X"}]}, headers=d1["headers"]).status_code == 403
    assert client.post(f"/api/doctor/patients/{stranger['user']['id']}/consultations",
                       json={"chief_complaint": "x"}, headers=d1["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{stranger['user']['id']}/summary/pdf", headers=d1["headers"]).status_code == 403
