# Database Schema

- **Engine:** SQLAlchemy 2 ORM, defined in `backend/app/models.py`.
- **Default database:** SQLite at `backend/medifact.db` (`DATABASE_URL`). PostgreSQL works with the same models via `postgresql+psycopg://...`.
- **Creation:** tables are created on startup by `Base.metadata.create_all` (`init_db`). Alembic is listed in `requirements.txt` but no migration versions are checked in yet — treat the models as the source of truth.
- **Primary keys:** all tables use a string UUID (`String(36)`, Python-generated) except composite uniqueness constraints noted below.
- **Timestamps:** timezone-aware UTC (`DateTime(timezone=True)`), default `utcnow`; many tables have `onupdate=utcnow`.
- **Ownership rule:** clinical rows store `owner_user_id` = the patient account holder's `users.id`. `family_profile_id` (nullable) partitions that holder's data by family member; `NULL` means the holder themselves.
- **Soft deletes:** `medical_records.is_deleted`; most other deletes are hard deletes or status transitions.
- **JSON columns:** used for structured payloads (`ocr_meta`, `ai_analysis`, `verified_data`, `record_ids`, `agent_trace`, `safety_flags`, `uncertain_fields`).

## Entity overview

```
users ──1:1── patient_profiles
  │  └─1:1── doctor_profiles ──1:N── doctor_verifications
  ├─1:N── family_profiles (owner_user_id)
  ├─1:N── medical_records (owner_user_id) ──1:N── medical_documents
  │           ├─1:N── prescriptions / prescription_items
  │           └─0:1── laboratory_reports / laboratory_results
  ├─1:N── prescriptions, medications ──1:N── medication_schedules ──1:N── medication_adherence
  ├─1:N── consultations ──1:N── consultation_notes
  ├─1:N── medical_conditions, allergies, health_activities, notifications
  ├─1:N── access_permissions ──1:N── access_audit_logs
  ├─1:N── qr_access_tokens, doctor_invitations, appointments
  └─1:N── ai_conversations ──1:N── ai_messages ──1:N── ai_message_sources
```

## Tables (29)

### Identity and profiles

#### `users`
| Column | Type / notes |
| --- | --- |
| `id` | PK, UUID string |
| `email` | unique, indexed, not null |
| `google_sub` | unique, nullable (Google subject id) |
| `name`, `picture_url` | nullable profile display fields |
| `role` | `patient` / `doctor`, indexed |
| `is_active` | bool default true |
| `created_at`, `updated_at` | timestamps |
| `last_login_at` | nullable |

Relationships: 1:1 `patient_profile`, 1:1 `doctor_profile` (cascade delete).

#### `patient_profiles`
`id` PK; `user_id` FK→`users.id` unique, cascade; `patient_code` unique indexed; `full_name`; `date_of_birth` (`yyyy-mm-dd` string, nullable); `age_years`; `gender`; `blood_group`; `phone`; `city`; `photo_url`; `emergency_contact_name`; `emergency_contact_phone`; `onboarding_complete` (bool, default false); `created_at`, `updated_at`.

#### `doctor_profiles`
`id` PK; `user_id` FK→`users.id` unique, cascade; `doctor_code` unique indexed; `full_name`; `photo_url`; `qualification`; `specialty`; `pmdc_number` (unique, indexed, nullable); `clinic_name`; `clinic_address`; `contact_phone`; `contact_email`; `experience_years`; `consultation_hours`; `verification_status` (`pending` / `verified` / `rejected`, indexed, default `pending`); `verification_notes`; `onboarding_complete`; `submitted_at`; `reviewed_at`; `reviewed_by`; `created_at`, `updated_at`.

#### `doctor_verifications`
History of credential reviews. `id` PK; `doctor_id` FK→`doctor_profiles.id` cascade, indexed; `action` (`submitted` / `approved` / `rejected` / `resubmitted`); `status`; `notes`; `performed_by`; `created_at`.

