import {
  ArrowRight,
  CheckCircle2,
  FileCheck2,
  HeartPulse,
  History,
  Lock,
  Pill,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Upload,
  UserRound,
} from "lucide-react";
import Link from "next/link";

const patientFeatures = [
  { icon: <Upload className="h-4 w-4" />, title: "Upload any medical document", text: "Prescriptions, lab reports, radiology reports, discharge summaries — PDFs or images." },
  { icon: <FileCheck2 className="h-4 w-4" />, title: "You verify every extracted value", text: "Extracted details are only proposals. Nothing becomes a medical fact until you check and confirm it." },
  { icon: <Pill className="h-4 w-4" />, title: "Medication schedules you control", text: "Create reminders only from verified instructions, with explicit timings you confirm. Track today's doses and adherence." },
  { icon: <Sparkles className="h-4 w-4" />, title: "Ask your own records", text: "Answers with sources and dates from your records only — or a clear 'not found'. Emergency phrases escalate immediately." },
  { icon: <ShieldCheck className="h-4 w-4" />, title: "Consent-based doctor access", text: "Share full or selected records, per family member, with expiry and instant revoke. Every access is logged." },
  { icon: <History className="h-4 w-4" />, title: "A single medical timeline", text: "Records, prescriptions, labs, consultations and clinician-confirmed conditions in one chronological view." },
];

