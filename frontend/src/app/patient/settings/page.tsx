"use client";

import { Download, FileText, Plus, Save, ShieldAlert, Trash2, UserRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { apiDelete, apiGet, apiPatch, errMsg, qs } from "@/lib/api";
import { usePortal } from "@/components/Portal";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { Allergy, Condition, PatientProfile } from "@/lib/types";
import { fmtDate } from "@/lib/format";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  EmptyState,
  ErrorNote,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Spinner,
  Textarea,
} from "@/components/ui";

interface ProfileResponse {
  profile: PatientProfile;
  allergies: Allergy[];
  conditions: Condition[];
  completion?: { percent: number; checks: Record<string, boolean>; missing: string[] };
}

interface ProfileForm {
  full_name: string;
  date_of_birth: string;
  age_years: string;
  gender: string;
  blood_group: string;
  phone: string;
  city: string;
  emergency_contact_name: string;
  emergency_contact_phone: string;
}

interface AllergyRow {
  allergen: string;
  reaction: string;
  severity: string;
}

interface ConditionRow {
  name: string;
  diagnosed_date: string;
  status: string;
  notes: string;
}

const PDF_SECTIONS: { key: string; label: string }[] = [
  { key: "profile", label: "Profile & demographics" },
  { key: "allergies", label: "Known allergies" },
  { key: "conditions", label: "Existing conditions" },
  { key: "medications", label: "Current medications & schedules" },
  { key: "prescriptions", label: "Prescriptions" },
  { key: "labs", label: "Laboratory results" },
  { key: "consultations", label: "Consultations" },
  { key: "timeline", label: "Health timeline" },
  { key: "records", label: "Records list" },
];

