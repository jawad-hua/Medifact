"use client";

import { CheckCircle2, MessageSquarePlus, Stethoscope } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { apiPatch, apiPost, errMsg } from "@/lib/api";
import type { Consult } from "@/lib/doctorTypes";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Textarea } from "@/components/ui";

export default function ConsultationCard({
  consult,
  onChanged,
  patientHref,
  canEdit = true,
}: {
  consult: Consult;
  onChanged?: () => void;
  patientHref?: string;
  canEdit?: boolean;
}) {
  const [showNote, setShowNote] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function addNote(e: React.FormEvent) {
    e.preventDefault();
    if (!note.trim()) {
      setError("Please write a note first.");
      return;
    }
    setBusy("note");
    setError(null);
    try {
      await apiPost(`/api/doctor/consultations/${consult.id}/notes`, { section: "note", content: note.trim() });
      setNote("");
      setShowNote(false);
      onChanged?.();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(null);
    }
  }

  async function finalize() {
    if (!window.confirm("Finalize this consultation? It will be added to the patient's timeline and shared with them. Draft details become part of their record.")) return;
    setBusy("finalize");
    setError(null);
    try {
      await apiPatch(`/api/doctor/consultations/${consult.id}`, { status: "finalized" });
      onChanged?.();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(null);
    }
  }

  const rows: { label: string; value: string | null | undefined }[] = [
    { label: "Chief complaint", value: consult.chief_complaint },
    { label: "Relevant history", value: consult.relevant_history },
    { label: "Examination notes", value: consult.examination_notes },
    { label: "Assessment", value: consult.assessment },
    { label: "Follow-up instructions", value: consult.follow_up_instructions },
  ];

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <span className="flex min-w-0 items-center gap-1.5 text-sm font-semibold text-navy-900">
              <Stethoscope className="h-4 w-4 shrink-0 text-teal-600" />
              <span className="truncate">{consult.patient_label || "Patient"}</span>
            </span>
            <Badge tone={statusTone(consult.status)}>{titleCase(consult.status)}</Badge>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            {fmtDate(consult.consultation_date)} · {consult.doctor_name || "Clinician"}
            {consult.follow_up_date ? ` · Follow-up: ${fmtDate(consult.follow_up_date)}` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {canEdit && consult.status === "draft" && (
            <Button size="xs" variant="teal" loading={busy === "finalize"} onClick={finalize}>
              <CheckCircle2 className="h-3.5 w-3.5" /> Finalize
            </Button>
          )}
          {patientHref && (
            <Link href={patientHref} className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50">
              Open patient
            </Link>
          )}
          {canEdit && (
            <Button size="xs" variant="secondary" onClick={() => setShowNote((s) => !s)}>
              <MessageSquarePlus className="h-3.5 w-3.5" /> Add note
            </Button>
          )}
        </div>
      </div>

      {error && (
        <Alert tone="error" className="mt-3">
          {error}
        </Alert>
      )}

      {consult.status === "draft" && (
        <p className="mt-2 text-[11px] text-amber-700">Draft — not yet visible on the patient&apos;s timeline until finalized.</p>
      )}

      <dl className="mt-3 grid grid-cols-1 gap-x-6 gap-y-2 border-t border-slate-100 pt-3 text-sm sm:grid-cols-2">
        {rows
          .filter((r) => r.value)
          .map((r) => (
            <div key={r.label}>
              <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{r.label}</dt>
              <dd className="mt-0.5 whitespace-pre-wrap text-slate-800">{r.value}</dd>
            </div>
          ))}
        {rows.every((r) => !r.value) && <p className="text-xs text-slate-500">No clinical details recorded.</p>}
      </dl>

      {consult.notes.length > 0 && (
        <div className="mt-3 border-t border-slate-100 pt-3">
          <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-500">Notes</p>
          <ul className="space-y-1.5">
            {consult.notes.map((n) => (
              <li key={n.id} className="rounded-lg bg-slate-50 px-3 py-2 text-xs">
                <p className="whitespace-pre-wrap text-slate-800">{n.content}</p>
                <p className="mt-1 text-[10px] text-slate-500">
                  {n.section} · {fmtDateTime(n.created_at)}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}

      {showNote && (
        <form onSubmit={addNote} className="mt-3 space-y-2 border-t border-slate-100 pt-3">
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add a clinical note to this consultation…" className="min-h-[70px]" />
          <div className="flex justify-end gap-2">
            <Button size="xs" variant="secondary" onClick={() => setShowNote(false)}>
              Cancel
            </Button>
            <Button size="xs" variant="teal" type="submit" loading={busy === "note"}>
              Save note
            </Button>
          </div>
        </form>
      )}

      {consult.prescriptions.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
          <span className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Prescriptions:</span>
          {consult.prescriptions.map((p) => (
            <Badge key={p.id} tone={statusTone(p.status)}>
              {p.prescription_code} · {titleCase(p.status)} (v{p.version})
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}
