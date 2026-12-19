"""Tests for the 25 enhancement capabilities: OCR, parsing, medications, retrieval, safety, privacy."""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

import fitz
import pytest
from PIL import Image

from app.config import settings
from app.database import SessionLocal
from app.models import (
    AgentRun,
    LLMLog,
    LabExplanation,
    Medication,
    MedicationAdherence,
    MedicationSchedule,
    RetrievalChunk,
    User,
)
from app.services import ai_providers, ocr
from app.services.agents import (
    SAFETY_BLOCK,
    SAFETY_EMERGENCY,
    SAFETY_PASS,
    SAFETY_WARN,
    detect_emergency,
    detect_emergency_language,
    safety_verify_output,
)
from app.services.crypto import decrypt_text, encrypt_text
from app.services.extractors import (
    compute_range_status,
    parse_duration_fraction,
    parse_lab_text,
    parse_pakistani_frequency,
    parse_prescription_text,
)
from app.services.medications import mark_missed_doses
from tests.conftest import (
    LAB_TEXT_1,
    RX_TEXT,
    RX_VERIFIED,
    auth,
    make_patient,
    make_png,
    upload_and_verify_lab,
    upload_and_verify_rx,
    upload_rx,
)


def _pdf_bytes(lines: list[str]) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((40, y), line, fontsize=10)
        y += 15
    data = doc.tobytes()
    doc.close()
    return data


# ---------------------------------------------------------------- 1. duplicates
def test_duplicate_document_detection_and_force_override(client):
    p = make_patient(client, "dup@example.com")
    pdf = _pdf_bytes(RX_TEXT)
    r1 = client.post("/api/patient/records/upload", headers=p["headers"],
                     files={"file": ("rx.pdf", pdf, "application/pdf")}, data={"category": "prescription"})
    assert r1.status_code == 200, r1.text
    first = r1.json()

    # same bytes, same owner -> blocked with clear duplicate message
    r2 = client.post("/api/patient/records/upload", headers=p["headers"],
                     files={"file": ("rx-copy.pdf", pdf, "application/pdf")}, data={"category": "prescription"})
    assert r2.status_code == 409
    assert "duplicate" in r2.json()["detail"].lower()
    assert first["record_code"] in r2.json()["detail"]

    # pre-check endpoint reports the existing record
    chk = client.post("/api/patient/records/check-duplicate", headers=p["headers"],
                      files={"file": ("rx.pdf", pdf, "application/pdf")})
    assert chk.status_code == 200
    assert chk.json()["is_duplicate"] is True
    assert chk.json()["existing"]["record_id"] == first["id"]

    # explicit force keeps another copy while preserving original
    r3 = client.post("/api/patient/records/upload", headers=p["headers"],
                     files={"file": ("rx-copy.pdf", pdf, "application/pdf")},
                     data={"category": "prescription", "force": "true"})
    assert r3.status_code == 200, r3.text
    assert r3.json()["id"] != first["id"]

    # different patient with identical file is allowed (per-owner isolation)
    other = make_patient(client, "dup2@example.com")
    r4 = client.post("/api/patient/records/upload", headers=other["headers"],
                     files={"file": ("rx.pdf", pdf, "application/pdf")}, data={"category": "prescription"})
    assert r4.status_code == 200


# ---------------------------------------------------------------- 2/3/4. OCR
def test_ocr_preprocessing_dual_verification_and_vision_fallback(tmp_path, monkeypatch):
    img = Image.new("RGB", (300, 100), "white")
    processed, steps = ocr.preprocess_image_for_ocr(img)
    assert processed is not None
    assert "grayscale" in steps
    assert "adaptive_threshold" in steps or "threshold_fallback" in steps or "adaptive_threshold_pillow" in steps

    # Production-safe Pillow fallback works without OpenCV (keeps serverless bundle small).
    fallback_img, fallback_steps = ocr._preprocess_with_pillow(img)
    assert fallback_img is not None
    assert "grayscale" in fallback_steps
    assert "denoise_pillow" in fallback_steps
    assert "adaptive_threshold_pillow" in fallback_steps
    assert ocr.preprocessing_available() is True
    assert ocr.preprocessing_engine() in ("opencv", "pillow_fallback")

    # dual OCR selects the higher confidence result and reports agreement
    calls = {"n": 0}

    def fake_ocr(image):
        calls["n"] += 1
        if calls["n"] == 1:
            return "Tab Panadol 500mg", 0.40
        return "Tab Panadol 500mg 1+0+1", 0.92

    monkeypatch.setattr(ocr, "_ocr_with_confidence", fake_ocr)
    dual = ocr._dual_ocr(img)
    assert dual["selected"] == "processed"
    assert dual["confidence"] == 0.92
    assert dual["agreement"] in ("high", "moderate", "low")
    assert dual["verified_by_dual_ocr"] is True

    # low-confidence OCR triggers configured vision fallback
    image_path = tmp_path / "note.png"
    img.save(image_path, format="PNG")
    monkeypatch.setattr(ocr, "ocr_engine_available", lambda: True)
    monkeypatch.setattr(ocr, "_ocr_with_confidence", lambda image: ("blurry text", 0.21))
    monkeypatch.setattr(ocr.ai_providers, "ai_available", lambda: True)
    monkeypatch.setattr(ocr, "_vision_text", lambda images, **kw: {
        "text": "Tab Panadol 500mg 1+0+1 after meals", "provider": "groq", "model": "qwen-vision",
        "error": None, "meta": {"provider": "groq"},
    })
    res = ocr.extract_text_from_file(image_path, "image/png")
    assert res["method"] == "groq_vision_fallback"
    assert "Panadol" in res["text"]
    assert res["ocr_meta"]["vision_fallback"]["used"] is True
    assert res["ocr_meta"]["dual_ocr"]["confidence"] == 0.21

    # high confidence OCR does not call vision
    monkeypatch.setattr(ocr, "_ocr_with_confidence", lambda image: ("Tab Panadol 500mg 1+0+1 after meals for five days", 0.93))
    called = {"vision": False}
    monkeypatch.setattr(ocr, "_vision_text", lambda images, **kw: called.update(vision=True) or {"text": "x"})
    res2 = ocr.extract_text_from_file(image_path, "image/png")
    assert res2["method"] == "tesseract_dual_ocr"
    assert called["vision"] is False


