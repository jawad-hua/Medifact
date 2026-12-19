# Security

This document describes how MediFact AI protects patient data, what is verified by tests, and what must be hardened before any real-world deployment. It is written against the code as it exists today.

## 1. Threat model (summary)

| Asset | Primary threats | Primary controls |
| --- | --- | --- |
| Medical records, documents, prescriptions, labs | Unauthorized access by another patient or unverified doctor; access after consent withdrawal; leaked files | Ownership scoping, doctor verification gate, per-profile consent with expiry/revocation, private storage keys, audit trail |
| Login sessions | Token theft, CSRF, open redirects | httpOnly SameSite=Lax cookie, short-lived signed state for OAuth, allowlisted `next` redirects, configurable token lifetime |
| QR share links | Over-sharing, replay after expiry, leaked medical data in the QR itself | Random 24-byte token, only SHA-256 hash stored, short expiry, `max_uses`, patient revocation, verification required to redeem |
| Admin review | Unauthorized doctor approval | Separate `X-Admin-Key` header (no user role grants admin) |
| Uploads | Malicious/broken files, storage traversal, disk exhaustion | MIME/extension checks, size cap, UUID storage keys, SHA-256, private directory, delete lifecycle |
| AI pipeline | Hallucinated facts treated as verified, PHI leaking to third parties/logs | Extraction never writes verified data, human verify step, explicit mode reporting, metadata-only agent runs, optional Groq |
| Availability | Brute force / scraping | In-memory per-IP rate limit, 429 with Retry-After |

Out of scope for this codebase today: multi-tenant infrastructure isolation, hardware-backed key management, malware scanning of uploads, SOC2/HIPAA-style compliance certification.

## 2. Authentication

- **JWT:** HS256 signed with `SECRET_KEY`; payload carries user id/role/type; expiry `ACCESS_TOKEN_EXPIRE_MINUTES` (default 10 080 min = 7 days). Tokens are validated on every request; inactive users are rejected.
- **Transport:** login sets the `medifact_session` cookie (`httponly`, `samesite="lax"`, `max_age` matching expiry, `secure` when `FRONTEND_URL` is HTTPS) and returns `access_token`. `security._extract_token` checks the cookie, then `Authorization: Bearer`.
- **Dev login:** `POST /api/auth/dev-login` creates synthetic users by email/role with no password. It is gated by `ALLOW_DEV_LOGIN` (default `true` in `.env.example` for local convenience). On Vercel, when `ALLOW_DEV_LOGIN` is unset and Google OAuth is not configured, it defaults to enabled so the demo has a working sign-in fallback; it becomes `false` by default once Google OAuth is configured. **Must be `false` in public production** — otherwise anyone can sign in as any email, including doctors (though doctors still need admin verification for patient endpoints).
- **Google OAuth:** `/api/auth/google/start?role=patient|doctor` stores a signed, expiring `state` JWT in a cookie bound to the role; the callback verifies state before exchanging the code. Enabled only when both client id and secret are set. Callback does not currently preserve a `next` URL.
- **Logout:** clears the cookie. Tokens are stateless and remain valid until expiry if copied out of the cookie (no server-side revocation list yet).
- **Admin:** `/api/admin/*` never relies on the user JWT. It compares `X-Admin-Key` with `ADMIN_API_KEY` (default `dev-admin-key`, must be changed in production).

## 3. Authorization

### Patient scope isolation
- Every clinical table carries `owner_user_id`. Patient list/detail/mutation handlers filter on it; lookups for arbitrary ids belonging to other users return 404/403.
- Family-scoped operations validate `family_profile_id` belongs to the owner (`get_owned_family`) before use, including grant/QR endpoints.
- `specific_records` grants validate that every `record_ids` entry exists, is not deleted, and belongs to the same owner and family profile; invalid ids are rejected at grant/update/QR-creation time and re-checked at redemption.
- Soft-deleted records (`is_deleted=true`) are excluded from listings and shared access.

### Doctor gate and consent
- `require_doctor` ensures role; `require_verified_doctor` additionally requires `verification_status == "verified"`. Pending/rejected doctors get 403 on all patient-data, consultation, prescription, invitation-listing (except profile/dashboard), AI brief, and QR redeem routes.
- Every doctor access to a patient resolves an **active** `access_permissions` row for `(owner_user_id, doctor_user_id, family_profile_id or None)` and checks `revoked_at is null` and `expires_at > now`. Expiry is evaluated on every request, so access ends automatically without a background job.
- `specific_records` scope restricts record listings/details/downloads to listed ids; `full_records` is required for profile-wide features (AI brief, summary PDF).
- Revoking a grant or QR token notifies the doctor and is audited; subsequent requests fail closed.
- Doctor prescriptions and consultations are checked to ensure the doctor has consent for the target owner/profile and authorship rules for editing/signing (a doctor can only sign/edit their own drafts).

