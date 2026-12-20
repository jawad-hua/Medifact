# Development Log

Chronological record of how MediFact AI was built, including decisions, bugs found, and verification results. Latest entries first.

## 2026-12-20 — HCI polish, demo data & demo video

Branch `feature/hci-demo-video`. Goal: make the app demo-ready (usability/accessibility polish), seed one realistic synthetic patient story, and produce a narrated demo video with one command. No changes to colors, fonts, logo, sidebar design, routes, API contracts, business logic, DB schema or deployment config.

### What was done

- **HCI audit and fixes** (`docs/HCI_AUDIT.md`, screenshots in `docs/hci/before|after/`): 21 findings at 390/768/1440 px; every severity 3–4 item fixed, mostly in shared components (`ui.tsx`, `Portal.tsx`, `globals.css`). Highlights: ≥44 px touch targets on mobile, text contrast (`slate-400` text → `slate-500`/`600`), keyboard-focusable scroll regions, accessible names on filter selects and icon buttons, chart summaries for screen readers, spacing snapped to the 4/8 scale, explicit `grid-cols-1` on responsive grids, wellness card shows averages for non-cumulative measures.
- **Automated UI checks** (`demo_video/tests/`): axe (WCAG 2.2 A/AA, no serious/critical) and layout (no horizontal scroll, no element overflow, ≥40 px targets at 390 px) on every route for patient, doctor, pending doctor, admin and onboarding roles; route coverage test for the video.
- **Demo data** (`backend/scripts/seed_demo.py`, `demo_content.py`, `make_demo_docs.py`, test `tests/test_seed_demo.py`): Ayesha Khan (+ father Bilal Ahmed), verified Dr. Imran Siddiqui, pending Dr. Sana Rehman, created through the real API (in-process `TestClient`) so OCR, extraction, encryption and audit paths all run.
- **Demo video pipeline** (`demo_video/`): `scenes.yaml` (26 scenes, all 40 routes), Playwright recorder with visible cursor/click ripple/highlights, Kokoro TTS male voice, ffmpeg render (alignment, −16 LUFS, fades, SRT, burned-in subtitles, highlights cut) and automated QA (`out/qa_report.md`, contact sheet).
- **Claude Code skills** (`.claude/skills/`) and `CLAUDE.md` section describing the above.

### Decisions (made without asking, per the brief)

- **Demo emails use `@medifact.example`** instead of `.test`: the backend's `EmailStr` validation rejects the `.test` TLD; `.example` is also RFC 2606-reserved.
- **Synthetic documents are generated at seed time** (Pillow images / ReportLab PDFs in `demo_video/assets/docs/`, gitignored) so their dates stay relative to "today"; only a README is committed.
- **Seed uses the app's own API in-process** (FastAPI `TestClient`, rate limiting off for the script only). Two logged time-shifts go directly through the ORM because the API cannot create historical data: one grant's `expires_at` is moved into the past (to show an *expired* grant) and records' `uploaded_at`/`created_at` are back-dated to their document dates.
- **`--reset` deletes only the five demo accounts** (patients via `DELETE /api/patient/account`, demo doctors by email); a non-demo user survives (tested).
- **Notifications:** 13 are created by real actions; older ones are marked read so exactly the 5 newest stay unread.
- **Panadol SOS** is stored as a paused medication with a custom ("as needed") schedule so it is listed but never generates scheduled doses.
- **Assistant questions:** in local deterministic mode (no Groq/Gemini key) the retrieval answers "latest lipid profile" and "when was my last HbA1c" poorly, so the seeded questions are "What is my latest cholesterol result?" / "Who prescribed Concor 10mg?" and the live video questions are "Which medicines am I currently taking?" / "What were my HbA1c results?" (4 cited values).
- **Screenshots and video use the production build** (`npm run build && npm run start`) so dev overlays and compile pauses never appear.
- **ffmpeg comes from `ffmpeg-static`/`ffprobe-static`** (dev dependency in `demo_video/`) because no system ffmpeg was installed and `sudo` was not available; a system ffmpeg is used automatically when present.
- **Video timing:** the recorder logs app waits longer than 1.5 s (OCR, AI, page loads); the renderer plays those spans at up to 4× (compressed to ~2.5 s) and the rest at up to 2×, then freezes the last frame if narration is longer. The highlights cut uses the brief's 11 scenes with a shorter `highlight_narration` each.
- **TTS:** Kokoro (`am_michael`, local, free, no network after the first model download) is the default; edge-tts and ElevenLabs remain as fallbacks.
- **Screenshot PNGs are quantized** (`backend/scripts/compress_pngs.py`, 256 colours) to keep `docs/hci/` around 20 MB instead of 57 MB.
- **New `tap-target` CSS utility** (min 44×44 px below 640 px only) instead of per-page padding hacks; desktop sizes are unchanged.
- **`/auth/callback` is exempt from video coverage**: it is a Google OAuth spinner-and-redirect page and OAuth is not configured locally.

