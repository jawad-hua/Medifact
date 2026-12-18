"""MediFact AI agents: orchestrator, records, prescription, medication, laboratory,
personal assistant, doctor assistant and safety agents.

Design rules:
  * Deterministic work never calls an LLM.
  * Groq is optional; every AI feature has a deterministic retrieval fallback.
  * The assistant only reads the authenticated owner's records (or explicitly
    consented records) and always reports sources and dates.
  * Agent execution logs store metadata only - never medical content.
"""
from __future__ import annotations

import re
import time
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models import AgentRun, User
from .extractors import classify_document, extract_document, groq_available, parse_date_flexible
from .patient_data import collect_patient_context

DISCLAIMER_EN = (
    "This information is retrieved from your own medical records and is not a diagnosis or treatment advice. "
    "Consult a qualified clinician for medical decisions."
)
DISCLAIMER_UR = (
    "یہ معلومات آپ کے اپنے طبی ریکارڈ سے حاصل کی گئی ہیں۔ یہ تشخیص یا علاج کا مشورہ نہیں۔ "
    "طبی فیصلوں کے لیے مستند ڈاکٹر سے رجوع کریں۔"
)

EMERGENCY_TERMS = [
    "chest pain", "heart attack", "can't breathe", "cannot breathe", "difficulty breathing", "shortness of breath",
    "severe bleeding", "bleeding heavily", "unconscious", "fainted", "stroke", "seizure", "suicide", "suicidal",
    "kill myself", "end my life", "self harm", "self-harm", "overdose", "poisoning", "anaphylaxis", "throat swelling",
    "سینے میں درد", "دل کا دورہ", "سانس لینے میں",
    "سانس نہیں", "شدید خون", "بے ہوش", "خودکشی", "زہر", "فالج",
]

URDU_INTENT_WORDS = {
    "دوا": "medicine", "دوائی": "medicine", "ادویات": "medicine", "رپورٹ": "report", "رپورٹس": "report",
    "نسخہ": "prescription", "خون": "blood", "بلڈ": "blood", "آخری": "last", "تشخیص": "diagnosis",
    "الرجی": "allergy", "بیماری": "condition", "خلاصہ": "summary", "تاریخ": "history", "ڈاکٹر": "doctor",
    "لیب": "lab", "ٹیسٹ": "test", "نتیجہ": "result", "سمجھائیں": "explain", "اردو": "urdu", "صبح": "morning",
    "شام": "evening", "رات": "night",
}

STOPWORDS = {
    "what", "was", "were", "when", "did", "the", "my", "me", "i", "is", "are", "a", "an", "of", "to", "in", "on",
    "for", "and", "or", "show", "tell", "about", "please", "can", "you", "do", "does", "have", "has", "had",
    "previous", "last", "latest", "report", "reports", "result", "results", "please", "summarize", "summary",
    "history", "explain", "simple", "this", "that", "between", "two", "uploaded", "find", "give", "get", "list",
    "currently", "active", "marked", "medical", "records", "record", "prepare", "which", "were", "there",
}


# ------------------------------------------------------------------ logging
def log_agent_run(
    db: Session,
    agent_name: str,
    *,
    status: str = "ok",
    mode: Optional[str] = None,
    user_id: Optional[str] = None,
    record_id: Optional[str] = None,
    duration_ms: Optional[int] = None,
    detail: Optional[str] = None,
) -> None:
    db.add(
        AgentRun(
            agent_name=agent_name, status=status, mode=mode, user_id=user_id, record_id=record_id,
            duration_ms=duration_ms, detail=(detail or "")[:500] or None,
        )
    )
    db.flush()


# ------------------------------------------------------------------ safety agent
def detect_emergency(question: str) -> bool:
    low = (question or "").lower()
    return any(term in low for term in EMERGENCY_TERMS)


def safety_review_extraction(analysis: dict) -> dict:
    """Safety Agent: reviews an extraction proposal before it is shown to the patient."""
    flags: list[str] = []
    fields = analysis.get("fields", {}) or {}
    category = analysis.get("detected_category")
    uncertain_count = 0
    if category == "prescription":
        meds = fields.get("medicines") or []
        if not meds:
            flags.append("No medicines could be extracted; manual entry required.")
        for med in meds:
            uf = med.get("uncertain_fields") or []
            uncertain_count += len(uf)
            if uf:
                flags.append(
                    f"Medicine '{med.get('medicine_name', 'unknown')}': uncertain field(s) {', '.join(map(str, uf))}."
                )
        if not fields.get("doctor_name"):
            flags.append("Doctor name is missing.")
        if not fields.get("prescription_date"):
            flags.append("Prescription date is missing.")
    elif category == "lab_report":
        results = fields.get("results") or []
        if not results:
            flags.append("No laboratory values could be extracted; manual entry required.")
        for r in results:
            if r.get("uncertain"):
                uncertain_count += 1
                flags.append(f"Result '{r.get('test_name', 'unknown')}' is missing a unit or reference range.")
        if not fields.get("report_date"):
            flags.append("Report date is missing.")
    else:
        if not fields.get("summary"):
            flags.append("No readable summary could be produced.")

    flags.extend(fields.get("warnings") or [])
    return {
        "flags": list(dict.fromkeys(flags)),
        "uncertain_field_count": uncertain_count,
        "requires_review": True,
        "verified": False,
        "note": "Extraction is an unverified proposal. Original document and extracted text are preserved separately.",
    }


OUTPUT_UNSAFE_PATTERNS = [
    (r"\b(increase|decrease|double|halve|stop|start|change|adjust|reduce|raise)\b[^.\n]{0,40}\b(dose|dosage|medication|medicine|tablet|capsule|insulin)\b", "possible_dosage_advice"),
    (r"\byou\s+(should|must|need to)\s+(take|start|stop|use|apply)\b", "possible_treatment_direction"),
    (r"\b(i|we)\s+(prescribe|recommend|diagnose)\b", "possible_prescription_or_diagnosis"),
    (r"\b(this|it)\s+(confirms|proves)\s+(that\s+)?you\s+have\b", "possible_diagnosis_claim"),
    (r"\byou\s+definitely\s+have\b", "possible_diagnosis_claim"),
]


def safety_check_output(text: str) -> list[str]:
    """Safety Agent: screens generated clinical text for unsafe directives."""
    flags = []
    for pattern, flag in OUTPUT_UNSAFE_PATTERNS:
        if re.search(pattern, text or "", re.I):
            flags.append(flag)
    return list(dict.fromkeys(flags))