# ---------------------------------------------------------------- 5/6. parsing
def test_pakistani_notation_parser_and_field_confidence():
    assert parse_pakistani_frequency("1+0+1")["slots"] == ["morning", "night"]
    assert parse_pakistani_frequency("1+0+1")["per_day"] == 2
    assert parse_pakistani_frequency("BD")["per_day"] == 2
    assert parse_pakistani_frequency("TDS")["per_day"] == 3
    assert parse_pakistani_frequency("SOS")["per_day"] is None
    assert parse_pakistani_frequency("HS")["slots"] == ["night"]
    assert parse_duration_fraction("5/7")[0] == "5 days"
    assert parse_duration_fraction("1/52")[0] == "1 week"
    assert parse_duration_fraction("2/12")[0] == "2 months"

    parsed = parse_prescription_text("\n".join([
        "Dr. Sana Iqbal", "Date: 2026-01-05", "Rx",
        "1. Tab. Panadol 500mg BD x 5/7 khane ke baad",
        "2. Cap. Omeprazole 20mg HS x 1/52 nashtay se pehle",
        "3. Tab. Zyrtec 10mg SOS x 3 days zaroorat par",
    ]))
    meds = {m["medicine_name"]: m for m in parsed["medicines"]}
    assert meds["Panadol"]["frequency"] == "BD"
    assert meds["Panadol"]["frequency_parsed"]["per_day"] == 2
    assert meds["Panadol"]["duration"] == "5 days"
    assert "after meals" in meds["Panadol"]["special_instructions"]
    assert meds["Omeprazole"]["frequency"].upper() == "HS"
    assert meds["Omeprazole"]["duration"] == "1 week"
    assert "before breakfast" in meds["Omeprazole"]["special_instructions"]
    assert meds["Zyrtec"]["duration"] == "3 days"
    assert "as needed" in meds["Zyrtec"]["special_instructions"]
    for med in parsed["medicines"]:
        assert med["field_confidence"]["medicine_name"] > 0.5
        assert isinstance(med["source_text"], str) and med["source_text"]
    assert parsed["field_confidence_scores"]["doctor_name"] > 0.5
    assert "Dr. Sana Iqbal" in parsed["field_sources"]["doctor_name"]


def test_field_level_confidence_and_source_text_persisted_on_verify(client):
    p = make_patient(client, "fieldconf@example.com")
    rec = upload_rx(client, p["headers"])
    fields = rec["ai_analysis"]["fields"]
    panadol = next(m for m in fields["medicines"] if "Panadol" in m["medicine_name"])
    assert panadol["field_confidence"]["frequency"] >= 0.9
    assert "Panadol" in panadol["source_text"]
    assert fields["field_confidence_scores"]["prescription_date"] > 0.5

    # Verify using a payload without field_confidence: original proposal metadata is preserved.
    r = client.post(f"/api/patient/records/{rec['id']}/verify",
                    json={"category": "prescription", "document_date": "2026-03-10", "verified_data": RX_VERIFIED},
                    headers=p["headers"])
    assert r.status_code == 200, r.text
    rx = r.json()["prescription"]
    for item in rx["items"]:
        assert item["field_confidence"] and item["field_confidence"]["medicine_name"] > 0.5
        assert item["source_text"] and len(item["source_text"]) > 3


