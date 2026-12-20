import fs from "node:fs";
import path from "node:path";
import { REPO, type Role, type SeedState } from "./common.js";

/** Every route pattern discovered from frontend/src/app/**\/page.tsx (e.g. "/patient/records/[id]"). */
export function discoverRoutes(): string[] {
  const appDir = path.join(REPO, "frontend", "src", "app");
  const out: string[] = [];
  const walk = (dir: string) => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.name === "page.tsx") {
        const rel = path.relative(appDir, dir).split(path.sep).filter((s) => !(s.startsWith("(") && s.endsWith(")")));
        out.push("/" + rel.join("/"));
      }
    }
  };
  walk(appDir);
  return out.map((r) => (r === "/" ? "/" : r.replace(/\/$/, ""))).sort();
}

export function roleFor(route: string): Role {
  if (route === "/patient/onboarding") return "onboarding";
  if (route.startsWith("/patient")) return "patient";
  if (route.startsWith("/doctor")) return "doctor";
  if (route === "/access/qr") return "doctor";
  if (route === "/admin") return "admin";
  return "public";
}

/** Routes that only redirect (no UI of their own); screenshotted as their destination. */
export const REDIRECT_ONLY = new Set(["/patient", "/doctor", "/auth/callback"]);

export function concrete(route: string, s: SeedState): string {
  return route
    .replace("/patient/records/[id]", `/patient/records/${s.record_ids.lab4}`)
    .replace("/doctor/patients/[id]", `/doctor/patients/${s.patient_user_id}`);
}

export interface RouteTarget {
  route: string;
  url: string;
  role: Role;
  slug: string;
}

export function targets(s: SeedState, extraRoles = true): RouteTarget[] {
  const list: RouteTarget[] = [];
  for (const route of discoverRoutes()) {
    if (REDIRECT_ONLY.has(route)) continue;
    const role = roleFor(route);
    const slug = route === "/" ? "home" : route.slice(1).replace(/\//g, "_").replace(/[[\]]/g, "");
    list.push({ route, url: concrete(route, s), role, slug });
  }
  if (extraRoles) {
    // the pending doctor's lock screen is a state of /doctor/overview worth auditing too
    list.push({ route: "/doctor/overview", url: "/doctor/overview", role: "doctor_pending", slug: "doctor_overview" });
  }
  return list;
}