# ------------------------------------------------------------------ document pipeline
def run_document_pipeline(
    db: Session, *, text: str, category_hint: Optional[str], user_id: Optional[str], record_id: Optional[str]
) -> dict:
    """Orchestrator: Records Agent -> Prescription/Lab Agent -> Safety Agent."""
    trace: list[dict] = []
    operations = 0

    t0 = time.time()
    detected = classify_document(text, category_hint)
    operations += 1
    trace.append({"agent": "RecordsAgent", "status": "ok", "mode": "deterministic", "detail": f"classified as {detected}"})
    log_agent_run(db, "RecordsAgent", mode="deterministic", user_id=user_id, record_id=record_id,
                  duration_ms=int((time.time() - t0) * 1000), detail=f"classified as {detected}")

    agent_for_category = {
        "prescription": "PrescriptionAgent",
        "lab_report": "LaboratoryAgent",
    }.get(detected, "RecordsAgent")

    t1 = time.time()
    extraction = extract_document(text, category_hint=detected, allow_groq=True)
    extraction["detected_category"] = extraction.get("detected_category") or detected
    mode = extraction.get("mode", "deterministic")
    status = "ok" if extraction.get("ai_provider") == "groq" or mode == "deterministic" else "fallback"
    if extraction.get("ai_provider") is None and groq_available() is False and mode == "deterministic":
        status = "deterministic_fallback" if False else "ok"
    trace.append({
        "agent": agent_for_category, "status": status if mode == "groq" else "ok", "mode": mode,
        "detail": "structured extraction" if extraction.get("fields") else "empty extraction",
    })
    log_agent_run(db, agent_for_category, status="ok" if mode == "groq" else "deterministic", mode=mode,
                  user_id=user_id, record_id=record_id, duration_ms=int((time.time() - t1) * 1000),
                  detail=f"{extraction['detected_category']} extraction, requires review")

    t2 = time.time()
    safety = safety_review_extraction(extraction)
    trace.append({"agent": "SafetyAgent", "status": "ok", "mode": "deterministic",
                  "detail": f"{len(safety['flags'])} review flag(s), requires_review=True"})
    log_agent_run(db, "SafetyAgent", mode="deterministic", user_id=user_id, record_id=record_id,
                  duration_ms=int((time.time() - t2) * 1000), detail=f"flags={len(safety['flags'])}")

    return {
        "document_type": extraction["detected_category"],
        "detected_category": extraction["detected_category"],
        "mode": mode,
        "ai_provider": extraction.get("ai_provider"),
        "fields": extraction.get("fields", {}),
        "field_confidence": (extraction.get("fields") or {}).get("field_confidence", {}),
        "warnings": safety["flags"],
        "safety": safety,
        "requires_review": True,
        "agent_trace": trace,
        "llm_calls": 1 if extraction.get("ai_provider") == "groq" else 0,
        "deterministic_operations": operations,
    }


# ------------------------------------------------------------------ retrieval
def _family_label(ctx: dict) -> str:
    prof = ctx["profile"]
    if prof.get("profile_type") == "family":
        return f"{prof.get('full_name')} ({prof.get('relation')})"
    return prof.get("full_name") or "Patient"


def build_context_items(ctx: dict) -> list[dict]:
    """Flatten one owned profile's records into citable retrieval items."""
    items: list[dict] = []
    prof = ctx["profile"]
    name = _family_label(ctx)

    prof_lines = [f"Name: {name}"]
    if prof.get("patient_code"):
        prof_lines.append(f"Patient code: {prof['patient_code']}")
    if prof.get("date_of_birth"):
        prof_lines.append(f"Date of birth: {prof['date_of_birth']}")
    if prof.get("age_years") is not None:
        prof_lines.append(f"Age: {prof['age_years']}")
    if prof.get("gender"):
        prof_lines.append(f"Gender: {prof['gender']}")
    prof_lines.append(f"Blood group: {prof.get('blood_group') or 'not recorded'}")
    if prof.get("city"):
        prof_lines.append(f"City: {prof['city']}")
    if prof.get("profile_type") == "family":
        prof_lines.append(f"Relation: {prof.get('relation')}; minor: {bool(prof.get('is_minor'))}")
    items.append({
        "source_type": "profile", "source_id": prof.get("profile_id"), "record_id": None,
        "label": "Patient profile", "date": None, "text": "; ".join(prof_lines),
    })

    for a in ctx["allergies"]:
        items.append({
            "source_type": "allergy", "source_id": a["id"], "record_id": None,
            "label": f"Allergy: {a['allergen']} ({a.get('source', 'patient_reported')})",
            "date": None,
            "text": f"Allergy to {a['allergen']}; reaction: {a.get('reaction') or 'not stated'}; severity: {a.get('severity') or 'not stated'}; source: {a.get('source')}",
        })
    for c in ctx["conditions"]:
        items.append({
            "source_type": "condition", "source_id": c["id"], "record_id": None,
            "label": f"Condition: {c['name']} ({c.get('source')})", "date": c.get("diagnosed_date"),
            "text": f"Condition: {c['name']}; status: {c.get('status')}; source: {c.get('source')}; diagnosed: {c.get('diagnosed_date') or 'not stated'}; notes: {c.get('notes') or 'none'}",
        })
    for m in ctx["medications"]:
        sched = ", ".join(f"{s['slot']}{' ' + s['time'] if s['time'] else ''}" for s in m["schedules"]) or "as instructed"
        items.append({
            "source_type": "medication", "source_id": m["id"], "record_id": None,
            "label": f"Medication: {m['medicine_name']} {m.get('strength') or ''} ({m['status']})",
            "date": m.get("start_date") or m["created_at"].date().isoformat() if m.get("created_at") else m.get("start_date"),
            "text": (
                f"Medication {m['medicine_name']} {m.get('strength') or ''}; dose: {m.get('dose') or 'not stated'}; "
                f"frequency: {m.get('frequency') or 'not stated'}; duration: {m.get('duration') or 'not stated'}; "
                f"route: {m.get('route') or 'not stated'}; instructions: {m.get('special_instructions') or 'none'}; "
                f"start: {m.get('start_date') or 'not stated'}; end: {m.get('end_date') or 'not stated'}; "
                f"status: {m['status']}; source: {m['source']}; schedule: {sched}"
            ),
        })
    for p in ctx["prescriptions"]:
        med_text = "; ".join(
            f"{i['medicine_name']} {i.get('strength') or ''} {i.get('dose') or ''} {i.get('frequency') or ''} "
            f"{i.get('duration') or ''} {i.get('special_instructions') or ''}".strip()
            for i in p["items"]
        )
        items.append({
            "source_type": "prescription", "source_id": p["id"], "record_id": p.get("record_id"),
            "label": f"Prescription {p['code']} ({p['status']}, v{p['version']}) dated {p.get('prescription_date') or 'date not recorded'}",
            "date": p.get("prescription_date"),
            "text": (
                f"Prescription {p['code']}; date: {p.get('prescription_date') or 'not recorded'}; "
                f"doctor: {p.get('doctor_name') or 'not recorded'}; status: {p['status']}; "
                f"medicines: {med_text or 'none listed'}; notes: {p.get('notes') or 'none'}; "
                f"follow-up: {p.get('follow_up_date') or 'not stated'}"
            ),
        })
    for lab in ctx["labs"]:
        res_lines = "; ".join(
            f"{r['test_name']}: {r.get('result_value')} {r.get('unit') or ''}"
            f"{' (ref ' + r['reference_range'] + ')' if r.get('reference_range') else ' (no reference range)'}"
            f"{' [' + r['abnormal_flag'] + ' flag printed]' if r.get('abnormal_flag') else ''}"
            f"{' [uncertain]' if r.get('uncertain') else ''}"
            for r in lab["results"]
        )
        items.append({
            "source_type": "lab_report", "source_id": lab["id"], "record_id": lab.get("record_id"),
            "label": f"Lab report {lab.get('report_date') or 'date not recorded'} - {lab.get('lab_name') or 'laboratory not recorded'}",
            "date": lab.get("report_date"),
            "text": (
                f"Laboratory report dated {lab.get('report_date') or 'not recorded'} from {lab.get('lab_name') or 'not recorded'}; "
                f"results: {res_lines or 'no results extracted'}; summary: {lab.get('summary') or 'none'}"
            ),
        })
    for c in ctx["consultations"]:
        items.append({
            "source_type": "consultation", "source_id": c["id"], "record_id": None,
            "label": f"Consultation {c['consultation_date']} - {c.get('doctor_name') or 'clinician'}",
            "date": c["consultation_date"],
            "text": (
                f"Consultation on {c['consultation_date']} by {c.get('doctor_name') or 'clinician'}; "
                f"chief complaint: {c.get('chief_complaint') or 'not recorded'}; examination: {c.get('examination_notes') or 'not recorded'}; "
                f"clinician assessment: {c.get('assessment') or 'not recorded'}; follow-up: {c.get('follow_up_instructions') or 'none'}"
                f"{' on ' + c['follow_up_date'] if c.get('follow_up_date') else ''}"
            ),
        })
    represented_records = {r for it in items if it.get("record_id") for r in [it["record_id"]]}
    for rec in ctx["records"]:
        if rec["id"] in represented_records:
            continue
        verified = rec.get("verified_data") or {}
        analysis = (rec.get("ai_analysis") or {}).get("fields") or {}
        data = verified or analysis
        if rec["category"] == "prescription" and data.get("medicines"):
            snippet = "; ".join(
                f"{m.get('medicine_name')} {m.get('strength') or ''} {m.get('frequency') or ''}".strip()
                for m in data.get("medicines", [])[:15] if isinstance(m, dict)
            )
        elif rec["category"] == "lab_report" and data.get("results"):
            snippet = "; ".join(
                f"{r.get('test_name')}: {r.get('result_value')} {r.get('unit') or ''}".strip()
                for r in data.get("results", [])[:20] if isinstance(r, dict)
            )
        else:
            snippet = (data.get("summary") or rec.get("extracted_text") or "")[:500]
        status_label = (
            "patient-verified" if rec["processing_status"] == "verified"
            else "awaiting verification" if rec["processing_status"] in ("needs_review", "ocr_unavailable", "uploaded", "failed")
            else rec["processing_status"]
        )
        items.append({
            "source_type": "medical_record", "source_id": rec["id"], "record_id": rec["id"],
            "label": f"Record {rec['record_code']}: {rec['title']} ({rec['category']}, {status_label})",
            "date": rec.get("document_date"),
            "text": f"{rec['category']} document '{rec['title']}' dated {rec.get('document_date') or 'not recorded'}; status: {status_label}; content: {snippet or 'no text'}",
        })
    for a in ctx["appointments"]:
        items.append({
            "source_type": "appointment", "source_id": a["id"], "record_id": None,
            "label": "Upcoming appointment", "date": a["scheduled_at"].date().isoformat() if a.get("scheduled_at") else None,
            "text": f"Appointment {a['scheduled_at']} status {a['status']}; reason: {a.get('reason') or 'not stated'}",
        })

    for i, it in enumerate(items, start=1):
        it["ref"] = f"R{i}"
    return items