#### `family_profiles`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `member_code` unique indexed; `full_name` not null; `relation` (e.g. father, mother, spouse, child, other); `date_of_birth`; `age_years`; `gender`; `blood_group`; `is_minor` bool; `guardian_name`; `guardian_consent` bool; `notes`; `created_at`, `updated_at`. Extra index `ix_family_owner(owner_user_id)`.

### Clinical records and documents

#### `medical_records`
| Column | Notes |
| --- | --- |
| `id` | PK |
| `record_code` | unique indexed, human-readable |
| `owner_user_id` | FK→`users.id` cascade, indexed |
| `family_profile_id` | FK→`family_profiles.id` cascade, nullable, indexed |
| `category` | indexed (`prescription`, `lab_report`, `imaging`, `discharge`, `other` etc. — see `RECORD_CATEGORIES`) |
| `title` | default "Medical document" |
| `document_date` | `yyyy-mm-dd` string, indexed, nullable |
| `uploaded_at` | timestamp |
| `processing_status` | indexed (`uploaded`, `processing`, `extracted`, `needs_verification`, `verified`, `failed`, OCR-unavailable states) |
| `extracted_text` | original OCR/extracted text, never modified by verification |
| `ocr_meta` | JSON (method, pages, status, messages) |
| `ai_analysis` | JSON raw deterministic/Groq analysis |
| `verified_data` | JSON human-confirmed structured data (null until verified) |
| `processing_message` | explanation of fallbacks/errors |
| `source` | `upload` / `manual` / `doctor` / `consultation` |
| `created_by_user_id` | FK→`users.id` SET NULL |
| `verified_at`, `verified_by_user_id` | verification stamp |
| `record_date_source` | `ai_extracted` / `patient` / `doctor` |
| `is_deleted` | bool, indexed |
| `created_at`, `updated_at` | timestamps |

Indexes: `ix_records_owner_family(owner_user_id, family_profile_id)`, `ix_records_owner_date(owner_user_id, document_date)`. Relationship: 1:N `documents`.

#### `medical_documents`
`id` PK; `record_id` FK→`medical_records.id` cascade, indexed; `filename_original`; `storage_key` (opaque private key, never a public URL); `mime_type`; `size_bytes`; `sha256` (64 hex chars); `page_count`; `uploaded_by_user_id` FK→`users.id` SET NULL; `created_at`.

### Prescriptions and medications

#### `prescriptions`
`id` PK; `prescription_code` unique indexed; `record_id` FK→`medical_records.id` SET NULL, nullable, indexed; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id` (soft reference, indexed); `doctor_user_id` FK→`users.id` SET NULL, indexed; `doctor_name_text`; `doctor_pmdc_text`; `patient_name`; `prescription_date` (`yyyy-mm-dd`, indexed); `status` (indexed): `draft` / `awaiting_patient_confirmation` / `verified` / `signed` / `revised` / `completed` / `cancelled`; `version` (int, default 1); `parent_prescription_id` FK→`prescriptions.id` SET NULL (revision chain); `consultation_id` FK→`consultations.id` SET NULL; `notes`; `follow_up_date`; `signature_name`; `signed_at`; `created_by_user_id`; `created_by_role` (default `patient`); `created_at`, `updated_at`.

#### `prescription_items`
`id` PK; `prescription_id` FK→`prescriptions.id` cascade, indexed; `medicine_name` not null; `strength`; `dose`; `frequency`; `duration`; `route`; `special_instructions`; `uncertain_fields` JSON; `verified` bool default false; `sort_order` int. Ordered by `sort_order`.

#### `medications`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id` indexed; `prescription_item_id` FK→`prescription_items.id` SET NULL, indexed; `medicine_name`; `strength`; `dose`; `frequency`; `duration`; `route`; `special_instructions`; `start_date`; `end_date`; `status` (`active` / `paused` / `completed` / `archived`, indexed); `source` (`prescription_verified` / `manual`); `created_at`, `updated_at`. Relationship: 1:N `schedules`.

