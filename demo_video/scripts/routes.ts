/**
 * Route coverage: every route discovered from frontend/src/app/**\/page.tsx must appear in ≥ 1 scene.
 *   npx tsx scripts/routes.ts --check     (exit 1 on a gap; used by demo:video and tests/coverage.spec.ts)
 */
import path from "node:path";
import { discoverRoutes } from "../lib/routes.js";
import { loadScenes, sceneRoutes } from "../lib/scenes.js";

/** Routes that cannot be shown meaningfully in a recording, with the reason (reported in qa_report.md). */
export const COVERAGE_EXEMPT: Record<string, string> = {
  "/auth/callback": "Google OAuth callback: shows only a spinner, then redirects; needs Google OAuth credentials (not configured locally).",
};

export function coverage(): { route: string; scenes: string[]; exempt?: string }[] {
  const scenes = loadScenes();
  return discoverRoutes().map((route) => ({
    route,
    scenes: scenes.filter((s) => sceneRoutes(s).includes(route)).map((s) => s.id),
    exempt: COVERAGE_EXEMPT[route],
  }));
}

if (process.argv[1] && path.resolve(process.argv[1]).endsWith(path.join("scripts", "routes.ts"))) {
  const rows = coverage();
  const missing = rows.filter((r) => !r.scenes.length && !r.exempt);
  for (const r of rows) console.log(`${(r.scenes.join(",") || (r.exempt ? "exempt" : "MISSING")).padEnd(12)} ${r.route}`);
  if (missing.length) {
    console.error(`\n✗ ${missing.length} route(s) without a scene: ${missing.map((m) => m.route).join(", ")}`);
    if (process.argv.includes("--check")) process.exit(1);
  } else console.log(`\n✓ all ${rows.length} routes covered (${rows.filter((r) => r.exempt).length} exempt)`);
}
