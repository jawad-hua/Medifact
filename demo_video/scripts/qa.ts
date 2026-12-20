/**
 * Automated QA of the rendered demo video → out/qa_report.md (+ out/frames/, out/contact_sheet.png).
 *   npx tsx scripts/qa.ts
 * Exit code 1 if any check fails.
 */
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { API, OUT, ensureDir } from "../lib/common.js";
import { FFMPEG, ff, ffCapture } from "../lib/ff.js";
import { loadScenes } from "../lib/scenes.js";
import { coverage } from "./routes.js";

interface Seg { id: string; title: string; duration: number; audio: number; speed: number; frozen: number; offset: number; highlight: boolean }
interface Manifest { full: { file: string; subtitled?: string; duration: number }; highlights: { file: string; subtitled?: string; duration: number }; segments: Seg[]; highlight_ids: string[] }

const FRAMES = ensureDir(path.join(OUT, "frames"));
const CARD_IDS = new Set(["A1", "F1"]);
const SPINNER = /\bLoading\b[^\n]{0,40}(…|\.\.\.)|Uploading & analysing|Searching your records…/;
const ERRORS: [RegExp, string][] = [
  [/Something went wrong/i, "Something went wrong"],
  [/\b(Internal Server Error|HTTP 500|Error 500|status 500)\b/i, "500"],
  [/This page could not be found|\bPage not found\b|\b404\b(?! ?mg)|\b(Record|Patient|Prescription|Conversation) not found\b/i, "Not found"],
  [/(^|\n)\s*Error\b|\bError:/, "Error"],
  [/Traceback \(most recent call last\)/, "Traceback"],
];

const mmss = (t: number) => `${String(Math.floor(t / 60)).padStart(2, "0")}:${(t % 60).toFixed(1).padStart(4, "0")}`;

function grab(video: string, t: number, file: string): void {
  ff(["-ss", t.toFixed(2), "-i", video, "-frames:v", "1", "-q:v", "3", file]);
}

/** Luma variance of a 96×54 grayscale thumbnail: ~0 means a blank/flat frame. */
function variance(file: string): number {
  const raw = execFileSync(FFMPEG, ["-v", "error", "-i", file, "-vf", "scale=96:54,format=gray", "-f", "rawvideo", "-"]);
  let sum = 0, sq = 0;
  for (const b of raw) { sum += b; sq += b * b; }
  const n = raw.length;
  return sq / n - (sum / n) ** 2;
}