### Invitations
- Creating an invitation shares nothing. The patient sees it only if the invitation email matches their account email and must explicitly accept; acceptance is what calls the grant logic. Invitations carry statuses and expiry.

### QR sharing
- `POST /api/patient/access/qr` returns the raw token once; the DB stores `token_hash = sha256(token)`, `token_prefix` for display, scope/records/profile, token expiry (`expires_in_minutes`), permission duration (`permission_minutes`, default 30), and `max_uses` (default 1).
- Redemption looks up by hash, returns 404 for unknown tokens, 410 for revoked/expired/exhausted tokens or if none of the specific records are still available, and requires a verified doctor. Each redemption increments `used_count`, merges/extents an existing active permission (taking the later expiry, broadening scope only as encoded in the token), and writes `qr_redeemed` + `permission_granted` audit rows and a patient notification.
- The QR image encodes only the URL with the opaque token — no patient identifiers or medical data.
- The linking consent text is enforced in the data model and audit, not in cryptography; a leaked screenshot of a QR is usable until the patient revokes it, it expires, or `max_uses` is exhausted. Defaults are deliberately short-lived and single-use.

### Audit trail
`access_audit_logs` captures actor (user id + role), action, resource, patient owner, permission id, IP, user agent, and a non-sensitive detail string. Covered actions include permission grant/update/revoke, profile/record/listing views, document downloads, access denials, QR creation/redemption/revocation, consultation creation, exports and account deletion. Patients can read their own audit stream (`GET /api/patient/access/audit`). Audit rows survive permission deletion (`permission_id` SET NULL).

## 4. File upload and storage security

- **Limits:** file size capped by `MAX_UPLOAD_MB` (default 15). Oversize or unsupported types are rejected before processing.
- **Validation:** MIME type and extension checks for accepted document types; PDFs parsed with PyMuPDF for page count/text; images handed to Tesseract only when configured.
- **Private storage:** files are written under `STORAGE_DIR` using opaque `storage_key` values; `storage_key` is never exposed as a public URL. Downloads are streamed only through owner/consent-checked API routes (`FileResponse`).
- **Integrity:** SHA-256 recorded for each stored file.
- **Path safety:** storage helpers resolve paths inside the storage directory; original filenames are kept as metadata only, never used as filesystem paths.
- **Deletion:** record deletion is soft; account deletion removes stored files and rows so data is not orphaned.
- **Gap:** no antivirus/content-disarm scanning is performed. If untrusted uploads become a real threat, add scanning and strict content-type sniffing in front of extraction.

## 5. Application hardening present

- Input validation through Pydantic schemas (types, email format, bounded ints like `limit` 1–500, enums/ranges for slots and scopes).
- CORS restricted to `CORS_ORIGINS` (configurable list; default the frontend URL); credentials allowed.
- In-memory IP rate limiter on `/api/*` (600/min default) returns 429 with `Retry-After`.
- No secrets are returned by `/api/auth/config`; it reports only booleans/status (`groq_enabled`, OCR availability, etc.).
- No medical content is written to `agent_runs`; audit `detail` strings are intentionally non-sensitive summaries.
- Frontend redirect safety: `login/page.tsx` validates `next` with `safeNext(raw, role)` allowlisting only role-appropriate prefixes (`/patient`, `/doctor`, `/access/qr`), preventing open redirects.
- Generic error handling in the frontend surfaces backend `detail` without leaking stack traces; unexpected server errors return 500 without internals.

## 6. Production hardening checklist

Before handling real patient data:

1. **Secrets:** set strong random `SECRET_KEY` and `ADMIN_API_KEY`; never reuse `.env.example` defaults.
2. **Disable dev surfaces:** `ALLOW_DEV_LOGIN=false`; restrict or remove the `/admin` console UI as appropriate; put admin endpoints behind network controls if possible.
3. **HTTPS everywhere:** terminate TLS; set `FRONTEND_URL=https://...` so the cookie gets `Secure`; keep `CORS_ORIGINS` minimal.
4. **Database:** use PostgreSQL with least-privilege credentials, backups, encryption at rest; add Alembic migrations; remove default SQLite files from deployments.
5. **Session strategy:** shorten `ACCESS_TOKEN_EXPIRE_MINUTES`, add refresh/rotation, server-side revocation or token versioning for logout/account deletion.
6. **CSRF:** SameSite=Lax plus JSON APIs and CORS allowlist covers most cases, but add an explicit CSRF token/Origin check for state-changing requests if you add form posts or cross-site deployment.
7. **Rate limiting:** move to a shared store (Redis) and add per-account/login throttling (e.g. dev/Google login abuse), plus upload-specific limits.
8. **File security:** object storage with server-side encryption, malware/content-disarm scanning, lifecycle deletion, and signed short-lived download URLs if files are served by a CDN.
9. **Headers:** add security headers (HSTS, CSP, X-Content-Type-Options, Referrer-Policy, frame-ancestors) at the reverse proxy or Next.js config.
10. **Auditing & monitoring:** ship audit logs to append-only storage; alert on access-denied spikes, admin actions, and mass downloads; review retention obligations.
11. **Google OAuth / email:** verify Google email claims, add verified email flows if invitations rely on email, and preserve only allowlisted `next` URLs through OAuth.
12. **Dependencies:** pin and scan (`pip-audit`, `npm audit`), remove unused packages (`alembic` until used), and run regular updates.
13. **Backups & deletion:** test restore; ensure account deletion also purges backups per policy and invalidates outstanding QR tokens/permissions.
14. **Privacy/regulatory:** add consent text, retention policy, breach process, and comply with applicable Pakistani health-data and privacy rules before real use.

