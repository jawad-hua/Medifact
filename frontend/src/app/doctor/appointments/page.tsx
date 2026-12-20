"use client";

import { CalendarClock, CheckCircle2, Clock, XCircle } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPatch, apiPost, errMsg } from "@/lib/api";
import type { DoctorAppointment } from "@/lib/doctorTypes";
import { fmtDateTime, localDatetimeToISO, statusTone, titleCase } from "@/lib/format";
import {
  Alert,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";

export default function DoctorAppointmentsPage() {
  const [items, setItems] = useState<DoctorAppointment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [identifierType, setIdentifierType] = useState<"code" | "email">("code");
  const [identifier, setIdentifier] = useState("");
  const [familyProfileId, setFamilyProfileId] = useState("");
  const [scheduledAt, setScheduledAt] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [updatingId, setUpdatingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiGet<{ items: DoctorAppointment[] }>("/api/doctor/appointments");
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

  async function schedule(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    setNotice(null);
    const ident = identifier.trim();
    if (!ident) {
      setFormError(identifierType === "code" ? "Enter the patient's patient code." : "Enter the patient's email address.");
      return;
    }
    if (identifierType === "email" && !ident.includes("@")) {
      setFormError("Enter a valid email address.");
      return;
    }
    if (!scheduledAt) {
      setFormError("Choose the appointment date and time.");
      return;
    }
    const iso = localDatetimeToISO(scheduledAt);
    if (!iso) {
      setFormError("Enter a valid date and time.");
      return;
    }
    if (new Date(iso).getTime() <= Date.now()) {
      setFormError("Appointment time must be in the future.");
      return;
    }
    setSaving(true);
    try {
      const payload: Record<string, unknown> = {
        scheduled_at: iso,
        reason: reason.trim() || undefined,
        family_profile_id: familyProfileId.trim() || undefined,
      };
      if (identifierType === "code") payload.patient_code = ident;
      else payload.patient_email = ident;
      const appt = await apiPost<DoctorAppointment>("/api/doctor/appointments", payload);
      setNotice(`Appointment scheduled with ${appt.patient_label || "the patient"} for ${fmtDateTime(appt.scheduled_at)}. The patient has been notified.`);
      setIdentifier("");
      setFamilyProfileId("");
      setScheduledAt("");
      setReason("");
      await load();
    } catch (err) {
      setFormError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  async function updateStatus(id: string, status: string) {
    setUpdatingId(id);
    setActionError(null);
    try {
      await apiPatch(`/api/doctor/appointments/${id}`, { status });
      await load();
    } catch (e) {
      setActionError(errMsg(e));
    } finally {
      setUpdatingId(null);
    }
  }

  return (
    <div>
      <PageHeader
        title="Appointments"
        subtitle="Schedule and update appointments with patients who currently share records with you. Patients are notified of every change."
      />

      <ErrorNote message={error} onRetry={load} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <Card title="Your appointments" subtitle="New appointments are created as confirmed. Update status as the visit progresses.">
            {actionError && <Alert tone="error" className="mb-3">{actionError}</Alert>}
            {loading ? (
              <Spinner label="Loading appointments…" />
            ) : items.length === 0 ? (
              <EmptyState
                icon={<CalendarClock className="h-7 w-7" />}
                title="No appointments yet"
                message="Use the form to schedule an appointment with an authorized patient. Only patients who currently share records with you can be scheduled."
              />
            ) : (
              <ul className="space-y-3">
                {items.map((a) => {
                  const href = a.owner_user_id
                    ? `/doctor/patients/${a.owner_user_id}${a.family_profile_id ? `?family_profile_id=${a.family_profile_id}` : ""}`
                    : null;
                  return (
                    <li key={a.id} className="rounded-xl border border-slate-200 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            {href ? (
                              <Link href={href} className="block truncate py-3 text-sm sm:py-0 font-semibold text-navy-900 hover:text-teal-700 hover:underline">
                                {a.patient_label || "Patient"}
                              </Link>
                            ) : (
                              <span className="truncate text-sm font-semibold text-navy-900">{a.patient_label || "Patient"}</span>
                            )}
                            <Badge tone={statusTone(a.status)}>{titleCase(a.status)}</Badge>
                          </div>
                          <p className="mt-1 flex items-center gap-1.5 text-xs text-slate-600">
                            <Clock className="h-3.5 w-3.5 text-teal-600" /> {fmtDateTime(a.scheduled_at)}
                          </p>
                          {a.reason && <p className="mt-1 whitespace-pre-wrap text-xs text-slate-600">{a.reason}</p>}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {a.status === "requested" && (
                            <>
                              <Button size="xs" variant="teal" loading={updatingId === a.id} onClick={() => updateStatus(a.id, "confirmed")}>
                                <CheckCircle2 className="h-3.5 w-3.5" /> Confirm
                              </Button>
                              <Button size="xs" variant="secondary" disabled={updatingId === a.id} onClick={() => updateStatus(a.id, "cancelled")}>
                                <XCircle className="h-3.5 w-3.5" /> Cancel
                              </Button>
                            </>
                          )}
                          {a.status === "confirmed" && (
                            <>
                              <Button size="xs" variant="teal" loading={updatingId === a.id} onClick={() => updateStatus(a.id, "completed")}>
                                <CheckCircle2 className="h-3.5 w-3.5" /> Mark completed
                              </Button>
                              <Button size="xs" variant="secondary" disabled={updatingId === a.id} onClick={() => updateStatus(a.id, "cancelled")}>
                                <XCircle className="h-3.5 w-3.5" /> Cancel
                              </Button>
                            </>
                          )}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          <Card title="Schedule an appointment">
            <form onSubmit={schedule} className="space-y-3">
              {formError && <Alert tone="error">{formError}</Alert>}
              {notice && <Alert tone="success">{notice}</Alert>}
              <Alert tone="info">
                You can only schedule patients who currently share records with you. Use the patient code from their profile or the
                email address they signed in with.
              </Alert>
              <Field label="Find patient by">
                <Select value={identifierType} onChange={(e) => setIdentifierType(e.target.value as "code" | "email")}>
                  <option value="code">Patient code (e.g. PT-XXXXXX)</option>
                  <option value="email">Patient email address</option>
                </Select>
              </Field>
              <Field label={identifierType === "code" ? "Patient code" : "Patient email"} required>
                {identifierType === "code" ? (
                  <Input value={identifier} onChange={(e) => setIdentifier(e.target.value.toUpperCase())} placeholder="PT-XXXXXX" />
                ) : (
                  <Input type="email" value={identifier} onChange={(e) => setIdentifier(e.target.value)} placeholder="patient@example.com" />
                )}
              </Field>
              <Field
                label="Family profile ID (optional)"
                hint="Only for a family member profile. The patient can copy the family_profile_id from their patient page URL after sharing access with you."
              >
                <Input value={familyProfileId} onChange={(e) => setFamilyProfileId(e.target.value)} placeholder="Leave blank for the primary patient" />
              </Field>
              <Field label="Date and time" required>
                <Input type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} />
              </Field>
              <Field label="Reason / notes (optional)">
                <Textarea value={reason} onChange={(e) => setReason(e.target.value)} className="min-h-[64px]" placeholder="e.g. Follow-up review of lab reports" />
              </Field>
              <Button variant="teal" type="submit" loading={saving} className="w-full">
                <CalendarClock className="h-4 w-4" /> Schedule appointment
              </Button>
              <p className="text-[11px] leading-relaxed text-slate-500">
                Appointments are created as confirmed and the patient is notified with the time and reason. No clinical records are shared
                by scheduling an appointment.
              </p>
            </form>
          </Card>
        </div>
      </div>
    </div>
  );
}
