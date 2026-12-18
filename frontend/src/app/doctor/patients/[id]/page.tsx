"use client";

import {
  ArrowLeft,
  CalendarClock,
  ClipboardList,
  Download,
  ExternalLink,
  FileText,
  FlaskConical,
  Pill,
  Plus,
  Save,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Trash2,
  Upload,
} from "lucide-react";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { api, apiGet, apiPost, errMsg, qs } from "@/lib/api";
import type { LabReport, Prescription } from "@/lib/types";
import type {
  Consult,
  DoctorBrief,
  DoctorPatientOverview,
  PatientMedication,
  PatientPrescriptionSummary,
} from "@/lib/doctorTypes";
import {
  CATEGORY_LABELS,
  RECORD_CATEGORIES,
  flagTone,
  fmtDate,
  fmtDateTime,
  statusTone,
  titleCase,
  todayISO,
} from "@/lib/format";
import { usePortal } from "@/components/Portal";
import ConsultationCard from "@/components/ConsultationCard";
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";

interface RecordDetail {
  id: string;
  record_code: string;
  category: string;
  category_label: string;
  title: string;
  document_date: string | null;
  uploaded_at: string | null;
  processing_status: string;
  status_label: string;
  source: string;
  family_profile_id: string | null;
  verified_at: string | null;
  requires_review: boolean;
  processing_message: string | null;
  documents: {
    id: string;
    filename_original: string;
    mime_type: string;
    size_bytes: number;
    page_count: number | null;
    created_at: string | null;
  }[];
  extracted_text: string | null;
  verified_data: Record<string, unknown> | null;
  prescription: Prescription | null;
  lab_report: LabReport | null;
  family_member?: { id: string; full_name: string; relation: string } | null;
  scope?: string;
}

type Tab = "overview" | "records" | "consultations" | "prescriptions" | "brief";

const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "records", label: "Records & documents" },
  { id: "consultations", label: "Consultations" },
  { id: "prescriptions", label: "Prescriptions & drafting" },
  { id: "brief", label: "AI brief & summary" },
];

function txt(v: unknown): string {
  if (v === null || v === undefined || v === "") return "—";
  return String(v);
}

