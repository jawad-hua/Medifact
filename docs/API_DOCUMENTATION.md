# API Documentation

Base URL (local): `http://localhost:8000`. In the browser, call `/api/...` on the frontend origin (`http://localhost:3000`) — Next.js rewrites those requests to the backend. Interactive OpenAPI UI: `/docs`; schema JSON: `/openapi.json`.

## Conventions

### Authentication

- **Session cookie:** login sets `medifact_session` (httpOnly, SameSite=Lax, `Secure` on HTTPS). Browser requests automatically include it.
- **Bearer token:** the login response also returns `access_token`; send `Authorization: Bearer <token>` when using scripts. The cookie takes precedence if both are present.
- **Roles:**
  - *Patient* endpoints require a logged-in user with role `patient`.
  - *Doctor* endpoints require role `doctor`. Most also require `verification_status == "verified"`; pending/rejected doctors get HTTP 403 with a message to complete/review verification. (`/profile`, `/onboarding`, `/dashboard`, `/notifications` remain usable while pending.)
  - *Doctor + consent* endpoints additionally require an active `access_permissions` grant (or pending invitation recipient) for the target owner/family profile. `full_records` grants all non-deleted records; `specific_records` limits to the listed record ids. Expired or revoked grants return 403/404.
  - *Admin* endpoints use the `X-Admin-Key` header instead of a user session.
- **Ownership:** every patient endpoint is scoped to the authenticated user (`owner_user_id`); other users' ids return 404/403 consistently.

### Request/response format

- JSON unless noted (`multipart/form-data` for uploads; `application/pdf` for PDFs; `text/csv`-like download for export is JSON).
- Dates: calendar dates are `yyyy-mm-dd` strings; timestamps are ISO-8601 UTC strings. `expires_at` / `scheduled_at` accept ISO datetime input.
- Errors use FastAPI's standard shape: `{"detail": "human-readable message"}`, or a validation list for 422.
- Status codes in use: `200`, `201`, `400` (validation/business rule), `401` (no/invalid session), `403` (role, unverified doctor, no consent), `404` (missing or not owned), `409` (state conflict, e.g. revisiting an old prescription version), `410` (QR revoked/expired/used), `413`/`400` (upload limits), `422` (schema validation), `429` (rate limit; `Retry-After: 60`).
- **Rate limit:** per client IP, default 600 requests/minute across `/api/*` (`RATE_LIMIT_ENABLED`, `RATE_LIMIT_PER_MINUTE`).

### Public endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Service banner with links to `/docs` and `/api/health` |
| GET | `/api/health` | Liveness: `{status, service, groq_configured, storage}` |
| GET | `/api/auth/config` | Public capabilities: `google_oauth_enabled`, `dev_login_enabled`, `groq_enabled`, `ai_mode`, `ocr` (incl. `tesseract_available`, `pdf_text_supported`) |

---

## Auth — `/api/auth`

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/config` | public | Feature flags listed above |
| POST | `/dev-login` | public, gated | Body `{email, name?, role?: "patient"|"doctor"}`. Creates/loads the user, ensures a profile, sets the session cookie. Disabled (`403`) when `ALLOW_DEV_LOGIN=false` |
| GET | `/google/start` | public | Starts Google OAuth (302 to Google). `role` query selects `patient`/`doctor`; signed `state` JWT is set as a cookie. `503` if not configured |
| GET | `/google/callback` | public | Handles Google's `code` + `state`, verifies state, creates/loads the user, sets cookie, redirects to the frontend role home; errors redirect with an error flag |
| POST | `/logout` | public | Clears the session cookie |
| GET | `/me` | session | Returns the current user payload: user fields, role, patient/doctor profile (including `verification_status`, onboarding flags, codes). `401` if unauthenticated |

The login response body is `{access_token, token_type: "bearer", user: {...}}`.

---

## Patient — `/api/patient`

All endpoints require a patient session and are scoped to the account owner. Family-scoped endpoints accept an optional `family_profile_id` (validated to belong to the owner).

### Profile and dashboard

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/profile` | Patient profile + user summary |
| POST | `/onboarding` | Completes onboarding (name, DOB/age, gender, blood group, contact, emergency contact, city) |
| PATCH | `/profile` | Updates profile fields |
| GET | `/dashboard` | Aggregated dashboard: counts, today's medications, recent records, pending verifications, labs/activity highlights |

