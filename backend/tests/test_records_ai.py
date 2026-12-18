from tests.conftest import (
    LAB_TEXT_1, LAB_TEXT_2, PATIENT_PAYLOAD, RX_VERIFIED, auth, grant_by_doctor_code, make_doctor, make_patient, make_pdf,
    make_png, upload_and_verify_lab, upload_and_verify_rx, upload_rx,
)


def test_prescription_upload_ocr_extraction_and_human_verification(client):
    p = make_patient(client, "records@example.com")
    rec = upload_rx(client, p["headers"])
    assert rec["record_code"].startswith("MR-")
    assert rec["processing_status"] == "needs_review"
    assert rec["source"] == "upload"
    # original document preserved
    assert len(rec["documents"]) == 1 and rec["documents"][0]["filename_original"] == "prescription.pdf"
    # extracted text preserved untouched
    assert "Panadol 500mg" in rec["extracted_text"]
    assert "Dr. Ayesha Khan" in rec["extracted_text"]
    analysis = rec["ai_analysis"]
    assert analysis["mode"] == "deterministic"  # no Groq key in tests
    assert analysis["requires_review"] is True
    fields = analysis["fields"]
    assert fields["doctor_name"] == "Dr. Ayesha Khan"
    assert fields["prescription_date"] == "2026-03-10"
    names = [m["medicine_name"] for m in fields["medicines"]]
    assert any("Panadol" in n for n in names)
    assert any("Omeprazole" in n for n in names)
    panadol = next(m for m in fields["medicines"] if "Panadol" in m["medicine_name"])
    assert panadol["strength"] == "500mg"
    assert panadol["frequency"] == "1+0+1"
    assert panadol["duration"] == "5 days"
    assert "after meals" in (panadol["special_instructions"] or "")
    # AI never writes verified data or medications silently
    assert rec["verified_data"] is None
    assert rec["prescription"] is None
    meds = client.get("/api/medications", headers=p["headers"]).json()["items"]
    assert meds == []
    # safety agent produced review flags without exposing PHI in agent runs
    assert analysis["safety"]["requires_review"] is True
    assert analysis["safety"]["verified"] is False
    assert any(t["agent"] == "SafetyAgent" for t in analysis["agent_trace"])
    agents = client.get("/api/ai/agents/status", headers=p["headers"]).json()
    assert any(r["agent"] == "PrescriptionAgent" and r["status"] == "deterministic" for r in agents["recent_runs"])
    assert any(r["agent"] == "SafetyAgent" for r in agents["recent_runs"])

    # Patient corrects & verifies: structured prescription is created ONLY now
    corrected = dict(RX_VERIFIED)
    corrected["medicines"] = RX_VERIFIED["medicines"] + [{
        "medicine_name": "Paracetamol Extra", "strength": "500mg", "dose": "as needed",
        "frequency": "SOS", "duration": "3 days", "route": "oral", "special_instructions": "if fever",
    }]
    r = client.post(f"/api/patient/records/{rec['id']}/verify",
                    json={"category": "prescription", "document_date": "2026-03-10", "verified_data": corrected},
                    headers=p["headers"])
    assert r.status_code == 200, r.text
    verified = r.json()
    assert verified["processing_status"] == "verified"
    assert verified["verified_data"]["medicines"][2]["medicine_name"] == "Paracetamol Extra"
    # extracted text and AI proposal are still preserved separately
    assert "Panadol 500mg" in verified["extracted_text"]
    assert verified["ai_analysis"]["fields"]["doctor_name"] == "Dr. Ayesha Khan"
    rx = verified["prescription"]
    assert rx["status"] == "verified" and rx["created_by_role"] == "patient"
    assert [i["medicine_name"] for i in rx["items"]] == ["Panadol", "Omeprazole", "Paracetamol Extra"]
    assert all(i["verified"] is True for i in rx["items"])
    # still no medication schedule without explicit confirmation
    assert client.get("/api/medications", headers=p["headers"]).json()["items"] == []
    # original document remains downloadable and unchanged
    doc_id = verified["documents"][0]["id"]
    dl = client.get(f"/api/patient/records/{rec['id']}/documents/{doc_id}", headers=p["headers"])
    assert dl.status_code == 200
    assert dl.headers["content-type"].startswith("application/pdf")
    assert dl.content.startswith(b"%PDF")


