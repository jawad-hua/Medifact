"""Cached English/Urdu laboratory test explanations.

Cache key: (normalized test name, language). Only the authenticated patient's own
lab results supply the values. AI is optional; a deterministic explanation is
always available and cached without making an LLM call.
"""
from __future__ import annotations

import re
from typing import Optional

from sqlalchemy.orm import Session

from ..models import LabExplanation, utcnow
from . import ai_providers
from .extractors import compute_range_status, normalize_test_name

DISCLAIMER_EN = (
    "General information about what this test measures, not a diagnosis or treatment advice. "
    "Discuss abnormal results with a qualified clinician."
)
DISCLAIMER_UR = (
    "یہ صرف ٹیسٹ کے بارے میں عمومی معلومات ہیں، یہ تشخیص یا علاج کا مشورہ نہیں۔ "
    "غیر معمولی نتائج کے لیے مستند ڈاکٹر سے رجوع کریں۔"
)

TEST_MEANINGS_EN = {
    "hemoglobin": "Hemoglobin is the protein in red blood cells that carries oxygen around the body.",
    "haemoglobin": "Hemoglobin is the protein in red blood cells that carries oxygen around the body.",
    "wbc": "White blood cells (WBC) are part of the immune system and help the body respond to infection and inflammation.",
    "total leucocyte count": "Total leucocyte count measures the number of white blood cells in the blood.",
    "platelets": "Platelets help the blood clot and stop bleeding.",
    "creatinine": "Creatinine is a waste product that kidneys filter out; it is commonly used to assess kidney function.",
    "glucose": "Glucose (blood sugar) is the main sugar the body uses for energy.",
    "cholesterol": "Cholesterol is a type of fat in the blood; doctors look at it together with other cardiovascular risk factors.",
    "ldl": "LDL cholesterol is often called 'bad' cholesterol because higher levels are associated with heart risk over time.",
    "hdl": "HDL cholesterol is often called 'good' cholesterol and helps carry cholesterol away from arteries.",
    "triglycerides": "Triglycerides are a type of fat in the blood used for energy storage.",
    "vitamin d": "Vitamin D supports bone health and normal calcium absorption.",
}

TEST_MEANINGS_UR = {
    "hemoglobin": "ہیموگلوبن خون کے سرخ خلیوں میں موجود پروٹین ہے جو جسم میں آکسیجن پہنچاتا ہے۔",
    "haemoglobin": "ہیموگلوبن خون کے سرخ خلیوں میں موجود پروٹین ہے جو جسم میں آکسیجن پہنچاتا ہے۔",
    "wbc": "سفید خلیے (WBC) مدافعتی نظام کا حصہ ہیں اور انفیکشن و سوزش میں جسم کا ردعمل بناتے ہیں۔",
    "total leucocyte count": "کل لیوکوسائٹ کاؤنٹ خون میں سفید خلیوں کی تعداد ناپتا ہے۔",
    "platelets": "پلیٹلیٹس خون کو جمنے اور خون بہنے کو روکنے میں مدد دیتے ہیں۔",
    "creatinine": "کریٹینائن ایک فضلہ ہے جو گردے صاف کرتے ہیں؛ یہ گردوں کے کام کا اندازہ لگانے کے لیے استعمال ہوتا ہے۔",
    "glucose": "گلوکوز (بلڈ شوگر) وہ اہم شکر ہے جو جسم توانائی کے لیے استعمال کرتا ہے۔",
    "cholesterol": "کولیسٹرول خون میں چکنائی کی ایک قسم ہے؛ ڈاکٹر اسے دیگر عوامل کے ساتھ دیکھتے ہیں۔",
    "ldl": "ایل ڈی ایل کولیسٹرول کو اکثر 'خراب' کولیسٹرول کہا جاتا ہے؛ وقت کے ساتھ اس کی زیادہ مقدار دل کے خطرے سے جڑی ہوتی ہے۔",
    "hdl": "ایچ ڈی ایل کولیسٹرول کو اکثر 'اچھا' کولیسٹرول کہا جاتا ہے اور یہ شریانوں سے کولیسٹرول ہٹانے میں مدد دیتا ہے۔",
    "triglycerides": "ٹرائگلیسرائیڈز خون میں چکنائی کی ایک قسم ہے جو توانائی کے ذخیرے کے لیے استعمال ہوتی ہے۔",
    "vitamin d": "وٹامن ڈی ہڈیوں کی صحت اور کیلشیم کے جذب میں مدد دیتا ہے۔",
}


def _lookup_meaning(name_norm: str, language: str) -> Optional[str]:
    table = TEST_MEANINGS_UR if language == "ur" else TEST_MEANINGS_EN
    if name_norm in table:
        return table[name_norm]
    for key, text in table.items():
        if key in name_norm or name_norm in key:
            return text
    return None