### Records and documents

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/records/upload` | `multipart/form-data`: `file` plus optional metadata (`category`, `title`, `document_date`, `family_profile_id`). Stores file privately, extracts text, runs deterministic/optional-AI analysis; **does not verify**. Rejects oversize/unsupported files |
| POST | `/records/manual` | Creates a manual record (no file) with structured data |
| POST | `/records/{record_id}/verify` | Human verification: validates category-specific confirmed data (`prescription` needs `medicines`; lab needs `results`), writes `verified_data`, stamps verifier/date |
| PATCH | `/records/{record_id}` | Edit title/category/date/family metadata |
| GET | `/records` | List/filter (category, family profile, search, status, date) with pagination-style params |
| GET | `/records/{record_id}` | Full record: extracted text, analysis, verified data, documents metadata |
| GET | `/records/{record_id}/documents/{doc_id}` | Streams the private original file (`FileResponse`); audited |
| DELETE | `/records/{record_id}` | Soft-deletes (`is_deleted=true`) and hides it from lists/shares |

### Prescriptions (patient view), timeline, labs

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/prescriptions` | Patient's prescriptions (own uploads and doctor-signed), optional filters |
| GET | `/prescriptions/{prescription_id}` | Prescription detail with items |
| GET | `/timeline` | Merged chronological stream for the owner/profile |
| GET | `/labs` | Verified lab reports with results |
| GET | `/labs/trends` | Normalized test series (`test_name_normalized`) for charting |

### Activities

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/activities` | List health activities (filter by type, profile, range) |
| POST | `/activities` | Record an activity (`activity_type`, `value`, `unit`, `note`, `recorded_at`) |
| DELETE | `/activities/{activity_id}` | Delete an activity |
| GET | `/activities/summary` | Bucketed summaries for charts/dashboard |

### Family, invitations, notifications

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/family` | List family profiles of the owner |
| POST | `/family` | Add family member (name, relation, DOB/age, gender, blood group, `is_minor`, guardian fields) |
| PATCH | `/family/{family_id}` | Update family member |
| DELETE | `/family/{family_id}` | Delete family member and attached records (cascade) |
| GET | `/invitations` | Doctor invitations addressed to this patient's email |
| POST | `/invitations/{invitation_id}/respond` | Body `{"action": "accept"|"decline"}`. Accepting creates a doctor access grant; pending only; nothing was shared before |
| GET | `/notifications` | In-app notifications (latest first) |
| POST | `/notifications/{notification_id}/read` | Mark one read |
| POST | `/notifications/read-all` | Mark all read |

