"use client";

import {
  Archive,
  CalendarDays,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CirclePause,
  CirclePlay,
  ClipboardCheck,
  Pill,
  Plus,
  RotateCcw,
  Trash2,
  XCircle,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiDelete, apiGet, apiPatch, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { Medication, TodayDose } from "@/lib/types";
import { MED_SLOTS, fmtDate, fmtDateTime, slotTime, statusTone, titleCase, todayISO } from "@/lib/format";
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
  Modal,
  PageHeader,
  Select,
  Spinner,
  StatCard,
  Textarea,
} from "@/components/ui";

type Tab = "today" | "all" | "adherence";

function shiftDate(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, (d || 1) + days);
  const mm = String(dt.getMonth() + 1).padStart(2, "0");
  const dd = String(dt.getDate()).padStart(2, "0");
  return `${dt.getFullYear()}-${mm}-${dd}`;
}

interface TodayData {
  date: string;
  items: TodayDose[];
  counts: Record<string, number>;
  note: string;
}

interface AdherenceRow {
  id: string;
  schedule_id: string;
  medication_id: string;
  medicine_name: string | null;
  dose_date: string;
  status: string;
  taken_at: string | null;
  note: string | null;
}

interface AdherenceData {
  items: AdherenceRow[];
  summary: {
    taken: number;
    missed: number;
    skipped: number;
    pending: number;
    recorded_doses: number;
    adherence_percent: number | null;
    note: string;
  };
}