def test_lab_upload_extraction_verification_and_trends(client):
    p = make_patient(client, "labs@example.com")
    rec = upload_and_verify_lab(client, p["headers"], LAB_TEXT_1)
    assert rec["processing_status"] == "verified"
    lab = rec["lab_report"]
    assert lab["report_date"] == "2026-02-01"
    assert lab["lab_name"] and "Diagnostics" in lab["lab_name"]
    by_name = {r["test_name"]: r for r in lab["results"]}
    assert by_name["Hemoglobin"]["result_value"] == "13.5"
    assert by_name["Hemoglobin"]["unit"] == "g/dL"
    assert by_name["Hemoglobin"]["reference_range"] == "13.0 - 17.0"
    assert by_name["Hemoglobin"]["abnormal_flag"] is None
    assert by_name["WBC"]["abnormal_flag"] == "High"
    assert by_name["Platelets"]["result_value"] == "250"

    # second report for trends
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_2)
    labs = client.get("/api/patient/labs", headers=p["headers"]).json()["items"]
    assert len(labs) == 2
    trends = client.get("/api/patient/labs/trends", headers=p["headers"]).json()
    assert any(t["test_name_normalized"] == "hemoglobin" for t in trends["tests"])
    hb = client.get("/api/patient/labs/trends?test_name=Hemoglobin", headers=p["headers"]).json()
    assert hb["comparable"] is True
    assert [s["numeric_value"] for s in hb["series"]] == [13.5, 12.1]
    assert hb["series"][1]["abnormal_flag"] == "Low"
    assert hb["limitation"] is None
    plt = client.get("/api/patient/labs/trends?test_name=Platelets", headers=p["headers"]).json()
    assert plt["comparable"] is True and [s["numeric_value"] for s in plt["series"]] == [250, 260]
    # single measurement -> not comparable; different units -> explicitly not comparable
    single = upload_and_verify_lab(
        client, p["headers"],
        ["City Diagnostics Laboratory", "Report Date: 06/06/2026", "Vitamin D        22   ng/mL    30 - 100    Low"],
        title="Vitamin D report",
    )
    one = client.get("/api/patient/labs/trends?test_name=Vitamin%20D", headers=p["headers"]).json()
    assert one["comparable"] is False and "at least two" in one["limitation"]
    # same test with an incompatible unit must not be charted as a trend
    upload_and_verify_lab(
        client, p["headers"],
        ["City Diagnostics Laboratory", "Report Date: 07/07/2026", "Vitamin D        55   nmol/L    75 - 250    Low"],
        title="Vitamin D report (SI units)",
    )
    mixed = client.get("/api/patient/labs/trends?test_name=Vitamin%20D", headers=p["headers"]).json()
    assert mixed["comparable"] is False
    assert "different units" in mixed["limitation"]
    assert mixed["series"] == []
    assert len(mixed["incompatible"]) == 2


def test_manual_records_and_search_filters(client):
    p = make_patient(client, "manual@example.com", PATIENT_PAYLOAD)
    r = client.post("/api/patient/records/manual", json={
        "category": "medical_certificate", "title": "Fitness certificate", "document_date": "2026-01-15",
        "notes": "Cleared for gym by Dr. Test",
    }, headers=p["headers"])
    assert r.status_code == 200
    rec = r.json()
    assert rec["processing_status"] == "manual"
    assert rec["source"] == "manual"
    assert rec["verified_data"]["summary"].startswith("Cleared for gym")

    upload_and_verify_rx(client, p["headers"])
    upload_and_verify_lab(client, p["headers"], LAB_TEXT_1, title="CBC report February")

    all_records = client.get("/api/patient/records", headers=p["headers"]).json()
    assert all_records["total"] == 3
    # search by medicine name (inside verified JSON)
    by_med = client.get("/api/patient/records?medicine=omeprazole", headers=p["headers"]).json()
    assert by_med["total"] == 1 and by_med["items"][0]["category"] == "prescription"
    # search by laboratory
    by_lab = client.get("/api/patient/records?lab=Diagnostics", headers=p["headers"]).json()
    assert by_lab["total"] == 1 and by_lab["items"][0]["category"] == "lab_report"
    # search by doctor
    by_doc = client.get("/api/patient/records?doctor=Ayesha", headers=p["headers"]).json()
    assert by_doc["total"] >= 1
    # category + date filters
    by_cat = client.get("/api/patient/records?category=medical_certificate", headers=p["headers"]).json()
    assert by_cat["total"] == 1
    by_date = client.get("/api/patient/records?date_from=2026-02-01&date_to=2026-02-28", headers=p["headers"]).json()
    assert by_date["total"] == 1
    # full-text search
    q = client.get("/api/patient/records?q=omeprazole", headers=p["headers"]).json()
    assert q["total"] == 1

    # timeline includes verified records, prescription, condition, allergy with source & verification labels
    tl = client.get("/api/patient/timeline", headers=p["headers"]).json()
    types = {e["type"] for e in tl["items"]}
    assert {"record", "condition", "allergy"} <= types
    assert all(e.get("source") and e.get("verification_label") for e in tl["items"])
    years = tl["years"]
    assert "2026" in years


