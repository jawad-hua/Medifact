"use client";

import { Clock, Copy, Mail, Send } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errMsg } from "@/lib/api";
import type { DoctorInvitation } from "@/lib/doctorTypes";
import { fmtDate, fmtDateTime, statusTone, titleCase } from "@/lib/format";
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
  Spinner,
  Textarea,
} from "@/components/ui";

export default function DoctorInvitationsPage() {
  const [items, setItems] = useState<DoctorInvitation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [email, setEmail] = useState("");
  const [patientName, setPatientName] = useState("");
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [created, setCreated] = useState<DoctorInvitation | null>(null);

  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [copyError, setCopyError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const data = await apiGet<{ items: DoctorInvitation[] }>("/api/doctor/invitations");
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

  async function copy(text: string, id: string) {
    setCopyError(null);
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((c) => (c === id ? null : c)), 2000);
    } catch {
      setCopyError("Could not copy automatically — select the code and copy it manually.");
    }
  }

  async function invite(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);
    setCreated(null);
    const trimmed = email.trim();
    if (!trimmed) {
      setFormError("Enter the patient's email address.");
      return;
    }
    setSending(true);
    try {
      const inv = await apiPost<DoctorInvitation>("/api/doctor/invitations", {
        email: trimmed,
        patient_name: patientName.trim() || undefined,
        note: note.trim() || undefined,
      });
      setCreated(inv);
      setEmail("");
      setPatientName("");
      setNote("");
      await load();
    } catch (err) {
      setFormError(errMsg(err));
    } finally {
      setSending(false);
    }
  }

  return (
    <div>
      <PageHeader
        title="Patient invitations"
        subtitle="Invite a patient to connect with you on MediFact AI. An invitation does not share any records — the patient must accept it and explicitly choose what to share."
      />

      <ErrorNote message={error} onRetry={load} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="min-w-0 lg:col-span-2">
          <Card title="Sent invitations" subtitle="Invitations expire after 14 days if not answered.">
            {loading ? (
              <Spinner label="Loading invitations…" />
            ) : items.length === 0 ? (
              <EmptyState
                icon={<Mail className="h-7 w-7" />}
                title="No invitations sent yet"
                message="Send an invitation by email. If the person already has a patient account, they will see a notification and can respond under Doctor Access."
              />
            ) : (
              <ul className="space-y-3">
                {items.map((inv) => (
                  <li key={inv.id} className="rounded-xl border border-slate-200 p-4">
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="truncate text-sm font-semibold text-navy-900">{inv.email}</p>
                          <Badge tone={statusTone(inv.status)}>{titleCase(inv.status)}</Badge>
                        </div>
                        <p className="mt-0.5 text-xs text-slate-500">
                          {inv.patient_name || "Patient name not provided"} · Sent {fmtDateTime(inv.created_at)}
                        </p>
                      </div>
                      <Button
                        size="xs"
                        variant="secondary"
                        onClick={() => copy(inv.invite_code, inv.id)}
                        title="Copy invitation code"
                      >
                        <Copy className="h-3.5 w-3.5" /> {copiedId === inv.id ? "Copied" : "Copy code"}
                      </Button>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-navy-900">{inv.invite_code}</span>
                      <span className="inline-flex items-center gap-1 text-slate-500">
                        <Clock className="h-3 w-3" /> Expires {inv.expires_at ? fmtDateTime(inv.expires_at) : "—"}
                      </span>
                      {inv.responded_at && <span className="text-slate-500">Responded {fmtDateTime(inv.responded_at)}</span>}
                    </div>
                    {inv.note && <p className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 px-3 py-2 text-xs text-slate-700">{inv.note}</p>}
                    {inv.status === "pending" && (
                      <p className="mt-2 text-[11px] text-slate-500">
                        Waiting for the patient to respond. If they do not have an account yet, ask them to sign in with this email address
                        first, then accept under Doctor Access. No records are visible to you until they grant access.
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <div className="space-y-6">
          {copyError && <Alert tone="warn">{copyError}</Alert>}

          {created && (
            <Card title="Invitation created">
              <Alert tone="success">
                Invitation for <strong>{created.email}</strong> is ready.
              </Alert>
              <div className="mt-3 rounded-lg border border-teal-200 bg-teal-50/50 px-3 py-2.5">
                <p className="text-[11px] font-medium uppercase tracking-wide text-teal-800">Invitation code</p>
                <p className="mt-0.5 break-all font-mono text-sm font-semibold text-navy-900">{created.invite_code}</p>
                <Button size="xs" variant="secondary" className="mt-2" onClick={() => copy(created.invite_code, "created")}>
                  <Copy className="h-3.5 w-3.5" /> {copiedId === "created" ? "Copied" : "Copy code"}
                </Button>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-slate-600">
                {created.share_instructions ||
                  "The patient signs in with this email address and accepts the invitation under Doctor Access. No records are shared until the patient explicitly grants access."}
              </p>
              {created.expires_at && <p className="mt-1 text-[11px] text-slate-500">Expires {fmtDate(created.expires_at)}.</p>}
            </Card>
          )}

          <Card title="Invite a patient">
            <form onSubmit={invite} className="space-y-3">
              {formError && <Alert tone="error">{formError}</Alert>}
              <Field label="Patient email" required hint="The patient must sign in with this exact email address.">
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="patient@example.com" />
              </Field>
              <Field label="Patient name (optional)">
                <Input value={patientName} onChange={(e) => setPatientName(e.target.value)} placeholder="e.g. Ayesha Khan" />
              </Field>
              <Field label="Note to patient (optional)">
                <Textarea value={note} onChange={(e) => setNote(e.target.value)} className="min-h-[64px]" placeholder="e.g. Please share your latest lab reports for review." />
              </Field>
              <Button variant="teal" type="submit" loading={sending} className="w-full">
                <Send className="h-4 w-4" /> Send invitation
              </Button>
              <p className="text-[11px] leading-relaxed text-slate-500">
                An invitation only lets the patient connect with you. No records are shared until they accept and explicitly grant access
                — they choose full or selected records and any expiry, and can revoke access at any time.
              </p>
            </form>
          </Card>
        </div>
      </div>
    </div>
  );
}
