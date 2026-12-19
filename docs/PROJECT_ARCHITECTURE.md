# Project Architecture

## 1. Purpose and scope

MediFact AI is a two-sided healthcare records platform for Pakistan:

- **Patients** (account owners) manage their own and their family's medical history. Every uploaded document is processed into a *suggested* extraction which the patient must verify before it becomes trusted data.
- **Verified doctors** access patients only through explicit, revocable consent (manual grant, invitation acceptance, or short-lived QR token) and use the workspace to document consultations, draft/sign prescriptions, and generate summaries.
- **The platform** never diagnoses or prescribes autonomously. AI is optional enrichment with deterministic fallbacks and human verification gates.

## 2. System context

```
┌────────────────────────────┐        /api/* (rewritten)        ┌─────────────────────────────┐
│  Browser                   │ ───────────────────────────────▶ │  Next.js 15 (port 3000)      │
│  patient / doctor / admin  │                                   │  App Router + React 19       │
└────────────────────────────┘ ◀─────────────────────────────── │  src/app, src/components     │
                                                                └──────────────┬──────────────┘
                                                                               │ proxy /api/* → BACKEND_URL
                                                                               ▼
┌──────────────────────────────────────────────────────────────────────────────────────────────┐
│  FastAPI (port 8000)  backend/app/main.py                                                     │
│  CORSMiddleware → rate-limit middleware → routers → services → SQLAlchemy → SQLite/PostgreSQL │
│                                                                                               │
│  Optional external: Google OAuth (auth code), Groq API (LLM), Tesseract binary (OCR), SMTP    │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
        │                                        │
        ▼                                        ▼
  backend/medifact.db (SQLite)          backend/storage/ (private uploaded files)
```

## 3. Backend structure

```
backend/app/
├─ main.py            FastAPI app, CORS, in-memory rate limiter, startup init, router mounting
├─ config.py          .env loader + Settings (DB URL, storage, auth, AI, OCR, SMTP, limits)
├─ database.py        engine/session/Base, get_db dependency, init_db (create_all)
├─ models.py          29 SQLAlchemy models and status constants
├─ schemas.py         Pydantic request/response models
├─ security.py        JWT (HS256), httpOnly cookie, role dependencies, opaque token hashing
├─ routers/
│  ├─ auth.py         config, dev login, Google OAuth, logout, /me
│  ├─ patient.py      profile, onboarding, records, prescriptions, timeline, labs, activities,
│  │                  family, invitations, notifications, summary PDF, export, account deletion
│  ├─ medications.py  medication list, today's schedule, from-prescription, manual, status,
│  │                  adherence
│  ├─ doctor.py       onboarding/verification, dashboard, patients & records, consultations,
│  │                  prescriptions (draft/sign/revise/PDF), AI brief, appointments, invitations
│  ├─ access.py       patient grants, QR creation/list/revoke, audit; doctor QR redeem
│  ├─ ai.py           assistant conversations/messages, agent status
│  └─ admin.py        doctor review queue and decision (X-Admin-Key)
└─ services/
   ├─ access.py       consent resolution helpers (active grants, scope checks)
   ├─ agents.py       extraction, triage/safety, RAG assistant, doctor brief orchestration
   ├─ audit.py        audit-log and notification helpers
   ├─ codes.py        human-readable patient/doctor codes
   ├─ extractors.py   deterministic parsers + normalization (prescriptions, labs, dates, meds)
   ├─ medications.py  schedule slots/times, confirmation rules, adherence calculations
   ├─ ocr.py          PDF text layer (PyMuPDF), Tesseract bridge, honest status
   ├─ patient_data.py record data assembly for dashboards/briefs/timeline
   ├─ pdf.py          ReportLab PDFs (prescriptions, patient summary)
   ├─ qr.py           QR PNG data URI generation
   └─ storage.py      private file persistence, checksums, path safety, deletion
```

### Router mounting

`main.py` includes `auth.router`, `patient.router`, `medications.router`, `doctor.router`, `access.router`, `access.doctor_router`, `ai.router`, `admin.router`, and `doctor.public_router_alt`.

Prefixes:

