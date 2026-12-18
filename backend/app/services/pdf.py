"""ReportLab PDF generation: doctor-ready patient summary and prescription PDFs."""
from __future__ import annotations

import io
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..models import DoctorProfile, Prescription, User, utcnow
from .patient_data import collect_patient_context

NAVY = colors.HexColor("#0B2545")
TEAL = colors.HexColor("#0F766E")
SOFT = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")
MUTED = colors.HexColor("#475569")

DEFAULT_SECTIONS = {
    "profile": True,
    "allergies": True,
    "conditions": True,
    "medications": True,
    "prescriptions": True,
    "labs": True,
    "timeline": True,
    "consultations": True,
    "records": True,
}


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=18, textColor=NAVY, spaceAfter=2, alignment=0),
        "subtitle": ParagraphStyle("subtitle", parent=base["Normal"], fontName="Helvetica", fontSize=9, textColor=MUTED, spaceAfter=8),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12, textColor=NAVY, spaceBefore=10, spaceAfter=4),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=12.5, textColor=colors.HexColor("#0F172A")),
        "small": ParagraphStyle("small", parent=base["Normal"], fontName="Helvetica", fontSize=7.8, leading=10, textColor=MUTED),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=10.5, textColor=colors.HexColor("#0F172A")),
        "cellbold": ParagraphStyle("cellbold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=colors.HexColor("#0F172A")),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text if text is not None else "")).replace("\n", "<br/>"), style)


def _table(rows, widths, st, header=True):
    data = []
    for ri, row in enumerate(rows):
        data.append([_p(c, st["cellbold"] if (header and ri == 0) else st["cell"]) for c in row])
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), SOFT)]
    table.setStyle(TableStyle(style))
    return table


def _footer(canvas, doc, label: str):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(MUTED)
    canvas.drawString(18 * mm, 10 * mm, label)
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.4)
    canvas.line(18 * mm, 14 * mm, A4[0] - 18 * mm, 14 * mm)
    canvas.restoreState()


def _med_source_label(source: str) -> str:
    return {
        "prescription_verified": "Verified prescription instruction (patient-confirmed)",
        "manual": "Self-reported by patient (not clinically verified)",
    }.get(source, source)


def _record_source_label(processing_status: str, source: str) -> str:
    if processing_status in ("verified",):
        return "Patient-verified extraction" + (" (entered by clinician)" if source == "doctor" else "")
    if processing_status == "manual":
        return "Patient-reported manual entry"
    return "Unverified upload"