def _deterministic_explanation(test_name: str, result: Optional[dict], language: str) -> str:
    norm = normalize_test_name(test_name)
    meaning = _lookup_meaning(norm, language)
    if language == "ur":
        parts = [meaning or f"{test_name} ایک طبی لیبارٹری ٹیسٹ ہے جو آپ کے ریکارڈ میں موجود ہے۔"]
        if result:
            value = f"{result.get('result_value') or 'درج نہیں'} {result.get('unit') or ''}".strip()
            ref = result.get("reference_range")
            status = result.get("range_status") or compute_range_status(result.get("result_value"), ref)
            parts.append(f"آپ کے آخری ریکارڈ شدہ نتیجے کی قدر: {value}۔")
            if ref:
                parts.append(f"رپورٹ پر درج حوالہ جاتی حد: {ref}۔")
                parts.append("رپورٹ کی درج حد کے مطابق یہ قدر " + {
                    "Low": "کم", "High": "زیادہ", "Normal": "حد کے اندر", "Unknown": "غیر واضح",
                }.get(status, "غیر واضح") + " ہے۔")
            else:
                parts.append("اس نتیجے کے ساتھ رپورٹ پر کوئی عددی حوالہ جاتی حد درج نہیں تھی۔")
        parts.append(DISCLAIMER_UR)
        return "\n".join(parts)

    parts = [meaning or f"{test_name} is a laboratory test recorded in your medical records."]
    if result:
        value = f"{result.get('result_value') or 'not recorded'} {result.get('unit') or ''}".strip()
        ref = result.get("reference_range")
        status = result.get("range_status") or compute_range_status(result.get("result_value"), ref)
        parts.append(f"Your latest recorded value: {value}.")
        if ref:
            parts.append(f"Reference range printed on the report: {ref}.")
            parts.append(f"Compared with the printed numerical range, this value is: {status}.")
        else:
            parts.append("No numerical reference range was printed with this result.")
    parts.append(DISCLAIMER_EN)
    return "\n".join(parts)


def get_lab_explanation(
    db: Session,
    *,
    test_name: str,
    result: Optional[dict],
    language: str = "en",
    owner_user_id: Optional[str] = None,
) -> dict:
    language = "ur" if language == "ur" else "en"
    norm = normalize_test_name(test_name)[:200]
    cached = db.query(LabExplanation).filter(
        LabExplanation.test_name_normalized == norm, LabExplanation.language == language
    ).first()
    if cached:
        return {
            "test_name": test_name,
            "test_name_normalized": norm,
            "language": language,
            "explanation": cached.explanation,
            "source": cached.source,
            "model": cached.model,
            "cached": True,
            "disclaimer": DISCLAIMER_UR if language == "ur" else DISCLAIMER_EN,
            "generated_at": cached.updated_at.isoformat() if cached.updated_at else None,
        }

    deterministic = _deterministic_explanation(test_name, result, language)
    explanation = deterministic
    source = "deterministic"
    model = None
    provider_meta = None

    if ai_providers.ai_available():
        language_name = "Urdu script" if language == "ur" else "English"
        system = (
            "You explain laboratory tests to a patient in plain language. Use ONLY the supplied test name, value, unit "
            "and printed reference range. Describe in 2-4 short sentences what the test generally measures and how to "
            "read the printed range. Never diagnose, never say the patient has a disease, never recommend or change "
            "medicines or doses. Always note that a clinician should interpret abnormal results. "
            f"Reply in {language_name}. Do not add a separate disclaimer (the app appends one)."
        )
        user = f"Test: {test_name}\n" + (
            f"Latest value: {result.get('result_value')} {result.get('unit') or ''}\n"
            f"Printed reference range: {result.get('reference_range') or 'not printed'}\n"
            f"Computed range status from printed range: {result.get('range_status') or 'Unknown'}\n"
            if result else "No result value available.\n"
        )
        ai = ai_providers.generate(
            "fast", system, user, prompt_name="lab_explanation", db=db, user_id=owner_user_id,
        )
        provider_meta = ai.meta()
        if ai.ok and ai.provider != ai_providers.MOCK:
            text = ai.text.strip()
            try:
                from .agents import safety_check_output

                flags = safety_check_output(text)
            except Exception:
                flags = []
            if not any(f in {
                "possible_dosage_advice", "possible_treatment_direction",
                "possible_prescription_or_diagnosis", "possible_diagnosis_claim",
            } for f in flags):
                explanation = text
                source = ai.provider or "ai"
                model = ai.model
        elif ai.ok and ai.provider == ai_providers.MOCK:
            source = "deterministic"
            explanation = deterministic

    row = LabExplanation(
        test_name_normalized=norm, language=language, explanation=explanation,
        source=source, model=model, updated_at=utcnow(),
    )
    db.add(row)
    try:
        db.flush()
        db.commit()
    except Exception:
        db.rollback()
        cached = db.query(LabExplanation).filter(
            LabExplanation.test_name_normalized == norm, LabExplanation.language == language
        ).first()
        if cached:
            explanation = cached.explanation
            source = cached.source
            model = cached.model
    return {
        "test_name": test_name,
        "test_name_normalized": norm,
        "language": language,
        "explanation": explanation,
        "source": source,
        "model": model,
        "cached": False,
        "provider_meta": provider_meta,
        "disclaimer": DISCLAIMER_UR if language == "ur" else DISCLAIMER_EN,
    }
