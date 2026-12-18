# Project State

Snapshot date: **2026-12-18**

## Overall status

| Phase | Status | Evidence |
| --- | --- | --- |
| Phase 1 — Backend | **Complete** | 57 pytest tests passed, rerun 2026-12-18 (`57 passed in 145.02s`); files `test_foundation`, `test_records_ai`, `test_medications`, `test_doctor_sharing`, `test_units`, `test_ai_assistant`, `test_account_pdf` |
| Phase 2 — Frontend | **Complete** (code + static/build/smoke verification) | All patient, doctor, QR, admin, login pages implemented; responsive/mobile hardening applied (sidebar/drawer, modal, assistant, prescriptions, overflow-safe grids/tables, 16px mobile inputs, QR endpoint fix); latest `tsc --noEmit` clean; `next build` succeeded in 27.6s (30 static pages); 27 routes returned 200 in smoke tests |
| Phase 3 — Documentation | **Complete** | Root `README.md` + 10 documents in `docs/` (index, architecture, schema, API, security, AI safety, log, testing, state, troubleshooting); `report.md` updated; backend rerun 57 passed |

MediFact AI is runnable end-to-end locally on SQLite with dev login and deterministic AI mode. It uses no paid services. See [TESTING_REPORT.md](TESTING_REPORT.md) for the latest verification.

## What works today

### Patient experience
- Landing page, login (dev login; Google OAuth when configured), onboarding.
- Dashboard, records list/search/filter, upload → extraction → **human verification**, manual records, record detail with document download/delete, timeline.
- Prescriptions list/detail, medications (from verified prescription or manual) with explicit schedules and today's adherence tracking, lab reports and trends, health activities with summaries.
- AI health assistant with cited answers and emergency escalation.
- Family profiles (including minors with guardian consent), family-scoped views.
- Doctor access management: manual grants, invitation responses, QR generation/listing/revocation, expiry, audit log.
- Settings: profile editing, summary PDF, JSON export, notifications, account deletion.

### Doctor experience
- Dev/Google login; onboarding and credential submission; pending/rejected lock screens; verification status/history.
- Overview dashboard, patient list, patient workspace (overview, shared records + document download/upload, consultations create/finalize/notes, prescription draft/edit/sign/revise/PDF, AI brief and summary PDF under full consent).
- Consultations list, prescriptions list/detail with sign & revise flows, invitations, appointments.
- QR redemption page (`/access/qr`) for verified doctors, with explicit redeem action.

### Admin
- `/admin` console (standalone, `X-Admin-Key`) and API for reviewing pending doctor applications (approve/reject with notes).

### Backend platform
- 29-table schema, JWT cookie/bearer auth, role and verification guards, per-profile consent, audit logging, notifications, rate limiting, private file storage, ReportLab PDFs, PyMuPDF text extraction, optional Groq, optional Tesseract, optional SMTP config.

## Current environment configuration

| Setting | Local value / state |
| --- | --- |
| Database | SQLite `backend/medifact.db` (PostgreSQL supported, untested locally) |
| Storage | `backend/storage/` (private) |
| Dev login | Enabled (`ALLOW_DEV_LOGIN=true` default) |
| Admin key | Default `dev-admin-key` (change in production) |
| Google OAuth | Disabled (no client id/secret) |
| Groq | Disabled (no key) → `ai_mode: local_retrieval` |
| OCR | Tesseract binary not installed → `ocr_unavailable`; PDF text layer works |
| Frontend proxy | `/api/*` → `BACKEND_URL` or `http://localhost:8000` |

## Known limitations / gaps

1. **No browser E2E automation or real-device layout run** was done. Page shells return 200 and the API is covered in-process by pytest, but client interactions (clicks, uploads, QR redemption, signing) and responsive rendering at specific viewport sizes were not driven through a real browser/device. Responsive/mobile hardening was verified by static audit plus typecheck/build only.
2. **Image OCR unavailable** here (Tesseract not installed). Documented in UI, API config, and docs.
3. **Google OAuth `next` redirect** is not preserved through the OAuth callback; dev-login and already-signed-in redirects do preserve the allowlisted `next`. Also the `/access/qr?token=...` deep link relies on the doctor signing in and then navigating/redeeming.
4. **PostgreSQL** not exercised; no Alembic migration versions yet (`create_all` at startup).
5. **AI optional provider paths** (Groq success/timeout) are not integration-tested with a live key; deterministic fallback is tested.
6. **Production hardening items** remain (see [SECURITY.md](SECURITY.md) checklist): change secrets, disable dev login, HTTPS, shared rate limiter, token revocation, CSRF/Origin checks, security headers, backup/retention, upload scanning.
7. **Minor code hygiene:** a few unused imports in frontend pages; not errors under current TS settings.
8. No real patient data should be used; local dev login is synthetic.

## Immediate next steps (optional)

- Browser/manual responsive checks at 360px, 390px, 768px, 1024px, 1280px, and 1440px widths, especially the sidebar drawer, modals, assistant chat, doctor workspace tabs, and prescriptions detail ordering.
- Browser E2E for login/redirects, records verification, prescription sign/revise, QR single-use, and access revocation.
- Preserve `next` through Google OAuth (validated allowlist).
- Add Alembic migrations and PostgreSQL CI run.
- Mocked Groq integration tests and a live-key smoke test.
- Clean unused imports and add a lint run (`npm run lint`) in CI.
