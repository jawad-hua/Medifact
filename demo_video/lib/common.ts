import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { BrowserContext, Page } from "@playwright/test";

export const DEMO_DIR = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
export const REPO = path.resolve(DEMO_DIR, "..");
export const OUT = path.join(DEMO_DIR, "out");
export const BASE = process.env.FRONTEND_URL || "http://localhost:3000";
export const API = process.env.BACKEND_URL || "http://localhost:8000";

export const EMAILS = {
  patient: "ayesha.demo@medifact.example",
  doctor: "dr.imran.demo@medifact.example",
  doctor_pending: "dr.sana.demo@medifact.example",
  onboarding: "new.patient.demo@medifact.example",
} as const;

export type Role = "public" | "patient" | "doctor" | "doctor_pending" | "onboarding" | "admin";

export interface SeedState {
  today: string;
  patient_user_id: string;
  family_profile_id: string;
  patient_code: string;
  pending_record_id: string;
  record_ids: Record<string, string>;
  qr_token: string;
  qr_redeem_url: string;
  signed_prescription_id: string;
  pending_doctor_profile_id: string;
  [k: string]: unknown;
}

export function loadState(): SeedState {
  const p = path.join(OUT, "seed_state.json");
  if (!fs.existsSync(p)) throw new Error(`Missing ${p}. Run the seed first: cd backend && python -m scripts.seed_demo --reset`);
  return JSON.parse(fs.readFileSync(p, "utf8"));
}

export function readEnv(file = path.join(REPO, "backend", ".env")): Record<string, string> {
  const env: Record<string, string> = {};
  if (!fs.existsSync(file)) return env;
  for (const raw of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const i = line.indexOf("=");
    env[line.slice(0, i).trim()] = line.slice(i + 1).trim().replace(/^['"]|['"]$/g, "");
  }
  return env;
}

export function adminKey(): string {
  return process.env.ADMIN_API_KEY || readEnv().ADMIN_API_KEY || "dev-admin-key";
}

/** Sign a browser context in through the real dev-login endpoint (sets the session cookie on the frontend origin). */
export async function login(ctx: BrowserContext, role: Role): Promise<void> {
  await ctx.clearCookies();
  if (role === "public" || role === "admin") return;
  const email = EMAILS[role as keyof typeof EMAILS];
  const apiRole = role.startsWith("doctor") ? "doctor" : "patient";
  const r = await ctx.request.post(`${BASE}/api/auth/dev-login`, { data: { email, role: apiRole } });
  if (!r.ok()) throw new Error(`dev-login ${role} failed: ${r.status()} ${await r.text()}`);
}

/** Wait until the page has real content: network idle, no spinners/skeletons, no "Loading…" text. */
export async function settle(page: Page, timeout = 20_000): Promise<void> {
  await page.waitForLoadState("domcontentloaded");
  await page.waitForLoadState("networkidle", { timeout }).catch(() => {});
  await page
    .waitForFunction(
      () => {
        const busy = document.querySelector('.animate-spin, .animate-pulse, [aria-busy="true"]');
        const text = document.body?.innerText || "";
        return !busy && !/\bLoading\b[^\n]{0,40}(…|\.\.\.)/.test(text);
      },
      null,
      { timeout },
    )
    .catch(() => {});
}

export function ensureDir(p: string): string {
  fs.mkdirSync(p, { recursive: true });
  return p;
}