function fmtBytes(n: number): string {
  if (!n) return "0 B";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function Info({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">{value || "—"}</dd>
    </div>
  );
}

function LabResultsTable({ results }: { results: LabReport["results"] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[520px] text-left text-xs">
        <thead>
          <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
            <th className="py-1.5 pr-2 font-medium">Test</th>
            <th className="py-1.5 pr-2 font-medium">Result</th>
            <th className="py-1.5 pr-2 font-medium">Reference</th>
            <th className="py-1.5 font-medium">Flag</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {results.map((r) => (
            <tr key={r.id}>
              <td className="py-1.5 pr-2 font-medium text-navy-900">
                {r.test_name}
                {r.uncertain && <span className="ml-1 text-[10px] font-normal text-amber-700">(uncertain)</span>}
              </td>
              <td className="py-1.5 pr-2 text-slate-800">
                {r.result_value || "—"} {r.unit || ""}
              </td>
              <td className="py-1.5 pr-2 text-slate-500">{r.reference_range || "—"}</td>
              <td className="py-1.5">
                {r.abnormal_flag ? <Badge tone={flagTone(r.abnormal_flag)}>{titleCase(r.abnormal_flag)}</Badge> : <span className="text-slate-400">—</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function VerifiedDataBlock({ data }: { data: Record<string, unknown> | null | undefined }) {
  if (!data || Object.keys(data).length === 0) {
    return <p className="text-sm text-slate-500">No verified structured data is stored on this record.</p>;
  }
  const meds = data.medicines;
  const results = data.results;
  return (
    <div className="space-y-3">
      {Array.isArray(meds) && meds.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[560px] text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                <th className="py-1.5 pr-2 font-medium">Medicine</th>
                <th className="py-1.5 pr-2 font-medium">Strength</th>
                <th className="py-1.5 pr-2 font-medium">Dose</th>
                <th className="py-1.5 pr-2 font-medium">Frequency</th>
                <th className="py-1.5 pr-2 font-medium">Duration</th>
                <th className="py-1.5 font-medium">Instructions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(meds as Record<string, unknown>[]).map((m, i) => (
                <tr key={i}>
                  <td className="py-1.5 pr-2 font-medium text-navy-900">{txt(m.medicine_name)}</td>
                  <td className="py-1.5 pr-2">{txt(m.strength)}</td>
                  <td className="py-1.5 pr-2">{txt(m.dose)}</td>
                  <td className="py-1.5 pr-2">{txt(m.frequency)}</td>
                  <td className="py-1.5 pr-2">{txt(m.duration)}</td>
                  <td className="py-1.5">{txt(m.special_instructions)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {Array.isArray(results) && results.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[480px] text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                <th className="py-1.5 pr-2 font-medium">Test</th>
                <th className="py-1.5 pr-2 font-medium">Result</th>
                <th className="py-1.5 pr-2 font-medium">Reference</th>
                <th className="py-1.5 font-medium">Flag</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(results as Record<string, unknown>[]).map((r, i) => (
                <tr key={i}>
                  <td className="py-1.5 pr-2 font-medium text-navy-900">{txt(r.test_name)}</td>
                  <td className="py-1.5 pr-2">
                    {txt(r.result_value)} {txt(r.unit) === "—" ? "" : txt(r.unit)}
                  </td>
                  <td className="py-1.5 pr-2">{txt(r.reference_range)}</td>
                  <td className="py-1.5">{r.abnormal_flag ? <Badge tone={flagTone(String(r.abnormal_flag))}>{titleCase(String(r.abnormal_flag))}</Badge> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <dl className="grid gap-2 sm:grid-cols-2">
        {Object.entries(data)
          .filter(([k]) => k !== "medicines" && k !== "results")
          .filter(([, v]) => v !== null && v !== undefined && v !== "")
          .map(([k, v]) => (
            <div key={k}>
              <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{titleCase(k)}</dt>
              <dd className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">
                {typeof v === "object" ? JSON.stringify(v, null, 2) : String(v)}
              </dd>
            </div>
          ))}
      </dl>
    </div>
  );
}

function RecordDetailModal({
  open,
  onClose,
  loading,
  error,
  detail,
  patientId,
}: {
  open: boolean;
  onClose: () => void;
  loading: boolean;
  error: string | null;
  detail: RecordDetail | null;
  patientId: string;
}) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      wide
      title={detail ? detail.title : "Record details"}
      footer={
        <Button variant="secondary" onClick={onClose}>
          Close
        </Button>
      }
    >
      {loading ? (
        <Spinner label="Loading record…" />
      ) : error ? (
        <Alert tone="error">{error}</Alert>
      ) : detail ? (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="navy">{detail.record_code}</Badge>
            <Badge tone="slate">{CATEGORY_LABELS[detail.category] || detail.category}</Badge>
            <Badge tone={statusTone(detail.processing_status)}>{detail.status_label}</Badge>
            <Badge tone={detail.source === "doctor" ? "teal" : "slate"}>{titleCase(detail.source)} source</Badge>
            {detail.family_member && <Badge tone="violet">{detail.family_member.full_name} ({detail.family_member.relation})</Badge>}
          </div>
          <dl className="grid gap-2 sm:grid-cols-3">
            <Info label="Document date" value={fmtDate(detail.document_date)} />
            <Info label="Uploaded" value={fmtDateTime(detail.uploaded_at)} />
            <Info label="Verified at" value={detail.verified_at ? fmtDateTime(detail.verified_at) : "Not yet verified"} />
          </dl>
          {detail.processing_message && <Alert tone={detail.processing_status === "verified" || detail.processing_status === "manual" ? "success" : "warn"}>{detail.processing_message}</Alert>}
          {detail.family_member && detail.scope === "specific_records" && (
            <Alert tone="info">This record was included in the specific records the patient shared with you.</Alert>
          )}

          {detail.documents.length > 0 && (
            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Original documents</h4>
              <ul className="space-y-1.5">
                {detail.documents.map((doc) => (
                  <li key={doc.id}>
                    <a
                      href={`/api/doctor/patients/${patientId}/records/${detail.id}/documents/${doc.id}`}
                      target="_blank"
                      rel="noreferrer"
                      className="flex items-center justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2 text-sm transition hover:border-teal-300 hover:bg-teal-50/30"
                    >
                      <span className="flex min-w-0 items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-slate-400" />
                        <span className="truncate font-medium text-navy-900">{doc.filename_original}</span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2 text-xs text-slate-500">
                        {fmtBytes(doc.size_bytes)}
                        {doc.page_count ? ` · ${doc.page_count}p` : ""}
                        <Download className="h-4 w-4 text-teal-600" />
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
              <p className="mt-1 text-[11px] text-slate-400">Opening or downloading documents is recorded in the access audit log.</p>
            </div>
          )}

          {detail.lab_report && (
            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Laboratory report</h4>
              <div className="rounded-lg border border-slate-200 p-3">
                <p className="mb-2 text-sm font-medium text-navy-900">
                  {detail.lab_report.lab_name || "Laboratory"}
                  {detail.lab_report.report_date ? ` · ${fmtDate(detail.lab_report.report_date)}` : ""}
                </p>
                {detail.lab_report.summary && <p className="mb-2 text-xs leading-relaxed text-slate-600">{detail.lab_report.summary}</p>}
                {detail.lab_report.results.length > 0 ? (
                  <LabResultsTable results={detail.lab_report.results} />
                ) : (
                  <p className="text-xs text-slate-500">No results stored on this lab report.</p>
                )}
              </div>
            </div>
          )}

          {detail.prescription && (
            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Prescription</h4>
              <div className="rounded-lg border border-slate-200 p-3">
                <div className="mb-2 flex flex-wrap items-center gap-1.5">
                  <Badge tone="navy">{detail.prescription.prescription_code}</Badge>
                  <Badge tone={statusTone(detail.prescription.status)}>{titleCase(detail.prescription.status)}</Badge>
                  <span className="text-xs text-slate-500">
                    {detail.prescription.doctor_name || "Doctor"}
                    {detail.prescription.prescription_date ? ` · ${fmtDate(detail.prescription.prescription_date)}` : ""}
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[560px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                        <th className="py-1.5 pr-2 font-medium">Medicine</th>
                        <th className="py-1.5 pr-2 font-medium">Strength</th>
                        <th className="py-1.5 pr-2 font-medium">Dose</th>
                        <th className="py-1.5 pr-2 font-medium">Frequency</th>
                        <th className="py-1.5 pr-2 font-medium">Duration</th>
                        <th className="py-1.5 font-medium">Instructions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {detail.prescription.items.map((i) => (
                        <tr key={i.id}>
                          <td className="py-1.5 pr-2 font-medium text-navy-900">{i.medicine_name}</td>
                          <td className="py-1.5 pr-2">{i.strength || "—"}</td>
                          <td className="py-1.5 pr-2">{i.dose || "—"}</td>
                          <td className="py-1.5 pr-2">{i.frequency || "—"}</td>
                          <td className="py-1.5 pr-2">{i.duration || "—"}</td>
                          <td className="py-1.5">{i.special_instructions || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {detail.prescription.notes && (
                  <p className="mt-2 whitespace-pre-wrap text-xs text-slate-600">
                    <span className="font-medium text-slate-700">Notes: </span>
                    {detail.prescription.notes}
                  </p>
                )}
                {detail.prescription.signature_name && (
                  <p className="mt-1 text-[11px] text-slate-500">
                    Electronically signed by {detail.prescription.signature_name}
                    {detail.prescription.signed_at ? ` on ${fmtDateTime(detail.prescription.signed_at)}` : ""}
                  </p>
                )}
              </div>
            </div>
          )}

          {!detail.prescription && !detail.lab_report && (
            <div>
              <h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Verified structured data</h4>
              <VerifiedDataBlock data={detail.verified_data} />
            </div>
          )}

          {detail.extracted_text && (
            <details className="rounded-lg border border-slate-200 p-3">
              <summary className="cursor-pointer text-xs font-semibold text-navy-900">Extracted document text ({detail.extracted_text.length.toLocaleString()} characters)</summary>
              <pre className="mt-2 max-h-72 overflow-y-auto whitespace-pre-wrap rounded bg-slate-50 p-2 text-xs leading-relaxed text-slate-700">
                {detail.extracted_text}
              </pre>
            </details>
          )}
        </div>
      ) : null}
    </Modal>
  );
}

function RecordsTab({
  patientId,
  family,
  records,
  reload,
}: {
  patientId: string;
  family: string;
  records: DoctorPatientOverview["records"];
  reload: () => Promise<void>;
}) {
  const [detailOpen, setDetailOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detail, setDetail] = useState<RecordDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [category, setCategory] = useState("");
  const [title, setTitle] = useState("");
  const [docDate, setDocDate] = useState("");
  const [uploading, setUploading] = useState(false);
  const [upError, setUpError] = useState<string | null>(null);
  const [upNotice, setUpNotice] = useState<string | null>(null);

  async function openRecord(recordId: string) {
    setDetailOpen(true);
    setDetailLoading(true);
    setDetail(null);
    setDetailError(null);
    try {
      const d = await apiGet<RecordDetail>(`/api/doctor/patients/${patientId}/records/${recordId}`);
      setDetail(d);
    } catch (e) {
      setDetailError(errMsg(e));
    } finally {
      setDetailLoading(false);
    }
  }

  async function upload(e: React.FormEvent) {
    e.preventDefault();
    setUpError(null);
    setUpNotice(null);
    if (!file) {
      setUpError("Choose a document file to upload.");
      return;
    }
    const fd = new FormData();
    fd.append("file", file);
    if (category) fd.append("category", category);
    if (title.trim()) fd.append("title", title.trim());
    if (docDate) fd.append("document_date", docDate);
    if (family) fd.append("family_profile_id", family);
    setUploading(true);
    try {
      const rec = await api<RecordDetail>(`/api/doctor/patients/${patientId}/documents`, { method: "POST", body: fd });
      setUpNotice(`Uploaded "${rec.title}" — ${rec.status_label}. The patient has been notified.`);
      setFile(null);
      setCategory("");
      setTitle("");
      setDocDate("");
      await reload();
    } catch (err) {
      setUpError(errMsg(err));
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-3">
      <div className="min-w-0 space-y-4 lg:col-span-2">
        <Card title="Records shared with you" subtitle={`${records.length} record${records.length === 1 ? "" : "s"} on file`}>
          {records.length === 0 ? (
            <EmptyState
              icon={<FileText className="h-7 w-7" />}
              title="No records available"
              message="Either this patient has not uploaded any records for this profile yet, or their consent is limited to specific records and none of those are on file."
            />
          ) : (
            <ul className="divide-y divide-slate-100">
              {records.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="truncate text-sm font-medium text-navy-900">{r.title}</p>
                      <Badge tone={statusTone(r.processing_status)}>{r.status_label}</Badge>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {CATEGORY_LABELS[r.category] || r.category} · {fmtDate(r.document_date)} · {r.record_code}
                      {r.source === "doctor" ? " · clinician uploaded" : ""}
                    </p>
                  </div>
                  <Button size="xs" variant="secondary" onClick={() => openRecord(r.id)}>
                    View details
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="space-y-4">
        <Card title="Upload a document for this patient" subtitle="For example an external lab report, referral or scanned prescription.">
          <form onSubmit={upload} className="space-y-3">
            {upError && <Alert tone="error">{upError}</Alert>}
            {upNotice && <Alert tone="success">{upNotice}</Alert>}
            <Field label="File" required hint="PDFs with a text layer extract best. Images require OCR, which may be unavailable.">
              <input
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="block w-full cursor-pointer rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-700 file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-2.5 file:py-1.5 file:text-xs file:font-medium file:text-navy-900 hover:file:bg-slate-200"
              />
            </Field>
            <Field label="Category">
              <Select value={category} onChange={(e) => setCategory(e.target.value)}>
                <option value="">Auto-detect</option>
                {RECORD_CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {CATEGORY_LABELS[c]}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Title">
              <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Defaults to the filename" />
            </Field>
            <Field label="Document date">
              <Input type="date" value={docDate} onChange={(e) => setDocDate(e.target.value)} />
            </Field>
            <Button variant="teal" type="submit" loading={uploading} className="w-full">
              <Upload className="h-4 w-4" /> Upload document
            </Button>
            <p className="text-[11px] leading-relaxed text-slate-500">
              Extracted content is stored as unverified until the patient confirms it. Uploading and viewing documents is recorded in
              the access audit log.
            </p>
          </form>
        </Card>
      </div>

      <RecordDetailModal
        open={detailOpen}
        onClose={() => setDetailOpen(false)}
        loading={detailLoading}
        error={detailError}
        detail={detail}
        patientId={patientId}
      />
    </div>
  );
}

interface ConsultForm {
  date: string;
  chief: string;
  history: string;
  exam: string;
  assessment: string;
  followUpInstructions: string;
  followUpDate: string;
  status: "draft" | "finalized";
}

function emptyConsultForm(): ConsultForm {
  return {
    date: todayISO(),
    chief: "",
    history: "",
    exam: "",
    assessment: "",
    followUpInstructions: "",
    followUpDate: "",
    status: "finalized",
  };
}

function ConsultationForm({
  patientId,
  family,
  onSaved,
}: {
  patientId: string;
  family: string;
  onSaved: () => Promise<void> | void;
}) {
  const [form, setForm] = useState<ConsultForm>(emptyConsultForm);
  const [diagnoses, setDiagnoses] = useState<{ name: string; notes: string }[]>([]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function set<K extends keyof ConsultForm>(key: K, value: ConsultForm[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (diagnoses.some((d) => d.notes.trim() && !d.name.trim())) {
      setError("Diagnosis rows with notes need a condition name.");
      return;
    }
    const validDiagnoses = diagnoses
      .map((d) => ({ name: d.name.trim(), notes: d.notes.trim() || undefined }))
      .filter((d) => d.name);
    const hasClinicalText = [form.chief, form.history, form.exam, form.assessment, form.followUpInstructions].some((x) => x.trim());
    if (!hasClinicalText && validDiagnoses.length === 0) {
      setError("Add at least a chief complaint, clinical note, assessment or diagnosis.");
      return;
    }
    setSaving(true);
    try {
      await apiPost<Consult>(`/api/doctor/patients/${patientId}/consultations`, {
        family_profile_id: family || undefined,
        consultation_date: form.date || undefined,
        chief_complaint: form.chief.trim() || undefined,
        relevant_history: form.history.trim() || undefined,
        examination_notes: form.exam.trim() || undefined,
        assessment: form.assessment.trim() || undefined,
        follow_up_instructions: form.followUpInstructions.trim() || undefined,
        follow_up_date: form.followUpDate || undefined,
        diagnoses: validDiagnoses,
        status: form.status,
      });
      setNotice(
        form.status === "finalized"
          ? "Consultation finalized and added to the patient's medical timeline. The patient has been notified."
          : "Consultation saved as a draft. Finalize it when ready to share it on the patient's timeline."
      );
      setForm(emptyConsultForm());
      setDiagnoses([]);
      await onSaved();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card
      title="New consultation"
      subtitle="Diagnoses entered here are added to the patient's conditions as clinician-confirmed when saved. Drafts stay private until finalized."
    >
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        {notice && <Alert tone="success">{notice}</Alert>}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Consultation date">
            <Input type="date" value={form.date} onChange={(e) => set("date", e.target.value)} />
          </Field>
          <Field label="Follow-up date">
            <Input type="date" value={form.followUpDate} onChange={(e) => set("followUpDate", e.target.value)} />
          </Field>
          <Field label="Save as">
            <Select value={form.status} onChange={(e) => set("status", e.target.value as "draft" | "finalized")}>
              <option value="finalized">Finalize now (visible to patient)</option>
              <option value="draft">Draft (private to me)</option>
            </Select>
          </Field>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Chief complaint">
            <Textarea value={form.chief} onChange={(e) => set("chief", e.target.value)} className="min-h-[64px]" placeholder="Presenting complaint…" />
          </Field>
          <Field label="Relevant history">
            <Textarea value={form.history} onChange={(e) => set("history", e.target.value)} className="min-h-[64px]" placeholder="History relevant to this visit…" />
          </Field>
          <Field label="Examination notes">
            <Textarea value={form.exam} onChange={(e) => set("exam", e.target.value)} className="min-h-[64px]" placeholder="Findings…" />
          </Field>
          <Field label="Assessment">
            <Textarea value={form.assessment} onChange={(e) => set("assessment", e.target.value)} className="min-h-[64px]" placeholder="Clinical assessment…" />
          </Field>
          <Field label="Follow-up instructions" className="sm:col-span-2">
            <Textarea value={form.followUpInstructions} onChange={(e) => set("followUpInstructions", e.target.value)} className="min-h-[64px]" placeholder="Instructions for the patient…" />
          </Field>
        </div>

        <div>
          <div className="mb-1.5 flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-slate-600">Diagnoses / conditions added to the patient&apos;s record</span>
            <Button size="xs" variant="secondary" type="button" onClick={() => setDiagnoses((d) => [...d, { name: "", notes: "" }])}>
              <Plus className="h-3.5 w-3.5" /> Add diagnosis
            </Button>
          </div>
          {diagnoses.length === 0 ? (
            <p className="text-xs text-slate-500">No diagnoses added. Use this only if you are recording a clinician-confirmed condition.</p>
          ) : (
            <div className="space-y-2">
              {diagnoses.map((d, i) => (
                <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                  <Input
                    value={d.name}
                    onChange={(e) => setDiagnoses((rows) => rows.map((r, idx) => (idx === i ? { ...r, name: e.target.value } : r)))}
                    placeholder="Condition name (e.g. Type 2 diabetes)"
                    aria-label={`Diagnosis ${i + 1} name`}
                  />
                  <Input
                    value={d.notes}
                    onChange={(e) => setDiagnoses((rows) => rows.map((r, idx) => (idx === i ? { ...r, notes: e.target.value } : r)))}
                    placeholder="Notes (optional)"
                    aria-label={`Diagnosis ${i + 1} notes`}
                  />
                  <Button
                    size="xs"
                    variant="secondary"
                    type="button"
                    onClick={() => setDiagnoses((rows) => rows.filter((_, idx) => idx !== i))}
                    aria-label="Remove diagnosis"
                  >
                    <Trash2 className="h-3.5 w-3.5" /> Remove
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="flex justify-end">
          <Button variant="teal" type="submit" loading={saving}>
            <Save className="h-4 w-4" /> {form.status === "finalized" ? "Save & finalize consultation" : "Save draft consultation"}
          </Button>
        </div>
      </form>
    </Card>
  );
}

function ConsultationsTab({
  patientId,
  family,
  reloadOverview,
}: {
  patientId: string;
  family: string;
  reloadOverview: () => Promise<void>;
}) {
  const { me } = usePortal();
  const [items, setItems] = useState<Consult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiGet<{ items: Consult[] }>(`/api/doctor/patients/${patientId}/consultations${qs({ family_profile_id: family || undefined })}`);
      setItems(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [patientId, family]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="space-y-5">
      <ConsultationForm
        patientId={patientId}
        family={family}
        onSaved={async () => {
          await Promise.all([load(), reloadOverview()]);
        }}
      />

      <div>
        <h3 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-navy-900">
          <Stethoscope className="h-4 w-4 text-teal-600" /> Consultation history
        </h3>
        <ErrorNote message={error} onRetry={load} />
        {loading ? (
          <Spinner label="Loading consultations…" />
        ) : items.length === 0 ? (
          <EmptyState icon={<Stethoscope className="h-7 w-7" />} title="No consultations recorded for this profile yet" message="Use the form above to record the first visit." />
        ) : (
          <div className="space-y-3">
            {items.map((c) => (
              <ConsultationCard
                key={c.id}
                consult={c}
                canEdit={c.doctor_user_id === me.id}
                onChanged={async () => {
                  await Promise.all([load(), reloadOverview()]);
                }}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

interface RxRowForm {
  medicine_name: string;
  strength: string;
  dose: string;
  frequency: string;
  duration: string;
  route: string;
  special_instructions: string;
}

function emptyRxRow(): RxRowForm {
  return { medicine_name: "", strength: "", dose: "", frequency: "", duration: "", route: "", special_instructions: "" };
}

interface DisplayRx {
  id: string;
  code: string;
  prescription_date: string | null;
  doctor_name: string | null;
  status: string;
  version: number;
  notes: string | null;
  follow_up_date: string | null;
  items: {
    id: string;
    medicine_name: string;
    strength: string | null;
    dose: string | null;
    frequency: string | null;
    duration: string | null;
    route: string | null;
    special_instructions: string | null;
  }[];
  own: boolean;
}

function PrescriptionsTab({
  patientId,
  family,
  overview,
}: {
  patientId: string;
  family: string;
  overview: DoctorPatientOverview;
}) {
  const router = useRouter();
  const [ownRx, setOwnRx] = useState<Record<string, Prescription>>({});
  const [ownError, setOwnError] = useState<string | null>(null);

  const [date, setDate] = useState(todayISO());
  const [followUp, setFollowUp] = useState("");
  const [notes, setNotes] = useState("");
  const [rows, setRows] = useState<RxRowForm[]>([emptyRxRow()]);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const data = await apiGet<{ items: Prescription[] }>("/api/doctor/prescriptions");
        if (cancelled) return;
        const mine: Record<string, Prescription> = {};
        data.items.forEach((p) => {
          if (p.owner_user_id === patientId && (p.family_profile_id || null) === (family || null)) mine[p.id] = p;
        });
        setOwnRx(mine);
        setOwnError(null);
      } catch (e) {
        if (!cancelled) setOwnError(errMsg(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [patientId, family]);

  const display: DisplayRx[] = useMemo(() => {
    const map = new Map<string, DisplayRx>();
    overview.prescriptions.forEach((p: PatientPrescriptionSummary) => {
      map.set(p.id, {
        id: p.id,
        code: p.code,
        prescription_date: p.prescription_date,
        doctor_name: p.doctor_name,
        status: p.status,
        version: p.version,
        notes: p.notes,
        follow_up_date: p.follow_up_date,
        items: p.items,
        own: Boolean(ownRx[p.id]),
      });
    });
    Object.values(ownRx).forEach((p) => {
      if (map.has(p.id)) return;
      map.set(p.id, {
        id: p.id,
        code: p.prescription_code,
        prescription_date: p.prescription_date,
        doctor_name: p.doctor_name,
        status: p.status,
        version: p.version,
        notes: p.notes,
        follow_up_date: p.follow_up_date,
        items: p.items,
        own: true,
      });
    });
    return Array.from(map.values()).sort((a, b) => (b.prescription_date || "").localeCompare(a.prescription_date || ""));
  }, [overview.prescriptions, ownRx]);

  function updateRow(index: number, key: keyof RxRowForm, value: string) {
    setRows((rs) => rs.map((r, i) => (i === index ? { ...r, [key]: value } : r)));
  }

  async function createDraft(e: React.FormEvent) {
    e.preventDefault();
    setSaveError(null);
    const cleaned = rows.map((r) => ({
      medicine_name: r.medicine_name.trim(),
      strength: r.strength.trim(),
      dose: r.dose.trim(),
      frequency: r.frequency.trim(),
      duration: r.duration.trim(),
      route: r.route.trim(),
      special_instructions: r.special_instructions.trim(),
    }));
    if (cleaned.length === 0) {
      setSaveError("Add at least one medicine.");
      return;
    }
    const blank = cleaned.findIndex((r) => !r.medicine_name);
    if (blank !== -1) {
      setSaveError(`Medicine #${blank + 1} is missing a medicine name. Remove the blank row or fill it in.`);
      return;
    }
    setSaving(true);
    try {
      const rx = await apiPost<Prescription>(`/api/doctor/patients/${patientId}/prescriptions${qs({ family_profile_id: family || undefined })}`, {
        prescription_date: date || undefined,
        notes: notes.trim() || undefined,
        follow_up_date: followUp || undefined,
        items: cleaned.map((r) => ({
          medicine_name: r.medicine_name,
          strength: r.strength || undefined,
          dose: r.dose || undefined,
          frequency: r.frequency || undefined,
          duration: r.duration || undefined,
          route: r.route || undefined,
          special_instructions: r.special_instructions || undefined,
        })),
      });
      router.push(`/doctor/prescriptions?id=${rx.id}`);
    } catch (err) {
      setSaveError(errMsg(err));
      setSaving(false);
    }
  }

  return (
    <div className="space-y-5">
      <Card title="Existing prescriptions" subtitle="Drafts are visible only to you until electronically signed. Signed versions are shared with the patient.">
        {ownError && <Alert tone="warn" className="mb-3">Could not load your own drafts and PDF links: {ownError}</Alert>}
        {display.length === 0 ? (
          <EmptyState icon={<ClipboardList className="h-7 w-7" />} title="No prescriptions on file" message="Create a draft below to start prescribing for this patient." />
        ) : (
          <div className="space-y-3">
            {display.map((rx) => (
              <div key={rx.id} className="rounded-xl border border-slate-200 p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <p className="text-sm font-semibold text-navy-900">{rx.code}</p>
                      <Badge tone={statusTone(rx.status)}>{titleCase(rx.status)}</Badge>
                      {rx.version > 1 && <Badge tone="slate">Version {rx.version}</Badge>}
                      {rx.own && <Badge tone="teal">Yours</Badge>}
                    </div>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {fmtDate(rx.prescription_date)} · {rx.doctor_name || "Doctor"}
                      {rx.follow_up_date ? ` · Follow-up ${fmtDate(rx.follow_up_date)}` : ""}
                    </p>
                  </div>
                  {rx.own && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {rx.status === "draft" && (
                        <Link
                          href={`/doctor/prescriptions?id=${rx.id}`}
                          className="btn-base bg-teal-600 px-2.5 py-1.5 text-xs text-white hover:bg-teal-700"
                        >
                          <ExternalLink className="h-3.5 w-3.5" /> Edit &amp; sign draft
                        </Link>
                      )}
                      <a
                        href={`/api/prescriptions/${rx.id}/pdf`}
                        target="_blank"
                        rel="noreferrer"
                        className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50"
                      >
                        <Download className="h-3.5 w-3.5" /> PDF
                      </a>
                    </div>
                  )}
                </div>
                <div className="mt-3 overflow-x-auto">
                  <table className="w-full min-w-[560px] text-left text-xs">
                    <thead>
                      <tr className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500">
                        <th className="py-1.5 pr-2 font-medium">Medicine</th>
                        <th className="py-1.5 pr-2 font-medium">Strength</th>
                        <th className="py-1.5 pr-2 font-medium">Dose</th>
                        <th className="py-1.5 pr-2 font-medium">Frequency</th>
                        <th className="py-1.5 pr-2 font-medium">Duration</th>
                        <th className="py-1.5 font-medium">Instructions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {rx.items.map((i) => (
                        <tr key={i.id}>
                          <td className="py-1.5 pr-2 font-medium text-navy-900">{i.medicine_name}</td>
                          <td className="py-1.5 pr-2">{i.strength || "—"}</td>
                          <td className="py-1.5 pr-2">{i.dose || "—"}</td>
                          <td className="py-1.5 pr-2">{i.frequency || "—"}</td>
                          <td className="py-1.5 pr-2">{i.duration || "—"}</td>
                          <td className="py-1.5">{i.special_instructions || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {rx.notes && (
                  <p className="mt-2 whitespace-pre-wrap text-xs text-slate-600">
                    <span className="font-medium text-slate-700">Notes: </span>
                    {rx.notes}
                  </p>
                )}
                {rx.status === "draft" && (
                  <p className="mt-2 text-[11px] text-amber-700">Draft — not visible to the patient until signed.</p>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card
        title="New prescription (draft)"
        subtitle="Creates a draft. Review and electronically sign it on the prescription page; the patient is notified only after signing."
      >
        <form onSubmit={createDraft} className="space-y-4">
          {saveError && <Alert tone="error">{saveError}</Alert>}
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Prescription date">
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            </Field>
            <Field label="Follow-up date">
              <Input type="date" value={followUp} onChange={(e) => setFollowUp(e.target.value)} />
            </Field>
          </div>
          <Field label="Notes / advice">
            <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} className="min-h-[64px]" placeholder="Advice, lifestyle measures, tests to consider…" />
          </Field>

          <div>
            <div className="mb-1.5 flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-slate-600">Medicines</span>
              <Button size="xs" variant="secondary" type="button" onClick={() => setRows((rs) => [...rs, emptyRxRow()])}>
                <Plus className="h-3.5 w-3.5" /> Add medicine
              </Button>
            </div>
            <div className="space-y-3">
              {rows.map((r, i) => (
                <div key={i} className="rounded-lg border border-slate-200 bg-slate-50/50 p-3">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-600">Medicine #{i + 1}</span>
                    {rows.length > 1 && (
                      <button
                        type="button"
                        onClick={() => setRows((rs) => rs.filter((_, idx) => idx !== i))}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-rose-600 hover:underline"
                      >
                        <Trash2 className="h-3 w-3" /> Remove
                      </button>
                    )}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                    <Field label="Medicine name" required>
                      <Input value={r.medicine_name} onChange={(e) => updateRow(i, "medicine_name", e.target.value)} placeholder="e.g. Metformin" />
                    </Field>
                    <Field label="Strength">
                      <Input value={r.strength} onChange={(e) => updateRow(i, "strength", e.target.value)} placeholder="e.g. 500 mg" />
                    </Field>
                    <Field label="Dose">
                      <Input value={r.dose} onChange={(e) => updateRow(i, "dose", e.target.value)} placeholder="e.g. 1 tablet" />
                    </Field>
                    <Field label="Frequency">
                      <Input value={r.frequency} onChange={(e) => updateRow(i, "frequency", e.target.value)} placeholder="e.g. twice daily" />
                    </Field>
                    <Field label="Duration">
                      <Input value={r.duration} onChange={(e) => updateRow(i, "duration", e.target.value)} placeholder="e.g. 30 days" />
                    </Field>
                    <Field label="Route">
                      <Input value={r.route} onChange={(e) => updateRow(i, "route", e.target.value)} placeholder="e.g. oral" />
                    </Field>
                    <Field label="Special instructions" className="sm:col-span-2 lg:col-span-3">
                      <Input value={r.special_instructions} onChange={(e) => updateRow(i, "special_instructions", e.target.value)} placeholder="e.g. after meals" />
                    </Field>
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-end">
            <Button variant="teal" type="submit" loading={saving}>
              <ClipboardList className="h-4 w-4" /> Create draft &amp; open
            </Button>
          </div>
        </form>
      </Card>
    </div>
  );
}

function BriefTab({
  patientId,
  family,
  fullScope,
  patientLabel,
}: {
  patientId: string;
  family: string;
  fullScope: boolean;
  patientLabel: string;
}) {
  const [brief, setBrief] = useState<DoctorBrief | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function generate() {
    setLoading(true);
    setError(null);
    try {
      const data = await apiPost<DoctorBrief>(
        `/api/doctor/patients/${patientId}/ai-summary${qs({ family_profile_id: family || undefined })}`
      );
      setBrief(data);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }

  const pdfHref = `/api/doctor/patients/${patientId}/summary/pdf${qs({ family_profile_id: family || undefined })}`;

  return (
    <div className="space-y-5">
      {!fullScope ? (
        <Alert tone="warn" title="Full records consent required">
          An AI-assisted consultation brief and the full summary PDF require the patient to share <strong>full records</strong> for this
          profile. Their current consent is limited to selected records. Ask the patient to update access from their Doctor Access
          page if a full review is clinically needed.
        </Alert>
      ) : (
        <Card
          title={
            <span className="inline-flex items-center gap-1.5">
              <Sparkles className="h-4 w-4 text-teal-600" /> Clinician review brief
            </span>
          }
          subtitle={`Organises ${patientLabel}'s shared records for your review. It is not stored and does not diagnose or prescribe.`}
          actions={
            <a href={pdfHref} target="_blank" rel="noreferrer" className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50">
              <Download className="h-3.5 w-3.5" /> Download summary PDF
            </a>
          }
        >
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="teal" onClick={generate} loading={loading}>
              <Sparkles className="h-4 w-4" /> {brief ? "Regenerate brief" : "Generate consultation brief"}
            </Button>
            <span className="text-[11px] text-slate-500">Each generation is logged in the access audit trail.</span>
          </div>
          {error && (
            <Alert tone="error" className="mt-3">
              {error}
            </Alert>
          )}
          {brief && (
            <div className="mt-4 space-y-3">
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge tone={brief.mode === "groq" ? "violet" : "slate"}>
                  {brief.mode === "groq" ? "AI-organized (Groq)" : "Structured summary (deterministic)"}
                </Badge>
                {brief.mode !== "groq" && (
                  <span className="text-[11px] text-slate-500">Generated from stored data without an external AI model.</span>
                )}
                {brief.safety_flags.map((f) => (
                  <Badge key={f} tone="amber">
                    {titleCase(f)}
                  </Badge>
                ))}
              </div>
              <pre className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3.5 font-sans text-[13px] leading-relaxed text-slate-800">
                {brief.content}
              </pre>
              {brief.data_gaps && brief.data_gaps.length > 0 && (
                <div>
                  <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Data gaps &amp; uncertainties</h4>
                  <ul className="list-inside list-disc space-y-0.5 text-xs text-slate-700">
                    {brief.data_gaps.map((g, i) => (
                      <li key={i}>{g}</li>
                    ))}
                  </ul>
                </div>
              )}
              {brief.sources.length > 0 && (
                <div>
                  <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Sources</h4>
                  <ul className="flex flex-wrap gap-1.5">
                    {brief.sources.map((s, i) => (
                      <li key={`${s.ref || i}-${s.source_id || i}`}>
                        <Badge tone="navy">
                          {s.ref ? `[${s.ref}] ` : ""}
                          {s.label}
                          {s.date ? ` · ${fmtDate(s.date)}` : ""}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <Alert tone="info">{brief.disclaimer}</Alert>
              {brief.agent_trace && brief.agent_trace.length > 0 && (
                <details className="text-xs text-slate-600">
                  <summary className="cursor-pointer font-medium text-navy-900">Agent trace</summary>
                  <ul className="mt-1.5 space-y-1">
                    {brief.agent_trace.map((t, i) => (
                      <li key={i}>
                        <span className="font-medium">{t.agent || "Agent"}</span>: {t.detail || ""}{" "}
                        <span className="text-slate-400">({t.status || "ok"}{t.mode ? `, ${t.mode}` : ""})</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

function OverviewTab({
  overview,
  onOpenTab,
}: {
  overview: DoctorPatientOverview;
  onOpenTab: (tab: Tab) => void;
}) {
  const p = overview.profile;
  const perm = overview.permission;
  const fullScope = perm.scope === "full_records";

  return (
    <div className="space-y-5">
      {!fullScope && (
        <Alert tone="warn">
          This patient shared <strong>{perm.record_ids.length} selected record{perm.record_ids.length === 1 ? "" : "s"}</strong> with you.
          Medications, conditions, allergies, consultations, appointments and AI briefs are hidden. Consultations, prescriptions and
          document upload are still available.
        </Alert>
      )}

      <div className="grid gap-5 lg:grid-cols-3">
        <div className="min-w-0 space-y-5 lg:col-span-2">
          <Card
            title="Patient profile"
            actions={
              <Badge tone={fullScope ? "teal" : "amber"}>
                <ShieldCheck className="h-3 w-3" /> {fullScope ? "Full records" : "Selected records"}
              </Badge>
            }
          >
            <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
              <Info label="Full name" value={p.full_name || "—"} />
              <Info label="Patient code" value={p.patient_code || "—"} />
              <Info label="Profile" value={p.profile_type === "family" ? `Family member${p.relation ? ` (${p.relation})` : ""}` : "Primary patient"} />
              <Info label="Age" value={p.age_years != null ? `${p.age_years} years` : "—"} />
              <Info label="Date of birth" value={p.date_of_birth ? fmtDate(p.date_of_birth) : "—"} />
              <Info label="Gender" value={p.gender || "—"} />
              <Info label="Blood group" value={p.blood_group || "Not recorded"} />
              <Info label="City" value={p.city || "—"} />
              <Info label="Phone" value={p.phone || "—"} />
              {p.is_minor && <Info label="Minor" value={`Guardian: ${p.guardian_name || "—"}`} />}
              {p.emergency_contact_name || p.emergency_contact_phone ? (
                <Info label="Emergency contact" value={`${p.emergency_contact_name || ""} ${p.emergency_contact_phone || ""}`.trim()} />
              ) : null}
            </dl>
          </Card>

          <div className="grid gap-5 sm:grid-cols-2">
            <Card title="Allergies" subtitle="Patient-reported unless noted">
              {overview.allergies.length === 0 ? (
                <p className="text-sm text-slate-500">No allergies recorded. Absence of a record does not confirm no allergies — ask the patient.</p>
              ) : (
                <ul className="space-y-2">
                  {overview.allergies.map((a) => (
                    <li key={a.id} className="rounded-lg border border-slate-100 px-3 py-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-navy-900">{a.allergen}</span>
                        {a.severity && <Badge tone={statusTone(a.severity)}>{titleCase(a.severity)}</Badge>}
                      </div>
                      {a.reaction && <p className="mt-0.5 text-xs text-slate-600">Reaction: {a.reaction}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Conditions" subtitle="Patient-reported or clinician-confirmed">
              {overview.conditions.length === 0 ? (
                <p className="text-sm text-slate-500">No conditions recorded.</p>
              ) : (
                <ul className="space-y-2">
                  {overview.conditions.map((c) => (
                    <li key={c.id} className="rounded-lg border border-slate-100 px-3 py-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-navy-900">{c.name}</span>
                        <Badge tone={statusTone(c.source)}>{titleCase(c.source)}</Badge>
                      </div>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {c.status ? titleCase(c.status) : "Status not recorded"}
                        {c.diagnosed_date ? ` · diagnosed ${fmtDate(c.diagnosed_date)}` : ""}
                      </p>
                      {c.notes && <p className="mt-0.5 whitespace-pre-wrap text-xs text-slate-600">{c.notes}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          <Card
            title="Laboratory reports"
            subtitle={fullScope ? undefined : "Only labs attached to the selected records are shown."}
          >
            {overview.labs.length === 0 ? (
              <EmptyState icon={<FlaskConical className="h-7 w-7" />} title="No lab reports on file" />
            ) : (
              <div className="space-y-4">
                {overview.labs.map((lab) => (
                  <div key={lab.id} className="rounded-lg border border-slate-200 p-3">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <p className="flex items-center gap-1.5 text-sm font-semibold text-navy-900">
                        <FlaskConical className="h-4 w-4 text-teal-600" /> {lab.lab_name || "Laboratory report"}
                      </p>
                      <span className="text-xs text-slate-500">{fmtDate(lab.report_date)}</span>
                    </div>
                    {lab.summary && <p className="mb-2 text-xs leading-relaxed text-slate-600">{lab.summary}</p>}
                    {lab.results.length > 0 ? (
                      <LabResultsTable results={lab.results} />
                    ) : (
                      <p className="text-xs text-slate-500">No results stored.</p>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card
            title="Consultation history"
            subtitle="Finalized consultations for this profile"
            actions={
              <Button size="xs" variant="secondary" onClick={() => onOpenTab("consultations")}>
                <Stethoscope className="h-3.5 w-3.5" /> {fullScope ? "Open consultations" : "New consultation"}
              </Button>
            }
          >
            {overview.consultations.length === 0 ? (
              <p className="text-sm text-slate-500">No finalized consultations recorded yet.</p>
            ) : (
              <ul className="space-y-3">
                {overview.consultations.map((c) => (
                  <li key={c.id} className="rounded-lg border border-slate-100 px-3 py-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-sm font-medium text-navy-900">{fmtDate(c.consultation_date)}</p>
                      <span className="text-xs text-slate-500">{c.doctor_name || "Clinician"}</span>
                    </div>
                    {c.chief_complaint && (
                      <p className="mt-1 text-xs text-slate-700">
                        <span className="font-medium">Complaint: </span>
                        {c.chief_complaint}
                      </p>
                    )}
                    {c.assessment && (
                      <p className="mt-0.5 text-xs text-slate-700">
                        <span className="font-medium">Assessment: </span>
                        {c.assessment}
                      </p>
                    )}
                    {c.follow_up_instructions && (
                      <p className="mt-0.5 text-xs text-slate-700">
                        <span className="font-medium">Follow-up: </span>
                        {c.follow_up_instructions}
                        {c.follow_up_date ? ` (${fmtDate(c.follow_up_date)})` : ""}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-5">
          <Card title="Consent & access">
            <dl className="space-y-2.5 text-sm">
              <Info label="Scope" value={fullScope ? "Full records" : `${perm.record_ids.length} selected record(s)`} />
              <Info label="Granted" value={perm.granted_at ? fmtDateTime(perm.granted_at) : "—"} />
              <Info label="Expires" value={perm.expires_at ? fmtDateTime(perm.expires_at) : "No expiry"} />
              <Info label="Records available" value={String(overview.records.length)} />
            </dl>
            <Alert tone="info" className="mt-3">
              Access is controlled by the patient and can be revoked at any time. Every record view, document download and AI brief is
              written to the access audit log.
            </Alert>
          </Card>

          <Card
            title="Medications on file"
            actions={
              <Button size="xs" variant="secondary" onClick={() => onOpenTab("prescriptions")}>
                <ClipboardList className="h-3.5 w-3.5" /> Prescribe
              </Button>
            }
          >
            {!fullScope ? (
              <p className="text-sm text-slate-500">Medication details are hidden while consent is limited to selected records.</p>
            ) : overview.medications.length === 0 ? (
              <p className="text-sm text-slate-500">No medications recorded.</p>
            ) : (
              <ul className="space-y-3">
                {overview.medications.map((m: PatientMedication) => (
                  <li key={m.id} className="rounded-lg border border-slate-100 px-3 py-2.5">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="flex items-center gap-1.5 text-sm font-medium text-navy-900">
                        <Pill className="h-3.5 w-3.5 text-teal-600" /> {m.medicine_name}
                        {m.strength ? ` ${m.strength}` : ""}
                      </p>
                      <Badge tone={statusTone(m.status)}>{titleCase(m.status)}</Badge>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-600">
                      {[m.dose, m.frequency, m.duration, m.route].filter(Boolean).join(" · ") || "Dose details not recorded"}
                    </p>
                    {m.special_instructions && <p className="mt-0.5 text-xs text-slate-500">{m.special_instructions}</p>}
                    {m.schedules.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {m.schedules.map((s, i) => (
                          <Badge key={s.id || i} tone="slate">
                            {titleCase(s.slot)}
                            {s.time ? ` ${s.time}` : ""}
                          </Badge>
                        ))}
                      </div>
                    )}
                    <p className="mt-1.5 text-[10px] text-slate-400">
                      Source: {titleCase(m.source)}
                      {m.start_date ? ` · from ${fmtDate(m.start_date)}` : ""}
                      {m.end_date ? ` · to ${fmtDate(m.end_date)}` : ""}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Upcoming appointments">
            {overview.appointments.length === 0 ? (
              <p className="text-sm text-slate-500">No upcoming appointments.</p>
            ) : (
              <ul className="space-y-2">
                {overview.appointments.map((a) => (
                  <li key={a.id} className="rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="flex items-center gap-1.5 text-sm font-medium text-navy-900">
                        <CalendarClock className="h-3.5 w-3.5 text-teal-600" /> {fmtDateTime(a.scheduled_at)}
                      </p>
                      <Badge tone={statusTone(a.status)}>{titleCase(a.status)}</Badge>
                    </div>
                    {a.reason && <p className="mt-0.5 text-xs text-slate-600">{a.reason}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function PatientWorkspace({ patientId, family }: { patientId: string; family: string }) {
  const [overview, setOverview] = useState<DoctorPatientOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("overview");

  const loadOverview = useCallback(async () => {
    setError(null);
    try {
      const data = await apiGet<DoctorPatientOverview>(
        `/api/doctor/patients/${patientId}${qs({ family_profile_id: family || undefined })}`
      );
      setOverview(data);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [patientId, family]);

  useEffect(() => {
    loadOverview();
  }, [loadOverview]);

  if (loading && !overview) {
    return <Spinner label="Loading patient…" />;
  }

  if (!overview) {
    return (
      <div>
        <Link href="/doctor/patients" className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
          <ArrowLeft className="h-3.5 w-3.5" /> My patients
        </Link>
        <ErrorNote message={error || "Could not load this patient."} onRetry={loadOverview} />
        <Alert tone="warn" title="Access requires active patient consent">
          You can only view this patient while they have an active, unexpired consent for this profile. If they revoked access or it
          expired, ask them to share again from their Doctor Access page.
        </Alert>
      </div>
    );
  }

  const p = overview.profile;
  const fullScope = overview.permission.scope === "full_records";
  const subtitleParts = [
    p.patient_code || null,
    p.profile_type === "family" && p.relation ? `Family member (${p.relation})` : null,
    p.age_years != null ? `${p.age_years} years` : null,
    p.gender || null,
  ].filter(Boolean);

  return (
    <div>
      <Link href="/doctor/patients" className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
        <ArrowLeft className="h-3.5 w-3.5" /> My patients
      </Link>
      <PageHeader
        title={p.full_name || "Patient"}
        subtitle={subtitleParts.join(" · ")}
        actions={
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone={fullScope ? "teal" : "amber"}>
              <ShieldCheck className="h-3 w-3" /> {fullScope ? "Full records access" : "Selected records only"}
            </Badge>
            {overview.permission.expires_at && <Badge tone="slate">Expires {fmtDate(overview.permission.expires_at)}</Badge>}
          </div>
        }
      />

      <ErrorNote message={error} onRetry={loadOverview} />

      <div className="mb-5 flex flex-wrap gap-1.5 rounded-xl border border-slate-200 bg-white p-1.5 shadow-card" role="tablist" aria-label="Patient sections">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            onClick={() => setTab(t.id)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition sm:text-[13px] ${
              tab === t.id ? "bg-teal-600 text-white shadow-sm" : "text-slate-600 hover:bg-slate-100 hover:text-navy-900"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && <OverviewTab overview={overview} onOpenTab={setTab} />}
      {tab === "records" && (
        <RecordsTab
          patientId={patientId}
          family={family}
          records={overview.records}
          reload={async () => {
            await loadOverview();
          }}
        />
      )}
      {tab === "consultations" && (
        <ConsultationsTab
          patientId={patientId}
          family={family}
          reloadOverview={async () => {
            await loadOverview();
          }}
        />
      )}
      {tab === "prescriptions" && <PrescriptionsTab patientId={patientId} family={family} overview={overview} />}
      {tab === "brief" && (
        <BriefTab patientId={patientId} family={family} fullScope={fullScope} patientLabel={p.full_name || "this patient"} />
      )}
    </div>
  );
}

function PatientPageInner() {
  const params = useParams();
  const searchParams = useSearchParams();
  const idParam = params?.id;
  const patientId = Array.isArray(idParam) ? idParam[0] : idParam || "";
  const family = searchParams.get("family_profile_id") || "";
  return <PatientWorkspace key={`${patientId}:${family}`} patientId={patientId} family={family} />;
}

export default function DoctorPatientPage() {
  return (
    <Suspense fallback={<Spinner label="Loading patient…" />}>
      <PatientPageInner />
    </Suspense>
  );
}
