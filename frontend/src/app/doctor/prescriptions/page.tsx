"use client";

import {
  ClipboardList,
  Download,
  Plus,
  Save,
  Search,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, apiPatch, apiPost, errMsg } from "@/lib/api";
import type { DoctorProfile, Prescription } from "@/lib/types";
import { fmtDate, fmtDateTime, statusTone, titleCase, todayISO } from "@/lib/format";
import { usePortal } from "@/components/Portal";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";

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

function rowsFromRx(rx: Prescription): RxRowForm[] {
  const rows = rx.items.map((i) => ({
    medicine_name: i.medicine_name || "",
    strength: i.strength || "",
    dose: i.dose || "",
    frequency: i.frequency || "",
    duration: i.duration || "",
    route: i.route || "",
    special_instructions: i.special_instructions || "",
  }));
  return rows.length > 0 ? rows : [emptyRxRow()];
}

function RxForm({
  rx,
  mode,
  onEdited,
  onRevised,
  onCancel,
}: {
  rx: Prescription;
  mode: "edit" | "revise";
  onEdited?: (rx: Prescription) => void;
  onRevised?: (rx: Prescription) => void;
  onCancel?: () => void;
}) {
  const [date, setDate] = useState(rx.prescription_date || todayISO());
  const [followUp, setFollowUp] = useState(rx.follow_up_date || "");
  const [notes, setNotes] = useState(rx.notes || "");
  const [rows, setRows] = useState<RxRowForm[]>(() => rowsFromRx(rx));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function updateRow(index: number, key: keyof RxRowForm, value: string) {
    setRows((rs) => rs.map((r, i) => (i === index ? { ...r, [key]: value } : r)));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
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
      setError("Add at least one medicine.");
      return;
    }
    const blank = cleaned.findIndex((r) => !r.medicine_name);
    if (blank !== -1) {
      setError(`Medicine #${blank + 1} is missing a medicine name. Remove the blank row or fill it in.`);
      return;
    }
    const payload = {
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
    };
    setSaving(true);
    try {
      if (mode === "edit") {
        const updated = await apiPatch<Prescription>(`/api/doctor/prescriptions/${rx.id}`, payload);
        onEdited?.(updated);
      } else {
        const created = await apiPost<Prescription>(`/api/doctor/prescriptions/${rx.id}/revise`, payload);
        onRevised?.(created);
      }
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      {mode === "edit" ? (
        <Alert tone="info">
          Editing a draft does not notify the patient. Sign the draft below when it is final. Drafts can be edited freely until signed.
        </Alert>
      ) : (
        <Alert tone="warn">
          Creating version {rx.version + 1} as a new draft. Version {rx.version} stays unchanged for now; once you sign the new draft it
          becomes the active prescription and this version is marked as revised.
        </Alert>
      )}
      {error && <Alert tone="error">{error}</Alert>}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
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

      <div className="flex flex-wrap justify-end gap-2">
        {onCancel && (
          <Button variant="secondary" type="button" onClick={onCancel} disabled={saving}>
            Cancel
          </Button>
        )}
        <Button variant="teal" type="submit" loading={saving}>
          {mode === "edit" ? <Save className="h-4 w-4" /> : <ClipboardList className="h-4 w-4" />}
          {mode === "edit" ? "Save draft changes" : "Create new draft version"}
        </Button>
      </div>
    </form>
  );
}

