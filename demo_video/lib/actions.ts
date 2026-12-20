/**
 * Interpreter for the `actions` list of a scene in scenes.yaml.
 * Every step waits on content (selectors/text/network), never on fixed time, except the explicit
 * short pacing `pause` (0.6–1.2 s is the norm) so viewers can read a change.
 */
import path from "node:path";
import type { Locator, Page } from "@playwright/test";
import { BASE, DEMO_DIR, settle, type SeedState } from "./common.js";

export type Target =
  | string // visible text
  | {
      text?: string;
      role?: "button" | "link" | "tab" | "textbox" | "combobox" | "checkbox" | "heading" | "option" | "row" | "cell" | "region";
      name?: string;
      label?: string;
      placeholder?: string;
      selector?: string;
      testid?: string;
      exact?: boolean;
      nth?: number; // -1 = last
      within?: string; // css selector to scope
    };

export type Step =
  | { goto: string }
  | { click: Target }
  | { hover: Target }
  | { type: Target & { value: string; clear?: boolean } }
  | { fill: Target & { value: string } }
  | { select: Target & { option: string } }
  | { check: Target }
  | { upload: { file: string; selector?: string } }
  | { press: string }
  | { waitText: string | { text: string; timeout?: number } }
  | { waitGone: string }
  | { waitUrl: string }
  | { scroll: "top" | "bottom" | number | { to: Target; block?: "start" | "center" } }
  | { highlight: Target & { ms?: number } }
  | { pause: number }
  | { settle: true }
  | { capture: string }; // stash innerText of a target into vars (e.g. QR token)

export interface PlayCtx {
  page: Page;
  state: SeedState;
  vars: Record<string, string>;
  log: (msg: string) => void;
  /** time marks (ms since scene start) of noteworthy actions, for subtitles/QA */
  marks: { t: number; label: string }[];
  /** spans (ms since scene start) spent waiting on the app (loading/processing); the renderer may fast-forward them */
  idle?: { a: number; b: number }[];
  t0: number;
}

/** Run a wait and remember it as an idle span if it took longer than 1.5 s. */
async function idle<T>(ctx: PlayCtx, fn: () => Promise<T>): Promise<T> {
  const a = Date.now() - ctx.t0;
  const r = await fn();
  const b = Date.now() - ctx.t0;
  if (b - a > 1500 && ctx.idle) ctx.idle.push({ a: a + 400, b: b - 300 });
  return r;
}

const rand = (a: number, b: number) => a + Math.random() * (b - a);

/** Replace {state.key}, {state.record_ids.lab4}, {var.name} and {today}. */
export function tpl(s: string, ctx: Pick<PlayCtx, "state" | "vars">): string {
  return s.replace(/\{(state|var)\.([\w.]+)\}/g, (_, kind, key) => {
    const root: unknown = kind === "state" ? ctx.state : ctx.vars;
    const v = key.split(".").reduce((o: any, k: string) => (o == null ? o : o[k]), root);
    if (v == null) throw new Error(`template value missing: ${kind}.${key}`);
    return String(v);
  });
}

export function locate(page: Page, t: Target, ctx: Pick<PlayCtx, "state" | "vars">): Locator {
  const scope = typeof t === "object" && t.within ? page.locator(t.within) : page;
  let loc: Locator;
  if (typeof t === "string") loc = scope.getByText(tpl(t, ctx), { exact: false });
  else if (t.testid) loc = scope.getByTestId(t.testid);
  else if (t.selector) loc = scope.locator(tpl(t.selector, ctx));
  else if (t.label) loc = scope.getByLabel(tpl(t.label, ctx), { exact: t.exact ?? false });
  else if (t.placeholder) loc = scope.getByPlaceholder(tpl(t.placeholder, ctx), { exact: t.exact ?? false });
  else if (t.role) loc = scope.getByRole(t.role, t.name ? { name: new RegExp(tpl(t.name, ctx), "i"), exact: false } : {});
  else if (t.text) loc = scope.getByText(tpl(t.text, ctx), { exact: t.exact ?? false });
  else throw new Error(`bad target ${JSON.stringify(t)}`);
  const nth = typeof t === "object" ? t.nth : undefined;
  if (nth === -1) return loc.last();
  if (typeof nth === "number") return loc.nth(nth);
  return loc.first();
}

/** Smoothly move the visible cursor to the element centre (Playwright's own mouse moves instantly). */
async function moveTo(page: Page, loc: Locator): Promise<{ x: number; y: number }> {
  await loc.scrollIntoViewIfNeeded();
  const box = await loc.boundingBox();
  if (!box) throw new Error("element has no box");
  const x = box.x + box.width / 2;
  const y = box.y + box.height / 2;
  await page.mouse.move(x, y, { steps: Math.round(rand(14, 22)) });
  await page.waitForTimeout(rand(120, 220));
  return { x, y };
}

export async function smoothScroll(page: Page, to: number | "top" | "bottom"): Promise<void> {
  await page.evaluate(async (dest) => {
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const target = dest === "top" ? 0 : dest === "bottom" ? max : Math.max(0, Math.min(max, window.scrollY + (dest as number)));
    const start = window.scrollY;
    const dist = target - start;
    const dur = Math.min(2200, Math.max(500, Math.abs(dist) * 0.9));
    const t0 = performance.now();
    await new Promise<void>((res) => {
      const step = (now: number) => {
        const p = Math.min(1, (now - t0) / dur);
        const e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
        window.scrollTo(0, start + dist * e);
        if (p < 1) requestAnimationFrame(step);
        else res();
      };
      requestAnimationFrame(step);
    });
  }, to);
  await page.waitForTimeout(300);
}

