"use client";

import { ArrowRight, QrCode, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { apiPost, errMsg } from "@/lib/api";
import type { AccessPermission } from "@/lib/types";
import { fmtDateTime, titleCase } from "@/lib/format";
import PortalLayout from "@/components/Portal";
import { Alert, Badge, Button, Card, Field, Input, PageHeader, Spinner } from "@/components/ui";

function QrRedeemInner() {
  const searchParams = useSearchParams();
  const tokenFromUrl = searchParams.get("token") || "";
  const [tokenInput, setTokenInput] = useState(tokenFromUrl);
  const [permission, setPermission] = useState<AccessPermission | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (tokenFromUrl) setTokenInput(tokenFromUrl);
  }, [tokenFromUrl]);

  async function redeem(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const t = tokenInput.trim();
    if (!t) {
      setError("Paste the QR token or open the full QR link from the patient.");
      return;
    }
    setBusy(true);
    try {
      const perm = await apiPost<AccessPermission>("/api/access/qr/redeem", { token: t });
      setPermission(perm);
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setPermission(null);
    setTokenInput("");
    setError(null);
  }

  const patientHref = permission
    ? `/doctor/patients/${permission.owner_user_id}${permission.family_profile_id ? `?family_profile_id=${permission.family_profile_id}` : ""}`
    : "#";

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader
        title="Redeem a patient QR code"
        subtitle="A patient can show you a short-lived QR code from their Doctor Access page. Redeeming it grants you time-limited access to the records they chose to share."
      />

      <Alert tone="info" className="mb-4">
        <strong>How it works:</strong> QR codes contain only a short-lived random token — no medical data. You must be a verified doctor signed
        in to redeem one. Access expires automatically and the patient can revoke it at any time. If you were asked to sign in first, reopen
        the QR link after signing in.
      </Alert>

      {permission ? (
        <Card
          title={
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-4 w-4 text-emerald-600" /> Access granted
            </span>
          }
        >
          <div className="space-y-3">
            <Alert tone="success">
              You now have access to <strong>{permission.patient_label || "the patient"}</strong>
              {permission.patient_code ? ` (${permission.patient_code})` : ""}.
            </Alert>
            <dl className="grid grid-cols-1 gap-2 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Patient</dt>
                <dd className="mt-0.5 font-medium text-navy-900">{permission.patient_label || "Patient"}</dd>
              </div>
              <div>
                <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Scope</dt>
                <dd className="mt-0.5">
                  <Badge tone={permission.scope === "full_records" ? "teal" : "amber"}>
                    {permission.scope === "full_records" ? "Full records" : `Selected records (${permission.record_ids.length})`}
                  </Badge>
                </dd>
              </div>
              {permission.family_member && (
                <div>
                  <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Family member</dt>
                  <dd className="mt-0.5">
                    {permission.family_member.full_name} ({permission.family_member.relation})
                  </dd>
                </div>
              )}
              <div>
                <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Access expires</dt>
                <dd className="mt-0.5">{permission.expires_at ? fmtDateTime(permission.expires_at) : "No expiry"}</dd>
              </div>
              <div>
                <dt className="text-[11px] font-medium uppercase tracking-wide text-slate-500">Status</dt>
                <dd className="mt-0.5">
                  <Badge tone="teal">{titleCase(permission.status)}</Badge> <span className="text-xs text-slate-500">via {titleCase(permission.granted_via)}</span>
                </dd>
              </div>
            </dl>
            <p className="text-xs leading-relaxed text-slate-600">
              The patient has been notified and can revoke this access at any time from their Doctor Access page. Access expires
              automatically at the time shown above.
            </p>
            <div className="flex flex-wrap gap-2">
              <Link href={patientHref} className="btn-base bg-teal-600 px-4 py-2 text-white hover:bg-teal-700">
                Open patient <ArrowRight className="h-4 w-4" />
              </Link>
              <Button variant="secondary" onClick={reset}>
                Redeem another code
              </Button>
            </div>
          </div>
        </Card>
      ) : (
        <Card title="Enter QR token">
          <form onSubmit={redeem} className="space-y-3">
            {error && <Alert tone="error">{error}</Alert>}
            {!tokenFromUrl && (
              <Alert tone="info">No token was found in the link. Paste the token shown with the patient&apos;s QR code below.</Alert>
            )}
            <Field label="QR token" required hint="Usually filled automatically from a QR link (…/access/qr?token=…).">
              <Input
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste the token from the QR link"
                autoComplete="off"
                spellCheck={false}
              />
            </Field>
            <Button variant="teal" type="submit" loading={busy} className="w-full">
              <QrCode className="h-4 w-4" /> Redeem QR code
            </Button>
            <p className="text-[11px] leading-relaxed text-slate-500">
              QR codes are single-use or limited-use and expire quickly. If redemption fails, ask the patient to generate a fresh QR code
              from their Doctor Access page.
            </p>
          </form>
        </Card>
      )}
    </div>
  );
}

export default function AccessQrPage() {
  return (
    <PortalLayout role="doctor">
      <Suspense fallback={<Spinner label="Loading QR redemption…" className="min-h-[40vh]" />}>
        <QrRedeemInner />
      </Suspense>
    </PortalLayout>
  );
}
