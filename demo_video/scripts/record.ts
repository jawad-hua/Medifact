/**
 * Per-scene Playwright recorder.
 *   npx tsx scripts/record.ts                 # record every scene
 *   npx tsx scripts/record.ts --only C2,C5    # re-record selected scenes
 *   npx tsx scripts/record.ts --dry           # run the actions without video (fast check)
 *   npx tsx scripts/record.ts --headed        # watch it
 * Output per scene: out/scenes/<id>.webm + out/scenes/<id>.json (trim marks, action marks, final DOM text, status).
 */
import fs from "node:fs";
import path from "node:path";
import { chromium, type Browser } from "@playwright/test";
import { runStep, type PlayCtx, type Step } from "../lib/actions.js";
import { BASE, OUT, adminKey, ensureDir, loadState, login, settle, type Role } from "../lib/common.js";
import { CURSOR_SCRIPT } from "../lib/cursor.js";
import { cardHtml, loadScenes, type Scene } from "../lib/scenes.js";

const args = process.argv.slice(2);
const flag = (n: string) => args.includes(`--${n}`);
const opt = (n: string) => {
  const i = args.indexOf(`--${n}`);
  return i >= 0 ? args[i + 1] : undefined;
};
const ONLY = opt("only")?.split(",");
const DRY = flag("dry");
const SCENES_DIR = ensureDir(path.join(OUT, "scenes"));
const W = 1920;
const H = 1080;

const BAD_TEXT = /(Something went wrong|Internal Server Error|Traceback \(most recent|Unhandled Runtime Error|Application error|\b404\b[^\n]{0,30}not be found)/i;

export interface SceneResult {
  id: string;
  ok: boolean;
  attempts: number;
  error?: string;
  video?: string;
  start: number; // seconds into the raw video where the scene starts
  end: number;
  marks: { t: number; label: string }[];
  idle: { a: number; b: number }[];
  url?: string;
  dom_text?: string;
  missing_expect?: string[];
  recorded_at: string;
}

async function recordScene(browser: Browser, scene: Scene, state: ReturnType<typeof loadState>, vars: Record<string, string>): Promise<SceneResult> {
  const rawDir = ensureDir(path.join(OUT, "raw", scene.id));
  for (const f of fs.readdirSync(rawDir)) fs.rmSync(path.join(rawDir, f));
  const ctx = await browser.newContext({
    viewport: { width: W, height: H },
    deviceScaleFactor: 1,
    ...(DRY ? {} : { recordVideo: { dir: rawDir, size: { width: W, height: H } } }),
  });
  await ctx.addInitScript(CURSOR_SCRIPT);
  const role = (scene.role || "public") as Role;
  if (!scene.card) await login(ctx, role);
  const page = await ctx.newPage();
  const created = Date.now();
  const res: SceneResult = { id: scene.id, ok: false, attempts: 0, start: 0, end: 0, marks: [], idle: [], recorded_at: new Date().toISOString() };
  try {
    let steps: Step[] = (scene.actions || []) as Step[];
    if (scene.card) {
      await page.setContent(cardHtml(scene), { waitUntil: "load" });
      await page.waitForTimeout(300);
    } else {
      // pre-roll: the first goto happens before the scene starts, so loading is trimmed away
      const first = steps[0] as Record<string, unknown> | undefined;
      const firstGoto = first && "goto" in first ? (first.goto as string) : (scene.route as string);
      if (first && "goto" in first) steps = steps.slice(1);
      await runStep({ goto: firstGoto }, { page, state, vars, log: () => {}, marks: [], t0: Date.now() });
      await page.mouse.move(W * 0.62, H * 0.42);
      await page.waitForTimeout(500);
    }
    const t0 = Date.now();
    res.start = (t0 - created) / 1000;
    const play: PlayCtx = { page, state, vars, log: (m) => console.log(`    ${m}`), marks: res.marks, idle: res.idle, t0 };
    for (const step of steps) {
      try {
        await runStep(step, play);
      } catch (e) {
        throw new Error(`step ${JSON.stringify(step)}: ${(e as Error).message.split("\n")[0]}`);
      }
    }
    if (!scene.card) await settle(page);
    await page.waitForTimeout(scene.card ? Math.max(0, (scene.min_seconds || 4) * 1000 - (Date.now() - t0)) : 900);
    res.end = (Date.now() - created) / 1000;
    res.url = page.url();
    res.dom_text = scene.card ? scene.narration : await page.locator("body").innerText();
    res.missing_expect = (scene.expect_text || []).filter((t) => !res.dom_text!.toLowerCase().includes(t.toLowerCase()));
    const busy = scene.card ? 0 : await page.locator(".animate-spin, .animate-pulse").count();
    if (BAD_TEXT.test(res.dom_text || "")) throw new Error(`error text on screen: ${(res.dom_text || "").match(BAD_TEXT)?.[0]}`);
    if (busy) throw new Error("scene ended on a loading state");
    if (res.missing_expect.length) throw new Error(`expected text missing: ${res.missing_expect.join(", ")}`);
    res.ok = true;
  } catch (e) {
    res.error = (e as Error).message.split("\n")[0];
    await page.screenshot({ path: path.join(SCENES_DIR, `${scene.id}.fail.png`) }).catch(() => {});
  } finally {
    const video = page.video();
    await ctx.close();
    if (video && !DRY) {
      const src = await video.path();
      const dest = path.join(SCENES_DIR, `${scene.id}.webm`);
      fs.copyFileSync(src, dest);
      res.video = dest;
    }
  }
  return res;
}

async function main() {
  const state = loadState();
  const scenes = loadScenes().filter((s) => !ONLY || ONLY.includes(s.id));
  const browser = await chromium.launch({ headless: !flag("headed") });
  const varsFile = path.join(OUT, "recorder_vars.json");
  const vars: Record<string, string> = fs.existsSync(varsFile) && ONLY ? JSON.parse(fs.readFileSync(varsFile, "utf8")) : {};
  vars.admin_key = adminKey();
  const summary: SceneResult[] = [];
  for (const scene of scenes) {
    let result: SceneResult | null = null;
    for (let attempt = 1; attempt <= 3; attempt++) {
      process.stdout.write(`▶ ${scene.id} ${scene.title || ""} (attempt ${attempt}) … `);
      result = await recordScene(browser, scene, state, vars);
      result.attempts = attempt;
      console.log(result.ok ? `ok ${(result.end - result.start).toFixed(1)}s` : `FAILED: ${result.error}`);
      if (result.ok) break;
    }
    fs.writeFileSync(path.join(SCENES_DIR, `${scene.id}.json`), JSON.stringify(result, null, 2));
    if (result?.ok) fs.rmSync(path.join(SCENES_DIR, `${scene.id}.fail.png`), { force: true });
    summary.push(result!);
    fs.writeFileSync(varsFile, JSON.stringify(vars, null, 2));
  }
  await browser.close();
  const failed = summary.filter((s) => !s.ok);
  console.log(`\nRecorded ${summary.length - failed.length}/${summary.length} scenes${DRY ? " (dry run, no video)" : ""}.`);
  if (failed.length) console.log(`Skipped after 3 attempts: ${failed.map((f) => `${f.id} (${f.error})`).join("; ")}`);
  void BASE;
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