# ---------------------------------------------------------------- 7. missed doses
def test_automatic_missed_dose_detection_after_three_hours(client):
    p = make_patient(client, "missed@example.com")
    past_time = (datetime.now(timezone.utc) - timedelta(hours=4)).strftime("%H:%M")
    r = client.post("/api/medications/manual", json={
        "medicine_name": "TestMed", "dose": "1 tablet",
        "schedules": [{"slot": "morning", "time": past_time}],
        "start_date": (datetime.now(timezone.utc).date() - timedelta(days=2)).isoformat(),
    }, headers=p["headers"])
    assert r.status_code == 200, r.text
    med = r.json()
    sched_id = med["schedules"][0]["id"]
    # Simulate that this schedule existed before the scheduled dose time.
    db = SessionLocal()
    try:
        schedule = db.get(MedicationSchedule, sched_id)
        schedule.created_at = datetime.now(timezone.utc) - timedelta(days=2)
        db.commit()
    finally:
        db.close()

    today = client.get("/api/medications/today", headers=p["headers"]).json()
    item = next(i for i in today["items"] if i["schedule_id"] == sched_id)
    assert item["status"] == "missed"
    assert today["counts"]["missed"] >= 1
    # persisted adherence row with automatic note
    db = SessionLocal()
    try:
        row = db.query(MedicationAdherence).filter(
            MedicationAdherence.schedule_id == sched_id, MedicationAdherence.dose_date == today["date"]
        ).first()
        assert row and row.status == "missed"
        assert "Auto-marked missed" in (row.note or "")
    finally:
        db.close()

    # A taken dose is never overwritten by the sweep.
    client.post("/api/medications/adherence", json={
        "schedule_id": sched_id, "dose_date": today["date"], "status": "taken",
    }, headers=p["headers"])
    sweep = client.post("/api/medications/missed-sweep", headers=p["headers"]).json()
    assert sweep["ok"] is True
    today2 = client.get("/api/medications/today", headers=p["headers"]).json()
    assert next(i for i in today2["items"] if i["schedule_id"] == sched_id)["status"] == "taken"


def test_missed_dose_grace_window_three_hours():
    db = SessionLocal()
    try:
        # Unit-level: 2h past is not missed yet, 3h+ past is missed.
        user = User(email="grace.unit@example.com", name="Grace", role="patient", is_active=True)
        db.add(user)
        db.flush()
        med = Medication(owner_user_id=user.id, medicine_name="GraceMed", status="active", source="manual")
        db.add(med)
        db.flush()
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        sched = MedicationSchedule(
            medication_id=med.id, slot="custom",
            time_hm=(now - timedelta(hours=2)).strftime("%H:%M"), active=True,
        )
        db.add(sched)
        db.flush()
        sched.created_at = now - timedelta(days=1)
        db.commit()
        assert mark_missed_doses(db, user.id, now=now) == 0
        # Move clock forward 1h10m -> now 3h10m after scheduled time
        assert mark_missed_doses(db, user.id, now=now + timedelta(hours=1, minutes=10)) >= 1
        db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------- 8. calendar ics
def test_calendar_ics_export(client):
    p = make_patient(client, "calendar@example.com")
    client.post("/api/medications/manual", json={
        "medicine_name": "Panadol", "strength": "500mg", "dose": "1 tablet", "frequency": "1+0+1",
        "schedules": [{"slot": "morning", "time": "08:00", "label": "Breakfast"}],
        "start_date": datetime.now(timezone.utc).date().isoformat(),
    }, headers=p["headers"])
    r = client.get("/api/medications/calendar.ics", headers=p["headers"])
    assert r.status_code == 200, r.text
    assert "text/calendar" in r.headers["content-type"]
    assert "attachment" in r.headers["content-disposition"]
    body = r.text
    assert "BEGIN:VCALENDAR" in body and "END:VCALENDAR" in body
    assert "BEGIN:VEVENT" in body and "RRULE:FREQ=DAILY" in body
    assert "Medication: Panadol 500mg" in body
    assert "Asia/Karachi" in body
    assert "not medical advice" in body.lower()
    # Another account's calendar does not include this medication
    other = make_patient(client, "calendar.other@example.com")
    other_ics = client.get("/api/medications/calendar.ics", headers=other["headers"]).text
    assert "Panadol" not in other_ics


# ---------------------------------------------------------------- 9. lab range
def test_printed_lab_range_validation_only_from_printed_range(client):
    assert compute_range_status("13.5", "13.0 - 17.0") == "Normal"
    assert compute_range_status("11.2", "4.0 - 11.0") == "High"
    assert compute_range_status("22", "30 - 100") == "Low"
    assert compute_range_status("5", "< 10") == "Normal"
    assert compute_range_status("12", "< 10") == "High"
    assert compute_range_status("Positive", "0 - 1") == "Unknown"
    assert compute_range_status("5", None) == "Unknown"
    parsed = parse_lab_text("\n".join(LAB_TEXT_1))
    by_name = {r["test_name"]: r for r in parsed["results"]}
    assert by_name["Hemoglobin"]["range_status"] == "Normal"
    assert by_name["WBC"]["range_status"] == "High"
    assert by_name["Platelets"]["range_status"] == "Normal"

    p = make_patient(client, "labrange@example.com")
    rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    results = {r["test_name"]: r for r in rec["lab_report"]["results"]}
    assert results["Hemoglobin"]["range_status"] == "Normal"
    assert results["WBC"]["range_status"] == "High"
    # printed flag is preserved separately
    assert results["WBC"]["abnormal_flag"] == "High"