def _item_to_source(it: dict) -> dict:
    return {
        "ref": it["ref"], "source_type": it["source_type"], "source_id": it.get("source_id"),
        "record_id": it.get("record_id"), "label": it["label"], "date": it.get("date"),
    }


def _sources_footer(used: list[dict], language: str) -> str:
    if not used:
        return ""
    header = "Sources:" if language != "ur" else "ماخذ:"
    lines = []
    for it in used:
        date_txt = it.get("date") or "date not recorded"
        lines.append(f"- [{it['ref']}] {it['label']} ({date_txt})")
    return "\n\n" + header + "\n" + "\n".join(lines)


def _emergency_answer(language: str) -> str:
    if language == "ur":
        return (
            "یہ ممکنہ ہنگامی طبی صورتحال لگتی ہے۔ براہ کرم فوراً ہنگامی خدمات (پاکستان میں 1122) سے رابطہ کریں "
            "یا قریبی ایمرجنسی شعبے میں جائیں۔ میں ہنگامی حالات کی تشخیص یا علاج نہیں کر سکتا۔"
        )
    return (
        "This sounds like a possible medical emergency. Please contact emergency services (1122 in Pakistan) or go to "
        "the nearest emergency department immediately. I cannot assess or treat emergencies."
    )


# ------------------------------------------------------------------ deterministic assistant
def _tokens(question: str) -> set[str]:
    q = question.lower()
    for ur, en in URDU_INTENT_WORDS.items():
        if ur in q:
            q += " " + en
    return {t for t in re.findall(r"[a-z0-9]+", q) if len(t) >= 2 and t not in STOPWORDS}


def _find_lab_matches(ctx: dict, question: str, tokens: set[str]) -> list[tuple[dict, Optional[dict]]]:
    ql = question.lower()
    alias_groups = [
        {"hb", "hgb", "hemoglobin", "haemoglobin"},
        {"wbc", "tlc", "leukocytes", "white"},
        {"rbc", "erythrocytes"},
        {"plt", "platelets", "platelet"},
        {"fbs", "fasting", "glucose", "sugar"},
        {"creatinine", "s creatinine", "crea"},
        {"cholesterol", "ldl", "hdl", "triglycerides"},
    ]
    generic = {"count", "total", "level", "levels", "serum", "blood", "test", "ratio", "mean", "cell", "cells", "corpuscular"}
    matches: list[tuple[dict, Optional[dict]]] = []

    if "cbc" in tokens or "complete blood count" in ql:
        for report in ctx["labs"]:
            rec = next((r for r in ctx["records"] if r["id"] == report.get("record_id")), None)
            hay = " ".join([
                (rec.get("title") if rec else "") or "",
                (rec.get("extracted_text") if rec else "") or "",
                report.get("summary") or "",
            ]).lower()
            if "cbc" in hay or "complete blood" in hay or "haemogram" in hay or "hemogram" in hay:
                for res in report["results"]:
                    matches.append((report, res))
        if matches:
            return matches

    for report in ctx["labs"]:
        for res in report["results"]:
            rn = res.get("test_name_normalized") or res["test_name"].lower()
            if rn and rn in ql:
                matches.append((report, res))
                continue
            name_tokens = {t for t in re.findall(r"[a-z0-9]+", rn) if t not in generic and t not in STOPWORDS}
            if name_tokens and name_tokens <= tokens:
                matches.append((report, res))
                continue
            if any(name_tokens & group and tokens & group for group in alias_groups):
                matches.append((report, res))
    if matches:
        return matches

    # "this laboratory result" / "my lab report" without specifics -> latest report
    if any(k in tokens for k in {"lab", "laboratory", "report", "reports", "result", "results", "test", "tests"}):
        if ctx["labs"]:
            latest = ctx["labs"][0]
            return [(latest, r) for r in latest["results"]]
    return []