### Noticed, not fixed

- Medication schedule times are interpreted as **UTC** by the missed-dose sweep (`datetime.combine(d, t, tzinfo=timezone.utc)`), while the ICS export uses Asia/Karachi. Doses can be marked missed at the wrong local time. Not demo-blocking.
- Two backend tests fail on a clean `main` as well (unrelated to this branch): `test_automatic_missed_dose_detection_after_three_hours` (depends on time of day, same UTC issue) and `test_bilingual_and_urdu_summary_pdf` (expects a "Safety disclaimer" string / Urdu font on the host).
- Consultation cards show the author's name without the "Dr." prefix (HCI audit #19).
- The signed-prescription line prints the PMDC label twice ("PMDC PMDC-00000-X") because the stored number already contains the prefix.

## 2026-12-18 — Responsive/mobile audit and QR endpoint fix

- Audited all patient, doctor, admin, login, and QR pages for laptop and mobile layout risks: fixed-width elements, multi-column grids, grid min-content blow-out around tables/charts, overflow wrappers, touch targets, and modal/drawer behavior.
- **Portal/sidebar (`components/Portal.tsx`):** profile card now links to `/patient/settings` or `/doctor/profile` and shows patient/doctor code (verification badge on doctor); mobile drawer locks body scroll, closes on Escape and on nav/profile click, has `role="dialog"`/`aria-modal`/`aria-controls`/`aria-expanded` and `aria-current` on active nav, closes over a backdrop, is `w-64 max-w-[85vw]`, uses safe-area bottom padding, and the header tagline shortens on mobile.
- **Modal (`components/ui.tsx`):** locks body scroll while open, closes on Escape and backdrop click, caps height with `100dvh` (mobile) / `100dvh-4rem` (sm+), keeps header/footer fixed and the body scrollable, and adds dialog ARIA labels via `useId()`.
- **Assistant (`patient/assistant`):** chat appears before conversations on mobile, bounded chat/message heights with `dvh`/`vh` limits, wrapping message bubbles and source chips, `min-w-0` columns, non-shrinking Ask button.
- **Overflow fixes:** `Card`/`StatCard` and multi-column grid children on labs, activities, settings, doctor workspace, appointments, invitations, prescriptions, assistant, and record detail now use `min-w-0` so wide tables/charts scroll inside their `overflow-x-auto` wrappers instead of widening the page. `table.data-table` has `min-width: 560px`; all tables sit in horizontal scroll wrappers. Global CSS adds 16px mobile input/select/textarea font size (prevents iOS zoom), `text-size-adjust`, tap-highlight cleanup, and thin scrollbars.
- **Doctor prescriptions (`doctor/prescriptions`):** on mobile, selecting a prescription moves its detail panel above the list and scrolls it into view; desktop keeps list-left/detail-right.
- **QR redeem fix (`access/qr`):** corrected the redeem API call from `/api/doctor/qr/redeem` to the mounted route `/api/access/qr/redeem` (`access.doctor_router`, prefix `/api/access`).
- **Verification after changes:** `npx tsc --noEmit` clean; `npm run build` compiled successfully in 27.6s, 30/30 static pages generated; smoke recheck — 26 sampled page routes 200, `/api/health` and `/api/auth/config` via proxy 200, `POST /api/access/qr/redeem` unauthenticated 401 (mounted) vs old `/api/doctor/qr/redeem` 404, ports 3000/8000 closed afterward. No browser automation/real-device layout test was available.

## 2026-12-18 — Phase 3: Documentation

- Audited actual backend configuration, routes, models, and tests to write documentation from verified facts rather than assumptions.
- Added root `README.md` plus ten documents in `docs/`:
  `README.md` (index), `PROJECT_ARCHITECTURE.md`, `DATABASE_SCHEMA.md`, `API_DOCUMENTATION.md`, `SECURITY.md`, `AI_SAFETY.md`, `DEVELOPMENT_LOG.md`, `TESTING_REPORT.md`, `PROJECT_STATE.md`, `TROUBLESHOOTING.md`.