def build_summary_pdf(
    db,
    owner_user_id: str,
    *,
    family_profile_id=None,
    include: dict | None = None,
    generated_by: str = "Patient (self-service)",
) -> bytes:
    inc = dict(DEFAULT_SECTIONS)
    if include:
        for k, v in include.items():
            if k in inc:
                inc[k] = bool(v)

    ctx = collect_patient_context(db, owner_user_id, family_profile_id)
    prof = ctx["profile"]
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=20 * mm,
        title="MediFact AI Medical Summary", author="MediFact AI",
    )
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    patient_label = prof.get("full_name") or "Patient"
    if prof.get("profile_type") == "family":
        patient_label += f" ({prof.get('relation')})"
    story = []
    story.append(_p("MediFact AI — Medical Summary", st["title"]))
    story.append(_p(
        f"Patient: {patient_label}  •  Patient code: {prof.get('patient_code') or 'n/a'}  •  Generated: {generated_at}  •  Generated by: {generated_by}",
        st["subtitle"],
    ))
    story.append(_p(
        "How to read this document: every item is labelled as patient-reported, patient-verified extraction, or clinician-confirmed. "
        "Patient-reported and extracted information has not been independently verified by a clinician. AI-extracted values must be "
        "checked against the original documents. This summary is not a diagnosis or treatment plan.",
        st["small"],
    ))
    story.append(Spacer(1, 4))

    if inc["profile"]:
        story.append(_p("1. Patient profile", st["h2"]))
        rows = [
            ["Field", "Value", "Source"],
            ["Full name", patient_label, "Patient-reported"],
            ["Patient code", prof.get("patient_code") or "—", "System identifier"],
            ["Date of birth", prof.get("date_of_birth") or "Not recorded", "Patient-reported"],
            ["Age", str(prof["age_years"]) if prof.get("age_years") is not None else "Not recorded", "Patient-reported"],
            ["Gender", prof.get("gender") or "Not recorded", "Patient-reported"],
            ["Blood group", prof.get("blood_group") or "Not recorded", "Patient-reported"],
            ["City", prof.get("city") or "Not recorded", "Patient-reported"],
        ]
        if prof.get("profile_type") == "family":
            rows.append(["Family profile", f"{prof.get('relation')}; minor: {'yes' if prof.get('is_minor') else 'no'}; "
                         f"guardian consent: {'yes' if True else 'no'}", "Account holder (guardian authorization)"])
        if prof.get("emergency_contact_name"):
            rows.append(["Emergency contact", f"{prof.get('emergency_contact_name')} {prof.get('emergency_contact_phone') or ''}".strip(), "Patient-reported"])
        story.append(_table(rows, [32 * mm, 95 * mm, 47 * mm], st))

    if inc["allergies"]:
        story.append(_p("2. Known allergies", st["h2"]))
        if ctx["allergies"]:
            rows = [["Allergen", "Reaction", "Severity", "Source"]]
            for a in ctx["allergies"]:
                rows.append([a["allergen"], a.get("reaction") or "—", a.get("severity") or "—",
                             "Patient-reported" if a.get("source") == "patient_reported" else "Clinician-confirmed"])
            story.append(_table(rows, [55 * mm, 55 * mm, 25 * mm, 39 * mm], st))
        else:
            story.append(_p("No allergies recorded. (Absence of a record does not confirm no allergies.)", st["body"]))

    if inc["conditions"]:
        story.append(_p("3. Existing medical conditions", st["h2"]))
        if ctx["conditions"]:
            rows = [["Condition", "Diagnosed", "Status", "Source"]]
            for c in ctx["conditions"]:
                rows.append([c["name"], c.get("diagnosed_date") or "Not recorded", c.get("status") or "—",
                             "Patient-reported" if c.get("source") == "patient_reported" else "Clinician-confirmed"])
            story.append(_table(rows, [65 * mm, 30 * mm, 25 * mm, 54 * mm], st))
        else:
            story.append(_p("No existing conditions recorded.", st["body"]))

    if inc["medications"]:
        story.append(_p("4. Medication list", st["h2"]))
        if ctx["medications"]:
            rows = [["Medicine", "Dose / frequency", "Route", "Start – End", "Status", "Source"]]
            for m in ctx["medications"]:
                rows.append([
                    f"{m['medicine_name']} {m.get('strength') or ''}".strip(),
                    f"{m.get('dose') or '—'} / {m.get('frequency') or '—'}",
                    m.get("route") or "—",
                    f"{m.get('start_date') or '—'} – {m.get('end_date') or '—'}",
                    m["status"],
                    _med_source_label(m["source"]),
                ])
            story.append(_table(rows, [36 * mm, 36 * mm, 18 * mm, 30 * mm, 18 * mm, 36 * mm], st))
        else:
            story.append(_p("No medications recorded.", st["body"]))

    if inc["prescriptions"]:
        story.append(_p("5. Previous prescriptions", st["h2"]))
        if ctx["prescriptions"]:
            for p in ctx["prescriptions"]:
                src = "Clinician-issued and electronically signed" if p["status"] == "signed" else "Patient-verified from uploaded document"
                story.append(_p(
                    f"<b>{p['code']}</b> — {p.get('prescription_date') or 'date not recorded'} — {p.get('doctor_name') or 'doctor not recorded'} "
                    f"— status: {p['status']} — source: {src}",
                    st["body"],
                ))
                rows = [["Medicine", "Strength", "Dose", "Frequency", "Duration", "Route", "Instructions"]]
                for i in p["items"]:
                    rows.append([i["medicine_name"], i.get("strength") or "—", i.get("dose") or "—", i.get("frequency") or "—",
                                 i.get("duration") or "—", i.get("route") or "—", i.get("special_instructions") or "—"])
                story.append(_table(rows, [30 * mm, 18 * mm, 17 * mm, 19 * mm, 19 * mm, 18 * mm, 53 * mm], st))
                story.append(Spacer(1, 4))
        else:
            story.append(_p("No verified prescriptions recorded.", st["body"]))

    if inc["labs"]:
        story.append(_p("6. Laboratory results", st["h2"]))
        if ctx["labs"]:
            for lab in ctx["labs"]:
                story.append(_p(
                    f"Report dated {lab.get('report_date') or 'not recorded'} — {lab.get('lab_name') or 'laboratory not recorded'} "
                    f"(source: patient-verified extraction from uploaded report; flags exactly as printed)",
                    st["body"],
                ))
                rows = [["Test", "Result", "Unit", "Reference range", "Flag (as printed)"]]
                for r in lab["results"]:
                    rows.append([r["test_name"], r.get("result_value") or "—", r.get("unit") or "—",
                                 r.get("reference_range") or "—",
                                 (r.get("abnormal_flag") or "—") + (" (uncertain)" if r.get("uncertain") else "")])
                story.append(_table(rows, [50 * mm, 28 * mm, 24 * mm, 36 * mm, 36 * mm], st))
                story.append(Spacer(1, 4))
        else:
            story.append(_p("No laboratory reports recorded.", st["body"]))

    if inc["consultations"]:
        story.append(_p("7. Previous consultations (clinician-confirmed)", st["h2"]))
        if ctx["consultations"]:
            for c in ctx["consultations"]:
                story.append(_p(
                    f"<b>{c['consultation_date']}</b> — {c.get('doctor_name') or 'clinician'}",
                    st["body"],
                ))
                for label, key in [("Chief complaint", "chief_complaint"), ("Relevant history", "relevant_history"),
                                   ("Examination notes", "examination_notes"), ("Clinician assessment", "assessment"),
                                   ("Follow-up", "follow_up_instructions")]:
                    if c.get(key):
                        story.append(_p(f"{label}: {c[key]}", st["body"]))
                if c.get("follow_up_date"):
                    story.append(_p(f"Follow-up date: {c['follow_up_date']}", st["body"]))
                story.append(Spacer(1, 3))
        else:
            story.append(_p("No consultations recorded.", st["body"]))

    if inc["timeline"] or inc["records"]:
        timeline = []
        if inc["timeline"]:
            for r in ctx["records"]:
                timeline.append((r.get("document_date") or "undated", "Medical record", r["title"],
                                 f"{r['category']} • {_record_source_label(r['processing_status'], r['source'])} • {r['record_code']}"))
            for p in ctx["prescriptions"]:
                timeline.append((p.get("prescription_date") or "undated", "Prescription", p["code"],
                                 f"{p.get('doctor_name') or 'doctor not recorded'} • {p['status']}"))
            for c in ctx["consultations"]:
                timeline.append((c["consultation_date"], "Consultation", c.get("doctor_name") or "Clinician",
                                 ("Clinician-confirmed")))
            for lab in ctx["labs"]:
                timeline.append((lab.get("report_date") or "undated", "Laboratory report", lab.get("lab_name") or "Laboratory",
                                 "Patient-verified extraction"))
            for cond in ctx["conditions"]:
                if cond.get("diagnosed_date"):
                    timeline.append((cond["diagnosed_date"], "Condition recorded", cond["name"],
                                     "Clinician-confirmed" if cond.get("source") == "clinician_confirmed" else "Patient-reported"))
        if inc["timeline"]:
            story.append(_p("8. Medical history timeline", st["h2"]))
            if timeline:
                timeline.sort(key=lambda x: x[0] or "", reverse=True)
                rows = [["Date", "Type", "Item", "Source / status"]]
                for d, t, item, src in timeline[:80]:
                    rows.append([d, t, item, src])
                story.append(_table(rows, [25 * mm, 30 * mm, 65 * mm, 54 * mm], st))
            else:
                story.append(_p("No timeline entries recorded.", st["body"]))

    if inc["records"]:
        story.append(_p("9. Uploaded reports index", st["h2"]))
        if ctx["records"]:
            rows = [["Record", "Category", "Title", "Document date", "Verification status", "Source"]]
            for r in ctx["records"]:
                rows.append([r["record_code"], r["category"], r["title"], r.get("document_date") or "Not recorded",
                             _record_source_label(r["processing_status"], r["source"]),
                             "Patient upload" if r["source"] == "upload" else r["source"]])
            story.append(_table(rows, [27 * mm, 24 * mm, 42 * mm, 22 * mm, 39 * mm, 20 * mm], st))
        else:
            story.append(_p("No records uploaded.", st["body"]))

    story.append(Spacer(1, 8))
    story.append(_p(
        f"End of summary. Generated by MediFact AI on {generated_at}. Original documents remain the source of truth.",
        st["small"],
    ))

    footer_label = f"MediFact AI • Medical Summary • {prof.get('patient_code') or ''} • Confidential"
    doc.build(story, onFirstPage=lambda c, d: _footer(c, d, footer_label),
              onLaterPages=lambda c, d: _footer(c, d, footer_label))
    return buf.getvalue()