def _format_lab_line(report: dict, res: Optional[dict], language: str) -> str:
    date = report.get("report_date") or "date not recorded"
    lab = report.get("lab_name") or "laboratory not recorded"
    if res is None:
        return f"Lab report dated {date} from {lab}: {len(report['results'])} result(s) on file."
    value = f"{res.get('result_value')} {res.get('unit') or ''}".strip()
    ref = res.get("reference_range")
    flag = res.get("abnormal_flag")
    if language == "ur":
        line = f"• {res['test_name']}: {value}"
        if ref:
            line += f" (لیب کی دی گئی حد: {ref})"
        else:
            line += " (حوالہ جاتی حد رپورٹ میں درج نہیں)"
        if flag:
            line += f" — رپورٹ پر درج نشان: {flag}"
        line += f" — رپورٹ تاریخ: {date}"
        return line
    line = f"• {res['test_name']}: {value}"
    line += f" (reference: {ref})" if ref else " (no reference range printed)"
    if flag:
        line += f" — flag printed on report: {flag}"
    if res.get("uncertain"):
        line += " [marked uncertain — verify from original report]"
    line += f" — report date: {date} ({lab})"
    return line


def _deterministic_answer(question: str, language: str, ctx: dict, items: list[dict]) -> tuple[str, list[dict], str]:
    q = question.lower()
    tokens = _tokens(question)
    ur = language == "ur"
    not_found = (
        "آپ کے دستیاب طبی ریکارڈ میں اس بارے میں معلومات نہیں ملیں۔"
        if ur else "I could not find information about that in your available medical records."
    )
    profile_item = items[0]

    def used_by_types(*types: str, limit: Optional[int] = None) -> list[dict]:
        out = [it for it in items if it["source_type"] in types]
        return out[:limit] if limit else out

    # 1) Blood group
    if ("blood" in tokens and "group" in tokens) or "bloodgroup" in q or ("بلڈ" in q and "گروپ" in q) or ("خون" in q and "گروپ" in q):
        bg = ctx["profile"].get("blood_group")
        if bg:
            text = (f"آپ کا ریکارڈ شدہ بلڈ گروپ {bg} ہے (ماخذ: آپ کی پروفائل)۔" if ur
                    else f"Your recorded blood group is {bg} (source: your profile).")
            return text + _sources_footer([profile_item], language), [profile_item], "blood_group"
        return not_found + _sources_footer([profile_item], language), [profile_item], "blood_group"

    # 2) Active medications
    if tokens & {"medicine", "medicines", "medication", "medications", "dawa", "tablet", "tablets", "drug", "drugs"} and (
        tokens & {"active", "currently", "current", "taking", "marked"} or not (tokens & {"prescription", "prescriptions", "نسخہ"})
    ):
        meds = [m for m in ctx["medications"] if m["status"] == "active"]
        if not meds:
            text = ("فی الحال آپ کے ریکارڈ میں کوئی فعال دوا درج نہیں ہے۔" if ur
                    else "There are currently no active medications recorded in your profile.")
            return text + _sources_footer([profile_item], language), [profile_item], "active_medications"
        lines = []
        used_ids = set()
        for m in meds:
            d = next((it for it in items if it["source_type"] == "medication" and it["source_id"] == m["id"]), None)
            if d:
                used_ids.add(d["ref"])
            if ur:
                lines.append(
                    f"• {m['medicine_name']} {m.get('strength') or ''} — خوراک: {m.get('dose') or 'درج نہیں'}، "
                    f"تعدد: {m.get('frequency') or 'درج نہیں'}، دورانیہ: {m.get('duration') or 'درج نہیں'}، "
                    f"طریقہ: {m.get('route') or 'درج نہیں'}، آغاز: {m.get('start_date') or 'درج نہیں'}"
                    f"{' [' + d['ref'] + ']' if d else ''}"
                )
            else:
                lines.append(
                    f"• {m['medicine_name']} {m.get('strength') or ''} — dose: {m.get('dose') or 'not stated'}, "
                    f"frequency: {m.get('frequency') or 'not stated'}, duration: {m.get('duration') or 'not stated'}, "
                    f"route: {m.get('route') or 'not stated'}, start: {m.get('start_date') or 'not recorded'}, "
                    f"status: {m['status']}, source: {m['source']}"
                    f"{' [' + d['ref'] + ']' if d else ''}"
                )
        heading = ("آپ کے ریکارڈ کے مطابق فعال ادویات:" if ur else "Active medications recorded in your profile:")
        used = [it for it in items if it["ref"] in used_ids]
        return heading + "\n" + "\n".join(lines) + _sources_footer(used, language), used, "active_medications"

    # 3) Prescriptions list
    if tokens & {"prescription", "prescriptions", "prescribed", "rx"} or "نسخہ" in q:
        if not ctx["prescriptions"]:
            text = ("آپ کے ریکارڈ میں کوئی تصدیق شدہ نسخہ موجود نہیں۔" if ur
                    else "No verified or doctor-signed prescriptions are currently recorded for you.")
            pending_rx = [r for r in ctx["records"] if r["category"] == "prescription"
                          and r["processing_status"] not in ("verified", "manual")]
            if pending_rx:
                text += ("\n" + f"آپ کے {len(pending_rx)} اپ لوڈ شدہ نسخے ابھی تصدیق کے منتظر ہیں؛ ان کا اخذ کردہ متن غیر تصدیق شدہ ہے۔" if ur
                         else f"\nNote: {len(pending_rx)} uploaded prescription document(s) are awaiting verification. "
                              "Their extracted content is unverified and is not treated as confirmed.")
            return text + _sources_footer([profile_item], language), [profile_item], "prescriptions"
        lines = []
        used = []
        for p in ctx["prescriptions"][:15]:
            d = next((it for it in items if it["source_type"] == "prescription" and it["source_id"] == p["id"]), None)
            if d:
                used.append(d)
            meds = ", ".join(f"{i['medicine_name']} {i.get('strength') or ''}".strip() for i in p["items"])
            lines.append(
                f"• {p['code']} — {p.get('prescription_date') or 'date not recorded'} — "
                f"{p.get('doctor_name') or 'doctor not recorded'} — status: {p['status']} — {meds or 'no items'}"
                f"{' [' + d['ref'] + ']' if d else ''}"
            )
        heading = ("آپ کے نسخے:" if ur else "Your prescriptions on file:")
        return heading + "\n" + "\n".join(lines) + _sources_footer(used, language), used, "prescriptions"

    # 4) Compare two reports
    if any(k in q for k in ["changed between", "change between", "compare", "comparison", "difference between", "موازنہ"]):
        labs = sorted(ctx["labs"], key=lambda r: (r.get("report_date") or "", r.get("created_at") or ""), reverse=True)
        if len(labs) < 2:
            text = ("دو رپورٹس کا موازنہ کرنے کے لیے آپ کے ریکارڈ میں کم از کم دو لیبارٹری رپورٹس درکار ہیں۔" if ur
                    else "At least two laboratory reports are needed to compare changes; your records currently have fewer than two.")
            return text, labs and used_by_types("lab_report", limit=1) or [], "compare_reports"
        newer, older = labs[0], labs[1]
        old_map = {(r.get("test_name_normalized") or r["test_name"].lower()): r for r in older["results"]}
        comparable, limited = [], []
        for r in newer["results"]:
            key = r.get("test_name_normalized") or r["test_name"].lower()
            prev = old_map.get(key)
            if not prev:
                continue
            same_unit = (r.get("unit") or "").strip().lower() == (prev.get("unit") or "").strip().lower() and bool(r.get("unit"))
            try:
                v_new = float(r.get("result_value"))
                v_old = float(prev.get("result_value"))
                numeric = True
            except (TypeError, ValueError):
                numeric = False
            if not same_unit or not numeric:
                limited.append(f"{r['test_name']} ({prev.get('result_value')} {prev.get('unit') or ''} → {r.get('result_value')} {r.get('unit') or ''})")
                continue
            direction = "increased" if v_new > v_old else "decreased" if v_new < v_old else "unchanged"
            comparable.append(
                f"• {r['test_name']}: {prev.get('result_value')} → {r.get('result_value')} {r.get('unit')} ({direction})"
            )
        header = (
            f"Comparison of lab report {newer.get('report_date') or 'date not recorded'} "
            f"vs {older.get('report_date') or 'date not recorded'}:"
        )
        body = []
        if comparable:
            body.append("Comparable results (same unit):\n" + "\n".join(comparable))
        else:
            body.append("No results could be compared directly.")
        if limited:
            body.append(
                "Not compared because units differ, are missing, or values are non-numeric "
                "(no assumption is made about these):\n" + "\n".join("• " + x for x in limited)
            )
        body.append("Only values printed on the reports are shown; no interpretation or diagnosis is made.")
        used = [it for it in items if it["source_type"] == "lab_report" and it["source_id"] in {newer["id"], older["id"]}]
        return header + "\n" + "\n".join(body) + _sources_footer(used, language), used, "compare_reports"

    # 5) Last lab upload / recent lab
    if (re.search(r"\b(last|latest|recent|most recent)\b", q) and re.search(r"\b(lab|laboratory|report|upload|uploaded|test)\b", q)
            and not re.search(r"\b(compare|comparison|changed|change|difference)\b", q)):
        if not ctx["labs"]:
            return not_found, [], "last_lab"
        latest = ctx["labs"][0]
        it = next((x for x in items if x["source_type"] == "lab_report" and x["source_id"] == latest["id"]), None)
        text = (
            f"Your most recent laboratory report on file is dated {latest.get('report_date') or 'date not recorded'}"
            f"{' from ' + latest['lab_name'] if latest.get('lab_name') else ''}. "
            f"It contains {len(latest['results'])} extracted result(s)."
        )
        if not latest.get("report_date"):
            text += " The report date was not extracted, so the upload date is the only date available."
        used = [it] if it else []
        return text + _sources_footer(used, language), used, "last_lab"

    # 6) Specific lab test / result explanation
    lab_matches = _find_lab_matches(ctx, question, tokens)
    if lab_matches:
        lines = []
        used_ids = set()
        for report, res in lab_matches[:25]:
            lines.append(_format_lab_line(report, res, language))
            it = next((x for x in items if x["source_type"] == "lab_report" and x["source_id"] == report["id"]), None)
            if it:
                used_ids.add(it["ref"])
        used = [it for it in items if it["ref"] in used_ids]
        if ur:
            heading = "آپ کی لیبارٹری رپورٹس کے مطابق درج ذیل نتائج ملے:"
            note = ("یہ صرف رپورٹ میں درج اقدار کی وضاحت ہے، کوئی تشخیص نہیں۔ اگر کوئی نتیجہ رپورٹ پر ہائی یا لو نشان زد ہے تو اپنے ڈاکٹر سے مشورہ کریں۔")
        else:
            heading = "Here is what your laboratory reports record:"
            note = ("These are the values exactly as recorded in your reports. A printed high/low flag is not a diagnosis; "
                    "discuss abnormal results with a qualified clinician. Results marked uncertain should be checked against the original report.")
        text = heading + "\n" + "\n".join(lines) + "\n" + note
        return text + _sources_footer(used, language), used, "lab_results"

    # 7) Conditions / allergies
    if tokens & {"allergy", "allergies", "allergic"} or "الرجی" in q:
        if not ctx["allergies"]:
            text = ("آپ کے ریکارڈ میں کوئی الرجی درج نہیں ہے۔" if ur else "No known allergies are recorded in your profile.")
        else:
            text = ("درج الرجی:" if ur else "Recorded allergies:") + "\n" + "\n".join(
                f"• {a['allergen']} — reaction: {a.get('reaction') or 'not stated'} — severity: {a.get('severity') or 'not stated'} — source: {a.get('source')}"
                for a in ctx["allergies"]
            )
        used = used_by_types("allergy") + [profile_item]
        return text + _sources_footer(used, language), used, "allergies"

    if tokens & {"condition", "conditions", "disease", "diagnosis", "diagnoses"} or "بیماری" in q:
        if not ctx["conditions"]:
            text = ("آپ کے ریکارڈ میں کوئی طبی حالت درج نہیں ہے۔" if ur else "No medical conditions are recorded in your profile.")
        else:
            text = ("درج طبی حالتیں:" if ur else "Recorded medical conditions:") + "\n" + "\n".join(
                f"• {c['name']} — status: {c.get('status')} — source: {c.get('source')} — diagnosed: {c.get('diagnosed_date') or 'not stated'}"
                for c in ctx["conditions"]
            )
        used = used_by_types("condition") + [profile_item]
        return text + _sources_footer(used, language), used, "conditions"

    # 8) Consultations / doctor visits
    if tokens & {"consultation", "consultations", "visit", "visits", "doctor", "appointment", "appointments"} and not (tokens & {"summary"}):
        if not ctx["consultations"] and not ctx["appointments"]:
            text = ("آپ کے ریکارڈ میں کوئی ڈاکٹر وزٹ یا اپائنٹمنٹ درج نہیں۔" if ur else "No consultations or upcoming appointments are recorded for you.")
            return text + _sources_footer([profile_item], language), [profile_item], "consultations"
        parts = []
        used = []
        if ctx["consultations"]:
            parts.append("Consultations:" if not ur else "ڈاکٹر سے مشورے:")
            for c in ctx["consultations"][:10]:
                it = next((x for x in items if x["source_type"] == "consultation" and x["source_id"] == c["id"]), None)
                if it:
                    used.append(it)
                parts.append(
                    f"• {c['consultation_date']} — {c.get('doctor_name') or 'clinician'} — "
                    f"complaint: {c.get('chief_complaint') or 'not recorded'} — assessment: {c.get('assessment') or 'not recorded'}"
                )
        if ctx["appointments"]:
            parts.append("Upcoming appointments:")
            for a in ctx["appointments"][:5]:
                parts.append(f"• {a['scheduled_at']} — {a.get('reason') or 'no reason stated'} ({a['status']})")
        return "\n".join(parts) + _sources_footer(used, language), used, "consultations"

    # 9) History summary / doctor summary
    if (tokens & {"summary", "summarize", "history", "overview", "brief"}
            or re.search(r"\b(summary|summarize|summarise|history|overview|brief)\b", q) or "خلاصہ" in q or "تاریخ" in q):
        prof = ctx["profile"]
        active_meds = [m for m in ctx["medications"] if m["status"] == "active"]
        verified_records = [r for r in ctx["records"] if r["processing_status"] in ("verified", "manual")]
        pending_records = [r for r in ctx["records"] if r["processing_status"] in ("needs_review", "ocr_unavailable", "uploaded", "failed")]
        lines = [
            f"Medical history summary for {_family_label(ctx)} (generated from your records):",
            f"Profile: blood group {prof.get('blood_group') or 'not recorded'}; DOB {prof.get('date_of_birth') or 'not recorded'}; "
            f"gender {prof.get('gender') or 'not recorded'}.",
            "Known allergies: " + (", ".join(a["allergen"] for a in ctx["allergies"]) or "none recorded") + ".",
            "Existing conditions: " + (", ".join(f"{c['name']} ({c.get('source')})" for c in ctx["conditions"]) or "none recorded") + ".",
            "Active medications: " + (", ".join(f"{m['medicine_name']} {m.get('strength') or ''} {m.get('dose') or ''}".strip() for m in active_meds) or "none recorded") + ".",
            f"Prescriptions on file: {len(ctx['prescriptions'])}.",
            f"Laboratory reports on file: {len(ctx['labs'])}" + (
                f" (most recent {ctx['labs'][0].get('report_date') or 'date not recorded'})" if ctx["labs"] else ""
            ) + ".",
            f"Clinician consultations: {len(ctx['consultations'])}" + (
                f" (most recent {ctx['consultations'][0]['consultation_date']})" if ctx["consultations"] else ""
            ) + ".",
            f"Medical records on file: {len(ctx['records'])} ({len(verified_records)} verified, {len(pending_records)} awaiting verification).",
        ]
        if ctx["appointments"]:
            lines.append(f"Upcoming appointment: {ctx['appointments'][0]['scheduled_at']}.")
        lines.append(
            "A doctor-ready PDF summary can be generated from Medical Records > Summary PDF, where you choose which sections to include."
        )
        used = [profile_item]
        used += used_by_types("prescription", "lab_report", "consultation", "medication", "condition", "allergy")[:12]
        return "\n".join(lines) + _sources_footer(used, language), used, "history_summary"

    # 9.5) Keyword search over the owner's own record items (no inference, only matching stored text)
    search_tokens = {t for t in tokens if t not in {"note", "notes", "file", "files", "document", "documents"}}
    if search_tokens:
        scored: list[tuple[int, dict]] = []
        for it in items:
            if it["source_type"] == "profile":
                continue
            hay = f"{it['label']} {it.get('text') or ''}".lower()
            score = sum(1 for t in search_tokens if t in hay)
            if score:
                scored.append((score, it))
        if scored:
            scored.sort(key=lambda pair: pair[0], reverse=True)
            matched = [it for _, it in scored[:5]]
            heading = ("آپ کے ریکارڈ میں درج ذیل متعلقہ معلومات ملیں:" if ur else "Related information found in your records:")
            lines = [
                f"- [{it['ref']}] {it['label']} ({it.get('date') or 'date not recorded'}): {(it.get('text') or '')[:400]}"
                for it in matched
            ]
            return heading + "\n" + "\n".join(lines) + _sources_footer(matched, language), matched, "record_search"

    # 10) Fallback
    fallback = (
        "I could not find information about that in your available medical records. "
        "I can answer questions about your recorded blood group, active medicines, prescriptions, laboratory results "
        "(including changes between two reports), allergies, conditions, consultations and a summary of your history."
    )
    if ur:
        fallback = (
            "آپ کے دستیاب طبی ریکارڈ میں اس بارے میں معلومات نہیں ملیں۔ میں آپ کے بلڈ گروپ، فعال ادویات، نسخوں، "
            "لیبارٹری نتائج، الرجی، طبی حالات، ڈاکٹر کے مشوروں اور طبی تاریخ کے خلاصے کے بارے میں بتا سکتا ہوں۔"
        )
    return fallback, [], "not_found"


