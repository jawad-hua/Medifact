# Troubleshooting

Common problems and fixes for local development on Windows (PowerShell) and for the optional integrations.

## Setup and running

### `python` is not recognized / wrong version
- Verify with `python --version` (tested with 3.13). If missing, install Python 3.12+ from python.org and reopen the terminal, or call `py -3`.

### PowerShell blocks venv activation
- Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or activate with `.\.venv\Scripts\Activate.ps1`, or skip activation and call `.\.venv\Scripts\python.exe -m pytest ...` / `.\.venv\Scripts\python.exe -m uvicorn ...`.

### `ModuleNotFoundError: No module named 'fastapi'` / `app`
- From `backend\`, install requirements inside the venv: `pip install -r requirements.txt`.
- Start uvicorn from the `backend` directory so `app.main:app` resolves: `uvicorn app.main:app --reload --port 8000`.

### Port already in use (8000 or 3000)
- Find the owner: `Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object OwningProcess`; then `Get-Process -Id <pid>`; stop with `Stop-Process -Id <pid>`.
- Or run on another port: backend `uvicorn app.main:app --port 8001` and frontend with `BACKEND_URL=http://localhost:8001` (Next.js rewrite reads `BACKEND_URL`). Dev script pins port 3000 via `next dev -p 3000`.

### Frontend loads but API calls fail (404/502/network)
- Ensure the backend is running on port 8000, or set `BACKEND_URL` when starting/building the frontend.
- Locally, `frontend/next.config.mjs` rewrites `/api/:path*` to `${BACKEND_URL || "http://localhost:8000"}/api/:path*`.
- On Vercel, those local rewrites are skipped and top-level `rewrites` in `vercel.json` route `/api` and `/api/*` to the `backend` service. The production deployment is `https://medifact-amber.vercel.app`; check the Vercel runtime logs and configure the environment variables listed in the README Vercel section.
- If you changed `BACKEND_URL`, rebuild (`npm run build`) before `npm run start`.
- Call the backend directly: `Invoke-RestMethod http://localhost:8000/api/health`.

### CORS errors (when calling backend on :8000 directly)
- Set `CORS_ORIGINS` in `backend/.env` to include your frontend origin (comma-separated) and restart uvicorn. With the Next.js proxy, browser requests are same-origin and CORS is not involved.

### Database seems stale / want a clean slate
- Stop the backend, delete `backend/medifact.db` (and optionally `backend/storage/` contents), restart. Tables are recreated by `init_db()` on startup. Dev accounts and records are synthetic.

### Environment changes ignored
- `backend/.env` is loaded only if the key is not already set in the process environment; real environment variables win. Restart uvicorn after editing `.env`.

## Auth and permissions

### Login page has no email sign-in option
- `ALLOW_DEV_LOGIN` is `false` (either explicitly set, or Google OAuth is configured on Vercel). Set `ALLOW_DEV_LOGIN=true` in `backend/.env` for local/demo use and restart. Do not leave it enabled in public production; configure Google OAuth instead.

### Google sign-in unavailable
- `/api/auth/config` reports `google_oauth_enabled: false`. Set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and `GOOGLE_REDIRECT_URI` (default `http://localhost:8000/api/auth/google/callback`, or `https://medifact-amber.vercel.app/api/auth/google/callback` on Vercel), register the redirect URI in Google Cloud Console, and restart/redeploy. The Google button appears only when both client ID and secret are configured.
- On Vercel, if Google OAuth is not configured and `ALLOW_DEV_LOGIN` is unset, email sign-in is enabled as a demo fallback. Once Google works, set `ALLOW_DEV_LOGIN=false`.

### Doctor portal shows "pending verification" lock screen
- Expected until an admin approves the doctor. Complete `/doctor/profile` first. Approve with:
  ```powershell
  Invoke-RestMethod "http://localhost:8000/api/admin/doctors?status=pending" -Headers @{ "X-Admin-Key" = "dev-admin-key" }
  Invoke-RestMethod -Method Post "http://localhost:8000/api/admin/doctors/<doctor_id>/review" `
    -Headers @{ "X-Admin-Key" = "dev-admin-key" } -ContentType "application/json" `
    -Body '{"status":"verified"}'
  ```
  or use http://localhost:3000/admin with the admin key. Refresh/re-login so `/me` reflects the new status.

### Admin endpoint returns 401
- Header must be `X-Admin-Key` and match `ADMIN_API_KEY` in `backend/.env` (default `dev-admin-key`). The `/admin` page stores the key only in page memory — re-enter it after a reload. Wrong-key attempts return 401 by design.

