"use client";

import { AlertCircle, ArrowLeft, HeartPulse, Loader2, Stethoscope, UserRound } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { api, apiPost, errMsg } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Alert, Button, Card, Field, Input } from "@/components/ui";
import SiteFooter from "@/components/SiteFooter";

interface AuthConfig {
  google_oauth_enabled: boolean;
  dev_login_enabled: boolean;
  groq_enabled: boolean;
  ai_mode: "groq" | "local_retrieval";
  ocr: { pdf_text_supported?: boolean; tesseract_available?: boolean; note?: string };
}

function safeNext(raw: string, role: "patient" | "doctor"): string | null {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return null;
  if (raw.startsWith("/login") || raw.startsWith("/api/")) return null;
  if (role === "doctor") return raw.startsWith("/doctor") || raw.startsWith("/access/qr") ? raw : null;
  return raw.startsWith("/patient") ? raw : null;
}

function LoginInner() {
  const router = useRouter();
  const params = useSearchParams();
  const initialRole = params.get("role") === "doctor" ? "doctor" : "patient";
  const rawNext = params.get("next") || "";
  const [role, setRole] = useState<"patient" | "doctor">(initialRole);
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(params.get("error") || null);

  useEffect(() => {
    api<AuthConfig>("/api/auth/config")
      .then(setConfig)
      .catch((e) => setConfigError(errMsg(e)));
    // If already signed in, go straight to the right portal
    api<Me>("/api/auth/me")
      .then((me) => {
        const dest =
          me.role === "doctor"
            ? me.onboarding_complete
              ? "/doctor/overview"
              : "/doctor/profile"
            : me.onboarding_complete
            ? "/patient/overview"
            : "/patient/onboarding";
        router.replace(safeNext(rawNext, me.role) || dest);
      })
      .catch(() => {
        /* not signed in */
      });
  }, [router, rawNext]);

  async function devLogin(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await apiPost<{ user: Me }>("/api/auth/dev-login", {
        email: email.trim(),
        role,
        name: name.trim() || undefined,
      });
      const u = res.user;
      const next = safeNext(rawNext, u.role);
      if (next) {
        router.replace(next);
      } else if (u.role === "doctor") {
        router.replace(u.onboarding_complete ? "/doctor/overview" : "/doctor/profile");
      } else {
        router.replace(u.onboarding_complete ? "/patient/overview" : "/patient/onboarding");
      }
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-gradient-to-b from-navy-50 via-slate-50 to-white">
      <header className="px-4 py-5 sm:px-6">
        <Link href="/" className="inline-flex items-center gap-2 text-navy-900">
          <span className="rounded-lg bg-teal-600 p-1.5 text-white">
            <HeartPulse className="h-4 w-4" />
          </span>
          <span className="text-sm font-semibold">MediFact AI</span>
        </Link>
      </header>
      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 pb-14 sm:px-0">
        <div className="mb-5 text-center">
          <h1 className="text-2xl font-semibold tracking-tight text-navy-900">Welcome to MediFact AI</h1>
          <p className="mt-1 text-sm text-slate-500">Choose how you want to sign in.</p>
        </div>

        <Card>
          <div className="mb-5 grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1">
            {(
              [
                { key: "patient", label: "Patient", icon: <UserRound className="h-4 w-4" /> },
                { key: "doctor", label: "Doctor", icon: <Stethoscope className="h-4 w-4" /> },
              ] as const
            ).map((r) => (
              <button
                key={r.key}
                type="button"
                onClick={() => {
                  setRole(r.key);
                  setError(null);
                }}
                className={`flex items-center justify-center gap-1.5 rounded-md px-3 py-2 text-sm font-medium transition ${
                  role === r.key ? "bg-white text-navy-900 shadow-sm" : "text-slate-500 hover:text-navy-900"
                }`}
              >
                {r.icon}
                {r.label}
              </button>
            ))}
          </div>

          {error && (
            <Alert tone="error" className="mb-4">
              {error}
            </Alert>
          )}
          {configError && (
            <Alert tone="error" className="mb-4">
              {configError}
            </Alert>
          )}

          {config?.google_oauth_enabled && (
            <div className="mb-4">
              <a
                href={`/api/auth/google/start?role=${role}`}
                className="btn-base w-full border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-navy-900 hover:bg-slate-50"
              >
                <svg viewBox="0 0 24 24" className="h-4 w-4" aria-hidden="true">
                  <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.77h3.57c2.08-1.92 3.27-4.74 3.27-8.1Z" />
                  <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84A11 11 0 0 0 12 23Z" />
                  <path fill="#FBBC05" d="M5.84 14.1a6.6 6.6 0 0 1 0-4.2V7.06H2.18a11 11 0 0 0 0 9.88l3.66-2.84Z" />
                  <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1A11 11 0 0 0 2.18 7.06l3.66 2.84C6.71 7.3 9.14 5.38 12 5.38Z" />
                </svg>
                Continue with Google ({role})
              </a>
              {config.dev_login_enabled && (
                <div className="my-4 flex items-center gap-3 text-[11px] uppercase tracking-wide text-slate-400">
                  <span className="h-px flex-1 bg-slate-200" />
                  or use dev login
                  <span className="h-px flex-1 bg-slate-200" />
                </div>
              )}
            </div>
          )}

          {config ? (
            config.dev_login_enabled ? (
              <form onSubmit={devLogin} className="space-y-3.5">
                <Field label="Email address" required>
                  <Input
                    type="email"
                    required
                    autoComplete="email"
                    placeholder={role === "doctor" ? "dr.ayesha@example.com" : "sara@example.com"}
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                </Field>
                <Field label="Display name" hint="Optional for a new account; existing accounts keep their name.">
                  <Input
                    type="text"
                    placeholder={role === "doctor" ? "Ayesha Khan" : "Sara Ahmed"}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </Field>
                <Button type="submit" variant="teal" size="md" loading={busy} className="w-full">
                  {busy ? "Signing in…" : `Continue as ${role}`}
                </Button>
                <p className="text-center text-[11px] leading-relaxed text-slate-500">
                  Dev login is for local development and synthetic testing. Disable it with{" "}
                  <code className="rounded bg-slate-100 px-1">ALLOW_DEV_LOGIN=false</code> in production.
                </p>
              </form>
            ) : (
              <Alert tone="info">
                Dev login is disabled on this server. Sign in with Google to continue.
              </Alert>
            )
          ) : !configError ? (
            <div className="flex items-center justify-center gap-2 py-6 text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin" /> Loading sign-in options…
            </div>
          ) : null}
        </Card>

        {config && (
          <div className="mt-4 space-y-1 text-center text-[11px] text-slate-500">
            <p>
              AI mode: <span className="font-medium text-navy-800">{config.ai_mode === "groq" ? "Groq enabled" : "Local deterministic retrieval (no AI key configured)"}</span>
            </p>
            <p>
              OCR:{" "}
              <span className="font-medium text-navy-800">
                {config.ocr?.tesseract_available
                  ? "PDF text + image OCR ready"
                  : config.ocr?.pdf_text_supported
                  ? "PDF text layer ready · image OCR unavailable (Tesseract not installed)"
                  : "unavailable"}
              </span>
            </p>
          </div>
        )}

        <div className="mt-6 text-center">
          <Link href="/" className="inline-flex items-center gap-1 text-xs font-medium text-slate-500 hover:text-navy-900">
            <ArrowLeft className="h-3.5 w-3.5" /> Back to home
          </Link>
        </div>

        {params.get("error") && (
          <p className="mt-3 flex items-center justify-center gap-1.5 text-center text-xs text-rose-600">
            <AlertCircle className="h-3.5 w-3.5" /> {params.get("error")}
          </p>
        )}
      </main>
      <SiteFooter className="border-slate-200/80 bg-white/60" />
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={<div className="flex min-h-screen items-center justify-center text-sm text-slate-500">Loading…</div>}>
      <LoginInner />
    </Suspense>
  );
}
