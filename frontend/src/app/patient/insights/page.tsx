"use client";

import { AlertTriangle, FileText, Lightbulb, Pill } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { CATEGORY_LABELS, flagTone, fmtDate, titleCase } from "@/lib/format";
import { Alert, Badge, Card, EmptyState, ErrorNote, PageHeader, Spinner, StatCard } from "@/components/ui";

interface Insights {
  summary: {
    records_total: number;
    records_verified: number;
    records_pending: number;
    prescriptions: number;
    active_medications: number;
    lab_reports: number;
    lab_results: number;
    flagged_results: number;
    consultations: number;
    allergies: number;
    conditions: number;
    today_doses_total: number;
    today_doses_taken: number;
    today_doses_missed: number;
  };
  flagged_lab_results: {
    test_name: string;
    result_value: string | null;
    unit: string | null;
    reference_range: string | null;
    abnormal_flag: string | null;
    range_status: string | null;
    report_date: string | null;
    report_id: string;
  }[];
  uncertain_lab_results: { test_name: string; report_date: string | null }[];
  active_medications: {
    id: string;
    medicine_name: string;
    strength: string | null;
    dose: string | null;
    frequency: string | null;
    source: string;
    schedules: { slot: string; time: string | null; label: string | null }[];
  }[];
  recent_records: {
    id: string;
    record_code: string;
    title: string;
    category: string;
    document_date: string | null;
    processing_status: string;
    verification_label: string;
  }[];
  data_gaps: string[];
  note: string;
}

export default function MedicalRecordInsightsPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [data, setData] = useState<Insights | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiGet<Insights>(`/api/patient/insights${qs({ family_profile_id: family || undefined })}`);
      setData(res);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading && !data) return <Spinner label="Loading insights…" />;

  return (
    <div>
      <PageHeader
        title="Medical Record Insights"
        subtitle="A deterministic overview of your records: completeness, verification status, flagged results as printed on reports, and data gaps to discuss with your clinician."
      />
      <div className="mb-4">
        <FamilySelect members={members} value={family} onChange={setFamily} />
      </div>
      <ErrorNote message={error} onRetry={load} />

      {data && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label="Records on file" value={data.summary.records_total} hint={`${data.summary.records_verified} verified · ${data.summary.records_pending} pending`} tone="navy" icon={<FileText className="h-5 w-5" />} />
            <StatCard label="Active medications" value={data.summary.active_medications} hint={`${data.summary.prescriptions} verified prescription(s)`} tone="teal" icon={<Pill className="h-5 w-5" />} />
            <StatCard label="Lab results" value={data.summary.lab_results} hint={`${data.summary.flagged_results} flagged on reports`} tone="amber" icon={<Lightbulb className="h-5 w-5" />} />
            <StatCard label="Today's doses" value={`${data.summary.today_doses_taken}/${data.summary.today_doses_total}`} hint={`${data.summary.today_doses_missed} missed`} tone="green" />
          </div>

          <Alert tone="info">{data.note}</Alert>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card
              title={
                <span className="flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 text-amber-600" /> Flagged laboratory results
                </span>
              }
              subtitle="Flags are those printed on the uploaded report; range status is calculated only from the printed numerical range."
              padded={false}
            >
              {data.flagged_lab_results.length === 0 ? (
                <div className="p-6">
                  <EmptyState title="No flagged lab results" message="Verified lab values with a printed flag or a result outside the printed numerical range will appear here." />
                </div>
              ) : (
                <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Test</th>
                        <th>Result</th>
                        <th>Printed range</th>
                        <th>Flag / status</th>
                        <th>Report date</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.flagged_lab_results.map((r, i) => (
                        <tr key={`${r.test_name}-${i}`}>
                          <td className="font-medium">{r.test_name}</td>
                          <td>{r.result_value ?? "—"} {r.unit || ""}</td>
                          <td>{r.reference_range || "—"}</td>
                          <td>
                            <div className="flex flex-wrap gap-1">
                              {r.abnormal_flag && <Badge tone={flagTone(r.abnormal_flag)}>Printed: {titleCase(r.abnormal_flag)}</Badge>}
                              {r.range_status && r.range_status !== "Unknown" && (
                                <Badge tone={flagTone(r.range_status)}>Range: {titleCase(r.range_status)}</Badge>
                              )}
                            </div>
                          </td>
                          <td className="whitespace-nowrap">{fmtDate(r.report_date)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>

            <Card
              title="Data gaps & review items"
              subtitle="Things you may want to record or verify."
            >
              {data.data_gaps.length === 0 ? (
                <p className="text-sm text-slate-600">No gaps identified from stored data.</p>
              ) : (
                <ul className="space-y-2 text-sm text-slate-700">
                  {data.data_gaps.map((g) => (
                    <li key={g} className="flex gap-2 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-xs text-amber-900">
                      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" /> {g}
                    </li>
                  ))}
                </ul>
              )}
              {data.uncertain_lab_results.length > 0 && (
                <div className="mt-4">
                  <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Uncertain lab results</p>
                  <div className="flex flex-wrap gap-1.5">
                    {data.uncertain_lab_results.map((r, i) => (
                      <Badge key={`${r.test_name}-${i}`} tone="amber">
                        {r.test_name}{r.report_date ? ` · ${fmtDate(r.report_date)}` : ""}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
              <Alert tone="warn" className="mt-4">
                These insights summarise your records only. They do not diagnose or recommend treatment. Discuss abnormal values with a
                qualified clinician.
              </Alert>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <Card title="Active medications" subtitle="Schedules you explicitly confirmed.">
              {data.active_medications.length === 0 ? (
                <p className="text-sm text-slate-500">No active medications recorded.</p>
              ) : (
                <ul className="space-y-3">
                  {data.active_medications.map((m) => (
                    <li key={m.id} className="rounded-lg border border-slate-200 p-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-semibold text-navy-900">{m.medicine_name} {m.strength || ""}</p>
                        <Badge tone={m.source === "manual" ? "slate" : "teal"}>
                          {m.source === "manual" ? "Patient-reported" : "Verified prescription"}
                        </Badge>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">{[m.dose, m.frequency].filter(Boolean).join(" · ") || "Dose details not recorded"}</p>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {m.schedules.map((s, i) => (
                          <Badge key={`${s.slot}-${i}`} tone="navy">{titleCase(s.slot)}{s.time ? ` · ${s.time.slice(0, 5)}` : ""}</Badge>
                        ))}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card title="Recent records" subtitle="Latest documents in this profile." padded={false}>
              {data.recent_records.length === 0 ? (
                <div className="p-6"><EmptyState title="No records yet" message="Upload a document to start building your record insights." /></div>
              ) : (
                <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Record</th>
                        <th>Category</th>
                        <th>Date</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.recent_records.map((r) => (
                        <tr key={r.id}>
                          <td>
                            <Link href={`/patient/records/${r.id}`} className="font-medium text-navy-900 hover:text-teal-700 hover:underline">
                              {r.title}
                            </Link>
                            <p className="text-[11px] text-slate-500">{r.record_code}</p>
                          </td>
                          <td><Badge tone="navy">{CATEGORY_LABELS[r.category] || titleCase(r.category)}</Badge></td>
                          <td className="whitespace-nowrap">{fmtDate(r.document_date)}</td>
                          <td className="text-xs text-slate-600">{r.verification_label}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
