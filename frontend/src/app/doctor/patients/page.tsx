"use client";

import { ArrowRight, CalendarClock, Search, ShieldCheck, Users } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg, qs } from "@/lib/api";
import type { DoctorPatientListItem } from "@/lib/doctorTypes";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, PageHeader, Spinner } from "@/components/ui";

export default function DoctorPatientsPage() {
  const [q, setQ] = useState("");
  const [appliedQ, setAppliedQ] = useState("");
  const [items, setItems] = useState<DoctorPatientListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiGet<{ items: DoctorPatientListItem[] }>(`/api/doctor/patients${qs({ q: appliedQ || undefined })}`);
      setItems(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [appliedQ]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <PageHeader
        title="My patients"
        subtitle="Patients who have shared their records with you. Access is controlled by the patient and can be revoked at any time."
        actions={
          <Link href="/doctor/invitations" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
            Invite a patient
          </Link>
        }
      />

      <form
        className="mb-4 flex max-w-md items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setAppliedQ(q.trim());
        }}
      >
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name, patient code or relation…" className="pl-8" />
        </div>
        <Button variant="secondary" type="submit">
          Search
        </Button>
      </form>

      <ErrorNote message={error} onRetry={load} />

      {loading ? (
        <Spinner label="Loading patients…" />
      ) : items.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Users className="h-8 w-8" />}
            title={appliedQ ? "No matching patients" : "No patients have shared records with you yet"}
            message={
              appliedQ
                ? "Try a different name or clear the search."
                : "Invite a patient by email, or ask them to grant access to your doctor code from their Doctor Access page. No records are visible until the patient explicitly consents."
            }
            action={
              <Link href="/doctor/invitations" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                Invite a patient
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {items.map((p) => {
            const href = `/doctor/patients/${p.owner_user_id}${p.family_profile_id ? `?family_profile_id=${p.family_profile_id}` : ""}`;
            return (
              <Link key={`${p.owner_user_id}:${p.family_profile_id || "self"}`} href={href} className="group block">
                <Card className="h-full transition group-hover:border-teal-300">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="truncate text-sm font-semibold text-navy-900">{p.patient_label}</h3>
                        {p.family_profile_id && <Badge tone="slate">Family member</Badge>}
                        <Badge tone={p.scope === "full_records" ? "teal" : "amber"}>
                          <ShieldCheck className="h-3 w-3" /> {p.scope === "full_records" ? "Full records" : "Selected records"}
                        </Badge>
                      </div>
                      <p className="mt-0.5 text-xs text-slate-500">
                        {p.patient_code || "No code"}
                        {p.relation ? ` · ${p.relation}` : ""}
                      </p>
                    </div>
                    <ArrowRight className="h-4 w-4 shrink-0 text-slate-300 transition group-hover:text-teal-600" />
                  </div>
                  <dl className="mt-3 space-y-1.5 border-t border-slate-100 pt-3 text-xs">
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-slate-500">Consultations</dt>
                      <dd className="font-medium text-navy-900">{p.consultation_count}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-slate-500">Last consultation</dt>
                      <dd className="font-medium text-navy-900">{p.last_consultation_date ? fmtDate(p.last_consultation_date) : "—"}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-slate-500">Shared via</dt>
                      <dd className="font-medium text-navy-900">{titleCase(p.granted_via)}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="flex items-center gap-1 text-slate-500">
                        <CalendarClock className="h-3 w-3" /> Access expires
                      </dt>
                      <dd className="font-medium text-navy-900">{p.expires_at ? fmtDateTime(p.expires_at) : "No expiry"}</dd>
                    </div>
                    <div className="flex items-center justify-between gap-3">
                      <dt className="text-slate-500">Access status</dt>
                      <dd>
                        <Badge tone={statusTone("active")}>Active</Badge>
                      </dd>
                    </div>
                  </dl>
                </Card>
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
