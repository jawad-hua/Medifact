/**
 * Align, normalize, subtitle and render the full walkthrough and the highlights cut.
 *   npx tsx scripts/render.ts [--skip-burn]
 * Inputs: out/scenes/<id>.webm + .json (record.ts), out/audio/<id>.wav + .json (tts.ts).
 * Rules: on-screen time ≥ narration + 0.5 s; freeze the last frame if actions end early; speed idle footage up to 2×
 * if it runs long; never cut speech; loudness −16 LUFS; 0.3 s audio fades; no music.
 */
import fs from "node:fs";
import path from "node:path";
import { OUT, ensureDir } from "../lib/common.js";
import { ff, probeDuration } from "../lib/ff.js";
import { loadScenes, type Scene } from "../lib/scenes.js";

const args = process.argv.slice(2);
const SKIP_BURN = args.includes("--skip-burn");
const SEG = ensureDir(path.join(OUT, "segments"));
const LEAD = 0.4; // narration starts 0.4 s into each scene
const TAIL = 0.6; // ≥ 0.5 s of picture after the last word
const MAX_SPEED = 2;

export interface SegmentInfo {
  id: string;
  title: string;
  file: string;
  duration: number;
  audio: number;
  speed: number;
  frozen: number;
  highlight: boolean;
  cues: { text: string; start: number; end: number }[];
}

const read = <T>(p: string): T | null => (fs.existsSync(p) ? (JSON.parse(fs.readFileSync(p, "utf8")) as T) : null);

const IDLE_MAX_SPEED = 4; // loading/processing waits may play faster than normal footage

type Piece = { a: number; b: number; speed: number };

/** Split [0, V] into normal and idle pieces; idle waits are compressed to ~2.5 s at up to 4×. */
function pieces(V: number, idle: { a: number; b: number }[]): Piece[] {
  const out: Piece[] = [];
  let t = 0;
  for (const span of [...idle].sort((x, y) => x.a - y.a)) {
    const a = Math.max(t, span.a / 1000), b = Math.min(V, span.b / 1000);
    if (b - a < 1) continue;
    if (a > t) out.push({ a: t, b: a, speed: 1 });
    out.push({ a, b, speed: Math.min(IDLE_MAX_SPEED, Math.max(1, (b - a) / 2.5)) });
    t = b;
  }
  if (V - t > 0.05) out.push({ a: t, b: V, speed: 1 });
  return out;
}