# ---------------------------------------------------------------- 10. explanation cache
def test_lab_explanation_cache_english_and_urdu(client):
    p = make_patient(client, "labexplain@example.com")
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)

    r1 = client.get("/api/patient/labs/explain?test_name=Hemoglobin&language=en", headers=p["headers"])
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["cached"] is False and d1["language"] == "en"
    assert "Hemoglobin" in d1["explanation"] or "hemoglobin" in d1["explanation"].lower()
    assert "not a diagnosis" in d1["disclaimer"].lower()
    assert d1["source"] == "deterministic"

    r2 = client.get("/api/patient/labs/explain?test_name=Hemoglobin&language=en", headers=p["headers"])
    assert r2.json()["cached"] is True
    assert r2.json()["explanation"] == d1["explanation"]

    ru1 = client.get("/api/patient/labs/explain?test_name=Hemoglobin&language=ur", headers=p["headers"])
    assert ru1.status_code == 200
    ud = ru1.json()
    assert ud["cached"] is False and ud["language"] == "ur"
    assert "ہیموگلوبن" in ud["explanation"]
    assert "تشخیص" in ud["disclaimer"]
    ru2 = client.get("/api/patient/labs/explain?test_name=Hemoglobin&language=ur", headers=p["headers"]).json()
    assert ru2["cached"] is True

    db = SessionLocal()
    try:
        rows = db.query(LabExplanation).all()
        assert len(rows) == 2  # one per language, no repeated AI calls
        assert {r.language for r in rows} == {"en", "ur"}
    finally:
        db.close()

    other = make_patient(client, "labexplain2@example.com")
    assert client.get("/api/patient/labs/explain?test_name=Hemoglobin", headers=other["headers"]).status_code == 404


# ---------------------------------------------------------------- 11/16. retrieval + encrypted chunks
def test_intent_bm25_retrieval_and_encrypted_chunks(client):
    p = make_patient(client, "search@example.com")
    upload_and_verify_rx(client, p["headers"])
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)

    res = client.get("/api/patient/search?q=hemoglobin", headers=p["headers"])
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["intent"] in ("lab_results", "general", "record_search")
    assert data["sql_hits"] >= 1 or data["bm25_hits"] >= 1
    assert len(data["results"]) >= 1
    assert any("hemoglobin" in (r["label"] or "").lower() or "hemoglobin" in (r["snippet"] or "").lower()
               for r in data["results"])
    assert data["chunk_count"] >= 1

    intent_res = client.get("/api/patient/search?q=what%20are%20my%20active%20medications", headers=p["headers"]).json()
    assert intent_res["intent"] == "active_medications"

    # Chunks are encrypted at rest and decrypt correctly
    db = SessionLocal()
    try:
        chunks = db.query(RetrievalChunk).filter(RetrievalChunk.owner_user_id == p["user"]["id"]).all()
        assert chunks, "encrypted retrieval chunks should exist"
        for c in chunks:
            assert c.encrypted_content.startswith("enc:v1:")
            assert "hemoglobin" not in c.encrypted_content.lower()
            assert "panadol" not in c.encrypted_content.lower()
        joined = "\n".join(decrypt_text(c.encrypted_content) for c in chunks).lower()
        assert "hemoglobin" in joined or "panadol" in joined
    finally:
        db.close()

    # encryption helper roundtrip
    token = encrypt_text("sensitive patient text")
    assert token != "sensitive patient text" and token.startswith("enc:v1:")
    assert decrypt_text(token) == "sensitive patient text"

    # owner isolation: another patient cannot search this data
    other = make_patient(client, "search.other@example.com")
    other_res = client.get("/api/patient/search?q=hemoglobin", headers=other["headers"]).json()
    assert all("Anemia" not in (r.get("snippet") or "") for r in other_res["results"])
    assert not any("Panadol" in (r.get("snippet") or "") for r in other_res["results"])


