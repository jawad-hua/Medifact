/**
 * Layout checks on every route at 390 / 768 / 1440:
 *  - no horizontal page scroll (scrollWidth <= innerWidth + 1)
 *  - no visible element overflows the viewport horizontally (tables inside overflow-x wrappers are fine)
 *  - interactive elements >= 40x40 px at 390 (exceptions are written to out/layout-small-targets.json with reasons)
 */
import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { BASE, OUT, ensureDir, loadState, login, settle } from "../lib/common.js";
import { layoutAudit } from "../lib/checks.js";
import { targets } from "../lib/routes.js";

const state = loadState();
const WIDTHS = [390, 768, 1440];
const HEIGHT: Record<number, number> = { 390: 844, 768: 1024, 1440: 900 };

// Documented exceptions to the 40 px target rule at 390 px (reason recorded in docs/HCI_AUDIT.md).
const TARGET_EXCEPTIONS: { match: RegExp; reason: string }[] = [
  { match: /^input\b.*\bh-4\b|^input:(checkbox|radio)/, reason: "Native checkbox/radio inside a ≥44px label row (the label is the target)" },
  { match: /footer/, reason: "Footer text links in running copy" },
];


for (const w of WIDTHS) {
  test.describe(`layout @${w}`, () => {
    for (const t of targets(state)) {
      test(`${t.role} ${t.route} @${w}`, async ({ browser }) => {
        const ctx = await browser.newContext({ viewport: { width: w, height: HEIGHT[w] }, reducedMotion: "reduce" });
        await login(ctx, t.role);
        const page = await ctx.newPage();
        await page.goto(BASE + t.url);
        await settle(page);
        const rep = await layoutAudit(page);
        if (w === 390) {
          const small = rep.smallTargets.filter((s) => !TARGET_EXCEPTIONS.some((e) => e.match.test(s.sel) || e.match.test(`input:${s.text}`)));
          if (small.length)
            fs.appendFileSync(path.join(ensureDir(OUT), "layout-small-targets.jsonl"), JSON.stringify({ key: `${t.role} ${t.route}`, small }) + "\n");
          expect.soft(small, `targets < 40px on ${t.route}`).toEqual([]);
        }
        if (rep.overflowing.length || rep.scrollWidth > rep.innerWidth + 1)
          fs.appendFileSync(path.join(ensureDir(OUT), "layout-overflow.jsonl"),
            JSON.stringify({ key: `${t.role} ${t.route} @${w}`, scrollWidth: rep.scrollWidth, overflowing: rep.overflowing.slice(0, 8) }) + "\n");
        expect.soft(rep.overflowing, `elements overflowing viewport on ${t.route}`).toEqual([]);
        expect(rep.scrollWidth, `horizontal scroll on ${t.route}`).toBeLessThanOrEqual(rep.innerWidth + 1);
        await ctx.close();
      });
    }
  });
}
