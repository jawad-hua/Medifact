/**
 * axe-core (WCAG 2.0/2.1/2.2 A + AA rules) on every route for each role at 1440 and 390.
 * Fails on serious/critical violations; moderate/minor ones are written to out/a11y-moderate.json
 * and listed in docs/HCI_AUDIT.md.
 */
import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { BASE, OUT, ensureDir, loadState, login, settle } from "../lib/common.js";
import { targets } from "../lib/routes.js";

const state = loadState();

for (const w of [1440, 390]) {
  test.describe(`a11y @${w}`, () => {
    for (const t of targets(state)) {
      test(`${t.role} ${t.route} @${w}`, async ({ browser }) => {
        const ctx = await browser.newContext({ viewport: { width: w, height: w === 390 ? 844 : 900 }, reducedMotion: "reduce" });
        await login(ctx, t.role);
        const page = await ctx.newPage();
        await page.goto(BASE + t.url);
        await settle(page);
        const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
        const key = `${t.role} ${t.route} @${w}`;
        const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
        const meh = res.violations.filter((v) => !(v.impact === "serious" || v.impact === "critical"));
        ensureDir(OUT);
        if (meh.length)
          fs.appendFileSync(path.join(OUT, "a11y-moderate.jsonl"), JSON.stringify({ key,
            violations: meh.map((v) => ({ id: v.id, impact: v.impact || "", help: v.help, nodes: v.nodes.length })) }) + "\n");
        if (bad.length)
          fs.appendFileSync(path.join(OUT, "a11y-serious.jsonl"), JSON.stringify({ key, violations: bad.map((v) => ({
            id: v.id, impact: v.impact || "", help: v.help,
            targets: v.nodes.slice(0, 6).map((n) => `${n.target.join(" ")} :: ${(n.failureSummary || "").split("\n").slice(1, 2).join("").trim()}`),
          })) }) + "\n");
        await ctx.close();
        expect(bad.map((v) => `${v.id} (${v.nodes.length})`), `serious/critical axe violations on ${t.route}`).toEqual([]);
      });
    }
  });
}