| Router | Prefix |
| --- | --- |
| auth | `/api/auth` |
| patient | `/api/patient` |
| medications | `/api/medications` |
| doctor | `/api/doctor` |
| access (patient) | `/api/patient/access` |
| access (doctor QR) | `/api/access` |
| ai | `/api/ai` |
| admin | `/api/admin` |
| prescription PDF (`public_router_alt`) | `/api/prescriptions` |

Note: `access.router` shares the `/api/patient` prefix without conflicting with `patient.router` because the sub-paths differ (`/access/...`).

### Cross-cutting middleware and startup

- **CORS:** configured origins from `CORS_ORIGINS` (default `FRONTEND_URL`), credentials allowed.
- **Rate limiting:** per-client-IP sliding 60-second window over `/api/*`; defaults 600 req/min (`RATE_LIMIT_ENABLED`, `RATE_LIMIT_PER_MINUTE`); returns HTTP 429 with `Retry-After: 60`. In-memory and per-process — see SECURITY.md.
- **Startup:** `init_db()` creates tables (`Base.metadata.create_all`) and ensures the storage directory exists.
- **Health:** `GET /api/health` reports service name, Groq configuration state, and storage path.

## 4. Authentication and session model

1. Login succeeds through `POST /api/auth/dev-login` (only when `ALLOW_DEV_LOGIN=true`) or Google OAuth (`/api/auth/google/start` → callback).
2. The backend issues a JWT (`HS256`, `SECRET_KEY`, expiry `ACCESS_TOKEN_EXPIRE_MINUTES`, default 7 days) and sets it as the **httpOnly, SameSite=Lax** cookie `medifact_session` (`Secure` when `FRONTEND_URL` starts with `https://`). The JSON response also contains `access_token`; clients may send `Authorization: Bearer <token>`.
3. `security.get_current_user` reads the cookie first and falls back to the bearer header. Role dependencies: `require_patient`, `require_doctor`, `require_admin`.
4. Every user gets a profile row created on first login (`patient_profiles` or `doctor_profiles`) with a human-readable code (`patient_code` / `doctor_code`).
5. Admin endpoints do not use the JWT role at all: they require the `X-Admin-Key` header matching `ADMIN_API_KEY`. The `/admin` page is therefore usable without a session.
6. Google OAuth uses a signed `state` JWT carrying the intended role, verified on callback.

## 5. Authorization and consent model

- **Ownership:** every patient-owned row carries `owner_user_id` (the account holder). Family data is partitioned additionally by `family_profile_id` (nullable = the holder themselves). All patient queries filter by `owner_user_id`; family ids are validated to belong to the holder.
- **Doctor access:** `access_permissions` grants a doctor access to one owner profile with:
  - `scope = full_records` (all non-deleted records of that profile) or `specific_records` (explicit `record_ids`, validated to belong to the same profile),
  - optional `expires_at`, mandatory-status lifecycle (`active` / `revoked` / `expired`),
  - provenance `granted_via` (`manual` / `invitation` / `qr`),
  - one active grant per (owner, family profile, doctor) pair; re-granting updates the existing row.
- **Effective scope helpers** in `services/access.py` and router-level checks resolve whether a doctor can list records, view a record, download documents, or generate full-scope outputs (AI brief, summary PDF).
- **Revocation/expiry** takes effect immediately on the next request because every doctor endpoint re-validates the grant rather than caching it.
- **QR tokens:** `qr_access_tokens` stores only a SHA-256 hash of a 24-byte random token plus a 6-character prefix for display. Creation binds scope/records/profile, expiry, `max_uses`, and permission duration. Redemption requires a *verified* doctor, increments `used_count`, and creates or extends a permission expiring `permission_minutes` later. Patients can revoke the QR token or the resulting grant.
- **Invitations:** `doctor_invitations` holds a single-use invite code for a patient email; the patient accepts at `/api/patient/invitations/{id}/respond`; acceptance creates a permission through the same grant path, so nothing is shared before acceptance.
- **Audit:** `access_audit_logs` records grant/update/revoke, profile/record/document views, downloads, denials, QR lifecycle events, and other sensitive actions, with actor, patient owner, resource, IP/user-agent context, and non-sensitive detail. Patients see their audit stream at `/api/patient/access/audit`.

