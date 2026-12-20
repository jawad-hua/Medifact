"use client";

import {
  ArrowRight,
  CalendarClock,
  ClipboardList,
  Clock,
  Eye,
  FileText,
  Lock,
  Mail,
  ShieldCheck,
  Stethoscope,
  Users,
} from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, errMsg } from "@/lib/api";
import type { DoctorProfile, NotificationItem, Prescription } from "@/lib/types";
import type { Consult } from "@/lib/doctorTypes";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { usePortal } from "@/components/Portal";
import { Alert, Badge, Card, EmptyState, ErrorNote, PageHeader, Spinner, StatCard } from "@/components/ui";

interface Dashboard {
  doctor: DoctorProfile;
  verified: boolean;
  onboarding_complete: boolean;
  message?: string;
  stats: null | {
    authorized_patients: number;
    pending_invitations: number;
    total_consultations: number;
    pending_follow_ups: number;
    upcoming_appointments: number;
    unread_notifications: number;
  };
  recent_consultations?: Consult[];
  recently_accessed?: { id: string; action: string; patient_label: string; resource_type: string | null; resource_id: string | null; created_at: string | null }[];
  pending_follow_ups?: Consult[];
  upcoming_appointments?: { id: string; scheduled_at: string; reason: string | null; status: string; patient_label: string }[];
  recent_prescriptions?: Prescription[];
  notifications?: NotificationItem[];
}