const doctorFeatures = [
  { icon: <Stethoscope className="h-4 w-4" />, title: "Verified clinicians only", text: "PMDC details are reviewed before clinical features unlock. Credential edits trigger re-verification." },
  { icon: <UserRound className="h-4 w-4" />, title: "Authorized patient overview", text: "Review shared records, labs, medications and consultations within the exact scope the patient granted." },
  { icon: <FileCheck2 className="h-4 w-4" />, title: "Electronically signed prescriptions", text: "Draft, edit, sign with your registered name. Signed prescriptions become part of the patient's record. Revisions create new versions." },
  { icon: <Sparkles className="h-4 w-4" />, title: "AI consultation brief (optional)", text: "An organized brief of authorized records with sources and data gaps — never a diagnosis or prescription." },
];

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-white">
      <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2.5 text-navy-900">
            <img src="/logo.png" alt="MediFact AI logo" className="h-10 w-10 rounded-xl object-contain" />
            <span>
              <span className="block text-base font-semibold leading-tight tracking-tight">MediFact AI</span>
              <span className="block text-[10px] uppercase tracking-[0.16em] text-slate-500">Health records, verified</span>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Link href="/login?role=doctor" className="hidden rounded-lg px-3 py-2 text-sm font-medium text-navy-800 hover:bg-slate-100 sm:inline-flex">
              Doctor sign in
            </Link>
            <Link href="/login?role=patient" className="btn-base bg-navy-900 px-4 py-2 text-white hover:bg-navy-800">
              Open patient portal
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden bg-gradient-to-b from-navy-50 via-white to-white">
        <div className="mx-auto grid grid-cols-1 max-w-6xl gap-10 px-4 py-14 sm:px-6 lg:grid-cols-[1.1fr_0.9fr] lg:py-20">
          <div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-teal-200 bg-teal-50 px-3 py-1 text-xs font-medium text-teal-800">
              <Lock className="h-3 w-3" /> Free · Open-source · Consent-first
            </span>
            <h1 className="mt-4 text-3xl font-semibold leading-tight tracking-tight text-navy-900 sm:text-5xl">
              Your health records,
              <span className="text-teal-700"> verified by you</span>, shared only with your consent.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-slate-600">
              MediFact AI brings your prescriptions, laboratory reports and consultations into one organized timeline — with
              human-in-the-loop verification, honest AI that never invents facts, and a doctor portal built around explicit,
              revocable consent.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href="/login?role=patient" className="btn-base bg-teal-600 px-6 py-2.5 text-sm text-white hover:bg-teal-700">
                <UserRound className="h-4 w-4" /> I am a patient
              </Link>
              <Link href="/login?role=doctor" className="btn-base border border-slate-300 bg-white px-6 py-2.5 text-sm text-navy-900 hover:bg-slate-50">
                <Stethoscope className="h-4 w-4" /> I am a doctor
              </Link>
            </div>
            <ul className="mt-8 grid grid-cols-1 gap-2 text-sm text-slate-600 sm:grid-cols-2">
              {[
                "Patient-controlled records",
                "Consent-based sharing",
                "Urdu & English assistant",
                "Full access audit trail",
              ].map((t) => (
                <li key={t} className="flex items-center gap-2">
                  <CheckCircle2 className="h-4 w-4 text-teal-600" /> {t}
                </li>
              ))}
            </ul>
          </div>
          <div className="relative">
            <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-xl shadow-navy-900/5">
              <div className="flex items-center justify-between border-b border-slate-100 pb-3">
                <p className="text-sm font-semibold text-navy-900">The MediFact loop</p>
                <span className="rounded-full bg-navy-900 px-2 py-0.5 text-[10px] font-medium text-white">Human-in-the-loop</span>
              </div>
              <ol className="mt-4 space-y-4">
                {[
                  { n: "1", t: "Upload", d: "A prescription, lab report or discharge summary." },
                  { n: "2", t: "Extract (proposal)", d: "Document text is read, then structured fields are proposed and stored separately as unverified." },
                  { n: "3", t: "You verify", d: "Check and correct every value. Only then is it saved as verified." },
                  { n: "4", t: "Act", d: "Confirm medication schedules, view trends, ask your assistant." },
                  { n: "5", t: "Share on your terms", d: "Grant a verified doctor full or selected access, with expiry and audit trail." },
                ].map((step) => (
                  <li key={step.n} className="flex gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-teal-600 text-[11px] font-semibold text-white">
                      {step.n}
                    </span>
                    <div>
                      <p className="text-sm font-medium text-navy-900">{step.t}</p>
                      <p className="text-xs leading-relaxed text-slate-500">{step.d}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <h2 className="text-2xl font-semibold tracking-tight text-navy-900">For patients</h2>
        <p className="mt-1 max-w-2xl text-sm text-slate-600">
          Everything you need to keep your medical history accurate and portable.
        </p>
        <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {patientFeatures.map((f) => (
            <div key={f.title} className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
              <span className="inline-flex rounded-lg bg-teal-50 p-2 text-teal-700">{f.icon}</span>
              <h3 className="mt-3 text-sm font-semibold text-navy-900">{f.title}</h3>
              <p className="mt-1 text-xs leading-relaxed text-slate-600">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="border-y border-slate-200 bg-navy-900 py-12 text-white">
        <div className="mx-auto max-w-6xl px-4 sm:px-6">
          <h2 className="text-2xl font-semibold tracking-tight">For verified doctors</h2>
          <p className="mt-1 max-w-2xl text-sm text-navy-200">
            A clean clinical view of exactly what your patient chose to share — no more, no less.
          </p>
          <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {doctorFeatures.map((f) => (
              <div key={f.title} className="rounded-xl border border-navy-700 bg-navy-800/60 p-4">
                <span className="inline-flex rounded-lg bg-teal-500/20 p-2 text-teal-300">{f.icon}</span>
                <h3 className="mt-3 text-sm font-semibold text-white">{f.title}</h3>
                <p className="mt-1 text-xs leading-relaxed text-navy-200">{f.text}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
        <div className="rounded-2xl border border-teal-200 bg-teal-50/60 p-6 sm:p-8">
          <h2 className="text-lg font-semibold text-navy-900">Built for trust</h2>
          <div className="mt-4 grid grid-cols-1 gap-4 text-sm text-slate-700 sm:grid-cols-3">
            <p>
              <strong className="text-navy-900">Grounded answers.</strong> Every assistant response cites your own records or clearly
              says when information is not found — never invented.
            </p>
            <p>
              <strong className="text-navy-900">Safety first.</strong> Emergency phrases escalate immediately. Outputs are screened,
              and the assistant never diagnoses or prescribes.
            </p>
            <p>
              <strong className="text-navy-900">You stay in control.</strong> Unverified extractions are never treated as facts,
              never used for medication schedules, and never shared as verified data.
            </p>
          </div>
        </div>
      </section>

      <footer className="border-t border-slate-200 bg-white py-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-4 text-center text-xs text-slate-500 sm:flex-row sm:items-start sm:px-6 sm:text-left">
          <div>
            <p className="font-semibold text-slate-700">MediFact AI</p>
            <p className="mt-0.5">Free and open-source-friendly healthcare record management.</p>
          </div>
          <div className="sm:text-right">
            <p>Not a substitute for professional medical advice, diagnosis or treatment.</p>
            <p className="mt-0.5">&copy; 2026 MediFact. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  );
}
