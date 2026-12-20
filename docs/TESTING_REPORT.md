# Testing Report

Latest verification: **2026-12-18** — backend suite rerun after documentation (`57 passed in 145.02s`); frontend typecheck and production build rerun after responsive/mobile hardening (`tsc --noEmit` clean, `next build` succeeded in 27.6s, 30/30 static pages). Environment: Windows, Python 3.13.14, Node v24.14.1.

## 1. Backend test suite (pytest)

Command (run from the repository root):

```powershell
python -m pytest backend/tests -q -p no:warnings
```

**Result: 57 passed** — latest rerun (2026-12-18) `145.02s` (2:25); first full run (Phase 1) `87.63s`. Runtime varies with machine load and Windows file caching; allow 1–2.5 minutes.

| File | Tests | What it covers |
| --- | --- | --- |
| `test_foundation.py` | 10 | Auth config, dev login (patient/doctor), `/me`, role guards, onboarding, profile updates, cross-user isolation, health endpoint, admin key enforcement |
| `test_records_ai.py` | 10 | Upload flow, deterministic extraction, extraction never auto-verifies, category validation on verify, manual records, edit/soft-delete, document download, OCR-unavailable honesty |
| `test_medications.py` | 8 | Creating medications from verified prescriptions only, explicit schedule/confirmation rules, today's schedule, adherence upsert and percentages, status transitions, deletion |
| `test_doctor_sharing.py` | 7 | Doctor onboarding/verification gate, manual grants, `specific_records` vs `full_records`, expiry/revocation, audit trail, invitations, QR create/redeem/limits, doctor patients/records/consultations, AI brief gating, prescriptions draft/sign/revise/PDF |
| `test_units.py` | 25 | Pure-function checks: extractors (prescription notes, labs, dates, normalization), schedule slot math, adherence rollups, emergency detection (English/Urdu), token hashing, OCR status, formatting/PDF helpers, export encoding |
| `test_ai_assistant.py` | 5 | Emergency escalation with no generation + mode metadata, RAG answers with citations from owner data, unverified-prescription handling, intent routing, deterministic mode |
| `test_account_pdf.py` | 5 | Summary PDF generation and section selection, JSON export encoding, activities CRUD/summary, notifications, account deletion cascade/file cleanup |
| `conftest.py` | — | Fixtures: isolated test DB, TestClient, auth helpers, synthetic patient/doctor factories |

Test collection check:

```
python -m pytest backend/tests --collect-only -q -p no:warnings
57 tests collected in 0.48s
```

Notes:
- Tests use a synthetic database and never call Groq, Google, or SMTP (no keys required).
- Tesseract is not installed; tests assert the system reports OCR unavailability honestly rather than faking OCR.
- The pytest cache (`.pytest_cache`) and local `backend/medifact.db` are development artifacts.

## 2. Frontend checks

Run from `frontend/`.

### TypeScript

```powershell
npx tsc --noEmit
```

Result: passed with no diagnostics (strict mode); last rerun after the responsive/mobile hardening edits.

### Production build

```powershell
npm run build
```

Result: `✓ Compiled successfully in 27.6s`; 30/30 static pages generated plus the dynamic `/doctor/patients/[id]` and `/patient/records/[id]` routes. Build includes `/`, `/login`, `/admin`, `/access/qr`, all patient routes (overview, records, upload, record detail, prescriptions, medications, labs, timeline, assistant, activities, family, doctor-access, settings, onboarding), and all doctor routes (overview, profile, patients, patient workspace, consultations, prescriptions, invitations, appointments).

### Responsive/mobile audit (static)

- Audited every page and shared component for fixed widths, multi-column grids, tables/charts inside grid columns, and modal/drawer behavior at mobile and laptop widths.
- Fixed horizontal-overflow risks by adding `min-w-0` to `Card`, `StatCard`, and multi-column grid children so wide tables/charts scroll inside their `overflow-x-auto` wrappers; all tables are wrapped and `table.data-table` has `min-width: 560px`.
- Sidebar/drawer and modal now support body scroll lock, Escape/backdrop close, dialog ARIA, and dynamic-viewport max heights; sidebar profile card links to profile/settings and shows the patient/doctor code; mobile header shortens the tagline.
- Assistant puts chat before conversations on mobile with bounded heights and wrapping text; doctor prescriptions show the selected detail above the list on mobile and scroll it into view.
- Global CSS sets a 16px minimum font size for mobile inputs to avoid iOS zoom.
- This was a static code audit plus typecheck/build; no real device, emulator, or browser-driven layout measurement was run.

## 3. Runtime HTTP smoke tests

Backend: `uvicorn app.main:app --host 127.0.0.1 --port 8000` (from `backend/`). Frontend: `npm run start` on port 3000 after the production build.

