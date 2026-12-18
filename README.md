# MediFact AI

A free, open-source-friendly, two-sided healthcare platform for patients and doctors in Pakistan. Patients keep their own and their family's medical records, prescriptions, medications, lab results, and health activities in one place; verified doctors can review shared records, document consultations, draft and sign prescriptions, and write AI-assisted summaries — all under explicit, revocable patient consent.

- **Frontend:** Next.js 15, React 19, TypeScript, Tailwind CSS (`frontend/`)
- **Backend:** FastAPI, SQLAlchemy 2, Pydantic v2, SQLite by default (PostgreSQL optional) (`backend/`)
- **No paid services required.** Groq AI, Google OAuth, Tesseract OCR, and SMTP are optional. Without them the app runs fully in deterministic / local-retrieval mode.

## Features

- **Patient portal:** onboarding, family profiles (including minors with guardian consent), upload → extraction → human verification, manual records, prescriptions, medications and schedules/adherence, lab reports and trends, timeline, health activities, AI health assistant, doctor-access consent management, QR sharing, audit log, summary PDF, data export, account deletion.
- **Doctor portal:** credential submission and verification workflow (admin-reviewed), verified-only patient access, patient workspace (records, documents, consultations, prescriptions, AI brief, summary PDF), appointment scheduling, patient invitations.
- **Consent & sharing:** per-profile grants (`full_records` / `specific_records`), expiry, revocation, invitation codes, short-lived single-use QR tokens (hash stored, never medical data), and an audit trail of every access.
- **AI with guardrails:** deterministic extraction and local retrieval always work; optional Groq enriches extraction/answers, and can read images or scanned PDFs directly with Groq vision when configured (Tesseract OCR remains the fallback). AI never overwrites verified data, emergency messages are escalated without generation, and every assistant answer cites the patient's own records.

## Repository layout

```text
MediFact/
├─ backend/                 FastAPI application, tests, requirements.txt, .env.example
│  ├─ app/                  config, database, models, schemas, security, routers/, services/
│  └─ tests/                pytest suite (57 tests)
├─ frontend/                Next.js app (src/app, src/components, src/lib)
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
- The SQLite database (`backend/medifact.db`) and private file storage (`backend/storage/`) are created automatically on startup.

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

Backend settings are read from `backend/.env` (see `backend/.env.example`): `DATABASE_URL`, `SECRET_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, `STORAGE_DIR`, `MAX_UPLOAD_MB`, `ALLOW_DEV_LOGIN`, `ADMIN_API_KEY`, rate limits, Google OAuth, Groq, Tesseract, SMTP. Full reference: [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) and [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md).

> **Production note:** change `SECRET_KEY` and `ADMIN_API_KEY`, set `ALLOW_DEV_LOGIN=false`, serve over HTTPS, and use a real database. The defaults are for local development only.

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
   - `GROQ_API_KEY` (optional)
   - `GROQ_MODEL=openai/gpt-oss-20b` and `GROQ_VISION_MODEL=qwen/qwen3.8-27b` (optional, override only if Groq changes model availability)
   - `ALLOW_DEV_LOGIN=false` once Google OAuth is configured. If Google OAuth is omitted, email sign-in is enabled by default for demo use; set `ALLOW_DEV_LOGIN=false` only after Google sign-in works.
3. Deploy.

If `FRONTEND_URL`, `CORS_ORIGINS`, or `GOOGLE_REDIRECT_URI` are omitted on Vercel, they default to the production deployment URL above. Google sign-in also requires adding the exact redirect URI `https://medifact-amber.vercel.app/api/auth/google/callback` to the OAuth client in Google Cloud Console.

> **Vercel storage note:** Vercel Functions only provide ephemeral local storage. On Vercel, if `DATABASE_URL` or `STORAGE_DIR` is omitted or relative, the backend falls back to `/tmp` so the service can start. SQLite (`backend/medifact.db`) and `STORAGE_DIR` do not persist across deployments or reliably across function instances. Use managed PostgreSQL for `DATABASE_URL`; uploaded documents require a persistent object-storage adapter, which is not included yet. `STORAGE_DIR=/tmp/medifact-storage` is suitable only for a demo. Groq vision reads images/scanned PDFs when `GROQ_API_KEY` is set; local Tesseract fallback requires a custom container image because the binary is not available in the default Python runtime.

> **Data note:** When `GROQ_API_KEY` is configured, extracted document text and rendered images/scanned PDF pages are sent to Groq for AI extraction; assistant questions and the minimum retrieved record context are also sent to Groq. Without a Groq key, processing stays local. Review Groq's data-handling terms before using it with real patient data.

## Tests & checks

```powershell
# Backend (from repo root; ~120s)
python -m pytest backend/tests -q -p no:warnings

# Frontend
cd frontend
npx tsc --noEmit
npm run build
```

Latest results: **57 backend tests passed**; frontend typecheck clean and production build succeeded. Details: [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

## Documentation

| Document | Contents |
| --- | --- |
| [docs/README.md](docs/README.md) | Documentation index |
| [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md) | System design, layers, request/data flows |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | All 29 tables, keys, constraints, indexes |
| [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md) | Every endpoint grouped by router |
| [docs/SECURITY.md](docs/SECURITY.md) | Auth, authorization, consent, storage, hardening checklist |
| [docs/AI_SAFETY.md](docs/AI_SAFETY.md) | Extraction, triage, RAG citations, PHI minimization |
| [docs/DEVELOPMENT_LOG.md](docs/DEVELOPMENT_LOG.md) | Chronological build history and bugs fixed |
| [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) | Test suite, frontend checks, smoke tests |
| [docs/PROJECT_STATE.md](docs/PROJECT_STATE.md) | What is complete, limitations, next steps |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Common failures and fixes |

## Known limitations (honest)

- **Image/scanned-PDF reading** uses Groq vision when `GROQ_API_KEY` is set. Without a Groq key, Tesseract must be installed on the host; it is not installed in this environment, so those uploads are stored for manual entry. PDFs with a text layer always work via PyMuPDF.
- **PostgreSQL** is supported by the code and driver but the local environment uses SQLite.
- **Google OAuth** and **Groq** are unconfigured locally; dev login and deterministic/local-retrieval AI mode are used instead. Google sign-in does not yet carry the `next` redirect parameter. On Vercel without Google OAuth, email sign-in is enabled for demo access and must be replaced with Google OAuth before public production use.
- **Not a medical device.** MediFact AI is a record-management and decision-support aid. It does not diagnose, prescribe, or replace professional medical advice.

---

&copy; 2026 MediFact. All rights reserved.