export default function SettingsPage() {
  const { me, refreshMe } = usePortal();
  const router = useRouter();
  const { members } = useFamily();

  const [data, setData] = useState<ProfileResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState<ProfileForm>({
    full_name: "",
    date_of_birth: "",
    age_years: "",
    gender: "",
    blood_group: "",
    phone: "",
    city: "",
    emergency_contact_name: "",
    emergency_contact_phone: "",
  });
  const [allergyRows, setAllergyRows] = useState<AllergyRow[]>([]);
  const [conditionRows, setConditionRows] = useState<ConditionRow[]>([]);
  const [saving, setSaving] = useState(false);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);

  const [pdfSections, setPdfSections] = useState<Record<string, boolean>>(() => Object.fromEntries(PDF_SECTIONS.map((s) => [s.key, true])));
  const [pdfFamily, setPdfFamily] = useState("");

  const [showDelete, setShowDelete] = useState(false);
  const [deleteText, setDeleteText] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const applyData = useCallback((res: ProfileResponse) => {
    setData(res);
    const p = res.profile;
    setForm({
      full_name: p.full_name || "",
      date_of_birth: p.date_of_birth || "",
      age_years: p.age_years != null ? String(p.age_years) : "",
      gender: p.gender || "",
      blood_group: p.blood_group || "",
      phone: p.phone || "",
      city: p.city || "",
      emergency_contact_name: p.emergency_contact_name || "",
      emergency_contact_phone: p.emergency_contact_phone || "",
    });
    setAllergyRows(res.allergies.map((a) => ({ allergen: a.allergen, reaction: a.reaction || "", severity: a.severity || "" })));
    setConditionRows(
      res.conditions
        .filter((c) => c.source === "patient_reported")
        .map((c) => ({ name: c.name, diagnosed_date: c.diagnosed_date || "", status: c.status || "active", notes: c.notes || "" }))
    );
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiGet<ProfileResponse>("/api/patient/profile");
      applyData(res);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, [applyData]);

  useEffect(() => {
    load();
  }, [load]);

  function setField<K extends keyof ProfileForm>(key: K, value: string) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    setSaveError(null);
    setSaveNotice(null);
    if (!form.full_name.trim()) {
      setSaveError("Full name is required.");
      return;
    }
    const ageVal = form.age_years.trim() === "" ? null : Number(form.age_years);
    if (ageVal != null && (Number.isNaN(ageVal) || ageVal < 0 || ageVal > 130)) {
      setSaveError("Please enter a valid age between 0 and 130.");
      return;
    }
    setSaving(true);
    try {
      const res = await apiPatch<ProfileResponse>("/api/patient/profile", {
        full_name: form.full_name.trim(),
        date_of_birth: form.date_of_birth || null,
        age_years: ageVal,
        gender: form.gender || null,
        blood_group: form.blood_group || null,
        phone: form.phone.trim() || null,
        city: form.city.trim() || null,
        emergency_contact_name: form.emergency_contact_name.trim() || null,
        emergency_contact_phone: form.emergency_contact_phone.trim() || null,
        known_allergies: allergyRows
          .filter((a) => a.allergen.trim())
          .map((a) => ({ allergen: a.allergen.trim(), reaction: a.reaction.trim() || null, severity: a.severity || null })),
        existing_conditions: conditionRows
          .filter((c) => c.name.trim())
          .map((c) => ({
            name: c.name.trim(),
            diagnosed_date: c.diagnosed_date || null,
            notes: c.notes.trim() || null,
            status: c.status || "active",
          })),
      });
      applyData(res);
      setSaveNotice("Profile saved.");
      await refreshMe();
    } catch (err) {
      setSaveError(errMsg(err));
    } finally {
      setSaving(false);
    }
  }

  const pdfHref = useMemo(() => {
    const params: Record<string, string | undefined> = { family_profile_id: pdfFamily || undefined };
    for (const s of PDF_SECTIONS) params[s.key] = pdfSections[s.key] ? "true" : "false";
    return `/api/patient/summary/pdf${qs(params)}`;
  }, [pdfSections, pdfFamily]);
  const anyPdfSection = PDF_SECTIONS.some((s) => pdfSections[s.key]);

  const clinicianConditions = (data?.conditions || []).filter((c) => c.source !== "patient_reported");

  async function deleteAccount() {
    if (deleteText !== "DELETE") return;
    setDeleteBusy(true);
    setDeleteError(null);
    try {
      await apiDelete("/api/patient/account", { confirm: "DELETE" });
      window.location.href = "/login";
    } catch (e) {
      setDeleteError(errMsg(e));
      setDeleteBusy(false);
    }
  }

  if (loading) return <Spinner label="Loading settings…" />;
  if (!data) return <ErrorNote message={error || "Could not load profile"} onRetry={load} />;

  return (
    <div>
      <PageHeader
        title="Settings & privacy"
        subtitle="Manage your profile, health background, downloadable summaries, data export and account deletion."
      />

      <ErrorNote message={error} onRetry={load} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 space-y-6 lg:col-span-2">
          <Card
            title={
              <span className="flex items-center gap-2">
                <UserRound className="h-4 w-4 text-teal-600" /> Profile & health background
              </span>
            }
            subtitle={`Signed in as ${me.email}${data.profile.patient_code ? ` · Patient code ${data.profile.patient_code}` : ""}`}
          >
            <form onSubmit={saveProfile} className="space-y-4">
              {saveError && <Alert tone="error">{saveError}</Alert>}
              {saveNotice && <Alert tone="success">{saveNotice}</Alert>}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label="Full name" required>
                  <Input value={form.full_name} onChange={(e) => setField("full_name", e.target.value)} />
                </Field>
                <Field label="Date of birth">
                  <Input type="date" value={form.date_of_birth} onChange={(e) => setField("date_of_birth", e.target.value)} />
                </Field>
                <Field label="Age (years)" hint="Used if date of birth is not provided.">
                  <Input type="number" min={0} max={130} value={form.age_years} onChange={(e) => setField("age_years", e.target.value)} />
                </Field>
                <Field label="Gender">
                  <Select value={form.gender} onChange={(e) => setField("gender", e.target.value)}>
                    <option value="">Not specified</option>
                    <option value="male">Male</option>
                    <option value="female">Female</option>
                    <option value="other">Other</option>
                  </Select>
                </Field>
                <Field label="Blood group">
                  <Select value={form.blood_group} onChange={(e) => setField("blood_group", e.target.value)}>
                    <option value="">Not known</option>
                    {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => (
                      <option key={b} value={b}>
                        {b}
                      </option>
                    ))}
                  </Select>
                </Field>
                <Field label="Phone">
                  <Input value={form.phone} onChange={(e) => setField("phone", e.target.value)} placeholder="e.g. +92 300 1234567" />
                </Field>
                <Field label="City">
                  <Input value={form.city} onChange={(e) => setField("city", e.target.value)} placeholder="e.g. Lahore" />
                </Field>
                <Field label="Emergency contact name">
                  <Input value={form.emergency_contact_name} onChange={(e) => setField("emergency_contact_name", e.target.value)} />
                </Field>
                <Field label="Emergency contact phone">
                  <Input value={form.emergency_contact_phone} onChange={(e) => setField("emergency_contact_phone", e.target.value)} />
                </Field>
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Known allergies</p>
                  <Button size="xs" variant="secondary" onClick={() => setAllergyRows((r) => [...r, { allergen: "", reaction: "", severity: "" }])}>
                    <Plus className="h-3 w-3" /> Add allergy
                  </Button>
                </div>
                {allergyRows.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-200 px-3 py-2.5 text-xs text-slate-500">No known allergies listed. Only add what you know — “none known” is different from “not recorded”.</p>
                ) : (
                  <div className="space-y-2">
                    {allergyRows.map((row, idx) => (
                      <div key={idx} className="grid grid-cols-1 gap-2 rounded-lg border border-slate-200 p-2.5 sm:grid-cols-[1fr_1fr_110px_auto]">
                        <Input placeholder="Allergen (e.g. Penicillin)" value={row.allergen} onChange={(e) => setAllergyRows((r) => r.map((x, i) => (i === idx ? { ...x, allergen: e.target.value } : x)))} aria-label="Allergen" />
                        <Input placeholder="Reaction (e.g. rash)" value={row.reaction} onChange={(e) => setAllergyRows((r) => r.map((x, i) => (i === idx ? { ...x, reaction: e.target.value } : x)))} aria-label="Reaction" />
                        <Select value={row.severity} onChange={(e) => setAllergyRows((r) => r.map((x, i) => (i === idx ? { ...x, severity: e.target.value } : x)))} aria-label="Severity">
                          <option value="">Severity</option>
                          <option value="mild">Mild</option>
                          <option value="moderate">Moderate</option>
                          <option value="severe">Severe</option>
                        </Select>
                        <Button size="xs" variant="ghost" onClick={() => setAllergyRows((r) => r.filter((_, i) => i !== idx))} title="Remove allergy" aria-label="Remove allergy">
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Existing conditions (self-reported)</p>
                  <Button size="xs" variant="secondary" onClick={() => setConditionRows((r) => [...r, { name: "", diagnosed_date: "", status: "active", notes: "" }])}>
                    <Plus className="h-3 w-3" /> Add condition
                  </Button>
                </div>
                {conditionRows.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-slate-200 px-3 py-2.5 text-xs text-slate-500">No self-reported conditions.</p>
                ) : (
                  <div className="space-y-2">
                    {conditionRows.map((row, idx) => (
                      <div key={idx} className="grid grid-cols-1 gap-2 rounded-lg border border-slate-200 p-2.5 sm:grid-cols-[1fr_150px_120px_auto]">
                        <Input placeholder="Condition (e.g. Type 2 diabetes)" value={row.name} onChange={(e) => setConditionRows((r) => r.map((x, i) => (i === idx ? { ...x, name: e.target.value } : x)))} aria-label="Condition" />
                        <Input type="date" value={row.diagnosed_date} onChange={(e) => setConditionRows((r) => r.map((x, i) => (i === idx ? { ...x, diagnosed_date: e.target.value } : x)))} aria-label="Diagnosed date" />
                        <Select value={row.status} onChange={(e) => setConditionRows((r) => r.map((x, i) => (i === idx ? { ...x, status: e.target.value } : x)))} aria-label="Status">
                          <option value="active">Active</option>
                          <option value="controlled">Controlled</option>
                          <option value="resolved">Resolved</option>
                        </Select>
                        <Button size="xs" variant="ghost" onClick={() => setConditionRows((r) => r.filter((_, i) => i !== idx))} title="Remove condition" aria-label="Remove condition">
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                        <Input className="sm:col-span-4" placeholder="Notes (optional)" value={row.notes} onChange={(e) => setConditionRows((r) => r.map((x, i) => (i === idx ? { ...x, notes: e.target.value } : x)))} aria-label="Condition notes" />
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {clinicianConditions.length > 0 && (
                <div className="rounded-lg border border-teal-100 bg-teal-50/50 px-3.5 py-3">
                  <p className="text-xs font-semibold text-teal-900">Clinician-confirmed conditions</p>
                  <p className="mt-0.5 text-[11px] text-teal-800">These were recorded by doctors during consultations and are managed by them; they are shown here for reference.</p>
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {clinicianConditions.map((c) => (
                      <Badge key={c.id} tone="teal">
                        {c.name}
                        {c.diagnosed_date ? ` · ${fmtDate(c.diagnosed_date)}` : ""}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex justify-end">
                <Button variant="teal" type="submit" loading={saving}>
                  <Save className="h-4 w-4" /> Save profile
                </Button>
              </div>
            </form>
          </Card>

          <Card
            title={
              <span className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-rose-600" /> Danger zone
              </span>
            }
            subtitle="Permanently delete your MediFact AI patient account."
          >
            <p className="text-sm leading-relaxed text-slate-600">
              Deleting your account removes your profile, all medical records and uploaded files, prescriptions, lab reports, medications,
              wellness entries, family profiles, and revokes all doctor access. This cannot be undone.
            </p>
            <Button variant="danger" className="mt-3" onClick={() => setShowDelete(true)}>
              <Trash2 className="h-4 w-4" /> Delete my account
            </Button>
          </Card>
        </div>

        <div className="space-y-6">
          <Card
            title={
              <span className="flex items-center gap-2">
                <FileText className="h-4 w-4 text-teal-600" /> Medical summary PDF
              </span>
            }
            subtitle="Choose which sections to include, then download a PDF you can share with any doctor."
          >
            <div className="mb-3">
              <FamilySelect members={members} value={pdfFamily} onChange={setPdfFamily} />
            </div>
            <div className="space-y-2">
              {PDF_SECTIONS.map((s) => (
                <Checkbox
                  key={s.key}
                  checked={!!pdfSections[s.key]}
                  onChange={(v) => setPdfSections((p) => ({ ...p, [s.key]: v }))}
                  label={<span className="text-xs text-slate-700">{s.label}</span>}
                />
              ))}
            </div>
            <div className="mt-3">
              {anyPdfSection ? (
                <a href={pdfHref} target="_blank" rel="noreferrer" className="btn-base w-full justify-center bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
                  <Download className="h-4 w-4" /> Download summary PDF
                </a>
              ) : (
                <Alert tone="warn">Select at least one section to include.</Alert>
              )}
            </div>
            <p className="mt-2 text-[11px] text-slate-500">
              Only verified information and your profile are included; extracted text and AI proposals are kept separate. The download is
              logged in your access activity.
            </p>
          </Card>

          <Card
            title={
              <span className="flex items-center gap-2">
                <Download className="h-4 w-4 text-teal-600" /> Export all my data
              </span>
            }
            subtitle="Machine-readable JSON copy of your MediFact AI data."
          >
            <p className="text-xs leading-relaxed text-slate-600">
              Includes your profile, allergies, conditions, medications, prescriptions, lab results, consultations, records metadata,
              activities, family profiles and access permissions.
            </p>
            <a href="/api/patient/export" download className="btn-base mt-3 w-full justify-center border border-slate-300 bg-white px-4 py-2 text-navy-900 hover:bg-slate-50">
              <Download className="h-4 w-4" /> Download JSON export
            </a>
            <p className="mt-2 text-[11px] text-slate-500">This file contains sensitive health data — store it securely.</p>
          </Card>

          <Card title="Privacy model">
            <ul className="space-y-2 text-xs leading-relaxed text-slate-600">
              <li>• Records are extracted and saved as proposals; nothing becomes verified medical information until you confirm it.</li>
              <li>• Only verified doctors you explicitly authorise can view your data, within the scope and expiry you set.</li>
              <li>• Doctor access is logged in the Access log and can be revoked at any time.</li>
              <li>• AI answers are generated only from your own records and list their sources.</li>
            </ul>
          </Card>
        </div>
      </div>

      {showDelete && (
        <Modal
          open
          onClose={() => {
            setShowDelete(false);
            setDeleteText("");
            setDeleteError(null);
          }}
          title="Delete your account permanently?"
          footer={
            <>
              <Button variant="secondary" onClick={() => setShowDelete(false)}>
                Cancel
              </Button>
              <Button variant="danger" loading={deleteBusy} disabled={deleteText !== "DELETE"} onClick={deleteAccount}>
                <Trash2 className="h-4 w-4" /> Delete account
              </Button>
            </>
          }
        >
          <div className="space-y-3">
            {deleteError && <Alert tone="error">{deleteError}</Alert>}
            <p className="text-sm text-slate-700">
              This will immediately and permanently delete your account, records, files, medications, family profiles and doctor access. You
              will be signed out.
            </p>
            <p className="text-sm text-slate-700">
              Type <strong className="font-mono text-rose-700">DELETE</strong> to confirm.
            </p>
            <Input value={deleteText} onChange={(e) => setDeleteText(e.target.value)} placeholder="DELETE" aria-label="Type DELETE to confirm" />
          </div>
        </Modal>
      )}
    </div>
  );
}