- `DATABASE_SCHEMA.md` documents all 29 tables, constraints, indexes, and delete behavior.
- `API_DOCUMENTATION.md` lists all mounted endpoints grouped by router (auth, patient, medications, doctor-access sharing/QR, doctor, AI, admin) with auth requirements and status-code conventions.
- Updated `report.md` to mark Phase 2 and Phase 3 complete with known limitations.
- Reran the full backend suite after changes: `python -m pytest backend/tests -q -p no:warnings` → `57 passed in 145.02s` (no regressions; earlier Phase 1 run was `87.63s`).

## 2026-12-17 — Phase 2: Frontend

### Completed pages and components

- **Shared:** `lib/doctorTypes.ts` (doctor page interfaces), `components/ConsultationCard.tsx` (finalize consultation, add note, `canEdit` prop, patient link).
- **Doctor portal:**
  - `doctor/overview` — locked state for unverified doctors, stat cards, pending follow-ups, appointments, recent consultations/prescriptions, recently accessed patients, notifications.
  - `doctor/profile` — onboarding form with client validation, verification status/history, verified-change warning, `/me` refresh.
  - `doctor/patients` — searchable patient cards with scope, expiry, and consultation counts.
  - `doctor/patients/[id]` — largest page: Suspense wrapper, workspace keyed by patient+profile; tabs for Overview, Records & documents (detail modal, document download, doctor document upload), Consultations (create with diagnoses rows, shared card), Prescriptions & drafting (create draft, own-prescription lookup, PDF/revise links), AI brief & summary PDF (full-scope only); handles permission-revoked/error states.
  - `doctor/consultations` — own consultations with search/status filters.
  - `doctor/prescriptions` — `?id=` detail with Suspense; draft edit, sign card requiring conference checkbox + signature name matching registered name, signed/revised read-only view with PDF, revise flow that navigates to the new draft version.
  - `doctor/invitations` — create invitation (email, patient name, note), success panel with code/copy, invitation status list.
  - `doctor/appointments` — schedule by patient code or email (+ optional family profile), future-date validation, Confirm/Complete/Cancel actions.
- **QR redemption:** `access/qr` wraps itself in `PortalLayout role="doctor"` + Suspense; explicit Redeem button (no auto-redeem, avoiding consuming single-use tokens twice); success card with patient link; manual token paste fallback.
- **Admin:** standalone `admin` page (no portal layout) with in-memory admin key password field, default `pending` filter, doctor detail cards, Approve/Reject modal requiring notes on rejection, calls admin API with `X-Admin-Key`.
- **Auth UX fix:** `PortalLayout` appends `next=<pathname+search>` on 401 redirects (except on `/login`); `login/page.tsx` added `safeNext(raw, role)` with an allowlist (`/patient*` for patients; `/doctor*`, `/access/qr*` for doctors) and applies it to already-signed-in and dev-login redirects. Google OAuth callback does not carry `next` (documented limitation).

### Verification

- `npx tsc --noEmit` — passed, no errors.
- `npm run build` — compiled successfully in 30.3s; 30 static pages generated including all new routes and dynamic `/doctor/patients/[id]`.
- HTTP smoke test with backend `uvicorn` on 8000 and `next start` on 3000:
  - all 27 tested routes returned HTTP 200 (`/`, `/login`, `/admin`, `/access/qr?token=demo`, all doctor and patient pages, dynamic patient/record routes),
  - `/api/health` via the Next.js proxy → 200,
  - `/api/auth/config` → 200 (`dev_login_enabled:true`, `google_oauth_enabled:false`, `groq_enabled:false`, `ai_mode:local_retrieval`),
  - `/api/auth/me` unauthenticated → 401,
  - `/api/admin/doctors` with wrong key → 401.
- Servers stopped; ports 3000/8000 confirmed closed.
- Not done: interactive browser E2E (no browser automation tooling available in the environment).

### Notes

- Checked the previously reported stray `{}` in `patient/onboarding/page.tsx`; grep found none and both typecheck and production build passed — treated as non-issue.
- Some unused imports may remain in pages; they are not errors under current TS config and do not affect the build.

## 2026-12-16 — Phase 1: Backend