### Account data controls

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/summary/pdf` | ReportLab health summary PDF; `sections` query selects included areas; audited |
| GET | `/export` | JSON export of the owner's data (datetimes encoded) |
| DELETE | `/account` | Deletes the account, owned rows, family data, and stored files; invalidates active grants; body includes confirmation |

---

## Medications — `/api/medications`

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `` | List medications (own or `family_profile_id`), filter by status |
| GET | `/today` | Today's schedule: active medications → active schedules with today's adherence state |
| POST | `/from-prescription/{prescription_id}` | Create medication(s) from a **verified** prescription's items; requires explicit schedule slots/times and confirmation |
| POST | `/manual` | Create a manual medication with explicit schedule (slot/time + confirmation) |
| PATCH | `/{medication_id}/status` | Change status: `active` / `paused` / `completed` / `archived` |
| DELETE | `/{medication_id}` | Delete medication (cascades schedules and adherence) |
| POST | `/adherence` | Upsert adherence for a schedule/date: `taken` / `missed` / `skipped` / `pending` (optional note) |
| GET | `/adherence` | Adherence history and percentage rollups (range/profile filters) |

Schedule and adherence mutations validate ownership (`owner_user_id`) and family binding. Times are never inferred: schedules must be confirmed.

---

## Doctor access sharing (patient side) — `/api/patient/access`

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `` | List grants with computed `status`, scope, expiry, doctor display info, `active_count` |
| GET | `/doctors` | List verified doctors (for manual granting) |
| POST | `/grant` | Grant/update access: `doctor_id`/`doctor_code`, `family_profile_id?`, `scope` (`full_records`/`specific_records`), `record_ids?`, `expires_at?`, `reason?`. Upserts the active grant for the (owner, profile, doctor) tuple; notifies the doctor; audited |
| PATCH | `/{permission_id}` | Change scope/record ids/expiry of an active grant |
| POST | `/{permission_id}/revoke` | Revoke immediately; notifies doctor; audited; idempotent |
| GET | `/audit` | Owner's audit stream (`limit` 1–500, optional `permission_id`), actor labels resolved |
| POST | `/qr` | Create QR share: scope, `record_ids?`, `family_profile_id?`, `expires_in_minutes`, `permission_minutes`, `max_uses`. Returns `token` once, `qr_data_uri`, `redeem_url` (`/access/qr?token=...`), expiry. Audited |
| GET | `/qr` | List the owner's QR tokens (prefix only, never the raw token) with computed status (`active`/`used`/`expired`/`revoked`) |
| POST | `/qr/{qr_id}/revoke` | Revoke a QR token before use; audited |

### QR redemption (doctor side) — `/api/access`

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| POST | `/api/access/qr/redeem` | verified doctor | Body `{"token": "<raw token>"}`. Creates or extends a short-lived permission for the token's owner/profile and consumes one use; returns the permission with patient label/ids. Errors: `404` invalid, `410` revoked/expired/used/records gone, `403` unverified |

---

## Doctor — `/api/doctor`

### Profile, verification, dashboard

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| GET | `/profile` | doctor (any status) | Profile, verification history, status notes |
| POST | `/onboarding` | doctor (any status) | Submit/complete credential onboarding (full name, PMDC number, qualification, specialty, clinic, contact, experience, hours). Sets `pending` and records a `submitted`/`resubmitted` history row |
| PATCH | `/profile` | doctor (any status) | Edit profile; editing credentials on a verified doctor triggers re-verification rules (status/notes updated per policy) |
| GET | `/dashboard` | doctor (any status) | Verification state, counts of patients/consultations/prescriptions, pending follow-ups, appointments, recent consultations, recently accessed patients, notifications |
| GET | `/notifications` | doctor | List notifications |
| POST | `/notifications/read-all` | doctor | Mark all read |

### Patients and shared records

All routes below require **verified** doctor + active consent for the target owner/profile (unless noted).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/patients` | List patients the doctor can access (active grants; scope, expiry, profile, consultation counts). Includes accepted-invitation relationships |
| GET | `/patients/{patient_id}` | Patient overview for a consented profile (`family_profile_id` query): profile, conditions, allergies, medication list, recent prescriptions, counts. Audited (`view_profile`) |
| GET | `/patients/{patient_id}/records` | Shared records listing (respects `full_records` vs `specific_records` and `is_deleted`). Audited |
| GET | `/patients/{patient_id}/records/{record_id}` | Single shared record detail (verified + extracted data, documents metadata). Audited (`view_record`) |
| GET | `/patients/{patient_id}/records/{record_id}/documents/{doc_id}` | Download a shared document. Audited (`download_document`) |
| GET | `/patients/{patient_id}/timeline` | Merged timeline of the shared profile |
| GET | `/patients/{patient_id}/labs` | Lab reports/results for the shared profile |
| GET | `/patients/{patient_id}/prescriptions` | Prescriptions associated with the shared profile |
| POST | `/patients/{patient_id}/documents` | `multipart/form-data` upload of a document for the patient (creates a doctor-sourced record). Audited |

