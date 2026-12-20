"use client";

import {
  Activity as ActivityIcon,
  FlaskConical,
  History,
  Pill,
  Search,
  Stethoscope,
  FileText,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { TimelineEntry } from "@/lib/types";
import { fmtDate, statusTone, titleCase } from "@/lib/format";
import { Badge, Card, EmptyState, ErrorNote, Input, PageHeader, Select, Spinner } from "@/components/ui";

const TYPE_OPTIONS = [
  { value: "", label: "All types" },
  { value: "record", label: "Records" },
  { value: "prescription", label: "Prescriptions" },
  { value: "lab_report", label: "Lab reports" },
  { value: "consultation", label: "Consultations" },
  { value: "condition", label: "Conditions" },
  { value: "allergy", label: "Allergies" },
];

function iconFor(type: string) {
  switch (type) {
    case "prescription":
      return <Pill className="h-3.5 w-3.5" />;
    case "lab_report":
      return <FlaskConical className="h-3.5 w-3.5" />;
    case "consultation":
      return <Stethoscope className="h-3.5 w-3.5" />;
    case "condition":
    case "allergy":
      return <ActivityIcon className="h-3.5 w-3.5" />;
    default:
      return <FileText className="h-3.5 w-3.5" />;
  }
}

export default function TimelinePage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [year, setYear] = useState("");
  const [entryType, setEntryType] = useState("");
  const [q, setQ] = useState("");
  const [appliedQ, setAppliedQ] = useState("");
  const [items, setItems] = useState<TimelineEntry[]>([]);
  const [years, setYears] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: TimelineEntry[]; total: number; years: string[] }>(
        `/api/patient/timeline${qs({
          year: year || undefined,
          entry_type: entryType || undefined,
          q: appliedQ || undefined,
          family_profile_id: family || undefined,
        })}`
      );
      setItems(data.items);
      setTotal(data.total);
      setYears(data.years);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [year, entryType, appliedQ, family]);

  useEffect(() => {
    load();
  }, [load]);

  const grouped: { year: string; entries: TimelineEntry[] }[] = [];
  for (const item of items) {
    const y = (item.date || "").slice(0, 4) || "Unknown date";
    const last = grouped[grouped.length - 1];
    if (last && last.year === y) last.entries.push(item);
    else grouped.push({ year: y, entries: [item] });
  }

  return (
    <div>
      <PageHeader
        title="Health timeline"
        subtitle="A chronological view of your records, prescriptions, lab reports, consultations, conditions and allergies. Entries are labelled by who confirmed them."
      />

      <div className="mb-4 flex flex-wrap items-end gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
        <div className="w-32">
          <Select value={year} onChange={(e) => setYear(e.target.value)} aria-label="Year">
            <option value="">All years</option>
            {years.map((y) => (
              <option key={y} value={y}>
                {y}
              </option>
            ))}
          </Select>
        </div>
        <div className="w-44">
          <Select value={entryType} onChange={(e) => setEntryType(e.target.value)} aria-label="Entry type">
            {TYPE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </Select>
        </div>
        <form
          className="flex basis-full items-center gap-2 sm:min-w-[240px] sm:flex-1 sm:basis-auto"
          onSubmit={(e) => {
            e.preventDefault();
            setAppliedQ(q.trim());
          }}
        >
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search timeline…" className="pl-8" />
          </div>
        </form>
      </div>

      <ErrorNote message={error} onRetry={load} />

      {loading ? (
        <Spinner label="Loading timeline…" />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<History className="h-8 w-8" />}
            title="Nothing on the timeline yet"
            message="Upload a record or add a manual entry to start building your health history."
            action={
              <Link href="/patient/records/upload" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                Upload document
              </Link>
            }
          />
        </Card>
      ) : (
        <>
          <p className="mb-3 text-xs text-slate-500">{total} entr{total === 1 ? "y" : "ies"}</p>
          <div className="space-y-6">
            {grouped.map((g) => (
              <div key={g.year}>
                <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">{g.year}</h2>
                <div className="relative space-y-2.5 border-l-2 border-slate-200 pl-4">
                  {g.entries.map((e) => {
                    const inner = (
                      <div className="rounded-lg border border-slate-200 bg-white p-3 shadow-card transition hover:border-teal-200">
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div className="flex min-w-0 items-start gap-2">
                            <span className="mt-0.5 rounded-md bg-teal-50 p-1.5 text-teal-700">{iconFor(e.type)}</span>
                            <div className="min-w-0">
                              <p className="text-sm font-medium text-navy-900">{e.title}</p>
                              <p className="mt-0.5 text-xs text-slate-500">{e.subtitle}</p>
                              <p className="mt-1 text-[11px] text-slate-500">
                                {fmtDate(e.date)} · {e.source} · {e.author}
                              </p>
                            </div>
                          </div>
                          <Badge tone={statusTone(e.verification_status)}>{e.verification_label || titleCase(e.verification_status)}</Badge>
                        </div>
                      </div>
                    );
                    return e.record_id ? (
                      <Link key={e.key} href={`/patient/records/${e.record_id}`} className="block">
                        {inner}
                      </Link>
                    ) : (
                      <div key={e.key}>{inner}</div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