## 6. Core data flows

### 6.1 Document upload → extraction → verification

1. Patient uploads a file to `POST /api/patient/records/upload` (multipart; size ≤ `MAX_UPLOAD_MB`, allowed types validated; optional category, title, date, family profile).
2. `services/storage.py` stores the bytes under a private key in `STORAGE_DIR` and records `medical_documents` metadata (original filename, MIME, size, SHA-256, page count, uploader).
3. `services/ocr.py` extracts text: PDF text layer via PyMuPDF; scanned/image OCR via Tesseract only if the binary is available, otherwise the record is marked with `processing_status` explaining `ocr_unavailable`. Extracted text is preserved untouched in `medical_records.extracted_text`; `ocr_meta` records method and status.
4. `services/extractors.py` produces a deterministic structured suggestion; if `GROQ_API_KEY` is set, `services/agents.py` may enrich it. The raw output is stored in `ai_analysis`; `processing_message` explains fallbacks.
5. **Crucially, extraction never writes `verified_data`.** Status stays unverified until the patient (or, for doctor-authored records, the signing doctor) submits `POST /api/patient/records/{id}/verify`.
6. On verification, the record stores `verified_data`, `verified_at`, `verified_by_user_id`, `record_date_source`. Category-specific validation applies (prescriptions validate medicines, labs validate results). Verified prescriptions can later seed `medications` with explicit schedules.
7. Patient can edit metadata via `PATCH /api/patient/records/{id}`, download documents through the owner-checked endpoint, or soft-delete (`is_deleted=true`) via `DELETE`.

### 6.2 Prescription lifecycle (doctor)

1. Doctor creates a draft from the patient workspace: `POST /api/doctor/patients/{patient_id}/prescriptions` (or from a consultation). Stored in `prescriptions` as `draft` version 1 with `prescription_items`.
2. Draft items/notes/follow-up are edited via `PATCH /api/doctor/prescriptions/{id}`.
3. Signing via `POST /api/doctor/prescriptions/{id}/sign` requires the doctor to be verified, the prescription to be in a signable state, and the provided `signature_name` to match the doctor's registered full name. On success the prescription becomes `signed` and a provider-authored signed `medical_records` entry is created/linked (`source` doctor/consultation) carrying the prescription summary.
4. Revision via `POST /api/doctor/prescriptions/{id}/revise` creates a new draft version linked by `parent_prescription_id`, marks the prior signed version `revised`, and blocks reviving an old version if a child draft already exists (409).
5. PDFs are generated by ReportLab via `GET /api/prescriptions/{id}/pdf` with authorization checks for the owning patient or an authorized doctor.
6. Doctor scope controls all of the above: consultation and prescription endpoints resolve the target owner/family pair and verify an active grant, including `specific_records` exclusions where applicable.

### 6.3 Medications and adherence

- Medications originate either from a **verified** prescription (`POST /api/medications/from-prescription/{id}`) or manual entry (`POST /api/medications/manual`).
- Creating a schedule requires explicit slots and times plus a confirmation flag; no inferred dosing times are silently assumed.
- `GET /api/medications/today` joins active medications, active schedules, and today's adherence rows; adherence records are upserted per (`schedule_id`, `dose_date`) and roll up into adherence percentages.
- Status changes (`active`/`paused`/`completed`/`archived`) are controlled via `PATCH /api/medications/{id}/status`.

### 6.4 Patient dashboard, timeline, labs, activities, summary

- `GET /api/patient/dashboard` aggregates profiles, counts, upcoming medications, recent records, pending items, and trends from `services/patient_data.py`.
- `GET /api/patient/timeline` merges records, consultations, prescriptions, labs, activities, and appointments into a dated stream.
- `GET /api/patient/labs` and `/labs/trends` serve verified lab reports and normalized test series.
- `GET /api/patient/summary/pdf` renders a real ReportLab PDF with selectable sections; `GET /api/patient/export` returns a JSON export (datetimes encoded); `DELETE /api/patient/account` deletes rows and stored files and invalidates active access.

### 6.5 AI assistant (patient) and doctor brief

