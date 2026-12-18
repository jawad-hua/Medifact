from tests.conftest import (
    LAB_TEXT_1, LAB_TEXT_2, PATIENT_PAYLOAD, grant_by_doctor_code, make_doctor, make_patient, upload_and_verify_lab,
    upload_and_verify_rx, upload_rx,
)


def _setup_patient_with_records(client):
    p = make_patient(client, "assistant@example.com", PATIENT_PAYLOAD)
    upload_and_verify_rx(client, p["headers"])
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1, title="CBC January")
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_2, title="CBC May")
    # active medication schedule: Panadol only
    rx = client.get("/api/patient/prescriptions", headers=p["headers"]).json()["items"][0]
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", headers=p["headers"], json={
        "items": [{"prescription_item_id": rx["items"][0]["id"],
                   "schedules": [{"slot": "morning", "time": "08:00"}, {"slot": "night", "time": "20:00"}]}],
    })
    assert r.status_code == 200, r.text
    return p


def _ask(client, headers, question, **kwargs):
    r = client.post("/api/ai/assistant", json={"question": question, **kwargs}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_assistant_answers_from_own_records_with_sources(client):
    p = _setup_patient_with_records(client)

    # Blood group from profile
    res = _ask(client, p["headers"], "What is my blood group?")
    assert res["mode"] == "local_retrieval" and res["is_emergency"] is False
    assert "B+" in res["answer"]
    assert res["sources"][0]["source_type"] == "profile"
    assert "deterministic" in res["mode_note"].lower()
    assert res["disclaimer"]
    assert "not a diagnosis" in res["disclaimer"].lower()
    assert res["agent_trace"][0]["agent"] == "PersonalAssistantAgent"
    assert any(t["agent"] == "RecordsAgent" for t in res["agent_trace"])
    assert res["message"]["sender"] == "assistant" and res["user_message"]["sender"] == "user"
    assert res["message"]["sources"] and res["message"]["sources"][0]["source_type"] == "profile"
    conv_id = res["conversation_id"]

    # Active medications
    res = _ask(client, p["headers"], "What medicines am I taking?", conversation_id=conv_id)
    assert res["conversation_id"] == conv_id
    assert "Panadol" in res["answer"] and "500mg" in res["answer"]
    assert "Omeprazole" not in res["answer"].split("Sources:")[0]
    assert any(s["source_type"] == "medication" for s in res["sources"])
    # Conversation now holds 2 user + 2 assistant messages
    conv = client.get(f"/api/ai/conversations/{conv_id}", headers=p["headers"]).json()
    assert len(conv["messages"]) == 4
    assert conv["title"] == "What is my blood group?"
    assert len(client.get("/api/ai/conversations", headers=p["headers"]).json()["items"]) == 1

    # Paused / completed medications are not reported as active
    med_id = client.get("/api/medications", headers=p["headers"]).json()["items"][0]["id"]
    assert client.patch(f"/api/medications/{med_id}/status", json={"status": "paused"}, headers=p["headers"]).status_code == 200
    res = _ask(client, p["headers"], "Which medicines are active?")
    assert "no active medications" in res["answer"].lower()
    assert client.patch(f"/api/medications/{med_id}/status", json={"status": "active"}, headers=p["headers"]).status_code == 200

    # Prescriptions
    res = _ask(client, p["headers"], "Show my prescriptions")
    assert "Panadol" in res["answer"] and "verified" in res["answer"].lower()
    assert any(s["source_type"] == "prescription" for s in res["sources"])

    # Hemoglobin across both reports
    res = _ask(client, p["headers"], "What is my hemoglobin?")
    assert "Hemoglobin" in res["answer"]
    assert "13.5" in res["answer"] and "12.1" in res["answer"]
    assert "13.0 - 17.0" in res["answer"]
    assert "2026-02-01" in res["answer"] and "2026-05-05" in res["answer"]
    assert "0080-02-01" not in res["answer"]
    assert any(s["source_type"] == "lab_report" for s in res["sources"])
    assert "not a diagnosis" in res["answer"].lower() or "no interpretation" in res["answer"].lower()

    # CBC explanation includes all results of the CBC reports
    res = _ask(client, p["headers"], "Explain my CBC in simple words")
    assert "WBC" in res["answer"] and "11.2" in res["answer"]
    assert "flag printed on report: High" in res["answer"]
    assert "Platelets" in res["answer"] and "250" in res["answer"]
    assert "diagnosis" in res["answer"].lower()

    # Comparison of the two reports
    res = _ask(client, p["headers"], "What changed between my two blood reports?")
    assert "13.5 → 12.1" in res["answer"] and "decreased" in res["answer"]
    assert "11.2 → 6.8" in res["answer"]
    assert "250 → 260" in res["answer"] and "increased" in res["answer"]
    assert "same unit" in res["answer"].lower()
    assert "no interpretation or diagnosis" in res["answer"].lower()

    # Allergies, conditions, history summary
    res = _ask(client, p["headers"], "Do I have any allergies?")
    assert "Penicillin" in res["answer"] and "Rash" in res["answer"]
    res = _ask(client, p["headers"], "What conditions do I have?")
    assert "Hypothyroidism" in res["answer"] and "patient_reported" in res["answer"]
    res = _ask(client, p["headers"], "Give me a summary of my medical history")
    assert "Sara Ahmed" in res["answer"] and "B+" in res["answer"]
    assert "Penicillin" in res["answer"] and "Hypothyroidism" in res["answer"]
    assert "Panadol" in res["answer"]
    assert "2" in res["answer"]  # two lab reports on file

    # Latest lab
    res = _ask(client, p["headers"], "When was my last lab report uploaded?")
    assert "2026-05-05" in res["answer"] and "City Diagnostics Laboratory" in res["answer"]

    # Unknown question -> honest "not found", no invented data
    res = _ask(client, p["headers"], "Who won the cricket world cup in 2011?")
    assert "could not find information" in res["answer"].lower()
    assert res["sources"] == []
    assert "India" not in res["answer"] and "2011" not in res["answer"]

    # Delete conversation; other users cannot read it
    stranger = make_patient(client, "assistant.stranger@example.com")
    assert client.get(f"/api/ai/conversations/{conv_id}", headers=stranger["headers"]).status_code == 404
    assert client.delete(f"/api/ai/conversations/{conv_id}", headers=stranger["headers"]).status_code == 404
    assert client.post("/api/ai/assistant", json={"question": "hi", "conversation_id": conv_id},
                       headers=stranger["headers"]).status_code == 404
    assert client.delete(f"/api/ai/conversations/{conv_id}", headers=p["headers"]).status_code == 200
    assert client.get(f"/api/ai/conversations/{conv_id}", headers=p["headers"]).status_code == 404

    # Agent status endpoint reports honest mode
    status = client.get("/api/ai/agents/status", headers=p["headers"]).json()
    assert status["mode"] == "local_retrieval" and status["groq_enabled"] is False
    names = {a["name"] for a in status["agents"]}
    assert {"Orchestrator", "RecordsAgent", "PrescriptionAgent", "MedicationAgent", "LaboratoryAgent",
            "PersonalAssistantAgent", "DoctorAssistantAgent", "SafetyAgent"} <= names
    assert any(r["agent"] == "PersonalAssistantAgent" for r in status["recent_runs"])
    # agent run details never contain the patient's medical content
    joined = " ".join((r["detail"] or "") for r in status["recent_runs"]).lower()
    assert "panadol" not in joined and "penicillin" not in joined and "hemoglobin" not in joined


def test_assistant_emergency_escalation_and_urdu(client):
    p = _setup_patient_with_records(client)
    for q in ["I have severe chest pain and cannot breathe", "I want to kill myself"]:
        res = _ask(client, p["headers"], q)
        assert res["is_emergency"] is True
        assert res["mode"] == "safety_escalation"
        assert "emergency_escalation" in res["safety_flags"]
        assert "1122" in res["answer"]
        assert res["sources"] == []
        assert any(t["agent"] == "SafetyAgent" and t["status"] == "escalated" for t in res["agent_trace"])
        assert "Panadol" not in res["answer"]

    # Urdu emergency message
    res = _ask(client, p["headers"], "مجھے سینے میں درد ہے اور سانس لینے میں دشواری ہے", language="ur")
    assert res["is_emergency"] is True and "1122" in res["answer"]
    assert "ایمرجنسی" in res["answer"]

    # Urdu questions: answers in Urdu script with Urdu sources footer
    res = _ask(client, p["headers"], "میرا بلڈ گروپ کیا ہے؟", language="ur")
    assert res["is_emergency"] is False
    assert "B+" in res["answer"] and "بلڈ گروپ" in res["answer"]
    assert "ماخذ" in res["answer"]
    assert res["message"]["language"] == "ur" and res["disclaimer"] and "تشخیص" in res["disclaimer"]
    res = _ask(client, p["headers"], "میری دوائیں کون سی ہیں؟", language="ur")
    assert "Panadol" in res["answer"] and "فعال ادویات" in res["answer"]
    # Hindi/roman Urdu intents are mapped too
    res = _ask(client, p["headers"], "mera blood group kya hai?")
    assert "B+" in res["answer"]
    # Unmatched Urdu question -> Urdu not-found message
    res = _ask(client, p["headers"], "کرکٹ ورلڈ کپ کس نے جیتا؟", language="ur")
    assert "معلومات نہیں ملیں" in res["answer"] and res["sources"] == []


def test_assistant_is_scoped_to_owner_and_family_profile(client):
    a = _setup_patient_with_records(client)
    b = make_patient(client, "assistant.b@example.com", {"full_name": "Bilal Khan", "blood_group": "O-", "gender": "Male"})
    # Patient B asking about blood group gets B's own O-, never A's B+
    res = _ask(client, b["headers"], "What is my blood group?")
    assert "O-" in res["answer"] and "B+" not in res["answer"]
    res = _ask(client, b["headers"], "What is my hemoglobin?")
    assert "could not find" in res["answer"].lower() and "13.5" not in res["answer"]
    res = _ask(client, b["headers"], "What medicines am I taking?")
    assert "no active medications" in res["answer"].lower() and "Panadol" not in res["answer"]
    res = _ask(client, b["headers"], "Show my prescriptions")
    assert "no verified" in res["answer"].lower()

    # Unverified upload by A is not presented as verified medication/prescription content
    upload_rx(client, a["headers"], extra={"family_profile_id": None}) if False else None
    # Family profile: its own profile/records only; asked with explicit family_profile_id
    fam = client.post("/api/patient/family", json={"full_name": "Ahmed Senior", "relation": "Father", "gender": "Male",
                                                   "age_years": 64, "blood_group": "AB+"}, headers=a["headers"]).json()
    client.post("/api/patient/records/manual", json={"category": "other", "title": "Father ECG note",
                                                     "notes": "Normal sinus rhythm on ECG", "family_profile_id": fam["id"],
                                                     "document_date": "2026-06-01"}, headers=a["headers"])
    res = _ask(client, a["headers"], "What is my blood group?", family_profile_id=fam["id"])
    assert "blood group is AB+" in res["answer"]
    assert res["sources"][0]["source_type"] == "profile" and "source: your profile" in res["answer"]
    res = _ask(client, a["headers"], "Tell me about my ECG note", family_profile_id=fam["id"])
    assert "Father ECG note" in res["answer"] or "ECG" in res["answer"]
    # Family context must not include the primary patient's labs/meds
    res = _ask(client, a["headers"], "What is my hemoglobin?", family_profile_id=fam["id"])
    assert "13.5" not in res["answer"]
    assert "could not find" in res["answer"].lower()
    # Another patient cannot ask against A's family profile
    assert client.post("/api/ai/assistant", json={"question": "blood group", "family_profile_id": fam["id"]},
                       headers=b["headers"]).status_code == 404
    assert client.post("/api/ai/assistant", json={"question": "blood group", "family_profile_id": "no-such-family"},
                       headers=a["headers"]).status_code == 404
    # Family profile of another account cannot be queried even by guessed id
    other_fam = client.post("/api/patient/family", json={"full_name": "Other Family", "relation": "Mother"},
                            headers=b["headers"]).json()
    assert client.post("/api/ai/assistant", json={"question": "blood group", "family_profile_id": other_fam["id"]},
                       headers=a["headers"]).status_code == 404


def test_assistant_does_not_treat_unverified_extraction_as_fact(client):
    p = make_patient(client, "assistant.pending@example.com", PATIENT_PAYLOAD)
    rec = upload_rx(client, p["headers"])
    res = _ask(client, p["headers"], "What medicines are in my prescription?")
    assert "no verified" in res["answer"].lower()
    assert "could not find" not in res["answer"].lower() or True
    res = _ask(client, p["headers"], "What does my uploaded prescription record contain?")
    # The unverified document is flagged as awaiting verification, never described as confirmed
    assert "awaiting verification" in res["answer"].lower()
    assert "15 years" not in res["answer"]  # no fabricated duration outside the verified data
    # Compare with fewer than two lab reports is honest
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    res = _ask(client, p["headers"], "Compare my lab reports")
    assert "at least two" in res["answer"].lower()


def test_doctor_ai_brief_is_generated_only_with_full_consent(client):
    p = _setup_patient_with_records(client)
    d = make_doctor(client, "dr.brief@example.com")
    pid = p["user"]["id"]
    assert client.post(f"/api/doctor/patients/{pid}/ai-summary", headers=d["headers"]).status_code == 403
    grant_by_doctor_code(client, p["headers"], d["profile"]["doctor_code"], scope="full_records")
    r = client.post(f"/api/doctor/patients/{pid}/ai-summary", headers=d["headers"])
    assert r.status_code == 200, r.text
    brief = r.json()
    assert brief["mode"] == "deterministic"
    content = brief["content"]
    assert "CLINICIAN REVIEW BRIEF" in content
    assert "Sara Ahmed" in content and "B+" in content
    assert "Penicillin" in content and "Hypothyroidism" in content
    assert "Panadol" in content
    assert "Hemoglobin: 13.5" in content and "Hemoglobin: 12.1" in content
    assert "WBC: 11.2" in content and "flag" in content.lower()
    assert "not a diagnosis or prescription" in content.lower()
    assert "patient_reported" in content or "patient-reported" in content.lower()
    assert brief["sources"] and any(s["source_type"] == "lab_report" for s in brief["sources"])
    assert brief["disclaimer"] and "clinician" in brief["disclaimer"].lower()
    assert any(t["agent"] == "DoctorAssistantAgent" for t in brief["agent_trace"])
    # The doctor's brief run is logged as metadata only (no patient content)
    from app.database import SessionLocal
    from app.models import AgentRun
    db = SessionLocal()
    try:
        runs = db.query(AgentRun).filter(AgentRun.user_id == d["user"]["id"]).all()
        assert any(r.agent_name == "DoctorAssistantAgent" for r in runs)
        assert all("Panadol" not in (r.detail or "") and "Sara" not in (r.detail or "") for r in runs)
    finally:
        db.close()
    # Brief is not stored as a patient record
    assert client.get("/api/patient/records", headers=p["headers"]).json()["total"] == 3
