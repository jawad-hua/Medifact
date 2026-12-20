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

## Enhancement upgrade snapshot (2026-12-19)

All 25 requested additional capabilities are implemented end-to-end and integrated into the existing application:

| # | Capability | Status | Where |
| --- | --- | --- | --- |
| 1 | Duplicate medical document detection | Complete | `patient.py` upload/check-duplicate, upload UI force confirm |
| 2 | OCR image preprocessing (OpenCV) | Complete | `services/ocr.py` |
| 3 | Dual OCR verification | Complete | `services/ocr.py` (`_dual_ocr`) |
| 4 | Low-confidence vision fallback (<55%) | Complete | `services/ocr.py` + provider chain |
| 5 | Field-level extraction confidence + source text | Complete | `extractors.py`, `prescription_items` DB, prescription API/UI |
| 6 | Pakistani prescription notation parser | Complete | `extractors.py` (`parse_pakistani_frequency`, duration fractions, local instructions) |
| 7 | Automatic missed-dose detection (3h) | Complete | `services/medications.py`, medication APIs |
| 8 | Calendar `.ics` export | Complete | `services/medications.py`, `/api/medications/calendar.ics`, `/patient/calendar` |
| 9 | Printed laboratory range validation | Complete | `extractors.compute_range_status`, `laboratory_results.range_status`, labs/trends/insights UI |
| 10 | Laboratory explanation cache (EN/UR) | Complete | `lab_explanations.py`, `lab_explanations` table, `/patient/labs` explain modal |
| 11 | Intent + SQL + BM25 retrieval | Complete | `retrieval.py`, `/api/patient/search`, `/patient/search` |
| 12 | Conversation memory (6 turns) | Complete | `routers/ai.py` + `services/agents.py` |
| 13 | Multi-layer AI safety (pass/warn/block/emergency) | Complete | `services/agents.py` (`safety_verify_output`) |
| 14 | Roman Urdu emergency detection + 1122 | Complete | `services/agents.py` |
| 15 | Privacy-aware LLM logging | Complete | `llm_logs` table, `services/ai_providers.py` |
| 16 | Encrypted retrieval chunks | Complete | `services/crypto.py`, `retrieval_chunks`, `retrieval.py` |
| 17 | File integrity validation + 10 MB limit | Complete | `services/storage.py`, config `.env.example` |
| 18 | Brute-force lockout + 30-min idle timeout | Complete | `security.py`, `routers/auth.py`, `users` columns |
| 19 | Complete data portability | Complete | `/api/patient/export/archive`, `/patient/export` |
| 20 | AI agent execution trace | Complete | `AgentRun` durations, `/api/ai/agents/runs`, `/patient/agents`, assistant trace panel |
| 21 | Gemini automatic failover | Complete | `services/ai_providers.py` |
| 22 | MockLLM development mode | Complete | `AI_MODE=mock`, labelled API/UI/output |
| 23 | Multi-model task configuration | Complete | reasoning/fast/vision per provider in config + `ai_providers.task_model` |
| 24 | Bilingual (EN/UR) summary PDF + disclaimers | Complete | `services/pdf.py`, summary PDF `language` param, `/patient/summary` |
| 25 | Automated E2E testing | Complete | 90 pytest tests incl. full workflow + frontend route coverage; tsc + build 41 pages |

### UI/navigation
- Logo from `Logo/` converted to web assets in `frontend/public/` and used on landing, login, onboarding and sidebar.
- Grouped collapsible responsive sidebar: Main, Medical Records, Medication Management, Health Intelligence, Patient Services, Account (patient); Main, Clinical, Connect, Account (doctor). Every link resolves to a functional page; new pages implemented for search, calendar, trends, insights, agents, summary, export, notifications, preferences and medication schedule/adherence.

### Verification
- Backend: **90 passed** (latest full run).
- Frontend: `tsc --noEmit` clean; `npm run build` succeeded (41 routes).
- Docs updated: README, PROJECT_ARCHITECTURE, DATABASE_SCHEMA, API_DOCUMENTATION, SECURITY, AI_SAFETY, TESTING_REPORT, PROJECT_STATE, DEVELOPMENT_LOG, TROUBLESHOOTING.

### Remaining honest limitations
- Live Groq/Gemini keys and Tesseract binary are not present in this environment; OCR dual verification/vision fallback and provider failover are verified with simulated provider outputs in tests, while deterministic mode is live.
- Urdu PDF uses font discovery on the host (Arial/Tahoma/Noto/DejaVu) with a built-in shaping fallback; a host with no Arabic-capable font would need `URDU_FONT_PATH` set.
- No real-browser E2E automation (Playwright) yet; production build + route coverage + backend E2E workflow are automated.
- OpenCV (`opencv-python-headless` + `numpy`) is an optional local dependency (`backend/requirements-ocr.txt`) because including it in the Vercel serverless bundle exceeded the 500 MB function limit. On Vercel the same preprocessing pipeline runs through the built-in Pillow fallback (and vision fallback handles OCR when Tesseract is unavailable).

## HCI polish, demo data & demo video snapshot (2026-12-20)

- **Usability/accessibility:** HCI audit of every route at 390/768/1440 px (`docs/HCI_AUDIT.md`, before/after screenshots in `docs/hci/`). All severity 3–4 issues fixed; axe (WCAG 2.2 AA) and mobile layout checks pass on all routes in a real browser.
- **Demo data:** `python -m scripts.seed_demo --reset` creates a synthetic patient (Ayesha Khan) with a family member, a verified and a pending doctor, a year of records, labs, medicines, adherence, activities, grants, QR, consultations, a signed e-prescription, an appointment, an invitation, an assistant conversation and notifications, all through the real API.
- **Demo video:** `cd demo_video && npm run demo:video` records, narrates (male Kokoro voice), renders and QA-checks a full walkthrough and a highlights cut. MP4s are generated locally and never committed.
- **Tooling:** dev-only, isolated in `demo_video/` (Playwright, axe, Kokoro, ffmpeg-static). No new runtime dependencies in `frontend/` or `backend/`.
- **Known issues kept as-is:** UTC interpretation of medication schedule times; two time/host-dependent backend tests; consultation author shown without "Dr." (see `docs/DEVELOPMENT_LOG.md`, "Noticed, not fixed").
