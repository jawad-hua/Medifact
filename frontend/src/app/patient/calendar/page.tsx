"use client";

import { CalendarDays, Download, Pill } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { Medication } from "@/lib/types";
import { fmtDate, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Select, Spinner } from "@/components/ui";

export default function CalendarExportPage() {
  const { members } = useFamily();
  const [family, setFamily] = useState("");
  const [days, setDays] = useState("90");
  const [meds, setMeds] = useState<Medication[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: Medication[] }>(
        `/api/medications${qs({ family_profile_id: family || undefined })}`
      );
      setMeds(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [family]);

  useEffect(() => {
    load();
  }, [load]);

  const active = useMemo(() => meds.filter((m) => m.status === "active"), [meds]);
  const scheduled = useMemo(
    () => active.filter((m) => m.schedules.some((s) => s.active !== false && s.time)),
    [active]
  );
  const icsHref = `/api/medications/calendar.ics${qs({
    days: Number(days),
    family_profile_id: family || undefined,
  })}`;

  return (
    <div>
      <PageHeader
        title="Calendar Export"
        subtitle="Download a standard .ics calendar file for reminders you have explicitly confirmed. Open it in Apple Calendar, Google Calendar or Outlook."
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <FamilySelect members={members} value={family} onChange={setFamily} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-4 lg:col-span-2">
          <ErrorNote message={error} onRetry={load} />
          <Card
            title={
              <span className="flex items-center gap-2">
                <CalendarDays className="h-4 w-4 text-teal-600" /> Scheduled reminders preview
              </span>
            }
            subtitle={`${scheduled.length} active medication(s) with confirmed times`}
            padded={false}
          >
            {loading ? (
              <Spinner label="Loading your schedules…" />
            ) : scheduled.length === 0 ? (
              <div className="p-6">
                <EmptyState
                  icon={<Pill className="h-8 w-8" />}
                  title="No active confirmed schedules"
                  message="Create a medication schedule from a verified prescription or add a medication manually with explicit times. Reminders are never created automatically."
                />
              </div>
            ) : (
              <ul className="divide-y divide-slate-100">
                {scheduled.map((m) => (
                  <li key={m.id} className="px-4 py-3.5 sm:px-6">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-navy-900">
                          {m.medicine_name} {m.strength || ""}
                        </p>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {[m.dose, m.frequency, m.route].filter(Boolean).join(" · ") || "Dose details not recorded"}
                        </p>
                        <div className="mt-2 flex flex-wrap items-center gap-1.5">
                          {m.schedules
                            .filter((s) => s.active !== false)
                            .map((s) => (
                              <Badge key={s.id || `${s.slot}-${s.time}`} tone="teal">
                                {titleCase(s.slot)} {s.time ? `· ${s.time.slice(0, 5)}` : "(no time)"}
                              </Badge>
                            ))}
                        </div>
                        <p className="mt-1.5 text-[11px] text-slate-500">
                          {m.start_date ? `From ${fmtDate(m.start_date)}` : "Starts today"}
                          {m.end_date ? ` to ${fmtDate(m.end_date)}` : ""} ·{" "}
                          {m.source === "prescription_verified" ? "Verified prescription" : "Patient-reported manual entry"}
                        </p>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-4">
          <Card
            title={
              <span className="flex items-center gap-2">
                <Download className="h-4 w-4 text-teal-600" /> Export .ics file
              </span>
            }
            subtitle="RFC 5545 calendar with daily repeating events and 10-minute alarms."
          >
            <label className="block text-xs font-medium text-slate-600">
              Export window
              <Select className="mt-1" value={days} onChange={(e) => setDays(e.target.value)}>
                <option value="30">Next 30 days</option>
                <option value="90">Next 90 days</option>
                <option value="180">Next 6 months</option>
                <option value="365">Next 12 months</option>
              </Select>
            </label>
            {scheduled.length > 0 ? (
              <a
                href={icsHref}
                download="medifact-medications.ics"
                className="btn-base mt-3 w-full justify-center bg-teal-600 px-4 py-2 text-white hover:bg-teal-700"
              >
                <Download className="h-4 w-4" /> Download calendar (.ics)
              </a>
            ) : (
              <Button variant="secondary" className="mt-3 w-full justify-center" disabled>
                <Download className="h-4 w-4" /> No schedules to export
              </Button>
            )}
            <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
              Calendar events use Asia/Karachi (PKT) local times. Only schedules you confirmed are included; paused, completed or
              archived medications are excluded.
            </p>
          </Card>
          <Alert tone="info">
            Calendar reminders are a convenience based on your confirmed schedule. They are not medical advice. Do not start, stop or
            change a medicine without your clinician.
          </Alert>
        </div>
      </div>
    </div>
  );
}