function buildSegment(scene: Scene, variant: "full" | "hl"): SegmentInfo | null {
  const rec = read<{ ok: boolean; start: number; end: number; video?: string; idle?: { a: number; b: number }[] }>(
    path.join(OUT, "scenes", `${scene.id}.json`));
  const audioId = variant === "hl" && scene.highlight_narration ? `${scene.id}.hl` : scene.id;
  const aud = read<{ duration: number; cues: SegmentInfo["cues"] }>(path.join(OUT, "audio", `${audioId}.json`));
  if (!rec?.ok || !rec.video || !fs.existsSync(rec.video)) {
    console.warn(`  skip ${scene.id}: no successful recording`);
    return null;
  }
  if (!aud) throw new Error(`no narration audio for ${audioId}; run npm run demo:tts`);
  const V = Math.max(0.5, rec.end - rec.start);
  const parts = pieces(V, rec.idle || []);
  const afterIdle = parts.reduce((n, p) => n + (p.b - p.a) / p.speed, 0);
  // min_seconds may add at most 2.5 s of quiet after the narration (avoids long silent gaps)
  const voiced = aud.duration + LEAD + TAIL;
  const minSec = variant === "full" ? Math.min(scene.min_seconds || 0, voiced + 2.5) : 0;
  const target = Math.max(voiced, minSec);
  let speed = 1;
  if (afterIdle > target * 1.15) speed = Math.min(MAX_SPEED, afterIdle / target);
  const sped = afterIdle / speed;
  const T = Math.max(target, sped);
  const frozen = Math.max(0, T - sped);
  const out = path.join(SEG, `${scene.id}${variant === "hl" ? ".hl" : ""}.mp4`);
  const wav = path.join(OUT, "audio", `${audioId}.wav`);
  const fadeOut = Math.max(0, T - 0.3).toFixed(3);
  const vchain = parts
    .map((p, i) => `[0:v]trim=start=${p.a.toFixed(3)}:end=${p.b.toFixed(3)},setpts=(PTS-STARTPTS)/${(p.speed * speed).toFixed(4)}[p${i}]`)
    .join(";");
  const joinV = `${parts.map((_, i) => `[p${i}]`).join("")}concat=n=${parts.length}:v=1:a=0`;
  ff([
    "-ss", rec.start.toFixed(3), "-t", V.toFixed(3), "-i", rec.video,
    "-i", wav,
    "-filter_complex",
    `${vchain};${joinV},fps=30,scale=1920:1080:flags=lanczos,format=yuv420p,` +
      `tpad=stop_mode=clone:stop_duration=${(frozen + 0.5).toFixed(3)}[v];` +
      `[1:a]aresample=48000,adelay=${Math.round(LEAD * 1000)}:all=1,apad,atrim=0:${T.toFixed(3)},` +
      `afade=t=in:st=0:d=0.3,afade=t=out:st=${fadeOut}:d=0.3[a]`,
    "-map", "[v]", "-map", "[a]", "-t", T.toFixed(3),
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
    out,
  ]);
  const duration = probeDuration(out);
  const cues = aud.cues.map((c) => ({ text: c.text, start: c.start + LEAD, end: c.end + LEAD }));
  const idleSaved = V - afterIdle;
  console.log(`  ✓ ${scene.id}${variant === "hl" ? " [hl]" : ""} ${duration.toFixed(1)}s (video ${V.toFixed(1)}s, idle −${idleSaved.toFixed(1)}s, ×${speed.toFixed(2)}, frozen ${frozen.toFixed(1)}s, voice ${aud.duration.toFixed(1)}s)`);
  return { id: scene.id, title: scene.title || scene.id, file: out, duration, audio: aud.duration, speed, frozen, highlight: !!scene.highlight, cues };
}

const ts = (t: number) => {
  const ms = Math.max(0, Math.round(t * 1000));
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000), s = Math.floor((ms % 60000) / 1000);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(ms % 1000).padStart(3, "0")}`;
};

/** Sentence cues; sentences longer than ~14 words are split at a comma or midpoint, timed by word share. */
function srt(segments: SegmentInfo[]): string {
  const lines: string[] = [];
  let n = 1, offset = 0;
  for (const seg of segments) {
    for (const c of seg.cues) {
      const words = c.text.split(/\s+/);
      const parts: string[] = [];
      if (words.length > 14) {
        const commaAt = words.findIndex((w, i) => i >= 5 && i <= words.length - 5 && /,$/.test(w));
        const cut = commaAt >= 0 ? commaAt + 1 : Math.ceil(words.length / 2);
        parts.push(words.slice(0, cut).join(" "), words.slice(cut).join(" "));
      } else parts.push(c.text);
      let start = c.start;
      const total = words.length;
      for (const p of parts) {
        const dur = ((c.end - c.start) * p.split(/\s+/).length) / total;
        lines.push(String(n++), `${ts(offset + start)} --> ${ts(offset + start + dur)}`, wrap(p), "");
        start += dur;
      }
    }
    offset += seg.duration;
  }
  return lines.join("\n");
}

const wrap = (t: string, max = 52) => {
  if (t.length <= max) return t;
  const words = t.split(" ");
  let best = 0;
  for (let i = 1, len = 0; i < words.length; i++) {
    len += words[i - 1].length + 1;
    if (Math.abs(len - t.length / 2) < Math.abs(best - t.length / 2)) best = len;
  }
  return `${t.slice(0, best).trim()}\n${t.slice(best).trim()}`;
};

function concat(segments: SegmentInfo[], name: string): { mp4: string; srt: string; subtitled?: string } {
  const list = path.join(SEG, `${name}.txt`);
  fs.writeFileSync(list, segments.map((s) => `file '${s.file}'`).join("\n"));
  const joined = path.join(SEG, `${name}.joined.mp4`);
  ff(["-f", "concat", "-safe", "0", "-i", list, "-c", "copy", joined]);
  const mp4 = path.join(OUT, `${name}.mp4`);
  // integrated loudness −16 LUFS, true peak −1.5 dB
  ff(["-i", joined, "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
    "-movflags", "+faststart", mp4]);
  fs.rmSync(joined);
  const srtFile = path.join(OUT, `${name}.srt`);
  fs.writeFileSync(srtFile, srt(segments));
  if (SKIP_BURN) return { mp4, srt: srtFile };
  const subtitled = path.join(OUT, `${name}_subtitled.mp4`);
  // libass sizes are relative to a 288-line canvas: FontSize 11 ≈ 41 px at 1080p. Opaque navy box (BorderStyle 3).
  const style = "FontName=DejaVu Sans,FontSize=11,PrimaryColour=&H00FFFFFF,OutlineColour=&H2045250B,BackColour=&H2045250B," +
    "BorderStyle=3,Outline=5,Shadow=0,MarginV=18,Alignment=2";
  ff(["-i", mp4, "-vf", `subtitles='${srtFile.replace(/'/g, "\\'")}':force_style='${style}'`,
    "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", "-pix_fmt", "yuv420p", "-c:a", "copy",
    "-movflags", "+faststart", subtitled]);
  return { mp4, srt: srtFile, subtitled };
}

