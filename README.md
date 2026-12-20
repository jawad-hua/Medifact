# MediFact AI

A free, open-source-friendly, two-sided healthcare platform for patients and doctors in Pakistan. Patients keep their own and their family's medical records, prescriptions, medications, lab results, and health activities in one place; verified doctors can review shared records, document consultations, draft and sign prescriptions, and write AI-assisted summaries — all under explicit, revocable patient consent.

- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS (`frontend/`)
- **Backend:** FastAPI, SQLAlchemy 2, Pydantic v2, SQLite by default (PostgreSQL optional) (`backend/`)
- **No paid services required.** Groq AI, Gemini backup, Google OAuth, Tesseract OCR, and SMTP are optional. Without them the app runs fully in deterministic / local-retrieval mode. An explicitly labelled **MockLLM** development mode is available with `AI_MODE=mock`.

## Features

### Patient portal
- Dashboard, health timeline, AI health assistant, family profiles (including minors with guardian consent).
- Upload → integrity validation (JPEG/PNG/PDF magic bytes, 10 MB limit) → duplicate detection (SHA-256) → extraction → **human verification**, manual records, record detail, search, export, delete.
- **OCR intelligence:** OpenCV preprocessing (grayscale, resize, denoise, deskew, adaptive threshold), dual OCR verification (original vs processed), confidence scores, and low-confidence (<55%) vision fallback using the configured vision model.
- **Pakistani prescription parsing:** `1+0+1`, BD, TDS, SOS, HS, `5/7`, `1/52`, `1/12` and Roman Urdu/Urdu local instructions; numeric field-level confidence and original source text persisted with verified prescription items.
- **Laboratory intelligence:** printed numerical range validation (computed status only from the printed range), cached English/Urdu test explanations, trends, and insights.
- **Medication management:** schedules only from verified prescription instructions or manual entries with explicit times, automatic missed-dose detection 3 hours after scheduled time, adherence history, and downloadable `.ics` calendar export.
- **AI safety:** multi-layer pass/warn/block/emergency verification, English/Urdu/Roman Urdu emergency detection with Rescue 1122 guidance, grounded answers with citations, and conversation memory across the previous six turns.
- **Privacy & security:** encrypted retrieval chunks, privacy-aware LLM metadata logging (no patient text), brute-force lockout (5 attempts / 5 minutes), 30-minute idle session timeout, complete data portability (JSON + ZIP with original files), and secure account deletion.
- **Professional navigation:** grouped, responsive, collapsible sidebar with role-appropriate patient and doctor menus and MediFact AI logo branding.

### Doctor portal
- Credential submission and verification workflow (admin-reviewed), verified-only patient access, patient workspace (records, documents, consultations, prescriptions, AI brief, English/Urdu/bilingual summary PDF), appointment scheduling, patient invitations.

### Consent & sharing
- Per-profile grants (`full_records` / `specific_records`), expiry, revocation, invitation codes, short-lived single-use QR tokens (hash stored, never medical data), and an audit trail of every access.

### AI with guardrails and failover
- Deterministic extraction and local retrieval always work.
- Multi-provider failover: **Groq → Gemini → deterministic fallback**, with separate reasoning, fast-response and vision models per provider.
- **MockLLM** development mode (`AI_MODE=mock`) is clearly labelled in the UI and API; it never presents demo output as real AI.
- AI never overwrites verified data; original documents are preserved; extraction requires human verification; assistant answers cite the patient's own records.

## Repository layout

```text
MediFact/
├─ backend/                 FastAPI application, tests, requirements.txt, .env.example
│  ├─ app/                  config, database, migrations, models, schemas, security, routers/, services/
│  └─ tests/                pytest suite (90 tests including frontend route coverage)
├─ frontend/                Next.js app (src/app, src/components, src/lib, public/ logo assets)
├─ Logo/                    original MediFact AI logo source
├─ docs/                    architecture, schema, API, security, AI safety, testing, troubleshooting
├─ report.md                living progress report
└─ README.md
```

## Getting started

```powershell
git clone https://github.com/jawad-hua/Medifact.git
cd Medifact
```

