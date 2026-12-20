"""Synthetic demo content shared by the document generator and the seed script.

Everything here is fictional: patients, doctors, clinics, laboratories and PMDC numbers.
All dates are offsets in days before "today" so the demo always looks current.
"""
from __future__ import annotations

from datetime import date, timedelta

SYNTHETIC_LABEL = "Synthetic demo document"

PATIENT_EMAIL = "ayesha.demo@medifact.example"
DOCTOR_EMAIL = "dr.imran.demo@medifact.example"
PENDING_DOCTOR_EMAIL = "dr.sana.demo@medifact.example"
ONBOARDING_EMAIL = "new.patient.demo@medifact.example"
INVITE_EMAIL = "zara.demo@medifact.example"  # invitation target; never becomes an account
DEMO_EMAILS = [PATIENT_EMAIL, DOCTOR_EMAIL, PENDING_DOCTOR_EMAIL, ONBOARDING_EMAIL, INVITE_EMAIL]

PATIENT = {
    "full_name": "Ayesha Khan",
    "age_years": 47,
    "gender": "Female",
    "blood_group": "B+",
    "phone": "0300-0000147",
    "city": "Islamabad",
    "emergency_contact_name": "Omar Khan (brother)",
    "emergency_contact_phone": "0301-0000247",
    "known_allergies": [{"allergen": "Penicillin", "reaction": "Skin rash and itching", "severity": "Moderate"}],
    "existing_conditions": [
        {"name": "Type 2 diabetes", "notes": "Patient-reported"},
        {"name": "Hypertension", "notes": "Patient-reported"},
    ],
}

FAMILY = {
    "full_name": "Bilal Ahmed",
    "relation": "father",
    "age_years": 74,
    "gender": "Male",
    "blood_group": "O+",
    "notes": "Synthetic demo family member",
}

DOCTOR = {
    "full_name": "Imran Siddiqui",
    "qualification": "MBBS, FCPS (Medicine)",
    "specialty": "Consultant Physician",
    "pmdc_number": "PMDC-00000-X",
    "clinic_name": "Margalla Family Clinic (fictional)",
    "clinic_address": "Suite 4, Demo Plaza, F-8 Markaz, Islamabad",
    "contact_phone": "051-0000100",
    "contact_email": DOCTOR_EMAIL,
    "experience_years": 14,
    "consultation_hours": "Mon-Sat 5pm-9pm",
}
DOCTOR_SIGNATURE = "Dr. Imran Siddiqui"

PENDING_DOCTOR = {
    "full_name": "Sana Rehman",
    "qualification": "MBBS, MCPS (Family Medicine)",
    "specialty": "Family Physician",
    "pmdc_number": "PMDC-00001-X",
    "clinic_name": "Blue Area Health Point (fictional)",
    "clinic_address": "Office 12, Demo Tower, Blue Area, Islamabad",
    "contact_phone": "051-0000200",
    "contact_email": PENDING_DOCTOR_EMAIL,
    "experience_years": 6,
    "consultation_hours": "Mon-Fri 10am-2pm",
}

OTHER_DOCTOR = {"name": "Dr. Farah Naz", "qualification": "MBBS, DLO (ENT)", "pmdc": "PMDC-00002-X",
                "clinic": "Capital ENT Clinic (fictional)"}

LAB_CAPITAL = {"name": "Capital Diagnostics (fictional)", "address": "Demo Road, G-9 Markaz, Islamabad"}
LAB_MARGALLA = {"name": "Margalla Diagnostic Laboratory (fictional)", "address": "Demo Avenue, F-10, Islamabad"}


def d(days_ago: int, today: date | None = None) -> str:
    return ((today or date.today()) - timedelta(days=days_ago)).isoformat()


def fmt_print(iso: str) -> str:
    """Printed date as it appears on Pakistani documents: dd/mm/yyyy."""
    y, m, dd = iso.split("-")
    return f"{dd}/{m}/{y}"


