"use client";

import { Search, Stethoscope, Users } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, errMsg } from "@/lib/api";
import type { Consult } from "@/lib/doctorTypes";
import ConsultationCard from "@/components/ConsultationCard";
import { Card, EmptyState, ErrorNote, Input, PageHeader, Select, Spinner } from "@/components/ui";

export default function DoctorConsultationsPage() {
  const [items, setItems] = useState<Consult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiGet<{ items: Consult[] }>("/api/doctor/consultations");
      setItems(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return items.filter((c) => {
      if (statusFilter !== "all" && c.status !== statusFilter) return false;
      if (!needle) return true;
      const hay = `${c.patient_label || ""} ${c.chief_complaint || ""} ${c.assessment || ""} ${c.doctor_name || ""} ${c.consultation_date || ""}`.toLowerCase();
      return hay.includes(needle);
    });
  }, [items, q, statusFilter]);

  return (
    <div>
      <PageHeader
        title="Consultations"
        subtitle="Your consultation records across authorized patients. Drafts are private until finalized; finalizing adds the consultation to the patient's medical timeline."
        actions={
          <Link href="/doctor/patients" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
            <Users className="h-4 w-4" /> Open a patient
          </Link>
        }
      />

      <ErrorNote message={error} onRetry={load} />

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] max-w-md flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-500" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by patient, complaint, assessment or date…" className="pl-8" />
        </div>
        <Select aria-label="Filter by status" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-auto">
          <option value="all">All statuses</option>
          <option value="draft">Drafts</option>
          <option value="finalized">Finalized</option>
        </Select>
      </div>

      {loading ? (
        <Spinner label="Loading consultations…" />
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Stethoscope className="h-8 w-8" />}
            title={items.length === 0 ? "No consultations yet" : "No consultations match your filters"}
            message={
              items.length === 0
                ? "Open an authorized patient from My Patients and use the Consultations tab to record a visit."
                : "Try clearing the search or switching the status filter."
            }
            action={
              items.length === 0 ? (
                <Link href="/doctor/patients" className="btn-base bg-teal-600 px-3 py-1.5 text-white hover:bg-teal-700">
                  Go to My Patients
                </Link>
              ) : undefined
            }
          />
        </Card>
      ) : (
        <div className="space-y-3">
          {filtered.map((c) => (
            <ConsultationCard
              key={c.id}
              consult={c}
              onChanged={load}
              patientHref={`/doctor/patients/${c.owner_user_id}${c.family_profile_id ? `?family_profile_id=${c.family_profile_id}` : ""}`}
            />
          ))}
        </div>
      )}
    </div>
  );
}
