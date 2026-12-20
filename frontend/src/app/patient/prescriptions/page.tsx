"use client";

import { CalendarPlus, CheckCircle2, Download, ExternalLink, Eye, FileText, Pill, Plus } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, apiPost, errMsg } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { Prescription } from "@/lib/types";
import { MED_SLOTS, fmtDate, fmtDateTime, slotTime, statusTone, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, Checkbox, EmptyState, ErrorNote, Field, Input, Modal, PageHeader, Spinner } from "@/components/ui";

interface SlotRow {
  include: boolean;
  slots: Record<string, boolean>;
  times: Record<string, string>;
}

function PrescriptionDetail({ rx, onClose, onCreateSchedule }: { rx: Prescription; onClose: () => void; onCreateSchedule: (rx: Prescription) => void }) {
  const canSchedule = ["verified", "signed"].includes(rx.status) && rx.items.length > 0;
  return (
    <Modal open onClose={onClose} title={`Prescription ${rx.prescription_code}`} wide>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone={statusTone(rx.status)}>{titleCase(rx.status)}</Badge>
          <Badge tone={rx.created_by_role === "doctor" ? "teal" : "navy"}>
            {rx.created_by_role === "doctor" ? "Doctor-issued" : "Patient-verified from uploaded document"}
          </Badge>
          <Badge tone="slate">Version {rx.version}</Badge>
          {rx.status === "revised" && <Badge tone="amber">Superseded by a newer version</Badge>}
        </div>
        <div className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <p><span className="text-slate-500">Doctor:</span> <span className="font-medium">{rx.doctor_name || "Not recorded"}</span></p>
          <p><span className="text-slate-500">PMDC:</span> {rx.doctor_pmdc || "—"}</p>
          <p><span className="text-slate-500">Patient:</span> {rx.patient_name || "—"}</p>
          <p><span className="text-slate-500">Prescription date:</span> {fmtDate(rx.prescription_date)}</p>
          <p><span className="text-slate-500">Follow-up date:</span> {fmtDate(rx.follow_up_date)}</p>
          {rx.signed_at && (
            <p><span className="text-slate-500">Signed:</span> {rx.signature_name} · {fmtDateTime(rx.signed_at)}</p>
          )}
        </div>
        {rx.notes && (
          <div className="rounded-lg bg-slate-50 px-3.5 py-2.5 text-sm">
            <span className="text-xs font-medium uppercase tracking-wide text-slate-500">Notes / advice</span>
            <p className="mt-0.5 whitespace-pre-wrap">{rx.notes}</p>
          </div>
        )}
        <div className="overflow-x-auto rounded-lg border border-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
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
              {rx.items.map((i) => (
                <tr key={i.id}>
                  <td className="font-medium">{i.medicine_name}</td>
                  <td>{i.strength || "—"}</td>
                  <td>{i.dose || "—"}</td>
                  <td>{i.frequency || "—"}</td>
                  <td>{i.duration || "—"}</td>
                  <td>{i.route || "—"}</td>
                  <td>{i.special_instructions || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-2">
            <a
              href={`/api/prescriptions/${rx.id}/pdf`}
              target="_blank"
              rel="noreferrer"
              className="btn-base border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" /> {rx.created_by_role === "doctor" ? "View prescription PDF" : "Download PDF"}
            </a>
            {rx.record_id && (
              <Link href={`/patient/records/${rx.record_id}`} className="btn-base border border-slate-300 bg-white px-3 py-1.5 text-xs text-navy-900 hover:bg-slate-50">
                <FileText className="h-3.5 w-3.5" /> Source record
              </Link>
            )}
          </div>
          {canSchedule && (
            <Button variant="teal" onClick={() => onCreateSchedule(rx)}>
              <CalendarPlus className="h-4 w-4" /> Confirm instructions &amp; create schedule
            </Button>
          )}
        </div>
        {rx.status === "revised" && (
          <p className="text-xs text-slate-500">This version was replaced by a newer prescription from your doctor. It is kept for history.</p>
        )}
      </div>
    </Modal>
  );
}

function ScheduleModal({ rx, onClose, onDone }: { rx: Prescription; onClose: () => void; onDone: () => void }) {
  const [rows, setRows] = useState<Record<string, SlotRow>>(() => {
    const init: Record<string, SlotRow> = {};
    for (const item of rx.items) {
      init[item.id] = {
        include: true,
        slots: {},
        times: Object.fromEntries(MED_SLOTS.map((s) => [s, slotTime(s)])),
      };
    }
    return init;
  });
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  function update(id: string, patch: Partial<SlotRow>) {
    setRows((prev) => ({ ...prev, [id]: { ...prev[id], ...patch } }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const items = rx.items
      .filter((i) => rows[i.id]?.include)
      .map((i) => {
        const r = rows[i.id];
        const schedules = MED_SLOTS.filter((s) => r.slots[s]).map((s) => ({ slot: s, time: r.times[s] || null }));
        return { prescription_item_id: i.id, medicine_name: i.medicine_name, schedules };
      });
    if (items.length === 0) {
      setError("Select at least one medicine to add to your medication schedule.");
      return;
    }
    const missing = items.find((it) => it.schedules.length === 0);
    if (missing) {
      setError(`Choose at least one time slot for ${missing.medicine_name}. Schedules are never assumed automatically.`);
      return;
    }
    if (!confirm) {
      setError("Please confirm that you have reviewed the verified medicine instructions.");
      return;
    }
    setBusy(true);
    try {
      await apiPost(`/api/medications/from-prescription/${rx.id}`, {
        items: items.map(({ prescription_item_id, schedules }) => ({ prescription_item_id, schedules })),
        confirm_verified_instructions: true,
      });
      setDone(true);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  if (done) {
    return (
      <Modal open onClose={onDone} title="Medication schedule created">
        <div className="space-y-3 text-sm">
          <p className="flex items-center gap-2 font-medium text-emerald-700">
            <CheckCircle2 className="h-5 w-5" /> Your schedule is now active.
          </p>
          <p className="text-slate-600">
            Doses appear on your dashboard under “Today&apos;s medication schedule”. You can pause, complete or archive each medication
            under Medications.
          </p>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={onDone}>
              Close
            </Button>
            <Link href="/patient/medications" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
              <Pill className="h-4 w-4" /> Go to Medications
            </Link>
          </div>
        </div>
      </Modal>
    );
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Create medication schedule from verified prescription"
      wide
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="teal" loading={busy} onClick={submit}>
            <CalendarPlus className="h-4 w-4" /> Create schedule
          </Button>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <Alert tone="info">
          Only the medicines and time slots you confirm here become reminders. Times are never filled in automatically — adjust them to
          match the doctor&apos;s instructions.
        </Alert>
        {rx.items.map((item) => {
          const r = rows[item.id];
          return (
            <div key={item.id} className={`rounded-xl border p-3.5 ${r.include ? "border-slate-200 bg-white" : "border-slate-100 bg-slate-50 opacity-60"}`}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <Checkbox
                  checked={r.include}
                  onChange={(v) => update(item.id, { include: v })}
                  label={
                    <span>
                      <span className="font-semibold text-navy-900">
                        {item.medicine_name} {item.strength || ""}
                      </span>
                      <span className="block text-xs text-slate-500">
                        Verified instructions: {[item.dose, item.frequency, item.duration, item.route, item.special_instructions].filter(Boolean).join(" · ") || "dose details not stated"}
                      </span>
                    </span>
                  }
                />
              </div>
              {r.include && (
                <div className="mt-3 border-t border-slate-100 pt-3">
                  <p className="mb-1.5 text-xs font-medium text-slate-600">Reminder slots (choose at least one)</p>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {MED_SLOTS.map((slot) => (
                      <div key={slot} className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 ${r.slots[slot] ? "border-teal-300 bg-teal-50/50" : "border-slate-200"}`}>
                        <Checkbox
                          checked={!!r.slots[slot]}
                          onChange={(v) => update(item.id, { slots: { ...r.slots, [slot]: v } })}
                          label={<span className="text-xs font-medium capitalize">{slot}</span>}
                        />
                        <input
                          type="time"
                          value={r.times[slot]}
                          disabled={!r.slots[slot]}
                          onChange={(e) => update(item.id, { times: { ...r.times, [slot]: e.target.value } })}
                          className="ml-auto w-[104px] rounded-md border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100 disabled:text-slate-400"
                        />
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          );
        })}
        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
          <Checkbox
            checked={confirm}
            onChange={setConfirm}
            label={
              <span className="text-xs leading-relaxed text-slate-700">
                I have reviewed these verified medicine instructions and confirm I want to create reminders with the slots and times
                selected above.
              </span>
            }
          />
        </div>
      </form>
    </Modal>
  );
}

function PrescriptionsInner() {
  const sp = useSearchParams();
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [items, setItems] = useState<Prescription[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(sp.get("id"));
  const [schedRx, setSchedRx] = useState<Prescription | null>(null);
  const [createdNotice, setCreatedNotice] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: Prescription[] }>(`/api/patient/prescriptions${family ? `?family_profile_id=${family}` : ""}`);
      setItems(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family]);

  useEffect(() => {
    load();
  }, [load]);

  const selected = useMemo(() => items.find((p) => p.id === selectedId) || null, [items, selectedId]);

  return (
    <div>
      <PageHeader
        title="Prescriptions"
        subtitle="Prescriptions you verified from uploaded documents, plus those electronically signed by doctors on MediFact AI. Only verified or signed prescriptions can create medication schedules."
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
        <Link href="/patient/records/upload" className="tap-target text-xs font-medium text-teal-700 hover:underline">
          + Upload a prescription to verify
        </Link>
      </div>

      {createdNotice && (
        <Alert tone="success" className="mb-4">
          Medication schedule created.{" "}
          <Link href="/patient/medications" className="tap-target font-semibold underline underline-offset-2">
            Open Medications
          </Link>
        </Alert>
      )}
      <ErrorNote message={error} onRetry={load} />

      {loading ? (
        <Spinner label="Loading prescriptions…" />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Pill className="h-8 w-8" />}
            title="No prescriptions yet"
            message="Upload a prescription photo or PDF. MediFact will extract the medicines as a proposal, and you confirm the details on the record page."
            action={
              <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                Upload prescription
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-3">
          {items.map((p) => (
            <Card key={p.id} className="transition hover:border-teal-200">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold text-navy-900">{p.prescription_code}</h3>
                    <Badge tone={statusTone(p.status)}>{titleCase(p.status)}</Badge>
                    {p.version > 1 && <Badge tone="slate">v{p.version}</Badge>}
                    {p.created_by_role === "doctor" && p.signed_at && (
                      <Badge tone="teal">Signed {fmtDate(p.signed_at)}</Badge>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500">
                    {p.doctor_name || "Doctor not recorded"} · {fmtDate(p.prescription_date)}
                    {p.signed_at ? ` · signed by ${p.signature_name}` : ""}
                  </p>
                  <p className="mt-2 text-sm text-slate-700">
                    {p.items.map((i) => `${i.medicine_name}${i.strength ? ` ${i.strength}` : ""}${i.frequency ? ` (${i.frequency})` : ""}`).join(" · ") || "No medicines"}
                  </p>
                  {p.notes && <p className="mt-1 line-clamp-2 text-xs text-slate-500">{p.notes}</p>}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="secondary" size="sm" onClick={() => setSelectedId(p.id)}>
                    <Eye className="h-3.5 w-3.5" /> View
                  </Button>
                  {["verified", "signed"].includes(p.status) && p.items.length > 0 && (
                    <Button variant="teal" size="sm" onClick={() => setSchedRx(p)}>
                      <CalendarPlus className="h-3.5 w-3.5" /> Create schedule
                    </Button>
                  )}
                  <a
                    href={`/api/prescriptions/${p.id}/pdf`}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50"
                    title="Open PDF"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </a>
                  {p.record_id && (
                    <Link href={`/patient/records/${p.record_id}`} className="btn-base px-2 py-1.5 text-slate-500 hover:bg-slate-100" title="Source record">
                      <ExternalLink className="h-3.5 w-3.5" />
                    </Link>
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {selected && (
        <PrescriptionDetail
          rx={selected}
          onClose={() => setSelectedId(null)}
          onCreateSchedule={(rx) => {
            setSelectedId(null);
            setSchedRx(rx);
          }}
        />
      )}
      {schedRx && (
        <ScheduleModal
          rx={schedRx}
          onClose={() => setSchedRx(null)}
          onDone={() => {
            setSchedRx(null);
            setCreatedNotice(true);
            load();
          }}
        />
      )}
    </div>
  );
}

export default function PrescriptionsPage() {
  return (
    <Suspense fallback={<Spinner label="Loading prescriptions…" />}>
      <PrescriptionsInner />
    </Suspense>
  );
}
