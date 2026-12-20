"use client";

import {
  Activity as AuditIcon,
  Ban,
  Check,
  CheckCircle2,
  Copy,
  Mail,
  QrCode,
  Share2,
  ShieldCheck,
  X,
} from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errMsg, qs } from "@/lib/api";
import { useFamily } from "@/lib/useFamily";
import FamilySelect from "@/components/FamilySelect";
import type { AccessPermission } from "@/lib/types";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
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

type Tab = "grants" | "invitations" | "qr" | "audit";

const TABS: { key: Tab; label: string; icon: React.ReactNode }[] = [
  { key: "grants", label: "Doctor access", icon: <ShieldCheck className="h-4 w-4" /> },
  { key: "invitations", label: "Invitations", icon: <Mail className="h-4 w-4" /> },
  { key: "qr", label: "QR sharing", icon: <QrCode className="h-4 w-4" /> },
  { key: "audit", label: "Access log", icon: <AuditIcon className="h-4 w-4" /> },
];

interface DoctorOption {
  id: string;
  doctor_code: string;
  full_name: string | null;
  specialty: string | null;
  qualification: string | null;
  clinic_name: string | null;
  clinic_address: string | null;
  consultation_hours: string | null;
  pmdc_number: string | null;
}

interface RecordOption {
  id: string;
  record_code: string;
  title: string;
  category: string;
  document_date: string | null;
  processing_status: string;
  family_profile_id: string | null;
}

interface AuditItem {
  id: string;
  action: string;
  actor_role: string | null;
  actor_label: string;
  permission_id: string | null;
  resource_type: string | null;
  resource_id: string | null;
  detail: string | null;
  created_at: string | null;
}

interface InvitationItem {
  id: string;
  invite_code: string;
  patient_name: string | null;
  note: string | null;
  status: string;
  created_at: string | null;
  expires_at: string | null;
  expired: boolean;
  doctor: { id: string; full_name: string | null; specialty: string | null; clinic_name: string | null; verification_status: string } | null;
}

interface QrItem {
  id: string;
  token_prefix: string;
  scope: string;
  record_ids: string[];
  expires_at: string | null;
  max_uses: number;
  used_count: number;
  revoked_at: string | null;
  status: string;
  created_at: string | null;
  family_profile_id: string | null;
}

interface QrCreated {
  id: string;
  token: string;
  token_prefix: string;
  qr_data_uri: string;
  redeem_url: string;
  scope: string;
  record_ids: string[];
  expires_at: string | null;
  permission_minutes: number;
  max_uses: number;
  note: string;
}

function localIsoToLocalInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function expiryToIso(value: string): string | undefined {
  if (!value) return undefined;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return undefined;
  return d.toISOString();
}

function RecordPicker({
  records,
  selected,
  onToggle,
  emptyMessage = "No records available for this profile yet.",
}: {
  records: RecordOption[];
  selected: string[];
  onToggle: (id: string, checked: boolean) => void;
  emptyMessage?: string;
}) {
  if (records.length === 0) return <p className="text-xs text-slate-500">{emptyMessage}</p>;
  return (
    <div className="max-h-52 space-y-1.5 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 scrollbar-thin">
      {records.map((r) => (
        <label key={r.id} className="flex cursor-pointer items-start gap-2 rounded-md px-1.5 py-1 hover:bg-white">
          <input
            type="checkbox"
            checked={selected.includes(r.id)}
            onChange={(e) => onToggle(r.id, e.target.checked)}
            className="mt-0.5 h-4 w-4 rounded border-slate-300 accent-teal-600"
          />
          <span className="min-w-0 text-xs">
            <span className="block font-medium text-navy-900">{r.title}</span>
            <span className="block text-slate-500">
              {titleCase(r.category)} · {r.record_code} · {fmtDate(r.document_date)}
            </span>
          </span>
        </label>
      ))}
    </div>
  );
}