# ---------------------------------------------------------------- 12. conversation memory
def test_conversation_memory_uses_previous_six_turns(client):
    p = make_patient(client, "memory@example.com", {"full_name": "Memory Patient", "blood_group": "A+", "gender": "Female"})
    conv_id = None
    for i in range(8):
        r = client.post("/api/ai/assistant", json={
            "question": "What is my blood group?", "conversation_id": conv_id,
        }, headers=p["headers"])
        assert r.status_code == 200, r.text
        body = r.json()
        conv_id = body["conversation_id"]
        expected_prior = min(i, 6) * 2  # prior messages, capped at 6 turns (12 messages)
        assert body["memory_used"] == expected_prior, f"turn {i}: {body['memory_used']} != {expected_prior}"
    conv = client.get(f"/api/ai/conversations/{conv_id}", headers=p["headers"]).json()
    assert len(conv["messages"]) == 16
    # Follow-up pronoun uses conversation memory in deterministic mode
    r = client.post("/api/ai/assistant", json={
        "question": "What about it?", "conversation_id": conv_id,
    }, headers=p["headers"])
    assert r.status_code == 200
    assert "A+" in r.json()["answer"]


# ---------------------------------------------------------------- 13. multi-layer safety
def test_multi_layer_safety_outcomes(monkeypatch):
    # deterministic block
    blocked = safety_verify_output("You should increase the dose of your medication to 2 tablets.", run_llm_layer=False)
    assert blocked["outcome"] == SAFETY_BLOCK
    assert "deterministic" in blocked["layers"]
    # pass
    passed = safety_verify_output("Your recorded blood group is B+ from your profile.", run_llm_layer=False)
    assert passed["outcome"] == SAFETY_PASS
    # emergency
    emergency = safety_verify_output("I have severe chest pain and cannot breathe", run_llm_layer=False)
    assert emergency["outcome"] == SAFETY_EMERGENCY

    # LLM verifier can escalate pass -> warn / block
    monkeypatch.setattr(ai_providers, "ai_available", lambda: True)
    monkeypatch.setattr(ai_providers, "mock_enabled", lambda: False)

    class FakeResult:
        ok = True
        text = json.dumps({"verdict": "warn", "reasons": ["uncertain wording"]})

    monkeypatch.setattr(ai_providers, "generate", lambda *a, **kw: FakeResult())
    warned = safety_verify_output("Your value may be normal.", run_llm_layer=True)
    assert warned["outcome"] == SAFETY_WARN
    assert "llm" in warned["layers"]

    class FakeBlock(FakeResult):
        text = json.dumps({"verdict": "block", "reasons": ["diagnosis claim"]})

    monkeypatch.setattr(ai_providers, "generate", lambda *a, **kw: FakeBlock())
    blocked2 = safety_verify_output("Your value may be normal.", run_llm_layer=True)
    assert blocked2["outcome"] == SAFETY_BLOCK
    assert "llm_safety_verifier_blocked" in blocked2["flags"]
    # Deterministic block always takes precedence without needing the LLM layer
    det_block = safety_verify_output("This confirms you have diabetes.", run_llm_layer=True)
    assert det_block["outcome"] == SAFETY_BLOCK
    assert det_block["layers"] == ["deterministic"]


# ---------------------------------------------------------------- 14. Roman Urdu emergency
@pytest.mark.parametrize("text", [
    "Mujhe seene mein dard ho raha hai", "saans nahi aa rahi", "dil ka dora par raha hai",
    "wo behosh ho gaya hai", "khoon beh raha hai", "mujhe khudkushi ka khayal aata hai",
    "kisi ne zeher kha liya hai", "haath sun ho gaya falaaj ka shak hai",
])
def test_roman_urdu_emergency_detection(text):
    assert detect_emergency(text) is True


def test_roman_urdu_emergency_response_has_1122(client):
    p = make_patient(client, "roman@example.com", {"full_name": "Roman Patient", "gender": "Male"})
    r = client.post("/api/ai/assistant", json={"question": "Mujhe seene mein dard hai aur saans nahi aa rahi"},
                    headers=p["headers"])
    assert r.status_code == 200
    res = r.json()
    assert res["is_emergency"] is True
    assert res["safety_outcome"] == SAFETY_EMERGENCY
    assert res["mode"] == "safety_escalation"
    assert "1122" in res["answer"]
    assert "Rescue 1122" in res["answer"]
    assert detect_emergency_language("Mujhe seene mein dard hai") == "roman_urdu"
    assert detect_emergency("mera blood group kya hai?") is False


