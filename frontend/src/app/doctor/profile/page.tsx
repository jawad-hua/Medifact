"use client";

import { BadgeCheck, Clock, Save, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errMsg } from "@/lib/api";
import { usePortal } from "@/components/Portal";
import type { DoctorProfile } from "@/lib/types";
import { fmtDateTime, statusTone, titleCase } from "@/lib/format";
import { Alert, Badge, Button, Card, ErrorNote, Field, Input, PageHeader, Select, Spinner, Textarea } from "@/components/ui";

interface ProfileData {
  profile: DoctorProfile;
  email: string;
  verification_history: { id: string; action: string; status: string; notes: string | null; performed_by: string | null; created_at: string | null }[];
}

interface DocForm {
  full_name: string;
  qualification: string;
  specialty: string;
  pmdc_number: string;
  clinic_name: string;
  clinic_address: string;
  contact_phone: string;
  contact_email: string;
  experience_years: string;
  consultation_hours: string;
}

const EMPTY_FORM: DocForm = {
  full_name: "",
  qualification: "",
  specialty: "",
  pmdc_number: "",
  clinic_name: "",
  clinic_address: "",
  contact_phone: "",
  contact_email: "",
  experience_years: "",
  consultation_hours: "",
};

export default function DoctorProfilePage() {
  const { me, refreshMe } = usePortal();
  const [data, setData] = useState<ProfileData | null>(null);
  const [form, setForm] = useState<DocForm>(EMPTY_FORM);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const d = await apiGet<ProfileData>("/api/doctor/profile");
      setData(d);
      const p = d.profile;
      setForm({
        full_name: p.full_name || "",
        qualification: p.qualification || "",
        specialty: p.specialty || "",
        pmdc_number: p.pmdc_number || "",
        clinic_name: p.clinic_name || "",
        clinic_address: p.clinic_address || "",
        contact_phone: p.contact_phone || "",
        contact_email: p.contact_email || "",
        experience_years: p.experience_years != null ? String(p.experience_years) : "",
        consultation_hours: p.consultation_hours || "",
      });
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  function set<K extends keyof DocForm>(key: K, value: string) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setSaveError(null);
    setNotice(null);
    const missing: string[] = [];
    if (!form.full_name.trim()) missing.push("full name");
    if (!form.qualification.trim()) missing.push("qualification");
    if (!form.specialty.trim()) missing.push("specialty");
    if (!form.pmdc_number.trim()) missing.push("PMDC number");
    if (!form.clinic_name.trim()) missing.push("clinic name");
    if (!form.contact_phone.trim() && !form.contact_email.trim()) missing.push("contact phone or email");
    if (missing.length > 0) {
      setSaveError(`Please complete the required fields: ${missing.join(", ")}.`);
      return;
    }
    let exp: number | undefined;
    if (form.experience_years.trim() !== "") {
      exp = Number(form.experience_years);
      if (Number.isNaN(exp) || exp < 0 || exp > 70) {
        setSaveError("Experience years must be a number between 0 and 70.");
        return;
      }
    }
    setSaving(true);
    try {
      const res = await apiPost<{ profile: DoctorProfile; submitted: boolean }>("/api/doctor/onboarding", {
        full_name: form.full_name.trim(),
        qualification: form.qualification.trim(),
        specialty: form.specialty.trim(),
        pmdc_number: form.pmdc_number.trim(),
        clinic_name: form.clinic_name.trim(),
        clinic_address: form.clinic_address.trim() || undefined,
        contact_phone: form.contact_phone.trim() || undefined,
        contact_email: form.contact_email.trim() || undefined,
        experience_years: exp,
        consultation_hours: form.consultation_hours.trim() || undefined,
      });
      setNotice(
        res.profile.verification_status === "verified"
          ? "Profile saved. Your verified status is unchanged because no credential fields changed."
          : "Profile saved and submitted for verification. Clinical features unlock once an administrator approves your PMDC details."
      );
      await load();
      await refreshMe();
    } catch (err) {
      setSaveError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Spinner label="Loading doctor profile…" />;
  if (!data) return <ErrorNote message={error || "Could not load profile"} onRetry={load} />;

  const p = data.profile;
  const verified = p.verification_status === "verified";
  const rejected = p.verification_status === "rejected";
  const pending = p.verification_status === "pending";

  return (
    <div>
      <PageHeader
        title="Profile & verification"
        subtitle="Your professional details are reviewed by an administrator against your PMDC registration. Only verified doctors can access shared patient records, consultations and prescriptions."
      />

      <ErrorNote message={error} onRetry={load} />

      <Card className="mb-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className={`rounded-xl p-2.5 ${verified ? "bg-emerald-50 text-emerald-600" : rejected ? "bg-rose-50 text-rose-600" : "bg-amber-50 text-amber-600"}`}>
              {verified ? <BadgeCheck className="h-6 w-6" /> : rejected ? <XCircle className="h-6 w-6" /> : <Clock className="h-6 w-6" />}
            </span>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-semibold text-navy-900">
                  {verified ? "PMDC verified" : rejected ? "Verification rejected" : p.onboarding_complete ? "Verification pending review" : "Onboarding not submitted"}
                </h2>
                <Badge tone={statusTone(p.verification_status)}>{titleCase(p.verification_status)}</Badge>
              </div>
              <p className="mt-1 max-w-2xl text-xs leading-relaxed text-slate-600">
                {verified
                  ? "Clinical features are unlocked. If you change your name, qualification, specialty, PMDC number or clinic name, your account returns to pending review until an administrator re-verifies it."
                  : rejected
                  ? "An administrator did not approve your credentials. Review the notes below, correct your details and resubmit."
                  : p.onboarding_complete
                  ? "Your credentials have been submitted. Clinical features stay locked until an administrator approves them."
                  : "Fill in the required fields and submit your profile for verification."}
              </p>
              {p.verification_notes && (
                <Alert tone={rejected ? "error" : "info"} className="mt-2">
                  <strong>Administrator notes:</strong> {p.verification_notes}
                </Alert>
              )}
              <p className="mt-2 text-[11px] text-slate-500">
                Doctor code {p.doctor_code} · {data.email}
                {p.submitted_at ? ` · submitted ${fmtDateTime(p.submitted_at)}` : ""}
                {p.reviewed_at ? ` · reviewed ${fmtDateTime(p.reviewed_at)}` : ""}
              </p>
            </div>
          </div>
        </div>
      </Card>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2" title="Professional details">
          <form onSubmit={submit} className="space-y-4">
            {saveError && <Alert tone="error">{saveError}</Alert>}
            {notice && <Alert tone="success">{notice}</Alert>}
            {verified && (
              <Alert tone="warn">
                <ShieldAlert className="mr-1 inline h-4 w-4" />
                Changing credential fields (name, qualification, specialty, PMDC number, clinic name) will require re-verification and
                temporarily lock clinical features.
              </Alert>
            )}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Full name" required hint="Signature on prescriptions must match this name.">
                <Input value={form.full_name} onChange={(e) => set("full_name", e.target.value)} placeholder="e.g. Ahmed Raza" />
              </Field>
              <Field label="PMDC registration number" required>
                <Input value={form.pmdc_number} onChange={(e) => set("pmdc_number", e.target.value.toUpperCase())} placeholder="e.g. 12345-P" />
              </Field>
              <Field label="Qualification" required>
                <Input value={form.qualification} onChange={(e) => set("qualification", e.target.value)} placeholder="e.g. MBBS, FCPS" />
              </Field>
              <Field label="Specialty" required>
                <Input value={form.specialty} onChange={(e) => set("specialty", e.target.value)} placeholder="e.g. Internal Medicine" />
              </Field>
              <Field label="Clinic / hospital name" required>
                <Input value={form.clinic_name} onChange={(e) => set("clinic_name", e.target.value)} placeholder="e.g. Shifa Clinic" />
              </Field>
              <Field label="Experience (years)">
                <Input type="number" min={0} max={70} value={form.experience_years} onChange={(e) => set("experience_years", e.target.value)} />
              </Field>
              <Field label="Clinic address" className="sm:col-span-2">
                <Input value={form.clinic_address} onChange={(e) => set("clinic_address", e.target.value)} placeholder="Street, city" />
              </Field>
              <Field label="Contact phone">
                <Input value={form.contact_phone} onChange={(e) => set("contact_phone", e.target.value)} placeholder="e.g. +92 300 1234567" />
              </Field>
              <Field label="Contact email" hint="Phone or email is required.">
                <Input type="email" value={form.contact_email} onChange={(e) => set("contact_email", e.target.value)} />
              </Field>
              <Field label="Consultation hours" className="sm:col-span-2">
                <Textarea value={form.consultation_hours} onChange={(e) => set("consultation_hours", e.target.value)} placeholder="e.g. Mon–Sat, 5pm–9pm" className="min-h-[60px]" />
              </Field>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-[11px] text-slate-500">
                {verified
                  ? "Saving with unchanged credentials keeps your verified status."
                  : "Saving submits your details to the administrator review queue."}
              </p>
              <Button variant="teal" type="submit" loading={saving}>
                {verified ? <Save className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
                {verified ? "Save profile" : pending ? "Resubmit for verification" : rejected ? "Save & resubmit for verification" : "Submit for verification"}
              </Button>
            </div>
          </form>
        </Card>

        <div className="space-y-6">
          <Card title="Verification history">
            {data.verification_history.length === 0 ? (
              <p className="text-sm text-slate-500">No verification events yet.</p>
            ) : (
              <ul className="space-y-2.5">
                {data.verification_history.map((h) => (
                  <li key={h.id} className="rounded-lg border border-slate-100 px-3 py-2">
                    <div className="flex items-center justify-between gap-2">
                      <Badge tone={statusTone(h.status)}>{titleCase(h.action || h.status)}</Badge>
                      <span className="text-[10px] text-slate-500">{fmtDateTime(h.created_at)}</span>
                    </div>
                    {h.notes && <p className="mt-1 text-xs text-slate-600">{h.notes}</p>}
                    {h.performed_by && <p className="mt-0.5 text-[10px] text-slate-500">by {h.performed_by}</p>}
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Alert tone="info">
            <strong>Status:</strong> {verified ? "Verified" : pending ? "Pending" : rejected ? "Rejected" : "Not submitted"}. An administrator
            reviews your PMDC details from the admin verification screen. You will receive a notification when the decision is made.
          </Alert>
        </div>
      </div>
    </div>
  );
}
