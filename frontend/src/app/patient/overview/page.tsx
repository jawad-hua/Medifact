"use client";

import {
  AlertTriangle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  ClipboardList,
  FileText,
  FlaskConical,
  HeartPulse,
  Pill,
  ShieldCheck,
  Sparkles,
  Upload,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errMsg } from "@/lib/api";
import type { Allergy, Condition, PatientProfile, TodayDose } from "@/lib/types";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { usePortal } from "@/components/Portal";
import { Alert, Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Spinner, StatCard } from "@/components/ui";

interface Dashboard {
  patient: PatientProfile | null;
  completion: { percent: number; checks: Record<string, boolean>; missing: string[] };
  stats: {
    total_records: number;
    verified_records: number;
    pending_review: number;
    active_prescriptions: number;
    active_medications: number;
    today_doses_total: number;
    today_doses_taken: number;
    upcoming_reminders: number;
    lab_reports: number;
    consultations: number;
    family_profiles: number;
    active_doctor_grants: number;
    unread_notifications: number;
  };
  today_schedule: TodayDose[];
  upcoming_reminders: TodayDose[];
  recent_labs: { id: string; record_id: string | null; lab_name: string | null; report_date: string | null; result_count: number; flagged_count: number }[];
  recent_visits: { id: string; consultation_date: string | null; doctor_name: string | null; chief_complaint: string | null; assessment: string | null }[];
  recent_records: { id: string; record_code: string; title: string; category: string; document_date: string | null; processing_status: string }[];
  activity_summary_7d: Record<string, { total: number; count: number; unit: string | null }>;
  appointments: { id: string; scheduled_at: string | null; reason: string | null; status: string }[];
  notifications: { id: string; title: string; body: string | null; created_at: string | null }[];
  today: string;
  conditions: Condition[];
  allergies: Allergy[];
}

const CUMULATIVE_ACTIVITIES = new Set(["walking_minutes", "exercise_minutes", "water_glasses"]);

