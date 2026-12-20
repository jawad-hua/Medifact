"use client";

import { Plus, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, apiPost, errMsg } from "@/lib/api";
import type { PatientProfile } from "@/lib/types";
import { usePortal } from "@/components/Portal";
import { Alert, Button, Card, Field, Input, Select } from "@/components/ui";

interface AllergyForm {
  allergen: string;
  reaction: string;
  severity: string;
}
interface ConditionForm {
  name: string;
  diagnosed_date: string;
  notes: string;
}

export default function PatientOnboardingPage() {
  const router = useRouter();
  const { me, refreshMe } = usePortal();
  const p = me.profile as PatientProfile | null;

  const [fullName, setFullName] = useState(p?.full_name || "");
  const [dob, setDob] = useState(p?.date_of_birth || "");
  const [ageYears, setAgeYears] = useState(p?.age_years != null ? String(p.age_years) : "");
  const [gender, setGender] = useState(p?.gender || "");
  const [bloodGroup, setBloodGroup] = useState(p?.blood_group || "");
  const [phone, setPhone] = useState(p?.phone || "");
  const [city, setCity] = useState(p?.city || "");
  const [ecName, setEcName] = useState(p?.emergency_contact_name || "");
  const [ecPhone, setEcPhone] = useState(p?.emergency_contact_phone || "");
  const [allergies, setAllergies] = useState<AllergyForm[]>([]);
  const [conditions, setConditions] = useState<ConditionForm[]>([]);
  const [loadingExtras, setLoadingExtras] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<{ allergies: { allergen: string; reaction: string | null; severity: string | null }[]; conditions: { name: string; diagnosed_date: string | null; notes: string | null }[] }>(
      "/api/patient/profile"
    )
      .then((data) => {
        setAllergies(
          data.allergies.map((a) => ({ allergen: a.allergen, reaction: a.reaction || "", severity: a.severity || "" }))
        );
        setConditions(
          data.conditions
            .filter((c) => c.notes !== undefined)
            .map((c) => ({ name: c.name, diagnosed_date: c.diagnosed_date || "", notes: c.notes || "" }))
        );
      })
      .catch(() => {
        /* ignore */
      })
      .finally(() => setLoadingExtras(false));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await apiPost("/api/patient/onboarding", {
        full_name: fullName.trim() || undefined,
        date_of_birth: dob || undefined,
        age_years: ageYears !== "" ? Number(ageYears) : undefined,
        gender: gender || undefined,
        blood_group: bloodGroup || undefined,
        phone: phone.trim() || undefined,
        city: city.trim() || undefined,
        emergency_contact_name: ecName.trim() || undefined,
        emergency_contact_phone: ecPhone.trim() || undefined,
        known_allergies: allergies
          .filter((a) => a.allergen.trim())
          .map((a) => ({
            allergen: a.allergen.trim(),
            reaction: a.reaction.trim() || undefined,
            severity: a.severity.trim() || undefined,
          })),
        existing_conditions: conditions
          .filter((c) => c.name.trim())
          .map((c) => ({
            name: c.name.trim(),
            diagnosed_date: c.diagnosed_date || undefined,
            notes: c.notes.trim() || undefined,
          })),
      });
      await refreshMe();
      router.replace("/patient/overview");
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  }

  const canComplete = fullName.trim() && (dob || ageYears !== "") && gender;

  return (
    <div>
      <div className="mb-6">
        <p className="text-xs font-medium uppercase tracking-wide text-teal-700">Welcome{fullName ? `, ${fullName.split(" ")[0]}` : ""}</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight text-navy-900">Set up your patient profile</h1>
        <p className="mt-2 max-w-2xl text-sm leading-relaxed text-slate-600">
          These details form the header of your medical timeline and summary. Everything is optional except your name, date of birth
          or age, and gender — you can edit them later. Nothing here is shared with any doctor until you explicitly grant access.
        </p>
      </div>

      {!canComplete && (
        <Alert tone="info" className="mb-6">
          Completing <strong>Full name</strong>, <strong>Date of birth or age</strong>, and <strong>Gender</strong> finishes onboarding
          and unlocks your dashboard.
        </Alert>
      )}
      {error && (
        <Alert tone="error" className="mb-4">
          {error}
        </Alert>
      )}

      <form onSubmit={submit} className="space-y-6">
        <Card title="Personal details">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="Full name" required className="sm:col-span-2">
              <Input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="e.g. Sara Ahmed" />
            </Field>
            <Field label="Date of birth" hint="YYYY-MM-DD">
              <Input type="date" value={dob} onChange={(e) => setDob(e.target.value)} />
            </Field>
            <Field label="Age (if date of birth unknown)" hint="Used only if date of birth is empty.">
              <Input type="number" min={0} max={130} value={ageYears} onChange={(e) => setAgeYears(e.target.value)} placeholder="e.g. 31" />
            </Field>
            <Field label="Gender" required>
              <Select value={gender} onChange={(e) => setGender(e.target.value)}>
                <option value="">Select…</option>
                <option value="Female">Female</option>
                <option value="Male">Male</option>
                <option value="Other">Other</option>
                <option value="Prefer not to say">Prefer not to say</option>
              </Select>
            </Field>
            <Field label="Blood group">
              <Select value={bloodGroup} onChange={(e) => setBloodGroup(e.target.value)}>
                <option value="">Not known</option>
                {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => (
                  <option key={b} value={b}>
                    {b}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Phone">
              <Input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="03xx-xxxxxxx" />
            </Field>
            <Field label="City">
              <Input value={city} onChange={(e) => setCity(e.target.value)} placeholder="e.g. Lahore" />
            </Field>
            <Field label="Emergency contact name">
              <Input value={ecName} onChange={(e) => setEcName(e.target.value)} placeholder="e.g. Ahmed" />
            </Field>
            <Field label="Emergency contact phone">
              <Input value={ecPhone} onChange={(e) => setEcPhone(e.target.value)} placeholder="03xx-xxxxxxx" />
            </Field>
          </div>
        </Card>

        <Card
          title="Known allergies"
          subtitle="Patient-reported. Recorded as such everywhere — never treated as clinician-confirmed."
          actions={
            <Button
              variant="secondary"
              size="xs"
              onClick={() => setAllergies((a) => [...a, { allergen: "", reaction: "", severity: "" }])}
            >
              <Plus className="h-3.5 w-3.5" /> Add allergy
            </Button>
          }
        >
          {loadingExtras ? (
            <p className="text-xs text-slate-500">Loading…</p>
          ) : allergies.length === 0 ? (
            <p className="text-xs text-slate-500">No allergies added. Absence of a record does not confirm no allergies.</p>
          ) : (
            <div className="space-y-2.5">
              {allergies.map((a, i) => (
                <div key={i} className="grid grid-cols-1 gap-2 sm:grid-cols-[1.2fr_1.2fr_0.8fr_auto]">
                  <Input
                    placeholder="Allergen (e.g. Penicillin)"
                    value={a.allergen}
                    onChange={(e) => setAllergies((prev) => prev.map((x, j) => (j === i ? { ...x, allergen: e.target.value } : x)))}
                  />
                  <Input
                    placeholder="Reaction (e.g. Rash)"
                    value={a.reaction}
                    onChange={(e) => setAllergies((prev) => prev.map((x, j) => (j === i ? { ...x, reaction: e.target.value } : x)))}
                  />
                  <Input
                    placeholder="Severity"
                    value={a.severity}
                    onChange={(e) => setAllergies((prev) => prev.map((x, j) => (j === i ? { ...x, severity: e.target.value } : x)))}
                  />
                  <Button variant="ghost" size="sm" onClick={() => setAllergies((prev) => prev.filter((_, j) => j !== i))} aria-label="Remove allergy">
                    <Trash2 className="h-4 w-4 text-rose-500" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Existing medical conditions"
          subtitle="Patient-reported conditions such as hypothyroidism or asthma."
          actions={
            <Button
              variant="secondary"
              size="xs"
              onClick={() => setConditions((c) => [...c, { name: "", diagnosed_date: "", notes: "" }])}
            >
              <Plus className="h-3.5 w-3.5" /> Add condition
            </Button>
          }
        >
          {conditions.length === 0 ? (
            <p className="text-xs text-slate-500">No conditions added.</p>
          ) : (
            <div className="space-y-2.5">
              {conditions.map((c, i) => (
                <div key={i} className="grid grid-cols-1 gap-2 sm:grid-cols-[1.2fr_0.8fr_1.4fr_auto]">
                  <Input
                    placeholder="Condition name"
                    value={c.name}
                    onChange={(e) => setConditions((prev) => prev.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))}
                  />
                  <Input
                    type="date"
                    value={c.diagnosed_date}
                    onChange={(e) => setConditions((prev) => prev.map((x, j) => (j === i ? { ...x, diagnosed_date: e.target.value } : x)))}
                  />
                  <Input
                    placeholder="Notes (optional)"
                    value={c.notes}
                    onChange={(e) => setConditions((prev) => prev.map((x, j) => (j === i ? { ...x, notes: e.target.value } : x)))}
                  />
                  <Button variant="ghost" size="sm" onClick={() => setConditions((prev) => prev.filter((_, j) => j !== i))} aria-label="Remove condition">
                    <Trash2 className="h-4 w-4 text-rose-500" />
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Card>

        <div className="flex flex-wrap items-center justify-end gap-2">
          <Button type="submit" variant="teal" size="md" loading={busy}>
            {busy ? "Saving…" : "Save & continue to my dashboard"}
          </Button>
        </div>
      </form>
    </div>
  );
}