#### `medication_schedules`
`id` PK; `medication_id` FK→`medications.id` cascade, indexed; `slot` (`morning` / `afternoon` / `evening` / `night` / `custom`); `time_hm` `HH:MM` 24h nullable, explicitly confirmed by patient; `label`; `active` bool; `created_at`. Relationship to `Medication`.

#### `medication_adherence`
`id` PK; `schedule_id` FK→`medication_schedules.id` cascade, indexed; `medication_id` FK→`medications.id` cascade, indexed; `owner_user_id` FK→`users.id` cascade, indexed; `dose_date` `yyyy-mm-dd`, indexed; `status` (`pending` / `taken` / `missed` / `skipped`); `taken_at`; `note`; `recorded_at`. Unique constraint `uq_adherence_schedule_date(schedule_id, dose_date)`.

### Laboratory reports

#### `laboratory_reports`
`id` PK; `record_id` FK→`medical_records.id` SET NULL, indexed; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id` indexed; `lab_name`; `report_date` indexed; `summary`; `created_at`. 1:N `results` (cascade).

#### `laboratory_results`
`id` PK; `lab_report_id` FK→`laboratory_reports.id` cascade, indexed; `test_name`; `test_name_normalized` indexed (used for trend grouping); `result_value`; `unit`; `reference_range`; `abnormal_flag` (only flags printed on the report); `uncertain` bool; `source_text`.

### Consultations, conditions, allergies, activities

#### `consultations`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id` indexed; `patient_profile_id` FK→`patient_profiles.id` SET NULL; `doctor_user_id` FK→`users.id` SET NULL, indexed; `doctor_profile_id` FK→`doctor_profiles.id` SET NULL, indexed; `doctor_name`; `consultation_date` not null, indexed; `chief_complaint`; `relevant_history`; `examination_notes`; `assessment` (clinician-confirmed); `follow_up_instructions`; `follow_up_date` indexed; `status` (`draft` / `finalized`); `created_at`, `updated_at`. 1:N `notes`.

#### `consultation_notes`
`id` PK; `consultation_id` FK→`consultations.id` cascade, indexed; `section` (default `note`); `content` not null; `author_user_id` FK→`users.id` SET NULL; `created_at`.

#### `medical_conditions`
`id` PK; `owner_user_id` cascade indexed; `family_profile_id` indexed; `name`; `diagnosed_date`; `status` (`active` / `resolved`); `source` (`patient_reported` / `clinician_confirmed`); `notes`; `recorded_by_user_id` SET NULL; `created_at`.

#### `allergies`
`id` PK; `owner_user_id` cascade indexed; `family_profile_id` indexed; `allergen`; `reaction`; `severity`; `source`; `created_at`.

#### `health_activities`
`id` PK; `owner_user_id` cascade indexed; `family_profile_id` indexed; `activity_type` indexed (`walking_minutes`, `exercise_minutes`, `sleep_hours`, `water_glasses`, `weight_kg`, `bp_systolic`, `bp_diastolic`, `heart_rate`, `observation`); `value` float; `unit`; `note`; `recorded_at` indexed; `created_at`.

### Consent, sharing, and audit

#### `access_permissions`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id` indexed; `doctor_user_id` FK→`users.id` cascade, indexed; `doctor_profile_id` FK→`doctor_profiles.id` SET NULL; `scope` (`full_records` / `specific_records`); `record_ids` JSON (specific records only); `grant_reason`; `granted_via` (`manual` / `invitation` / `qr`); `granted_at`; `expires_at` nullable; `revoked_at`, `revoked_by_user_id`; `status` (`active` / `revoked` / `expired`, indexed); `created_by_user_id`. Extra index `ix_permission_owner_doctor(owner_user_id, doctor_user_id)`.

#### `access_audit_logs`
`id` PK; `permission_id` FK→`access_permissions.id` SET NULL; `actor_user_id` FK→`users.id` SET NULL, indexed; `actor_role`; `action` indexed (e.g. `permission_granted`, `permission_updated`, `permission_revoked`, `view_profile`, `view_record`, `view_records_listing`, `download_document`, `access_denied`, `qr_created`, `qr_redeemed`, `qr_revoked`, `consultation_created`, export/delete actions); `resource_type`; `resource_id`; `patient_owner_user_id` indexed; `ip_address`; `user_agent`; `detail` (non-sensitive text); `created_at` indexed.