- `POST /api/ai/assistant` runs the safety check first (`agents.py`): emergency indicators (including Urdu phrases) short-circuit to an escalation message with no generated content. Otherwise intent routing selects a retrieval path over **the owner's own** verified/known data; answers include source citations persisted in `ai_message_sources`, mode (`groq` or `local_retrieval`), safety flags, and a disclaimer.
- Doctor AI brief (`POST /api/doctor/patients/{id}/ai-summary`) is available only under `full_records` consent; it uses the same retrieval pipeline restricted to that patient profile.
- `agent_runs` stores only execution metadata (agent name, mode, status, duration, non-sensitive detail) — never medical content.

## 7. Frontend structure

```
frontend/src/
├─ app/
│  ├─ layout.tsx, globals.css      root shell and Tailwind theme
│  ├─ page.tsx                     landing page with role entry points
│  ├─ login/page.tsx               dev login + Google; safe `next` redirect handling
│  ├─ auth/callback/…              (if present) OAuth handoff route
│  ├─ admin/page.tsx               standalone admin verification console (X-Admin-Key)
│  ├─ access/qr/page.tsx           doctor QR redemption (wrapped in PortalLayout)
│  ├─ patient/…                    layout + 15 patient pages
│  └─ doctor/…                     layout + 8 doctor pages, incl. patients/[id]
├─ components/
│  ├─ Portal.tsx                   role layout, session bootstrap, guards, nav, lock states
│  ├─ ConsultationCard.tsx         shared consultation card (finalize, add note)
│  ├─ FamilySelect.tsx             family profile selector
│  ├─ charts.tsx                   lightweight SVG charts
│  └─ ui.tsx                       Badge, Button, Card, Field, Input, Textarea, Select, Alert,
│                                  Spinner, PageHeader, StatCard, EmptyState, Modal, ErrorNote, Checkbox
└─ lib/
   ├─ api.ts                       fetch wrapper with credentials, error normalization, helpers
   ├─ types.ts                     shared API types (patient/portal)
   ├─ doctorTypes.ts               doctor page interfaces
   └─ format.ts                    labels, date/time formatting, slot mappings, tone helpers
```

### Frontend conventions

- **Routing guards** live in `Portal.tsx` (`PortalLayout role="patient" | "doctor"`): it bootstraps `/api/auth/me`, redirects unauthenticated users to `/login?next=<path+search>`, and renders lock screens for incomplete onboarding, pending/rejected doctor verification, or patients who have not onboarded.
- `login/page.tsx` validates `next` against a role-specific allowlist (`/patient*` for patients; `/doctor*` or `/access/qr*` for doctors) to prevent open redirects; dev login and already-signed-in redirects honor it. The Google OAuth callback does not yet forward `next`.
- **API access:** `lib/api.ts` uses relative `/api/...` URLs so the Next.js rewrite handles proxying (`BACKEND_URL`, default `http://localhost:8000`). Requests use `credentials: "include"`; errors normalize FastAPI `detail` (string or validation list) via `errMsg`.
- **Next.js 15 requirements:** pages using `useSearchParams` are wrapped in `<Suspense>`; dynamic patient workspace is keyed by patient+profile so switching patients resets local state cleanly.
- **Styling:** Tailwind utility classes with shared primitives in `ui.tsx`; tone helpers map statuses to colors consistently.
- **Client state:** local React state per page; no global store. Data is refetched after mutations.

## 8. Key architectural decisions and trade-offs

| Decision | Rationale | Trade-off |
| --- | --- | --- |
| Extraction never writes verified data | Patient safety: AI/OCR is untrusted until human confirmation | Extra verification step for users |
| Deterministic fallback beside Groq | App remains fully functional free/offline; no fake AI claims | Simpler local answers than LLM mode |
| Doctor onboarding gated by admin review | Prevents self-declared doctors from accessing records | Manual step in dev (admin API/console) |
| Server-side effective consent re-checked per request | Immediate revocation/expiry | Repeated small queries |
| QR embeds only opaque token; hash stored | Safe to print/share; no PHI leaks; revocable | Requires authenticated verified doctor to redeem |
| SQLite default, PostgreSQL-compatible models | Zero-config local dev; free | SQLite concurrency limits; no migrations applied yet (Alembic is a dependency) |
| Private local file storage adapter | Free, simple, no public URLs | Not shared across hosts; production should swap in object storage |
| Next.js rewrite proxy | Same-origin cookies from browser to frontend origin, simplified CORS | Extra hop; `BACKEND_URL` fixed at build/run |
| Onboarding/workspace pages statically prerenderable except dynamic routes | Fast builds; dynamic `[id]` routes render on request | All interactive pages hydrate client-side |