function loudness(file: string): { I: number; TP: number } {
  const out = ffCapture(["-i", file, "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]);
  const j = JSON.parse(out.slice(out.lastIndexOf("{"), out.lastIndexOf("}") + 1));
  return { I: parseFloat(j.input_i), TP: parseFloat(j.input_tp) };
}

function silences(file: string, minDur = 4): { start: number; end: number }[] {
  const out = ffCapture(["-i", file, "-af", `silencedetect=noise=-45dB:d=${minDur}`, "-f", "null", "-"]);
  const res: { start: number; end: number }[] = [];
  let start: number | null = null;
  for (const line of out.split("\n")) {
    const s = line.match(/silence_start: ([\d.]+)/);
    const e = line.match(/silence_end: ([\d.]+)/);
    if (s) start = parseFloat(s[1]);
    if (e && start !== null) { res.push({ start, end: parseFloat(e[1]) }); start = null; }
  }
  return res;
}

async function aiMode(): Promise<string> {
  try {
    const r = await fetch(`${API}/api/auth/config`);
    const j = (await r.json()) as { ai_mode?: string; groq_enabled?: boolean; gemini_enabled?: boolean };
    const real = j.groq_enabled || j.gemini_enabled;
    return `${j.ai_mode} (${real ? "real AI provider configured" : "no GROQ/GEMINI key: deterministic local mode, no paid AI"})`;
  } catch {
    return "unknown (backend not reachable during QA)";
  }
}

async function main() {
  const manifestPath = path.join(OUT, "render_manifest.json");
  if (!fs.existsSync(manifestPath)) throw new Error("render_manifest.json missing: run npm run demo:render first");
  const m = JSON.parse(fs.readFileSync(manifestPath, "utf8")) as Manifest;
  const scenes = loadScenes();
  const checks: { name: string; pass: boolean; detail: string }[] = [];
  const add = (name: string, pass: boolean, detail = "") => checks.push({ name, pass, detail });

  // 1. route coverage with scene ids and timestamps
  const offsetOf = new Map(m.segments.map((s) => [s.id, s.offset]));
  const cov = coverage();
  const covRows = cov.map((r) => {
    const recorded = r.scenes.filter((id) => offsetOf.has(id));
    return { ...r, recorded, at: recorded.map((id) => `${id} @ ${mmss(offsetOf.get(id)!)}`).join(", ") };
  });
  const uncovered = covRows.filter((r) => !r.recorded.length && !r.exempt);
  add("Route coverage", uncovered.length === 0, uncovered.length ? `missing: ${uncovered.map((r) => r.route).join(", ")}` : `${covRows.length} routes, ${covRows.filter((r) => r.exempt).length} exempt`);

  // skipped scenes
  const skipped = scenes.filter((s) => !offsetOf.has(s.id)).map((s) => {
    const rec = fs.existsSync(path.join(OUT, "scenes", `${s.id}.json`)) ? JSON.parse(fs.readFileSync(path.join(OUT, "scenes", `${s.id}.json`), "utf8")) : null;
    return { id: s.id, reason: rec?.error || "not recorded" };
  });
  add("All scenes recorded", skipped.length === 0, skipped.map((s) => `${s.id}: ${s.reason}`).join("; "));

  // 2–3. frames + frame checks
  for (const f of fs.readdirSync(FRAMES)) fs.rmSync(path.join(FRAMES, f));
  const frameRows: { id: string; mid: number; end: number; vMid: number; vEnd: number; problems: string[] }[] = [];
  m.segments.forEach((s, i) => {
    const n = String(i + 1).padStart(2, "0");
    const mid = s.offset + s.duration / 2;
    const end = s.offset + s.duration - 0.35;
    const fm = path.join(FRAMES, `${n}a-${s.id}-mid.jpg`);
    const fe = path.join(FRAMES, `${n}b-${s.id}-end.jpg`);
    grab(m.full.file, mid, fm);
    grab(m.full.file, end, fe);
    const problems: string[] = [];
    const vMid = variance(fm), vEnd = variance(fe);
    if (vMid < 25) problems.push(`blank midpoint frame (variance ${vMid.toFixed(1)})`);
    if (vEnd < 25) problems.push(`blank end frame (variance ${vEnd.toFixed(1)})`);
    const rec = JSON.parse(fs.readFileSync(path.join(OUT, "scenes", `${s.id}.json`), "utf8")) as { dom_text?: string };
    const scene = scenes.find((x) => x.id === s.id)!;
    const dom = rec.dom_text || "";
    if (!CARD_IDS.has(s.id)) {
      if (SPINNER.test(dom)) problems.push(`loading text at scene end: "${dom.match(SPINNER)?.[0]}"`);
      for (const [re, label] of ERRORS) if (re.test(dom)) problems.push(`error text at scene end: ${label}`);
    }
    for (const t of scene.expect_text || []) if (!dom.toLowerCase().includes(t.toLowerCase())) problems.push(`expected text missing: "${t}"`);
    frameRows.push({ id: s.id, mid, end, vMid, vEnd, problems });
  });
  const badFrames = frameRows.filter((r) => r.problems.length);
  add("Frames: not blank, no spinner/error text, key text present", badFrames.length === 0,
    badFrames.map((r) => `${r.id}: ${r.problems.join("; ")}`).join(" | "));

  // contact sheet (6 columns)
  const sheet = path.join(OUT, "contact_sheet.png");
  const rows = Math.ceil(fs.readdirSync(FRAMES).length / 6);
  ff(["-pattern_type", "glob", "-i", path.join(FRAMES, "*.jpg"), "-vf",
    `scale=480:270,drawbox=x=0:y=0:w=iw:h=ih:color=white@1:t=2,tile=6x${rows}:padding=6:color=white`, "-frames:v", "1", sheet]);

  // 4. audio
  const longAudio = m.segments.filter((s) => s.audio + 0.4 > s.duration + 0.01);
  add("Scene audio ≤ its video segment", longAudio.length === 0, longAudio.map((s) => `${s.id}: ${s.audio.toFixed(1)}s > ${s.duration.toFixed(1)}s`).join("; "));
  const L = loudness(m.full.file);
  add("Integrated loudness ≈ −16 LUFS (±1.5)", Math.abs(L.I + 16) <= 1.5, `${L.I.toFixed(1)} LUFS, true peak ${L.TP.toFixed(1)} dBTP`);
  const cardRanges = m.segments.filter((s) => CARD_IDS.has(s.id)).map((s) => [s.offset, s.offset + s.duration]);
  const gaps = silences(m.full.file).filter((g) => !cardRanges.some(([a, b]) => g.start >= a - 0.5 && g.end <= b + 0.5));
  add("No silent gap > 4 s outside title/closing cards", gaps.length === 0, gaps.map((g) => `${mmss(g.start)}–${mmss(g.end)}`).join(", "));
  const Lh = loudness(m.highlights.file);
  add("Highlights loudness ≈ −16 LUFS (±1.5)", Math.abs(Lh.I + 16) <= 1.5, `${Lh.I.toFixed(1)} LUFS`);
  add("Full walkthrough 8–10 min", m.full.duration >= 480 && m.full.duration <= 600, `${(m.full.duration / 60).toFixed(2)} min`);
  add("Highlights 2.5–3 min", m.highlights.duration >= 150 && m.highlights.duration <= 190, `${(m.highlights.duration / 60).toFixed(2)} min`);

  // TTS engine
  const a1 = JSON.parse(fs.readFileSync(path.join(OUT, "audio", `${m.segments[0].id}.json`), "utf8")) as { engine: string; voice: string };
  const audios = m.segments.map((s) => JSON.parse(fs.readFileSync(path.join(OUT, "audio", `${s.id}.json`), "utf8")) as { wpm: number });
  const wpm = Math.round(audios.reduce((a, b) => a + b.wpm, 0) / audios.length);

  const failed = checks.filter((c) => !c.pass);
  const md = [
    "# Demo video QA report",
    "",
    `Generated ${new Date().toISOString()} · **${failed.length === 0 ? "PASS" : `FAIL (${failed.length})`}**`,
    "",
    "| Item | Value |",
    "|---|---|",
    `| AI mode used | ${await aiMode()} |`,
    `| TTS engine / voice | ${a1.engine} / ${a1.voice} (male), average ${wpm} wpm |`,
    `| Full walkthrough | ${(m.full.duration / 60).toFixed(2)} min · \`medifact_full_walkthrough.mp4\` (+ \`_subtitled\`, \`.srt\`) |`,
    `| Highlights | ${(m.highlights.duration / 60).toFixed(2)} min · \`medifact_highlights.mp4\` (+ \`_subtitled\`, \`.srt\`) · scenes ${m.highlight_ids.join(", ")} |`,
    `| Scenes rendered | ${m.segments.length}/${scenes.length} |`,
    `| Contact sheet | [contact_sheet.png](contact_sheet.png) (midpoint + end frame per scene) |`,
    "",
    "## Checks",
    "",
    "| Check | Result | Detail |",
    "|---|---|---|",
    ...checks.map((c) => `| ${c.name} | ${c.pass ? "✅ pass" : "❌ fail"} | ${c.detail.replace(/\|/g, "/") || "—"} |`),
    "",
    "## Skipped or failed scenes",
    "",
    skipped.length ? skipped.map((s) => `- ${s.id}: ${s.reason}`).join("\n") : "None.",
    "",
    "## Route coverage",
    "",
    "| Route | Scene @ timestamp (full walkthrough) |",
    "|---|---|",
    ...covRows.map((r) => `| \`${r.route}\` | ${r.at || (r.exempt ? `exempt: ${r.exempt}` : "**missing**")} |`),
    "",
    "## Scenes",
    "",
    "| Scene | Start | Length | Voice | Speed-up | Frozen tail | Frame variance (mid/end) | Problems |",
    "|---|---|---|---|---|---|---|---|",
    ...m.segments.map((s) => {
      const f = frameRows.find((r) => r.id === s.id)!;
      return `| ${s.id} ${s.title} | ${mmss(s.offset)} | ${s.duration.toFixed(1)}s | ${s.audio.toFixed(1)}s | ×${s.speed.toFixed(2)} | ${s.frozen.toFixed(1)}s | ${f.vMid.toFixed(0)} / ${f.vEnd.toFixed(0)} | ${f.problems.join("; ") || "—"} |`;
    }),
    "",
  ].join("\n");
  fs.writeFileSync(path.join(OUT, "qa_report.md"), md);
  console.log(md.split("## Route coverage")[0]);
  if (failed.length) process.exit(1);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
