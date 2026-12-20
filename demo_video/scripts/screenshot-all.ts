/**
 * Full-page screenshots of every route, for every role, at 390x844, 768x1024 and 1440x900.
 *   npx tsx scripts/screenshot-all.ts [--out docs/hci/before] [--only patient_labs] [--widths 390,1440]
 * Output: <out>/<role>/<route-slug>-<width>.png (+ one file per tab for the doctor patient workspace).
 */
import path from "node:path";
import { chromium } from "@playwright/test";
import { BASE, REPO, ensureDir, loadState, login, settle, type Role } from "../lib/common.js";
import { targets } from "../lib/routes.js";

const args = process.argv.slice(2);
const arg = (name: string, def?: string) => {
  const i = args.indexOf(`--${name}`);
  return i >= 0 ? args[i + 1] : def;
};
const outDir = path.resolve(REPO, arg("out", "docs/hci/before")!);
const only = arg("only");
const VIEWPORTS: Record<number, { width: number; height: number }> = {
  390: { width: 390, height: 844 },
  768: { width: 768, height: 1024 },
  1440: { width: 1440, height: 900 },
};
const widths = (arg("widths", "390,768,1440") as string).split(",").map(Number);

async function main() {
  const state = loadState();
  const browser = await chromium.launch();
  const list = targets(state).filter((t) => !only || only.split(",").includes(t.slug));
  const byRole = new Map<Role, typeof list>();
  for (const t of list) byRole.set(t.role, [...(byRole.get(t.role) || []), t]);
  let n = 0;
  for (const [role, items] of byRole) {
    for (const w of widths) {
      const ctx = await browser.newContext({ viewport: VIEWPORTS[w], deviceScaleFactor: 1, reducedMotion: "reduce" });
      await login(ctx, role);
      const page = await ctx.newPage();
      for (const t of items) {
        const dir = ensureDir(path.join(outDir, role));
        try {
          await page.goto(BASE + t.url, { waitUntil: "domcontentloaded" });
          await settle(page);
          await page.waitForTimeout(400);
          await page.screenshot({ path: path.join(dir, `${t.slug}-${w}.png`), fullPage: true });
          n++;
          if (t.route === "/doctor/patients/[id]") {
            const tabs = page.getByRole("tab");
            const count = await tabs.count();
            for (let i = 1; i < count; i++) {
              const label = ((await tabs.nth(i).innerText()) || `tab${i}`).trim().toLowerCase().replace(/[^a-z0-9]+/g, "-");
              await tabs.nth(i).click();
              await settle(page);
              await page.waitForTimeout(400);
              await page.screenshot({ path: path.join(dir, `${t.slug}-tab-${label}-${w}.png`), fullPage: true });
              n++;
            }
          }
        } catch (e) {
          console.error(`✗ ${role} ${t.url} @${w}: ${(e as Error).message.split("\n")[0]}`);
        }
      }
      await ctx.close();
    }
    console.log(`✓ ${role}: ${items.length} routes × ${widths.length} widths`);
  }
  await browser.close();
  console.log(`Saved ${n} screenshots to ${path.relative(REPO, outDir)}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