function DoctorAccessInner() {
  const sp = useSearchParams();
  const router = useRouter();
  const initialTab = (sp.get("tab") as Tab) || "grants";
  const [tab, setTab] = useState<Tab>(["grants", "invitations", "qr", "audit"].includes(initialTab) ? initialTab : "grants");
  const { members } = useFamily();
  const [error, setError] = useState<string | null>(null);

  // shared lookups
  const [doctors, setDoctors] = useState<DoctorOption[]>([]);

  // ---- grants tab
  const [grants, setGrants] = useState<AccessPermission[]>([]);
  const [grantsLoading, setGrantsLoading] = useState(true);
  const [grantBusyId, setGrantBusyId] = useState<string | null>(null);
  const [gFamily, setGFamily] = useState("");
  const [gRecords, setGRecords] = useState<RecordOption[]>([]);
  const [gForm, setGForm] = useState({ doctor_code: "", scope: "full_records", record_ids: [] as string[], expires_at: "", reason: "" });
  const [gSaving, setGSaving] = useState(false);
  const [gNotice, setGNotice] = useState<string | null>(null);

  // ---- invitations tab
  const [invitations, setInvitations] = useState<InvitationItem[]>([]);
  const [invLoading, setInvLoading] = useState(true);
  const [invBusyId, setInvBusyId] = useState<string | null>(null);
  const [accepting, setAccepting] = useState<InvitationItem | null>(null);
  const [acceptShare, setAcceptShare] = useState(true);
  const [acceptScope, setAcceptScope] = useState<"full_records" | "specific_records">("full_records");
  const [acceptRecords, setAcceptRecords] = useState<RecordOption[]>([]);
  const [acceptSelected, setAcceptSelected] = useState<string[]>([]);
  const [acceptExpiry, setAcceptExpiry] = useState("");
  const [acceptBusy, setAcceptBusy] = useState(false);
  const [acceptError, setAcceptError] = useState<string | null>(null);

  // ---- qr tab
  const [qrList, setQrList] = useState<QrItem[]>([]);
  const [qrLoading, setQrLoading] = useState(true);
  const [qrFamily, setQrFamily] = useState("");
  const [qrRecords, setQrRecords] = useState<RecordOption[]>([]);
  const [qrForm, setQrForm] = useState({
    scope: "specific_records" as "full_records" | "specific_records",
    record_ids: [] as string[],
    expires_in_minutes: "10",
    permission_minutes: "30",
    max_uses: "1",
  });
  const [qrCreating, setQrCreating] = useState(false);
  const [qrCreated, setQrCreated] = useState<QrCreated | null>(null);
  const [copied, setCopied] = useState(false);

  // ---- audit tab
  const [audit, setAudit] = useState<AuditItem[]>([]);
  const [auditLoading, setAuditLoading] = useState(false);

  const loadGrants = useCallback(async () => {
    setGrantsLoading(true);
    try {
      const data = await apiGet<{ items: AccessPermission[] }>("/api/patient/access");
      setGrants(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setGrantsLoading(false);
    }
  }, []);

  const loadInvitations = useCallback(async () => {
    setInvLoading(true);
    try {
      const data = await apiGet<{ items: InvitationItem[] }>("/api/patient/invitations");
      setInvitations(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setInvLoading(false);
    }
  }, []);

  const loadQr = useCallback(async () => {
    setQrLoading(true);
    try {
      const data = await apiGet<{ items: QrItem[] }>("/api/patient/access/qr");
      setQrList(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setQrLoading(false);
    }
  }, []);

  const loadAudit = useCallback(async () => {
    setAuditLoading(true);
    try {
      const data = await apiGet<{ items: AuditItem[] }>("/api/patient/access/audit");
      setAudit(data.items);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setAuditLoading(false);
    }
  }, []);

  useEffect(() => {
    loadGrants();
    apiGet<{ items: DoctorOption[] }>("/api/patient/access/doctors")
      .then((d) => setDoctors(d.items))
      .catch(() => undefined);
  }, [loadGrants]);

  useEffect(() => {
    if (tab === "invitations" && invitations.length === 0) loadInvitations();
    if (tab === "qr") loadQr();
    if (tab === "audit") loadAudit();
    if (tab === "grants") loadGrants();
  }, [tab, loadInvitations, loadQr, loadAudit, loadGrants, invitations.length]);

  useEffect(() => {
    let cancelled = false;
    apiGet<{ items: RecordOption[] }>(`/api/patient/records${qs({ limit: 100, family_profile_id: gFamily || undefined })}`)
      .then((d) => {
        if (!cancelled) setGRecords(d.items);
      })
      .catch(() => {
        if (!cancelled) setGRecords([]);
      });
    return () => {
      cancelled = true;
    };
  }, [gFamily]);

  useEffect(() => {
    let cancelled = false;
    apiGet<{ items: RecordOption[] }>(`/api/patient/records${qs({ limit: 100, family_profile_id: qrFamily || undefined })}`)
      .then((d) => {
        if (!cancelled) setQrRecords(d.items);
      })
      .catch(() => {
        if (!cancelled) setQrRecords([]);
      });
    return () => {
      cancelled = true;
    };
  }, [qrFamily]);

  function changeTab(t: Tab) {
    setTab(t);
    setError(null);
    router.replace(`/patient/doctor-access?tab=${t}`);
  }

  // ---- actions
  async function submitGrant(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setGNotice(null);
    if (!gForm.doctor_code) {
      setError("Select a verified doctor to share with.");
      return;
    }
    if (gForm.scope === "specific_records" && gForm.record_ids.length === 0) {
      setError("Select at least one record to share.");
      return;
    }
    setGSaving(true);
    try {
      await apiPost("/api/patient/access/grant", {
        doctor_code: gForm.doctor_code,
        scope: gForm.scope,
        record_ids: gForm.scope === "specific_records" ? gForm.record_ids : undefined,
        family_profile_id: gFamily || undefined,
        expires_at: expiryToIso(gForm.expires_at),
        reason: gForm.reason.trim() || undefined,
      });
      setGNotice("Access granted. The doctor has been notified and can now view only what you selected.");
      setGForm({ doctor_code: "", scope: "full_records", record_ids: [], expires_at: "", reason: "" });
      await loadGrants();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setGSaving(false);
    }
  }

  async function revokeGrant(id: string) {
    if (!window.confirm("Revoke this doctor's access to your records? You can grant it again later.")) return;
    setGrantBusyId(id);
    setError(null);
    try {
      await apiPost(`/api/patient/access/${id}/revoke`);
      await loadGrants();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setGrantBusyId(null);
    }
  }

  function openAccept(inv: InvitationItem) {
    setAccepting(inv);
    setAcceptError(null);
    const verified = inv.doctor?.verification_status === "verified";
    setAcceptShare(verified);
    setAcceptScope("full_records");
    setAcceptSelected([]);
    setAcceptExpiry("");
    apiGet<{ items: RecordOption[] }>(`/api/patient/records${qs({ limit: 100 })}`)
      .then((d) => setAcceptRecords(d.items))
      .catch(() => setAcceptRecords([]));
  }

  async function respondDecline(inv: InvitationItem) {
    if (!window.confirm("Decline this invitation? No records will be shared.")) return;
    setInvBusyId(inv.id);
    setError(null);
    try {
      await apiPost(`/api/patient/invitations/${inv.id}/respond`, { accept: false });
      await loadInvitations();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setInvBusyId(null);
    }
  }

  async function respondAccept(e: React.FormEvent) {
    e.preventDefault();
    if (!accepting) return;
    setAcceptError(null);
    if (acceptShare && acceptScope === "specific_records" && acceptSelected.length === 0) {
      setAcceptError("Select at least one record to share.");
      return;
    }
    setAcceptBusy(true);
    try {
      await apiPost(`/api/patient/invitations/${accepting.id}/respond`, {
        accept: true,
        grant_access: acceptShare,
        scope: acceptScope,
        record_ids: acceptShare && acceptScope === "specific_records" ? acceptSelected : undefined,
        expires_at: acceptShare ? expiryToIso(acceptExpiry) : undefined,
      });
      setAccepting(null);
      await loadInvitations();
      await loadGrants();
      if (acceptShare) setGNotice("Invitation accepted and access granted.");
    } catch (err) {
      setAcceptError(errMsg(err));
    } finally {
      setAcceptBusy(false);
    }
  }

  async function createQr(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (qrForm.scope === "specific_records" && qrForm.record_ids.length === 0) {
      setError("Select at least one record to include in the QR code.");
      return;
    }
    setQrCreating(true);
    try {
      const data = await apiPost<QrCreated>("/api/patient/access/qr", {
        scope: qrForm.scope,
        record_ids: qrForm.scope === "specific_records" ? qrForm.record_ids : undefined,
        family_profile_id: qrFamily || undefined,
        expires_in_minutes: Number(qrForm.expires_in_minutes) || 10,
        permission_minutes: Number(qrForm.permission_minutes) || 30,
        max_uses: Number(qrForm.max_uses) || 1,
      });
      setQrCreated(data);
      setCopied(false);
      setQrForm((f) => ({ ...f, record_ids: [] }));
      await loadQr();
      await loadGrants();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setQrCreating(false);
    }
  }

  async function revokeQr(id: string) {
    if (!window.confirm("Revoke this QR code? It cannot be redeemed afterwards.")) return;
    try {
      await apiPost(`/api/patient/access/qr/${id}/revoke`);
      await loadQr();
    } catch (e) {
      setError(errMsg(e));
    }
  }

  async function copyLink() {
    if (!qrCreated) return;
    try {
      await navigator.clipboard.writeText(qrCreated.redeem_url);
      setCopied(true);
    } catch {
      /* clipboard unavailable */
    }
  }

  return (
    <div>
      <PageHeader
        title="Doctor access & sharing"
        subtitle="You control who sees your records. Access is explicit, scoped, time-limited when you choose, logged, and revocable at any time."
      />

      <div className="mb-4 flex flex-wrap gap-1.5 rounded-lg border border-slate-200 bg-white p-1">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => changeTab(t.key)}
            className={`tap-target inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              tab === t.key ? "bg-navy-900 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t.icon}
            {t.label}
            {t.key === "invitations" && invitations.some((i) => i.status === "pending") && (
              <span className="ml-0.5 rounded-full bg-rose-500 px-1.5 text-[10px] font-semibold text-white">
                {invitations.filter((i) => i.status === "pending").length}
              </span>
            )}
          </button>
        ))}
      </div>

      <ErrorNote message={error} />
      {gNotice && (
        <Alert tone="success" className="mb-4">
          {gNotice}
        </Alert>
      )}

      {tab === "grants" && (
        <div className="space-y-6">
          <Card title="Share records with a verified doctor">
            <form onSubmit={submitGrant} className="space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Field label="Doctor" required hint="Only PMDC-verified doctors can receive shared records.">
                  <Select value={gForm.doctor_code} onChange={(e) => setGForm((f) => ({ ...f, doctor_code: e.target.value }))}>
                    <option value="">Select a doctor…</option>
                    {doctors.map((d) => (
                      <option key={d.id} value={d.doctor_code}>
                        {d.full_name || "Doctor"} — {d.specialty || "General"}{d.clinic_name ? ` · ${d.clinic_name}` : ""} ({d.doctor_code})
                      </option>
                    ))}
                  </Select>
                </Field>
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-600">Whose records</p>
                  <FamilySelect
                    members={members}
                    value={gFamily}
                    onChange={(v) => {
                      setGFamily(v);
                      setGForm((f) => ({ ...f, record_ids: [] }));
                    }}
                  />
                  {members.length === 0 && <p className="text-xs text-slate-500">Your own records (add family profiles to share theirs separately).</p>}
                </div>
                <Field label="Scope">
                  <Select value={gForm.scope} onChange={(e) => setGForm((f) => ({ ...f, scope: e.target.value }))}>
                    <option value="full_records">All records for this profile</option>
                    <option value="specific_records">Only selected records</option>
                  </Select>
                </Field>
                <Field label="Access expires (optional)" hint="Leave empty for access with no expiry. You can revoke anytime.">
                  <Input type="datetime-local" value={gForm.expires_at} onChange={(e) => setGForm((f) => ({ ...f, expires_at: e.target.value }))} min={localIsoToLocalInput(new Date())} />
                </Field>
              </div>
              {gForm.scope === "specific_records" && (
                <Field label="Records to share" required>
                  <RecordPicker
                    records={gRecords}
                    selected={gForm.record_ids}
                    onToggle={(id, checked) =>
                      setGForm((f) => ({ ...f, record_ids: checked ? [...f.record_ids, id] : f.record_ids.filter((x) => x !== id) }))
                    }
                  />
                </Field>
              )}
              <Field label="Reason (optional)">
                <Input value={gForm.reason} onChange={(e) => setGForm((f) => ({ ...f, reason: e.target.value }))} placeholder="e.g. Second opinion on lab results" />
              </Field>
              <div className="flex justify-end">
                <Button variant="teal" type="submit" loading={gSaving}>
                  <Share2 className="h-4 w-4" /> Grant access
                </Button>
              </div>
              <p className="text-[11px] text-slate-500">
                Granting access to a doctor you already share with updates their existing permission (scope, records and expiry) rather than
                creating a duplicate.
              </p>
            </form>
          </Card>

          <Card title="Existing permissions" subtitle="Active, expired and revoked access" padded={false}>
            {grantsLoading ? (
              <Spinner label="Loading permissions…" />
            ) : grants.length === 0 ? (
              <div className="p-6">
                <EmptyState icon={<ShieldCheck className="h-8 w-8" />} title="No doctor access granted yet" message="No doctor can see your records until you share them above, via a QR code, or by accepting an invitation." />
              </div>
            ) : (
              <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Doctor</th>
                      <th>Patient</th>
                      <th>Scope</th>
                      <th>Granted</th>
                      <th>Expires</th>
                      <th>Status</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {grants.map((g) => (
                      <tr key={g.id}>
                        <td>
                          <p className="font-medium text-navy-900">{g.doctor.full_name || "Doctor"}</p>
                          <p className="text-[11px] text-slate-500">
                            {[g.doctor.specialty, g.doctor.clinic_name, g.doctor.doctor_code].filter(Boolean).join(" · ")}
                          </p>
                        </td>
                        <td>
                          {g.family_member ? `${g.family_member.full_name} (${g.family_member.relation})` : "You (primary)"}
                          {g.family_member && <Badge tone="slate" className="ml-1">Family</Badge>}
                        </td>
                        <td>
                          <p className="text-xs">{g.scope === "full_records" ? "All records" : `${g.record_ids.length} selected record(s)`}</p>
                          <p className="text-[11px] text-slate-500">via {titleCase(g.granted_via)}</p>
                        </td>
                        <td className="whitespace-nowrap text-xs">{fmtDateTime(g.granted_at)}</td>
                        <td className="whitespace-nowrap text-xs">{g.expires_at ? fmtDateTime(g.expires_at) : "No expiry"}</td>
                        <td>
                          <Badge tone={statusTone(g.status)}>{titleCase(g.status)}</Badge>
                        </td>
                        <td>
                          {g.status === "active" && (
                            <Button size="xs" variant="danger" loading={grantBusyId === g.id} onClick={() => revokeGrant(g.id)}>
                              <Ban className="h-3.5 w-3.5" /> Revoke
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "invitations" && (
        <div className="space-y-3">
          {invLoading ? (
            <Spinner label="Loading invitations…" />
          ) : invitations.length === 0 ? (
            <Card>
              <EmptyState icon={<Mail className="h-8 w-8" />} title="No invitations" message="When a verified doctor invites your email address, the invitation will appear here for you to accept or decline." />
            </Card>
          ) : (
            invitations.map((inv) => {
              const pending = inv.status === "pending" && !inv.expired;
              return (
                <Card key={inv.id}>
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h3 className="text-sm font-semibold text-navy-900">{inv.doctor?.full_name || "Doctor"}</h3>
                        <Badge tone={inv.expired && inv.status === "pending" ? "red" : statusTone(inv.status)}>
                          {inv.expired && inv.status === "pending" ? "Expired" : titleCase(inv.status)}
                        </Badge>
                        {inv.doctor && inv.doctor.verification_status !== "verified" && <Badge tone="amber">Doctor pending verification</Badge>}
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {[inv.doctor?.specialty, inv.doctor?.clinic_name].filter(Boolean).join(" · ")}
                      </p>
                      {inv.note && <p className="mt-1.5 text-sm text-slate-700">“{inv.note}”</p>}
                      <p className="mt-1 text-[11px] text-slate-500">
                        Invite code {inv.invite_code} · sent {fmtDateTime(inv.created_at)} · expires {fmtDateTime(inv.expires_at)}
                      </p>
                    </div>
                    {pending && (
                      <div className="flex flex-wrap gap-2">
                        <Button variant="teal" size="sm" onClick={() => openAccept(inv)}>
                          <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                        </Button>
                        <Button variant="secondary" size="sm" loading={invBusyId === inv.id} onClick={() => respondDecline(inv)}>
                          <X className="h-3.5 w-3.5" /> Decline
                        </Button>
                      </div>
                    )}
                  </div>
                </Card>
              );
            })
          )}
        </div>
      )}

      {tab === "qr" && (
        <div className="space-y-6">
          <Card title="Create a short-lived QR code" subtitle="The QR contains only a random token — no medical data. A verified doctor scans or opens the link, signs in, and redeems it for time-limited access.">
            <form onSubmit={createQr} className="space-y-3">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-600">Whose records</p>
                  <FamilySelect members={members} value={qrFamily} onChange={(v) => { setQrFamily(v); setQrForm((f) => ({ ...f, record_ids: [] })); }} />
                  {members.length === 0 && <p className="text-xs text-slate-500">Your own records.</p>}
                </div>
                <Field label="Share">
                  <Select value={qrForm.scope} onChange={(e) => setQrForm((f) => ({ ...f, scope: e.target.value as "full_records" | "specific_records" }))}>
                    <option value="specific_records">Only selected records</option>
                    <option value="full_records">All records for this profile</option>
                  </Select>
                </Field>
                <Field label="QR code validity (minutes)" hint="How long the QR can be redeemed. 1–1440.">
                  <Input type="number" min={1} max={1440} value={qrForm.expires_in_minutes} onChange={(e) => setQrForm((f) => ({ ...f, expires_in_minutes: e.target.value }))} />
                </Field>
                <Field label="Doctor access duration (minutes)" hint="Access expires automatically after this. 1–10080 (7 days).">
                  <Input type="number" min={1} max={10080} value={qrForm.permission_minutes} onChange={(e) => setQrForm((f) => ({ ...f, permission_minutes: e.target.value }))} />
                </Field>
                <Field label="Maximum uses" hint="1–10.">
                  <Input type="number" min={1} max={10} value={qrForm.max_uses} onChange={(e) => setQrForm((f) => ({ ...f, max_uses: e.target.value }))} />
                </Field>
              </div>
              {qrForm.scope === "specific_records" && (
                <Field label="Records to include" required>
                  <RecordPicker
                    records={qrRecords}
                    selected={qrForm.record_ids}
                    onToggle={(id, checked) =>
                      setQrForm((f) => ({ ...f, record_ids: checked ? [...f.record_ids, id] : f.record_ids.filter((x) => x !== id) }))
                    }
                  />
                </Field>
              )}
              <div className="flex justify-end">
                <Button variant="teal" type="submit" loading={qrCreating}>
                  <QrCode className="h-4 w-4" /> Generate QR code
                </Button>
              </div>
            </form>
          </Card>

          {qrCreated && (
            <Card title="QR code ready">
              <div className="flex flex-col gap-4 sm:flex-row">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={qrCreated.qr_data_uri} alt="QR code for doctor access" className="h-48 w-48 shrink-0 self-center rounded-lg border border-slate-200 bg-white p-1.5 sm:self-start" />
                <div className="min-w-0 space-y-2 text-sm">
                  <div className="flex flex-wrap gap-1.5">
                    <Badge tone="teal">{qrCreated.scope === "full_records" ? "All records" : `${qrCreated.record_ids.length} selected record(s)`}</Badge>
                    <Badge tone="slate">Usable until {fmtDateTime(qrCreated.expires_at)}</Badge>
                    <Badge tone="navy">Access lasts {qrCreated.permission_minutes} min</Badge>
                    <Badge tone="slate">Max {qrCreated.max_uses} use(s)</Badge>
                  </div>
                  <p className="text-xs text-slate-600">Ask the doctor to open this link after signing in to MediFact AI:</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <code className="break-all rounded-md bg-slate-100 px-2 py-1 text-[11px] text-navy-900">{qrCreated.redeem_url}</code>
                    <Button size="xs" variant="secondary" onClick={copyLink}>
                      {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />} {copied ? "Copied" : "Copy link"}
                    </Button>
                  </div>
                  <p className="text-[11px] leading-relaxed text-slate-500">{qrCreated.note}</p>
                  <p className="text-[11px] text-slate-500">You can revoke the resulting doctor access or this QR under the lists below / Doctor access tab.</p>
                </div>
              </div>
            </Card>
          )}

          <Card title="Your QR codes" padded={false}>
            {qrLoading ? (
              <Spinner label="Loading QR codes…" />
            ) : qrList.length === 0 ? (
              <div className="p-6">
                <EmptyState icon={<QrCode className="h-8 w-8" />} title="No QR codes created yet" />
              </div>
            ) : (
              <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Token prefix</th>
                      <th>Scope</th>
                      <th>Created</th>
                      <th>Expires</th>
                      <th>Uses</th>
                      <th>Status</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {qrList.map((q) => (
                      <tr key={q.id}>
                        <td className="font-mono text-xs">{q.token_prefix}…</td>
                        <td className="text-xs">{q.scope === "full_records" ? "All records" : `${q.record_ids.length} record(s)`}</td>
                        <td className="whitespace-nowrap text-xs">{fmtDateTime(q.created_at)}</td>
                        <td className="whitespace-nowrap text-xs">{fmtDateTime(q.expires_at)}</td>
                        <td className="text-xs">
                          {q.used_count} / {q.max_uses}
                        </td>
                        <td>
                          <Badge tone={statusTone(q.status)}>{titleCase(q.status)}</Badge>
                        </td>
                        <td>
                          {q.status === "active" && (
                            <Button size="xs" variant="secondary" onClick={() => revokeQr(q.id)}>
                              <Ban className="h-3.5 w-3.5" /> Revoke
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}

      {tab === "audit" && (
        <Card title="Access activity log" subtitle="Every grant, view, download, QR redemption and revocation is recorded." padded={false}>
          {auditLoading ? (
            <Spinner label="Loading access log…" />
          ) : audit.length === 0 ? (
            <div className="p-6">
              <EmptyState icon={<AuditIcon className="h-8 w-8" />} title="No access activity yet" />
            </div>
          ) : (
            <div className="overflow-x-auto focus:outline-none focus-visible:ring-2 focus-visible:ring-teal-600/40" tabIndex={0} role="region" aria-label="Scrollable table">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Who</th>
                    <th>Action</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {audit.map((a) => (
                    <tr key={a.id}>
                      <td className="whitespace-nowrap text-xs">{fmtDateTime(a.created_at)}</td>
                      <td className="text-xs">
                        {a.actor_label}
                        {a.actor_role && <span className="block text-[10px] uppercase tracking-wide text-slate-500">{a.actor_role}</span>}
                      </td>
                      <td>
                        <Badge tone={a.action.includes("revoke") || a.action.includes("deleted") ? "red" : a.action.includes("grant") || a.action.includes("redeem") ? "teal" : "slate"}>
                          {titleCase(a.action)}
                        </Badge>
                      </td>
                      <td className="max-w-md text-xs text-slate-600">{a.detail || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {accepting && (
        <Modal open onClose={() => setAccepting(null)} title={`Accept invitation from ${accepting.doctor?.full_name || "doctor"}`}>
          <form onSubmit={respondAccept} className="space-y-3">
            {acceptError && <Alert tone="error">{acceptError}</Alert>}
            <p className="text-sm text-slate-700">
              Accepting connects you with {accepting.doctor?.full_name || "this doctor"}. No records are shared unless you explicitly allow it
              below.
            </p>
            {accepting.doctor?.verification_status !== "verified" && (
              <Alert tone="warn">This doctor is not verified yet, so you can accept the invitation now but cannot share records until they are verified.</Alert>
            )}
            <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3">
              <Checkbox
                checked={acceptShare}
                disabled={accepting.doctor?.verification_status !== "verified"}
                onChange={setAcceptShare}
                label={<span className="text-xs font-medium text-slate-700">Share my records with this doctor</span>}
              />
            </div>
            {acceptShare && (
              <>
                <Field label="What to share">
                  <Select value={acceptScope} onChange={(e) => setAcceptScope(e.target.value as "full_records" | "specific_records")}>
                    <option value="full_records">All records for my profile</option>
                    <option value="specific_records">Only selected records</option>
                  </Select>
                </Field>
                {acceptScope === "specific_records" && (
                  <Field label="Select records" required>
                    <RecordPicker
                      records={acceptRecords}
                      selected={acceptSelected}
                      onToggle={(id, checked) => setAcceptSelected((s) => (checked ? [...s, id] : s.filter((x) => x !== id)))}
                    />
                  </Field>
                )}
                <Field label="Access expires (optional)">
                  <Input type="datetime-local" value={acceptExpiry} onChange={(e) => setAcceptExpiry(e.target.value)} min={localIsoToLocalInput(new Date())} />
                </Field>
              </>
            )}
            <div className="flex justify-end gap-2 pt-1">
              <Button variant="secondary" onClick={() => setAccepting(null)}>
                Cancel
              </Button>
              <Button variant="teal" type="submit" loading={acceptBusy}>
                <CheckCircle2 className="h-4 w-4" /> {acceptShare ? "Accept & share" : "Accept without sharing"}
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </div>
  );
}

export default function DoctorAccessPage() {
  return (
    <Suspense fallback={<Spinner label="Loading sharing options…" />}>
      <DoctorAccessInner />
    </Suspense>
  );
}