### Consultations

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/patients/{patient_id}/consultations` | Consultations the doctor documented for this patient/profile |
| POST | `/patients/{patient_id}/consultations` | Create a consultation (date, chief complaint, history, examination, assessment, follow-up instructions/date, optional diagnoses → `medical_conditions`). Audited |
| GET | `/consultations` | All consultations authored by the doctor (filters: search/status) |
| GET | `/consultations/{consultation_id}` | Consultation detail with notes |
| PATCH | `/consultations/{consultation_id}` | Update fields / finalize (`status`: `draft` → `finalized`) |
| POST | `/consultations/{consultation_id}/notes` | Append a note (`section`, `content`) |
| POST | `/consultations/{consultation_id}/prescriptions` | Create a prescription draft linked to the consultation |

### Prescriptions (doctor draft → sign → revise)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/patients/{patient_id}/prescriptions` | Create a draft prescription for a consented patient/profile (items, notes, follow-up date). Author is the doctor |
| GET | `/prescriptions` | Doctor's own prescriptions (list/search/status) |
| GET | `/prescriptions/{prescription_id}` | Own prescription detail with items, patient label, version chain |
| PATCH | `/prescriptions/{prescription_id}` | Edit a draft (items/notes/follow-up); rejected on signed/revised prescriptions |
| POST | `/prescriptions/{prescription_id}/sign` | Body includes `signature_name`. Requires verified doctor, signable draft, and signature matching the doctor's registered full name. Marks `signed`, records `signed_at`/`signature_name`, creates a signed provider `medical_records` entry. Audited |
| POST | `/prescriptions/{prescription_id}/revise` | Create a new draft version (`version+1`, `parent_prescription_id`), mark the old signed one `revised`. Returns `409` if a child draft already exists |
| GET | `/api/prescriptions/{prescription_id}/pdf` | PDF download (ReportLab). Accessible to the owning patient or a doctor with an active grant/ownership of the prescription; otherwise 403/404 |

### AI brief and summary PDF (full-records consent only)

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/patients/{patient_id}/ai-summary` | Generate a source-cited clinical brief from the shared records. Requires `full_records` scope. Returns brief + sources; deterministic/LLM mode reported; audited |
| GET | `/patients/{patient_id}/summary/pdf` | ReportLab summary PDF for the shared patient. Requires `full_records` scope |

### Invitations and appointments

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/invitations` | Create an invitation (`email`, optional `patient_name`, `note`) → returns `invite_code`, status, expiry. Shares nothing until accepted |
| GET | `/invitations` | List the doctor's invitations and statuses |
| POST | `/appointments` | Schedule an appointment with a consented patient — by `patient_code` or patient `email` (+ optional `family_profile_id`); future `scheduled_at` required; default status `confirmed` |
| GET | `/appointments` | Doctor's appointments |
| PATCH | `/appointments/{appointment_id}` | Update status: `confirmed` / `completed` / `cancelled` (or reschedule where allowed) |

Doctor endpoints that require consent return `403` for unverified doctors and for missing/expired/revoked grants. `specific_records` grants return only the listed record ids and block full-profile outputs such as the AI brief.

---

## AI assistant — `/api/ai`

Patient-scoped; every query is answered strictly from the authenticated owner's own data (optional `family_profile_id` context).

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/assistant` | Body: `{message, conversation_id?, family_profile_id?, language?}`. Runs emergency triage first; then intent routing + retrieval over verified/known records; persists user + assistant messages, cited sources, `mode` (`groq`/`local_retrieval`), `safety_flags`, `disclaimer`. Emergency inputs return an escalation response with no generated advice |
| GET | `/conversations` | List the user's conversations |
| GET | `/conversations/{conversation_id}` | Conversation with messages and sources (owner-only) |
| DELETE | `/conversations/{conversation_id}` | Delete a conversation (cascades messages/sources) |
| GET | `/agents/status` | Reports AI configuration/mode, safety layer availability, and recent run metadata (no PHI) |

---

## Admin — `/api/admin`

Header required on every call: `X-Admin-Key: <ADMIN_API_KEY>`. No user session needed. Missing/wrong key → `401` (or `403` when unset/disabled).

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/doctors?status=pending|verified|rejected` | Review queue / directory with doctor profile, credentials, PMDC number, submitted time, history summary |
| POST | `/doctors/{doctor_id}/review` | Body `{"status": "verified"|"rejected", "notes"?: "..."}`. Updates `verification_status`, `reviewed_at/by`, `verification_notes`; appends a `doctor_verifications` history row; notifies the doctor. Rejections require notes |

Admin decisions immediately unlock/lock all verified-doctor endpoints.

---

## Error-handling examples

