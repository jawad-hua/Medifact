"use client";

import { BadgeCheck, KeyRound, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { api, errMsg, qs } from "@/lib/api";
import type { DoctorProfile } from "@/lib/types";
import { fmtDateTime, statusTone, titleCase } from "@/lib/format";
import {
  Alert,
  Badge,
  Button,
  Card,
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
import SiteFooter from "@/components/SiteFooter";

type AdminDoctor = DoctorProfile & { email: string | null };
type Decision = "verified" | "rejected";

function AdminInfo({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 whitespace-pre-wrap text-sm text-slate-800">{value || "—"}</dd>
    </div>
  );
}

export default function AdminPage() {
  const [keyInput, setKeyInput] = useState("");
  const [key, setKey] = useState("");
  const [statusFilter, setStatusFilter] = useState("pending");
  const [items, setItems] = useState<AdminDoctor[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [reviewTarget, setReviewTarget] = useState<{ doctor: AdminDoctor; decision: Decision } | null>(null);
  const [reviewNotes, setReviewNotes] = useState("");
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);

  const load = useCallback(async (adminKey: string, status: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await api<{ items: AdminDoctor[] }>(
        `/api/admin/doctors${qs({ status: status || undefined })}`,
        { method: "GET", headers: { "X-Admin-Key": adminKey } }
      );
      setItems(data.items);
    } catch (e) {
      setError(errMsg(e));
      setItems([]);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!key) return;
    load(key, statusFilter);
  }, [key, statusFilter, load]);

  function submitKey(e: React.FormEvent) {
    e.preventDefault();
    const k = keyInput.trim();
    if (!k) {
      setError("Enter the admin API key.");
      return;
    }
    setNotice(null);
    setError(null);
    if (k === key) {
      load(k, statusFilter);
    } else {
      setKey(k);
    }
  }

  function openReview(doctor: AdminDoctor, decision: Decision) {
    setReviewTarget({ doctor, decision });
    setReviewNotes("");
    setReviewError(null);
  }

  function closeReview() {
    if (reviewBusy) return;
    setReviewTarget(null);
  }

  async function confirmReview() {
    if (!reviewTarget) return;
    setReviewError(null);
    if (reviewTarget.decision === "rejected" && !reviewNotes.trim()) {
      setReviewError("Add a note explaining why verification was rejected so the doctor knows what to correct.");
      return;
    }
    setReviewBusy(true);
    try {
      await api<AdminDoctor>(`/api/admin/doctors/${reviewTarget.doctor.id}/review`, {
        method: "POST",
        headers: { "X-Admin-Key": key },
        json: { status: reviewTarget.decision, notes: reviewNotes.trim() || undefined },
      });
      const name = reviewTarget.doctor.full_name || reviewTarget.doctor.email || "Doctor";
      setNotice(
        reviewTarget.decision === "verified"
          ? `${name} approved — the doctor can now access clinical features. A notification was sent.`
          : `${name} rejected — the doctor has been notified and can correct their details and resubmit.`
      );
      setReviewTarget(null);
      await load(key, statusFilter);
    } catch (e) {
      setReviewError(errMsg(e));
    } finally {
      setReviewBusy(false);
    }
  }

  return (
    <div className="min-h-screen">
      <header className="border-b border-navy-800 bg-navy-900 text-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <span className="rounded-lg bg-teal-500 p-1.5 text-white">
              <ShieldCheck className="h-[18px] w-[18px]" />
            </span>
            <span>
              <span className="block text-sm font-semibold tracking-tight">MediFact AI — Admin</span>
              <span className="block text-[10px] uppercase tracking-wider text-navy-300">Doctor verification console</span>
            </span>
          </div>
          <a href="/" className="tap-target text-xs text-navy-200 hover:text-white">
            Back to MediFact
          </a>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-4 py-6 sm:px-6">
        <PageHeader
          title="Doctor verification"
          subtitle="Review doctor PMDC credentials and approve or reject access to clinical features. Every decision is recorded in the doctor's verification history and the doctor is notified."
        />

        <Card className="mb-6">
          <form onSubmit={submitKey} className="flex flex-wrap items-end gap-2">
            <Field
              label="Admin API key"
              required
              hint="Kept only in this page's memory and sent as the X-Admin-Key header on each request."
              className="min-w-[240px] flex-1"
            >
              <Input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder="Enter ADMIN_API_KEY"
                autoComplete="off"
              />
            </Field>
            <Button variant="primary" type="submit" loading={loading}>
              <KeyRound className="h-4 w-4" /> Load doctors
            </Button>
            {key && (
              <Button variant="secondary" type="button" onClick={() => load(key, statusFilter)} disabled={loading}>
                <RefreshCw className="h-4 w-4" /> Refresh
              </Button>
            )}
          </form>
          <p className="mt-2 text-[11px] leading-relaxed text-slate-500">
            Admin access uses a shared secret header ({`X-Admin-Key`}). For production, place this behind SSO or reverse-proxy
            authentication.
          </p>
        </Card>

        <ErrorNote message={error} onRetry={key ? () => load(key, statusFilter) : undefined} />
        {notice && (
          <Alert tone="success" className="mb-4">
            {notice}
          </Alert>
        )}

        {key ? (
          <>
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm text-slate-600">
                {loading ? "Loading…" : `${items.length} doctor profile${items.length === 1 ? "" : "s"}`}
              </p>
              <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="w-auto">
                <option value="">All statuses</option>
                <option value="pending">Pending review</option>
                <option value="verified">Verified</option>
                <option value="rejected">Rejected</option>
              </Select>
            </div>

            {loading && items.length === 0 ? (
              <Spinner label="Loading doctor profiles…" />
            ) : items.length === 0 ? (
              <Card>
                <EmptyState
                  icon={<ShieldCheck className="h-8 w-8" />}
                  title="No doctor profiles"
                  message="No doctor profiles match this filter. Try switching to another status."
                />
              </Card>
            ) : (
              <div className="space-y-3">
                {items.map((d) => {
                  const status = d.verification_status;
                  return (
                    <div key={d.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <h3 className="text-sm font-semibold text-navy-900">{d.full_name || "Unnamed doctor"}</h3>
                            <Badge tone={statusTone(status)}>{titleCase(status)}</Badge>
                            {d.onboarding_complete && <Badge tone="slate">Onboarding complete</Badge>}
                          </div>
                          <p className="mt-0.5 break-all text-xs text-slate-500">
                            {d.email || "No email"} · {d.doctor_code}
                          </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          {status === "pending" && (
                            <>
                              <Button size="xs" variant="teal" onClick={() => openReview(d, "verified")}>
                                <BadgeCheck className="h-3.5 w-3.5" /> Approve
                              </Button>
                              <Button size="xs" variant="danger" onClick={() => openReview(d, "rejected")}>
                                <XCircle className="h-3.5 w-3.5" /> Reject
                              </Button>
                            </>
                          )}
                          {status === "rejected" && (
                            <Button size="xs" variant="teal" onClick={() => openReview(d, "verified")}>
                              <BadgeCheck className="h-3.5 w-3.5" /> Approve
                            </Button>
                          )}
                          {status === "verified" && (
                            <Button size="xs" variant="secondary" onClick={() => openReview(d, "rejected")}>
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </Button>
                          )}
                        </div>
                      </div>

                      <dl className="mt-3 grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 sm:grid-cols-2 lg:grid-cols-3">
                        <AdminInfo label="Specialty" value={d.specialty} />
                        <AdminInfo label="Qualification" value={d.qualification} />
                        <AdminInfo label="PMDC number" value={d.pmdc_number} />
                        <AdminInfo label="Clinic / hospital" value={d.clinic_name} />
                        <AdminInfo label="Clinic address" value={d.clinic_address} />
                        <AdminInfo label="Experience" value={d.experience_years != null ? `${d.experience_years} years` : "—"} />
                        <AdminInfo label="Contact phone" value={d.contact_phone} />
                        <AdminInfo label="Contact email" value={d.contact_email || d.email} />
                        <AdminInfo label="Submitted" value={d.submitted_at ? fmtDateTime(d.submitted_at) : "—"} />
                        <AdminInfo label="Reviewed" value={d.reviewed_at ? fmtDateTime(d.reviewed_at) : "—"} />
                        <AdminInfo label="Consultation hours" value={d.consultation_hours} />
                      </dl>

                      {d.verification_notes && (
                        <Alert tone={status === "rejected" ? "warn" : "info"} className="mt-3">
                          <strong>Review notes:</strong> {d.verification_notes}
                        </Alert>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </>
        ) : (
          <Card>
            <EmptyState
              icon={<KeyRound className="h-8 w-8" />}
              title="Enter the admin key to continue"
              message="The admin key is configured on the backend as ADMIN_API_KEY. It is required for listing doctor profiles and recording verification decisions."
            />
          </Card>
        )}
      </main>
      <SiteFooter className="border-slate-200 bg-slate-50/60" />

      <Modal
        open={Boolean(reviewTarget)}
        onClose={closeReview}
        title={
          reviewTarget
            ? `${reviewTarget.decision === "verified" ? "Approve" : "Reject"} ${reviewTarget.doctor.full_name || reviewTarget.doctor.email || "doctor"}`
            : ""
        }
        footer={
          <>
            <Button variant="secondary" onClick={closeReview} disabled={reviewBusy}>
              Cancel
            </Button>
            <Button
              variant={reviewTarget?.decision === "rejected" ? "danger" : "teal"}
              loading={reviewBusy}
              onClick={confirmReview}
            >
              {reviewTarget?.decision === "verified" ? (
                <>
                  <BadgeCheck className="h-4 w-4" /> Approve &amp; verify
                </>
              ) : (
                <>
                  <XCircle className="h-4 w-4" /> Reject verification
                </>
              )}
            </Button>
          </>
        }
      >
        {reviewTarget && (
          <div className="space-y-3">
            <div className="rounded-lg border border-slate-200 bg-slate-50 px-3.5 py-3 text-xs text-slate-700">
              <p className="text-sm font-semibold text-navy-900">{reviewTarget.doctor.full_name || "Unnamed doctor"}</p>
              <p className="mt-0.5">
                {reviewTarget.doctor.email || "No email"} · {reviewTarget.doctor.doctor_code}
              </p>
              <p className="mt-0.5">
                {reviewTarget.doctor.specialty || "Specialty not provided"} · PMDC {reviewTarget.doctor.pmdc_number || "—"} ·{" "}
                {reviewTarget.doctor.clinic_name || "Clinic not provided"}
              </p>
            </div>
            {reviewTarget.decision === "verified" ? (
              <Alert tone="info">
                Approving unlocks clinical features (patient records, consultations, prescriptions and AI briefs) for this doctor. The
                decision is recorded in their verification history and they are notified.
              </Alert>
            ) : (
              <Alert tone="warn">
                Rejecting keeps clinical features locked. The doctor is notified with your notes and can correct their details and
                resubmit. Rejection is also recorded in their verification history.
              </Alert>
            )}
            <Field
              label="Review notes"
              required={reviewTarget.decision === "rejected"}
              hint={
                reviewTarget.decision === "rejected"
                  ? "Explain what needs correcting (e.g. PMDC number mismatch, illegible registration)."
                  : "Optional — e.g. PMDC registration confirmed against the public register."
              }
            >
              <Textarea
                value={reviewNotes}
                onChange={(e) => setReviewNotes(e.target.value)}
                className="min-h-[80px]"
                placeholder={reviewTarget.decision === "rejected" ? "Reason for rejection…" : "Optional verification notes…"}
              />
            </Field>
            {reviewError && <Alert tone="error">{reviewError}</Alert>}
          </div>
        )}
      </Modal>
    </div>
  );
}