| Check | Result |
| --- | --- |
| 27 application routes requested through `http://127.0.0.1:3000` (landing, login, admin, access/qr, all patient and doctor pages, dynamic `/patient/records/[id]`, `/doctor/patients/[id]`, etc.) | all returned **HTTP 200** |
| `GET http://127.0.0.1:3000/api/health` (Next.js rewrite → backend) | 200, `{status:"ok", service:"medifact-ai", ...}` |
| `GET /api/auth/config` | 200 — `dev_login_enabled: true`, `google_oauth_enabled: false`, `groq_enabled: false`, `ai_mode: "local_retrieval"`, OCR reports Tesseract unavailable / PDF text supported |
| `GET /api/auth/me` without session | 401 |
| `GET /api/admin/doctors` with wrong `X-Admin-Key` | 401 |
| Recheck after responsive/QR edits: 26 sampled page routes (landing, login, admin, QR, all patient pages, record detail, all doctor pages, patient workspace, prescriptions `?id=`) | all **HTTP 200** |
| Recheck: `POST /api/access/qr/redeem` without auth via proxy | **401** (route mounted; auth required) |
| Recheck: `POST /api/doctor/qr/redeem` via proxy | **404** (old wrong path, confirming the frontend fix was necessary) |
| Ports after shutdown | 3000 and 8000 confirmed closed |

These are page/status checks only (server-rendered shells + unauthenticated API gates). They do not exercise client-side interactions.

## 4. What was NOT verified

- **Interactive browser E2E** — no browser automation tool (Playwright/Selenium) is available in this environment. Login flows, clicks, forms, uploads, downloads, and QR redemption were not driven through a real browser.
- **Authenticated end-to-end API flows via HTTP** — covered by the pytest suite against the FastAPI app in-process, not by the smoke script over the network.
- **OCR of images** — impossible here because the Tesseract binary is not installed. PDF text-layer extraction is covered in unit tests.
- **Google OAuth** — not configured locally (no client id/secret); only the disabled-state reporting is checked.
- **Groq mode** — no API key; tests force deterministic/local-retrieval behavior and fallback paths.
- **PostgreSQL** — the driver is installed, but the environment ran SQLite only.
- **Load/performance testing** — not performed.
- **Real-device / emulator responsive rendering** — the mobile/laptop audit was static (code review + typecheck/build), not measured in a browser at specific viewport sizes.

## 5. How to reproduce

```powershell
# 1. Backend tests (from repo root)
python -m pytest backend/tests -q -p no:warnings

# 2. Frontend static checks (from frontend/)
npx tsc --noEmit
npm run build

# 3. Manual runtime check
# terminal A
cd backend; uvicorn app.main:app --port 8000
# terminal B
cd frontend; npm run start
# then visit http://localhost:3000 and http://localhost:8000/docs
```

For manual functional testing in development:

1. Open `/login`, use dev login as a patient, complete onboarding, upload a PDF with a text layer, verify the extracted record, add a medication schedule, and check dashboard/timeline/labs.
2. In another browser profile/incognito, dev-login as a doctor, complete `/doctor/profile`, approve the doctor with `X-Admin-Key` via `/admin` or the admin API, then sign in again (or refresh) to unlock the workspace.
3. From the patient, grant access (or generate a QR and redeem it on `/access/qr` as the verified doctor). Exercise records view, consultation creation/finalize, prescription draft → sign → PDF, revise, AI brief, and access revocation.
4. Test `/api/ai/assistant` with an emergency phrase to confirm the escalation response has no generated content.

## 6. Open testing gaps / recommended next tests

- Browser E2E covering the `login?next=` redirect, QR redemption once-only semantics in the UI, and prescription signing/revising.
- Tests that run against PostgreSQL.
- Optional-provider integration tests with mocked Groq responses (success, timeout, malformed JSON) beyond current unit-level fallbacks.
- Accessibility and responsive layout checks in a real browser (including sidebar drawer/modal focus handling and overflow at 360px/768px/1024px/1440px).
- Security scanning (`pip-audit`, `npm audit`) and upload fuzzing.

## 7. Enhancement upgrade verification (2026-12-19)

Latest verification: **90 backend tests passed** (`python -m pytest backend/tests -q -p no:warnings`), frontend `npx tsc --noEmit` clean, and `npm run build` succeeded with **41 routes**.

