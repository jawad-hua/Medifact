"""Document classification + structured extraction.

Two modes:
  * groq        - structured JSON extraction with the Groq API (when GROQ_API_KEY is set)
  * deterministic - regex/heuristic extraction, no LLM, always available offline

Both modes only produce a *proposal* for the patient to review. Nothing here is
ever written into verified medical data automatically.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Optional

from ..config import settings
from . import ai_providers


# ----------------------------------------------------------------- helpers
MONTH_FORMATS = [
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d/%m/%y",
    "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y", "%d-%b-%Y", "%d-%b-%y",
]


def parse_date_flexible(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    raw = re.sub(r"\s+", " ", str(value)).strip().strip(".,;:")
    raw = re.sub(r"^(date|report date|prescription date|dated|d\.?t)\s*[:\-]?\s*", "", raw, flags=re.I)
    for fmt in MONTH_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    # embedded date inside a longer string
    m = re.search(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})\b", raw)
    if m:
        for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y"):
            try:
                return datetime.strptime(m.group(1), fmt).date().isoformat()
            except ValueError:
                continue
    m = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", raw)
    if m:
        return m.group(1)
    return None


# ------------------------------------------------------- Pakistani notations
PAK_FREQ_WORDS = {
    "OD": {"meaning": "once daily", "per_day": 1, "slots": ["morning"]},
    "QD": {"meaning": "once daily", "per_day": 1, "slots": ["morning"]},
    "BD": {"meaning": "twice daily", "per_day": 2, "slots": ["morning", "night"]},
    "BID": {"meaning": "twice daily", "per_day": 2, "slots": ["morning", "night"]},
    "TDS": {"meaning": "three times daily", "per_day": 3, "slots": ["morning", "afternoon", "night"]},
    "TID": {"meaning": "three times daily", "per_day": 3, "slots": ["morning", "afternoon", "night"]},
    "QID": {"meaning": "four times daily", "per_day": 4, "slots": ["morning", "afternoon", "evening", "night"]},
    "QDS": {"meaning": "four times daily", "per_day": 4, "slots": ["morning", "afternoon", "evening", "night"]},
    "QHS": {"meaning": "at bedtime", "per_day": 1, "slots": ["night"]},
    "HS": {"meaning": "at bedtime", "per_day": 1, "slots": ["night"]},
    "SOS": {"meaning": "only if needed", "per_day": None, "slots": []},
    "PRN": {"meaning": "only if needed", "per_day": None, "slots": []},
    "STAT": {"meaning": "immediately (single dose)", "per_day": 1, "slots": []},
}
PLUS_SLOTS_3 = ["morning", "afternoon", "night"]
PLUS_SLOTS_4 = ["morning", "afternoon", "evening", "night"]


def parse_pakistani_frequency(frequency: Optional[str]) -> dict[str, Any]:
    """Parse Pakistani prescription notation into a structured schedule hint.

    Supports 1+0+1 style grids, BD/TDS/SOS/HS, and local duration fractions
    (5/7 = 5 days, 1/52 = 1 week, 1/12 = 1 month). This is informational only;
    schedules are never auto-created from this parser.
    """
    raw = (frequency or "").strip()
    if not raw:
        return {"notation": None, "recognized": False, "meaning": None, "per_day": None, "slots": []}
    plus = re.fullmatch(r"(\d)\s*\+\s*(\d)(?:\s*\+\s*(\d))?(?:\s*\+\s*(\d))?", raw)
    if plus:
        counts = [int(g) for g in plus.groups() if g is not None]
        total = sum(counts)
        if len(counts) == 2:
            slots = [slot for slot, c in zip(["morning", "night"], counts) for _ in range(c)]
            meaning = "morning" if total and counts[0] and not counts[1] else (
                "night" if counts[1] and not counts[0] else "morning and night"
            )
        elif len(counts) == 3:
            slots = [slot for slot, c in zip(PLUS_SLOTS_3, counts) for _ in range(c)]
            meaning = f"{total} dose(s) per day (morning/afternoon/night grid)"
        else:
            slots = [slot for slot, c in zip(PLUS_SLOTS_4, counts) for _ in range(c)]
            meaning = f"{total} dose(s) per day (4-slot grid)"
        return {"notation": raw, "recognized": True, "meaning": meaning,
                "per_day": total or None, "slots": list(dict.fromkeys(slots)), "grid": counts}
    key = raw.upper().replace(".", "").strip()
    if key in PAK_FREQ_WORDS:
        info = PAK_FREQ_WORDS[key]
        return {"notation": key, "recognized": True, **info}
    low = raw.lower()
    if "twice" in low:
        return {"notation": raw, "recognized": True, **PAK_FREQ_WORDS["BD"]}
    if "thrice" in low or "three times" in low:
        return {"notation": raw, "recognized": True, **PAK_FREQ_WORDS["TDS"]}
    if "once" in low:
        return {"notation": raw, "recognized": True, **PAK_FREQ_WORDS["OD"]}
    if "bedtime" in low or "at night" in low:
        return {"notation": raw, "recognized": True, **PAK_FREQ_WORDS["HS"]}
    if "as needed" in low or "if needed" in low or "when required" in low:
        return {"notation": raw, "recognized": True, **PAK_FREQ_WORDS["SOS"]}
    m = re.search(r"every\s+(\d+)\s*(?:-\s*\d+\s*)?(?:hours?|hrs?)", low)
    if m:
        return {"notation": raw, "recognized": True, "meaning": f"every {m.group(1)} hours",
                "per_day": max(1, round(24 / max(1, int(m.group(1))))), "slots": []}
    return {"notation": raw, "recognized": False, "meaning": "not a standard Pakistani notation",
            "per_day": None, "slots": []}


def parse_duration_fraction(token: str) -> Optional[tuple[str, str]]:
    """Parse local duration fractions: 5/7 -> 5 days, 1/52 -> 1 week, 1/12 -> 1 month."""
    m = re.fullmatch(r"(\d+)\s*/\s*(7|52|12|365)", (token or "").strip())
    if not m:
        return None
    num, den = int(m.group(1)), int(m.group(2))
    if num <= 0:
        return None
    if den == 7:
        return f"{num} day" + ("s" if num != 1 else ""), f"{num} day" + ("s" if num != 1 else "")
    if den == 52:
        return f"{num} week" + ("s" if num != 1 else ""), f"{num} week" + ("s" if num != 1 else "")
    if den == 12:
        return f"{num} month" + ("s" if num != 1 else ""), f"{num} month" + ("s" if num != 1 else "")
    if den == 365:
        days = num
        return f"{days} day" + ("s" if days != 1 else ""), f"{days} day" + ("s" if days != 1 else "")
    return None


LOCAL_INSTRUCTION_PATTERNS: list[tuple[str, str]] = [
    (r"khana\s*(?:khane|khanay|khaane)?\s*(?:ke|k|sy|se|se)\s*baad|khane\s*ke\s*baad|khanay\s*ke\s*baad", "after meals"),
    (r"khana\s*(?:khane|khanay|khaane)?\s*(?:se|sy|s)\s*(?:pehle|pahle|pehlay)|khane\s*se\s*pehle|khanay\s*se\s*pehle", "before meals"),
    (r"nasht(?:ay|e|a)\s*(?:ke|k)\s*baad|nashtay\s*ke\s*baad", "after breakfast"),
    (r"nasht(?:ay|e|a)\s*(?:se|sy)\s*(?:pehle|pahle|pehlay)", "before breakfast"),
    (r"doodh\s*(?:ke|k)\s*(?:saath|sath)|doodh\s*ke\s*sath", "with milk"),
    (r"(?:bohat|bohot|zyada|puri)\s*(?:ka|ke)?\s*pani\s*(?:ke\s*saath|ke\s*sath)?|(?:bohat|bohot|zyada)\s*pani", "with plenty of water"),
    (r"raat\s*(?:ko|mein|me|men)|raat\s*ko", "at night"),
    (r"subah\s*(?:ko|mein)?", "in the morning"),
    (r"shaam\s*(?:ko|mein)?|sham\s*(?:ko|mein)?", "in the evening"),
    (r"khali\s*(?:pait|pet)|khali\s*paet", "on an empty stomach"),
    (r"zaroorat\s*(?:par|pe|ke\s*waqt|par)|jab\s*zaroorat\s*ho", "as needed"),
    (r"دوا\s*کھانے\s*کے\s*بعد|کھانے\s*کے\s*بعد", "after meals"),
    (r"کھانے\s*سے\s*پہلے", "before meals"),
    (r"دودھ\s*کے\s*ساتھ", "with milk"),
    (r"رات\s*کو", "at night"),
    (r"صبح", "in the morning"),
    (r"خالی\s*پیٹ", "on an empty stomach"),
    (r"ضرورت\s*کے\s*وقت", "as needed"),
    (r"زیادہ\s*پانی", "with plenty of water"),
]


def normalize_test_name(name: str) -> str:
    n = name.lower().strip()
    n = re.sub(r"[\(\)\[\]]", " ", n)
    n = re.sub(r"[^a-z0-9%\/\.\s\-]", " ", n)
    n = re.sub(r"\s+", " ", n).strip()
    return n


def _line_list(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").replace("\r", "\n").split("\n") if ln.strip()]


DOC_KEYWORDS = {
    "prescription": ["prescription", "rx", "tab.", "tab ", "cap.", "cap ", "syp.", "syrup", "mg", "tablet", "capsule"],
    "lab_report": ["laboratory", "lab report", "complete blood", "cbc", "hemoglobin", "haemoglobin", "reference range",
                   "blood sugar", "cholesterol", "creatinine", "biochemistry", "pathology", "diagnostics"],
    "radiology_report": ["radiology", "x-ray", "xray", "ultrasound", "mri", "ct scan", "scan report", "impression:"],
    "medical_certificate": ["medical certificate", "certificate", "fitness", "leave", "to whom it may concern"],
    "discharge_summary": ["discharge summary", "discharge", "admission date", "date of discharge"],
}


def classify_document(text: str, hint: Optional[str] = None) -> str:
    low = (text or "").lower()
    scores = {}
    for cat, words in DOC_KEYWORDS.items():
        scores[cat] = sum(1 for w in words if w in low)
    if hint and hint in DOC_KEYWORDS:
        scores[hint] = scores.get(hint, 0) + 3
    best = max(scores, key=lambda k: scores[k])
    if scores[best] <= 0:
        return hint if hint in DOC_KEYWORDS else "other"
    # A header explicitly saying "prescription" or Rx is a strong signal.
    if "prescription" in low or re.search(r"(^|\n)\s*rx\b", low):
        return "prescription"
    if scores["lab_report"] >= 2 and scores["prescription"] < 2:
        return "lab_report"
    return best


# ----------------------------------------------------------------- prescription
FORM_WORDS = {
    "tab": ("Tablet", "oral"), "tablet": ("Tablet", "oral"), "cap": ("Capsule", "oral"),
    "capsule": ("Capsule", "oral"), "syp": ("Syrup", "oral"), "syr": ("Syrup", "oral"),
    "susp": ("Suspension", "oral"), "inj": ("Injection", "parenteral"), "sachet": ("Sachet", "oral"),
    "cream": ("Cream", "topical"), "oint": ("Ointment", "topical"), "ointment": ("Ointment", "topical"),
    "gel": ("Gel", "topical"), "drops": ("Drops", "oral"), "inhaler": ("Inhaler", "inhalation"),
    "spray": ("Spray", "nasal/oral"),
}
STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?\s?(?:mg|mcg|µg|ug|gm|g|ml|iu|meq|%))\b", re.I)
PLUS_FREQ_RE = re.compile(r"\b(\d\s*\+\s*\d(?:\s*\+\s*\d(?:\s*\+\s*\d)?)?)\b")
WORD_FREQ_RE = re.compile(
    r"\b(OD|QD|BD|BID|TDS|TID|QID|QDS|SOS|PRN|STAT|HS|QHS|once daily|twice daily|thrice daily|"
    r"every\s+\d+\s*(?:-\s*\d+\s*)?(?:hours?|hrs?)|every\s+(?:morning|night|evening)|"
    r"\d+\s*times?\s*(?:a\s*|per\s*)?day(?:ly)?)\b",
    re.I,
)
DURATION_RE = re.compile(r"(?:x|×|for)\s*(\d+)\s*(days?|weeks?|months?|wks?|wks)\b", re.I)
FRACTION_DURATION_RE = re.compile(r"(?:x|×|for)?\s*(\d+\s*/\s*(?:7|52|12|365))\b", re.I)
ROUTE_RE = re.compile(r"\b(oral(?:ly)?|po|iv|im|sc|subcut(?:aneous(?:ly)?)?|topical(?:ly)?|inhaled|inhalation|nasal|rectal|ophthalmic)\b", re.I)
SPECIAL_PATTERNS = [
    r"after\s+(?:meals?|food|breakfast|lunch|dinner)", r"before\s+(?:meals?|food|breakfast|lunch|dinner)",
    r"with\s+(?:food|meals?|water|milk)", r"on\s+an?\s+empty\s+stomach", r"empty\s+stomach",
    r"at\s+bedtime", r"at\s+night", r"in\s+the\s+morning", r"plenty\s+of\s+water",
    r"apply\s+[a-z ]+", r"avoid\s+[a-z ]+", r"as\s+needed", r"if\s+needed", r"do\s+not\s+[a-z ]+",
    r"dissolve\s+[a-z ]+", r"shake\s+well", r"with\s+plenty\s+of\s+water",
]


def _parse_medicine_line(line: str) -> Optional[dict[str, Any]]:
    original = line.strip()
    if not original:
        return None
    work = re.sub(r"^\s*(?:\d+\s*[\).\-:]\s*|[-•*]\s*)", "", original).strip()

    form_key = None
    m = re.match(
        r"^(tab(?:let)?|cap(?:sule)?|syp|syr|susp|inj(?:ection)?|sachet|cream|oint(?:ment)?|gel|drops|inhaler|spray)\.?\s*[:\-]?\s*(.+)$",
        work, re.I,
    )
    if not m:
        # no form word: only accept lines that still carry an explicit schedule
        if not (PLUS_FREQ_RE.search(work) or WORD_FREQ_RE.search(work)):
            return None
        rest = work
    else:
        form_key = m.group(1).lower()
        rest = m.group(2).strip()

    form_name, route_default = FORM_WORDS.get(form_key, (None, None))

    route = None
    rm = ROUTE_RE.search(rest)
    if rm:
        route = rm.group(1).lower()
        rest = (rest[: rm.start()] + " " + rest[rm.end():]).strip()

    duration = None
    fdm = FRACTION_DURATION_RE.search(rest)
    if fdm:
        parsed = parse_duration_fraction(fdm.group(1))
        if parsed:
            duration = parsed[0]
            rest = (rest[: fdm.start()] + " " + rest[fdm.end():]).strip()
    if not duration:
        dm = DURATION_RE.search(rest)
        if dm:
            duration = f"{dm.group(1)} {dm.group(2).lower()}"
            rest = (rest[: dm.start()] + " " + rest[dm.end():]).strip()

    frequency = None
    plus_matches = list(PLUS_FREQ_RE.finditer(rest))
    if plus_matches:
        fm = plus_matches[-1]
        frequency = re.sub(r"\s+", "", fm.group(1))
        rest = (rest[: fm.start()] + " " + rest[fm.end():]).strip()
    else:
        fm = WORD_FREQ_RE.search(rest)
        if fm:
            frequency = fm.group(1).strip()
            rest = (rest[: fm.start()] + " " + rest[fm.end():]).strip()

    special_parts: list[str] = []
    for pat in SPECIAL_PATTERNS:
        sm = re.search(pat, rest, re.I)
        if sm:
            special_parts.append(sm.group(0).strip().lower())
            rest = (rest[: sm.start()] + " " + rest[sm.end():]).strip()
    for pat, normalized in LOCAL_INSTRUCTION_PATTERNS:
        sm = re.search(pat, rest, re.I)
        if sm:
            special_parts.append(normalized)
            rest = (rest[: sm.start()] + " " + rest[sm.end():]).strip()
    # Also detect local instruction patterns that are not separated by spaces/commas.
    for pat, normalized in LOCAL_INSTRUCTION_PATTERNS:
        if normalized not in special_parts:
            sm = re.search(pat, rest, re.I)
            if sm:
                special_parts.append(normalized)
                rest = (rest[: sm.start()] + " " + rest[sm.end():]).strip()
    special = "; ".join(dict.fromkeys(p for p in special_parts if p)) or None

    strength = None
    sm = STRENGTH_RE.search(rest)
    name = rest
    if sm:
        strength = re.sub(r"\s+", "", sm.group(1))
        name = (rest[: sm.start()] + " " + rest[sm.end():]).strip()

    name = re.sub(r"\s+", " ", name).strip(" -:;,.")
    if not name or len(name) < 2:
        return None
    if re.fullmatch(r"[0-9.\s]+", name):
        return None
    # Drop obvious non-medicine header/footer lines
    low = name.lower()
    if any(k in low for k in ["follow up", "follow-up", "advice", "patient name", "pmdc", "clinic", "signature"]):
        return None

    dose = frequency if frequency else None
    uncertain_fields = []
    if not strength:
        uncertain_fields.append("strength")
    if not frequency:
        uncertain_fields.append("frequency")
    if not duration:
        uncertain_fields.append("duration")
    if not route:
        route = route_default
    if not route:
        uncertain_fields.append("route")

    if not strength and not frequency:
        return None

    frequency_parsed = parse_pakistani_frequency(frequency) if frequency else {
        "notation": None, "recognized": False, "meaning": None, "per_day": None, "slots": []
    }
    field_confidence = {
        "medicine_name": 0.94 if form_key and len(name) >= 3 else 0.72,
        "strength": 0.95 if strength else 0.25,
        "frequency": 0.95 if (frequency and frequency_parsed.get("recognized")) else (0.7 if frequency else 0.2),
        "duration": 0.93 if duration else 0.3,
        "route": 0.92 if route else 0.4,
        "special_instructions": 0.88 if special else 0.5,
    }
    return {
        "medicine_name": name[:200],
        "form": form_name,
        "strength": strength,
        "dose": dose,
        "frequency": frequency,
        "frequency_parsed": frequency_parsed,
        "duration": duration,
        "route": route,
        "special_instructions": special,
        "uncertain_fields": uncertain_fields,
        "field_confidence": field_confidence,
        "source_line": original[:500],
        "source_text": original[:500],
    }


def parse_prescription_text(text: str) -> dict[str, Any]:
    lines = _line_list(text)
    full = "\n".join(lines)
    field_confidence: dict[str, str] = {}
    confidence_scores: dict[str, float] = {}
    field_sources: dict[str, str] = {}
    warnings: list[str] = []

    doctor_name = None
    for ln in lines:
        m = re.search(r"\bDr\.?\s+([A-Za-z][A-Za-z.'\s]{2,60})", ln)
        if m:
            candidate = m.group(1)
            candidate = re.split(
                r"\b(MBBS|FCPS|MRCP|MCPS|MD|MS|BDS|Consultant|Clinic|Hospital|PMDC|Reg|Medical|Specialist|Surgeon)\b",
                candidate,
            )[0].strip(" .,-")
            if candidate and len(candidate) >= 3:
                doctor_name = f"Dr. {candidate.title()}"
                field_confidence["doctor_name"] = "high" if "dr" in ln.lower() else "medium"
                confidence_scores["doctor_name"] = 0.9 if "dr" in ln.lower() else 0.65
                field_sources["doctor_name"] = ln.strip()[:400]
                break
    if not doctor_name:
        warnings.append("Doctor name could not be reliably identified.")

    pmdc = None
    m = re.search(r"PMDC\s*(?:Reg(?:istration)?\.?\s*(?:No\.?|#)?)?\s*[:\-]?\s*([A-Za-z0-9\-/]{3,30})", full, re.I)
    if m:
        pmdc = m.group(1)
        confidence_scores["doctor_pmdc"] = 0.9
        field_sources["doctor_pmdc"] = m.group(0)[:400]

    clinic_name = None
    for ln in lines:
        m = re.search(r"((?:[A-Z][A-Za-z.'&-]+\s+){0,4}(?:Clinic|Hospital|Medical Centre|Medical Center|Health Centre|Health Center))", ln)
        if m and not re.search(r"patient|address", ln, re.I):
            clinic_name = m.group(1).strip()
            confidence_scores["clinic_name"] = 0.8
            field_sources["clinic_name"] = ln.strip()[:400]
            break

    patient_name = None
    m = re.search(r"(?:Patient(?:'s)?\s*Name|Patient|Pt\.?)\s*[:\-]\s*([A-Za-z][A-Za-z .]{2,60})", full, re.I)
    if m:
        patient_name = re.split(r"\b(Date|Age|Sex|Gender|MR|ID|CNIC)\b", m.group(1), flags=re.I)[0].strip(" .,-") or None
        if patient_name:
            confidence_scores["patient_name"] = 0.85
            field_sources["patient_name"] = m.group(0)[:400]

    prescription_date = None
    for ln in lines:
        if re.search(r"\bdate\b", ln, re.I):
            candidate = parse_date_flexible(ln)
            if candidate:
                prescription_date = candidate
                field_confidence["prescription_date"] = "high" if "date" in ln.lower() else "medium"
                confidence_scores["prescription_date"] = 0.9 if "date" in ln.lower() else 0.7
                field_sources["prescription_date"] = ln.strip()[:400]
                break
    if not prescription_date:
        m = re.search(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})\b", full)
        if m:
            prescription_date = parse_date_flexible(m.group(1))
            field_confidence["prescription_date"] = "medium"
            confidence_scores["prescription_date"] = 0.6
            field_sources["prescription_date"] = m.group(0)[:400]
    if not prescription_date:
        warnings.append("Prescription date was not found; please enter it manually.")

    medicines: list[dict[str, Any]] = []
    for ln in lines:
        item = _parse_medicine_line(ln)
        if item:
            medicines.append(item)
    if not medicines:
        warnings.append("No medicine lines could be parsed confidently. Add or edit medicines manually before verifying.")

    notes_lines: list[str] = []
    for ln in lines:
        if re.match(r"^(advice|notes?|follow[\s-]?up|instructions?|diet|rest)\b\s*[:\-]?", ln, re.I):
            if not _parse_medicine_line(ln):
                notes_lines.append(ln.strip())
    notes = " | ".join(dict.fromkeys(notes_lines)).strip()

    confidence_values = []
    for med in medicines:
        if len(med["uncertain_fields"]) == 0:
            confidence_values.append("high")
        elif med["uncertain_fields"] in (["duration"], ["route"], ["duration", "route"]):
            confidence_values.append("medium")
        else:
            confidence_values.append("low")

    return {
        "doctor_name": doctor_name,
        "doctor_pmdc": pmdc,
        "clinic_name": clinic_name,
        "patient_name": patient_name,
        "prescription_date": prescription_date,
        "medicines": medicines,
        "medicine_confidence": confidence_values,
        "field_confidence": field_confidence,
        "field_confidence_scores": confidence_scores,
        "field_sources": field_sources,
        "notes": notes,
        "warnings": warnings,
    }


# ----------------------------------------------------------------- laboratory
LAB_HEADER_WORDS = [
    "patient", "name", "age", "sex", "gender", "date", "report", "sample", "lab no", "lab no.",
    "collected", "received", "printed", "method", "reference", "ref range", "ref. range", "unit",
    "normal range", "doctor", "dr.", "address", "phone", "registration", "mrn", "id no",
]
FLAG_WORDS = {"high": "High", "h": "High", "low": "Low", "l": "Low", "normal": "Normal",
              "abnormal": "Abnormal", "positive": "Positive", "negative": "Negative",
              "reactive": "Reactive", "non-reactive": "Non-reactive", "nonreactive": "Non-reactive"}
RANGE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)", re.I)
LIMIT_RANGE_RE = re.compile(r"(?:<|>|less than|greater than|up to|upto|≤|≥)\s*\d+(?:\.\d+)?", re.I)
UNIT_RE = re.compile(r"^[A-Za-zµμ%][A-Za-z0-9µμ%/\^\.\*\-]{0,20}$")
LIMIT_UPPER_RE = re.compile(r"^(?:<|≤|less than|up to|upto)\s*(\d+(?:\.\d+)?)$", re.I)
LIMIT_LOWER_RE = re.compile(r"^(?:>|≥|greater than)\s*(\d+(?:\.\d+)?)$", re.I)


def _numeric_value(value: Optional[str]) -> Optional[float]:
    if value is None:
        return None
    raw = str(value).strip().replace(",", "")
    m = re.fullmatch(r"(?:<|>|≤|≥)?\s*(-?\d+(?:\.\d+)?)", raw)
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def compute_range_status(value: Optional[str], reference_range: Optional[str]) -> str:
    """Calculate Low/Normal/High ONLY from the numerical reference range printed on the report.

    Returns 'Unknown' when the result or reference range is non-numeric or absent.
    A printed flag is never used to derive this status and this status is not a diagnosis.
    """
    val = _numeric_value(value)
    ref = (reference_range or "").strip()
    if val is None or not ref:
        return "Unknown"
    rm = RANGE_RE.search(ref)
    if rm:
        try:
            low, high = float(rm.group(1)), float(rm.group(2))
        except ValueError:
            return "Unknown"
        if low > high:
            low, high = high, low
        if val < low:
            return "Low"
        if val > high:
            return "High"
        return "Normal"
    um = LIMIT_UPPER_RE.match(ref)
    if um:
        return "High" if val > float(um.group(1)) else "Normal"
    lm = LIMIT_LOWER_RE.match(ref)
    if lm:
        return "Low" if val < float(lm.group(1)) else "Normal"
    return "Unknown"


def _clean_unit(unit: str) -> str:
    u = unit.strip(",;()")
    u = u.replace("μ", "µ")
    return u


def parse_lab_text(text: str) -> dict[str, Any]:
    lines = _line_list(text)
    full = "\n".join(lines)

    lab_name = None
    for ln in lines[:8]:
        m = re.search(r"((?:[A-Z][A-Za-z&.'-]+\s+){0,5}(?:Laboratory|Laboratories|Lab|Labs|Diagnostics|Diagnostic Centre|Diagnostic Center|Pathology))", ln)
        if m:
            cand = m.group(1).strip(" :-")
            if len(cand) >= 4 and "laboratory report" not in cand.lower() and "lab report" not in cand.lower():
                lab_name = cand
                break

    report_date = None
    for ln in lines:
        if re.search(r"\b(date|collected|reported|sample)\b", ln, re.I):
            cand = parse_date_flexible(ln)
            if cand:
                report_date = cand
                break
    if not report_date:
        m = re.search(r"\b(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})\b", full)
        if m:
            report_date = parse_date_flexible(m.group(1))

    results: list[dict[str, Any]] = []
    for ln in lines:
        raw = ln.strip()
        if len(raw) < 4 or len(raw) > 200:
            continue
        low = raw.lower()
        if any(low.startswith(h) for h in LAB_HEADER_WORDS) and not re.search(r"\d", raw):
            continue
        if re.match(r"^(page|lab no|sample|patient|name|age|sex|date|report|ref)", low):
            continue
        tokens = re.split(r"\s+", raw.replace(":", " : "))
        # locate first purely numeric token (optionally prefixed with < or >)
        idx = None
        for i, tok in enumerate(tokens):
            if re.fullmatch(r"[<>]?\d+(?:\.\d+)?", tok) and i > 0:
                idx = i
                break
        if idx is not None:
            name = " ".join(tokens[:idx]).strip(" :-")
            name = re.sub(r"\s*:\s*$", "", name)
            value = tokens[idx]
            rest = tokens[idx + 1:]
        else:
            # qualitative results e.g. "Dengue NS1 Antigen  Positive"
            qual_idx = None
            for i, tok in enumerate(tokens):
                if i > 0 and tok.strip("()[],").lower() in {"positive", "negative", "reactive", "non-reactive", "nonreactive"}:
                    qual_idx = i
                    break
            if qual_idx is None or qual_idx < 1:
                continue
            name = " ".join(tokens[:qual_idx]).strip(" :-")
            value = tokens[qual_idx].strip("()[],")
            rest = tokens[qual_idx + 1:]

        # name sanity: must contain letters, not a header, not too long, not date-like
        if len(name) < 2 or len(name) > 60 or not re.search(r"[A-Za-z]", name):
            continue
        name_low = name.lower()
        if any(w == name_low or name_low.startswith(w + " ") for w in ["patient", "date", "report", "sample", "ref", "reference", "lab", "age", "sex", "name", "page"]):
            continue
        if name_low in {"name", "test", "result", "value", "units", "unit"}:
            continue
        if re.search(r"\b(patient|report date|lab no|sample date)\b", name_low):
            continue
        if re.search(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}", name):
            continue

        rest_text = " ".join(rest)
        unit = None
        if rest:
            cand_unit = rest[0].strip("()[],;")
            if (
                cand_unit
                and UNIT_RE.match(cand_unit)
                and cand_unit.lower() not in FLAG_WORDS
                and not re.fullmatch(r"\d+(?:\.\d+)?", cand_unit)
                and not RANGE_RE.fullmatch(cand_unit)
                and len(cand_unit) <= 18
            ):
                # avoid swallowing words like "High"/"Normal" or range connectors
                unit = _clean_unit(cand_unit)

        reference = None
        rm = RANGE_RE.search(rest_text)
        if rm:
            reference = f"{rm.group(1)} - {rm.group(2)}"
        else:
            lm = LIMIT_RANGE_RE.search(rest_text)
            if lm:
                reference = lm.group(0).strip()

        flag = None
        for tok in reversed(rest):
            cleaned = tok.strip("()[],;.").lower()
            if cleaned in FLAG_WORDS:
                flag = FLAG_WORDS[cleaned]
                break
            if cleaned in {"*", "(h)", "(l)", "hh", "ll"}:
                flag = "High" if cleaned in {"(h)", "hh"} else "Low"
                break

        # trim name trailing punctuation and any accidental ":" etc.
        name = re.sub(r"\s+", " ", name).strip(" -:;,.")
        if not name:
            continue

        uncertain = bool(not unit or not reference)
        range_status = compute_range_status(value[:100], reference[:100] if reference else None)
        results.append({
            "test_name": name[:120],
            "test_name_normalized": normalize_test_name(name)[:120],
            "result_value": value[:100],
            "unit": unit[:60] if unit else None,
            "reference_range": reference[:100] if reference else None,
            "abnormal_flag": flag,
            "range_status": range_status,
            "uncertain": uncertain,
            "source_text": raw[:400],
        })

    # de-duplicate lines with identical name+value (some PDFs repeat headers)
    seen = set()
    unique_results = []
    for r in results:
        key = (r["test_name_normalized"], r["result_value"], r["reference_range"])
        if key in seen:
            continue
        seen.add(key)
        unique_results.append(r)

    high = sum(1 for r in unique_results if r["abnormal_flag"] == "High")
    low = sum(1 for r in unique_results if r["abnormal_flag"] == "Low")
    abnormal = sum(1 for r in unique_results if r["abnormal_flag"] in ("Abnormal", "Positive", "Reactive"))
    warnings: list[str] = []
    if not unique_results:
        warnings.append("No laboratory values could be reliably extracted. Review the original report and enter values manually.")
    if any(r["uncertain"] for r in unique_results):
        warnings.append("Some results are missing a unit or reference range; they are marked uncertain for review.")
    if unique_results:
        summary = (
            f"Lab report dated {report_date or 'unknown date'}"
            f"{' from ' + lab_name if lab_name else ''}: {len(unique_results)} result(s) extracted. "
            f"Flags printed on report: {high} high, {low} low, {abnormal} abnormal/positive. "
            "Values are transcribed from the uploaded document and must be verified before use."
        )
    else:
        summary = "Laboratory report uploaded; values could not be extracted automatically."

    return {
        "lab_name": lab_name,
        "report_date": report_date,
        "results": unique_results,
        "summary": summary,
        "warnings": warnings,
        "field_confidence": {
            "lab_name": "medium" if lab_name else "low",
            "report_date": "medium" if report_date else "low",
        },
    }


def summarize_other_document(text: str, category: str) -> dict[str, Any]:
    lines = _line_list(text)
    snippet = " ".join(lines[:12])[:900]
    return {
        "summary": snippet or "No readable text was extracted from this document.",
        "document_date": parse_date_flexible(next((ln for ln in lines if re.search(r"\bdate\b", ln, re.I)), "")) if lines else None,
        "warnings": ["Review the summary against the original document."],
        "field_confidence": {},
    }


def deterministic_extract(text: str, category_hint: Optional[str] = None) -> dict[str, Any]:
    category = classify_document(text, category_hint)
    if category == "prescription":
        fields = parse_prescription_text(text)
    elif category == "lab_report":
        fields = parse_lab_text(text)
    else:
        fields = summarize_other_document(text, category)
    return {
        "document_type": category,
        "detected_category": category,
        "mode": "deterministic",
        "ai_provider": None,
        "fields": fields,
        "warnings": fields.get("warnings", []),
        "requires_review": True,
    }


# ----------------------------------------------------------------- AI providers
def groq_available() -> bool:
    return bool(settings.groq_api_key)


def ai_available() -> bool:
    return ai_providers.ai_available()


def _ai_json(system: str, user: str, *, prompt_name: str, db=None, user_id: Optional[str] = None
             ) -> tuple[Optional[dict], Optional[str], dict]:
    if not ai_providers.ai_available():
        return None, "No AI provider is configured.", {"provider": None, "model": None, "status": "no_provider"}
    result = ai_providers.generate(
        "reasoning", system, user, json_mode=True, prompt_name=prompt_name, db=db, user_id=user_id,
    )
    meta = result.meta()
    if not result.ok:
        return None, f"AI request failed ({result.error_type or 'unknown'}).", meta
    try:
        data = json.loads(result.text)
    except Exception:
        return None, "AI provider returned an invalid JSON response.", meta
    if not isinstance(data, dict):
        return None, "AI provider returned a non-object response.", meta
    return data, None, meta


PRESCRIPTION_SYSTEM = """You transcribe medical prescriptions into JSON. Use ONLY the text provided.
Never invent medicines, strengths, dates, doctors or instructions. If a value is not clearly present, use null.
Return JSON with exactly these keys:
{"doctor_name": string|null, "prescription_date": "YYYY-MM-DD"|null, "patient_name": string|null,
 "clinic_name": string|null, "doctor_pmdc": string|null,
 "medicines": [{"medicine_name": string, "strength": string|null, "dose": string|null, "frequency": string|null,
   "duration": string|null, "route": string|null, "special_instructions": string|null,
   "uncertain_fields": [string], "field_confidence": {field: number 0..1}, "source_text": string|null}],
 "field_confidence": {"doctor_name": "high"|"medium"|"low", "prescription_date": "high"|"medium"|"low"},
 "field_confidence_scores": {field: number 0..1}, "field_sources": {field: string},
 "warnings": [string], "notes": string}