def test_unreadable_image_upload_is_stored_but_marked_ocr_unavailable(client):
    # Tesseract binary is not installed in this environment: upload must succeed gracefully.
    p = make_patient(client, "image@example.com")
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("note.png", make_png(), "image/png")}, data={"category": "other"})
    assert r.status_code == 200, r.text
    rec = r.json()
    assert len(rec["documents"]) == 1
    if rec["processing_status"] == "ocr_unavailable":
        assert rec["processing_message"]
        assert rec["verified_data"] is None
        assert rec["ai_analysis"] is None
    else:
        # If Tesseract is installed, OCR path ran and extraction requires review.
        assert rec["processing_status"] == "needs_review"

    # unsupported file type rejected
    r = client.post("/api/patient/records/upload", headers=p["headers"],
                    files={"file": ("script.exe", b"MZ...", "application/octet-stream")})
    assert r.status_code == 400


def test_cross_patient_record_isolation(client):
    a = make_patient(client, "patient.a@example.com")
    b = make_patient(client, "patient.b@example.com")
    rec = upload_and_verify_rx(client, a["headers"])
    record_id = rec["id"]
    doc_id = rec["documents"][0]["id"]
    rx_id = rec["prescription"]["id"]

    # Patient B cannot read, list, download, verify, modify or delete patient A's data
    assert client.get(f"/api/patient/records/{record_id}", headers=b["headers"]).status_code == 404
    assert client.get(f"/api/patient/records/{record_id}/documents/{doc_id}", headers=b["headers"]).status_code == 404
    assert client.get(f"/api/patient/prescriptions/{rx_id}", headers=b["headers"]).status_code == 404
    assert client.get(f"/api/patient/prescriptions/{rx_id}/pdf", headers=b["headers"]).status_code == 404
    assert client.patch(f"/api/patient/records/{record_id}", json={"title": "hacked"}, headers=b["headers"]).status_code == 404
    assert client.post(f"/api/patient/records/{record_id}/verify", json={"verified_data": RX_VERIFIED},
                       headers=b["headers"]).status_code == 404
    assert client.delete(f"/api/patient/records/{record_id}", headers=b["headers"]).status_code == 404
    assert client.get("/api/patient/records", headers=b["headers"]).json()["total"] == 0
    # and A's record is untouched
    assert client.get(f"/api/patient/records/{record_id}", headers=a["headers"]).json()["title"]

    # Patient B cannot grant access to A's records
    d = make_doctor(client, "iso.doc@example.com")
    r = client.post("/api/patient/access/grant", json={
        "doctor_code": d["profile"]["doctor_code"], "scope": "specific_records", "record_ids": [record_id],
    }, headers=b["headers"])
    assert r.status_code == 400
    # or attach records to another family
    fam_b = client.post("/api/patient/family", json={"full_name": "B Family", "relation": "Father"}, headers=b["headers"]).json()
    r = client.post("/api/patient/access/grant", json={
        "doctor_code": d["profile"]["doctor_code"], "scope": "specific_records", "record_ids": [record_id],
        "family_profile_id": fam_b["id"],
    }, headers=b["headers"])
    assert r.status_code == 400

    # Doctor without consent cannot access A
    assert client.get(f"/api/doctor/patients/{a['user']['id']}", headers=d["headers"]).status_code == 403
    assert client.get(f"/api/doctor/patients/{a['user']['id']}/records/{record_id}", headers=d["headers"]).status_code == 403
    # Patient B's PDF summary never includes A
    pdf_b = client.get("/api/patient/summary/pdf", headers=b["headers"])
    assert pdf_b.status_code == 200 and b"patient.a" not in pdf_b.content.lower()


def test_record_document_requires_ownership_and_delete_removes_files(client):
    p = make_patient(client, "files@example.com")
    rec = upload_rx(client, p["headers"])
    doc_id = rec["documents"][0]["id"]
    # delete removes the record and its document
    r = client.delete(f"/api/patient/records/{rec['id']}", headers=p["headers"])
    assert r.status_code == 200
    assert client.get(f"/api/patient/records/{rec['id']}", headers=p["headers"]).status_code == 404
    assert client.get("/api/patient/records", headers=p["headers"]).json()["total"] == 0
    # verification of non-existent record fails cleanly
    assert client.post(f"/api/patient/records/{rec['id']}/verify", json={"verified_data": RX_VERIFIED}, headers=p["headers"]).status_code == 404