## 9. Extension points

- **Object storage:** replace `services/storage.py` internals; `storage_key` is already opaque.
- **Additional LLM provider:** `agents.py` isolates provider calls with mode metadata and deterministic fallbacks.
- **Database migrations:** introduce Alembic versions instead of `create_all` for production rollout.
- **Google OAuth `next` preservation:** include a validated `next` in the OAuth state or a short-lived cookie.
- **Email reminders:** `Settings` already exposes SMTP fields; a scheduler can consume adherence/appointment data.

## 10. Enhancement upgrade (2026-12-19)

### New services
- `services/crypto.py` — Fernet field encryption derived from `SECRET_KEY` (domain-separated SHA-256); used for encrypted retrieval chunks.
- `services/ai_providers.py` — provider abstraction with task-specific models (`reasoning`, `fast`, `vision`), Groq → Gemini automatic failover, explicitly labelled MockLLM mode, and metadata-only `llm_logs`.
- `services/retrieval.py` — intent detection, explicit SQL retrieval, encrypted chunk indexing, and BM25Okapi ranking scoped to owner + family profile.
- `services/lab_explanations.py` — cached English/Urdu explanations keyed by `(normalized_test, language)` with deterministic fallback and optional AI enrichment.
- `app/migrations.py` — idempotent additive column migrations applied at startup (`schema_migrations`).
- `services/ocr.py` — OpenCV preprocessing (grayscale, resize, denoise, deskew, adaptive threshold), dual OCR comparison, confidence scoring and low-confidence (<55%) vision fallback.
- `services/extractors.py` — Pakistani notation parser (`1+0+1`, BD/TDS/SOS/HS, `5/7`, `1/52`, `1/12`, local Roman Urdu/Urdu instructions), numeric field confidence + source text, printed numerical lab range validation.
- `services/medications.py` — automatic missed-dose sweep (3-hour grace, never overriding taken/skipped, never marking schedules created after the due time) and RFC 5545 `.ics` calendar generation.
- `services/pdf.py` — bilingual/Urdu summary PDF with Urdu shaping fallback and safety disclaimers alongside the existing English summary and prescription PDFs.
- `security.py` — brute-force lockout (5 attempts / 5 minutes) and 30-minute idle session timeout via `last_activity_at`.

### Request flows updated
- **Upload:** magic-byte integrity check → 10 MB limit → SHA-256 duplicate detection (409 unless `force=true`) → OCR/preprocessing/dual verification/vision fallback → extraction with field confidence → safety review → encrypted chunk sync.
- **Assistant:** conversation memory (previous 6 turns) → emergency detection in English/Urdu/Roman Urdu → intent + SQL + encrypted BM25 retrieval → deterministic or provider answer with automatic failover → multi-layer safety verdict (`pass`/`warn`/`block`/`emergency`) → citations and agent trace with durations.
- **Medication schedule:** missed-dose sweep runs on today/adherence reads; `.ics` export includes only explicitly confirmed active schedules.
- **PDF/Export:** summary PDF supports `language=en|ur|bilingual`; `/api/patient/export/archive` returns a ZIP with the JSON export plus every original uploaded file and a SHA-256 manifest.

### Frontend architecture
- `components/Portal.tsx` — grouped, collapsible, responsive sidebar with role-specific patient/doctor sections, logo branding, persisted collapse state and accessible mobile drawer.
- `components/MedicationsWorkspace.tsx` — shared medications workspace used by My Medications, Medication Schedule and Adherence History pages.
- New pages: `patient/search`, `patient/calendar`, `patient/labs/trends`, `patient/insights`, `patient/agents`, `patient/summary`, `patient/export`, `patient/notifications`, `patient/preferences`, `patient/medications/schedule`, `patient/medications/adherence`.