async function scrollToLocator(page: Page, loc: Locator, block: "start" | "center" = "center"): Promise<void> {
  const box = await loc.boundingBox();
  if (!box) return loc.scrollIntoViewIfNeeded();
  const vh = page.viewportSize()?.height || 1080;
  const delta = block === "start" ? box.y - 110 : box.y + box.height / 2 - vh / 2;
  if (Math.abs(delta) > 40) await smoothScroll(page, delta);
}

export async function runStep(step: Step, ctx: PlayCtx): Promise<void> {
  const { page } = ctx;
  const [kind, arg] = Object.entries(step)[0] as [string, any];
  const mark = (label: string) => ctx.marks.push({ t: Date.now() - ctx.t0, label });
  switch (kind) {
    case "goto": {
      await idle(ctx, async () => {
        await page.goto(BASE + tpl(arg, ctx), { waitUntil: "domcontentloaded" });
        await settle(page);
      });
      mark(`goto ${arg}`);
      return;
    }
    case "click": {
      const loc = locate(page, arg, ctx);
      await loc.waitFor({ state: "visible", timeout: 20_000 });
      await scrollToLocator(page, loc);
      await moveTo(page, loc);
      // Playwright clicks the element centre, where the visible cursor already is (no jump)
      await loc.click({ timeout: 20_000 });
      await page.waitForTimeout(rand(150, 300));
      await idle(ctx, () => settle(page, 30_000));
      mark(`click ${JSON.stringify(arg)}`);
      return;
    }
    case "hover": {
      const loc = locate(page, arg, ctx);
      await loc.waitFor({ state: "visible", timeout: 20_000 });
      await moveTo(page, loc);
      return;
    }
    case "type":
    case "fill": {
      const loc = locate(page, arg, ctx);
      await loc.waitFor({ state: "visible", timeout: 20_000 });
      await scrollToLocator(page, loc);
      await moveTo(page, loc);
      await loc.click();
      if (kind === "fill" || arg.clear !== false) await loc.fill("");
      const value = tpl(String(arg.value), ctx);
      if (kind === "fill") await loc.fill(value);
      else await loc.pressSequentially(value, { delay: Math.round(rand(40, 60)) });
      mark(`type ${value}`);
      return;
    }
    case "select": {
      const loc = locate(page, arg, ctx);
      await loc.waitFor({ state: "visible", timeout: 20_000 });
      await scrollToLocator(page, loc);
      await moveTo(page, loc);
      const want = tpl(arg.option, ctx);
      const options = await loc.locator("option").allInnerTexts();
      const match = options.find((o) => o.toLowerCase().includes(want.toLowerCase()));
      if (!match) throw new Error(`option "${want}" not in [${options.join(" | ")}]`);
      await loc.selectOption({ label: match });
      await settle(page);
      mark(`select ${want}`);
      return;
    }
    case "check": {
      const loc = locate(page, arg, ctx);
      await scrollToLocator(page, loc);
      await moveTo(page, loc);
      await loc.check();
      return;
    }
    case "upload": {
      const sel = arg.selector || 'input[type="file"]';
      await page.locator(sel).first().setInputFiles(path.resolve(DEMO_DIR, tpl(arg.file, ctx)));
      await page.waitForTimeout(500);
      mark(`upload ${arg.file}`);
      return;
    }
    case "press":
      await page.keyboard.press(arg);
      await idle(ctx, () => settle(page));
      return;
    case "waitText": {
      const text = typeof arg === "string" ? arg : arg.text;
      const timeout = typeof arg === "string" ? 45_000 : arg.timeout ?? 45_000;
      await idle(ctx, async () => {
        await page.getByText(tpl(text, ctx), { exact: false }).first().waitFor({ state: "visible", timeout });
        await settle(page);
      });
      return;
    }
    case "waitGone":
      await idle(ctx, () => page.getByText(arg).first().waitFor({ state: "hidden", timeout: 60_000 }));
      return;
    case "waitUrl":
      await idle(ctx, async () => {
        await page.waitForURL(new RegExp(arg), { timeout: 60_000 });
        await settle(page);
      });
      return;
    case "scroll": {
      if (typeof arg === "object") {
        const loc = locate(page, arg.to, ctx);
        await loc.waitFor({ state: "visible", timeout: 20_000 });
        await scrollToLocator(page, loc, arg.block || "start");
      } else await smoothScroll(page, arg);
      return;
    }
    case "highlight": {
      const loc = locate(page, arg, ctx);
      await loc.waitFor({ state: "visible", timeout: 20_000 });
      await scrollToLocator(page, loc);
      await moveTo(page, loc);
      await loc.evaluate((el) => el.classList.add("__mf_hl"));
      await page.waitForTimeout(arg.ms ?? 1600);
      await loc.evaluate((el) => el.classList.remove("__mf_hl")).catch(() => {});
      mark(`highlight ${JSON.stringify(arg)}`);
      return;
    }
    case "pause":
      await page.waitForTimeout(arg);
      return;
    case "settle":
      await settle(page);
      return;
    case "capture": {
      // "name=<css or text>": store the element's value/innerText in vars.name
      const [name, sel] = String(arg).split("=", 2);
      const loc = page.locator(sel).first();
      await loc.waitFor({ state: "attached", timeout: 20_000 });
      const v = (await loc.inputValue().catch(() => null)) ?? (await loc.innerText());
      ctx.vars[name] = v.trim();
      ctx.log(`captured ${name}`);
      return;
    }
    default:
      throw new Error(`unknown step ${kind}`);
  }
}