# ------------------------------------------------------------------ Groq assistant
ASSISTANT_SYSTEM = """You are MediFact AI Personal Health Assistant for a patient in Pakistan.
STRICT RULES:
1. Answer ONLY using the numbered context items supplied from this patient's own medical records. Do not use outside knowledge about the patient.
2. Cite the context reference like [R3] after every factual claim. Always mention the source date when known.
3. If the context does not contain the answer, reply: "Not found in available records." Do not guess, invent values, dates, medicines or history.
4. Never diagnose, never recommend or change medicines/doses, never create prescriptions. You may explain what a recorded value is and state that a clinician should interpret it.
5. If the question describes a possible emergency, tell the user to seek immediate emergency care (1122 in Pakistan).
6. Do not output medication instructions that are not already present in the context.
7. Reply in {language_name}. {language_rule} Keep the answer concise and clearly structured. Do not add a disclaimer (the app appends one)."""


def _groq_chat(system: str, user: str, max_items_chars: int = 14000) -> tuple[Optional[str], Optional[str]]:
    if not groq_available():
        return None, "GROQ_API_KEY is not configured."
    try:
        from groq import Groq

        client = Groq(api_key=settings.groq_api_key, timeout=settings.groq_timeout_seconds)
        resp = client.chat.completions.create(
            model=settings.groq_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user[:max_items_chars]}],
            temperature=0.1,
        )
        return (resp.choices[0].message.content or "").strip(), None
    except Exception as exc:
        return None, f"Groq request failed: {type(exc).__name__}"