# ---------------------------------------------------------------- 15/21/22/23. providers
def test_privacy_aware_llm_logging_mock_and_failover(monkeypatch):
    # crypto logging helper has no text; provider generate logs metadata only
    monkeypatch.setattr(settings, "groq_api_key", "test-groq-key")
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini-key")
    monkeypatch.setattr(settings, "mock_ai_enabled", False)

    provider_calls = []

    def fake_groq(*args, **kwargs):
        provider_calls.append("groq")
        return ai_providers.AIResult(task="fast", provider="groq", model="groq-x", status="error",
                                     error_type="quota_exhausted", latency_ms=5)

    def fake_gemini(*args, **kwargs):
        provider_calls.append("gemini")
        return ai_providers.AIResult(task="fast", provider="gemini", model="gemini-y", status="ok",
                                     text="Safe grounded answer [R1].", latency_ms=8,
                                     input_tokens=12, output_tokens=7, total_tokens=19)

    monkeypatch.setattr(ai_providers, "_groq_call", fake_groq)
    monkeypatch.setattr(ai_providers, "_gemini_call", fake_gemini)

    db = SessionLocal()
    try:
        res = ai_providers.generate(
            "fast", "system", "patient secret question about Panadol and Sara Ahmed",
            prompt_name="assistant_answer", db=db, user_id="user-123",
        )
        assert res.ok and res.provider == "gemini"
        assert provider_calls == ["groq", "gemini"]
        assert res.meta()["used_fallback"] is True
        logs = db.query(LLMLog).all()
        assert len(logs) == 2
        assert logs[0].provider == "groq" and logs[0].status == "error" and logs[0].error_type == "quota_exhausted"
        assert logs[1].provider == "gemini" and logs[1].status == "ok"
        assert logs[1].prompt_name == "assistant_answer"
        assert logs[1].input_tokens == 12 and logs[1].output_tokens == 7 and logs[1].total_tokens == 19
        assert logs[1].latency_ms is not None
        # no sensitive patient text is stored anywhere in llm_logs
        column_names = [c.name for c in LLMLog.__table__.columns]
        assert not any("text" in c or "prompt_body" in c or "content" in c for c in column_names)
        log_blob = " ".join(str(getattr(log, c)) for log in logs for c in column_names).lower()
        assert "panadol" not in log_blob and "sara" not in log_blob and "secret question" not in log_blob
        db.flush()
    finally:
        db.close()

    # MockLLM mode is clearly labelled
    monkeypatch.setattr(settings, "mock_ai_enabled", True)
    monkeypatch.setattr(settings, "ai_mode", "mock")
    status = ai_providers.ai_status()
    assert status["ai_mode"] == "mockllm" and status["mock_llm_enabled"] is True
    mock_res = ai_providers.generate("fast", "system", "hello", prompt_name="mock_test")
    assert mock_res.ok and mock_res.provider == "mockllm"
    assert "MockLLM" in mock_res.text and "no real AI model" in mock_res.text

    # Multi-model task configuration supports separate models
    monkeypatch.setattr(settings, "groq_reasoning_model", "reason-model")
    monkeypatch.setattr(settings, "groq_fast_model", "fast-model")
    monkeypatch.setattr(settings, "groq_vision_model", "vision-model")
    monkeypatch.setattr(settings, "gemini_reasoning_model", "g-reason")
    monkeypatch.setattr(settings, "gemini_fast_model", "g-fast")
    monkeypatch.setattr(settings, "gemini_vision_model", "g-vision")
    assert ai_providers.task_model("groq", "reasoning") == "reason-model"
    assert ai_providers.task_model("groq", "fast") == "fast-model"
    assert ai_providers.task_model("groq", "vision") == "vision-model"
    assert ai_providers.task_model("gemini", "reasoning") == "g-reason"
    assert ai_providers.task_model("gemini", "fast") == "g-fast"
    assert ai_providers.task_model("gemini", "vision") == "g-vision"
    cfg = ai_providers.task_configuration()
    assert set(cfg) == {"reasoning", "fast", "vision"}


def test_mock_mode_assistant_is_labelled_and_safe(client, monkeypatch):
    p = make_patient(client, "mock@example.com", {"full_name": "Mock Patient", "blood_group": "O+", "gender": "Male"})
    monkeypatch.setattr(settings, "mock_ai_enabled", True)
    monkeypatch.setattr(settings, "ai_mode", "mock")
    cfg = client.get("/api/auth/config").json()
    assert cfg["ai_mode"] == "mockllm" and cfg["mock_llm_enabled"] is True
    r = client.post("/api/ai/assistant", json={"question": "What is my blood group?"}, headers=p["headers"])
    assert r.status_code == 200
    res = r.json()
    assert res["mode"] == "mockllm"
    assert "MockLLM" in res["answer"] and "O+" in res["answer"]
    assert "mockllm" in res["mode_note"].lower()


# ---------------------------------------------------------------- 17. file integrity
def test_file_magic_validation_and_10mb_limit(client, monkeypatch):
    p = make_patient(client, "integrity@example.com")
    # fake PDF bytes with .pdf extension
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("fake.pdf", b"this is not a pdf at all", "application/pdf")})
    assert r.status_code == 400
    assert "integrity" in r.json()["detail"].lower() or "valid" in r.json()["detail"].lower()
    # PNG magic with .pdf extension mismatch
    png = make_png()
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("wrong.pdf", png, "application/pdf")})
    assert r.status_code == 400
    # valid JPG/PNG/PDF remain accepted
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("ok.png", png, "image/png")}, data={"category": "other"})
    assert r.status_code in (200, 409)
    # enforce size limit (configure 1MB for test; default production setting is 10MB)
    assert settings.max_upload_mb == 10
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    oversized = b"%PDF-1.4\n" + b"x" * (1024 * 1024 + 100)
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("big.pdf", oversized, "application/pdf")})
    assert r.status_code == 413
    assert "1 MB" in r.json()["detail"]


