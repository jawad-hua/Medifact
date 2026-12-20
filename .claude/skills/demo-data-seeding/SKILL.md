---
name: demo-data-seeding
description: Use when creating or changing demo or synthetic data for MediFact — the seed script backend/scripts/seed_demo.py, its tests, the synthetic documents in demo_video/assets/docs/, or demo accounts used by screenshots and the demo video.
---

# Demo data seeding

Run: `cd backend && source .venv/bin/activate && python -m scripts.seed_demo --reset`
Test: `cd backend && pytest -q tests/test_seed_demo.py`

## Rules
1. **Real service paths only.** The seed drives the FastAPI app in-process through `fastapi.testclient.TestClient` (httpx), with dev-login bearer tokens, so the data passes the same validation, upload, extraction, verification, retrieval-chunk encryption and audit code as real use. **Never write around encryption** and never insert clinical rows directly.
   - The only direct ORM writes allowed are *time-shifting* fields that the API intentionally does not accept from clients (e.g. `uploaded_at`, a grant's `expires_at` in the past, an adherence `recorded_at`). Log every one in the script header.
2. **Synthetic only.** Fictional people, doctors, clinics, labs and PMDC numbers (`PMDC-00000-X` style). Every generated document carries the text "Synthetic demo document".
3. **Relative dates.** Every date is computed from `today` (`date.today() - timedelta(days=N)`), so the demo always looks current.
4. **`--reset` safety.** Deletes only users whose email is in `DEMO_EMAILS` (all end in `@medifact.example`; `.test` is rejected by the app's email validator, `.example` is RFC 2606-reserved) and their owned data. Never touch other users.
5. **Idempotent.** Running the seed twice gives the same state: the script always resets demo accounts first, then rebuilds. Without `--reset` it refuses to run if demo accounts already exist (prints a hint and exits 1). `--reset-only` removes demo accounts and stops.
6. Print a summary at the end (counts per entity + demo login emails).

## Demo accounts
| Role | Email | Name |
|---|---|---|
| Patient | `ayesha.demo@medifact.example` | Ayesha Khan, 47, F, B+, Islamabad |
| Family member (under Ayesha) | — | Bilal Ahmed, Father, 74, M |
| Doctor (verified via admin review API) | `dr.imran.demo@medifact.example` | Dr. Imran Siddiqui, MBBS FCPS, Consultant Physician, PMDC-00000-X |
| Doctor (pending → lock screen) | `dr.sana.demo@medifact.example` | Dr. Sana Rehman |
| Onboarding demo patient | `new.patient.demo@medifact.example` | (not onboarded; used to show `/patient/onboarding`) |

## Data inventory (Ayesha, last 12 months)
- Profile: allergy Penicillin; conditions Type 2 diabetes, Hypertension (patient-reported); fictional emergency contact.
- Documents (generated with Pillow/ReportLab into `demo_video/assets/docs/`): 3 prescription images (one tilted phone-photo style), 1 PDF prescription with a text layer, 4 lab PDFs from Capital Diagnostics and Margalla Diagnostic Laboratory, 1 discharge summary PDF, plus `live_upload_prescription.png` (not seeded; used live in the video).
- All uploaded through `/api/patient/records/upload` and verified through `/records/{id}/verify`, except **one pending** record.
- Medicines: Glucophage 500 mg 1+0+1 after meal; Concor 5 mg → 10 mg; Lipitor 10 mg 0+0+1; Augmentin 625 mg BD x 5 days; Panadol 500 mg SOS.
- Labs: HbA1c 7.8 → 7.4 → 7.1 → 6.6 % (4.0–5.6); fasting glucose; lipid profile; creatinine; TSH (different printed ranges per lab); CBC.
- Medications with explicit schedules; ~21 days adherence at ~85 % (taken/missed/skipped); pending doses today.
- 30 days of activities: walking, sleep, water, weight, BP, heart rate.
- Access: active full grant to Dr. Imran, 1 expired, 1 revoked, 1 valid QR token, audit entries.
- Dr. Imran: 2 finalized consultations, 1 signed e-prescription, 1 upcoming appointment, 1 pending invitation.
- Assistant: 1 saved conversation with 2 cited answers. Notifications: 5 (mixed read/unread).
- Bilal: a few records, 1 medication, 1 lab report.

The seed writes `demo_video/out/seed_state.json` (ids, QR token) for the recorder.