def _context_block(items: list[dict], limit: int = 45) -> str:
    lines = []
    for it in items[:limit]:
        text = (it.get("text") or "").strip()
        if len(text) > 900:
            text = text[:900] + "..."
        lines.append(f"[{it['ref']}] {it['source_type']} | {it['label']} | date: {it.get('date') or 'not recorded'}\n{text}")
    return "\n\n".join(lines)


def answer_patient_question(
    db: Session,
    user: User,
    question: str,
    *,
    language: str = "en",
    family_profile_id: Optional[str] = None,
) -> dict:
    """Personal Assistant Agent + Safety Agent. Returns a dict (router persists messages)."""
    ctx = collect_patient_context(db, user.id, family_profile_id)
    items = build_context_items(ctx)
    trace: list[dict] = []
    t0 = time.time()
    log_agent_run(db, "PersonalAssistantAgent", status="ok", mode="retrieval", user_id=user.id,
                  detail=f"retrieved {len(items)} context item(s)")
    trace.append({"agent": "PersonalAssistantAgent", "status": "ok", "mode": "retrieval", "detail": f"{len(items)} items"})

    if detect_emergency(question):
        log_agent_run(db, "SafetyAgent", status="blocked", mode="deterministic", user_id=user.id,
                      detail="emergency escalation response")
        trace.append({"agent": "SafetyAgent", "status": "escalated", "mode": "deterministic", "detail": "emergency keywords"})
        disclaimer = DISCLAIMER_UR if language == "ur" else DISCLAIMER_EN
        return {
            "answer": _emergency_answer(language), "sources": [], "mode": "safety_escalation",
            "mode_note": "Emergency keywords detected by the Safety Agent; an automatic escalation response was returned and no AI generation was used.",
            "intent": "emergency",
            "safety_flags": ["emergency_escalation"], "disclaimer": disclaimer,
            "agent_trace": trace, "retrieved_count": len(items), "is_emergency": True,
        }

    det_text, det_used, intent = _deterministic_answer(question, language, ctx, items)
    trace.append({"agent": "RecordsAgent", "status": "ok", "mode": "deterministic", "detail": f"retrieval intent: {intent}"})

    answer = det_text
    sources_used = det_used
    mode = "local_retrieval"
    safety_flags: list[str] = []
    note = "Groq is not configured or unavailable; this answer was assembled by deterministic retrieval from your own records (no generative AI)."

    if groq_available():
        language_name = "Urdu" if language == "ur" else "English"
        language_rule = "Write in Urdu script." if language == "ur" else "Write in English."
        system = ASSISTANT_SYSTEM.format(language_name=language_name, language_rule=language_rule)
        user_prompt = (
            f"Patient question: {question}\n\n"
            f"Context items (from this patient's own records only):\n{_context_block(items)}\n\n"
            "Answer the question using only these items and cite [R#] references."
        )
        t1 = time.time()
        llm_text, err = _groq_chat(system, user_prompt)
        if llm_text:
            flags = safety_check_output(llm_text)
            if any(f in {"possible_dosage_advice", "possible_treatment_direction", "possible_prescription_or_diagnosis", "possible_diagnosis_claim"} for f in flags):
                safety_flags.extend(flags)
                safety_flags.append("llm_output_blocked_by_safety_agent")
                log_agent_run(db, "SafetyAgent", status="blocked", mode="groq", user_id=user.id,
                              duration_ms=int((time.time() - t1) * 1000), detail=f"blocked LLM output flags={flags}")
                trace.append({"agent": "SafetyAgent", "status": "blocked", "mode": "groq", "detail": "unsafe LLM output replaced with retrieval answer"})
                mode = "local_retrieval"
                note = "The AI-generated draft was blocked by the Safety Agent; a deterministic answer from your records is shown instead."
            else:
                cited_refs = set(re.findall(r"\[(R\d+)\]", llm_text))
                cited = [it for it in items if it["ref"] in cited_refs]
                if cited:
                    sources_used = cited
                    body = llm_text + _sources_footer(cited, language)
                else:
                    # No explicit citation: attach the evidence used by retrieval for this intent.
                    sources_used = det_used
                    body = llm_text + _sources_footer(det_used, language)
                    safety_flags.append("llm_answer_had_no_citations")
                answer = body
                mode = "groq"
                safety_flags.extend(flags)
                log_agent_run(db, "SafetyAgent", status="ok", mode="groq", user_id=user.id,
                              duration_ms=int((time.time() - t1) * 1000), detail=f"LLM output checked, flags={flags}")
                trace.append({"agent": "SafetyAgent", "status": "ok", "mode": "groq", "detail": "output checked"})
                log_agent_run(db, "PersonalAssistantAgent", status="ok", mode="groq", user_id=user.id,
                              detail="answer generated with Groq using retrieved context")
        else:
            safety_flags.append("groq_unavailable_fallback")
            log_agent_run(db, "PersonalAssistantAgent", status="fallback", mode="deterministic", user_id=user.id,
                          duration_ms=int((time.time() - t1) * 1000), detail=err or "Groq failed; deterministic fallback")

    log_agent_run(db, "PersonalAssistantAgent", status="ok", mode=mode, user_id=user.id,
                  duration_ms=int((time.time() - t0) * 1000), detail=f"intent={intent}; mode={mode}")
    return {
        "answer": answer,
        "sources": [_item_to_source(it) for it in sources_used],
        "mode": mode,
        "mode_note": note if mode == "local_retrieval" else "Answer generated by Groq from retrieved records, then checked by the Safety Agent.",
        "intent": intent,
        "safety_flags": list(dict.fromkeys(safety_flags)),
        "disclaimer": DISCLAIMER_UR if language == "ur" else DISCLAIMER_EN,
        "agent_trace": trace,
        "retrieved_count": len(items),
        "is_emergency": False,
    }