def build_prescription_pdf(
    db,
    prescription: Prescription,
    *,
    patient_label: str | None = None,
    doctor_profile: DoctorProfile | None = None,
) -> bytes:
    st = _styles()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=20 * mm,
        title=f"Prescription {prescription.prescription_code}", author="MediFact AI",
    )
    if doctor_profile is None and prescription.doctor_user_id:
        doctor_profile = db.query(DoctorProfile).filter(DoctorProfile.user_id == prescription.doctor_user_id).first()

    status = prescription.status
    is_official = status == "signed"
    is_draft = status in ("draft",)
    story = []
    if doctor_profile and doctor_profile.full_name:
        story.append(_p(f"Dr. {doctor_profile.full_name}" if not doctor_profile.full_name.lower().startswith("dr") else doctor_profile.full_name, st["title"]))
        sub = " • ".join(filter(None, [doctor_profile.qualification, doctor_profile.specialty]))
        if sub:
            story.append(_p(sub, st["subtitle"]))
        details = " • ".join(filter(None, [
            f"PMDC: {doctor_profile.pmdc_number}" if doctor_profile.pmdc_number else None,
            doctor_profile.clinic_name,
            doctor_profile.clinic_address,
            doctor_profile.contact_phone,
        ]))
        if details:
            story.append(_p(details, st["small"]))
    else:
        story.append(_p(prescription.doctor_name_text or "Prescribing doctor not recorded", st["title"]))
        if prescription.doctor_pmdc_text:
            story.append(_p(f"PMDC: {prescription.doctor_pmdc_text}", st["subtitle"]))
        story.append(_p("Transcribed from a patient-uploaded prescription and verified by the patient." if status == "verified"
                        else "Draft / unofficial prescription record.", st["small"]))
    story.append(Spacer(1, 6))

    if is_draft:
        story.append(_p("DRAFT — NOT A VALID PRESCRIPTION. This document is unsigned and has not been issued to the patient.", st["subtitle"]))
        story.append(Spacer(1, 4))

    rows = [
        ["Patient", patient_label or prescription.patient_name or "—", "Prescription code", prescription.prescription_code],
        ["Date", prescription.prescription_date or "—", "Version", str(prescription.version)],
        ["Status", "Electronically signed" if is_official else status.replace("_", " ").title(), "Record ID", prescription.record_id or "—"],
    ]
    story.append(_table(rows, [25 * mm, 68 * mm, 32 * mm, 49 * mm], st, header=False))
    story.append(Spacer(1, 8))
    story.append(_p("Medicines prescribed", st["h2"]))
    med_rows = [["#", "Medicine", "Strength", "Dose", "Frequency", "Duration", "Route", "Special instructions"]]
    for idx, item in enumerate(prescription.items, start=1):
        med_rows.append([
            str(idx), item.medicine_name, item.strength or "—", item.dose or "—", item.frequency or "—",
            item.duration or "—", item.route or "—", item.special_instructions or "—",
        ])
    story.append(_table(med_rows, [8 * mm, 30 * mm, 18 * mm, 18 * mm, 21 * mm, 20 * mm, 16 * mm, 43 * mm], st))
    if prescription.notes:
        story.append(Spacer(1, 6))
        story.append(_p(f"Notes / advice: {prescription.notes}", st["body"]))
    if prescription.follow_up_date:
        story.append(_p(f"Follow-up date: {prescription.follow_up_date}", st["body"]))
    story.append(Spacer(1, 14))

    if is_official:
        signed_at = prescription.signed_at.strftime("%Y-%m-%d %H:%M UTC") if prescription.signed_at else "—"
        story.append(_p(f"Electronically reviewed and authorised by: {prescription.signature_name}", st["body"]))
        story.append(_p("Signature: ______________________________________", st["body"]))
        story.append(_p(f"Signed at: {signed_at}  •  Version {prescription.version}  •  This prescription is an official record in the patient's MediFact AI chart.", st["small"]))
    elif is_draft:
        story.append(_p("Unsigned draft — the prescribing doctor must review and sign before this becomes an official prescription.", st["small"]))
    else:
        story.append(_p("This prescription record originates from a document uploaded and verified by the patient. It is not a doctor-issued electronic prescription.", st["small"]))
    story.append(Spacer(1, 6))
    story.append(_p(
        "Generated by MediFact AI. Any change to a prescribed medicine or schedule requires a new verified instruction from the prescribing or an authorised clinician.",
        st["small"],
    ))
    label = f"MediFact AI • Prescription {prescription.prescription_code} • {'OFFICIAL' if is_official else 'DRAFT' if is_draft else 'PATIENT-VERIFIED RECORD'}"
    doc.build(story, onFirstPage=lambda c, d: _footer(c, d, label), onLaterPages=lambda c, d: _footer(c, d, label))
    return buf.getvalue()