Rules: copy frequency/dose exactly as written (e.g. "1+0+1", "BD", "TDS", "5/7", "1/52"). List a field in uncertain_fields
when the source text is ambiguous, partially cut off or could be misread by OCR. Include source_text copied from the
document for each medicine. Never output medical advice."""

LAB_SYSTEM = """You transcribe laboratory reports into JSON. Use ONLY the text provided.
Never invent test names, values, units, ranges or flags. abnormal_flag must be null unless a flag such as High/Low/
Positive is explicitly printed. Return JSON with exactly these keys:
{"lab_name": string|null, "report_date": "YYYY-MM-DD"|null,
 "results": [{"test_name": string, "result_value": string, "unit": string|null,
   "reference_range": string|null, "abnormal_flag": string|null, "uncertain": boolean, "source_text": string|null}],
 "summary": string, "warnings": [string]}
Mark a result uncertain=true if its unit or reference range is unclear or missing. Do not diagnose."""


def _confidence_from_uncertain(med: dict) -> dict[str, float]:
    uncertain = set(med.get("uncertain_fields") or [])
    base = {
        "medicine_name": 0.9, "strength": 0.9, "frequency": 0.9, "duration": 0.88,
        "route": 0.85, "special_instructions": 0.82,
    }
    for key in uncertain:
        if key in base:
            base[key] = 0.35
    if not med.get("strength"):
        base["strength"] = 0.25
    if not med.get("frequency"):
        base["frequency"] = 0.2
    if not med.get("duration"):
        base["duration"] = 0.3
    if not med.get("route"):
        base["route"] = 0.4
    if not med.get("special_instructions"):
        base["special_instructions"] = 0.5
    return base


def extract_document(
    text: str,
    category_hint: Optional[str] = None,
    allow_groq: bool = True,
    *,
    db=None,
    user_id: Optional[str] = None,
) -> dict[str, Any]:
    """Run the best available extractor. Always returns requires_review=True."""
    det = deterministic_extract(text, category_hint)
    category = det["detected_category"]
    base_fields = det["fields"]

    if not allow_groq or not ai_providers.ai_available() or not (text or "").strip():
        return det

    if category == "prescription":
        user_prompt = f"Document text:\n---\n{text[:12000]}\n---\nTranscribe as JSON."
        data, err, meta = _ai_json(PRESCRIPTION_SYSTEM, user_prompt, prompt_name="extraction_prescription",
                                   db=db, user_id=user_id)
        if data is None:
            det["warnings"].append(err or "AI provider unavailable; used deterministic extraction.")
            det["provider_meta"] = meta
            return det
        provider = meta.get("provider")
        if provider == ai_providers.MOCK:
            # Clearly labelled MockLLM mode: deterministic extraction is authoritative.
            det["mode"] = "mockllm"
            det["ai_provider"] = "mockllm"
            det["provider_meta"] = meta
            det["warnings"].append("MockLLM development mode: deterministic parsers produced these fields; no real AI was called.")
            return det
        base_by_name = {str(m.get("medicine_name", "")).lower(): m for m in base_fields.get("medicines", [])}
        # Merge: deterministic fills anything the AI omitted.
        merged = {
            "doctor_name": data.get("doctor_name") or base_fields.get("doctor_name"),
            "doctor_pmdc": data.get("doctor_pmdc") or base_fields.get("doctor_pmdc"),
            "clinic_name": data.get("clinic_name") or base_fields.get("clinic_name"),
            "patient_name": data.get("patient_name") or base_fields.get("patient_name"),
            "prescription_date": parse_date_flexible(data.get("prescription_date")) or base_fields.get("prescription_date"),
            "medicines": [],
            "field_confidence": data.get("field_confidence") or base_fields.get("field_confidence") or {},
            "field_confidence_scores": data.get("field_confidence_scores") or base_fields.get("field_confidence_scores") or {},
            "field_sources": data.get("field_sources") or base_fields.get("field_sources") or {},
            "warnings": list(dict.fromkeys((data.get("warnings") or []) + base_fields.get("warnings", []))),
            "notes": data.get("notes") or "",
        }
        ai_meds = data.get("medicines") if isinstance(data.get("medicines"), list) else []
        for med in ai_meds:
            if not isinstance(med, dict) or not med.get("medicine_name"):
                continue
            name = str(med.get("medicine_name"))[:200]
            det_med = base_by_name.get(name.lower(), {})
            conf = med.get("field_confidence") if isinstance(med.get("field_confidence"), dict) else None
            if not conf:
                conf = _confidence_from_uncertain(med)
            source_text = med.get("source_text") or det_med.get("source_line") or det_med.get("source_text")
            merged["medicines"].append({
                "medicine_name": name,
                "strength": (str(med["strength"]) if med.get("strength") else None),
                "dose": (str(med["dose"]) if med.get("dose") else None),
                "frequency": (str(med["frequency"]) if med.get("frequency") else None),
                "frequency_parsed": parse_pakistani_frequency(str(med.get("frequency")) if med.get("frequency") else None),
                "duration": (str(med["duration"]) if med.get("duration") else None),
                "route": (str(med["route"]) if med.get("route") else None),
                "special_instructions": (str(med["special_instructions"]) if med.get("special_instructions") else None),
                "uncertain_fields": med.get("uncertain_fields") if isinstance(med.get("uncertain_fields"), list) else [],
                "field_confidence": conf,
                "source_text": str(source_text)[:500] if source_text else None,
                "source_line": str(source_text)[:500] if source_text else None,
            })
        if not merged["medicines"]:
            merged["medicines"] = base_fields.get("medicines", [])
        return {
            "document_type": "prescription",
            "detected_category": "prescription",
            "mode": provider,
            "ai_provider": provider,
            "provider_meta": meta,
            "fields": merged,
            "warnings": merged["warnings"],
            "requires_review": True,
        }

    if category == "lab_report":
        user_prompt = f"Laboratory report text:\n---\n{text[:12000]}\n---\nTranscribe as JSON."
        data, err, meta = _ai_json(LAB_SYSTEM, user_prompt, prompt_name="extraction_lab", db=db, user_id=user_id)
        if data is None:
            det["warnings"].append(err or "AI provider unavailable; used deterministic extraction.")
            det["provider_meta"] = meta
            return det
        provider = meta.get("provider")
        if provider == ai_providers.MOCK:
            det["mode"] = "mockllm"
            det["ai_provider"] = "mockllm"
            det["provider_meta"] = meta
            det["warnings"].append("MockLLM development mode: deterministic parsers produced these fields; no real AI was called.")
            return det
        results = []
        ai_results = data.get("results") if isinstance(data.get("results"), list) else []
        for row in ai_results:
            if not isinstance(row, dict) or not row.get("test_name"):
                continue
            test_name = str(row.get("test_name"))[:120]
            value = str(row.get("result_value"))[:100] if row.get("result_value") is not None else None
            ref = str(row["reference_range"])[:100] if row.get("reference_range") else None
            results.append({
                "test_name": test_name,
                "test_name_normalized": normalize_test_name(test_name)[:120],
                "result_value": value,
                "unit": str(row["unit"])[:60] if row.get("unit") else None,
                "reference_range": ref,
                "abnormal_flag": str(row["abnormal_flag"])[:40] if row.get("abnormal_flag") else None,
                "range_status": compute_range_status(value, ref),
                "uncertain": bool(row.get("uncertain", False)),
                "source_text": str(row.get("source_text"))[:400] if row.get("source_text") else None,
            })
        if not results:
            results = base_fields.get("results", [])
        merged = {
            "lab_name": data.get("lab_name") or base_fields.get("lab_name"),
            "report_date": parse_date_flexible(data.get("report_date")) or base_fields.get("report_date"),
            "results": results,
            "summary": data.get("summary") or base_fields.get("summary"),
            "warnings": list(dict.fromkeys((data.get("warnings") or []) + base_fields.get("warnings", []))),
            "field_confidence": base_fields.get("field_confidence", {}),
        }
        return {
            "document_type": "lab_report",
            "detected_category": "lab_report",
            "mode": provider,
            "ai_provider": provider,
            "provider_meta": meta,
            "fields": merged,
            "warnings": merged["warnings"],
            "requires_review": True,
        }

    # Other documents: optional factual summary via the configured provider.
    data, err, meta = _ai_json(
        "Summarize the medical document in 2-3 factual sentences. Return JSON {\"summary\": string, \"document_date\": \"YYYY-MM-DD\"|null, \"issuer\": string|null, \"warnings\": [string]}. Only use the provided text; never add medical advice.",
        f"Document category hint: {category}\n---\n{text[:8000]}\n---",
        prompt_name="extraction_other", db=db, user_id=user_id,
    )
    if data is None:
        det["warnings"].append(err or "AI provider unavailable; used deterministic summary.")
        det["provider_meta"] = meta
        return det
    provider = meta.get("provider")
    if provider == ai_providers.MOCK:
        det["mode"] = "mockllm"
        det["ai_provider"] = "mockllm"
        det["provider_meta"] = meta
        det["warnings"].append("MockLLM development mode: deterministic summary produced; no real AI was called.")
        return det
    fields = {
        "summary": data.get("summary") or base_fields.get("summary"),
        "document_date": parse_date_flexible(data.get("document_date")) or base_fields.get("document_date"),
        "issuer": data.get("issuer"),
        "warnings": list(dict.fromkeys((data.get("warnings") or []) + base_fields.get("warnings", []))),
        "field_confidence": base_fields.get("field_confidence", {}),
    }
    return {
        "document_type": category,
        "detected_category": category,
        "mode": provider,
        "ai_provider": provider,
        "provider_meta": meta,
        "fields": fields,
        "warnings": fields["warnings"],
        "requires_review": True,
    }