# ---------------------------------------------------------------- 18. brute force + idle timeout
def test_brute_force_lockout_and_idle_session_timeout(client):
    p = make_patient(client, "lock@example.com")
    # five consecutive failed login attempts (wrong role) lock the account
    for _ in range(5):
        r = client.post("/api/auth/dev-login", json={"email": "lock@example.com", "role": "doctor"})
        assert r.status_code == 409
    r = client.post("/api/auth/dev-login", json={"email": "lock@example.com", "role": "patient"})
    assert r.status_code == 403
    assert "locked" in r.json()["detail"].lower()
    # unlock by moving locked_until into the past
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == "lock@example.com").first()
        u.locked_until = datetime.now(timezone.utc) - timedelta(seconds=1)
        # create a fresh token directly to test idle timeout
        db.commit()
    finally:
        db.close()
    login = client.post("/api/auth/dev-login", json={"email": "lock@example.com", "role": "patient"})
    assert login.status_code == 200
    token = login.json()["access_token"]
    h = auth(token)
    assert client.get("/api/patient/profile", headers=h).status_code == 200
    # simulate 31 minutes of inactivity
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == "lock@example.com").first()
        u.last_activity_at = datetime.now(timezone.utc) - timedelta(minutes=31)
        db.commit()
    finally:
        db.close()
    r = client.get("/api/patient/profile", headers=h)
    assert r.status_code == 401
    assert "inactivity" in r.json()["detail"].lower()


# ---------------------------------------------------------------- 19. portability zip
def test_complete_data_portability_zip_with_original_files(client):
    p = make_patient(client, "archive@example.com")
    rec = upload_and_verify_rx(client, p["headers"])
    r = client.get("/api/patient/export/archive", headers=p["headers"])
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/zip")
    assert "attachment" in r.headers["content-disposition"]
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
    assert "medifact-data-export.json" in names
    assert "files-manifest.json" in names
    exported = json.loads(zf.read("medifact-data-export.json"))
    assert exported["account"]["email"] == "archive@example.com"
    assert len(exported["records"]) == 1
    manifest = json.loads(zf.read("files-manifest.json"))
    assert len(manifest) == 1 and manifest[0]["record_code"] == rec["record_code"]
    file_entries = [n for n in names if n.startswith("files/")]
    assert len(file_entries) == 1
    original = zf.read(file_entries[0])
    assert original.startswith(b"%PDF-")
    audit = client.get("/api/patient/access/audit", headers=p["headers"]).json()["items"]
    assert any(a["action"] == "data_export_archive" for a in audit)

    # preferences endpoint
    prefs = client.get("/api/patient/preferences", headers=p["headers"]).json()
    assert prefs["preferred_language"] == "en"
    upd = client.patch("/api/patient/preferences", json={
        "preferred_language": "ur", "preferences": {"summary_language": "bilingual"},
    }, headers=p["headers"])
    assert upd.status_code == 200
    assert upd.json()["preferred_language"] == "ur"
    assert upd.json()["preferences"]["summary_language"] == "bilingual"


# ---------------------------------------------------------------- 20. agent trace
def test_agent_execution_trace_endpoint_and_durations(client):
    p = make_patient(client, "trace@example.com")
    upload_and_verify_rx(client, p["headers"])
    ans = client.post("/api/ai/assistant", json={"question": "What is my blood group?"}, headers=p["headers"]).json()
    assert all("duration_ms" in t for t in ans["agent_trace"])
    assert any(t["agent"] == "RecordsAgent" and t["duration_ms"] is not None for t in ans["agent_trace"])
    status = client.get("/api/ai/agents/status", headers=p["headers"]).json()
    assert status["mode"] == "local_retrieval"
    runs = client.get("/api/ai/agents/runs", headers=p["headers"]).json()
    assert runs["items"]
    for item in runs["items"]:
        assert item["agent_name"] and item["status"]
        assert "duration_ms" in item and item["summary"] == item["detail"]
    assert any(item["agent_name"] == "PersonalAssistantAgent" for item in runs["items"])
    assert any(item["agent_name"] == "PrescriptionAgent" for item in runs["items"])
    # metadata only - no patient medical content in summaries
    blob = " ".join((item["detail"] or "") for item in runs["items"]).lower()
    assert "panadol" not in blob and "penicillin" not in blob and "sara" not in blob


