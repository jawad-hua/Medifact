"use client";

import { ArrowUpRight, FlaskConical, LineChart as LineChartIcon } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { LineChart } from "@/components/charts";
import type { LabReport } from "@/lib/types";
import { flagTone, fmtDate, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorNote, Field, Modal, PageHeader, Select, Spinner } from "@/components/ui";

interface TrendTest {
  test_name: string;
  test_name_normalized: string;
  count: number;
  units: string[];
}

interface TrendPoint {
  date: string | null;
  value: string | null;
  unit: string | null;
  reference_range: string | null;
  abnormal_flag: string | null;
  lab_name: string | null;
  report_id: string;
  record_id: string | null;
  numeric_value?: number;
}

interface TrendData {
  test_name: string;
  normalized: string;
  points: TrendPoint[];
  units: string[];
  comparable: boolean;
  series: TrendPoint[];
  incompatible: TrendPoint[];
  limitation: string | null;
  note: string;
}

function shortDate(value: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "2-digit" });
}

export default function LabsPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [labs, setLabs] = useState<LabReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [tests, setTests] = useState<TrendTest[]>([]);
  const [selectedTest, setSelectedTest] = useState("");
  const [trend, setTrend] = useState<TrendData | null>(null);
  const [trendLoading, setTrendLoading] = useState(false);
  const [trendError, setTrendError] = useState<string | null>(null);

  const [explain, setExplain] = useState<{
    testName: string;
    language: "en" | "ur";
    loading: boolean;
    error: string | null;
    data: {
      test_name: string;
      language: string;
      explanation: string;
      source: string;
      model: string | null;
      cached: boolean;
      disclaimer: string;
    } | null;
  } | null>(null);

  async function openExplanation(testName: string, language: "en" | "ur") {
    setExplain({ testName, language, loading: true, error: null, data: null });
    try {
      const res = await apiGet<{
        test_name: string;
        language: string;
        explanation: string;
        source: string;
        model: string | null;
        cached: boolean;
        disclaimer: string;
      }>(`/api/patient/labs/explain${qs({ test_name: testName, language, family_profile_id: family || undefined })}`);
      setExplain({ testName, language, loading: false, error: null, data: res });
    } catch (e) {
      setExplain({ testName, language, loading: false, error: errMsg(e), data: null });
    }
  }

  const loadLabs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: LabReport[] }>(`/api/patient/labs${qs({ family_profile_id: family || undefined })}`);
      setLabs(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family]);

  useEffect(() => {
    loadLabs();
  }, [loadLabs]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setTrend(null);
      setTrendError(null);
      try {
        const data = await apiGet<{ tests?: TrendTest[] }>(
          `/api/patient/labs/trends${qs({ family_profile_id: family || undefined })}`
        );
        if (cancelled) return;
        const list = data.tests || [];
        setTests(list);
        setSelectedTest((cur) => (cur && list.some((t) => t.test_name_normalized === cur) ? cur : list.length ? list[0].test_name_normalized : ""));
      } catch (e) {
        if (!cancelled) setTrendError(errMsg(e));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [family]);

  useEffect(() => {
    let cancelled = false;
    if (!selectedTest) {
      setTrend(null);
      return;
    }
    (async () => {
      setTrendLoading(true);
      setTrendError(null);
      try {
        const data = await apiGet<TrendData>(
          `/api/patient/labs/trends${qs({ test_name: selectedTest, family_profile_id: family || undefined })}`
        );
        if (!cancelled) setTrend(data);
      } catch (e) {
        if (!cancelled) setTrendError(errMsg(e));
      } finally {
        if (!cancelled) setTrendLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedTest, family]);

  const chartPoints =
    trend && trend.comparable
      ? trend.series.map((s) => ({
          label: shortDate(s.date),
          value: typeof s.numeric_value === "number" ? s.numeric_value : null,
          flag: s.abnormal_flag,
        }))
      : [];

  return (
    <div>
      <PageHeader
        title="Lab results"
        subtitle="Laboratory results you verified from your reports. Trends compare only results with the same test name and identical units; flags are those printed on the original reports."
      />

      <div className="mb-4">
        <FamilySelect members={members} value={family} onChange={setFamily} />
      </div>

      <ErrorNote message={error} onRetry={loadLabs} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        <div className="min-w-0 space-y-6 lg:col-span-3">
          {loading ? (
            <Spinner label="Loading lab reports…" />
          ) : labs.length === 0 ? (
            <Card>
              <EmptyState
                icon={<FlaskConical className="h-8 w-8" />}
                title="No verified lab reports yet"
                message="Upload a lab report. MediFact extracts the values as a proposal; after you verify them on the record page they appear here."
                action={
                  <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                    Upload lab report
                  </Link>
                }
              />
            </Card>
          ) : (
            labs.map((lab) => (
              <Card
                key={lab.id}
                title={
                  <span className="flex items-center gap-2">
                    <FlaskConical className="h-4 w-4 text-teal-600" /> {lab.lab_name || "Laboratory report"}
                  </span>
                }
                subtitle={`Report date: ${fmtDate(lab.report_date)} · ${lab.results.length} result(s)`}
                actions={
                  lab.record_id ? (
                    <Link href={`/patient/records/${lab.record_id}`} className="btn-base border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-navy-900 hover:bg-slate-50">
                      Source record <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  ) : undefined
                }
                padded={false}
              >
                <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Test</th>
                        <th className="text-right">Result</th>
                        <th>Unit</th>
                        <th>Reference range</th>
                        <th>Flag / range status</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {lab.results.map((r) => (
                        <tr key={r.id}>
                          <td className="font-medium">{r.test_name}</td>
                          <td className="text-right tabular-nums">{r.result_value ?? "—"}</td>
                          <td>{r.unit || "—"}</td>
                          <td>{r.reference_range || "—"}</td>
                          <td>
                            <div className="flex flex-wrap gap-1">
                              {r.abnormal_flag ? <Badge tone={flagTone(r.abnormal_flag)}>Printed: {titleCase(r.abnormal_flag)}</Badge> : null}
                              {r.range_status && r.range_status !== "Unknown" ? (
                                <Badge tone={flagTone(r.range_status)}>Range: {titleCase(r.range_status)}</Badge>
                              ) : !r.abnormal_flag ? (
                                <span className="text-slate-500">—</span>
                              ) : null}
                            </div>
                          </td>
                          <td className="whitespace-nowrap text-right">
                            <button
                              onClick={() => openExplanation(r.test_name, "en")}
                              className="tap-target text-xs font-medium text-teal-700 hover:underline"
                            >
                              Explain
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                {lab.summary && <p className="border-t border-slate-100 px-4 py-3 text-xs text-slate-600 sm:px-6">{lab.summary}</p>}
              </Card>
            ))
          )}
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-2">
          <Card
            title={
              <span className="flex items-center gap-2">
                <LineChartIcon className="h-4 w-4 text-teal-600" /> Result trends
              </span>
            }
            subtitle="Choose a test to see how its recorded values changed over time."
          >
            <ErrorNote message={trendError} />
            {tests.length === 0 ? (
              <p className="text-sm text-slate-500">No laboratory results available to trend yet.</p>
            ) : (
              <>
                <Field label="Test">
                  <Select value={selectedTest} onChange={(e) => setSelectedTest(e.target.value)}>
                    {tests.map((t) => (
                      <option key={t.test_name_normalized} value={t.test_name_normalized}>
                        {t.test_name} ({t.count} result{t.count === 1 ? "" : "s"}{t.units.length ? ` · ${t.units.join(", ")}` : ""})
                      </option>
                    ))}
                  </Select>
                </Field>

                {trendLoading ? (
                  <Spinner label="Loading trend…" />
                ) : trend ? (
                  <div className="mt-4 space-y-3">
                    {trend.comparable ? (
                      <>
                        <LineChart points={chartPoints} unit={trend.units[0]} />
                        <p className="text-[11px] text-slate-500">
                          {trend.series.length} comparable measurement(s) in {trend.units[0] || "the same unit"}. Red points mark flagged values.
                        </p>
                      </>
                    ) : (
                      <Alert tone="warn">{trend.limitation || "There are not enough comparable results to draw a trend line."}</Alert>
                    )}

                    {trend.points.length > 0 && (
                      <div className="overflow-x-auto rounded-lg border border-slate-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>Date</th>
                              <th>Value</th>
                              <th>Unit</th>
                              <th>Flag</th>
                            </tr>
                          </thead>
                          <tbody>
                            {trend.points.map((p, idx) => (
                              <tr key={`${p.report_id}-${idx}`}>
                                <td className="whitespace-nowrap">{fmtDate(p.date)}</td>
                                <td>{p.value ?? "—"}</td>
                                <td>{p.unit || "—"}</td>
                                <td>
                                  {p.abnormal_flag ? <Badge tone={flagTone(p.abnormal_flag)}>{titleCase(p.abnormal_flag)}</Badge> : <span className="text-slate-500">—</span>}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    <p className="text-[11px] text-slate-500">{trend.note}</p>
                  </div>
                ) : null}
              </>
            )}
          </Card>
        </div>
      </div>

      {explain && (
        <Modal
          open
          onClose={() => setExplain(null)}
          title={`Explain: ${explain.testName}`}
          wide
          footer={
            <>
              <div className="mr-auto flex gap-1.5">
                <Button size="xs" variant={explain.language === "en" ? "teal" : "secondary"} onClick={() => openExplanation(explain.testName, "en")} loading={explain.loading && explain.language === "en"}>
                  English
                </Button>
                <Button size="xs" variant={explain.language === "ur" ? "teal" : "secondary"} onClick={() => openExplanation(explain.testName, "ur")} loading={explain.loading && explain.language === "ur"}>
                  اردو
                </Button>
              </div>
              <Button variant="secondary" onClick={() => setExplain(null)}>
                Close
              </Button>
            </>
          }
        >
          {explain.loading ? (
            <Spinner label="Preparing explanation…" />
          ) : explain.error ? (
            <Alert tone="error">{explain.error}</Alert>
          ) : explain.data ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="teal">{explain.data.language === "ur" ? "اردو" : "English"}</Badge>
                <Badge tone={explain.data.cached ? "green" : "slate"}>
                  {explain.data.cached ? "Cached explanation" : "Generated and cached"}
                </Badge>
                <Badge tone="navy">Source: {explain.data.source}</Badge>
                {explain.data.model && <span className="text-[11px] text-slate-500">{explain.data.model}</span>}
              </div>
              <div
                className={`whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 text-sm leading-relaxed text-navy-900 ${explain.data.language === "ur" ? "text-right" : ""}`}
                dir={explain.data.language === "ur" ? "rtl" : "ltr"}
              >
                {explain.data.explanation}
              </div>
              <p className="text-[11px] leading-relaxed text-slate-500">{explain.data.disclaimer}</p>
              <p className="text-[10px] text-slate-500">
                Explanations are cached per test and language to avoid repeated AI calls. Only your own verified result values are used.
              </p>
            </div>
          ) : null}
        </Modal>
      )}
    </div>
  );
}