### 1. Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
Copy-Item .env.example .env     # review and edit values
uvicorn app.main:app --reload --port 8000
```

- API root: http://localhost:8000 — interactive docs at http://localhost:8000/docs
- Health check: http://localhost:8000/api/health
- The database (`backend/medifact.db`), additive migrations, and private file storage (`backend/storage/`) are created/updated automatically on startup.

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

- Open http://localhost:3000. Next.js rewrites `/api/*` to `http://localhost:8000/api/*` (override with `BACKEND_URL` at build/run time).
- In development the login page offers **dev login** (patient or doctor) and **Google sign-in** when OAuth is configured.

### 3. First doctor verification (development)

1. Sign in at `/login` as a doctor via dev login, complete onboarding at `/doctor/profile`. The account is `pending`.
2. Approve it with the admin API using the `X-Admin-Key` header (`ADMIN_API_KEY`, default `dev-admin-key`):

```powershell
Invoke-RestMethod -Method Get "http://localhost:8000/api/admin/doctors?status=pending" -Headers @{ "X-Admin-Key" = "dev-admin-key" }
# POST /api/admin/doctors/{doctor_id}/review with body {"status":"verified"} and the same header
```

3. Or open the standalone admin console at http://localhost:3000/admin and enter the admin key.

## Configuration

Backend settings are read from `backend/.env` (see `backend/.env.example`): `DATABASE_URL`, `SECRET_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, `STORAGE_DIR`, `MAX_UPLOAD_MB=10`, `IDLE_TIMEOUT_MINUTES=30`, `MAX_FAILED_LOGIN_ATTEMPTS=5`, `LOCKOUT_MINUTES=5`, `MISSED_DOSE_GRACE_HOURS=3`, `OCR_MIN_CONFIDENCE=0.55`, rate limits, Google OAuth, Groq, Gemini, `AI_MODE=auto|mock`, Tesseract, SMTP. Full reference: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) and [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md).

AI provider variables:
- `AI_MODE=auto` (default): Groq → Gemini failover → deterministic offline mode.
- `AI_MODE=mock`: clearly labelled MockLLM development/demo mode.
- `GROQ_API_KEY`, `GROQ_REASONING_MODEL`, `GROQ_FAST_MODEL`, `GROQ_VISION_MODEL`
- `GEMINI_API_KEY`, `GEMINI_REASONING_MODEL`, `GEMINI_FAST_MODEL`, `GEMINI_VISION_MODEL`

> **Production note:** change `SECRET_KEY` and `ADMIN_API_KEY`, set `ALLOW_DEV_LOGIN=false`, serve over HTTPS, and use a real database. The defaults are for local development only. Changing `SECRET_KEY` invalidates encrypted retrieval chunks; they are rebuilt automatically on the next search/assistant request.

## Deploy on Vercel

Live deployment: <https://medifact-amber.vercel.app>

The repository includes `vercel.json` for [Vercel Services](https://vercel.com/docs/services). It deploys two services in one project:

- `backend/` as FastAPI (`app.main:app`)
- `frontend/` as Next.js

Public `/api` and `/api/*` requests are routed directly to FastAPI; every other request goes to Next.js. The browser calls the API on the same origin, so no frontend-to-backend service binding is required.

1. Import the repository at [vercel.com/new](https://vercel.com/new) and keep the project root at the repository root.
2. Add the backend environment variables in **Project Settings -> Environment Variables**:
   - `DATABASE_URL` - a managed PostgreSQL URL, for example `postgresql+psycopg://user:password@host:5432/medifact`
   - `SECRET_KEY` - a long random value
   - `ADMIN_API_KEY` - a strong admin key
   - `FRONTEND_URL=https://medifact-amber.vercel.app`
   - `CORS_ORIGINS=https://medifact-amber.vercel.app`
   - `STORAGE_DIR=/tmp/medifact-storage`
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI=https://medifact-amber.vercel.app/api/auth/google/callback` (optional, for Google sign-in)
   - `GROQ_API_KEY`, `GEMINI_API_KEY` (optional) and the optional per-task model overrides above
   - `ALLOW_DEV_LOGIN=false` once Google OAuth is configured. If Google OAuth is omitted, email sign-in is enabled by default for demo use; set `ALLOW_DEV_LOGIN=false` only after Google sign-in works.
3. Deploy.

> **Vercel storage note:** Vercel Functions only provide ephemeral local storage. On Vercel, if `DATABASE_URL` or `STORAGE_DIR` is omitted or relative, the backend falls back to `/tmp` so the service can start. SQLite (`backend/medifact.db`) and `STORAGE_DIR` do not persist across deployments or reliably across function instances. Use managed PostgreSQL for `DATABASE_URL`; uploaded documents require a persistent object-storage adapter, which is not included yet. `STORAGE_DIR=/tmp/medifact-storage` is suitable only for a demo. Local Tesseract fallback requires a custom container image because the binary is not available in the default Python runtime; OpenCV preprocessing and Groq/Gemini vision fallback work without it.

> **Data note:** When a Groq or Gemini key is configured, extracted document text and rendered images/scanned PDF pages are sent to the configured provider for extraction; assistant questions and the minimum retrieved record context are also sent to the provider. Without a key, processing stays local. Review the provider's data-handling terms before using it with real patient data.

## Demo data

A complete, **fully synthetic** patient story for demos and screenshots (fictional people, clinics, labs and PMDC numbers; every generated document is stamped "Synthetic demo document").

```bash
cd backend && source .venv/bin/activate
python -m scripts.seed_demo --reset        # deletes and re-creates the demo accounts only
python -m scripts.seed_demo --reset-only   # just remove them
```

| Account (dev login) | Role |
|---|---|
| `ayesha.demo@medifact.example` | Patient Ayesha Khan, 47 (with family profile: father Bilal Ahmed, 74) |
| `dr.imran.demo@medifact.example` | Verified doctor Dr. Imran Siddiqui, `PMDC-00000-X` |
| `dr.sana.demo@medifact.example` | Doctor awaiting verification, Dr. Sana Rehman |
| `new.patient.demo@medifact.example` | New patient (onboarding) |

Sign in at `/login` with developer login (`ALLOW_DEV_LOGIN=true` in `backend/.env`). The script goes through the real API, so OCR, extraction, encryption and audit logging all run; it prints a summary and writes `demo_video/out/seed_state.json`. It needs no AI key (local deterministic mode).

## Demo video

A narrated walkthrough (8–10 min) and a highlights cut (~3 min) are generated automatically. Videos are **not committed**; build them locally:

```bash
cd demo_video
npm install && npx playwright install chromium
npm run demo:video     # seed → start servers → record → male AI voice → render → QA
```

Outputs in `demo_video/out/`: `medifact_full_walkthrough.mp4`, `medifact_highlights.mp4`, `_subtitled` versions with burned-in captions, `.srt` files, `narration_script.md`, `contact_sheet.png` and `qa_report.md`. Scenes and narration live in `demo_video/scenes.yaml`; individual steps: `npm run demo:record | demo:tts | demo:render | demo:qa`. The voice is Kokoro (`am_michael`, local, free); set `TTS_ENGINE=edge` or `TTS_ENGINE=elevenlabs` (with `ELEVENLABS_API_KEY`) to switch. ffmpeg is bundled through `ffmpeg-static`. UI checks: `npx playwright test` (axe accessibility, mobile layout, route coverage).

## Tests & checks

```powershell
# Backend (from repo root; ~3 minutes)
python -m pytest backend/tests -q -p no:warnings

# Frontend
cd frontend
npx tsc --noEmit
npm run build
```

Latest results: **90 backend tests passed** (including 29 enhancement tests, 4 frontend route/brand coverage tests); frontend typecheck clean and production build succeeded (41 pages). Details: [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

## Documentation

| Document | Contents |
| --- | --- |
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | System design, layers, request/data flows, AI provider failover |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | All 33 tables, keys, constraints, migrations |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Every endpoint grouped by router |
| [docs/SECURITY.md](docs/SECURITY.md) | Auth, lockout, idle timeout, encryption, consent, portability |
| [docs/AI_SAFETY.md](docs/AI_SAFETY.md) | Extraction, OCR, multi-layer safety, emergency triage, RAG citations, PHI minimization |
| [docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md) | Chronological build history and bugs fixed |
| [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) | Test suite, frontend checks, coverage of all 25 enhancements |
| [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md) | What is complete, limitations, next steps |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common failures and fixes |

## Known limitations (honest)

- **Image/scanned-PDF reading:** local Tesseract must be installed on the host for dual OCR; when unavailable, configured vision models (Groq/Gemini) read images/scanned PDFs, or the upload is stored for manual entry. PDF text layers always work via PyMuPDF. Image preprocessing uses OpenCV when installed (`pip install -r backend/requirements-ocr.txt`) and automatically falls back to a lightweight Pillow implementation otherwise; OpenCV is kept out of the base `requirements.txt` to stay within Vercel's 500 MB serverless bundle limit.
- **Urdu PDF shaping:** uses `arabic-reshaper`/`python-bidi` when installed, with a built-in Unicode presentation-forms fallback and a discovered Arabic-capable TTF font (Arial/Tahoma/Noto/DejaVu). If no suitable font exists on the host, Urdu text may not render correctly.
- **Migrations:** additive schema migrations run idempotently at startup via `app/migrations.py`; Alembic versions are not checked in yet.
- **PostgreSQL:** supported by the code and driver but the local environment uses SQLite.
- **Google OAuth** and live AI keys are unconfigured locally; dev login and deterministic/local-retrieval AI mode are used instead. On Vercel without Google OAuth, email sign-in is enabled for demo access and must be replaced with Google OAuth before public production use.
- **Browser automation:** end-to-end workflows, individual pages, encryption, OCR helpers, agents, safety and PDFs are covered by the automated pytest suite and production build; a real-browser Playwright suite is not included.
- **Not a medical device.** MediFact AI is a record-management and decision-support aid. It does not diagnose, prescribe, or replace professional medical advice.

---

&copy; 2026 MediFact. All rights reserved.