### 401 on API calls even after login
- Cookie `medifact_session` is httpOnly; make sure requests go through the frontend origin (`/api/...` via proxy) with `credentials: "include"` (already done in `lib/api.ts`), or send `Authorization: Bearer <access_token>`.
- Cookie `Secure` is enabled when `FRONTEND_URL` starts with `https://` — on plain HTTP change `FRONTEND_URL` to `http://...` for local work.
- Token expiry defaults to 7 days; log in again.

### Doctor gets 403 on a patient page
- Doctor unverified → get approved first.
- No active consent: patient must grant access (manual, accepted invitation, or QR), and the grant must not be expired/revoked.
- `specific_records` grants limit the workspace to selected records and block profile-wide AI brief/summary PDF (requires `full_records`).
- If the patient previously revoked access, the workspace shows a revocation state; re-grant from the patient's Doctor Access page.

### Patient cannot see a doctor invitation
- Invitation must target the email of the logged-in patient account; pending only. Accept it in the patient's Doctor Access/invitations UI (`POST /api/patient/invitations/{id}/respond`).

## QR sharing

### "Invalid or expired QR code" / 410 errors
- `Invalid` (404): wrong token, or a new QR was generated (each token is unique).
- `Revoked` (410): patient revoked it or it expired before redemption.
- `Already used maximum number of times`: default `max_uses=1`; generate a new QR.
- `Records no longer available`: the shared specific records were deleted or moved; create a new QR.
- QR page requires a **verified doctor** session; sign in at `/login` first, then open the `/access/qr?token=...` link. The page does not auto-redeem (manual button) — clicking once consumes a single-use token.

### QR image does not scan / opens localhost
- The redeem URL is built from `FRONTEND_URL` (`settings.frontend_url`) at token creation. On a phone, `localhost` points to the phone itself: set `FRONTEND_URL` to your LAN address or public URL (e.g. `http://192.168.1.20:3000`) and restart backend before generating QR codes. Also start the frontend with `-H 0.0.0.0` if testing from another device.

## Uploads, OCR, AI, PDFs

### Upload rejected / too large
- Limit is `MAX_UPLOAD_MB` (default 15). Increase in `.env` if needed. Unsupported types/extensions are rejected; use PDF or images.

### Scanned image or scanned PDF extracts no text
- `/api/auth/config` → `ocr.groq_vision_available` is `false` and Tesseract is not installed. Set `GROQ_API_KEY` (and optionally `GROQ_VISION_MODEL`; default `qwen/qwen3.8-27b`) to use Groq vision directly for images and scanned PDF pages.
- Or install Tesseract OCR for Windows and either add it to PATH or set `TESSERACT_CMD` to `tesseract.exe`; optionally adjust `OCR_LANG`. Restart the backend. Tesseract is the fallback when Groq vision is unavailable or fails. PDFs with a selectable text layer work without either.
- You can still verify records manually by typing structured data.

### AI assistant answers are short and template-like
- No `GROQ_API_KEY` is configured, so mode is `local_retrieval` (deterministic retrieval with citations). Set `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-20b`, and optionally `GROQ_TIMEOUT_SECONDS` in `backend/.env` and restart. If Groq errors/timeouts occur, the app falls back to local retrieval and reports `mode`/fallback status.

### Assistant refuses to answer an emergency-sounding question
- Intentional: emergency indicators (English/Urdu) return a fixed escalation response and skip generation. See [AI_SAFETY.md](AI_SAFETY.md).

### Prescription sign fails with signature mismatch
- `signature_name` must match the doctor's registered full name (case/whitespace normalized per backend). Enter it exactly; the UI suggests the name from the profile. Also confirm the conference/attestation checkbox and ensure the doctor is verified.

### Prescription revise returns 409
- A newer draft already exists in the revision chain; open that draft (from `/doctor/prescriptions`) instead of revising the old signed version again.

### PDF download empty or 403/404
- The requester must be the owning patient or a doctor with active consent/ownership. Prescription PDF: `/api/prescriptions/{id}/pdf`. Patient summary PDF: `/api/patient/summary/pdf` (`sections` query optional). Make sure the backend's `reportlab` dependency installed correctly.

## Testing and build

### Pytest is slow or hangs
- The full suite takes roughly 1.5–2.5 minutes on this machine (recent runs: 88–145 s; PDF generation and file I/O dominate). Run a subset: `python -m pytest backend/tests/test_foundation.py -q -p no:warnings`.
- Windows + Python 3.13 first run may trigger cache writes in `.pytest_cache`; harmless.

### Next.js build/type errors about `useSearchParams`
- In Next.js 15, components using `useSearchParams` must be inside a `<Suspense>` boundary. New pages should follow the pattern in `access/qr/page.tsx`, `doctor/patients/[id]/page.tsx`, or `doctor/prescriptions/page.tsx`.

