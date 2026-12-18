# MediFact AI — Documentation

Start with the root [README.md](../README.md) for features and quick start. This folder contains the detailed engineering documentation.

| Document | Read it when you want to… |
| --- | --- |
| [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md) | Understand how the frontend, backend, services, storage, auth, and key flows fit together |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | See every table, its columns, keys, constraints, and ownership rules |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | Call the API: conventions, auth, and every endpoint by router |
| [SECURITY.md](SECURITY.md) | Understand authn/authz, consent, audit, file handling, and the production hardening checklist |
| [AI_SAFETY.md](AI_SAFETY.md) | Understand extraction guardrails, emergency triage, grounded answers, and PHI minimization |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Trace what was built in each phase and which bugs were fixed |
| [TESTING_REPORT.md](TESTING_REPORT.md) | See the test inventory, latest results, and how to rerun checks |
| [PROJECT_STATE.md](PROJECT_STATE.md) | Get a snapshot of what is complete, what is limited, and what comes next |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Fix common setup, auth, port, OCR, QR, and build problems |

Companion document: [report.md](../report.md) is the living phase tracker.

## Conventions used in these docs

- Paths are relative to the repository root unless stated otherwise.
- "Verified doctor" means a doctor whose `doctor_profiles.verification_status == "verified"`.
- "Owner" means the patient `users.id` stored as `owner_user_id` on every clinical row (the account holder, even for family profiles).
- API examples assume the backend on `http://localhost:8000` and the frontend on `http://localhost:3000`.