function SignCard({ rx, onSigned }: { rx: Prescription; onSigned: (rx: Prescription) => void }) {
  const { me } = usePortal();
  const profile = me.profile as DoctorProfile | null;
  const myName = (profile?.full_name || "").trim();
  const suggested = myName ? (myName.toLowerCase().startsWith("dr") ? myName : `Dr. ${myName}`) : "";
  const [sigName, setSigName] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function sign() {
    setError(null);
    if (!confirm) {
      setError("Please tick the confirmation checkbox before signing.");
      return;
    }
    if (sigName.trim().length < 2) {
      setError("Type your registered doctor name as your electronic signature.");
      return;
    }
    setBusy(true);
    try {
      const updated = await apiPost<Prescription>(`/api/doctor/prescriptions/${rx.id}/sign`, {
        signature_name: sigName.trim(),
        confirm: true,
      });
      onSigned(updated);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mt-6 rounded-xl border border-amber-200 bg-amber-50/60 p-4">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-navy-900">
        <ShieldCheck className="h-4 w-4 text-teal-600" /> Electronically sign this prescription
      </h3>
      <p className="mt-1 text-xs leading-relaxed text-amber-900">
        Signing finalizes the draft, creates a verified prescription record in the patient&apos;s medical records and notifies the patient.
        Signed prescriptions cannot be edited — create a new version instead.
      </p>
      <div className="mt-3">
        <Field
          label="Electronic signature — type your full registered name"
          required
          hint={suggested ? `Must match your profile name, e.g. "${suggested}".` : "Must match the name on your verified doctor profile."}
        >
          <Input
            value={sigName}
            onChange={(e) => setSigName(e.target.value)}
            placeholder={suggested || "Dr. …"}
            autoComplete="off"
          />
        </Field>
      </div>
      <Checkbox
        className="mt-3"
        checked={confirm}
        onChange={setConfirm}
        label={
          <span className="text-xs leading-relaxed text-slate-700">
            I have reviewed every medicine, dose and instruction, and I confirm this prescription is accurate and intended for this
            patient.
          </span>
        }
      />
      {error && (
        <Alert tone="error" className="mt-3">
          {error}
        </Alert>
      )}
      <div className="mt-3 flex justify-end">
        <Button variant="teal" loading={busy} onClick={sign}>
          <ShieldCheck className="h-4 w-4" /> Sign &amp; finalize prescription
        </Button>
      </div>
    </div>
  );
}

function DetailItem({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-800">{value || "—"}</dd>
    </div>
  );
}

function ReadOnlyRx({ rx, onRevise }: { rx: Prescription; onRevise: () => void }) {
  return (
    <div className="space-y-4">
      {rx.status === "revised" && (
        <Alert tone="info">
          This version has been superseded by a newer version of this prescription. It remains on file for history and audit.
        </Alert>
      )}
      {rx.status === "signed" && (
        <Alert tone="success">
          This prescription is signed and active. It is visible in the patient&apos;s verified medical records and can no longer be edited.
        </Alert>
      )}

      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <DetailItem label="Patient" value={rx.patient_label || rx.patient_name || "Patient"} />
        <DetailItem label="Prescription date" value={fmtDate(rx.prescription_date)} />
        <DetailItem label="Follow-up date" value={rx.follow_up_date ? fmtDate(rx.follow_up_date) : "—"} />
        <DetailItem label="Doctor" value={rx.doctor_name || "—"} />
        <DetailItem label="PMDC number" value={rx.doctor_pmdc || "—"} />
        <DetailItem label="Version" value={`v${rx.version}${rx.parent_prescription_id ? " · revision" : ""}`} />
        <DetailItem label="Signature" value={rx.signature_name || "—"} />
        <DetailItem label="Signed at" value={rx.signed_at ? fmtDateTime(rx.signed_at) : "—"} />
        <DetailItem label="Created" value={fmtDateTime(rx.created_at)} />
      </dl>

      <div>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Medicines</h3>
        <div className="overflow-x-auto rounded-lg border border-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-[11px] uppercase tracking-wide text-slate-500">
                <th className="px-3 py-2 font-medium">Medicine</th>
                <th className="px-3 py-2 font-medium">Strength</th>
                <th className="px-3 py-2 font-medium">Dose</th>
                <th className="px-3 py-2 font-medium">Frequency</th>
                <th className="px-3 py-2 font-medium">Duration</th>
                <th className="px-3 py-2 font-medium">Route</th>
                <th className="px-3 py-2 font-medium">Instructions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rx.items.map((i) => (
                <tr key={i.id}>
                  <td className="px-3 py-2 font-medium text-navy-900">{i.medicine_name}</td>
                  <td className="px-3 py-2">{i.strength || "—"}</td>
                  <td className="px-3 py-2">{i.dose || "—"}</td>
                  <td className="px-3 py-2">{i.frequency || "—"}</td>
                  <td className="px-3 py-2">{i.duration || "—"}</td>
                  <td className="px-3 py-2">{i.route || "—"}</td>
                  <td className="px-3 py-2">{i.special_instructions || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {rx.notes && (
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">Notes / advice</h3>
          <p className="whitespace-pre-wrap rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-800">{rx.notes}</p>
        </div>
      )}

      {rx.signature_name && (
        <div className="rounded-lg border border-slate-200 px-3.5 py-3 text-xs text-slate-600">
          <p className="flex items-center gap-1.5 font-medium text-navy-900">
            <ShieldCheck className="h-4 w-4 text-emerald-600" /> Electronically signed by {rx.signature_name}
            {rx.doctor_pmdc ? ` · PMDC ${rx.doctor_pmdc}` : ""}
          </p>
          {rx.signed_at && <p className="mt-0.5">Signed at {fmtDateTime(rx.signed_at)}</p>}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
        <p className="max-w-lg text-[11px] leading-relaxed text-slate-500">
          Revising creates a new draft version. The current signed version stays active and unchanged until the new draft is signed;
          signing the revision marks this version as revised.
        </p>
        <Button variant="teal" onClick={onRevise}>
          <ClipboardList className="h-4 w-4" /> Create new version (revise)
        </Button>
      </div>
    </div>
  );
}

function PrescriptionsPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const selectedId = searchParams.get("id") || "";

  const [list, setList] = useState<Prescription[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  const [detail, setDetail] = useState<Prescription | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [revising, setRevising] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setListError(null);
    try {
      const data = await apiGet<{ items: Prescription[] }>("/api/doctor/prescriptions");
      setList(data.items);
    } catch (e) {
      setListError(errMsg(e));
    } finally {
      setListLoading(false);
    }
  }, []);

  useEffect(() => {
    loadList();
  }, [loadList]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      setDetailLoading(false);
      setDetailError(null);
      return;
    }
    let cancelled = false;
    setDetailLoading(true);
    setDetailError(null);
    (async () => {
      try {
        const d = await apiGet<Prescription>(`/api/doctor/prescriptions/${selectedId}`);
        if (!cancelled) setDetail(d);
      } catch (e) {
        if (!cancelled) {
          setDetail(null);
          setDetailError(errMsg(e));
        }
      } finally {
        if (!cancelled) setDetailLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedId]);

  useEffect(() => {
    if (!selectedId || typeof window === "undefined" || window.innerWidth >= 1024) return;
    const frame = window.requestAnimationFrame(() => {
      document.getElementById("rx-detail-panel")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [selectedId]);

  const reloadDetail = useCallback(async (id: string) => {
    try {
      const d = await apiGet<Prescription>(`/api/doctor/prescriptions/${id}`);
      setDetail(d);
    } catch (e) {
      setDetailError(errMsg(e));
    }
  }, []);

  function selectRx(id: string) {
    setNotice(null);
    setRevising(false);
    setDetailError(null);
    router.replace(`/doctor/prescriptions?id=${id}`);
  }

  function closeDetail() {
    setNotice(null);
    setRevising(false);
    setDetailError(null);
    router.replace("/doctor/prescriptions");
  }

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return list.filter((p) => {
      if (statusFilter !== "all" && p.status !== statusFilter) return false;
      if (!needle) return true;
      const hay = `${p.prescription_code} ${p.patient_label || ""} ${p.patient_name || ""} ${p.items.map((i) => i.medicine_name).join(" ")}`.toLowerCase();
      return hay.includes(needle);
    });
  }, [list, q, statusFilter]);

  const rx = detail && detail.id === selectedId ? detail : null;
  const patientId = rx ? rx.patient_id || rx.owner_user_id : "";
  const patientHref = rx
    ? `/doctor/patients/${patientId}${rx.family_profile_id ? `?family_profile_id=${rx.family_profile_id}` : ""}`
    : "#";

  function handleEdited(updated: Prescription) {
    setNotice("Draft saved. The patient has not been notified.");
    setDetail((prev) =>
      prev && prev.id === updated.id
        ? { ...prev, ...updated, patient_id: prev.patient_id || updated.patient_id, patient_label: prev.patient_label || updated.patient_label }
        : updated
    );
    loadList();
  }

  function handleSigned(updated: Prescription) {
    setNotice("Prescription signed and finalized. It has been added to the patient's verified medical records and the patient has been notified.");
    setDetail((prev) =>
      prev && prev.id === updated.id
        ? { ...prev, ...updated, patient_id: prev.patient_id || updated.patient_id, patient_label: prev.patient_label || updated.patient_label }
        : updated
    );
    loadList();
  }

  function handleRevised(created: Prescription) {
    setRevising(false);
    setNotice(`New draft version ${created.version} created. Review it, edit if needed, then sign it.`);
    loadList();
    router.replace(`/doctor/prescriptions?id=${created.id}`);
  }

  return (
    <div>
      <PageHeader
        title="Prescriptions"
        subtitle="Create, review, electronically sign and revise prescriptions you issued. Drafts stay private until signed; every signed version is stored in the patient's verified medical records."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className={`min-w-0 lg:order-1 lg:col-span-1 ${selectedId ? "order-2" : "order-1"}`}>
          <Card title="My prescriptions" subtitle="Prescriptions you created, including drafts and revisions.">
            {listError && (
              <Alert tone="error" className="mb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>{listError}</span>
                  <button onClick={loadList} className="tap-target font-semibold underline underline-offset-2">
                    Retry
                  </button>
                </div>
              </Alert>
            )}
            <div className="mb-3 space-y-2">
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
                <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search code, patient or medicine…" className="pl-8" />
              </div>
              <Select aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="all">All statuses</option>
                <option value="draft">Drafts</option>
                <option value="signed">Signed</option>
                <option value="revised">Revised</option>
              </Select>
            </div>

            {listLoading ? (
              <Spinner label="Loading prescriptions…" />
            ) : filtered.length === 0 ? (
              <EmptyState
                icon={<ClipboardList className="h-7 w-7" />}
                title={list.length === 0 ? "No prescriptions yet" : "No prescriptions match your filters"}
                message={
                  list.length === 0
                    ? "Open an authorized patient from My Patients and use the Prescriptions tab to draft a prescription."
                    : "Try a different search or status filter."
                }
                action={
                  list.length === 0 ? (
                    <Link href="/doctor/patients" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                      Open a patient
                    </Link>
                  ) : undefined
                }
              />
            ) : (
              <ul className="space-y-2">
                {filtered.map((p) => (
                  <li key={p.id}>
                    <button
                      type="button"
                      onClick={() => selectRx(p.id)}
                      className={`block w-full rounded-xl border p-3 text-left transition ${
                        selectedId === p.id
                          ? "border-teal-400 bg-teal-50/50 ring-1 ring-teal-200"
                          : "border-slate-200 hover:border-teal-200 hover:bg-slate-50"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-navy-900">{p.prescription_code}</span>
                        <span className="flex items-center gap-1">
                          <Badge tone={statusTone(p.status)}>{titleCase(p.status)}</Badge>
                          {p.version > 1 && <Badge tone="slate">v{p.version}</Badge>}
                        </span>
                      </div>
                      <p className="mt-1 truncate text-xs font-medium text-slate-700">{p.patient_label || p.patient_name || "Patient"}</p>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {fmtDate(p.prescription_date)} · {p.items.length} medicine{p.items.length === 1 ? "" : "s"}
                      </p>
                      <p className="mt-0.5 truncate text-[11px] text-slate-500">{p.items.map((i) => i.medicine_name).join(", ") || "No medicines"}</p>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div
          id="rx-detail-panel"
          className={`min-w-0 scroll-mt-20 space-y-4 lg:order-2 lg:col-span-2 ${selectedId ? "order-1" : "order-2"}`}
        >
          {notice && <Alert tone="success">{notice}</Alert>}
          <ErrorNote message={detailError} onRetry={selectedId ? () => reloadDetail(selectedId) : undefined} />

          {!selectedId ? (
            <Card>
              <EmptyState
                icon={<ClipboardList className="h-8 w-8" />}
                title="Select a prescription"
                message="Choose a prescription from the list to review it, edit a draft, electronically sign it, or create a revised version."
              />
            </Card>
          ) : rx ? (
            <Card
              title={
                <span className="flex flex-wrap items-center gap-2">
                  {rx.prescription_code}
                  <Badge tone={statusTone(rx.status)}>{titleCase(rx.status)}</Badge>
                  {rx.version > 1 && <Badge tone="slate">Version {rx.version}</Badge>}
                </span>
              }
              subtitle={
                <span>
                  {rx.patient_label || rx.patient_name || "Patient"} · {fmtDate(rx.prescription_date)} ·{" "}
                  <Link href={patientHref} className="tap-target font-medium text-teal-700 hover:underline">
                    Open patient
                  </Link>
                </span>
              }
              actions={
                <>
                  <a
                    href={`/api/prescriptions/${rx.id}/pdf`}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50"
                  >
                    <Download className="h-3.5 w-3.5" /> PDF
                  </a>
                  <Button size="xs" variant="secondary" onClick={closeDetail}>
                    Close
                  </Button>
                </>
              }
            >
              {rx.status === "draft" && !revising ? (
                <>
                  <RxForm key={`${rx.id}-edit`} rx={rx} mode="edit" onEdited={handleEdited} />
                  <SignCard key={`${rx.id}-sign`} rx={rx} onSigned={handleSigned} />
                </>
              ) : revising ? (
                <RxForm
                  key={`${rx.id}-revise`}
                  rx={rx}
                  mode="revise"
                  onCancel={() => setRevising(false)}
                  onRevised={handleRevised}
                />
              ) : (
                <ReadOnlyRx rx={rx} onRevise={() => setRevising(true)} />
              )}
            </Card>
          ) : detailLoading ? (
            <Card>
              <Spinner label="Loading prescription…" />
            </Card>
          ) : null}
        </div>
      </div>
    </div>
  );
}

export default function DoctorPrescriptionsPage() {
  return (
    <Suspense fallback={<Spinner label="Loading prescriptions…" />}>
      <PrescriptionsPageInner />
    </Suspense>
  );
}