# ------------------------------------------------------------------ doctor assistant
def build_doctor_brief(
    db: Session, doctor_user: User, owner_user_id: str, family_profile_id: Optional[str] = None
) -> dict:
    """Doctor Assistant Agent: organizes authorized patient info for clinician review only."""
    ctx = collect_patient_context(db, owner_user_id, family_profile_id)
    items = build_context_items(ctx)
    prof = ctx["profile"]
    t0 = time.time()

    active_meds = [m for m in ctx["medications"] if m["status"] == "active"]
    verified_records = [r for r in ctx["records"] if r["processing_status"] in ("verified", "manual")]
    pending_records = [r for r in ctx["records"] if r["processing_status"] not in ("verified", "manual")]
    gaps = []
    if not prof.get("blood_group"):
        gaps.append("Blood group not recorded.")
    if pending_records:
        gaps.append(f"{len(pending_records)} uploaded record(s) await patient verification; extraction is unverified.")
    if not ctx["allergies"]:
        gaps.append("No allergies recorded (absence of a record does not confirm no allergies).")
    unc = sum(1 for lab in ctx["labs"] for r in lab["results"] if r.get("uncertain"))
    if unc:
        gaps.append(f"{unc} laboratory result(s) missing unit/reference range.")

    lines = [
        f"CLINICIAN REVIEW BRIEF — {_family_label(ctx)}",
        "Generated for clinician review only; not a diagnosis or prescription. Confirm all information with the patient and original documents.",
        "",
        "1. PROFILE (patient-reported unless verified by a clinician)",
        f"   Name: {_family_label(ctx)}; Code: {prof.get('patient_code') or 'n/a'}; DOB: {prof.get('date_of_birth') or 'not recorded'}; "
        f"Age: {prof.get('age_years') if prof.get('age_years') is not None else 'not recorded'}; Gender: {prof.get('gender') or 'not recorded'}; "
        f"Blood group: {prof.get('blood_group') or 'not recorded'}",
        "   Allergies (patient-reported): " + (", ".join(a["allergen"] + (f" ({a['severity']})" if a.get("severity") else "") for a in ctx["allergies"]) or "none recorded"),
        "   Existing conditions: " + (", ".join(f"{c['name']} [{c.get('source')}]" for c in ctx["conditions"]) or "none recorded"),
        "",
        "2. ACTIVE MEDICATIONS (source-labelled)",
    ]
    if active_meds:
        for m in active_meds:
            lines.append(
                f"   - {m['medicine_name']} {m.get('strength') or ''} | dose {m.get('dose') or 'n/s'} | freq {m.get('frequency') or 'n/s'} | "
                f"duration {m.get('duration') or 'n/s'} | route {m.get('route') or 'n/s'} | start {m.get('start_date') or 'n/s'} | source: {m['source']}"
            )
    else:
        lines.append("   None recorded.")
    lines.append("")
    lines.append("3. LABORATORY REPORTS (as printed on report; flags only when printed)")
    if ctx["labs"]:
        for lab in ctx["labs"][:6]:
            lines.append(f"   Report {lab.get('report_date') or 'date not recorded'} — {lab.get('lab_name') or 'lab not recorded'}:")
            for r in lab["results"][:25]:
                lines.append(
                    f"     - {r['test_name']}: {r.get('result_value')} {r.get('unit') or ''}"
                    f"{' (ref ' + r['reference_range'] + ')' if r.get('reference_range') else ''}"
                    f"{' [' + r['abnormal_flag'] + ']' if r.get('abnormal_flag') else ''}{' [uncertain]' if r.get('uncertain') else ''}"
                )
    else:
        lines.append("   None recorded.")
    lines.append("")
    lines.append("4. PREVIOUS CONSULTATIONS")
    if ctx["consultations"]:
        for c in ctx["consultations"][:8]:
            lines.append(
                f"   - {c['consultation_date']} | {c.get('doctor_name') or 'clinician'} | complaint: {c.get('chief_complaint') or 'n/s'} | "
                f"assessment: {c.get('assessment') or 'n/s'} | follow-up: {c.get('follow_up_instructions') or 'none'}"
            )
    else:
        lines.append("   None recorded.")
    lines.append("")
    lines.append("5. PRESCRIPTIONS ON FILE")
    if ctx["prescriptions"]:
        for p in ctx["prescriptions"][:8]:
            meds = "; ".join(f"{i['medicine_name']} {i.get('strength') or ''} {i.get('frequency') or ''}".strip() for i in p["items"])
            lines.append(f"   - {p['code']} | {p.get('prescription_date') or 'date n/s'} | {p.get('doctor_name') or 'n/s'} | {p['status']} | {meds}")
    else:
        lines.append("   None recorded.")
    lines.append("")
    lines.append("6. RECORDS SUMMARY")
    lines.append(f"   {len(ctx['records'])} record(s) on file: {len(verified_records)} verified, {len(pending_records)} awaiting verification.")
    lines.append("")
    lines.append("7. DATA GAPS / UNCERTAINTIES")
    lines.extend([f"   - {g}" for g in gaps] or ["   - None identified from stored data."])

    content = "\n".join(lines)
    mode = "deterministic"
    safety_flags: list[str] = []
    sources_used = [it for it in items if it["source_type"] in ("profile", "allergy", "condition", "medication", "lab_report", "consultation", "prescription")][:20]

    if groq_available():
        system = (
            "You are a clinical documentation assistant helping a verified doctor review a patient's authorized records. "
            "Organize the supplied context into a concise structured brief (profile, allergies, conditions, active medications, "
            "laboratory results with dates, consultations, prescriptions, data gaps). Use ONLY the supplied context. "
            "Every statement must include its source and date. Do not diagnose, do not suggest treatments, do not recommend "
            "or change medications, do not create prescriptions. Explicitly label information as patient-reported, "
            "patient-verified extraction, or clinician-confirmed where the context says so. If something is missing, say so. "
            "Reply in English. Do not add a disclaimer."
        )
        prompt = f"Patient context items:\n{_context_block(items)}\n\nWrite the clinician review brief."
        llm_text, err = _groq_chat(system, prompt)
        flags = safety_check_output(llm_text or "")
        if llm_text and not any(f in {"possible_dosage_advice", "possible_treatment_direction", "possible_prescription_or_diagnosis", "possible_diagnosis_claim"} for f in flags):
            cited = set(re.findall(r"\[(R\d+)\]", llm_text))
            cited_items = [it for it in items if it["ref"] in cited]
            content = llm_text + _sources_footer(cited_items or sources_used, "en")
            mode = "groq"
            safety_flags.extend(flags)
            if cited_items:
                sources_used = cited_items
        elif llm_text:
            safety_flags.extend(flags)
            safety_flags.append("llm_output_blocked_by_safety_agent")
        else:
            safety_flags.append("groq_unavailable_fallback")

    log_agent_run(db, "DoctorAssistantAgent", status="ok" if mode == "groq" else "deterministic", mode=mode,
                  user_id=doctor_user.id, duration_ms=int((time.time() - t0) * 1000),
                  detail="clinician review brief prepared (not stored)")
    log_agent_run(db, "SafetyAgent", status="ok" if not safety_flags or "llm_output_blocked_by_safety_agent" not in safety_flags else "blocked",
                  mode="deterministic", user_id=doctor_user.id, detail="brief safety check")

    return {
        "content": content,
        "mode": mode,
        "sources": [_item_to_source(it) for it in sources_used],
        "safety_flags": list(dict.fromkeys(safety_flags)),
        "disclaimer": "AI-assisted organization of the patient's shared records for clinician review. The treating clinician remains responsible for all clinical decisions.",
        "agent_trace": [
            {"agent": "DoctorAssistantAgent", "status": "ok", "mode": mode, "detail": f"{len(items)} retrieved item(s) from authorized patient"},
            {"agent": "SafetyAgent", "status": "ok", "mode": "deterministic", "detail": "output screened; no diagnosis or prescription generated"},
        ],
        "patient_label": _family_label(ctx),
        "data_gaps": gaps,
    }