```json
// 401 — missing/expired session
{"detail": "Not authenticated"}

// 403 — doctor not yet verified
{"detail": "Your doctor account is pending verification. You cannot access patient records yet."}

// 403 — no active consent
{"detail": "You do not have active access to this patient's records."}

// 409 — revision conflict
{"detail": "A newer draft already exists for this prescription."}

// 410 — QR token
{"detail": "This QR code has already been used the maximum number of times."}

// 422 — schema validation
{"detail": [{"loc": ["body", "email"], "msg": "value is not a valid email address", "type": "value_error"}]}

// 429 — rate limited
{"detail": "Too many requests. Please wait a moment and try again."}
```

Exact `detail` wording may vary slightly; clients should branch on HTTP status codes and surface `detail` as text.

## Enhancement endpoints (2026-12-19)

### Patient records & search
| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/patient/records/check-duplicate` | Upload a file and check its SHA-256 fingerprint within the owner's profile (`{is_duplicate, existing}`). |
| POST | `/api/patient/records/upload` | Added `force` form field (bool). A duplicate fingerprint returns **409** with the existing record code unless `force=true`. Magic-byte validation rejects fake/mismatched files (**400**); limit is **10 MB** (**413**). Response `ocr_meta` includes OCR confidence, dual-OCR details and any vision fallback. |
| GET | `/api/patient/search?q=&family_profile_id=&limit=` | Intent detection + SQL retrieval + BM25 over encrypted chunks; returns `{intent, results, sql_hits, bm25_hits, chunk_count, note}`. |
| GET | `/api/patient/insights?family_profile_id=` | Deterministic insights: record counts, flagged lab results (printed flag + computed range status), uncertain results, active medications, recent records, data gaps. |
| GET | `/api/patient/labs/explain?test_name=&language=en|ur&family_profile_id=` | Cached lab test explanation (deterministic or AI); returns `{explanation, source, model, cached, disclaimer}`. 404 if the test is not in the owner's verified labs. |
| GET | `/api/patient/summary/pdf` | Added `language=en|ur|bilingual`. Generates English, Urdu or bilingual summary with safety disclaimers. |
| GET | `/api/patient/export/archive` | ZIP containing `medifact-data-export.json`, `files/<record_code>/<doc>` original uploads, and `files-manifest.json` with SHA-256 hashes. Audited as `data_export_archive`. |
| GET / PATCH | `/api/patient/preferences` | Read/update `preferred_language` (`en`/`ur`) and preference dictionary (`summary_language`, `assistant_language`, etc.). |

### Medications
| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/medications/calendar.ics?days=90&family_profile_id=` | RFC 5545 calendar for active confirmed schedules (`text/calendar`, Asia/Karachi, 10-minute alarms). |
| POST | `/api/medications/missed-sweep?family_profile_id=` | Explicitly run the missed-dose sweep; also runs automatically on `/today`, `/adherence` and dashboard reads. |
| GET | `/api/medications/today` | Response note documents automatic missed-dose detection; unrecorded doses 3 hours after scheduled time become `missed`. |
| GET | `/api/medications/adherence` | Runs the missed-dose sweep before returning history/summary. |
| GET | `/api/patient/dashboard` | Also triggers the missed-dose sweep through the schedule builder. |

### AI & agents
| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/ai/assistant` | Uses last **6 conversation turns** (12 messages) as memory; returns additional `safety_outcome`, `retrieval_intent`, `memory_used`, `retrieved_chunks`, `provider_meta`. Emergency detection covers English, Urdu and Roman Urdu with Rescue 1122 guidance. |
| GET | `/api/ai/agents/status` | Adds `gemini_enabled`, `mock_llm_enabled`, `provider_chain`, `task_models`, `failover`; `recent_runs` include `summary`, `agent_name`, `duration_ms`. |
| GET | `/api/ai/agents/runs?limit=&agent=` | Full agent execution trace for the authenticated patient: agent name, status, mode, duration, non-sensitive summary, timestamp. |

### Auth config
`GET /api/auth/config` now also returns `gemini_enabled`, `mock_llm_enabled`, `ai_mode` (`groq` / `gemini` / `mockllm` / `local_retrieval`), `ai_providers`, `idle_timeout_minutes`, `max_upload_mb`, and OCR preprocessing/dual-verification status.

### Doctor summary PDF
`GET /api/doctor/patients/{patient_id}/summary/pdf` accepts `language=en|ur|bilingual` (subject to existing full-consent checks).