#### `qr_access_tokens`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id`; `token_hash` unique indexed (SHA-256 of the raw token); `token_prefix` (first 6 chars for display only); `scope` (`full_records` / `specific_records`); `record_ids` JSON; `permission_minutes` (default 30); `expires_at` not null; `max_uses` (default 1); `used_count`; `revoked_at`; `created_at`. The raw token is returned only once at creation.

#### `notifications`
`id` PK; `user_id` FK→`users.id` cascade, indexed; `title`; `body`; `kind` (default `system`); `link`; `read_at`; `created_at` indexed.

### AI

#### `ai_conversations`
`id` PK; `user_id` FK→`users.id` cascade, indexed; `role_context` (default `patient`); `title` (default "New conversation"); `created_at`, `updated_at`. 1:N `messages`.

#### `ai_messages`
`id` PK; `conversation_id` FK→`ai_conversations.id` cascade, indexed; `sender` (`user` / `assistant`); `content`; `language` (default `en`); `mode` (`groq` / `local_retrieval`); `agent_trace` JSON; `safety_flags` JSON; `disclaimer`; `created_at`. 1:N `sources`.

#### `ai_message_sources`
`id` PK; `message_id` FK→`ai_messages.id` cascade, indexed; `record_id` FK→`medical_records.id` SET NULL; `source_type` (`medical_record` / `lab_report` / `prescription` / `medication` / `consultation` / `profile`); `source_id`; `label`; `source_date`; `created_at`.

#### `agent_runs`
Execution metadata only — **deliberately does not store medical content**. `id` PK; `agent_name` indexed; `status` (`ok` / `fallback` / `error` / `blocked`); `mode` (`groq` / `deterministic` / `local_retrieval`); `user_id` indexed; `record_id` indexed; `duration_ms`; `detail` (≤500 chars non-sensitive summary); `created_at` indexed.

### Doctor workflow

#### `doctor_invitations`
`id` PK; `doctor_user_id` FK→`users.id` cascade, indexed; `doctor_profile_id` FK→`doctor_profiles.id` SET NULL; `email` not null, indexed; `patient_name`; `invite_code` unique indexed; `note`; `status` indexed (`pending` / `accepted` / `declined` / `cancelled` / `expired`); `expires_at`; `responded_at`; `created_at`.

#### `appointments`
`id` PK; `owner_user_id` FK→`users.id` cascade, indexed; `family_profile_id`; `doctor_user_id` FK→`users.id` SET NULL, indexed; `doctor_profile_id` FK→`doctor_profiles.id` SET NULL; `scheduled_at` not null; `reason`; `status` (default `confirmed`; `requested` / `confirmed` / `completed` / `cancelled`); `created_by_user_id`; `created_at`.

## Referential integrity summary

| Child → parent | Delete behavior |
| --- | --- |
| profiles, records, prescriptions, medications, consultations, conditions, allergies, activities, permissions, QR tokens, notifications, conversations, invitations, appointments → `users` | CASCADE |
| `medical_records`, `family_profiles`, `medications`, `prescriptions`, `consultations`, `laboratory_reports`, `activities` → `family_profile_id` | `medical_records` has FK CASCADE; the other `family_profile_id` columns are indexed soft references enforced in application logic |
| `medical_documents`, `prescription_items`, `consultation_notes`, `laboratory_results`, `medication_schedules`, `medication_adherence`, `ai_messages`, `ai_message_sources` → parent | CASCADE |
| `prescriptions.record_id`, `prescriptions.consultation_id`, `prescriptions.parent_prescription_id`, `consultations.patient_profile_id`, `laboratory_reports.record_id`, `medications.prescription_item_id`, `doctor_invitations.doctor_profile_id`, `appointments.doctor_*`, `ai_message_sources.record_id`, `access_audit_logs.permission_id` | SET NULL (history survives parent deletion) |
| `created_by_user_id`, `verified_by_user_id`, `uploaded_by_user_id`, `actor_user_id`, `author_user_id`, `recorded_by_user_id` → `users` | SET NULL |

