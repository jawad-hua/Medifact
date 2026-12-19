"""Intent detection + SQL retrieval + encrypted BM25 retrieval for patient records.

All retrieval is strictly scoped to `owner_user_id` and optional `family_profile_id`.
Sensitive chunk text is encrypted at rest with `services.crypto` (Fernet key derived
from SECRET_KEY) and decrypted only in-memory for scoring.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models import (
    Allergy,
    Consultation,
    LaboratoryReport,
    LaboratoryResult,
    MedicalCondition,
    MedicalRecord,
    Medication,
    MedicationSchedule,
    Prescription,
    RetrievalChunk,
)
from .crypto import content_hash, decrypt_text, encrypt_text
from .patient_data import family_filter, get_owned_family

TOKEN_RE = re.compile(r"[a-z0-9]+|[\u0600-\u06FF]{2,}", re.IGNORECASE)
STOPWORDS = {
    "what", "is", "are", "was", "were", "the", "a", "an", "my", "me", "i", "of", "to", "in", "on",
    "for", "and", "or", "do", "does", "did", "have", "has", "had", "please", "show", "tell", "about",
    "can", "you", "with", "from", "this", "that", "it", "be", "by", "at", "as", "if", "any", "there",
    "which", "when", "who", "how", "where",
}


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text or "") if len(t) >= 2 and t.lower() not in STOPWORDS]


def chunk_text(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    clean = re.sub(r"\n{3,}", "\n\n", (text or "").replace("\r", "\n")).strip()
    if not clean:
        return []
    if len(clean) <= size:
        return [clean]
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + size)
        if end < len(clean):
            cut = max(clean.rfind("\n", start, end), clean.rfind(". ", start, end))
            if cut > start + size // 2:
                end = cut + 1
        chunks.append(clean[start:end].strip())
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return [c for c in chunks if c]


# ----------------------------------------------------------------- intents
INTENT_PATTERNS: list[tuple[str, list[str]]] = [
    ("blood_group", [r"blood\s*group", r"بلڈ\s*گروپ"]),
    ("lab_comparison", [r"compar", r"changed?\s+between", r"difference\s+between", r"موازنہ"]),
    ("lab_results", [r"\bcbc\b", r"hemoglobin", r"haemoglobin", r"lab\s+result", r"laboratory", r"test\s+result",
                     r"creatinine", r"platelet", r"cholesterol", r"vitamin", r"لیبارٹری", r"ٹیسٹ"]),
    ("active_medications", [r"medicin", r"medication", r"tablet", r"drug", r"active\s+med", r"دوائی", r"ادویات"]),
    ("prescriptions", [r"prescription", r"\brx\b", r"نسخہ"]),
    ("allergies", [r"allerg", r"الرجی"]),
    ("conditions", [r"condition", r"disease", r"diagnos", r"بیماری"]),
    ("consultations", [r"consultation", r"doctor\s+visit", r"appointment", r"ڈاکٹر"]),
    ("history_summary", [r"summary", r"history", r"overview", r"brief", r"خلاصہ", r"تاریخ"]),
    ("record_search", [r"record", r"document", r"upload", r"report", r"file", r"ECG", r"x-ray", r"رپورٹ"]),
]


def detect_intent(question: str) -> str:
    low = (question or "").lower()
    if re.search(r"chest\s*pain|heart\s*attack|can'?t\s*breathe|cannot\s*breathe|stroke|suicid|overdose|"
                 r"seene?\s*(mein|me)\s*dard|saans\s*nahi|dil\s*ka\s*dora|behosh|khudkushi|zeher|falaaj|"
                 r"ہنگامی|ایمرجنسی", low):
        return "emergency"
    for intent, patterns in INTENT_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, low):
                return intent
    return "general"


# ----------------------------------------------------------------- SQL retrieval
def _sql_retrieval(db: Session, owner_user_id: str, family_profile_id: Optional[str], intent: str) -> list[dict]:
    """Explicit SQL retrieval scoped to the patient/family profile for the detected intent."""
    out: list[dict] = []
    if intent == "active_medications":
        meds = family_filter(db.query(Medication), Medication, owner_user_id, family_profile_id).filter(
            Medication.status == "active"
        ).all()
        for m in meds:
            scheds = db.query(MedicationSchedule).filter(
                MedicationSchedule.medication_id == m.id, MedicationSchedule.active.is_(True)
            ).all()
            out.append({
                "source_type": "medication", "source_id": m.id, "record_id": None,
                "label": f"Medication: {m.medicine_name} {m.strength or ''}".strip(),
                "date": m.start_date,
                "text": f"Active medication {m.medicine_name} {m.strength or ''}; dose {m.dose or 'not stated'}; "
                        f"frequency {m.frequency or 'not stated'}; duration {m.duration or 'not stated'}; "
                        f"route {m.route or 'not stated'}; schedule "
                        + (", ".join(f"{s.slot} {s.time_hm or ''}".strip() for s in scheds) or "as instructed"),
            })
    elif intent == "prescriptions":
        rx = family_filter(db.query(Prescription), Prescription, owner_user_id, family_profile_id).filter(
            Prescription.status.in_(["verified", "signed", "completed", "revised"])
        ).all()
        for p in rx:
            meds = "; ".join(f"{i.medicine_name} {i.strength or ''} {i.dose or ''} {i.frequency or ''}".strip() for i in p.items)
            out.append({
                "source_type": "prescription", "source_id": p.id, "record_id": p.record_id,
                "label": f"Prescription {p.prescription_code}", "date": p.prescription_date,
                "text": f"Prescription {p.prescription_code} dated {p.prescription_date or 'not recorded'}; "
                        f"doctor {p.doctor_name_text or 'not recorded'}; status {p.status}; medicines: {meds}",
            })
    elif intent in ("lab_results", "lab_comparison"):
        labs = family_filter(db.query(LaboratoryReport), LaboratoryReport, owner_user_id, family_profile_id).all()
        for lab in labs:
            results = db.query(LaboratoryResult).filter(LaboratoryResult.lab_report_id == lab.id).all()
            text = "; ".join(
                f"{r.test_name}: {r.result_value} {r.unit or ''} (ref {r.reference_range or 'not printed'}) "
                f"printed flag {r.abnormal_flag or 'none'}, range status {r.range_status or 'Unknown'}"
                for r in results
            )
            out.append({
                "source_type": "lab_report", "source_id": lab.id, "record_id": lab.record_id,
                "label": f"Lab report {lab.report_date or 'date not recorded'} - {lab.lab_name or 'laboratory'}",
                "date": lab.report_date or "",
                "text": f"Laboratory report {lab.report_date or 'not recorded'} from {lab.lab_name or 'not recorded'}: {text}",
            })
    elif intent == "allergies":
        rows = family_filter(db.query(Allergy), Allergy, owner_user_id, family_profile_id).all()
        for a in rows:
            out.append({
                "source_type": "allergy", "source_id": a.id, "record_id": None,
                "label": f"Allergy: {a.allergen}", "date": "",
                "text": f"Allergy to {a.allergen}; reaction {a.reaction or 'not stated'}; severity {a.severity or 'not stated'}; source {a.source}",
            })
    elif intent == "conditions":
        rows = family_filter(db.query(MedicalCondition), MedicalCondition, owner_user_id, family_profile_id).all()
        for c in rows:
            out.append({
                "source_type": "condition", "source_id": c.id, "record_id": None,
                "label": f"Condition: {c.name}", "date": c.diagnosed_date or "",
                "text": f"Condition {c.name}; status {c.status}; source {c.source}; diagnosed {c.diagnosed_date or 'not stated'}; notes {c.notes or 'none'}",
            })
    elif intent == "consultations":
        rows = family_filter(db.query(Consultation), Consultation, owner_user_id, family_profile_id).filter(
            Consultation.status == "finalized"
        ).all()
        for c in rows:
            out.append({
                "source_type": "consultation", "source_id": c.id, "record_id": None,
                "label": f"Consultation {c.consultation_date} - {c.doctor_name or 'clinician'}",
                "date": c.consultation_date,
                "text": f"Consultation on {c.consultation_date} by {c.doctor_name or 'clinician'}; complaint "
                        f"{c.chief_complaint or 'not recorded'}; assessment {c.assessment or 'not recorded'}; "
                        f"follow-up {c.follow_up_instructions or 'none'}",
            })
    elif intent in ("record_search", "general", "history_summary"):
        recs = family_filter(db.query(MedicalRecord), MedicalRecord, owner_user_id, family_profile_id).filter(
            MedicalRecord.is_deleted.is_(False)
        ).all()
        for r in recs:
            verified = r.verified_data or {}
            snippet = verified.get("summary") or (r.extracted_text or "")[:500]
            out.append({
                "source_type": "medical_record", "source_id": r.id, "record_id": r.id,
                "label": f"Record {r.record_code}: {r.title} ({r.category})",
                "date": r.document_date or "",
                "text": f"Record {r.title} ({r.category}) dated {r.document_date or 'not recorded'}; "
                        f"status {r.processing_status}; content: {snippet}",
            })
    return out


# ----------------------------------------------------------------- encrypted chunks
def _chunk_rows(owner_user_id: str, family_profile_id: Optional[str], items: list[dict]) -> list[dict]:
    rows: list[dict] = []
    for it in items:
        text = (it.get("text") or "").strip()
        if not text:
            continue
        pieces = chunk_text(text)
        for idx, piece in enumerate(pieces):
            rows.append({
                "owner_user_id": owner_user_id,
                "family_profile_id": family_profile_id,
                "record_id": it.get("record_id") if it.get("source_type") in ("medical_record", "lab_report", "prescription") else None,
                "source_type": it.get("source_type") or "medical_record",
                "source_id": it.get("source_id"),
                "label": (it.get("label") or "")[:300] or None,
                "chunk_index": idx,
                "encrypted_content": encrypt_text(piece),
                "content_hash": content_hash(piece),
                "token_count": len(tokenize(piece)),
            })
    return rows


def sync_patient_chunks(db: Session, owner_user_id: str, family_profile_id: Optional[str],
                        items: list[dict]) -> int:
    """Keep encrypted retrieval chunks in sync with the patient's current context items."""
    desired = _chunk_rows(owner_user_id, family_profile_id, items)
    q = db.query(RetrievalChunk).filter(RetrievalChunk.owner_user_id == owner_user_id)
    if family_profile_id:
        q = q.filter(RetrievalChunk.family_profile_id == family_profile_id)
    else:
        q = q.filter(RetrievalChunk.family_profile_id.is_(None))
    existing = q.all()
    existing_hashes = Counter((c.source_type, c.source_id, c.chunk_index, c.content_hash) for c in existing)
    desired_hashes = Counter((r["source_type"], r["source_id"], r["chunk_index"], r["content_hash"]) for r in desired)
    if existing_hashes == desired_hashes:
        return len(existing)
    for row in existing:
        db.delete(row)
    db.flush()
    for r in desired:
        db.add(RetrievalChunk(**r))
    db.flush()
    return len(desired)


