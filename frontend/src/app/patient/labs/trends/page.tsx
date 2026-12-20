"use client";

import { FlaskConical, LineChart as LineChartIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import { LineChart } from "@/components/charts";
import { flagTone, fmtDate, titleCase } from "@/lib/format";
import { Alert, Badge, Card, EmptyState, ErrorNote, Field, PageHeader, Select, Spinner } from "@/components/ui";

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
  range_status?: string | null;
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

export default function LabTrendsPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [tests, setTests] = useState<TrendTest[]>([]);
  const [selectedTest, setSelectedTest] = useState("");
  const [trend, setTrend] = useState<TrendData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTests = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ tests?: TrendTest[] }>(
        `/api/patient/labs/trends${qs({ family_profile_id: family || undefined })}`
      );
      const list = data.tests || [];
      setTests(list);
      setSelectedTest((cur) => (cur && list.some((t) => t.test_name_normalized === cur) ? cur : list.length ? list[0].test_name_normalized : ""));
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family]);

  useEffect(() => {
    loadTests();
  }, [loadTests]);

  useEffect(() => {
    let cancelled = false;
    if (!selectedTest) {
      setTrend(null);
      return;
    }
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await apiGet<TrendData>(
          `/api/patient/labs/trends${qs({ test_name: selectedTest, family_profile_id: family || undefined })}`
        );
        if (!cancelled) setTrend(data);
      } catch (e) {
        if (!cancelled) setError(errMsg(e));
      } finally {
        if (!cancelled) setLoading(false);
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
        title="Laboratory Trends"
        subtitle="Compare the same test over time. Trends are drawn only when the test name and units match; no assumptions are made across different units or non-numeric values."
      />
      <div className="mb-4">
        <FamilySelect members={members} value={family} onChange={setFamily} />
      </div>
      <ErrorNote message={error} onRetry={loadTests} />

      {loading && !trend ? (
        <Spinner label="Loading laboratory trends…" />
      ) : tests.length === 0 ? (
        <Card>
          <EmptyState
            icon={<FlaskConical className="h-8 w-8" />}
            title="No laboratory trends yet"
            message="Upload and verify at least one lab report. Trends compare results with identical test names and units."
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <div className="space-y-4">
            <Card
              title={
                <span className="flex items-center gap-2">
                  <LineChartIcon className="h-4 w-4 text-teal-600" /> Select a test
                </span>
              }
            >
              <Field label="Recorded tests">
                <Select value={selectedTest} onChange={(e) => setSelectedTest(e.target.value)}>
                  {tests.map((t) => (
                    <option key={t.test_name_normalized} value={t.test_name_normalized}>
                      {t.test_name} ({t.count} result{t.count === 1 ? "" : "s"}{t.units.length ? ` · ${t.units.join(", ")}` : ""})
                    </option>
                  ))}
                </Select>
              </Field>
              <p className="mt-3 text-[11px] leading-relaxed text-slate-500">
                Flags shown are those printed on the original reports. Range status is calculated only from the numerical reference range printed on each report.
              </p>
            </Card>
          </div>
          <div className="min-w-0 lg:col-span-2">
            <Card title={trend ? `${trend.test_name} trend` : "Trend"} subtitle="Same test name and identical units only.">
              {loading ? (
                <Spinner label="Loading trend…" />
              ) : trend ? (
                <div className="space-y-4">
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
                            <th>Printed range</th>
                            <th>Flag / range status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {trend.points.map((p, idx) => (
                            <tr key={`${p.report_id}-${idx}`}>
                              <td className="whitespace-nowrap">{fmtDate(p.date)}</td>
                              <td>{p.value ?? "—"}</td>
                              <td>{p.unit || "—"}</td>
                              <td>{p.reference_range || "—"}</td>
                              <td>
                                <div className="flex flex-wrap gap-1">
                                  {p.abnormal_flag && <Badge tone={flagTone(p.abnormal_flag)}>{titleCase(p.abnormal_flag)}</Badge>}
                                  {p.range_status && p.range_status !== "Unknown" && (
                                    <Badge tone={flagTone(p.range_status)}>{titleCase(p.range_status)}</Badge>
                                  )}
                                </div>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                  <p className="text-[11px] text-slate-500">{trend.note}</p>
                </div>
              ) : (
                <p className="text-sm text-slate-500">Choose a test to view its trend.</p>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
