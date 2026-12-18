"""Unit tests for the deterministic safety/extraction layer and guards."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas import AccountDeleteRequest, MedicationConfirmItem, ScheduleIn
from app.services.access import permission_allows_record
from app.services.agents import detect_emergency, safety_check_output, safety_review_extraction
from app.services.extractors import (
    classify_document, extract_document, groq_available, normalize_test_name, parse_date_flexible, parse_lab_text,
    parse_prescription_text,
)
from app.services.medications import build_today_schedule
from app.services.ocr import ocr_status
from tests.conftest import LAB_TEXT_1, RX_TEXT


def test_safety_output_checker_flags_unsafe_directives():
    assert safety_check_output("Your hemoglobin is 13.5 g/dL, recorded on 2026-02-01.") == []
    assert "possible_dosage_advice" in safety_check_output("You should increase the dose of your medication to 2 tablets.")
    assert "possible_dosage_advice" in safety_check_output("Please stop your medicine immediately.")
    assert "possible_treatment_direction" in safety_check_output("You must take antibiotics for this.")
    assert "possible_prescription_or_diagnosis" in safety_check_output("I recommend starting metformin.")
    assert "possible_prescription_or_diagnosis" in safety_check_output("We prescribe rest and fluids.")
    assert "possible_diagnosis_claim" in safety_check_output("This confirms you have diabetes.")
    assert "possible_diagnosis_claim" in safety_check_output("You definitely have an infection.")
    # Not a false positive on neutral reporting
    flags = safety_check_output("The report shows WBC 11.2 which is flagged High on the printed report.")
    assert flags == []


@pytest.mark.parametrize("text", [
    "I have severe chest pain", "having a heart attack", "cannot breathe properly", "shortness of breath",
    "severe bleeding from my arm", "my father is unconscious", "I think I had a stroke", "suicidal thoughts",
    "I took an overdose", "possible poisoning", "anaphylaxis after peanut", "my throat swelling is getting worse",
    "سینے میں درد ہو رہا ہے", "خودکشی کا خیال آ رہا ہے",
])
def test_emergency_detection(text):
    assert detect_emergency(text) is True


@pytest.mark.parametrize("text", [
    "What is my blood group?", "Show my last lab report", "Do I have any allergies?",
    "Explain my CBC results", "What medicines am I taking?", "میرا بلڈ گروپ کیا ہے؟",
])
def test_non_emergency_questions(text):
    assert detect_emergency(text) is False


def test_extraction_is_deterministic_and_never_auto_verified():
    assert groq_available() is False
    result = extract_document("\n".join(RX_TEXT), category_hint="prescription")
    assert result["mode"] == "deterministic"
    assert result["ai_provider"] is None
    fields = result["fields"]
    assert fields["doctor_name"] == "Dr. Ayesha Khan"
    assert fields["prescription_date"] == "2026-03-10"
    meds = {m["medicine_name"]: m for m in fields["medicines"]}
    assert set(meds) == {"Panadol", "Omeprazole", "Ventolin"}
    assert meds["Panadol"]["frequency"] == "1+0+1" and meds["Panadol"]["duration"] == "5 days"
    assert meds["Omeprazole"]["form"].lower() == "capsule" and meds["Ventolin"]["form"].lower() == "syrup"
    assert "1 week" in (fields.get("follow_up") or fields.get("notes") or "")

    analysis = extract_document("\n".join(LAB_TEXT_1), category_hint="lab_report")
    assert analysis["mode"] == "deterministic"
    labs = {r["test_name"]: r for r in analysis["fields"]["results"]}
    assert set(labs) == {"Hemoglobin", "WBC", "Platelets"}
    assert labs["WBC"]["abnormal_flag"] == "High" and labs["WBC"]["uncertain"] is False
    assert analysis["fields"]["report_date"] == "2026-02-01"
    assert analysis["mode"] == "deterministic"

    # Empty / non-clinical text produces a category "other" with no invented fields
    other = extract_document("This is a gym membership form for Ali.", category_hint=None)
    assert other["detected_category"] == "other"
    assert other["fields"].get("medicines") in (None, [])
    # A certificate is classified as such rather than forced into a clinical type
    cert = extract_document("Medical fitness certificate. This certifies that Ali is fit for gym.", category_hint=None)
    assert cert["detected_category"] == "medical_certificate"

    # Safety review always requires human review
    review = safety_review_extraction(result)
    assert review["requires_review"] is True and review["verified"] is False
    assert isinstance(review["flags"], list)
    missing = safety_review_extraction({"detected_category": "prescription", "fields": {"medicines": []}})
    assert any("No medicines" in f for f in missing["flags"])
    assert any("Doctor name" in f for f in missing["flags"])
    lab_missing = safety_review_extraction({"detected_category": "lab_report", "fields": {"results": [
        {"test_name": "Glucose", "unit": None, "reference_range": None, "uncertain": True}]}})
    assert lab_missing["uncertain_field_count"] == 1
    assert any("missing a unit" in f for f in lab_missing["flags"])


def test_extractor_helpers():
    assert parse_date_flexible("10/03/2026") == "2026-03-10"
    assert parse_date_flexible("2026-03-10") == "2026-03-10"
    assert parse_date_flexible("5 May 2026") == "2026-05-05"
    assert parse_date_flexible("not a date") is None
    assert parse_date_flexible(None) is None
    assert normalize_test_name("Haemoglobin (Hb)") == "haemoglobin hb"
    assert normalize_test_name("Total Leucocyte Count (TLC)") == "total leucocyte count tlc"
    assert normalize_test_name("  Hemoglobin  ") == "hemoglobin"
    assert classify_document("\n".join(RX_TEXT)) == "prescription"
    assert classify_document("\n".join(LAB_TEXT_1)) == "lab_report"
    assert classify_document("random text", hint="lab_report") == "lab_report"

    parsed = parse_prescription_text("\n".join([
        "Dr. Sana Iqbal", "Date: 2026-01-05", "Rx",
        "1. Tab. Augmentin 625mg 1+0+1 x 7 days",
        "2. Tab. Panadol 500mg SOS x 3 days",
        "3. Inj. Ceftriaxone 1g IV once daily x 5 days",
    ]))
    names = [m["medicine_name"] for m in parsed["medicines"]]
    assert names == ["Augmentin", "Panadol", "Ceftriaxone"]
    assert parsed["medicines"][0]["frequency"] == "1+0+1"
    assert parsed["medicines"][1]["frequency"].upper() == "SOS"
    assert parsed["medicines"][2]["route"].lower() == "iv"
    # Ambiguous line keeps uncertain fields recorded rather than guessing
    ambiguous = parse_prescription_text("Rx\n1. Tab. SomeDrug 1+0+1")
    assert ambiguous["medicines"][0]["medicine_name"] == "SomeDrug"
    assert "strength" in ambiguous["medicines"][0]["uncertain_fields"]

    labs = parse_lab_text("\n".join([
        "Lab: Test Lab", "Date: 2026-04-04",
        "Glucose Fasting 95 mg/dL 70 - 110",
        "Creatinine 1.4 mg/dL 0.6 - 1.3 High",
        "Vitamin D 18 ng/mL",
    ]))
    by = {r["test_name"]: r for r in labs["results"]}
    assert by["Glucose Fasting"]["result_value"] == "95" and by["Glucose Fasting"]["uncertain"] is False
    assert by["Creatinine"]["abnormal_flag"] == "High"
    assert by["Vitamin D"]["uncertain"] is True  # no reference range -> flagged uncertain, not guessed


def test_request_schema_guards():
    with pytest.raises(ValidationError):
        AccountDeleteRequest(confirm="delete")
    with pytest.raises(ValidationError):
        ScheduleIn(slot="morning", time="25:99")
    with pytest.raises(ValidationError):
        MedicationConfirmItem(prescription_item_id="x", schedules=[])  # never allow implied schedules
    ok = ScheduleIn(slot="night", time="20:30")
    assert ok.time == "20:30"


def test_ocr_status_reports_missing_tesseract_honestly():
    status = ocr_status()
    assert status["pdf_text_supported"] is True
    assert isinstance(status["tesseract_available"], bool)
    assert "Tesseract" in status["note"]