# ---------------------------------------------------------------- 24. bilingual PDF
def test_bilingual_and_urdu_summary_pdf(client):
    p = make_patient(client, "pdfbilingual@example.com")
    upload_and_verify_rx(client, p["headers"])
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)

    en = client.get("/api/patient/summary/pdf?language=en", headers=p["headers"])
    assert en.status_code == 200 and en.content.startswith(b"%PDF")
    en_doc = fitz.open(stream=en.content, filetype="pdf")
    en_pages = en_doc.page_count
    en_text = "\n".join(page.get_text() for page in en_doc)
    en_doc.close()
    assert "Pdfbilingual" in en_text or "pdfbilingual" in en_text.lower()

    ur = client.get("/api/patient/summary/pdf?language=ur", headers=p["headers"])
    assert ur.status_code == 200 and ur.content.startswith(b"%PDF")
    ur_doc = fitz.open(stream=ur.content, filetype="pdf")
    assert ur_doc.page_count >= 1
    ur_text = "\n".join(page.get_text() for page in ur_doc)
    ur_doc.close()
    # Urdu glyphs/presentation forms are present in the rendered document text
    assert any("\u0600" <= ch <= "\u06FF" or "\uFB50" <= ch <= "\uFEFF" for ch in ur_text)

    bi = client.get("/api/patient/summary/pdf?language=bilingual", headers=p["headers"])
    assert bi.status_code == 200 and bi.content.startswith(b"%PDF")
    bi_doc = fitz.open(stream=bi.content, filetype="pdf")
    assert bi_doc.page_count > en_pages
    bi_text = "\n".join(page.get_text() for page in bi_doc)
    bi_doc.close()
    assert "Safety disclaimer" in bi_text
    assert "MediFact" in bi_text

    bad = client.get("/api/patient/summary/pdf?language=fr", headers=p["headers"])
    assert bad.status_code == 400


# ---------------------------------------------------------------- 25. complete workflow
def test_complete_patient_workflow_end_to_end(client):
    # auth + onboarding
    p = make_patient(client, "workflow@example.com", {
        "full_name": "Workflow Patient", "gender": "Female", "age_years": 34, "blood_group": "B+",
        "city": "Lahore", "known_allergies": [{"allergen": "Penicillin", "reaction": "Rash", "severity": "Mild"}],
    })
    assert client.get("/api/patient/dashboard", headers=p["headers"]).status_code == 200
    # upload + verify prescription
    rec = upload_and_verify_rx(client, p["headers"])
    rx = rec["prescription"]
    # medication schedule from verified prescription
    r = client.post(f"/api/medications/from-prescription/{rx['id']}", headers=p["headers"], json={
        "items": [{"prescription_item_id": rx["items"][0]["id"],
                   "schedules": [{"slot": "morning", "time": "08:00"}, {"slot": "night", "time": "20:00"}]}],
        "confirm_verified_instructions": True,
    })
    assert r.status_code == 200, r.text
    med = r.json()["items"][0]
    sched = med["schedules"][0]
    today = datetime.now(timezone.utc).date().isoformat()
    assert client.post("/api/medications/adherence", json={
        "schedule_id": sched["id"], "dose_date": today, "status": "taken",
    }, headers=p["headers"]).status_code == 200
    # lab upload + verify + explanation + range status
    lab = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    assert any(res["range_status"] for res in lab["lab_report"]["results"])
    explain = client.get("/api/patient/labs/explain?test_name=Hemoglobin", headers=p["headers"]).json()
    assert explain["explanation"]
    # assistant + sources + safety outcome
    ans = client.post("/api/ai/assistant", json={
        "question": "What is my hemoglobin?", "language": "en",
    }, headers=p["headers"]).json()
    assert "13.5" in ans["answer"] and ans["sources"]
    assert ans["safety_outcome"] in (SAFETY_PASS, SAFETY_WARN)
    # search + insights + agent runs + calendar
    assert client.get("/api/patient/search?q=panadol", headers=p["headers"]).json()["results"]
    insights = client.get("/api/patient/insights", headers=p["headers"]).json()
    assert insights["summary"]["records_total"] == 2
    assert insights["summary"]["active_medications"] == 1
    assert client.get("/api/medications/calendar.ics", headers=p["headers"]).status_code == 200
    assert client.get("/api/ai/agents/runs", headers=p["headers"]).json()["items"]
    # PDFs bilingual + complete archive
    assert client.get("/api/patient/summary/pdf?language=bilingual", headers=p["headers"]).status_code == 200
    archive = client.get("/api/patient/export/archive", headers=p["headers"])
    assert archive.status_code == 200
    zf = zipfile.ZipFile(io.BytesIO(archive.content))
    assert "medifact-data-export.json" in zf.namelist()
    # secure account deletion cleans files and data
    r = client.request("DELETE", "/api/patient/account", json={"confirm": "DELETE"}, headers=p["headers"])
    assert r.status_code == 200
    assert client.get("/api/patient/profile", headers=p["headers"]).status_code == 401
