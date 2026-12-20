"use client";

import { Baby, Pencil, Plus, Trash2, UserRound, Users } from "lucide-react";
import { useState } from "react";
import { apiDelete, apiPatch, apiPost, errMsg } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import type { FamilyMember } from "@/lib/types";
import { fmtDate, titleCase } from "@/lib/format";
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

interface FamilyForm {
  full_name: string;
  relation: string;
  date_of_birth: string;
  age_years: string;
  gender: string;
  blood_group: string;
  is_minor: boolean;
  guardian_name: string;
  guardian_consent: boolean;
  notes: string;
}

const EMPTY_FORM: FamilyForm = {
  full_name: "",
  relation: "",
  date_of_birth: "",
  age_years: "",
  gender: "",
  blood_group: "",
  is_minor: false,
  guardian_name: "",
  guardian_consent: false,
  notes: "",
};

const RELATIONS = ["Spouse", "Child", "Parent", "Sibling", "Grandparent", "Other"];

function MemberModal({
  member,
  onClose,
  onDone,
}: {
  member: FamilyMember | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const [form, setForm] = useState<FamilyForm>(() =>
    member
      ? {
          full_name: member.full_name || "",
          relation: member.relation || "",
          date_of_birth: member.date_of_birth || "",
          age_years: member.age_years != null ? String(member.age_years) : "",
          gender: member.gender || "",
          blood_group: member.blood_group || "",
          is_minor: member.is_minor,
          guardian_name: member.guardian_name || "",
          guardian_consent: member.guardian_consent,
          notes: member.notes || "",
        }
      : EMPTY_FORM
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function set<K extends keyof FamilyForm>(key: K, value: FamilyForm[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  const ageNum = form.age_years.trim() === "" ? null : Number(form.age_years);
  const appearsMinor = form.is_minor || (ageNum != null && !Number.isNaN(ageNum) && ageNum < 18);
  const needsGuardian = appearsMinor;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!form.full_name.trim()) {
      setError("Full name is required.");
      return;
    }
    if (!form.relation.trim()) {
      setError("Relation is required.");
      return;
    }
    if (form.age_years.trim() !== "" && (Number.isNaN(ageNum) || (ageNum ?? 0) < 0 || (ageNum ?? 0) > 130)) {
      setError("Please enter a valid age between 0 and 130.");
      return;
    }
    if (needsGuardian && (!form.guardian_name.trim() || !form.guardian_consent)) {
      setError("For a minor profile, guardian name and explicit guardian consent are required.");
      return;
    }
    const payload = {
      full_name: form.full_name.trim(),
      relation: form.relation.trim(),
      date_of_birth: form.date_of_birth || undefined,
      age_years: form.age_years.trim() === "" ? undefined : Number(form.age_years),
      gender: form.gender || undefined,
      blood_group: form.blood_group || undefined,
      is_minor: form.is_minor,
      guardian_name: form.guardian_name.trim() || undefined,
      guardian_consent: form.guardian_consent,
      notes: form.notes.trim() || undefined,
    };
    setBusy(true);
    try {
      if (member) await apiPatch(`/api/patient/family/${member.id}`, payload);
      else await apiPost("/api/patient/family", payload);
      onDone();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open onClose={onClose} title={member ? `Edit ${member.full_name}` : "Add family member"} wide>
      <form onSubmit={submit} className="space-y-4">
        {error && <Alert tone="error">{error}</Alert>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Full name" required>
            <Input value={form.full_name} onChange={(e) => set("full_name", e.target.value)} placeholder="e.g. Ayesha Khan" />
          </Field>
          <Field label="Relation" required>
            <Input list="relation-options" value={form.relation} onChange={(e) => set("relation", e.target.value)} placeholder="e.g. Daughter" />
            <datalist id="relation-options">
              {RELATIONS.map((r) => (
                <option key={r} value={r} />
              ))}
            </datalist>
          </Field>
          <Field label="Date of birth">
            <Input type="date" value={form.date_of_birth} onChange={(e) => set("date_of_birth", e.target.value)} />
          </Field>
          <Field label="Age (years)" hint="If you enter a date of birth, age is calculated. Profiles under 18 are treated as minors.">
            <Input type="number" min={0} max={130} value={form.age_years} onChange={(e) => set("age_years", e.target.value)} />
          </Field>
          <Field label="Gender">
            <Select value={form.gender} onChange={(e) => set("gender", e.target.value)}>
              <option value="">Not specified</option>
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </Select>
          </Field>
          <Field label="Blood group">
            <Select value={form.blood_group} onChange={(e) => set("blood_group", e.target.value)}>
              <option value="">Not known</option>
              {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Notes" className="sm:col-span-2">
            <Textarea value={form.notes} onChange={(e) => set("notes", e.target.value)} placeholder="Anything helpful to remember about this profile" className="min-h-[60px]" />
          </Field>
        </div>
        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
          <Checkbox checked={form.is_minor} onChange={(v) => set("is_minor", v)} label={<span className="text-xs text-slate-700">This is a minor (under 18)</span>} />
          {needsGuardian && (
            <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="Guardian name" required>
                <Input value={form.guardian_name} onChange={(e) => set("guardian_name", e.target.value)} placeholder="Legal guardian's full name" />
              </Field>
              <div className="flex items-end pb-2">
                <Checkbox
                  checked={form.guardian_consent}
                  onChange={(v) => set("guardian_consent", v)}
                  label={
                    <span className="text-xs leading-relaxed text-slate-700">
                      I am the parent/legal guardian and I consent to maintaining this minor&apos;s health records on MediFact AI.
                    </span>
                  }
                />
              </div>
            </div>
          )}
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="teal" type="submit" loading={busy}>
            {member ? "Save changes" : "Add member"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}

export default function FamilyPage() {
  const { members, reload, loaded } = useFamily();
  const [modalMember, setModalMember] = useState<FamilyMember | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<FamilyMember | null>(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirmDelete() {
    if (!deleting) return;
    setDeleteBusy(true);
    setError(null);
    try {
      await apiDelete(`/api/patient/family/${deleting.id}?confirm=true`);
      setDeleting(null);
      await reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setDeleteBusy(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Family profiles"
        subtitle="Maintain separate health records for your spouse, children or parents. Each family member's data is isolated and can be shared with doctors separately."
        actions={
          <Button variant="teal" onClick={() => setModalMember(null)}>
            <Plus className="h-4 w-4" /> Add family member
          </Button>
        }
      />

      <ErrorNote message={error} />

      <Alert tone="info" className="mb-4">
        When uploading a document or creating a record, choose the family member under “Viewing” so the record is stored under the right
        profile. Doctor access is granted per profile.
      </Alert>

      {!loaded ? (
        <Spinner label="Loading family profiles…" />
      ) : members.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Users className="h-8 w-8" />}
            title="No family profiles yet"
            message="Add a spouse, child or parent to keep their prescriptions, lab reports and medications separate from your own."
            action={
              <Button variant="teal" onClick={() => setModalMember(null)}>
                <Plus className="h-4 w-4" /> Add family member
              </Button>
            }
          />
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {members.map((m) => (
            <Card key={m.id}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-teal-50 text-teal-700">
                    {m.is_minor ? <Baby className="h-5 w-5" /> : <UserRound className="h-5 w-5" />}
                  </span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-navy-900">{m.full_name}</p>
                    <p className="text-xs text-slate-500">
                      {titleCase(m.relation)} · {m.member_code}
                    </p>
                  </div>
                </div>
                <div className="flex gap-1">
                  <Button size="xs" variant="ghost" onClick={() => setModalMember(m)} title="Edit" aria-label="Edit">
                    <Pencil className="h-3.5 w-3.5" />
                  </Button>
                  <Button size="xs" variant="ghost" onClick={() => setDeleting(m)} title="Delete" aria-label="Delete">
                    <Trash2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
              <dl className="mt-3 space-y-1.5 border-t border-slate-100 pt-3 text-xs">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Age / DOB</dt>
                  <dd className="text-right font-medium">
                    {m.date_of_birth ? fmtDate(m.date_of_birth) : m.age_years != null ? `${m.age_years} yrs` : "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Gender</dt>
                  <dd className="font-medium">{m.gender ? titleCase(m.gender) : "—"}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-500">Blood group</dt>
                  <dd className="font-medium">{m.blood_group || "Not recorded"}</dd>
                </div>
                {m.is_minor && (
                  <div className="flex items-start justify-between gap-3">
                    <dt className="text-slate-500">Guardian</dt>
                    <dd className="text-right font-medium">
                      {m.guardian_name || "—"} <Badge tone={m.guardian_consent ? "green" : "amber"}>{m.guardian_consent ? "Consent recorded" : "No consent"}</Badge>
                    </dd>
                  </div>
                )}
                {m.notes && (
                  <div className="pt-1">
                    <dt className="sr-only">Notes</dt>
                    <dd className="text-slate-600">{m.notes}</dd>
                  </div>
                )}
              </dl>
            </Card>
          ))}
        </div>
      )}

      {modalMember !== undefined && (
        <MemberModal
          member={modalMember}
          onClose={() => setModalMember(undefined)}
          onDone={() => {
            setModalMember(undefined);
            reload();
          }}
        />
      )}

      {deleting && (
        <Modal
          open
          onClose={() => setDeleting(null)}
          title={`Delete ${deleting.full_name}'s profile?`}
          footer={
            <>
              <Button variant="secondary" onClick={() => setDeleting(null)}>
                Cancel
              </Button>
              <Button variant="danger" loading={deleteBusy} onClick={confirmDelete}>
                <Trash2 className="h-3.5 w-3.5" /> Delete permanently
              </Button>
            </>
          }
        >
          <p className="text-sm leading-relaxed text-slate-700">
            This permanently deletes <strong>{deleting.full_name}</strong>&apos;s family profile together with all of their records uploaded
            files, prescriptions, lab reports, medications, wellness entries, appointments and any doctor access granted for this profile.
          </p>
          <p className="mt-2 text-sm font-medium text-rose-700">This action cannot be undone.</p>
        </Modal>
      )}
    </div>
  );
}
