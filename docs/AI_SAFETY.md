# AI Safety

MediFact AI uses AI as an **assistive layer**, never as an authority. This document explains the guardrails, what each AI mode does, and what the system deliberately refuses to do.

## 1. Principles

1. **Human verification is mandatory.** Extracted data is a suggestion until a patient (or the signing doctor for provider-authored prescriptions) confirms it. AI extraction code paths never write `verified_data`.
2. **Deterministic fallback always exists.** Without a `GROQ_API_KEY`, extraction uses rule-based parsers and the assistant uses local retrieval. The app never pretends an LLM answered when it did not: `mode` (`groq` / `local_retrieval` / `deterministic`) is recorded on messages and runs and reported in the UI.
3. **Ground answers in the patient's own record.** Assistant answers cite specific source items persisted in `ai_message_sources`; if nothing relevant exists, the assistant says so rather than inventing facts.
4. **Emergencies bypass generation.** Emergency indicators short-circuit to a fixed escalation response telling the user to seek urgent care. No attempt is made to diagnose or advise.
5. **Minimize PHI exposure.** `agent_runs` stores execution metadata only. Audit details are non-sensitive summaries. Groq is optional and only receives the minimum needed prompt context when enabled.
6. **No autonomous clinical decisions.** The platform does not diagnose, prescribe, or change medications on its own. Prescription signing requires an explicit doctor action and signature-name match.

## 2. Layer 1 — OCR and extraction

### OCR (`services/ocr.py`)
- PDF text layer extraction via PyMuPDF; this works without any external binary.
- Images and scanned PDFs: direct Groq vision extraction when `GROQ_API_KEY` is configured (up to 8 PDF pages per document), with local Tesseract OCR as fallback when the binary is available. The status endpoint reports `groq_vision_available` and `tesseract_available` honestly. If neither is available, records are saved with extracted text unavailable (or whatever the PDF layer provided) and `processing_status`/`processing_message` explain the limitation; no fabricated text is produced.
- Raw extracted text is stored untouched in `medical_records.extracted_text`. Corrections happen in structured fields, preserving provenance.

### Structured extraction (`services/extractors.py`, `services/agents.py`)
- Deterministic parsers identify categories (prescription, lab report, etc.), dates, medicine lines, lab test rows, and mark low-confidence fields with `uncertain_fields`/`uncertain`.
- Optional Groq enrichment (when configured) returns structured JSON; failures/timeouts fall back to deterministic output and are recorded (`status=fallback`, `mode`), not surfaced as success.
- Output is stored in `ai_analysis` with a processing message. Verification is a separate endpoint (`POST /api/patient/records/{record_id}/verify`) that validates category-specific requirements (e.g., a prescription must have at least one medicine; a lab report must have results).
- **Only `verified_data` is treated as fact** by dashboards, trends, briefs, and the assistant. `extracted_text` may be searched as raw document text but is clearly labeled and never presented as confirmed structured data.

## 3. Layer 2 — Emergency triage and safety

- Every assistant request and doctor brief passes through the safety/triage component before any generation.
- Emergency indicators cover urgent red flags (e.g., chest pain, breathing difficulty, severe bleeding, stroke signs, loss of consciousness, suicidal ideation) and include Urdu phrasing alongside English.
- When triggered:
  - the response is an escalation message advising immediate emergency care (and local emergency guidance),
  - `intent` is marked as emergency, `mode`/`mode_note` explain that no AI content was generated,
  - safety flags are persisted on the message,
  - LLM generation is skipped entirely.
- The assistant carries a persistent disclaimer that it is not a doctor and does not replace professional advice.
- Prescription and lab extraction never auto-creates verified facts or medication schedules. Medications from prescriptions require a **verified** prescription plus explicit user confirmation of schedule slots and times.

## 4. Layer 3 — Grounded assistant (RAG)