function ManualMedicationModal({
  familyProfileId,
  onClose,
  onDone,
}: {
  familyProfileId: string;
  onClose: () => void;
  onDone: () => void;
}) {
  const [form, setForm] = useState({
    medicine_name: "",
    strength: "",
    dose: "",
    frequency: "",
    duration: "",
    route: "",
    special_instructions: "",
    start_date: todayISO(),
    end_date: "",
  });
  const [slots, setSlots] = useState<Record<string, boolean>>({});
  const [times, setTimes] = useState<Record<string, string>>(() => Object.fromEntries(MED_SLOTS.map((s) => [s, slotTime(s)])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function set<K extends keyof typeof form>(key: K, value: string) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!form.medicine_name.trim()) {
      setError("Medicine name is required.");
      return;
    }
    const schedules = MED_SLOTS.filter((s) => slots[s]).map((s) => ({ slot: s, time: times[s] || null }));
    if (schedules.length === 0) {
      setError("Choose at least one reminder slot. Times are never assumed automatically.");
      return;
    }
    setBusy(true);
    try {
      await apiPost("/api/medications/manual", {
        medicine_name: form.medicine_name.trim(),
        strength: form.strength.trim() || undefined,
        dose: form.dose.trim() || undefined,
        frequency: form.frequency.trim() || undefined,
        duration: form.duration.trim() || undefined,
        route: form.route.trim() || undefined,
        special_instructions: form.special_instructions.trim() || undefined,
        start_date: form.start_date || undefined,
        end_date: form.end_date || undefined,
        schedules,
        family_profile_id: familyProfileId || undefined,
      });
      onDone();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title="Add medication manually" wide>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Medicine name" required className="sm:col-span-2">
            <Input value={form.medicine_name} onChange={(e) => set("medicine_name", e.target.value)} placeholder="e.g. Panadol" />
          </Field>
          <Field label="Strength">
            <Input value={form.strength} onChange={(e) => set("strength", e.target.value)} placeholder="e.g. 500 mg" />
          </Field>
          <Field label="Dose">
            <Input value={form.dose} onChange={(e) => set("dose", e.target.value)} placeholder="e.g. 1 tablet" />
          </Field>
          <Field label="Frequency">
            <Input value={form.frequency} onChange={(e) => set("frequency", e.target.value)} placeholder="e.g. twice daily" />
          </Field>
          <Field label="Duration">
            <Input value={form.duration} onChange={(e) => set("duration", e.target.value)} placeholder="e.g. 5 days" />
          </Field>
          <Field label="Route">
            <Input value={form.route} onChange={(e) => set("route", e.target.value)} placeholder="e.g. oral" />
          </Field>
          <Field label="Start date">
            <Input type="date" value={form.start_date} onChange={(e) => set("start_date", e.target.value)} />
          </Field>
          <Field label="End date (optional)">
            <Input type="date" value={form.end_date} onChange={(e) => set("end_date", e.target.value)} />
          </Field>
          <Field label="Special instructions" className="sm:col-span-2">
            <Textarea value={form.special_instructions} onChange={(e) => set("special_instructions", e.target.value)} placeholder="e.g. after meals" className="min-h-[60px]" />
          </Field>
        </div>
        <div>
          <p className="mb-1.5 text-xs font-medium text-slate-600">
            Reminder slots <span className="text-rose-500">*</span>
          </p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {MED_SLOTS.map((slot) => (
              <div key={slot} className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 ${slots[slot] ? "border-teal-300 bg-teal-50/50" : "border-slate-200"}`}>
                <Checkbox checked={!!slots[slot]} onChange={(v) => setSlots((s) => ({ ...s, [slot]: v }))} label={<span className="text-xs font-medium capitalize">{slot}</span>} />
                <input
                  type="time"
                  value={times[slot]}
                  disabled={!slots[slot]}
                  onChange={(e) => setTimes((t) => ({ ...t, [slot]: e.target.value }))}
                  className="ml-auto w-[104px] rounded-md border border-slate-300 bg-white px-2 py-1 text-xs disabled:bg-slate-100 disabled:text-slate-400"
                />
              </div>
            ))}
          </div>
          <p className="mt-1.5 text-[11px] text-slate-500">Only the slots you tick will produce reminders. You can change or pause this medication later.</p>
        </div>
        <Alert tone="info">Manual entries are patient-reported and kept separate from verified prescription instructions.</Alert>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="teal" type="submit" loading={busy}>
            <Plus className="h-4 w-4" /> Add medication
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export type MedTab = "today" | "all" | "adherence";

export default function MedicationsWorkspace({ initialTab = "all", title = "My medications" }: { initialTab?: MedTab; title?: string }) {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [tab, setTab] = useState<Tab>(initialTab);
  const [error, setError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const [date, setDate] = useState(todayISO());
  const [today, setToday] = useState<TodayData | null>(null);
  const [todayLoading, setTodayLoading] = useState(true);

  const [meds, setMeds] = useState<Medication[]>([]);
  const [medsLoading, setMedsLoading] = useState(true);
  const [showAdd, setShowAdd] = useState(false);

  const [adh, setAdh] = useState<AdherenceData | null>(null);
  const [adhLoading, setAdhLoading] = useState(true);

  const loadToday = useCallback(async () => {
    setTodayLoading(true);
    setError(null);
    try {
      const data = await apiGet<TodayData>(`/api/medications/today${qs({ date, family_profile_id: family || undefined })}`);
      setToday(data);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setTodayLoading(false);
    }
  }, [date, family]);

  const loadMeds = useCallback(async () => {
    setMedsLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: Medication[] }>(`/api/medications${qs({ family_profile_id: family || undefined })}`);
      setMeds(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setMedsLoading(false);
    }
  }, [family]);

  const loadAdh = useCallback(async () => {
    setAdhLoading(true);
    setError(null);
    try {
      const data = await apiGet<AdherenceData>(`/api/medications/adherence${qs({ family_profile_id: family || undefined })}`);
      setAdh(data);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setAdhLoading(false);
    }
  }, [family]);

  useEffect(() => {
    loadToday();
  }, [loadToday]);
  useEffect(() => {
    loadMeds();
  }, [loadMeds]);
  useEffect(() => {
    loadAdh();
  }, [loadAdh]);

  async function markDose(dose: TodayDose, status: "taken" | "missed" | "skipped" | "pending") {
    setBusyKey(`${dose.schedule_id}:${status}`);
    setError(null);
    try {
      await apiPost("/api/medications/adherence", { schedule_id: dose.schedule_id, dose_date: dose.dose_date, status });
      await Promise.all([loadToday(), loadAdh()]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusyKey(null);
    }
  }

  async function changeStatus(med: Medication, status: "active" | "paused" | "completed" | "archived") {
    setBusyKey(`${med.id}:${status}`);
    setError(null);
    try {
      await apiPatch(`/api/medications/${med.id}/status`, { status });
      await Promise.all([loadMeds(), loadToday()]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusyKey(null);
    }
  }

  async function removeMed(med: Medication) {
    if (!window.confirm(`Delete the manual medication "${med.medicine_name}" and its adherence history?`)) return;
    setBusyKey(`${med.id}:delete`);
    setError(null);
    try {
      await apiDelete(`/api/medications/${med.id}`);
      await Promise.all([loadMeds(), loadToday(), loadAdh()]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusyKey(null);
    }
  }

  const tabs = useMemo(
    () =>
      [
        { key: "today" as Tab, label: "Today's schedule" },
        { key: "all" as Tab, label: "All medications" },
        { key: "adherence" as Tab, label: "Adherence history" },
      ],
    []
  );

  const todayCounts = today?.counts || {};

  return (
    <div>
      <PageHeader
        title={title}
        subtitle="Reminders are only created from verified prescription instructions you confirm, or from medications you add manually. Times are never assumed automatically."
        actions={
          <Button variant="teal" onClick={() => setShowAdd(true)}>
            <Plus className="h-4 w-4" /> Add medication manually
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
        <div className="flex rounded-lg border border-slate-200 bg-white p-0.5">
          {tabs.map((t) => (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={`rounded-md px-3 py-1.5 text-xs font-medium transition ${
                tab === t.key ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      <ErrorNote message={error} onRetry={() => (tab === "today" ? loadToday() : tab === "all" ? loadMeds() : loadAdh())} />

      {tab === "today" && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            <Button variant="secondary" size="sm" onClick={() => setDate((d) => shiftDate(d, -1))} aria-label="Previous day">
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <div className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-navy-900">
              <CalendarDays className="h-4 w-4 text-teal-600" />
              {fmtDate(date)}
            </div>
            <Button variant="secondary" size="sm" onClick={() => setDate((d) => shiftDate(d, 1))} aria-label="Next day">
              <ChevronRight className="h-4 w-4" />
            </Button>
            {date !== todayISO() && (
              <Button variant="ghost" size="sm" onClick={() => setDate(todayISO())}>
                Back to today
              </Button>
            )}
          </div>

          <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Taken" value={todayCounts.taken || 0} tone="green" icon={<CheckCircle2 className="h-5 w-5" />} />
            <StatCard label="Pending" value={todayCounts.pending || 0} tone="teal" icon={<Pill className="h-5 w-5" />} />
            <StatCard label="Skipped" value={todayCounts.skipped || 0} tone="amber" icon={<CirclePause className="h-5 w-5" />} />
            <StatCard label="Missed" value={todayCounts.missed || 0} tone="red" icon={<XCircle className="h-5 w-5" />} />
          </div>

          <Card title={`Doses for ${fmtDate(date)}`} subtitle={today?.note}>
            {todayLoading ? (
              <Spinner label="Loading scheduleâ€¦" />
            ) : !today || today.items.length === 0 ? (
              <EmptyState
                icon={<Pill className="h-8 w-8" />}
                title="No doses scheduled for this day"
                message="Create a schedule from a verified prescription under Prescriptions, or add a medication manually with explicit times."
              />
            ) : (
              <ul className="divide-y divide-slate-100">
                {today.items.map((d) => (
                  <li key={`${d.schedule_id}-${d.dose_date}`} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                    <div className="w-14 shrink-0 text-center">
                      <p className="text-sm font-semibold text-navy-900">{d.time ? d.time.slice(0, 5) : "â€”"}</p>
                      <p className="text-[10px] uppercase tracking-wide text-slate-500">{d.slot}</p>
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-navy-900">
                        {d.medicine_name} {d.strength ? <span className="font-normal text-slate-600">{d.strength}</span> : null}
                      </p>
                      <p className="truncate text-xs text-slate-500">
                        {[d.dose, d.frequency, d.route].filter(Boolean).join(" Â· ") || "Dose details not recorded"}
                        {d.special_instructions ? ` Â· ${d.special_instructions}` : ""}
                      </p>
                      <p className="mt-0.5 text-[10px] uppercase tracking-wide text-slate-500">
                        {d.source === "prescription_verified" ? "From verified prescription" : "Manual entry"}
                      </p>
                    </div>
                    {d.status === "pending" ? (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {d.is_overdue && <Badge tone="amber">Overdue</Badge>}
                        <Button size="xs" variant="teal" loading={busyKey === `${d.schedule_id}:taken`} onClick={() => markDose(d, "taken")}>
                          <CheckCircle2 className="h-3.5 w-3.5" /> Taken
                        </Button>
                        <Button size="xs" variant="secondary" loading={busyKey === `${d.schedule_id}:skipped`} onClick={() => markDose(d, "skipped")}>
                          Skip
                        </Button>
                        <Button size="xs" variant="ghost" loading={busyKey === `${d.schedule_id}:missed`} onClick={() => markDose(d, "missed")}>
                          <XCircle className="h-3.5 w-3.5" /> Missed
                        </Button>
                      </div>
                    ) : (
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge tone={statusTone(d.status)}>
                          {titleCase(d.status)}
                          {d.taken_at ? ` Â· ${fmtDateTime(d.taken_at)}` : ""}
                        </Badge>
                        {(d.status === "taken" || d.status === "missed" || d.status === "skipped") && (
                          <Button size="xs" variant="ghost" loading={busyKey === `${d.schedule_id}:pending`} onClick={() => markDose(d, "pending")}>
                            <RotateCcw className="h-3 w-3" /> Undo
                          </Button>
                        )}
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}

      {tab === "all" && (
        <>
          {medsLoading ? (
            <Spinner label="Loading medicationsâ€¦" />
          ) : meds.length === 0 ? (
            <Card>
              <EmptyState
                icon={<Pill className="h-8 w-8" />}
                title="No medications yet"
                message="Verify a prescription record and confirm its medicine instructions to create a schedule, or add a medication manually."
                action={
                  <Button variant="teal" onClick={() => setShowAdd(true)}>
                    <Plus className="h-4 w-4" /> Add medication manually
                  </Button>
                }
              />
            </Card>
          ) : (
            <div className="space-y-3">
              {meds.map((m) => (
                <Card key={m.id}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-navy-900">
                          {m.medicine_name} {m.strength ? <span className="font-normal text-slate-600">{m.strength}</span> : null}
                        </h3>
                        <Badge tone={statusTone(m.status)}>{titleCase(m.status)}</Badge>
                        <Badge tone={m.source === "manual" ? "slate" : "teal"}>
                          {m.source === "manual" ? "Manual entry" : "Verified prescription"}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {[m.dose, m.frequency, m.duration, m.route].filter(Boolean).join(" Â· ") || "Dose details not recorded"}
                      </p>
                      {m.special_instructions && <p className="mt-0.5 text-xs text-slate-600">Instructions: {m.special_instructions}</p>}
                      <div className="mt-2 flex flex-wrap items-center gap-1.5">
                        {m.schedules.length === 0 ? (
                          <span className="text-xs text-slate-500">No active schedule slots</span>
                        ) : (
                          m.schedules.map((s) => (
                            <Badge key={s.id || `${s.slot}-${s.time}`} tone="navy">
                              {titleCase(s.slot)}
                              {s.time ? ` Â· ${s.time.slice(0, 5)}` : ""}
                            </Badge>
                          ))
                        )}
                      </div>
                      <p className="mt-2 text-[11px] text-slate-500">
                        {m.start_date ? `From ${fmtDate(m.start_date)}` : "No start date"}
                        {m.end_date ? ` to ${fmtDate(m.end_date)}` : ""}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {m.status === "active" && (
                        <>
                          <Button size="xs" variant="secondary" loading={busyKey === `${m.id}:paused`} onClick={() => changeStatus(m, "paused")}>
                            <CirclePause className="h-3.5 w-3.5" /> Pause
                          </Button>
                          <Button size="xs" variant="secondary" loading={busyKey === `${m.id}:completed`} onClick={() => changeStatus(m, "completed")}>
                            <ClipboardCheck className="h-3.5 w-3.5" /> Complete
                          </Button>
                          <Button size="xs" variant="ghost" loading={busyKey === `${m.id}:archived`} onClick={() => changeStatus(m, "archived")}>
                            <Archive className="h-3.5 w-3.5" /> Archive
                          </Button>
                        </>
                      )}
                      {m.status === "paused" && (
                        <>
                          <Button size="xs" variant="teal" loading={busyKey === `${m.id}:active`} onClick={() => changeStatus(m, "active")}>
                            <CirclePlay className="h-3.5 w-3.5" /> Resume
                          </Button>
                          <Button size="xs" variant="secondary" loading={busyKey === `${m.id}:completed`} onClick={() => changeStatus(m, "completed")}>
                            <ClipboardCheck className="h-3.5 w-3.5" /> Complete
                          </Button>
                          <Button size="xs" variant="ghost" loading={busyKey === `${m.id}:archived`} onClick={() => changeStatus(m, "archived")}>
                            <Archive className="h-3.5 w-3.5" /> Archive
                          </Button>
                        </>
                      )}
                      {(m.status === "completed" || m.status === "archived") && (
                        <Button size="xs" variant="secondary" loading={busyKey === `${m.id}:active`} onClick={() => changeStatus(m, "active")}>
                          <CirclePlay className="h-3.5 w-3.5" /> Reactivate
                        </Button>
                      )}
                      {m.source === "manual" && (
                        <Button size="xs" variant="danger" loading={busyKey === `${m.id}:delete`} onClick={() => removeMed(m)}>
                          <Trash2 className="h-3.5 w-3.5" /> Delete
                        </Button>
                      )}
                    </div>
                  </div>
                </Card>
              ))}
              <p className="text-xs text-slate-600">
                Prescription-derived medications cannot be deleted; pause, complete or archive them instead so the verified instruction is preserved.
              </p>
            </div>
          )}
        </>
      )}

      {tab === "adherence" && (
        <>
          {adhLoading ? (
            <Spinner label="Loading adherence historyâ€¦" />
          ) : !adh ? (
            <EmptyState title="No adherence data" />
          ) : (
            <>
              <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                <StatCard
                  label="Adherence"
                  value={adh.summary.adherence_percent != null ? `${adh.summary.adherence_percent}%` : "â€”"}
                  hint={adh.summary.adherence_percent == null ? "No recorded doses yet" : "Taken / recorded doses"}
                  tone="teal"
                />
                <StatCard label="Taken" value={adh.summary.taken} tone="green" />
                <StatCard label="Missed" value={adh.summary.missed} tone="red" />
                <StatCard label="Skipped" value={adh.summary.skipped} tone="amber" />
                <StatCard label="Recorded" value={adh.summary.recorded_doses} tone="navy" />
              </div>
              <Alert tone="info" className="mb-4">
                {adh.summary.note}
              </Alert>
              <Card title="Recorded doses" padded={false}>
                {adh.items.length === 0 ? (
                  <div className="p-6">
                    <EmptyState title="No dose history yet" message="Doses you mark as taken, skipped or missed will appear here." />
                  </div>
                ) : (
                  <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Medicine</th>
                          <th>Status</th>
                          <th>Taken at</th>
                        </tr>
                      </thead>
                      <tbody>
                        {adh.items.map((r) => (
                          <tr key={r.id}>
                            <td className="whitespace-nowrap">{fmtDate(r.dose_date)}</td>
                            <td>{r.medicine_name || "â€”"}</td>
                            <td>
                              <Badge tone={statusTone(r.status)}>{titleCase(r.status)}</Badge>
                            </td>
                            <td className="whitespace-nowrap">{r.taken_at ? fmtDateTime(r.taken_at) : "â€”"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            </>
          )}
        </>
      )}

      {showAdd && (
        <ManualMedicationModal
          familyProfileId={family}
          onClose={() => setShowAdd(false)}
          onDone={() => {
            setShowAdd(false);
            setTab("all");
            loadMeds();
            loadToday();
          }}
        />
      )}
    </div>
  );
}