# ---------------------------------------------------------------- prescriptions
# medicines: name, strength, dose, frequency, duration, route, instructions
PRESCRIPTIONS = [
    {
        "key": "rx1", "file": "prescription_1_photo.png", "kind": "image_tilted", "days_ago": 300,
        "doctor": "Dr. Imran Siddiqui", "qualification": DOCTOR["qualification"], "pmdc": DOCTOR["pmdc_number"],
        "clinic": DOCTOR["clinic_name"],
        "title": "Prescription — Dr. Imran Siddiqui (diabetes & BP)",
        "medicines": [
            ("Glucophage", "500mg", "1 tablet", "1+0+1", "3 months", "oral", "after meal"),
            ("Concor", "5mg", "1 tablet", "1+0+0", "1 month", "oral", "morning"),
            ("Lipitor", "10mg", "1 tablet", "0+0+1", "3 months", "oral", "at night"),
        ],
        "notes": "Walk 30 minutes daily. Check BP at home. Follow up after 1 month.",
    },
    {
        "key": "rx2", "file": "prescription_2_scan.png", "kind": "image", "days_ago": 120,
        "doctor": "Dr. Imran Siddiqui", "qualification": DOCTOR["qualification"], "pmdc": DOCTOR["pmdc_number"],
        "clinic": DOCTOR["clinic_name"],
        "title": "Prescription — Concor increased to 10 mg",
        "medicines": [
            ("Concor", "10mg", "1 tablet", "1+0+0", "3 months", "oral", "morning; dose changed from 5mg"),
            ("Glucophage", "500mg", "1 tablet", "1+0+1", "3 months", "oral", "after meal"),
            ("Lipitor", "10mg", "1 tablet", "0+0+1", "3 months", "oral", "at night"),
        ],
        "notes": "BP above target at home readings. Concor dose increased by the doctor. Review in 3 months.",
    },
    {
        "key": "rx3", "file": "prescription_3_ent.png", "kind": "image", "days_ago": 62,
        "doctor": OTHER_DOCTOR["name"], "qualification": OTHER_DOCTOR["qualification"], "pmdc": OTHER_DOCTOR["pmdc"],
        "clinic": OTHER_DOCTOR["clinic"],
        "title": "Prescription — Dr. Farah Naz (throat infection)",
        "medicines": [
            ("Augmentin", "625mg", "1 tablet", "BD", "5 days", "oral", "after meal; complete the course"),
            ("Panadol", "500mg", "1-2 tablets", "SOS", "as needed", "oral", "for fever or pain, max 4 times a day"),
        ],
        "notes": "Penicillin allergy noted by patient - doctor reviewed. Warm salt-water gargles.",
    },
    {
        "key": "rx4", "file": "prescription_4_refill.pdf", "kind": "pdf", "days_ago": 4,
        "doctor": "Dr. Imran Siddiqui", "qualification": DOCTOR["qualification"], "pmdc": DOCTOR["pmdc_number"],
        "clinic": DOCTOR["clinic_name"],
        "title": "Prescription refill (PDF) — awaiting review",
        "medicines": [
            ("Glucophage", "500mg", "1 tablet", "1+0+1", "3 months", "oral", "after meal"),
            ("Lipitor", "10mg", "1 tablet", "0+0+1", "3 months", "oral", "at night"),
        ],
        "notes": "Refill. Continue current medicines.",
        "pending": True,  # stays unverified so the dashboard shows a pending verification
    },
]

LIVE_UPLOAD = {
    "key": "live", "file": "live_upload_prescription.png", "kind": "image_clean", "days_ago": 0,
    "doctor": "Dr. Imran Siddiqui", "qualification": DOCTOR["qualification"], "pmdc": DOCTOR["pmdc_number"],
    "clinic": DOCTOR["clinic_name"],
    "title": "Prescription — vitamin D",
    "medicines": [
        ("Vitamin D3", "50000IU", "1 capsule", "once weekly", "8 weeks", "oral", "after lunch"),
        ("Glucophage", "500mg", "1 tablet", "1+0+1", "3 months", "oral", "after meal"),
    ],
    "notes": "Vitamin D level low. Repeat test after 8 weeks.",
}

