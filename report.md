# MediFact AI — Progress Report

Last updated: 2026-12-18 (Phases 1–3 complete: backend, frontend, docs)

Free / open-source only: no paid services required. AI (Groq) is optional; without a key the app uses deterministic extraction and local record retrieval.

## Phase 1 — Backend (COMPLETED ✅)

- FastAPI + SQLAlchemy + Pydantic backend, SQLite default (PostgreSQL optional).
- Auth: dev login (optional, env-gated) + Google OAuth; patient/doctor roles; admin review via `X-Admin-Key`.
- Patient: onboarding, profile editing, family profiles (incl. minor + guardian consent), dashboard, timeline, search/filter, manual records, upload → extraction → human verification, document download/delete.
- Prescriptions: upload → verified items; doctor draft → edit → sign (signature must match doctor name) → signed MedicalRecord; revision creates new version, old marked `revised`; PDF generation.
- Medications: from verified prescription (explicit schedule + confirmation), today's schedule, adherence tracking, status changes, adherence %.
- Doctor: onboarding, credential verification workflow (pending lockout, reject/resubmit, reverify on edit), verification history; patient list + overview; records/labs/timeline/document download; consultations, notes, diagnosis → condition; prescriptions; AI brief; appointments; notifications.
- Consent: per-profile grants (`full_records` / `specific_records`), expiry, revoke, audit log, invitation flow, QR share (random token, hash stored, expiry, max uses), all access audited; unverified doctors blocked; cross-user isolation.
- AI: safety layer (emergency detection incl. Urdu → escalation, no generation), RAG over the owner's own data with citations, unverified extractions never treated as facts, doctor brief only under full consent, agent-run metadata only (no PHI).
- Patient account: summary PDF (selectable sections, real ReportLab PDF), JSON data export, activities + summary buckets, notifications, account deletion (files + rows + active access invalidated).
- OCR: PDF text layer via PyMuPDF; scanned/image OCR via Tesseract when the binary is installed (currently NOT installed → status `ocr_unavailable`, documented limitation).

### Automated tests — 57 passed
```
python -m pytest backend/tests -q -p no:warnings
57 passed in 87.63s   # Phase 1 run
57 passed in 145.02s  # rerun 2026-12-18 after frontend/docs (no regressions)
```
Files: `test_foundation.py` (10), `test_records_ai.py` (10), `test_medications.py` (8), `test_doctor_sharing.py` (7), `test_units.py` (25), `test_ai_assistant.py` (5), `test_account_pdf.py` (5).

Backend bugs fixed during testing:
- Profile creation rolled back on dev-login / Google callback (commit added).
- Access-denied audit rows lost on rollback; `add_client_context` key mismatch.
- Prescription revision chain allowed reviving an old version (now 409 on existing child draft).
- `view_profile` audit not committed in doctor overview.
- QR redeem route not mounted.
- Assistant intent routing (emergency terms, "doctor" stopword, last-lab/history/summary queries, unverified-prescription note, record keyword search).
- Prescription extraction ignored advice/notes lines.
- JSON export crashed on datetime values (now encoded).
- Emergency response missing `mode_note` / `intent`.

## Phase 2 — Frontend (COMPLETED ✅)

- Next.js 15 + React 19 + TypeScript + Tailwind app in `frontend/`, proxying `/api/*` to `BACKEND_URL` (default `http://localhost:8000`).
- Shared: `lib/api.ts`, `lib/types.ts`, `lib/doctorTypes.ts`, `lib/format.ts`; `components/Portal.tsx`, `ConsultationCard.tsx`, `FamilySelect.tsx`, `charts.tsx`, `ui.tsx`.
- Patient pages (all implemented): onboarding, overview, records, records/upload, records/[id], prescriptions, medications, labs, timeline, assistant, activities, family, doctor-access, settings.
- Doctor pages (all implemented): overview, profile/verification, patients, patients/[id] workspace (records/documents, consultations, prescriptions drafting, AI brief, summary PDF), consultations, prescriptions (draft → sign → revise → PDF), invitations, appointments.
- QR redeem page (`/access/qr`, verified-doctor portal layout, explicit redeem action) and standalone admin verification console (`/admin`, `X-Admin-Key`). QR redeem call targets the mounted route `/api/access/qr/redeem` (earlier `/api/doctor/qr/redeem` was wrong).
- Auth UX fix: 401 redirects carry `next`; login validates it with a role-specific allowlist before redirecting (Google OAuth callback does not yet preserve `next`).
- Responsive/mobile hardening: sidebar profile card links to profile/settings with patient/doctor code and verification badge; mobile drawer locks body scroll, closes on Escape/backdrop/nav click, has dialog ARIA and wider `max-w-[85vw]` panel; header tagline shortens on mobile; Modal locks scroll, closes on Escape/backdrop, uses dynamic viewport max-height with sticky header/footer and scrollable body; assistant chat comes before conversations on mobile with bounded heights and wrapping bubbles/sources; doctor prescriptions show the selected detail first on mobile with smooth scroll-to-detail; `Card`/`StatCard` and all multi-column grid children use `min-w-0` so tables/charts scroll inside their wrappers instead of widening the page; tables have horizontal scroll wrappers with `min-width`, global CSS adds 16px mobile input font (prevents iOS zoom) and thin scrollbars; QR redemption sends `/api/access/qr/redeem`.
- Verification (latest): `npx tsc --noEmit` clean; `npm run build` succeeded in 27.6s (30 static pages + dynamic `/doctor/patients/[id]`); smoke recheck — 26 sampled page routes 200, `/api/health` proxy 200, `/api/auth/config` 200 (dev login on, Google/Groq off, `ai_mode: local_retrieval`), `/api/auth/me` 401 unauthenticated, `/api/admin/doctors` with wrong key 401, `POST /api/access/qr/redeem` unauthenticated 401 (mounted) while old `/api/doctor/qr/redeem` returns 404. Earlier full smoke also had all 27 routes 200. Servers stopped after tests.
- Not run: interactive browser E2E or real-device/emulator layout checks (no browser automation tool available). Some unused imports remain (non-blocking).

## Phase 3 — Docs (COMPLETED ✅)

- Root `README.md` (overview, quick start, config, first doctor verification, tests, honest limitations).
- `docs/README.md` (index), `PROJECT_ARCHITECTURE.md`, `DATABASE_SCHEMA.md` (29 tables), `API_DOCUMENTATION.md` (all mounted endpoints by router), `SECURITY.md`, `AI_SAFETY.md`, `DEVELOPMENT_LOG.md`, `TESTING_REPORT.md`, `PROJECT_STATE.md`, `TROUBLESHOOTING.md`.

## Known limitations

- Tesseract binary not installed on this machine → image OCR unavailable (PDF text layer still works).
- PostgreSQL password unknown → SQLite file used by default.
- No Google OAuth credentials / Groq API key in the local environment → dev login + deterministic mode in dev/tests.
- Google OAuth callback does not preserve the `next` redirect parameter (dev-login flow does).
- Interactive browser E2E not run; verification is pytest (backend), typecheck/build, and HTTP smoke tests. Responsive/mobile fixes were verified by static audit plus typecheck/build, not on real devices or emulators.
- Documentation was written on 2026-12-18; backend suite rerun after docs: `57 passed in 145.02s` (see `docs/TESTING_REPORT.md`).