### New test files
| File | Tests | Coverage |
| --- | --- | --- |
| `test_enhancements.py` | 29 | Duplicate SHA-256 detection + force override; OpenCV preprocessing + dual OCR + vision fallback; Pakistani notation (`1+0+1`, BD/TDS/SOS/HS, `5/7`, `1/52`) + field confidence/source text persisted; auto missed-dose detection + 3-hour grace; calendar `.ics`; printed lab range validation; EN/UR explanation cache; intent + SQL + BM25 retrieval with encrypted chunks at rest; 6-turn conversation memory; multi-layer safety outcomes; Roman Urdu emergency + 1122; LLM metadata logging + Groq→Gemini failover + MockLLM + task model config; magic-byte validation + 10 MB limit; brute-force lockout + idle timeout; ZIP export with originals; agent trace/durations; English/Urdu/bilingual PDFs; complete patient workflow E2E. |
| `test_frontend_routes.py` | 4 | Every sidebar href resolves to an existing non-placeholder page; role-separated patient/doctor navigation; section groups; logo assets + metadata; new feature pages reference real backend APIs; existing pages integrate lab explanations, range status, duplicate upload handling, MockLLM/safety trace and missed doses. |
| Existing suites | 57 | Retained and passing; tests updated only where the new automatic missed-dose rule is intentionally time-dependent (existing medication tests still pass via the rule that schedules created after a dose was due are never auto-missed). |

### Frontend verification
- `npx tsc --noEmit`: clean.
- `npm run build`: compiled 41 routes (all new patient pages, existing patient/doctor/admin pages) successfully.
- Automated route coverage checks that no sidebar navigation link points to a missing/empty page.

### Known testing limitations
- No live Groq/Gemini key is used in tests; provider failover, token logging and MockLLM are tested with deterministic monkeypatched providers. Dual OCR/vision fallback is tested with simulated OCR/vision outputs because Tesseract is not installed locally.
- No real-browser Playwright/Cypress suite is included; page shells and client code are covered by typecheck, production build and static/route integration tests plus backend E2E workflow tests.

## 8. HCI polish, demo data & demo video (2026-12-20)

Branch `feature/hci-demo-video`.

### Backend
- `cd backend && pytest -q` → **89 passed, 2 failed**. The new `tests/test_seed_demo.py` passes (seed counts, verified + pending doctors, exactly one pending upload, grant statuses active/expired/revoked, idempotent re-seed, `--reset` leaves non-demo users untouched).
- The 2 failures also fail on a clean `main` checkout of this machine (baseline: 88 passed, 2 failed) and are not caused by this branch:
  - `test_enhancements.py::test_automatic_missed_dose_detection_after_three_hours`: depends on the time of day because schedule times are interpreted as UTC by the missed-dose sweep.
  - `test_enhancements.py::test_bilingual_and_urdu_summary_pdf`: asserts a "Safety disclaimer" string that depends on the host's Urdu font discovery.

### Frontend
- `npx tsc --noEmit`: clean. `npm run build`: succeeded, 41 routes.

### Real-browser UI checks (Playwright, `cd demo_video && npx playwright test`)
Runs against the production build with seeded demo data for every route and role (patient, doctor, pending doctor, admin, onboarding).

| Suite | Before fixes | After fixes |
|---|---|---|
| `a11y.spec.ts`: axe WCAG 2.0/2.1/2.2 A+AA, no serious/critical at 1440 and 390 px | 4 pass / 72 fail | **76 / 76 pass** |
| `layout.spec.ts`: no horizontal scroll, no overflowing elements, targets ≥ 40 px at 390 px | 77 pass / 37 fail | **114 / 114 pass** |
| `coverage.spec.ts`: every route appears in a demo scene | n/a | **pass** (40 routes, `/auth/callback` exempt) |

Most common axe findings before the fixes: label-content-name-mismatch (66), color-contrast (60), scrollable-region-focusable (9), select-name (6), definition-list (2). Layout exceptions (logged in the spec): native checkboxes (their label row is the 44 px target) and footer text links. Full audit: `docs/HCI_AUDIT.md`.

### Demo video QA
`npm run demo:qa` writes `demo_video/out/qa_report.md` (not committed). Results of the final run:

| Check | Result |
|---|---|
| Scenes recorded | 26/26 (no retries needed on the final run) |
| Route coverage | all 40 routes shown; `/auth/callback` exempt (OAuth redirect) |
| Frames (midpoint + end of every scene) | none blank; no spinner, error or 404 text; every scene's expected text present |
| Audio | every narration fits its scene; −16.4 LUFS (target −16), true peak −1.3 dBTP; no silence > 4 s outside the title/closing cards |
| Full walkthrough | 8.39 min (target 8–10) |
| Highlights | 2.61 min (target 2.5–3), scenes B2, C1, C2, C5, C6, C8, C12, C13, D3, D4, F1 |
| AI mode during capture | `local_retrieval`: no Groq/Gemini key, deterministic local answers |
| Voice | Kokoro `am_michael` (male), about 140 wpm |

The contact sheet and key end frames (verified record, cited assistant answer, signed prescription, approved doctor) and the burned-in subtitles were also reviewed by eye. Fixes made after review: removed a false "not found" error match on landing-page copy, capped silent padding after narration, resized subtitles (41 px, navy box), and corrected one narration line to match the on-screen action.

`npx playwright test` total on the final build: **191 passed** (76 a11y + 114 layout + 1 coverage).