export default function PatientOverviewPage() {
  const { me } = usePortal();
  const [data, setData] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const d = await apiGet<Dashboard>("/api/patient/dashboard");
      setData(d);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function markDose(dose: TodayDose, status: "taken" | "skipped" | "missed") {
    setBusyKey(`${dose.schedule_id}:${status}`);
    setError(null);
    try {
      await apiPost("/api/medications/adherence", {
        schedule_id: dose.schedule_id,
        dose_date: dose.dose_date,
        status,
      });
      await load();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusyKey(null);
    }
  }

  if (loading) return <Spinner label="Loading your dashboard…" />;
  if (!data) return <ErrorNote message={error || "Could not load dashboard"} onRetry={load} />;

  const { stats } = data;
  const name = data.patient?.full_name || me.name || "there";

  return (
    <div>
      <PageHeader
        title={`Welcome back, ${name.split(" ")[0]}`}
        subtitle={`Today is ${fmtDate(data.today)}. Everything below comes from records you uploaded or verified.`}
        actions={
          <>
            <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
              <Upload className="h-4 w-4" /> Upload document
            </Link>
            <Link href="/patient/assistant" className="btn-base border border-slate-300 bg-white px-4 py-2 text-navy-900 hover:bg-slate-50">
              <Sparkles className="h-4 w-4" /> Ask assistant
            </Link>
          </>
        }
      />

      <ErrorNote message={error} onRetry={load} />

      {data.completion.percent < 100 && (
        <Alert tone="info" className="mb-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              Your profile is <strong>{data.completion.percent}% complete</strong>. Missing:{" "}
              {data.completion.missing.map((m) => titleCase(m)).join(", ")}.
            </span>
            <Link href="/patient/settings" className="tap-target font-semibold text-teal-700 underline underline-offset-2">
              Complete profile
            </Link>
          </div>
        </Alert>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Total records" value={stats.total_records} hint={`${stats.verified_records} verified`} icon={<FileText className="h-5 w-5" />} tone="navy" />
        <StatCard
          label="Awaiting verification"
          value={stats.pending_review}
          hint={stats.pending_review ? "Review extracted data" : "Nothing pending"}
          icon={<AlertTriangle className="h-5 w-5" />}
          tone={stats.pending_review ? "amber" : "green"}
        />
        <StatCard
          label="Today's doses"
          value={`${stats.today_doses_taken}/${stats.today_doses_total}`}
          hint={stats.today_doses_total ? "Taken / scheduled today" : "No medication scheduled today"}
          icon={<Pill className="h-5 w-5" />}
        />
        <StatCard
          label="Active doctor grants"
          value={stats.active_doctor_grants}
          hint="Consent you can revoke anytime"
          icon={<ShieldCheck className="h-5 w-5" />}
          tone="teal"
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card
          className="lg:col-span-2"
          title={
            <span className="flex items-center gap-2">
              <HeartPulse className="h-4 w-4 text-teal-600" /> Today&apos;s medication schedule
            </span>
          }
          subtitle={`Only schedules you explicitly confirmed appear here (${data.today})`}
          actions={
            <Link href="/patient/medications" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              Manage medications
            </Link>
          }
        >
          {data.today_schedule.length === 0 ? (
            <EmptyState
              icon={<Pill className="h-7 w-7" />}
              title="No doses scheduled for today"
              message="Create a schedule from a verified prescription, or add a medication manually with explicit times."
              action={
                <Link href="/patient/medications" className="btn-base bg-navy-900 px-3 py-1.5 text-white hover:bg-navy-800">
                  Go to medications
                </Link>
              }
            />
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.today_schedule.map((d) => (
                <li key={`${d.schedule_id}-${d.dose_date}`} className="flex flex-wrap items-center gap-3 py-2.5 first:pt-0 last:pb-0">
                  <div className="w-14 shrink-0 text-center">
                    <p className="text-sm font-semibold text-navy-900">{d.time ? d.time.slice(0, 5) : "—"}</p>
                    <p className="text-[10px] uppercase tracking-wide text-slate-500">{d.slot}</p>
                  </div>
                  <div className="min-w-[10rem] flex-1">
                    <p className="truncate text-sm font-medium text-navy-900" title={`${d.medicine_name} ${d.strength || ""}`.trim()}>
                      {d.medicine_name} {d.strength ? <span className="font-normal text-slate-600">{d.strength}</span> : null}
                    </p>
                    <p className="truncate text-xs text-slate-500">
                      {[d.dose, d.frequency, d.route].filter(Boolean).join(" · ") || "Dose details not recorded"}
                      {d.special_instructions ? ` · ${d.special_instructions}` : ""}
                    </p>
                  </div>
                  {d.status === "pending" ? (
                    <div className="flex w-full flex-wrap items-center gap-2 pl-[4.25rem] sm:w-auto sm:pl-0" role="group" aria-label={`Record dose: ${d.medicine_name}`}>
                      {d.is_overdue && <Badge tone="amber">Overdue</Badge>}
                      <Button
                        size="xs"
                        variant="teal"
                        loading={busyKey === `${d.schedule_id}:taken`}
                        onClick={() => markDose(d, "taken")}
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Taken
                      </Button>
                      <Button
                        size="xs"
                        variant="secondary"
                        loading={busyKey === `${d.schedule_id}:skipped`}
                        onClick={() => markDose(d, "skipped")}
                      >
                        Skip
                      </Button>
                      <Button
                        size="xs"
                        variant="ghost"
                        loading={busyKey === `${d.schedule_id}:missed`}
                        onClick={() => markDose(d, "missed")}
                      >
                        <XCircle className="h-3.5 w-3.5" /> Missed
                      </Button>
                    </div>
                  ) : (
                    <Badge tone={statusTone(d.status)}>
                      {titleCase(d.status)}
                      {d.taken_at ? ` · ${fmtDateTime(d.taken_at)}` : ""}
                    </Badge>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Profile snapshot" subtitle={data.patient?.patient_code ? `Patient code ${data.patient.patient_code}` : undefined}>
          <dl className="space-y-2 text-sm">
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Age / DOB</dt>
              <dd className="text-right font-medium">
                {data.patient?.date_of_birth ? fmtDate(data.patient.date_of_birth) : data.patient?.age_years != null ? `${data.patient.age_years} yrs` : "—"}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Blood group</dt>
              <dd className="font-medium">{data.patient?.blood_group || "Not recorded"}</dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Allergies</dt>
              <dd className="text-right">
                {data.allergies.length === 0 ? (
                  <span className="text-slate-500">None recorded</span>
                ) : (
                  <span className="flex flex-wrap justify-end gap-1">
                    {data.allergies.map((a) => (
                      <Badge key={a.id} tone="red">
                        {a.allergen}
                      </Badge>
                    ))}
                  </span>
                )}
              </dd>
            </div>
            <div className="flex justify-between gap-3">
              <dt className="text-slate-500">Conditions</dt>
              <dd className="text-right">
                {data.conditions.length === 0 ? (
                  <span className="text-slate-500">None recorded</span>
                ) : (
                  <span className="flex flex-wrap justify-end gap-1">
                    {data.conditions.map((c) => (
                      <Badge key={c.id} tone={c.source === "clinician_confirmed" ? "teal" : "slate"}>
                        {c.name}
                      </Badge>
                    ))}
                  </span>
                )}
              </dd>
            </div>
          </dl>
          <div className="mt-4 flex flex-wrap gap-2 border-t border-slate-100 pt-3 text-xs">
            <Link href="/patient/settings" className="tap-target font-medium text-teal-700 hover:underline">
              Edit profile
            </Link>
            <span className="text-slate-300">·</span>
            <Link href="/patient/settings" className="tap-target font-medium text-teal-700 hover:underline">
              Download summary PDF
            </Link>
          </div>
        </Card>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Recent records"
          actions={
            <Link href="/patient/records" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              View all <ArrowRight className="inline h-3 w-3" />
            </Link>
          }
        >
          {data.recent_records.length === 0 ? (
            <EmptyState
              icon={<FileText className="h-7 w-7" />}
              title="No records yet"
              message="Upload your first prescription or lab report and verify the extracted details."
              action={
                <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                  <Upload className="h-3.5 w-3.5" /> Upload document
                </Link>
              }
            />
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.recent_records.map((r) => (
                <li key={r.id}>
                  <Link href={`/patient/records/${r.id}`} className="flex items-center justify-between gap-3 py-2.5 transition hover:bg-slate-50/60">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-navy-900" title={r.title}>{r.title}</p>
                      <p className="text-xs text-slate-500">
                        {titleCase(r.category)} · {fmtDate(r.document_date)}
                      </p>
                    </div>
                    <Badge tone={statusTone(r.processing_status)} className="shrink-0 whitespace-nowrap">{titleCase(r.processing_status)}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <div className="min-w-0 space-y-6">
          <Card
            title="Recent lab reports"
            actions={
              <Link href="/patient/labs" className="tap-target text-xs font-medium text-teal-700 hover:underline">
                Labs &amp; trends
              </Link>
            }
          >
            {data.recent_labs.length === 0 ? (
              <p className="text-sm text-slate-500">No verified lab reports yet.</p>
            ) : (
              <ul className="space-y-2">
                {data.recent_labs.map((l) => (
                  <li key={l.id} className="flex items-center justify-between gap-3 rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <FlaskConical className="h-4 w-4 shrink-0 text-teal-600" />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-navy-900" title={l.lab_name || undefined}>{l.lab_name || "Laboratory report"}</p>
                        <p className="text-xs text-slate-500">
                          {fmtDate(l.report_date)} · {l.result_count} result(s)
                        </p>
                      </div>
                    </div>
                    {l.flagged_count > 0 ? <Badge tone="amber" className="shrink-0 whitespace-nowrap">{l.flagged_count} flagged</Badge> : <Badge tone="green" className="shrink-0 whitespace-nowrap">No flags</Badge>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card title="Upcoming appointments">
            {data.appointments.length === 0 ? (
              <p className="text-sm text-slate-500">No upcoming confirmed appointments.</p>
            ) : (
              <ul className="space-y-2">
                {data.appointments.map((a) => (
                  <li key={a.id} className="flex items-center justify-between gap-3 rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex items-center gap-2">
                      <CalendarClock className="h-4 w-4 text-teal-600" />
                      <div>
                        <p className="text-sm font-medium text-navy-900">{fmtDateTime(a.scheduled_at)}</p>
                        <p className="text-xs text-slate-500">{a.reason || "No reason recorded"}</p>
                      </div>
                    </div>
                    <Badge tone={statusTone(a.status)}>{titleCase(a.status)}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>

      {(data.recent_visits.length > 0 || Object.keys(data.activity_summary_7d).length > 0) && (
        <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
          {data.recent_visits.length > 0 && (
            <Card
              title="Recent consultations"
              actions={
                <Link href="/patient/timeline" className="tap-target text-xs font-medium text-teal-700 hover:underline">
                  Timeline
                </Link>
              }
            >
              <ul className="space-y-2">
                {data.recent_visits.map((v) => (
                  <li key={v.id} className="rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-medium text-navy-900">{v.doctor_name || "Clinician"}</p>
                      <span className="text-xs text-slate-500">{fmtDate(v.consultation_date)}</span>
                    </div>
                    <p className="mt-0.5 text-xs text-slate-600">{v.chief_complaint || v.assessment || "Consultation"}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {Object.keys(data.activity_summary_7d).length > 0 && (
            <Card
              title="Wellness this week"
              subtitle="Self-reported; kept separate from medical records"
              actions={
                <Link href="/patient/activities" className="tap-target text-xs font-medium text-teal-700 hover:underline">
                  Activities
                </Link>
              }
            >
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {Object.entries(data.activity_summary_7d).map(([type, s]) => {
                  // Measurements (BP, heart rate, weight, sleep) are averaged; counts (minutes, glasses) are totalled.
                  const cumulative = CUMULATIVE_ACTIVITIES.has(type);
                  const value = cumulative || !s.count ? s.total : Math.round((s.total / s.count) * 10) / 10;
                  return (
                    <div key={type} className="min-w-0 rounded-lg border border-slate-100 bg-slate-50/60 px-3 py-2">
                      <p className="truncate text-[11px] uppercase tracking-wide text-slate-500">{titleCase(type)}</p>
                      <p className="text-sm font-semibold text-navy-900">
                        {value} {s.unit || ""}{" "}
                        <span className="text-xs font-normal text-slate-500">
                          {cumulative ? "total" : "avg"} · {s.count} entr{s.count === 1 ? "y" : "ies"}
                        </span>
                      </p>
                    </div>
                  );
                })}
              </div>
            </Card>
          )}
        </div>
      )}

      {data.stats.pending_review > 0 && (
        <Alert tone="warn" className="mt-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <ClipboardList className="mr-1 inline h-4 w-4" />
              You have <strong>{data.stats.pending_review}</strong> uploaded record(s) awaiting your verification. Extracted content is not
              treated as confirmed until you review it.
            </span>
            <Link href="/patient/records?status=review" className="tap-target font-semibold underline underline-offset-2">
              Review now
            </Link>
          </div>
        </Alert>
      )}
    </div>
  );
}
