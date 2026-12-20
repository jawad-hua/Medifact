/**
 * Male AI voiceover per scene.
 *   npx tsx scripts/tts.ts [--only C2,C5] [--force]
 *   npx tsx scripts/tts.ts --list-voices
 * Engine order: Kokoro (local, free; default voice am_michael) → edge-tts (en-US-GuyNeural) → ElevenLabs (only if
 * ELEVENLABS_API_KEY is set and TTS_ENGINE=elevenlabs). Override with TTS_ENGINE / TTS_VOICE.
 * Output: out/audio/<id>.wav (mono 24 kHz) + out/audio/<id>.json (duration, per-sentence timings, engine, voice).
 */
import { execFileSync, spawnSync } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { OUT, ensureDir } from "../lib/common.js";
import { FFMPEG, probeDuration } from "../lib/ff.js";
import { loadScenes } from "../lib/scenes.js";

const args = process.argv.slice(2);
const ONLY = (() => {
  const i = args.indexOf("--only");
  return i >= 0 ? args[i + 1].split(",") : null;
})();
const FORCE = args.includes("--force");
const AUDIO = ensureDir(path.join(OUT, "audio"));
const SR = 24000;
const GAP = 0.28; // seconds of silence between sentences

/** Pronunciation fixes applied to the spoken text only (subtitles keep the original spelling). */
const SAY: [RegExp, string][] = [
  [/\bHbA1c\b/g, "H B A one C"],
  [/\bMediFact\b/g, "Medi-Fact"],
  [/\bPMDC\b/g, "P M D C"],
  [/\bPDF\b/g, "P D F"],
  [/\bQR\b/g, "Q R"],
  [/\bDr\.\s/g, "Doctor "],
  [/\bGroq\b/g, "Grock"],
  [/\bNext\.js\b/g, "Next J S"],
  [/\bFastAPI\b/g, "Fast A P I"],
];
export const spoken = (t: string) => SAY.reduce((s, [re, rep]) => s.replace(re, rep), t);
export const sentences = (t: string) => t.match(/[^.!?]+[.!?]+(\s|$)|[^.!?]+$/g)!.map((s) => s.trim()).filter(Boolean);

interface Engine {
  name: string;
  voice: string;
  synth(text: string): Promise<Float32Array>;
}

function toWav(samples: Float32Array, sr = SR): Buffer {
  const buf = Buffer.alloc(44 + samples.length * 2);
  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + samples.length * 2, 4);
  buf.write("WAVEfmt ", 8);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(sr, 24);
  buf.writeUInt32LE(sr * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(samples.length * 2, 40);
  for (let i = 0; i < samples.length; i++) buf.writeInt16LE(Math.max(-1, Math.min(1, samples[i])) * 32767, 44 + i * 2);
  return buf;
}

/** Decode any audio file to mono float32 at SR using ffmpeg. */
function decode(file: string): Float32Array {
  const raw = execFileSync(FFMPEG, ["-v", "error", "-i", file, "-f", "f32le", "-ac", "1", "-ar", String(SR), "-"], { maxBuffer: 1 << 28 });
  return new Float32Array(raw.buffer, raw.byteOffset, raw.length / 4);
}

async function kokoro(voice: string): Promise<Engine> {
  const { KokoroTTS } = await import("kokoro-js");
  const tts = await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", { dtype: "q8", device: "cpu" });
  return {
    name: "kokoro",
    voice,
    async synth(text) {
      const a = await tts.generate(text, { voice: voice as never, speed: 0.98 });
      const audio = (a as unknown as { audio: Float32Array; sampling_rate: number });
      if (audio.sampling_rate === SR) return audio.audio;
      const tmp = path.join(AUDIO, "_tmp.wav");
      await (a as unknown as { save(p: string): Promise<void> }).save(tmp);
      return decode(tmp);
    },
  };
}

function edge(voice: string): Engine {
  const bin = process.env.EDGE_TTS_BIN || "edge-tts";
  const ok = spawnSync(bin, ["--help"], { stdio: "ignore" }).status === 0;
  if (!ok) throw new Error("edge-tts not installed (pip install edge-tts)");
  return {
    name: "edge-tts",
    voice,
    async synth(text) {
      const tmp = path.join(AUDIO, "_tmp.mp3");
      execFileSync(bin, ["--voice", voice, "--rate", "-4%", "--text", text, "--write-media", tmp]);
      return decode(tmp);
    },
  };
}

function elevenlabs(voice: string): Engine {
  const key = process.env.ELEVENLABS_API_KEY;
  if (!key) throw new Error("ELEVENLABS_API_KEY not set");
  return {
    name: "elevenlabs",
    voice,
    async synth(text) {
      const r = await fetch(`https://api.elevenlabs.io/v1/text-to-speech/${voice}`, {
        method: "POST",
        headers: { "xi-api-key": key, "content-type": "application/json", accept: "audio/mpeg" },
        body: JSON.stringify({ text, model_id: "eleven_multilingual_v2" }),
      });
      if (!r.ok) throw new Error(`ElevenLabs ${r.status}`);
      const tmp = path.join(AUDIO, "_tmp.mp3");
      fs.writeFileSync(tmp, Buffer.from(await r.arrayBuffer()));
      return decode(tmp);
    },
  };
}

