"use client";

import { Activity as ActivityIcon, BarChart3, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiDelete, apiGet, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { BarChart } from "@/components/charts";
import type { Activity } from "@/lib/types";
import { fmtDateTime, localDatetimeToISO, titleCase } from "@/lib/format";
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
  StatCard,
  Textarea,
} from "@/components/ui";

const ACTIVITY_TYPES = [
  { value: "walking_minutes", label: "Walking", unit: "min" },
  { value: "exercise_minutes", label: "Exercise", unit: "min" },
  { value: "sleep_hours", label: "Sleep", unit: "h" },
  { value: "water_glasses", label: "Water intake", unit: "glasses" },
  { value: "weight_kg", label: "Weight", unit: "kg" },
  { value: "bp_systolic", label: "BP systolic", unit: "mmHg" },
  { value: "bp_diastolic", label: "BP diastolic", unit: "mmHg" },
  { value: "heart_rate", label: "Heart rate", unit: "bpm" },
  { value: "observation", label: "Observation (note)", unit: "" },
] as const;

const NUMERIC_TYPES = ACTIVITY_TYPES.filter((t) => t.value !== "observation");

interface SummaryBucket {
  key: string;
  label: string;
  totals: Record<string, number>;
  count: number;
}

interface SummaryData {
  period: string;
  buckets: SummaryBucket[];
  overall: Record<string, { total: number; count: number; unit: string | null; label: string }>;
  note: string;
}