function narrationScript(full: SegmentInfo[], scenes: Scene[]): string {
  const lines = ["# MediFact AI demo — narration script", "", "| # | Time | Scene | Narration |", "|---|---|---|---|"];
  let t = 0;
  for (const seg of full) {
    const s = scenes.find((x) => x.id === seg.id)!;
    lines.push(`| ${seg.id} | ${ts(t).slice(3, 8)}–${ts(t + seg.duration).slice(3, 8)} | ${seg.title} | ${s.narration} |`);
    t += seg.duration;
  }
  lines.push("", `Total: ${(t / 60).toFixed(1)} min. Voice: see qa_report.md.`);
  return lines.join("\n");
}

async function main() {
  const scenes = loadScenes();
  console.log("Building segments…");
  const segments = scenes.map((s) => buildSegment(s, "full")).filter((s): s is SegmentInfo => !!s);
  const hl = scenes
    .filter((s) => s.highlight)
    .map((s) => (s.highlight_narration ? buildSegment(s, "hl") : segments.find((x) => x.id === s.id) || null))
    .filter((s): s is SegmentInfo => !!s);
  console.log("Rendering full walkthrough…");
  const full = concat(segments, "medifact_full_walkthrough");
  console.log("Rendering highlights…");
  const highlights = concat(hl, "medifact_highlights");
  fs.writeFileSync(path.join(OUT, "narration_script.md"), narrationScript(segments, scenes));
  const manifest = {
    rendered_at: new Date().toISOString(),
    full: { file: full.mp4, subtitled: full.subtitled, srt: full.srt, duration: probeDuration(full.mp4) },
    highlights: { file: highlights.mp4, subtitled: highlights.subtitled, srt: highlights.srt, duration: probeDuration(highlights.mp4) },
    segments: segments.map((s, i) => ({ ...s, offset: segments.slice(0, i).reduce((a, b) => a + b.duration, 0) })),
    highlight_ids: hl.map((s) => s.id),
    highlight_segments: hl.map((s, i) => ({ ...s, offset: hl.slice(0, i).reduce((a, b) => a + b.duration, 0) })),
  };
  fs.writeFileSync(path.join(OUT, "render_manifest.json"), JSON.stringify(manifest, null, 2));
  console.log(`\nFull: ${(manifest.full.duration / 60).toFixed(2)} min · Highlights: ${(manifest.highlights.duration / 60).toFixed(2)} min`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