def sync_record_chunks(db: Session, rec: MedicalRecord) -> int:
    """Index a single medical record's content into encrypted retrieval chunks."""
    data = rec.verified_data or (rec.ai_analysis or {}).get("fields") or {}
    parts = [f"{rec.category} document '{rec.title}' dated {rec.document_date or 'not recorded'}"]
    if isinstance(data, dict):
        if data.get("summary"):
            parts.append(str(data["summary"]))
        if isinstance(data.get("medicines"), list):
            parts.append("; ".join(
                f"{m.get('medicine_name')} {m.get('strength') or ''} {m.get('dose') or ''} "
                f"{m.get('frequency') or ''} {m.get('duration') or ''} {m.get('special_instructions') or ''}".strip()
                for m in data["medicines"] if isinstance(m, dict)
            ))
        if isinstance(data.get("results"), list):
            parts.append("; ".join(
                f"{r.get('test_name')}: {r.get('result_value')} {r.get('unit') or ''} "
                f"ref {r.get('reference_range') or 'not printed'} status {r.get('range_status') or r.get('abnormal_flag') or 'not flagged'}"
                for r in data["results"] if isinstance(r, dict)
            ))
    if rec.extracted_text:
        parts.append(rec.extracted_text[:6000])
    text = "\n".join(p for p in parts if p)
    label = f"Record {rec.record_code}: {rec.title} ({rec.category})"
    rows = _chunk_rows(rec.owner_user_id, rec.family_profile_id, [{
        "source_type": "medical_record", "source_id": rec.id, "record_id": rec.id,
        "label": label, "text": text,
    }])
    existing = db.query(RetrievalChunk).filter(
        RetrievalChunk.owner_user_id == rec.owner_user_id, RetrievalChunk.record_id == rec.id
    ).all()
    for c in existing:
        db.delete(c)
    db.flush()
    for r in rows:
        db.add(RetrievalChunk(**r))
    db.flush()
    return len(rows)