- **Scope:** retrieval only reads the authenticated owner's data (optionally filtered to a selected `family_profile_id`). It cannot retrieve another user's data, and doctors cannot use the patient assistant; the doctor brief is gated separately.
- **Intent routing:** deterministic routing for common intents (emergency, medication/last lab/history/summary queries, record keyword search, small talk/unsupported). Unknown or ambiguous queries degrade to retrieval + a clear "I couldn't find this in your records" style response.
- **Source resolution:** answer sources are saved as `ai_message_sources` rows (`record_id`, `source_type`, `source_id`, `label`, `source_date`) and returned to the client so the UI can display citations.
- **Unverified data:** unverified prescriptions/extractions are either excluded or explicitly noted as unverified so they are not treated as facts. (Dedicated tests cover unverified-prescription handling.)
- **Generation modes:**
  - `local_retrieval` (no key): deterministic summaries of retrieved facts with citations.
  - `groq` (key configured): an LLM prompt constrained with the retrieved context; the response still stores `mode="groq"` and sources. Groq failures fall back to local retrieval and record a `fallback` run.
- **Language:** messages record `language` (default `en`; Urdu input supported in safety detection and responses where configured).

## 5. Layer 4 — Doctor AI brief and summary PDF

- `POST /api/doctor/patients/{patient_id}/ai-summary` and `GET .../summary/pdf` require the doctor to be verified **and** hold a `full_records` grant for the target profile. `specific_records` grants are rejected for these endpoints, because a partial-record brief could mislead.
- The brief aggregates conditions, allergies, medications, recent labs, consultations, and verified record data. Each item carries its source; the response reports the mode and is audited.
- The brief is decision support only and is not pushed into the patient's record as verified data.

## 6. Data minimization and privacy of AI telemetry

- `agent_runs`: agent name, status (`ok`/`fallback`/`error`/`blocked`), mode, **user id and record id only**, duration, and a non-sensitive ≤500-char detail. No prompts, no extracted text, no answers.
- `ai_message_sources` stores labels (record titles/test names) needed to display citations; message content is stored per user and deletable with the conversation.
- Assistant conversations are owner-scoped; `DELETE /api/ai/conversations/{id}` removes messages and sources.
- Groq requests (when enabled) are outbound HTTPS calls. For assistants, they contain only the user's question and the minimal retrieved context needed; for images/scanned PDFs, rendered page images are sent for transcription. No other users' data or credentials are included. Operators enabling Groq should review Groq's data-handling terms and obtain any required patient consent.
- API keys and secrets live only in backend environment variables and are never sent to the browser; `/api/auth/config` exposes booleans only.

## 7. What the AI deliberately does **not** do

- Does not diagnose conditions or assert a definitive cause of symptoms.
- Does not recommend prescription medications or doses; it may summarize medications recorded in verified data and remind the user to consult a clinician.
- Does not alter `verified_data`, prescriptions, medication schedules, or access permissions.
- Does not answer from other users' records, from the open internet, or from unverified extraction as if it were confirmed.
- Does not generate a response at all when emergency indicators are present.
- Does not claim a mode it did not use (no hidden/external AI in deterministic mode).

## 8. Failure handling

| Failure | Behavior |
| --- | --- |
| Groq timeout/error in extraction | Deterministic result used; `status=fallback` recorded |
| Groq timeout/error in assistant | Local retrieval answer with citations; run marked fallback |
| OCR binary missing | Honest `ocr_unavailable` status; PDF layer still used; user informed |
| Empty/failed extraction | Record retained with message; patient can enter/edit structured data and verify manually |
| No relevant records found | Assistant says it could not find supporting information; no invented answer |
| Safety classifier flags emergency | Fixed escalation response, generation skipped, flags stored |

## 9. Testing evidence

The pytest suite (`backend/tests/`) covers safety and AI behavior, including:

- `test_records_ai.py` — upload/extraction never verifies automatically; verification validates category payloads; uncertain data handling.
- `test_ai_assistant.py` — emergency escalation (including Urdu) with no generated content and correct mode metadata; RAG answers with citations from the owner's own data; unverified-prescription mention; owner isolation; deterministic mode behavior.
- `test_doctor_sharing.py` — doctor brief gated on `full_records` consent; no access after revocation.
- `test_units.py` — unit checks for OCR status honesty and extraction/format helpers.

## 10. Known AI limitations