# ---------------------------------------------------------------- laboratory reports
# results: test, value, unit, printed range, printed flag ("" if none)
LABS = [
    {
        "key": "lab1", "file": "lab_1_capital_diagnostics.pdf", "lab": LAB_CAPITAL, "days_ago": 330,
        "title": "Lab report — Capital Diagnostics (HbA1c, lipids, TSH)",
        "results": [
            ("HbA1c", "7.8", "%", "4.0 - 5.6", "High"),
            ("Fasting Blood Glucose", "168", "mg/dL", "70 - 100", "High"),
            ("Total Cholesterol", "232", "mg/dL", "0 - 200", "High"),
            ("LDL Cholesterol", "152", "mg/dL", "0 - 130", "High"),
            ("HDL Cholesterol", "41", "mg/dL", "40 - 60", ""),
            ("Triglycerides", "210", "mg/dL", "0 - 150", "High"),
            ("Serum Creatinine", "0.9", "mg/dL", "0.6 - 1.1", ""),
            ("TSH", "3.1", "uIU/mL", "0.40 - 4.00", ""),
        ],
    },
    {
        "key": "lab2", "file": "lab_2_margalla.pdf", "lab": LAB_MARGALLA, "days_ago": 240,
        "title": "Lab report — Margalla Diagnostic Laboratory (HbA1c, CBC, TSH)",
        "results": [
            ("HbA1c", "7.4", "%", "4.0 - 5.6", "High"),
            ("Fasting Blood Glucose", "150", "mg/dL", "70 - 100", "High"),
            ("Hemoglobin", "11.8", "g/dL", "12.0 - 15.5", "Low"),
            ("WBC", "7.2", "x10^9/L", "4.0 - 11.0", ""),
            ("Platelets", "260", "x10^9/L", "150 - 400", ""),
            ("TSH", "4.3", "uIU/mL", "0.27 - 4.50", ""),
        ],
    },
    {
        "key": "lab3", "file": "lab_3_capital_diagnostics.pdf", "lab": LAB_CAPITAL, "days_ago": 130,
        "title": "Lab report — Capital Diagnostics (HbA1c, creatinine, TSH)",
        "results": [
            ("HbA1c", "7.1", "%", "4.0 - 5.6", "High"),
            ("Fasting Blood Glucose", "132", "mg/dL", "70 - 100", "High"),
            ("Serum Creatinine", "1.0", "mg/dL", "0.6 - 1.1", ""),
            ("TSH", "4.3", "uIU/mL", "0.40 - 4.00", "High"),
        ],
    },
    {
        "key": "lab4", "file": "lab_4_margalla.pdf", "lab": LAB_MARGALLA, "days_ago": 28,
        "title": "Lab report — Margalla Diagnostic Laboratory (HbA1c, lipids, CBC)",
        "results": [
            ("HbA1c", "6.6", "%", "4.0 - 5.6", "High"),
            ("Fasting Blood Glucose", "118", "mg/dL", "70 - 100", "High"),
            ("Total Cholesterol", "188", "mg/dL", "0 - 200", ""),
            ("LDL Cholesterol", "104", "mg/dL", "0 - 130", ""),
            ("HDL Cholesterol", "46", "mg/dL", "40 - 60", ""),
            ("Triglycerides", "160", "mg/dL", "0 - 150", "High"),
            ("Hemoglobin", "12.6", "g/dL", "12.0 - 15.5", ""),
            ("TSH", "3.8", "uIU/mL", "0.27 - 4.50", ""),
        ],
    },
]

DISCHARGE = {
    "key": "discharge", "file": "discharge_summary.pdf", "days_ago": 210,
    "hospital": "Islamabad Demo General Hospital (fictional)",
    "title": "Discharge summary — Islamabad Demo General Hospital",
    "lines": [
        "Admission date: {admit}    Discharge date: {discharge}",
        "Reason for admission: High blood sugar with dehydration after a viral illness.",
        "Course in hospital: IV fluids, blood sugar monitoring, oral intake improved.",
        "Condition at discharge: Stable, eating and drinking normally.",
        "Medicines at discharge: continue Glucophage 500mg 1+0+1, Concor 5mg 1+0+0, Lipitor 10mg 0+0+1.",
        "Advice: drink plenty of water, check sugar twice daily for one week.",
        "Follow up with your physician in 1 week.",
    ],
}

# ---------------------------------------------------------------- family member (Bilal)
BILAL_RX = {
    "key": "bilal_rx", "file": "bilal_prescription.pdf", "kind": "pdf", "days_ago": 45,
    "doctor": "Dr. Imran Siddiqui", "qualification": DOCTOR["qualification"], "pmdc": DOCTOR["pmdc_number"],
    "clinic": DOCTOR["clinic_name"],
    "title": "Prescription — Bilal Ahmed (BP)",
    "medicines": [("Norvasc", "5mg", "1 tablet", "1+0+0", "3 months", "oral", "morning")],
    "notes": "Home BP log. Low-salt diet.",
}
BILAL_LAB = {
    "key": "bilal_lab", "file": "bilal_lab_capital.pdf", "lab": LAB_CAPITAL, "days_ago": 50,
    "title": "Lab report — Bilal Ahmed (kidney & sugar)",
    "results": [
        ("Serum Creatinine", "1.3", "mg/dL", "0.7 - 1.3", ""),
        ("Fasting Blood Glucose", "104", "mg/dL", "70 - 100", "High"),
        ("Hemoglobin", "13.4", "g/dL", "13.0 - 17.0", ""),
    ],
}