### Delivered

- FastAPI + SQLAlchemy + Pydantic backend, SQLite default (PostgreSQL optional), 29 tables.
- Auth: env-gated dev login + Google OAuth, patient/doctor roles, httpOnly session cookie + bearer JWT, admin `X-Admin-Key`.
- Patient: onboarding, profile editing, family profiles (minors + guardian consent), dashboard, timeline, search/filter, manual records, upload → extraction → verification, document download/delete, prescriptions, labs/trends, activities, notifications, summary PDF, JSON export, account deletion.
- Prescriptions: doctor draft → edit → sign (signature must match doctor name) → signed MedicalRecord; revisions create a new version and mark the old one `revised`; PDF generation.
- Medications: from verified prescriptions with explicit schedule/confirmation, today's schedule, adherence tracking, status changes, adherence percentages.
- Doctor: onboarding, credential verification (pending lockout, reject/resubmit, reverify on edit), verification history, patients, records/labs/timeline/document download, consultations, notes, diagnoses → conditions, prescriptions, AI brief, appointments, notifications, invitations.
- Consent: per-profile grants (`full_records` / `specific_records`), expiry, revocation, audit log, invitations, QR sharing (random token, hashed at rest, expiry, max uses, verified-doctor redemption), unverified doctors blocked, cross-user isolation.
- AI: emergency triage (English + Urdu) with no generation, RAG over the owner's own data with citations, unverified extractions never treated as facts, doctor brief only under full consent, metadata-only `agent_runs`.
- OCR: PDF text layer via PyMuPDF; Tesseract when installed (not installed here → honest `ocr_unavailable`).

### Bugs found and fixed during Phase 1 testing

- Profile creation rolled back on dev-login / Google callback (added commit).
- Access-denied audit rows lost on rollback; `add_client_context` key mismatch.
- Prescription revision chain allowed reviving an old version (now 409 when a child draft exists).
- `view_profile` audit not committed in doctor overview.
- QR redeem route not mounted.
- Assistant intent routing (emergency terms, "doctor" stopword, last-lab/history/summary queries, unverified-prescription note, record keyword search).
- Prescription extraction ignored advice/notes lines.
- JSON export crashed on datetime values (now encoded).
- Emergency response missing `mode_note` / `intent`.

### Verification

```
python -m pytest backend/tests -q -p no:warnings
57 passed in 87.63s
```

Files: `test_foundation.py` (10), `test_records_ai.py` (10), `test_medications.py` (8), `test_doctor_sharing.py` (7), `test_units.py` (25), `test_ai_assistant.py` (5), `test_account_pdf.py` (5).

## Enhancement upgrade (2026-12-19)

### Added
- OCR pipeline: OpenCV preprocessing, dual OCR verification, confidence scoring, low-confidence vision fallback.
- Duplicate SHA-256 document detection with force override and pre-check endpoint.
- Pakistani prescription notation parser, numeric field confidence + source text persistence.
- Printed laboratory range validation, cached English/Urdu explanations, insights endpoint.
- Automatic missed-dose sweep (3-hour grace with created-time guard), `.ics` calendar export.
- Encrypted retrieval chunks, intent + SQL + BM25 search, conversation memory (6 turns).
- Multi-layer safety outcomes, Roman Urdu emergency detection, agent trace durations/endpoints.
- Gemini failover, MockLLM mode, multi-model task configuration, privacy-aware LLM logging.
- Magic-byte upload validation + 10 MB limit, brute-force lockout, 30-minute idle timeout, ZIP archive export with original files.
- Bilingual/Urdu summary PDF with shaping fallback, logo assets, grouped collapsible sidebar and 11 new functional patient pages.
- Idempotent startup migrations for new columns; new tables `lab_explanations`, `llm_logs`, `retrieval_chunks`.

### Bugs fixed during upgrade
- Insights endpoint `len(l)["results"]` precedence bug (`TypeError: 'int' object is not subscriptable`).
- Auto missed-dose sweep initially back-filled doses due before a schedule existed; fixed with a schedule-creation-time guard so newly created schedules are not immediately marked missed.
- Existing medication tests updated behavior remains compatible via the created-time guard.
- Removed Next metadataBase warning by setting production metadata base URL.

### Verification
```
python -m pytest backend/tests -q -p no:warnings
90 passed
npx tsc --noEmit        # clean
npm run build           # 41 routes
```