- Deterministic extraction is optimized for common Pakistani prescription/lab layouts and can miss unusual formats; that is why verification is required and uncertain fields are flagged.
- Local retrieval answers are intentionally conservative and rule-based; richer natural-language answers require Groq.
- Emergency detection is keyword/phrase based and cannot catch every phrasing or language; the UI always includes the general "not a medical device" disclaimer and encourages urgent care when in doubt.
- No formal clinical validation study has been performed. This is not a regulated medical device.

## 11. Enhancement upgrade (2026-12-19)

### OCR & extraction safety
- **Preprocessing** (OpenCV grayscale/resize/denoise/deskew/adaptive threshold) is applied only to a derived image; the original uploaded file is preserved untouched.
- **Dual OCR verification** compares original vs processed transcriptions (confidence + similarity/agreement) and selects the higher-confidence text; low confidence (<55% default) or insufficient text triggers the configured **vision fallback** (Groq → Gemini). If no vision provider is available, low-confidence text is still clearly flagged for manual verification.
- **Field-level confidence and source text:** each extracted prescription medicine includes numeric per-field confidence scores and the original source line; verified prescription items persist `field_confidence` and `source_text` so the patient can audit what was extracted.
- **Pakistani notation:** `1+0+1`, BD, TDS, SOS, HS, `5/7`, `1/52`, `1/12` and Roman Urdu/Urdu instructions are parsed as informational hints only. Parsed schedules are **never** auto-created; medication schedules still require verified prescription data plus explicit patient confirmation of slots/times.
- **Lab printed range:** `range_status` (`Low`/`Normal`/`High`/`Unknown`) is computed **only** from the numerical reference range printed on the report. Printed flags are preserved separately; neither is presented as a diagnosis.
- **Lab explanations:** cached per test + language; deterministic explanations are always available. AI explanations are screened by the output safety rules before use.

### Multi-layer output safety
- Layer 1 deterministic rules screen for dosage advice, treatment direction, prescription/diagnosis claims (existing patterns).
- Layer 2 optional LLM verifier classifies draft output as `pass` / `warn` / `block`; it can only escalate severity and cannot override a deterministic block.
- Emergency detection (Layer 0) short-circuits before generation with outcome `emergency`.
- Outcomes are returned as `safety_outcome` (`pass`, `warn`, `block`, `emergency`); blocked drafts are replaced with the deterministic record-retrieval answer.

### Emergency detection expanded
- English, Urdu script and **Roman Urdu** emergency phrases are detected (e.g., `seene mein dard`, `saans nahi aa rahi`, `dil ka dora`, `behosh`, `khudkushi`, `zeher`, `falaaj`, `khoon beh raha`).
- Escalation guidance always includes **Rescue 1122** in Pakistan and adds Roman Urdu guidance when Roman Urdu is detected. No AI generation occurs on emergency paths.

### Grounded retrieval & conversation memory
- Intent detection combines with explicit SQL retrieval and BM25 ranking over encrypted chunks; only the authenticated owner's (or owned family profile's) records are searched.
- Conversation memory uses the previous **6 turns** (12 messages) for follow-up context; deterministic pronoun follow-ups can reuse the previous question. Memory is scoped to the user's own conversation.

### Provider failover, MockLLM and logging
- Automatic failover: Groq → Gemini → deterministic fallback, with separate `reasoning`, `fast` and `vision` model configuration and per-task model selection.
- **MockLLM development mode** (`AI_MODE=mock`) is clearly labelled in API responses (`mode: mockllm`), UI badges and answer text. It uses deterministic answers only and never pretends to be real AI.
- Privacy-aware logging stores provider/model/task/prompt/tokens/latency/status only — no patient text.
- Doctor briefs use the same safety verification and provider failover; deterministic fallback remains the default when no provider is configured.

### Tests added
`test_enhancements.py` verifies OCR fallback/dual verification, notation parsing, field confidence/source persistence, missed-dose rules, `.ics` export, printed range validation, explanation cache, encrypted BM25 retrieval, conversation memory, all four safety outcomes, Roman Urdu emergency responses, LLM log privacy/failover/MockLLM, bilingual/Urdu PDFs, and an end-to-end patient workflow.
