"use client";

import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardPlus,
  Download,
  FileText,
  Plus,
  ShieldAlert,
  Sparkles,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { apiDelete, apiGet, apiPost, errMsg } from "@/lib/api";
import type { LabReport, Prescription, RecordSummary } from "@/lib/types";
import { CATEGORY_LABELS, RECORD_CATEGORIES, flagTone, fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, Checkbox, ErrorNote, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";

interface RecordDetail extends RecordSummary {
  extracted_text: string | null;
  ocr_meta: { method?: string | null; pages?: number | null; warning?: string | null } | null;
  processing_message: string | null;
  ai_analysis: {
    mode?: string;
    detected_category?: string;
    fields?: Record<string, unknown>;
    warnings?: string[];
    agent_trace?: { agent: string; status: string; mode: string; detail: string }[];
    requires_review?: boolean;
  } | null;
  verified_data: Record<string, unknown> | null;
  record_date_source: string | null;
  prescription: Prescription | null;
  lab_report: LabReport | null;
  family_member?: { id: string; full_name: string; relation: string } | null;
}

interface MedRow {
  medicine_name: string;
  strength: string;
  dose: string;
  frequency: string;
  duration: string;
  route: string;
  special_instructions: string;
  uncertain_fields: string[];
  source_text?: string;
}
interface ResultRow {
  test_name: string;
  result_value: string;
  unit: string;
  reference_range: string;
  abnormal_flag: string;
  uncertain: boolean;
  source_text?: string;
}

const emptyMed = (): MedRow => ({
  medicine_name: "",
  strength: "",
  dose: "",
  frequency: "",
  duration: "",
  route: "",
  special_instructions: "",
  uncertain_fields: [],
});
const emptyResult = (): ResultRow => ({
  test_name: "",
  result_value: "",
  unit: "",
  reference_range: "",
  abnormal_flag: "",
  uncertain: false,
});

const FLAGS = ["", "High", "Low", "Normal", "Abnormal", "Positive", "Negative", "Reactive", "Non-reactive"];

export default function RecordDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params.id;
  const router = useRouter();
  const [rec, setRec] = useState<RecordDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [editMode, setEditMode] = useState(false);
  const [cat, setCat] = useState("other");
  const [title, setTitle] = useState("");
  const [docDate, setDocDate] = useState("");
  const [rx, setRx] = useState({
    doctor_name: "",
    doctor_pmdc: "",
    patient_name: "",
    prescription_date: "",
    notes: "",
    follow_up_date: "",
  });
  const [meds, setMeds] = useState<MedRow[]>([emptyMed()]);
  const [lab, setLab] = useState({ lab_name: "", report_date: "", summary: "" });
  const [results, setResults] = useState<ResultRow[]>([emptyResult()]);
  const [summary, setSummary] = useState("");
  const [confirmChecked, setConfirmChecked] = useState(false);
  const [saving, setSaving] = useState(false);
  const [showText, setShowText] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const prefill = useCallback((r: RecordDetail) => {
    setCat(r.category);
    setTitle(r.title);
    setDocDate(r.document_date || "");
    setConfirmChecked(false);
    const fields = (r.ai_analysis?.fields || {}) as Record<string, unknown>;
    const aiMeds = (fields.medicines as Record<string, unknown>[] | undefined) || [];
    const aiResults = (fields.results as Record<string, unknown>[] | undefined) || [];

    if (r.prescription) {
      const p = r.prescription;
      setRx({
        doctor_name: p.doctor_name || "",
        doctor_pmdc: p.doctor_pmdc || "",
        patient_name: p.patient_name || "",
        prescription_date: p.prescription_date || "",
        notes: p.notes || "",
        follow_up_date: p.follow_up_date || "",
      });
      setMeds(
        p.items.map((i) => ({
          medicine_name: i.medicine_name || "",
          strength: i.strength || "",
          dose: i.dose || "",
          frequency: i.frequency || "",
          duration: i.duration || "",
          route: i.route || "",
          special_instructions: i.special_instructions || "",
          uncertain_fields: i.uncertain_fields || [],
        }))
      );
    } else if (aiMeds.length > 0) {
      setRx({
        doctor_name: String(fields.doctor_name || ""),
        doctor_pmdc: String(fields.doctor_pmdc || ""),
        patient_name: String(fields.patient_name || ""),
        prescription_date: String(fields.prescription_date || ""),
        notes: String(fields.notes || ""),
        follow_up_date: String(fields.follow_up_date || ""),
      });
      setMeds(
        aiMeds.map((m) => ({
          medicine_name: String(m.medicine_name || ""),
          strength: String(m.strength || ""),
          dose: String(m.dose || ""),
          frequency: String(m.frequency || ""),
          duration: String(m.duration || ""),
          route: String(m.route || ""),
          special_instructions: String(m.special_instructions || ""),
          uncertain_fields: Array.isArray(m.uncertain_fields) ? (m.uncertain_fields as string[]) : [],
          source_text: m.source_text ? String(m.source_text) : undefined,
        }))
      );
    } else {
      setMeds([emptyMed()]);
    }

    if (r.lab_report) {
      const l = r.lab_report;
      setLab({ lab_name: l.lab_name || "", report_date: l.report_date || "", summary: l.summary || "" });
      setResults(
        l.results.map((x) => ({
          test_name: x.test_name || "",
          result_value: x.result_value || "",
          unit: x.unit || "",
          reference_range: x.reference_range || "",
          abnormal_flag: x.abnormal_flag || "",
          uncertain: !!x.uncertain,
          source_text: x.source_text || undefined,
        }))
      );
    } else if (aiResults.length > 0) {
      setLab({
        lab_name: String(fields.lab_name || ""),
        report_date: String(fields.report_date || ""),
        summary: String(fields.summary || ""),
      });
      setResults(
        aiResults.map((x) => ({
          test_name: String(x.test_name || ""),
          result_value: x.result_value != null ? String(x.result_value) : "",
          unit: String(x.unit || ""),
          reference_range: String(x.reference_range || ""),
          abnormal_flag: String(x.abnormal_flag || ""),
          uncertain: !!x.uncertain,
          source_text: x.source_text ? String(x.source_text) : undefined,
        }))
      );
    } else {
      setLab({
        lab_name: String(fields.lab_name || ""),
        report_date: String(fields.report_date || ""),
        summary: String(fields.summary || ""),
      });
      setResults([emptyResult()]);
    }

    const vd = (r.verified_data || {}) as Record<string, unknown>;
    setSummary(String(vd.summary || fields.summary || ""));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const r = await apiGet<RecordDetail>(`/api/patient/records/${id}`);
      setRec(r);
      prefill(r);
      setEditMode(r.processing_status !== "verified" && r.processing_status !== "manual" && r.processing_status !== "uploaded");
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [id, prefill]);

  useEffect(() => {
    load();
  }, [load]);

  async function verify(e: React.FormEvent) {
    e.preventDefault();
    if (!rec) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      let verified_data: Record<string, unknown> = {};
      if (cat === "prescription") {
        verified_data = {
          doctor_name: rx.doctor_name.trim() || null,
          doctor_pmdc: rx.doctor_pmdc.trim() || null,
          patient_name: rx.patient_name.trim() || null,
          prescription_date: rx.prescription_date || null,
          notes: rx.notes.trim() || null,
          follow_up_date: rx.follow_up_date || null,
          medicines: meds
            .filter((m) => m.medicine_name.trim())
            .map((m) => ({
              medicine_name: m.medicine_name.trim(),
              strength: m.strength.trim() || null,
              dose: m.dose.trim() || null,
              frequency: m.frequency.trim() || null,
              duration: m.duration.trim() || null,
              route: m.route.trim() || null,
              special_instructions: m.special_instructions.trim() || null,
            })),
        };
        if ((verified_data.medicines as unknown[]).length === 0) {
          throw new Error("Add at least one medicine before verifying a prescription.");
        }
      } else if (cat === "lab_report") {
        const cleaned = results
          .filter((r) => r.test_name.trim() || r.result_value.trim())
          .map((r) => ({
            test_name: r.test_name.trim(),
            result_value: r.result_value.trim(),
            unit: r.unit.trim() || null,
            reference_range: r.reference_range.trim() || null,
            abnormal_flag: r.abnormal_flag || null,
          }));
        if (cleaned.length === 0) throw new Error("Add at least one laboratory result before verifying.");
        const missing = cleaned.find((r) => !r.test_name || !r.result_value);
        if (missing) throw new Error(`Result "${missing.test_name || "(no test name)"}" needs both a test name and a value.`);
        verified_data = {
          lab_name: lab.lab_name.trim() || null,
          report_date: lab.report_date || null,
          summary: lab.summary.trim() || null,
          results: cleaned,
        };
      } else {
        if (!summary.trim()) throw new Error("Please review and enter a short summary of this document.");
        verified_data = { summary: summary.trim() };
      }
      await apiPost(`/api/patient/records/${rec.id}/verify`, {
        category: cat,
        title: title.trim() || undefined,
        document_date: docDate || undefined,
        verified_data,
      });
      setNotice(
        cat === "prescription"
          ? "Record verified. You can now confirm the medicine instructions under Prescriptions to create a schedule."
          : cat === "lab_report"
          ? "Record verified. Results are now available under Lab Results and trends."
          : "Record verified and saved to your timeline."
      );
      await load();
    } catch (e2) {
      setError(errMsg(e2));
    } finally {
      setSaving(false);
    }
  }

  async function saveMeta() {
    if (!rec) return;
    setSaving(true);
    setError(null);
    try {
      await apiPost(`/api/patient/records/${rec.id}/verify`, {
        category: cat,
        title: title.trim() || undefined,
        document_date: docDate || undefined,
        verified_data: rec.verified_data || { summary: "" },
      });
      setNotice("Record details updated.");
      await load();
    } catch (e2) {
      setError(errMsg(e2));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!rec) return;
    if (!confirm(`Delete "${rec.title}"? The original file(s) and any patient-verified data linked to this record will be removed.`)) return;
    setDeleting(true);
    setError(null);
    try {
      await apiDelete(`/api/patient/records/${rec.id}`);
      router.push("/patient/records");
    } catch (e) {
      setError(errMsg(e));
      setDeleting(false);
    }
  }

  if (loading) return <Spinner label="Loading record…" />;
  if (!rec) return <ErrorNote message={error || "Record not found"} onRetry={load} />;

  const verified = rec.processing_status === "verified" || rec.processing_status === "manual";
  const isReviewNeeded = rec.requires_review && rec.processing_status !== "uploaded";
  const showEditor = !verified || editMode;
  const mode = rec.ai_analysis?.mode;

  const uncertaintyNote = (fields: string[]) =>
    fields.length > 0 ? (
      <p className="mt-0.5 text-[11px] font-medium text-amber-700">Check: {fields.join(", ")} could not be confirmed from the document.</p>
    ) : null;

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Link href="/patient/records" className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to records
        </Link>
        <div className="flex items-center gap-2">
          {rec.family_member && (
            <Badge tone="violet">
              For {rec.family_member.full_name} ({rec.family_member.relation})
            </Badge>
          )}
          <Badge tone={statusTone(rec.processing_status)}>{rec.status_label || titleCase(rec.processing_status)}</Badge>
        </div>
      </div>

      <PageHeader
        title={rec.title}
        subtitle={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{rec.record_code}</span>
            <span>·</span>
            <span>{CATEGORY_LABELS[rec.category] || rec.category}</span>
            <span>·</span>
            <span>Document date: {fmtDate(rec.document_date)}</span>
            <span>·</span>
            <span>Uploaded {fmtDateTime(rec.uploaded_at)}</span>
            {rec.verified_at && (
              <>
                <span>·</span>
                <span>Verified {fmtDateTime(rec.verified_at)}</span>
              </>
            )}
          </span>
        }
        actions={
          <>
            {verified && !editMode && (
              <Button variant="secondary" onClick={() => setEditMode(true)}>
                Edit details
              </Button>
            )}
            {!verified && (
              <Button
                variant="secondary"
                onClick={() => {
                  if (rec.ai_analysis?.fields) prefill(rec);
                }}
              >
                Reset to extracted values
              </Button>
            )}
            <Button variant="ghost" loading={deleting} onClick={remove} className="text-rose-600 hover:bg-rose-50">
              <Trash2 className="h-4 w-4" /> Delete
            </Button>
          </>
        }
      />

      <ErrorNote message={error} onRetry={load} />
      {notice && (
        <Alert tone="success" className="mb-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4" /> {notice}
            </span>
            {cat === "prescription" && (
              <Link href={`/patient/prescriptions?id=${rec.prescription?.id || ""}`} className="font-semibold underline underline-offset-2">
                Go to prescription &amp; create schedule
              </Link>
            )}
            {cat === "lab_report" && (
              <Link href="/patient/labs" className="font-semibold underline underline-offset-2">
                View lab results &amp; trends
              </Link>
            )}
          </div>
        </Alert>
      )}

      {rec.processing_status === "ocr_unavailable" && (
        <Alert tone="warn" className="mb-4">
          <div className="flex gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <strong>No readable text could be extracted from this file.</strong>{" "}
              {rec.processing_message || rec.ocr_meta?.warning || ""} The original document is still stored securely — enter the
              details below manually to make them searchable and usable.
            </div>
          </div>
        </Alert>
      )}
      {rec.processing_status === "needs_review" && (
        <Alert tone="warn" className="mb-4">
          <div className="flex gap-2">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <div>
              <strong>Awaiting your verification.</strong> The fields below are an extraction{" "}
              {mode === "groq" ? "produced with the optional Groq model" : "produced by deterministic parsers"} — a proposal, not a medical
              fact. Check each value against the original document, correct anything wrong, then confirm.
            </div>
          </div>
        </Alert>
      )}

      <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
        <div className="min-w-0 space-y-5">
          {showEditor && (
            <form onSubmit={verify}>
              <Card
                title={verified ? "Edit record details" : "Review & verify extracted data"}
                subtitle={'Fields marked "check" could not be confidently read from the document.'}
              >
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Category" required>
                    <Select value={cat} onChange={(e) => setCat(e.target.value)}>
                      {RECORD_CATEGORIES.map((c) => (
                        <option key={c} value={c}>
                          {CATEGORY_LABELS[c]}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field label="Title" required>
                    <Input value={title} onChange={(e) => setTitle(e.target.value)} />
                  </Field>
                  <Field label="Document date">
                    <Input type="date" value={docDate} onChange={(e) => setDocDate(e.target.value)} />
                  </Field>
                </div>

                {cat === "prescription" && (
                  <div className="mt-5 space-y-4 border-t border-slate-100 pt-4">
                    <p className="text-sm font-semibold text-navy-900">Prescription details</p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Doctor name">
                        <Input value={rx.doctor_name} onChange={(e) => setRx({ ...rx, doctor_name: e.target.value })} placeholder="e.g. Dr. Ayesha Khan" />
                      </Field>
                      <Field label="Doctor PMDC number">
                        <Input value={rx.doctor_pmdc} onChange={(e) => setRx({ ...rx, doctor_pmdc: e.target.value })} />
                      </Field>
                      <Field label="Patient name on document">
                        <Input value={rx.patient_name} onChange={(e) => setRx({ ...rx, patient_name: e.target.value })} />
                      </Field>
                      <Field label="Prescription date">
                        <Input type="date" value={rx.prescription_date} onChange={(e) => setRx({ ...rx, prescription_date: e.target.value })} />
                      </Field>
                      <Field label="Follow-up date">
                        <Input type="date" value={rx.follow_up_date} onChange={(e) => setRx({ ...rx, follow_up_date: e.target.value })} />
                      </Field>
                      <Field label="Notes / advice" className="sm:col-span-1">
                        <Input value={rx.notes} onChange={(e) => setRx({ ...rx, notes: e.target.value })} placeholder="Advice, tests advised, diet…" />
                      </Field>
                    </div>

                    <div className="space-y-3">
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-semibold text-navy-900">Medicines</p>
                        <Button variant="secondary" size="xs" onClick={() => setMeds((m) => [...m, emptyMed()])}>
                          <Plus className="h-3.5 w-3.5" /> Add medicine
                        </Button>
                      </div>
                      {meds.map((m, i) => (
                        <div key={i} className="rounded-xl border border-slate-200 bg-slate-50/50 p-3">
                          <div className="mb-2 flex items-center justify-between">
                            <p className="text-xs font-semibold text-navy-800">Medicine #{i + 1}</p>
                            {meds.length > 1 && (
                              <button
                                type="button"
                                onClick={() => setMeds((prev) => prev.filter((_, j) => j !== i))}
                                className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                                aria-label="Remove medicine"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                          <div className="grid gap-2.5 sm:grid-cols-3">
                            <Field label="Medicine name" required className="sm:col-span-2">
                              <Input
                                value={m.medicine_name}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, medicine_name: e.target.value } : x)))}
                                className={m.uncertain_fields.includes("medicine_name") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Strength">
                              <Input
                                value={m.strength}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, strength: e.target.value } : x)))}
                                placeholder="500mg"
                                className={m.uncertain_fields.includes("strength") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Dose">
                              <Input
                                value={m.dose}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, dose: e.target.value } : x)))}
                                placeholder="1 tablet"
                                className={m.uncertain_fields.includes("dose") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Frequency">
                              <Input
                                value={m.frequency}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, frequency: e.target.value } : x)))}
                                placeholder="1+0+1"
                                className={m.uncertain_fields.includes("frequency") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Duration">
                              <Input
                                value={m.duration}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, duration: e.target.value } : x)))}
                                placeholder="5 days"
                                className={m.uncertain_fields.includes("duration") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Route">
                              <Input
                                value={m.route}
                                onChange={(e) => setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, route: e.target.value } : x)))}
                                placeholder="oral"
                                className={m.uncertain_fields.includes("route") ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Instructions" className="sm:col-span-2">
                              <Input
                                value={m.special_instructions}
                                onChange={(e) =>
                                  setMeds((prev) => prev.map((x, j) => (j === i ? { ...x, special_instructions: e.target.value } : x)))
                                }
                                placeholder="after meals"
                                className={m.uncertain_fields.includes("special_instructions") ? "border-amber-400" : ""}
                              />
                            </Field>
                          </div>
                          {uncertaintyNote(m.uncertain_fields)}
                          {m.source_text && (
                            <p className="mt-2 rounded bg-white px-2 py-1 text-[11px] text-slate-500">Source text: “{m.source_text}”</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {cat === "lab_report" && (
                  <div className="mt-5 space-y-4 border-t border-slate-100 pt-4">
                    <p className="text-sm font-semibold text-navy-900">Laboratory report details</p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Laboratory / lab name">
                        <Input value={lab.lab_name} onChange={(e) => setLab({ ...lab, lab_name: e.target.value })} placeholder="e.g. City Diagnostics" />
                      </Field>
                      <Field label="Report date">
                        <Input type="date" value={lab.report_date} onChange={(e) => setLab({ ...lab, report_date: e.target.value })} />
                      </Field>
                      <Field label="Summary" className="sm:col-span-2">
                        <Input value={lab.summary} onChange={(e) => setLab({ ...lab, summary: e.target.value })} />
                      </Field>
                    </div>
                    <div className="space-y-3">
                      <div className="flex items-center justify-between">
                        <p className="text-sm font-semibold text-navy-900">Results</p>
                        <Button variant="secondary" size="xs" onClick={() => setResults((r) => [...r, emptyResult()])}>
                          <Plus className="h-3.5 w-3.5" /> Add result
                        </Button>
                      </div>
                      {results.map((r, i) => (
                        <div key={i} className="rounded-xl border border-slate-200 bg-slate-50/50 p-3">
                          <div className="mb-2 flex items-center justify-between">
                            <p className="text-xs font-semibold text-navy-800">
                              Result #{i + 1}
                              {r.uncertain && <span className="ml-2 font-normal text-amber-700">unclear in document</span>}
                            </p>
                            {results.length > 1 && (
                              <button
                                type="button"
                                onClick={() => setResults((prev) => prev.filter((_, j) => j !== i))}
                                className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                                aria-label="Remove result"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                          <div className="grid gap-2.5 sm:grid-cols-3">
                            <Field label="Test name" required>
                              <Input
                                value={r.test_name}
                                onChange={(e) => setResults((prev) => prev.map((x, j) => (j === i ? { ...x, test_name: e.target.value } : x)))}
                                className={r.uncertain ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Result value" required>
                              <Input
                                value={r.result_value}
                                onChange={(e) => setResults((prev) => prev.map((x, j) => (j === i ? { ...x, result_value: e.target.value } : x)))}
                                className={r.uncertain ? "border-amber-400" : ""}
                              />
                            </Field>
                            <Field label="Unit">
                              <Input
                                value={r.unit}
                                onChange={(e) => setResults((prev) => prev.map((x, j) => (j === i ? { ...x, unit: e.target.value } : x)))}
                                placeholder="e.g. g/dL"
                              />
                            </Field>
                            <Field label="Reference range">
                              <Input
                                value={r.reference_range}
                                onChange={(e) => setResults((prev) => prev.map((x, j) => (j === i ? { ...x, reference_range: e.target.value } : x)))}
                              />
                            </Field>
                            <Field label="Flag as printed on report">
                              <Select
                                value={r.abnormal_flag}
                                onChange={(e) => setResults((prev) => prev.map((x, j) => (j === i ? { ...x, abnormal_flag: e.target.value } : x)))}
                              >
                                {FLAGS.map((f) => (
                                  <option key={f} value={f}>
                                    {f || "None / not stated"}
                                  </option>
                                ))}
                              </Select>
                            </Field>
                          </div>
                          {r.source_text && (
                            <p className="mt-2 rounded bg-white px-2 py-1 text-[11px] text-slate-500">Source text: “{r.source_text}”</p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {cat !== "prescription" && cat !== "lab_report" && (
                  <div className="mt-5 border-t border-slate-100 pt-4">
                    <Field label="Summary / key information" required hint="A short factual summary of what this document says.">
                      <Textarea value={summary} onChange={(e) => setSummary(e.target.value)} placeholder="e.g. Discharge summary following tonsillectomy on 12 May 2026; advised soft diet and review in 2 weeks." />
                    </Field>
                  </div>
                )}

                <div className="mt-5 rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
                  <Checkbox
                    checked={confirmChecked}
                    onChange={setConfirmChecked}
                    label={
                      <span className="text-xs leading-relaxed text-slate-700">
                        I have compared the information above with the original document and confirm it is accurate. I understand the
                        original extracted text and the AI proposal are preserved separately for audit.
                      </span>
                    }
                  />
                </div>

                <div className="mt-4 flex flex-wrap justify-end gap-2">
                  {verified && (
                    <Button variant="secondary" onClick={() => { setEditMode(false); prefill(rec); }}>
                      Cancel
                    </Button>
                  )}
                  <Button type="submit" variant="teal" size="md" loading={saving} disabled={!confirmChecked}>
                    <CheckCircle2 className="h-4 w-4" /> {verified ? "Save & re-verify" : "Confirm & verify record"}
                  </Button>
                </div>
              </Card>
            </form>
          )}

          {verified && !editMode && (
            <Card
              title="Verified information"
              subtitle="Saved only after your explicit verification"
              actions={
                rec.record_date_source === "doctor" ? (
                  <Badge tone="teal">Clinician-confirmed</Badge>
                ) : (
                  <Badge tone="green">Patient-verified</Badge>
                )
              }
            >
              {rec.category === "prescription" && rec.prescription ? (
                <div className="space-y-4">
                  <div className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
                    <p><span className="text-slate-500">Doctor:</span> <span className="font-medium">{rec.prescription.doctor_name || "Not recorded"}</span></p>
                    <p><span className="text-slate-500">PMDC:</span> {rec.prescription.doctor_pmdc || "—"}</p>
                    <p><span className="text-slate-500">Prescription date:</span> {fmtDate(rec.prescription.prescription_date)}</p>
                    <p><span className="text-slate-500">Follow-up:</span> {fmtDate(rec.prescription.follow_up_date)}</p>
                    <p><span className="text-slate-500">Status:</span> <Badge tone={statusTone(rec.prescription.status)}>{titleCase(rec.prescription.status)}</Badge></p>
                    <p><span className="text-slate-500">Code:</span> {rec.prescription.prescription_code}</p>
                  </div>
                  {rec.prescription.notes && <p className="text-sm"><span className="text-slate-500">Notes:</span> {rec.prescription.notes}</p>}
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Medicine</th>
                          <th>Strength</th>
                          <th>Dose</th>
                          <th>Frequency</th>
                          <th>Duration</th>
                          <th>Route</th>
                          <th>Instructions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rec.prescription.items.map((it) => (
                          <tr key={it.id}>
                            <td className="font-medium">{it.medicine_name}</td>
                            <td>{it.strength || "—"}</td>
                            <td>{it.dose || "—"}</td>
                            <td>{it.frequency || "—"}</td>
                            <td>{it.duration || "—"}</td>
                            <td>{it.route || "—"}</td>
                            <td>{it.special_instructions || "—"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap gap-2">
                      <Link href={`/patient/prescriptions?id=${rec.prescription.id}`} className="btn-base bg-teal-600 px-3 py-1.5 text-xs text-white hover:bg-teal-700">
                        <ClipboardPlus className="h-3.5 w-3.5" /> Confirm instructions &amp; create schedule
                      </Link>
                      <a
                        href={`/api/prescriptions/${rec.prescription.id}/pdf`}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-base border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900 hover:bg-slate-50"
                      >
                        <Download className="h-3.5 w-3.5" /> Prescription PDF
                      </a>
                    </div>
                    {rec.prescription.created_by_role === "doctor" && rec.record_date_source === "doctor" && (
                      <p className="text-[11px] text-slate-500">Signed by {rec.prescription.signature_name} on {fmtDateTime(rec.prescription.signed_at)}</p>
                    )}
                  </div>
                </div>
              ) : rec.category === "lab_report" && rec.lab_report ? (
                <div className="space-y-3">
                  <div className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
                    <p><span className="text-slate-500">Laboratory:</span> <span className="font-medium">{rec.lab_report.lab_name || "Not recorded"}</span></p>
                    <p><span className="text-slate-500">Report date:</span> {fmtDate(rec.lab_report.report_date)}</p>
                  </div>
                  {rec.lab_report.summary && <p className="text-sm text-slate-600">{rec.lab_report.summary}</p>}
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Test</th>
                          <th>Result</th>
                          <th>Unit</th>
                          <th>Reference range</th>
                          <th>Flag</th>
                        </tr>
                      </thead>
                      <tbody>
                        {rec.lab_report.results.map((r) => (
                          <tr key={r.id}>
                            <td className="font-medium">{r.test_name}</td>
                            <td>{r.result_value || "—"}</td>
                            <td>{r.unit || "—"}</td>
                            <td>{r.reference_range || "—"}</td>
                            <td>{r.abnormal_flag ? <Badge tone={flagTone(r.abnormal_flag)}>{r.abnormal_flag}</Badge> : <span className="text-slate-400">—</span>}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Link href="/patient/labs" className="text-xs font-medium text-teal-700 hover:underline">
                    View lab results &amp; trends →
                  </Link>
                </div>
              ) : (
                <div className="space-y-2 text-sm">
                  <p className="whitespace-pre-wrap leading-relaxed text-navy-900">
                    {String((rec.verified_data || {}).summary || rec.processing_message || "No summary recorded.")}
                  </p>
                  {rec.processing_status === "manual" && (
                    <p className="text-xs text-slate-500">Manually entered by you — patient-reported, not clinically verified.</p>
                  )}
                </div>
              )}
              {rec.processing_message && (
                <p className="mt-4 border-t border-slate-100 pt-3 text-xs text-slate-500">{rec.processing_message}</p>
              )}
            </Card>
          )}

          {rec.extracted_text && (
            <Card
              title="Original extracted text"
              subtitle="Preserved separately from verified data for audit and comparison"
              actions={
                <button
                  onClick={() => setShowText((s) => !s)}
                  className="inline-flex items-center gap-1 text-xs font-medium text-teal-700 hover:underline"
                >
                  {showText ? "Hide" : "Show"} {showText ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                </button>
              }
              padded={showText}
            >
              {showText && (
                <pre className="max-h-80 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 font-mono text-[11px] leading-relaxed text-slate-700 scrollbar-thin">
                  {rec.extracted_text}
                </pre>
              )}
            </Card>
          )}
        </div>

        <aside className="space-y-5">
          <Card title="Original files" subtitle={`${rec.documents.length} file(s) stored privately`}>
            {rec.documents.length === 0 ? (
              <p className="text-xs text-slate-500">No uploaded file is attached (manual entry).</p>
            ) : (
              <ul className="space-y-2">
                {rec.documents.map((d) => (
                  <li key={d.id} className="rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex items-start gap-2">
                      <FileText className="mt-0.5 h-4 w-4 shrink-0 text-teal-600" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-medium text-navy-900">{d.filename_original}</p>
                        <p className="text-[11px] text-slate-500">
                          {(d.size_bytes / 1024).toFixed(0)} KB
                          {d.page_count ? ` · ${d.page_count} page(s)` : ""} · {fmtDateTime(d.created_at)}
                        </p>
                        <a
                          href={`/api/patient/records/${rec.id}/documents/${d.id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-teal-700 hover:underline"
                        >
                          <Download className="h-3 w-3" /> Open original
                        </a>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
            {rec.ocr_meta?.method && (
              <p className="mt-3 text-[11px] text-slate-500">Extraction method: {rec.ocr_meta.method}</p>
            )}
          </Card>

          {rec.ai_analysis && (
            <Card
              title={
                <span className="flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5 text-teal-600" /> Analysis proposal
                </span>
              }
            >
              <div className="space-y-2 text-xs">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone={rec.ai_analysis.mode === "groq" ? "violet" : "teal"}>
                    {rec.ai_analysis.mode === "groq" ? "Groq model" : "Deterministic parser"}
                  </Badge>
                  {rec.ai_analysis.detected_category && (
                    <Badge tone="navy">Detected: {CATEGORY_LABELS[rec.ai_analysis.detected_category] || rec.ai_analysis.detected_category}</Badge>
                  )}
                </div>
                {rec.ai_analysis.mode !== "groq" && (
                  <p className="leading-relaxed text-slate-500">
                    No AI key configured — fields were extracted with deterministic rules. This is not an LLM-generated result.
                  </p>
                )}
                {rec.ai_analysis.warnings && rec.ai_analysis.warnings.length > 0 && (
                  <div>
                    <p className="mb-1 font-semibold text-amber-800">Review flags</p>
                    <ul className="list-disc space-y-0.5 pl-4 text-amber-800">
                      {rec.ai_analysis.warnings.map((w, i) => (
                        <li key={i}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {rec.ai_analysis.agent_trace && rec.ai_analysis.agent_trace.length > 0 && (
                  <div className="border-t border-slate-100 pt-2">
                    <p className="mb-1 font-semibold text-slate-600">Agent trace</p>
                    <ul className="space-y-1 text-slate-500">
                      {rec.ai_analysis.agent_trace.map((t, i) => (
                        <li key={i}>
                          <span className="font-medium text-navy-800">{t.agent}</span> ({t.mode}): {t.detail}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            </Card>
          )}

          <Card title="What verification means">
            <ul className="space-y-2 text-xs leading-relaxed text-slate-600">
              <li><strong className="text-navy-900">Before verification:</strong> extracted values are a proposal. They are not shown as verified facts, cannot create medication schedules, and are not used as confirmed data by the assistant.</li>
              <li><strong className="text-navy-900">After verification:</strong> the record becomes part of your timeline and is labelled patient-verified (or clinician-confirmed for doctor-signed documents).</li>
              <li><strong className="text-navy-900">Always:</strong> the original file and raw extracted text remain stored separately so you can compare.</li>
            </ul>
          </Card>
        </aside>
      </div>
    </div>
  );
}
