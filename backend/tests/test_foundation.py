from tests.conftest import auth, dev_login, make_doctor, make_patient, PATIENT_PAYLOAD


def test_health_and_public_config(client):
    assert client.get("/api/health").json()["status"] == "ok"
    cfg = client.get("/api/auth/config").json()
    assert cfg["dev_login_enabled"] is True
    assert cfg["groq_enabled"] is False
    assert cfg["ai_mode"] == "local_retrieval"


def test_patient_dev_login_and_onboarding_flow(client):
    data = dev_login(client, "new.patient@example.com", "patient", "New Patient")
    h = auth(data["access_token"])
    assert data["user"]["role"] == "patient"
    assert data["user"]["onboarding_complete"] is False
    assert data["user"]["profile"]["patient_code"].startswith("PT-")

    me = client.get("/api/auth/me", headers=h).json()
    assert me["onboarding_complete"] is False

    # cannot access onboarding-required endpoints without token (clear the session cookie set by dev-login)
    client.cookies.clear()
    assert client.get("/api/patient/dashboard").status_code == 401

    r = client.post("/api/patient/onboarding", json=PATIENT_PAYLOAD, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["profile"]["onboarding_complete"] is True
    assert body["profile"]["blood_group"] == "B+"
    assert [a["allergen"] for a in body["allergies"]] == ["Penicillin"]
    assert [c["name"] for c in body["conditions"]] == ["Hypothyroidism"]
    assert body["completion"]["percent"] >= 80

    # Optional fields can be left empty (no forced data)
    data2 = dev_login(client, "minimal@example.com", "patient")
    h2 = auth(data2["access_token"])
    r = client.post("/api/patient/onboarding", json={"full_name": "Minimal User", "gender": "Male", "age_years": 40}, headers=h2)
    assert r.status_code == 200
    assert r.json()["profile"]["blood_group"] is None
    assert r.json()["profile"]["onboarding_complete"] is True

    # Profile editable later
    r = client.patch("/api/patient/profile", json={"blood_group": "O+", "city": "Karachi"}, headers=h)
    assert r.status_code == 200
    assert r.json()["profile"]["blood_group"] == "O+"
    assert r.json()["profile"]["city"] == "Karachi"


def test_role_isolation_and_mismatch(client):
    p = make_patient(client, "role.patient@example.com")
    d = make_doctor(client, "role.doctor@example.com", verify=False)
    # same email cannot register as a different role
    r = client.post("/api/auth/dev-login", json={"email": "role.patient@example.com", "role": "doctor"})
    assert r.status_code == 409
    # patient cannot call doctor endpoints, doctor cannot call patient endpoints
    assert client.get("/api/doctor/profile", headers=p["headers"]).status_code == 403
    assert client.get("/api/patient/profile", headers=d["headers"]).status_code == 403
    assert client.get("/api/admin/doctors").status_code == 401


def test_dashboard_uses_actual_records_not_hardcoded(client):
    p = make_patient(client, "dash@example.com", PATIENT_PAYLOAD)
    dash = client.get("/api/patient/dashboard", headers=p["headers"]).json()
    assert dash["patient"]["full_name"] == "Sara Ahmed"
    assert dash["stats"]["total_records"] == 0
    assert dash["stats"]["active_prescriptions"] == 0
    assert dash["stats"]["active_medications"] == 0
    assert dash["stats"]["today_doses_total"] == 0
    assert dash["recent_labs"] == []
    assert dash["recent_visits"] == []
    assert dash["today_schedule"] == []
    assert dash["completion"]["checks"]["blood_group"] is True


def test_doctor_onboarding_pending_blocks_clinical_features(client):
    d = dev_login(client, "pending.doc@example.com", "doctor")
    h = auth(d["access_token"])
    profile_before = client.get("/api/doctor/profile", headers=h).json()["profile"]
    assert profile_before["verification_status"] == "pending"
    assert profile_before["onboarding_complete"] is False

    # Clinical features blocked before onboarding/verification
    assert client.get("/api/doctor/patients", headers=h).status_code == 403
    dash_locked = client.get("/api/doctor/dashboard", headers=h).json()
    assert dash_locked["verified"] is False
    assert dash_locked["stats"] is None

    # Incomplete onboarding rejected
    r = client.post("/api/doctor/onboarding", json={"full_name": "Incomplete Doc"}, headers=h)
    assert r.status_code == 400

    r = client.post("/api/doctor/onboarding", json={
        "full_name": "Bilal Raza", "qualification": "MBBS", "specialty": "Cardiology",
        "pmdc_number": "PMDC-TEST-2002", "clinic_name": "Heart Clinic", "contact_phone": "042-1111111",
    }, headers=h)
    assert r.status_code == 200, r.text
    prof = r.json()["profile"]
    assert prof["verification_status"] == "pending"
    assert prof["onboarding_complete"] is True

    # Still locked while pending
    assert client.get("/api/doctor/patients", headers=h).status_code == 403
    r = client.get("/api/doctor/profile", headers=h).json()
    assert any(v["action"] == "submitted" for v in r["verification_history"])

    # Duplicate PMDC number rejected
    d2 = dev_login(client, "pending.doc2@example.com", "doctor")
    r = client.post("/api/doctor/onboarding", json={
        "full_name": "Other Doc", "qualification": "MBBS", "specialty": "Dermatology",
        "pmdc_number": "PMDC-TEST-2002", "clinic_name": "Skin Clinic", "contact_phone": "042-2222222",
    }, headers=auth(d2["access_token"]))
    assert r.status_code == 409

    # Admin rejects -> remains locked and is notified
    r = client.post(f"/api/admin/doctors/{prof['id']}/review",
                    json={"status": "rejected", "notes": "PMDC number could not be confirmed"},
                    headers={"X-Admin-Key": "test-admin-key"})
    assert r.status_code == 200
    assert r.json()["verification_status"] == "rejected"
    assert client.get("/api/doctor/patients", headers=h).status_code == 403
    notes = client.get("/api/doctor/notifications", headers=h).json()
    assert any("not approved" in n["title"].lower() for n in notes["items"])

    # Resubmission puts status back to pending; admin verifies -> unlocked
    r = client.post("/api/doctor/onboarding", json={
        "full_name": "Bilal Raza", "qualification": "MBBS, FCPS", "specialty": "Cardiology",
        "pmdc_number": "PMDC-TEST-2002", "clinic_name": "Heart Clinic", "contact_phone": "042-1111111",
    }, headers=h)
    prof = r.json()["profile"]
    assert prof["verification_status"] == "pending"
    r = client.post(f"/api/admin/doctors/{prof['id']}/review", json={"status": "verified", "notes": "Checked"},
                    headers={"X-Admin-Key": "test-admin-key"})
    assert r.json()["verification_status"] == "verified"
    assert client.get("/api/doctor/patients", headers=h).status_code == 200
    dash = client.get("/api/doctor/dashboard", headers=h).json()
    assert dash["verified"] is True
    assert dash["stats"]["authorized_patients"] == 0

    # Editing credential after verification triggers re-verification and locks clinical access
    r = client.patch("/api/doctor/profile", json={"clinic_name": "New Heart Clinic"}, headers=h)
    assert r.json()["reverification_required"] is True
    assert r.json()["profile"]["verification_status"] == "pending"
    assert client.get("/api/doctor/patients", headers=h).status_code == 403


def test_doctor_status_verification_history_and_admin_list(client):
    d = make_doctor(client, "history.doc@example.com", verify=True)
    prof = client.get("/api/doctor/profile", headers=d["headers"]).json()
    assert prof["profile"]["verification_status"] == "verified"
    assert [v["action"] for v in prof["verification_history"]] == ["approved", "submitted"]
    pending = client.get("/api/admin/doctors?status=verified", headers={"X-Admin-Key": "test-admin-key"}).json()
    assert len(pending["items"]) == 1
    assert pending["items"][0]["email"] == "history.doc@example.com"