# ----------------------------------------------------------------- BM25
def bm25_rank(documents: list[dict], query: str, limit: int = 8) -> list[dict]:
    """BM25Okapi ranking over documents with `text` field. Returns docs with score."""
    q_tokens = tokenize(query)
    if not q_tokens or not documents:
        return []
    tokenized = [tokenize(f"{d.get('label') or ''} {d.get('text') or ''}") for d in documents]
    n = len(documents)
    avgdl = sum(len(t) for t in tokenized) / max(1, n)
    df: Counter = Counter()
    for toks in tokenized:
        for t in set(toks):
            df[t] += 1
    k1, b = 1.5, 0.75
    scored: list[dict] = []
    for doc, toks in zip(documents, tokenized):
        if not toks:
            continue
        tf = Counter(toks)
        score = 0.0
        dl = len(toks)
        for term in set(q_tokens):
            if term not in tf:
                continue
            df_t = df.get(term, 0)
            idf = math.log(1 + (n - df_t + 0.5) / (df_t + 0.5))
            f = tf[term]
            score += idf * (f * (k1 + 1)) / (f + k1 * (1 - b + b * dl / max(1.0, avgdl)))
        if score > 0:
            scored.append({**doc, "score": round(score, 4)})
    scored.sort(key=lambda d: d["score"], reverse=True)
    return scored[:limit]