export async function pickEngine(): Promise<Engine> {
  const want = process.env.TTS_ENGINE;
  const tries: [string, () => Promise<Engine> | Engine][] = [
    ["kokoro", () => kokoro(process.env.TTS_VOICE || "am_michael")],
    ["edge", () => edge(process.env.TTS_VOICE || "en-US-GuyNeural")],
    ["elevenlabs", () => elevenlabs(process.env.TTS_VOICE || "pNInz6obpgDQGcFmaJgB")], // "Adam" (male)
  ];
  const order = want ? tries.filter(([n]) => n === want) : tries.filter(([n]) => n !== "elevenlabs");
  for (const [name, make] of order) {
    try {
      const e = await make();
      console.log(`TTS engine: ${e.name}, voice ${e.voice}`);
      return e;
    } catch (err) {
      console.warn(`TTS engine ${name} unavailable: ${(err as Error).message}`);
    }
  }
  throw new Error("No TTS engine available. Install kokoro-js (npm i) or edge-tts (pip install edge-tts).");
}

async function main() {
  if (args.includes("--list-voices")) {
    const { KokoroTTS } = await import("kokoro-js");
    const tts = await KokoroTTS.from_pretrained("onnx-community/Kokoro-82M-v1.0-ONNX", { dtype: "q8", device: "cpu" });
    const male = Object.entries(tts.voices as Record<string, { name: string; language: string; gender: string }>)
      .filter(([, v]) => v.gender === "Male");
    for (const [id, v] of male) console.log(`${id.padEnd(12)} ${v.name.padEnd(10)} ${v.language}`);
    return;
  }
  const base = loadScenes().filter((s) => !ONLY || ONLY.includes(s.id));
  // highlight variants are synthesized as "<id>.hl"
  const scenes = [
    ...base,
    ...base.filter((s) => s.highlight && s.highlight_narration).map((s) => ({ ...s, id: `${s.id}.hl`, narration: s.highlight_narration! })),
  ];
  let engine: Engine | null = null;
  for (const s of scenes) {
    const meta = path.join(AUDIO, `${s.id}.json`);
    const engineKey = `${process.env.TTS_ENGINE || "auto"}|${process.env.TTS_VOICE || ""}`;
    const hash = crypto.createHash("sha1").update(engineKey + "|" + s.narration).digest("hex").slice(0, 12);
    if (!FORCE && fs.existsSync(meta) && JSON.parse(fs.readFileSync(meta, "utf8")).hash === hash) {
      console.log(`= ${s.id} (cached)`);
      continue;
    }
    engine ??= await pickEngine();
    const parts: Float32Array[] = [];
    const cues: { text: string; start: number; end: number }[] = [];
    let t = 0;
    for (const sentence of sentences(s.narration)) {
      const pcm = await engine.synth(spoken(sentence));
      // trim leading/trailing near-silence produced by the model
      let a = 0, b = pcm.length - 1;
      while (a < b && Math.abs(pcm[a]) < 0.004) a++;
      while (b > a && Math.abs(pcm[b]) < 0.004) b--;
      const clip = pcm.subarray(Math.max(0, a - 240), Math.min(pcm.length, b + 480));
      cues.push({ text: sentence, start: t, end: t + clip.length / SR });
      parts.push(clip, new Float32Array(Math.round(GAP * SR)));
      t += clip.length / SR + GAP;
    }
    const total = parts.reduce((n, p) => n + p.length, 0) - Math.round(GAP * SR);
    const out = new Float32Array(total);
    let off = 0;
    for (const p of parts) {
      out.set(p.subarray(0, Math.min(p.length, total - off)), off);
      off += p.length;
      if (off >= total) break;
    }
    const wav = path.join(AUDIO, `${s.id}.wav`);
    fs.writeFileSync(wav, toWav(out));
    const duration = probeDuration(wav);
    const words = s.narration.split(/\s+/).length;
    fs.writeFileSync(meta, JSON.stringify({ id: s.id, hash, engine: engine.name, voice: engine.voice, duration, words,
      wpm: Math.round((words / duration) * 60), cues }, null, 2));
    console.log(`✓ ${s.id} ${duration.toFixed(1)}s (${Math.round((words / duration) * 60)} wpm)`);
  }
  fs.rmSync(path.join(AUDIO, "_tmp.wav"), { force: true });
  fs.rmSync(path.join(AUDIO, "_tmp.mp3"), { force: true });
}

if (process.argv[1] && path.resolve(process.argv[1]).endsWith(path.join("scripts", "tts.ts"))) {
  main().catch((e) => {
    console.error(e);
    process.exit(1);
  });
}