export default function DoctorOverviewPage() {
  const { me, refreshMe } = usePortal();
  const [data, setData] = useState<Dashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const d = await apiGet<Dashboard>("/api/doctor/dashboard");
      setData(d);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    refreshMe();
  }, [load, refreshMe]);

  if (loading) return <Spinner label="Loading doctor overview…" />;
  if (!data) return <ErrorNote message={error || "Could not load overview"} onRetry={load} />;

  if (!data.verified) {
    const rejected = data.doctor.verification_status === "rejected";
    return (
      <div>
        <PageHeader title={`Welcome, ${data.doctor.full_name || me.name || "Doctor"}`} subtitle="Doctor portal" />
        <ErrorNote message={error} onRetry={load} />
        <Card>
          <div className="mx-auto max-w-xl py-4 text-center">
            <span className={`mx-auto mb-3 inline-flex rounded-xl p-3 ${rejected ? "bg-rose-50 text-rose-600" : "bg-amber-50 text-amber-600"}`}>
              <Lock className="h-7 w-7" />
            </span>
            <h2 className="text-base font-semibold text-navy-900">
              {rejected ? "Verification not approved" : data.onboarding_complete ? "Verification pending" : "Complete your profile to get verified"}
            </h2>
            <p className="mt-2 text-sm leading-relaxed text-slate-600">
              {data.message || "Your credentials must be verified by an administrator before clinical features unlock."}
            </p>
            {rejected && data.doctor.verification_notes && (
              <Alert tone="error" className="mt-3 text-left">
                <strong>Admin notes:</strong> {data.doctor.verification_notes}
              </Alert>
            )}
            <p className="mt-3 text-xs text-slate-500">
              Current status: <Badge tone={statusTone(data.doctor.verification_status)}>{titleCase(data.doctor.verification_status)}</Badge>
              {data.doctor.submitted_at ? ` · submitted ${fmtDate(data.doctor.submitted_at)}` : ""}
            </p>
            <div className="mt-4 flex justify-center gap-2">
              <Link href="/doctor/profile" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
                <ShieldCheck className="h-4 w-4" /> {data.onboarding_complete ? (rejected ? "Update & resubmit credentials" : "View profile & verification") : "Complete onboarding"}
              </Link>
            </div>
          </div>
        </Card>
      </div>
    );
  }

  const stats = data.stats!;
  const patientHref = (c: { owner_user_id: string; family_profile_id?: string | null }) =>
    `/doctor/patients/${c.owner_user_id}${c.family_profile_id ? `?family_profile_id=${c.family_profile_id}` : ""}`;

  return (
    <div>
      <PageHeader
        title={`Welcome, ${data.doctor.full_name || me.name || "Doctor"}`}
        subtitle={`${data.doctor.specialty || "Doctor"}${data.doctor.clinic_name ? ` · ${data.doctor.clinic_name}` : ""} · Doctor code ${data.doctor.doctor_code}`}
        actions={
          <Link href="/doctor/patients" className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
            <Users className="h-4 w-4" /> My patients
          </Link>
        }
      />

      <ErrorNote message={error} onRetry={load} />

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatCard label="Authorized patients" value={stats.authorized_patients} icon={<Users className="h-5 w-5" />} tone="teal" hint="Patients who shared records with you" />
        <StatCard label="Pending invitations" value={stats.pending_invitations} icon={<Mail className="h-5 w-5" />} tone="amber" hint="Awaiting patient response" />
        <StatCard label="Consultations" value={stats.total_consultations} icon={<Stethoscope className="h-5 w-5" />} tone="navy" />
        <StatCard label="Pending follow-ups" value={stats.pending_follow_ups} icon={<Clock className="h-5 w-5" />} tone="teal" />
        <StatCard label="Upcoming appointments" value={stats.upcoming_appointments} icon={<CalendarClock className="h-5 w-5" />} tone="green" />
        <StatCard label="Unread notifications" value={stats.unread_notifications} icon={<Eye className="h-5 w-5" />} tone={stats.unread_notifications ? "amber" : "green"} />
      </div>

      {stats.authorized_patients === 0 && (
        <Alert tone="info" className="mt-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span>You have no shared patients yet. Invite a patient by email, or ask them to share access with your doctor code <strong>{data.doctor.doctor_code}</strong>.</span>
            <Link href="/doctor/invitations" className="tap-target font-semibold underline underline-offset-2">
              Invite a patient
            </Link>
          </div>
        </Alert>
      )}

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card
          title="Pending follow-ups"
          subtitle="Finalized consultations with a follow-up date today or later"
          actions={
            <Link href="/doctor/consultations" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              All consultations <ArrowRight className="inline h-3 w-3" />
            </Link>
          }
        >
          {(data.pending_follow_ups || []).length === 0 ? (
            <p className="text-sm text-slate-500">No pending follow-ups.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.pending_follow_ups!.map((c) => (
                <li key={c.id} className="py-2.5 first:pt-0 last:pb-0">
                  <Link href={patientHref(c)} className="flex min-h-[44px] items-center justify-between gap-3 transition hover:opacity-80">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-navy-900">{c.patient_label}</p>
                      <p className="truncate text-xs text-slate-500">
                        {fmtDate(c.follow_up_date)} · {c.chief_complaint || c.assessment || "Consultation"}
                      </p>
                    </div>
                    <Badge tone="teal">Follow-up {fmtDate(c.follow_up_date)}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Upcoming appointments"
          actions={
            <Link href="/doctor/appointments" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              Manage <ArrowRight className="inline h-3 w-3" />
            </Link>
          }
        >
          {(data.upcoming_appointments || []).length === 0 ? (
            <p className="text-sm text-slate-500">No upcoming appointments.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.upcoming_appointments!.map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium text-navy-900">{a.patient_label}</p>
                    <p className="text-xs text-slate-500">
                      {fmtDateTime(a.scheduled_at)} · {a.reason || "No reason recorded"}
                    </p>
                  </div>
                  <Badge tone={statusTone(a.status)}>{titleCase(a.status)}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Recent consultations"
          actions={
            <Link href="/doctor/consultations" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              View all <ArrowRight className="inline h-3 w-3" />
            </Link>
          }
        >
          {(data.recent_consultations || []).length === 0 ? (
            <EmptyState icon={<Stethoscope className="h-7 w-7" />} title="No consultations yet" message="Open a patient you are authorised for and record a consultation." />
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.recent_consultations!.map((c) => (
                <li key={c.id}>
                  <Link href={patientHref(c)} className="block py-2.5 transition hover:bg-slate-50/60">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-medium text-navy-900">{c.patient_label}</p>
                      <Badge tone={statusTone(c.status)}>{titleCase(c.status)}</Badge>
                    </div>
                    <p className="mt-0.5 truncate text-xs text-slate-500">
                      {fmtDate(c.consultation_date)} · {c.chief_complaint || c.assessment || "Consultation"}
                    </p>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card
          title="Recent prescriptions"
          actions={
            <Link href="/doctor/prescriptions" className="tap-target text-xs font-medium text-teal-700 hover:underline">
              View all <ArrowRight className="inline h-3 w-3" />
            </Link>
          }
        >
          {(data.recent_prescriptions || []).length === 0 ? (
            <EmptyState icon={<ClipboardList className="h-7 w-7" />} title="No prescriptions yet" message="Create a prescription from an authorised patient's page, then review and sign it." />
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.recent_prescriptions!.map((p) => (
                <li key={p.id} className="py-2.5 first:pt-0 last:pb-0">
                  <Link href={`/doctor/prescriptions?id=${p.id}`} className="flex min-h-[44px] items-center justify-between gap-3 transition hover:opacity-80">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-navy-900">{p.prescription_code}</p>
                      <p className="truncate text-xs text-slate-500">
                        {p.items.map((i) => i.medicine_name).join(", ") || "No medicines"} · {fmtDate(p.prescription_date)}
                      </p>
                    </div>
                    <Badge tone={statusTone(p.status)}>
                      {titleCase(p.status)}
                      {p.version > 1 ? ` v${p.version}` : ""}
                    </Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Recently accessed" subtitle="Your own access log for shared patient data">
          {(data.recently_accessed || []).length === 0 ? (
            <p className="text-sm text-slate-500">No patient records accessed yet.</p>
          ) : (
            <ul className="space-y-2">
              {data.recently_accessed!.map((l) => (
                <li key={l.id} className="flex items-start gap-2 rounded-lg border border-slate-100 px-3 py-2 text-xs">
                  <FileText className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500" />
                  <div className="min-w-0">
                    <p className="font-medium text-navy-900">
                      {titleCase(l.action)} — {l.patient_label}
                    </p>
                    <p className="text-slate-500">{fmtDateTime(l.created_at)}</p>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card title="Notifications">
          {(data.notifications || []).length === 0 ? (
            <p className="text-sm text-slate-500">No notifications yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {data.notifications!.map((n) => (
                <li key={n.id} className={`py-2.5 first:pt-0 last:pb-0 ${n.read_at ? "" : "font-medium"}`}>
                  <p className="text-sm text-navy-900">{n.title}</p>
                  {n.body && <p className="mt-0.5 text-xs font-normal text-slate-600">{n.body}</p>}
                  <p className="mt-1 text-[10px] text-slate-500">{fmtDateTime(n.created_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