function AddActivityModal({
  familyProfileId,
  onClose,
  onDone,
}: {
  familyProfileId: string;
  onClose: () => void;
  onDone: () => void;
}) {
  const [activityType, setActivityType] = useState<string>("walking_minutes");
  const [value, setValue] = useState("");
  const [note, setNote] = useState("");
  const [recordedAt, setRecordedAt] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typeMeta = ACTIVITY_TYPES.find((t) => t.value === activityType);
  const isObservation = activityType === "observation";

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const numeric = Number(value);
    if (!isObservation && (value.trim() === "" || Number.isNaN(numeric))) {
      setError("Please enter a numeric value.");
      return;
    }
    if (isObservation && !note.trim()) {
      setError("Please enter an observation note.");
      return;
    }
    setBusy(true);
    try {
      await apiPost("/api/patient/activities", {
        activity_type: activityType,
        value: isObservation ? undefined : numeric,
        note: note.trim() || undefined,
        recorded_at: recordedAt ? localDatetimeToISO(recordedAt) : undefined,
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
    <Modal open onClose={onClose} title="Log wellness activity">
      <form onSubmit={submit} className="space-y-3">
        {error && <Alert tone="error">{error}</Alert>}
        <Field label="Activity type" required>
          <Select value={activityType} onChange={(e) => setActivityType(e.target.value)}>
            {ACTIVITY_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        </Field>
        {!isObservation && (
          <Field label={`Value (${typeMeta?.unit || ""})`} required>
            <Input type="number" step="any" value={value} onChange={(e) => setValue(e.target.value)} placeholder="e.g. 30" />
          </Field>
        )}
        <Field label={isObservation ? "Observation note" : "Note (optional)"} required={isObservation}>
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder={isObservation ? "e.g. Mild headache in the evening" : "Optional context"} className="min-h-[70px]" />
        </Field>
        <Field label="When (optional)" hint="Leave empty to record now. Future times are not allowed.">
          <Input type="datetime-local" value={recordedAt} onChange={(e) => setRecordedAt(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="teal" type="submit" loading={busy}>
            <Plus className="h-4 w-4" /> Save entry
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export default function ActivitiesPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [items, setItems] = useState<Activity[]>([]);
  const [listNote, setListNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filterType, setFilterType] = useState("");
  const [showAdd, setShowAdd] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [period, setPeriod] = useState<"daily" | "weekly" | "monthly">("daily");
  const [summary, setSummary] = useState<SummaryData | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(true);
  const [chartType, setChartType] = useState("walking_minutes");

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: Activity[]; note?: string }>(
        `/api/patient/activities${qs({ family_profile_id: family || undefined, activity_type: filterType || undefined })}`
      );
      setItems(data.items);
      setListNote(data.note || null);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family, filterType]);

  const loadSummary = useCallback(async () => {
    setSummaryLoading(true);
    setSummaryError(null);
    try {
      const data = await apiGet<SummaryData>(
        `/api/patient/activities/summary${qs({ period, family_profile_id: family || undefined })}`
      );
      setSummary(data);
    } catch (e) {
      setSummaryError(errMsg(e));
    } finally {
      setSummaryLoading(false);
    }
  }, [period, family]);

  useEffect(() => {
    loadList();
  }, [loadList]);
  useEffect(() => {
    loadSummary();
  }, [loadSummary]);

  async function remove(id: string) {
    if (!window.confirm("Delete this wellness entry?")) return;
    setBusyId(id);
    setError(null);
    try {
      await apiDelete(`/api/patient/activities/${id}`);
      await Promise.all([loadList(), loadSummary()]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusyId(null);
    }
  }

  const chartUnit = useMemo(() => NUMERIC_TYPES.find((t) => t.value === chartType)?.unit || null, [chartType]);
  const bars = useMemo(() => {
    if (!summary) return [];
    return summary.buckets.map((b) => ({
      label: period === "monthly" ? b.label : b.key.length >= 10 ? b.key.slice(5) : b.label,
      value: b.totals[chartType] ?? 0,
    }));
  }, [summary, chartType, period]);

  const overallEntries = summary ? Object.entries(summary.overall) : [];

  return (
    <div>
      <PageHeader
        title="Wellness activities"
        subtitle="Self-reported lifestyle and vitals such as walking, sleep, water, weight and blood pressure. This information is kept separate from clinician-confirmed medical records and is not clinically verified."
        actions={
          <Button variant="teal" onClick={() => setShowAdd(true)}>
            <Plus className="h-4 w-4" /> Log activity
          </Button>
        }
      />

      <div className="mb-4">
        <FamilySelect members={members} value={family} onChange={setFamily} />
      </div>

      <ErrorNote message={error} onRetry={loadList} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <div className="min-w-0 lg:col-span-3">
          <Card
            title={
              <span className="flex items-center gap-2">
                <BarChart3 className="h-4 w-4 text-teal-600" /> Activity summary
              </span>
            }
            subtitle="Charts show zeros honestly where nothing was logged."
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <Select value={chartType} onChange={(e) => setChartType(e.target.value)} className="w-40" aria-label="Chart activity">
                  {NUMERIC_TYPES.map((t) => (
                    <option key={t.value} value={t.value}>
                      {t.label}
                    </option>
                  ))}
                </Select>
                <div className="flex rounded-lg border border-slate-200 bg-white p-0.5">
                  {(["daily", "weekly", "monthly"] as const).map((p) => (
                    <button
                      key={p}
                      onClick={() => setPeriod(p)}
                      className={`tap-target justify-center rounded-md px-2.5 py-1 text-xs font-medium capitalize transition ${
                        period === p ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100"
                      }`}
                    >
                      {p}
                    </button>
                  ))}
                </div>
              </div>
            }
          >
            <ErrorNote message={summaryError} onRetry={loadSummary} />
            {summaryLoading ? (
              <Spinner label="Loading summary…" />
            ) : summary ? (
              <>
                <BarChart bars={bars} unit={chartUnit} />
                <p className="mt-2 text-[11px] text-slate-500">{summary.note}</p>
                {overallEntries.length > 0 && (
                  <div className="mt-4 border-t border-slate-100 pt-3">
                    <p className="mb-2 text-xs font-semibold text-navy-900">Totals in this period</p>
                    <div className="flex flex-wrap gap-2">
                      {overallEntries.map(([type, o]) => (
                        <div key={type} className="rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2">
                          <p className="text-[10px] uppercase tracking-wide text-slate-500">{o.label || titleCase(type)}</p>
                          <p className="text-sm font-semibold text-navy-900">
                            {type === "observation" ? `${o.count} note(s)` : `${o.total} ${o.unit || ""}`}
                            {type !== "observation" && <span className="text-xs font-normal text-slate-500"> / {o.count} entr{o.count === 1 ? "y" : "ies"}</span>}
                          </p>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : null}
          </Card>
        </div>

        <div className="min-w-0 space-y-4 lg:col-span-2">
          <Card title="At a glance">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <StatCard label="Total entries" value={summary ? summary.buckets.reduce((n, b) => n + b.count, 0) : "—"} tone="navy" icon={<ActivityIcon className="h-5 w-5" />} />
              <StatCard label="Activity types" value={overallEntries.length} tone="teal" />
            </div>
          </Card>
          <Alert tone="warn">
            Wellness entries are self-reported. They never modify verified prescriptions, lab results or clinician records, and should not
            replace advice from your doctor.
          </Alert>
        </div>
      </div>

      <Card
        className="mt-6"
        title="History"
        actions={
          <Select value={filterType} onChange={(e) => setFilterType(e.target.value)} className="w-44" aria-label="Filter by type">
            <option value="">All activity types</option>
            {ACTIVITY_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </Select>
        }
        padded={false}
      >
        {loading ? (
          <Spinner label="Loading entries…" />
        ) : items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={<ActivityIcon className="h-8 w-8" />}
              title="No wellness entries yet"
              message="Log walking minutes, sleep hours, water intake, weight or blood pressure to see simple trend summaries."
              action={
                <Button variant="teal" onClick={() => setShowAdd(true)}>
                  <Plus className="h-4 w-4" /> Log activity
                </Button>
              }
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Activity</th>
                    <th>Value</th>
                    <th>Note</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {items.map((a) => (
                    <tr key={a.id}>
                      <td className="whitespace-nowrap">{fmtDateTime(a.recorded_at)}</td>
                      <td>
                        <Badge tone={a.activity_type === "observation" ? "amber" : "teal"}>{a.label}</Badge>
                      </td>
                      <td className="whitespace-nowrap font-medium">
                        {a.value != null ? `${a.value} ${a.unit || ""}` : <span className="text-slate-500">—</span>}
                      </td>
                      <td className="max-w-xs text-xs text-slate-600">{a.note || "—"}</td>
                      <td>
                        <Button size="xs" variant="ghost" loading={busyId === a.id} onClick={() => remove(a.id)} title="Delete entry">
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {listNote && <p className="border-t border-slate-100 px-4 py-3 text-[11px] text-slate-500 sm:px-6">{listNote}</p>}
          </>
        )}
      </Card>

      {showAdd && (
        <AddActivityModal
          familyProfileId={family}
          onClose={() => setShowAdd(false)}
          onDone={() => {
            setShowAdd(false);
            loadList();
            loadSummary();
          }}
        />
      )}
    </div>
  );
}
