"use client";

import {
  Activity as ActivityIcon,
  Bell,
  CalendarClock,
  ClipboardList,
  Clock,
  FileText,
  FlaskConical,
  HeartPulse,
  History,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  Pill,
  QrCode,
  Settings,
  ShieldCheck,
  Sparkles,
  Stethoscope,
  Upload,
  UserRound,
  Users,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, apiPost, errMsg } from "@/lib/api";
import type { Me, NotificationItem } from "@/lib/types";
import { fmtDateTime, statusTone } from "@/lib/format";
import { Badge, Button, Spinner } from "@/components/ui";
import SiteFooter from "@/components/SiteFooter";

interface PortalCtx {
  me: Me;
  refreshMe: () => Promise<void>;
}
const PortalContext = createContext<PortalCtx | null>(null);

export function usePortal(): PortalCtx {
  const ctx = useContext(PortalContext);
  if (!ctx) throw new Error("usePortal must be used inside PortalLayout");
  return ctx;
}

type NavItem = { href: string; label: string; icon: React.ReactNode };

const patientNav: NavItem[] = [
  { href: "/patient/overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { href: "/patient/records", label: "Medical Records", icon: <FileText className="h-4 w-4" /> },
  { href: "/patient/records/upload", label: "Upload Document", icon: <Upload className="h-4 w-4" /> },
  { href: "/patient/prescriptions", label: "Prescriptions", icon: <ClipboardList className="h-4 w-4" /> },
  { href: "/patient/medications", label: "Medications", icon: <Pill className="h-4 w-4" /> },
  { href: "/patient/labs", label: "Lab Results", icon: <FlaskConical className="h-4 w-4" /> },
  { href: "/patient/timeline", label: "Timeline", icon: <History className="h-4 w-4" /> },
  { href: "/patient/assistant", label: "Health Assistant", icon: <Sparkles className="h-4 w-4" /> },
  { href: "/patient/activities", label: "Wellness Activities", icon: <ActivityIcon className="h-4 w-4" /> },
  { href: "/patient/doctor-access", label: "Doctor Access", icon: <ShieldCheck className="h-4 w-4" /> },
  { href: "/patient/family", label: "Family Profiles", icon: <Users className="h-4 w-4" /> },
  { href: "/patient/settings", label: "Settings & Privacy", icon: <Settings className="h-4 w-4" /> },
];

const doctorNav: NavItem[] = [
  { href: "/doctor/overview", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { href: "/doctor/patients", label: "My Patients", icon: <Users className="h-4 w-4" /> },
  { href: "/doctor/consultations", label: "Consultations", icon: <Stethoscope className="h-4 w-4" /> },
  { href: "/doctor/prescriptions", label: "Prescriptions", icon: <ClipboardList className="h-4 w-4" /> },
  { href: "/doctor/invitations", label: "Invitations", icon: <Mail className="h-4 w-4" /> },
  { href: "/doctor/appointments", label: "Appointments", icon: <CalendarClock className="h-4 w-4" /> },
  { href: "/access/qr", label: "Redeem QR Code", icon: <QrCode className="h-4 w-4" /> },
  { href: "/doctor/profile", label: "Profile & Verification", icon: <UserRound className="h-4 w-4" /> },
];

function NotificationBell({ role }: { role: "patient" | "doctor" }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unread, setUnread] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const data = await api<{ items: NotificationItem[]; unread: number }>(
        role === "patient" ? "/api/patient/notifications" : "/api/doctor/notifications"
      );
      setItems(data.items);
      setUnread(data.unread);
      setError(null);
    } catch (e) {
      setError(errMsg(e));
    }
  }, [role]);

  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  async function openItem(n: NotificationItem) {
    try {
      if (role === "patient") {
        await apiPost(`/api/patient/notifications/${n.id}/read`);
      } else {
        await apiPost("/api/doctor/notifications/read-all");
      }
    } catch {
      /* non-blocking */
    }
    setOpen(false);
    await load();
    if (n.link) router.push(n.link);
  }

  async function markAll() {
    setLoading(true);
    try {
      await apiPost(role === "patient" ? "/api/patient/notifications/read-all" : "/api/doctor/notifications/read-all");
      await load();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative">
      <button
        onClick={() => {
          setOpen((o) => !o);
          if (!open) load();
        }}
        className="relative rounded-lg p-2 text-slate-500 transition hover:bg-slate-100 hover:text-navy-900"
        aria-label="Notifications"
      >
        <Bell className="h-[18px] w-[18px]" />
        {unread > 0 && (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-500 px-1 text-[10px] font-semibold text-white">
            {unread > 9 ? "9+" : unread}
          </span>
        )}
      </button>
      {open && (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} />
          <div className="absolute right-0 z-40 mt-2 w-80 max-w-[90vw] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 px-3 py-2.5">
              <p className="text-xs font-semibold text-navy-900">Notifications</p>
              <button
                onClick={markAll}
                disabled={loading || unread === 0}
                className="text-[11px] font-medium text-teal-700 hover:underline disabled:opacity-40"
              >
                Mark all read
              </button>
            </div>
            {error && <p className="px-3 py-2 text-xs text-rose-600">{error}</p>}
            <div className="max-h-80 overflow-y-auto scrollbar-thin">
              {items.length === 0 ? (
                <p className="px-3 py-6 text-center text-xs text-slate-500">No notifications yet.</p>
              ) : (
                items.map((n) => (
                  <button
                    key={n.id}
                    onClick={() => openItem(n)}
                    className={`block w-full border-b border-slate-50 px-3 py-2.5 text-left transition last:border-0 hover:bg-slate-50 ${
                      n.read_at ? "" : "bg-teal-50/40"
                    }`}
                  >
                    <div className="flex items-start gap-2">
                      {!n.read_at && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-teal-500" />}
                      <div className="min-w-0">
                        <p className="text-xs font-semibold text-navy-900">{n.title}</p>
                        {n.body && <p className="mt-0.5 text-[11px] leading-relaxed text-slate-600">{n.body}</p>}
                        <p className="mt-1 text-[10px] text-slate-400">{fmtDateTime(n.created_at)}</p>
                      </div>
                    </div>
                  </button>
                ))
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

export default function PortalLayout({ role, children }: { role: "patient" | "doctor"; children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(false);

  const refreshMe = useCallback(async () => {
    try {
      const data = await api<Me>("/api/auth/me");
      setMe(data);
      setError(null);
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 401) {
        const here = typeof window !== "undefined" ? window.location.pathname + window.location.search : "";
        const next = here && !here.startsWith("/login") ? `&next=${encodeURIComponent(here)}` : "";
        router.replace(`/login?role=${role}${next}`);
      } else {
        setError(errMsg(e));
      }
    }
  }, [router, role]);

  useEffect(() => {
    refreshMe();
  }, [refreshMe]);

  useEffect(() => {
    setSidebarOpen(false);
  }, [pathname]);

  // Lock body scroll and close the mobile drawer with Escape while it is open.
  useEffect(() => {
    if (!sidebarOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSidebarOpen(false);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [sidebarOpen]);

  // Route guards
  useEffect(() => {
    if (!me) return;
    if (me.role !== role) {
      router.replace(me.role === "doctor" ? "/doctor/overview" : "/patient/overview");
      return;
    }
    if (role === "patient" && !me.onboarding_complete && pathname !== "/patient/onboarding") {
      router.replace("/patient/onboarding");
      return;
    }
    if (role === "doctor" && !me.onboarding_complete && pathname !== "/doctor/profile") {
      router.replace("/doctor/profile");
    }
  }, [me, role, pathname, router]);

  const bareOnboarding = role === "patient" && pathname === "/patient/onboarding";

  const logout = useCallback(async () => {
    try {
      await apiPost("/api/auth/logout");
    } catch {
      /* ignore */
    }
    router.replace("/login");
  }, [router]);

  const ctxValue = useMemo<PortalCtx | null>(() => (me ? { me, refreshMe } : null), [me, refreshMe]);

  if (!me) {
    if (bareOnboarding) {
      return (
        <div className="min-h-screen">
          {error ? (
            <div className="mx-auto max-w-md p-8">
              <p className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>
              <Button className="mt-3" onClick={refreshMe}>
                Retry
              </Button>
            </div>
          ) : (
            <Spinner label="Preparing your portal…" className="min-h-screen" />
          )}
        </div>
      );
    }
    return (
      <div className="flex min-h-screen items-center justify-center">
        {error ? (
          <div className="max-w-md p-6 text-center">
            <p className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>
            <Button className="mt-3" onClick={refreshMe}>
              Retry
            </Button>
          </div>
        ) : (
          <Spinner label="Loading MediFact AI…" />
        )}
      </div>
    );
  }

  if (me.role !== role) {
    return <Spinner label="Redirecting…" className="min-h-screen" />;
  }

  if (bareOnboarding) {
    return (
      <PortalContext.Provider value={ctxValue!}>
        <div className="min-h-screen">
          <header className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-3 sm:px-6">
            <div className="flex items-center gap-2 text-navy-900">
              <span className="rounded-lg bg-teal-600 p-1.5 text-white">
                <HeartPulse className="h-4 w-4" />
              </span>
              <span className="text-sm font-semibold">MediFact AI</span>
            </div>
            <button onClick={logout} className="text-xs font-medium text-slate-500 hover:text-navy-900">
              Sign out
            </button>
          </header>
          <main className="mx-auto max-w-3xl px-4 py-8 sm:px-6">{children}</main>
          <SiteFooter className="mx-auto w-full max-w-3xl border-slate-200/80 px-4 pb-6 sm:px-6" />
        </div>
      </PortalContext.Provider>
    );
  }

  const isPatient = role === "patient";
  const doctorProfile = !isPatient
    ? (me.profile as { full_name?: string | null; specialty?: string | null; doctor_code?: string | null } | null)
    : null;
  const patientProfile = isPatient ? (me.profile as { full_name?: string | null; patient_code?: string | null } | null) : null;
  const displayName = (isPatient ? patientProfile?.full_name : doctorProfile?.full_name) || me.name || me.email;
  const profileCode = isPatient ? patientProfile?.patient_code : doctorProfile?.doctor_code;
  const profileHref = isPatient ? "/patient/settings" : "/doctor/profile";
  const verified = me.verification_status === "verified";

  let nav = isPatient ? patientNav : doctorNav;
  if (!isPatient && !verified) {
    nav = doctorNav.filter((n) => n.href === "/doctor/overview" || n.href === "/doctor/profile");
  }

  const lockedDoctorPage =
    !isPatient && !verified && !["/doctor/overview", "/doctor/profile"].includes(pathname);

  const isActive = (href: string) => {
    if (pathname === href) return true;
    if (!pathname.startsWith(href + "/")) return false;
    return !nav.some((other) => other.href !== href && other.href.length > href.length && pathname.startsWith(other.href));
  };

  const initials = (displayName || "?")
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join("");

  const sidebar = (
    <div className="flex h-full flex-col bg-navy-900 text-navy-100">
      <div className="flex items-center justify-between px-5 py-5">
        <Link href={isPatient ? "/patient/overview" : "/doctor/overview"} className="flex items-center gap-2.5">
          <span className="rounded-lg bg-teal-500 p-1.5 text-white">
            <HeartPulse className="h-[18px] w-[18px]" />
          </span>
          <span>
            <span className="block text-sm font-semibold tracking-tight text-white">MediFact AI</span>
            <span className="block text-[10px] uppercase tracking-wider text-navy-300">
              {isPatient ? "Patient Portal" : "Doctor Portal"}
            </span>
          </span>
        </Link>
        <button onClick={() => setSidebarOpen(false)} className="rounded p-1 text-navy-300 lg:hidden" aria-label="Close menu">
          <X className="h-4 w-4" />
        </button>
      </div>
      <Link
        href={profileHref}
        onClick={() => setSidebarOpen(false)}
        className="mx-4 mb-3 block rounded-lg bg-navy-800/70 px-3 py-2 transition hover:bg-navy-800"
        title={isPatient ? "Open profile & settings" : "Open profile & verification"}
      >
        <p className="truncate text-xs font-medium text-white">{displayName}</p>
        <p className="truncate text-[11px] text-navy-300">{me.email}</p>
        {profileCode && (
          <p className="mt-0.5 truncate text-[10px] uppercase tracking-wide text-navy-300">
            {isPatient ? "Patient code" : "Doctor code"} · {profileCode}
          </p>
        )}
        {!isPatient && (
          <div className="mt-1.5">
            <Badge tone={verified ? "green" : me.verification_status === "rejected" ? "red" : "amber"}>
              {verified ? "PMDC Verified" : me.verification_status === "rejected" ? "Verification rejected" : "Verification pending"}
            </Badge>
          </div>
        )}
      </Link>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 pb-4 scrollbar-thin" aria-label={isPatient ? "Patient portal" : "Doctor portal"}>
        {nav.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            onClick={() => setSidebarOpen(false)}
            aria-current={isActive(item.href) ? "page" : undefined}
            className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium transition ${
              isActive(item.href) ? "bg-teal-600 text-white shadow-sm" : "text-navy-200 hover:bg-navy-800 hover:text-white"
            }`}
          >
            <span className="shrink-0">{item.icon}</span>
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="border-t border-navy-800 px-3 py-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <div className="flex items-center justify-between gap-2 rounded-lg px-2 py-1.5">
          <Link href={profileHref} onClick={() => setSidebarOpen(false)} className="flex min-w-0 items-center gap-2 rounded-md py-0.5 pr-1 transition hover:opacity-90">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-teal-600 text-xs font-semibold text-white">
              {initials || "?"}
            </span>
            <span className="min-w-0">
              <span className="block truncate text-xs font-medium text-white">{displayName}</span>
              <span className="block truncate text-[10px] text-navy-300">
                {isPatient ? "Patient" : "Doctor"}
                {profileCode ? ` · ${profileCode}` : ""}
              </span>
            </span>
          </Link>
          <button onClick={logout} className="shrink-0 rounded-md p-1.5 text-navy-300 transition hover:bg-navy-800 hover:text-white" title="Sign out" aria-label="Sign out">
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <PortalContext.Provider value={ctxValue!}>
      <div className="min-h-screen lg:pl-64">
        <aside id="portal-sidebar" className="fixed inset-y-0 left-0 z-40 hidden w-64 lg:block">{sidebar}</aside>
        {sidebarOpen && (
          <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation menu">
            <div className="absolute inset-0 bg-navy-950/50" onClick={() => setSidebarOpen(false)} />
            <aside id="portal-mobile-sidebar" className="absolute inset-y-0 left-0 w-64 max-w-[85vw] shadow-2xl">
              {sidebar}
            </aside>
          </div>
        )}
        <header className="sticky top-0 z-20 flex items-center justify-between gap-2 border-b border-slate-200 bg-white/90 px-4 py-2.5 backdrop-blur sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              onClick={() => setSidebarOpen(true)}
              className="shrink-0 rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Open menu"
              aria-controls={sidebarOpen ? "portal-mobile-sidebar" : "portal-sidebar"}
              aria-expanded={sidebarOpen}
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="flex min-w-0 items-center gap-2 text-xs text-slate-500">
              <Clock className="hidden h-3.5 w-3.5 shrink-0 md:block" />
              <span className="truncate">
                <span className="sm:hidden">{isPatient ? "Patient Portal" : "Doctor Portal"}</span>
                <span className="hidden sm:inline">
                  Free &amp; consent-based · {isPatient ? "Your records stay under your control" : "Access is logged and revocable"}
                </span>
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-1.5">
            {!isPatient && (
              <Badge tone={statusTone(me.verification_status)}>{verified ? "Verified" : me.verification_status || "pending"}</Badge>
            )}
            <NotificationBell role={role} />
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 pb-10 pt-6 sm:px-6 lg:px-8">
          {lockedDoctorPage ? (
            <div className="mx-auto max-w-xl rounded-xl border border-amber-200 bg-amber-50 p-6 text-center">
              <ShieldCheck className="mx-auto mb-2 h-8 w-8 text-amber-600" />
              <h2 className="text-base font-semibold text-navy-900">Clinical features are locked</h2>
              <p className="mt-2 text-sm leading-relaxed text-amber-900">
                Your credentials are {me.verification_status || "pending review"}. Patient records, consultations and prescriptions
                unlock once an administrator verifies your PMDC details.
              </p>
              <div className="mt-4 flex justify-center gap-2">
                <Link href="/doctor/overview" className="btn-base bg-navy-900 px-4 py-2 text-white hover:bg-navy-800">
                  Go to overview
                </Link>
                <Link href="/doctor/profile" className="btn-base border border-slate-300 bg-white px-4 py-2 text-navy-900 hover:bg-slate-50">
                  View profile
                </Link>
              </div>
            </div>
          ) : (
            children
          )}
          <SiteFooter className="mt-8" />
        </main>
      </div>
    </PortalContext.Provider>
  );
}
