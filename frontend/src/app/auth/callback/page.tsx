"use client";

import { HeartPulse, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, errMsg } from "@/lib/api";
import type { Me } from "@/lib/types";
import SiteFooter from "@/components/SiteFooter";

function CallbackInner() {
  const router = useRouter();
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const token = params.get("token");
    // The backend already set the httpOnly session cookie; verify the session.
    api<Me>("/api/auth/me")
      .then((me) => {
        if (me.role === "doctor") {
          router.replace(me.onboarding_complete ? "/doctor/overview" : "/doctor/profile");
        } else {
          router.replace(me.onboarding_complete ? "/patient/overview" : "/patient/onboarding");
        }
      })
      .catch((e) => setError(errMsg(e) || (token ? "Session could not be established." : "Missing sign-in token.")));
  }, [params, router]);

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-8 text-center shadow-card">
        <span className="mx-auto mb-3 inline-flex rounded-xl bg-teal-600 p-2.5 text-white">
          <HeartPulse className="h-5 w-5" />
        </span>
        <h1 className="text-lg font-semibold text-navy-900">Signing you in…</h1>
        {error ? (
          <>
            <p className="mt-2 text-sm text-rose-600">{error}</p>
            <Link href="/login" className="btn-base mt-4 bg-navy-900 px-4 py-2 text-white hover:bg-navy-800">
              Back to sign in
            </Link>
          </>
        ) : (
          <div className="mt-3 flex items-center justify-center gap-2 text-sm text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-teal-600" /> Establishing your secure session…
          </div>
        )}
      </div>
      <SiteFooter className="mt-6 border-0 bg-transparent" />
    </div>
  );
}

export default function AuthCallbackPage() {
  return (
    <Suspense fallback={<div className="flex min-h-screen items-center justify-center text-sm text-slate-500">Loading…</div>}>
      <CallbackInner />
    </Suspense>
  );
}