## 7. Known security limitations (honest list)

- Stateless JWTs cannot be revoked before expiry; logout only clears the client cookie. Account deletion deletes the user row, so the token's user lookup fails and access stops.
- Dev login is enabled by default for local development.
- Rate limiting is per-process and in-memory; restarting resets it, and multiple workers each have their own window.
- No email verification; invitations trust the email string match on the patient account.
- No MFA, no password-based auth, no login audit dashboard beyond notifications/access audit actions.
- Google OAuth state cookie is checked, but callback error handling is basic.
- No malware scanning of uploads.
- No row-level database security; isolation relies on application-layer filtering (covered by cross-user tests, but defense-in-depth DB policies are recommended in production).
- Audit IP/user-agent values depend on the proxy configuration and can be spoofed if the app is exposed directly without a trusted proxy.
- `backend/medifact.db` (if present in the workspace) contains local synthetic/dev data; do not ship it.

## 8. Enhancement hardening (2026-12-19)

### Authentication protection
- **Brute-force lockout:** after `MAX_FAILED_LOGIN_ATTEMPTS` (default 5) consecutive failed login attempts, the account is locked for `LOCKOUT_MINUTES` (default 5). Implemented in `security.py` (`check_account_lock`, `register_failed_login`, `reset_login_attempts`) and applied to dev and Google login flows. Lock state uses `users.failed_login_attempts` / `users.locked_until`.
- **Idle session timeout:** `get_current_user` rejects tokens whose user has been inactive for more than `IDLE_TIMEOUT_MINUTES` (default 30) with HTTP 401 "Session expired due to inactivity". Activity is tracked in `users.last_activity_at` (throttled writes).
- **Rate limit** remains per-IP in-memory; see earlier limitations.

### Encryption at rest
- `services/crypto.py` derives a dedicated Fernet key from `SECRET_KEY` (domain-separated SHA-256) and authenticates ciphertext.
- Retrieval chunks (`retrieval_chunks.encrypted_content`) are stored only as `enc:v1:` ciphertext; plaintext exists only in process memory during BM25 scoring. Content hashes enable change detection without exposing text.
- Changing `SECRET_KEY` invalidates old chunk ciphertext; chunks are rebuilt automatically from the owner's data on the next search/assistant request. Existing plaintext record columns are unchanged for backward compatibility; original documents remain preserved and private.

### Privacy-aware LLM logging
- `llm_logs` records only provider, model, task, prompt name, user id, token counts, latency, status and error type.
- Patient text, prompts and completions are **never** written to `llm_logs`; tests assert this explicitly.
- Agent runs remain metadata-only summaries.

### File integrity & upload safety
- Uploads are validated by **magic bytes** (`%PDF-`, JPEG `FF D8 FF`, PNG signature) in addition to MIME/extension; mismatched or fake files are rejected with 400.
- Maximum upload size is **10 MB** by default (`MAX_UPLOAD_MB=10`); larger files return 413.
- Duplicate documents are detected per owner/family profile using SHA-256 and return 409 unless explicitly forced; originals are never overwritten.

### Data portability & deletion
- `GET /api/patient/export/archive` returns a ZIP with the JSON export, original files and a SHA-256 manifest, strictly scoped to the owner's records (including owned family profiles). Export is audited.
- Account deletion remains confirmation-gated, removes stored files and cascades owner rows (including encrypted chunks); audit metadata without patient text may remain.

### AI provider secrets
- Groq/Gemini keys are read only from environment variables and never returned by APIs or written to logs. Provider failures (quota/timeout/auth) fall back automatically and are recorded by error type only.

### Security testing added
`backend/tests/test_enhancements.py` covers magic-byte rejection, 10 MB limit, duplicate detection/force, brute-force lock and idle timeout, encrypted chunk non-plaintext at rest, LLM log metadata-only behavior, owner-scoped search/export, and secure account deletion in the full workflow test.
