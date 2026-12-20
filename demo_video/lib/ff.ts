import { execFileSync, spawnSync } from "node:child_process";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

function systemHas(bin: string): boolean {
  return spawnSync(bin, ["-version"], { stdio: "ignore" }).status === 0;
}

/** ffmpeg/ffprobe: system binaries when installed, otherwise the bundled ffmpeg-static/ffprobe-static (no sudo needed). */
export const FFMPEG: string = process.env.FFMPEG_BIN || (systemHas("ffmpeg") ? "ffmpeg" : (require("ffmpeg-static") as string));
export const FFPROBE: string =
  process.env.FFPROBE_BIN || (systemHas("ffprobe") ? "ffprobe" : (require("ffprobe-static") as { path: string }).path);

export function ff(args: string[], opts: { quiet?: boolean } = {}): void {
  const r = spawnSync(FFMPEG, ["-hide_banner", "-y", "-loglevel", opts.quiet === false ? "info" : "error", ...args], {
    stdio: ["ignore", "inherit", "inherit"],
  });
  if (r.status !== 0) throw new Error(`ffmpeg failed: ${args.join(" ").slice(0, 300)}`);
}

export function ffCapture(args: string[]): string {
  const r = spawnSync(FFMPEG, ["-hide_banner", "-nostats", ...args], { encoding: "utf8", maxBuffer: 1 << 26 });
  return (r.stderr || "") + (r.stdout || "");
}

export function probeDuration(file: string): number {
  const out = execFileSync(FFPROBE, ["-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", file], {
    encoding: "utf8",
  });
  return parseFloat(out.trim());
}