### `npm run lint` / `next lint` not configured
- The script exists, but the current codebase relies on `npx tsc --noEmit` and `npm run build` for verification. If lint prompts for setup, configure ESLint or use typecheck/build.
- Unused imports do not fail the build with current TS settings.

### PowerShell and heredocs
- Bash-style heredocs (`cat << EOF`) do not work in PowerShell 5.1. Use editors/tools or here-strings (`@' ... '@`) if scripting.

## Security and production notes

- Before any real use, change `SECRET_KEY` and `ADMIN_API_KEY`, set `ALLOW_DEV_LOGIN=false`, serve behind HTTPS, and set `FRONTEND_URL`/`CORS_ORIGINS` accordingly. See [SECURITY.md](SECURITY.md).
- Do not commit `.env`, `backend/medifact.db`, `backend/storage/`, or `.venv/`.
- SQLite is single-process friendly; for multiple workers or production, switch `DATABASE_URL` to PostgreSQL and add migrations.

## Enhancement feature notes

### OCR / OpenCV / Tesseract / vision fallback
- OpenCV preprocessing is optional: install it locally with `pip install -r backend/requirements-ocr.txt` (`opencv-python-headless` + `numpy`). It is deliberately not in base `requirements.txt` because those packages push Vercel serverless bundles over the 500 MB function limit (527 MB observed). Without OpenCV, `services/ocr.py` automatically uses a Pillow preprocessing fallback (grayscale, resize, denoise, deskew estimate, threshold) so the feature still works on Vercel. If Tesseract is not on PATH, set `TESSERACT_CMD`; otherwise configured Groq/Gemini vision models perform fallback transcription.
- Vision fallback runs when OCR confidence is below `OCR_MIN_CONFIDENCE` (default 0.55) or extracted text is shorter than `OCR_MIN_TEXT_CHARS` (default 20). If no provider is configured, uploads are stored and clearly flagged for manual entry.

### AI providers / MockLLM
- `AI_MODE=auto` uses Groq then Gemini then deterministic fallback. Set `GROQ_API_KEY` and/or `GEMINI_API_KEY`; override models with `GROQ_REASONING_MODEL`, `GROQ_FAST_MODEL`, `GROQ_VISION_MODEL` and the Gemini equivalents.
- `AI_MODE=mock` enables the labelled MockLLM development mode (no real AI calls). The UI and API responses show `mockllm`; deterministic retrieval answers are used.
- If quota is exhausted, check `/api/ai/agents/status` (`failover` / `provider_chain`) and `llm_logs` for `error_type=quota_exhausted`. No patient text is stored in logs.

### Quota/429 or provider failures
- Automatic failover should keep the app working. If both providers fail, answers fall back to deterministic retrieval and extraction falls back to deterministic parsers. No saved medical records depend on AI providers being online.

### Encrypted retrieval chunks after changing SECRET_KEY
- Old `retrieval_chunks` ciphertext cannot be decrypted with a new key. They are automatically rebuilt (and re-encrypted) on the next `/api/patient/search` or assistant request. To force, delete rows for the owner or leave them; they are replaced by the sync step.

### Duplicate upload (409)
- The upload page shows a duplicate warning with an "Upload anyway" option (submits `force=true`). Use `/api/patient/records/check-duplicate` to inspect the existing record. Duplicate detection is scoped to the owner + selected family profile.

### File upload rejected
- Only JPG, JPEG, PNG and PDF are accepted; content is validated by magic bytes, not just the filename. Maximum size is 10 MB (`MAX_UPLOAD_MB`). A PNG renamed to `.pdf` is intentionally rejected.

### Account lock / idle timeout
- After 5 consecutive failed login attempts the account is locked for 5 minutes (`MAX_FAILED_LOGIN_ATTEMPTS`, `LOCKOUT_MINUTES`). Sessions time out after 30 minutes of inactivity (`IDLE_TIMEOUT_MINUTES`); sign in again to continue.

### Urdu PDF rendering
- The PDF generator searches for an Arabic-capable font (Arial/Tahoma/Segoe UI on Windows; Noto/DejaVu on Linux). Set `URDU_FONT_PATH` to a TTF that supports Urdu/Arabic script if none is found. Optional `arabic-reshaper` + `python-bidi` improve shaping when installed; a built-in presentation-forms fallback is used otherwise.

### Calendar .ics
- Download from `/patient/calendar` or `/api/medications/calendar.ics?days=90`. Only active schedules with explicit times are included; times are Asia/Karachi (PKT). Unrecorded doses are auto-marked missed 3 hours after the scheduled time (unless the schedule was created after that dose was due).

### Navigating new pages
- Sidebar is grouped and collapsible (state stored in `localStorage` under `medifact_sidebar_collapsed`). On mobile use the menu button; Escape closes the drawer. Every sidebar link has a corresponding functional page validated by `backend/tests/test_frontend_routes.py`.