def _load_chunk_documents(db: Session, owner_user_id: str, family_profile_id: Optional[str],
                          items: list[dict]) -> list[dict]:
    sync_patient_chunks(db, owner_user_id, family_profile_id, items)
    q = db.query(RetrievalChunk).filter(RetrievalChunk.owner_user_id == owner_user_id)
    if family_profile_id:
        q = q.filter(RetrievalChunk.family_profile_id == family_profile_id)
    else:
        q = q.filter(RetrievalChunk.family_profile_id.is_(None))
    docs: list[dict] = []
    for c in q.order_by(RetrievalChunk.created_at.asc()).all():
        text = decrypt_text(c.encrypted_content or "")
        if not text:
            continue
        docs.append({
            "chunk_id": c.id, "source_type": c.source_type, "source_id": c.source_id,
            "record_id": c.record_id, "label": c.label or c.source_type,
            "text": text, "chunk_index": c.chunk_index, "encrypted_at_rest": True,
        })
    return docs


def retrieve_medical(db: Session, owner_user_id: str, family_profile_id: Optional[str], question: str,
                     *, items: Optional[list[dict]] = None, limit: int = 8) -> dict:
    """Combine intent detection, SQL retrieval and encrypted-chunk BM25 retrieval."""
    if family_profile_id:
        get_owned_family(db, owner_user_id, family_profile_id)
    intent = detect_intent(question)
    sql_results = _sql_retrieval(db, owner_user_id, family_profile_id, intent)
    from .agents import build_context_items
    from .patient_data import collect_patient_context

    if items is None:
        ctx = collect_patient_context(db, owner_user_id, family_profile_id)
        items = build_context_items(ctx)
    docs = _load_chunk_documents(db, owner_user_id, family_profile_id, items)
    bm25_results = bm25_rank(docs, question, limit=limit)

    # Merge: intent-specific SQL hits first, then BM25 hits, deduplicated by source.
    merged: list[dict] = []
    seen: set[tuple] = set()
    for r in sql_results:
        key = (r.get("source_type"), r.get("source_id"), (r.get("text") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        merged.append({**r, "retrieval": "sql_intent", "score": 1.0})
    for r in bm25_results:
        key = (r.get("source_type"), r.get("source_id"), (r.get("text") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        merged.append({**r, "retrieval": "bm25"})
    if intent == "blood_group":
        # Blood group is a profile scalar, handled by SQL/profile context already.
        pass
    return {
        "intent": intent,
        "sql_results": sql_results[:limit],
        "bm25_results": bm25_results,
        "results": merged[:max(limit, 1) * 2],
        "chunk_count": len(docs),
    }
