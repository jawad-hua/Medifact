import io
import os
import pathlib
import shutil
import sys
import tempfile

# ---- configure environment BEFORE importing the app ----
_TEST_ROOT = pathlib.Path(tempfile.mkdtemp(prefix="medifact_test_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_ROOT / 'test.db').as_posix()}"
os.environ["STORAGE_DIR"] = str(_TEST_ROOT / "storage")
os.environ["SECRET_KEY"] = "unit-test-secret-key-not-for-production"
os.environ["ALLOW_DEV_LOGIN"] = "true"
os.environ["ADMIN_API_KEY"] = "test-admin-key"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["GROQ_API_KEY"] = ""
os.environ["FRONTEND_URL"] = "http://localhost:3000"
os.environ["OCR_LANG"] = "eng"

BACKEND_DIR = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

ADMIN_KEY = "test-admin-key"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    storage_dir = _TEST_ROOT / "storage"
    if storage_dir.exists():
        shutil.rmtree(storage_dir, ignore_errors=True)
    storage_dir.mkdir(parents=True, exist_ok=True)
    yield


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


# ------------------------------------------------------------------ helpers
def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def dev_login(client, email: str, role: str = "patient", name: str | None = None) -> dict:
    r = client.post("/api/auth/dev-login", json={"email": email, "role": role, "name": name or email.split("@")[0].title()})
    assert r.status_code == 200, r.text
    return r.json()


PATIENT_PAYLOAD = {
    "full_name": "Sara Ahmed",
    "date_of_birth": "1994-05-12",
    "gender": "Female",
    "blood_group": "B+",
    "phone": "0300-0000000",
    "city": "Lahore",
    "emergency_contact_name": "Ahmed",
    "emergency_contact_phone": "0301-0000000",
    "known_allergies": [{"allergen": "Penicillin", "reaction": "Rash", "severity": "Moderate"}],
    "existing_conditions": [{"name": "Hypothyroidism", "diagnosed_date": "2022-01-10", "notes": "Synthetic test data"}],
}


def make_patient(client, email: str = "sara@example.com", payload: dict | None = None, onboard: bool = True) -> dict:
    data = dev_login(client, email, "patient")
    token = data["access_token"]
    if onboard:
        body = {"full_name": email.split("@")[0].title(), "gender": "Female", "city": "Lahore"} if payload is None else payload
        r = client.post("/api/patient/onboarding", json=body, headers=auth(token))
        assert r.status_code == 200, r.text
    return {"token": token, "user": data["user"], "headers": auth(token)}


DOCTOR_PAYLOAD = {
    "full_name": "Ayesha Khan",
    "qualification": "MBBS, FCPS (Medicine)",
    "specialty": "General Medicine",
    "pmdc_number": "PMDC-TEST-1001",
    "clinic_name": "Shifa Test Clinic",
    "clinic_address": "12 Test Road, Lahore",
    "contact_phone": "042-0000000",
    "contact_email": "dr.ayesha@example.com",
    "experience_years": 9,
    "consultation_hours": "Mon-Sat 5pm-9pm",
}


def make_doctor(client, email: str = "dr.ayesha@example.com", payload: dict | None = None, verify: bool = True) -> dict:
    data = dev_login(client, email, "doctor")
    token = data["access_token"]
    body = dict(DOCTOR_PAYLOAD) if payload is None else payload
    if payload is None:
        import hashlib
        suffix = hashlib.md5(email.lower().encode()).hexdigest()[:6].upper()
        body["pmdc_number"] = f"PMDC-TEST-{suffix}"
        body["contact_email"] = email.lower()
    r = client.post("/api/doctor/onboarding", json=body, headers=auth(token))
    assert r.status_code == 200, r.text
    profile = r.json()["profile"]
    if verify:
        r = client.post(f"/api/admin/doctors/{profile['id']}/review", json={"status": "verified", "notes": "Synthetic test doctor"},
                        headers={"X-Admin-Key": ADMIN_KEY})
        assert r.status_code == 200, r.text
    return {"token": token, "user": data["user"], "profile": profile, "headers": auth(token)}


def make_pdf(lines: list[str]) -> bytes:
    import fitz

    doc = fitz.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((40, y), line, fontsize=10)
        y += 15
        if y > 780:
            page = doc.new_page()
            y = 60
    data = doc.tobytes()
    doc.close()
    return data


def make_png(text: str = "synthetic image") -> bytes:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (400, 120), "white")
    d = ImageDraw.Draw(img)
    d.text((10, 40), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


RX_TEXT = [
    "Dr. Ayesha Khan",
    "MBBS, FCPS (Medicine)",
    "Shifa Test Clinic, Lahore",
    "PMDC Reg No: PMDC-TEST-1001",
    "Patient Name: Sara Ahmed    Date: 10/03/2026",
    "Rx",
    "1. Tab. Panadol 500mg   1+0+1   after meals   x 5 days",
    "2. Cap. Omeprazole 20mg 1+0+0   before breakfast x 14 days",
    "3. Syp. Ventolin 5ml   1+0+1   after food   x 3 days",
    "Advice: plenty of water. Follow up after 1 week.",
]


def upload_rx(client, headers: dict, lines: list[str] | None = None, category: str = "prescription", extra: dict | None = None) -> dict:
    data = {"category": category}
    if extra:
        data.update(extra)
    r = client.post(
        "/api/patient/records/upload",
        headers=headers,
        files={"file": ("prescription.pdf", make_pdf(lines or RX_TEXT), "application/pdf")},
        data=data,
    )
    assert r.status_code == 200, r.text
    return r.json()


LAB_TEXT_1 = [
    "City Diagnostics Laboratory",
    "Patient: Sara Ahmed    Age: 31    Sex: Female",
    "Report Date: 01/02/2026",
    "Complete Blood Count (CBC)",
    "Hemoglobin        13.5   g/dL     13.0 - 17.0",
    "WBC               11.2   x10^9/L  4.0 - 11.0    High",
    "Platelets         250    x10^9/L  150 - 400",
]

LAB_TEXT_2 = [
    "City Diagnostics Laboratory",
    "Patient: Sara Ahmed",
    "Report Date: 05/05/2026",
    "Complete Blood Count (CBC)",
    "Hemoglobin        12.1   g/dL     13.0 - 17.0    Low",
    "WBC               6.8    x10^9/L  4.0 - 11.0",
    "Platelets         260    x10^9/L  150 - 400",
]

RX_VERIFIED = {
    "doctor_name": "Dr. Ayesha Khan",
    "doctor_pmdc": "PMDC-TEST-1001",
    "patient_name": "Sara Ahmed",
    "prescription_date": "2026-03-10",
    "medicines": [
        {"medicine_name": "Panadol", "strength": "500mg", "dose": "1+0+1", "frequency": "1+0+1",
         "duration": "5 days", "route": "oral", "special_instructions": "after meals"},
        {"medicine_name": "Omeprazole", "strength": "20mg", "dose": "1+0+0", "frequency": "1+0+0",
         "duration": "14 days", "route": "oral", "special_instructions": "before breakfast"},
    ],
    "notes": "Synthetic test prescription",
}


def upload_and_verify_lab(client, headers: dict, lines: list[str], title: str | None = None, verified: dict | None = None) -> dict:
    extra = {}
    if title:
        extra["title"] = title
    r = client.post(
        "/api/patient/records/upload", headers=headers,
        files={"file": ("lab.pdf", make_pdf(lines), "application/pdf")},
        data={"category": "lab_report", **extra},
    )
    assert r.status_code == 200, r.text
    rec = r.json()
    analysis = rec["ai_analysis"]["fields"]
    payload = {
        "category": "lab_report",
        "verified_data": verified or {
            "lab_name": analysis.get("lab_name") or "City Diagnostics Laboratory",
            "report_date": analysis.get("report_date"),
            "results": [
                {k: rr.get(k) for k in ("test_name", "result_value", "unit", "reference_range", "abnormal_flag")}
                for rr in analysis.get("results", [])
            ],
            "summary": analysis.get("summary"),
        },
    }
    r = client.post(f"/api/patient/records/{rec['id']}/verify", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def upload_and_verify_rx(client, headers: dict, lines: list[str] | None = None, verified: dict | None = None, extra: dict | None = None) -> dict:
    rec = upload_rx(client, headers, lines=lines, extra=extra)
    r = client.post(f"/api/patient/records/{rec['id']}/verify",
                    json={"category": "prescription", "document_date": "2026-03-10", "verified_data": verified or RX_VERIFIED},
                    headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def grant_by_doctor_code(client, patient_headers: dict, doctor_code: str, **kwargs) -> dict:
    body = {"doctor_code": doctor_code, **kwargs}
    r = client.post("/api/patient/access/grant", json=body, headers=patient_headers)
    assert r.status_code == 200, r.text
    return r.json()