## Status constants (quick reference)

- Verification: `pending`, `verified`, `rejected`.
- Record processing: upload/processing/extraction/verification states; OCR-unavailable and failure states are surfaced to the UI.
- Prescription: `draft` → `signed` (doctor) / patient-upload path uses `awaiting_patient_confirmation` → `verified`; revisions mark the old row `revised`; also `completed`, `cancelled`.
- Permission: `active`, `revoked`, `expired` (expired is computed from `expires_at`).
- Invitation: `pending`, `accepted`, `declined`, `cancelled`, `expired`.
- Appointment: `requested`, `confirmed`, `completed`, `cancelled`.
- Adherence: `pending`, `taken`, `missed`, `skipped`.
- Medication: `active`, `paused`, `completed`, `archived`.
- AI run: `ok`, `fallback`, `error`, `blocked`; mode `groq`, `gemini`, `mockllm`, `deterministic`, `local_retrieval`.
- Lab range status: `Low`, `Normal`, `High`, `Unknown` (computed only from the numerical printed reference range).
- Safety outcomes: `pass`, `warn`, `block`, `emergency`.

## Enhancement upgrade migrations (2026-12-19)

### Additive columns on existing tables
| Table | New columns |
| --- | --- |
| `users` | `failed_login_attempts` (int, default 0), `locked_until` (timestamp), `last_activity_at` (timestamp), `preferred_language` (varchar 10, default `'en'`), `preferences` (JSON) |
| `medical_documents` | `ocr_confidence` (float) |
| `prescription_items` | `field_confidence` (JSON), `source_text` (TEXT) |
| `laboratory_results` | `range_status` (varchar 20) |

### New tables (33 total)
#### `lab_explanations`
| Column | Type / notes |
| --- | --- |
| `id` | PK UUID |
| `test_name_normalized` | indexed, not null; unique together with `language` |
| `language` | `en` / `ur` |
| `explanation` | TEXT |
| `source` | `deterministic` / `groq` / `gemini` / `mockllm` |
| `model` | nullable model id |
| `created_at`, `updated_at` | timestamps |

#### `llm_logs` (privacy-aware metadata only — no patient text or prompts)
| Column | Type / notes |
| --- | --- |
| `id` | PK UUID |
| `provider` | `groq` / `gemini` / `mockllm` / `none`, indexed |
| `model`, `task`, `prompt_name` | model id, `reasoning`/`fast`/`vision`, prompt label |
| `user_id` | nullable, indexed |
| `input_tokens`, `output_tokens`, `total_tokens` | nullable integers |
| `latency_ms` | nullable integer |
| `status` | `ok` / `error` / `no_provider` |
| `error_type` | e.g. `quota_exhausted`, `timeout`, `auth_error` |
| `created_at` | indexed timestamp |

#### `retrieval_chunks` (encrypted BM25 corpus)
| Column | Type / notes |
| --- | --- |
| `id` | PK UUID |
| `owner_user_id` | FK users ON DELETE CASCADE, indexed |
| `family_profile_id` | nullable, indexed with owner |
| `record_id` | FK medical_records ON DELETE CASCADE, nullable, indexed |
| `source_type`, `source_id` | origin type and id |
| `label` | non-sensitive display label |
| `chunk_index` | integer |
| `encrypted_content` | `enc:v1:` Fernet ciphertext (never plaintext) |
| `content_hash` | SHA-256 of plaintext chunk for change detection |
| `token_count` | integer |
| `created_at` | timestamp |

### Migration mechanism
`app/migrations.py` runs idempotently at startup after `Base.metadata.create_all`: it creates `schema_migrations`, inspects existing columns, adds missing columns with `ALTER TABLE ... ADD COLUMN`, and records each migration id. New tables are created by `create_all`. Applied automatically on `backend/medifact.db` and fresh databases.
