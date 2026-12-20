/**
 * One command: npm run demo:video
 *   seed (python -m scripts.seed_demo --reset) → servers up → route coverage → record → voice → render → QA.
 * Flags: --step seed|record|tts|render|qa (run one step), --skip-seed, --skip-record
 */
import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { API, BASE, REPO } from "../lib/common.js";
import { FFMPEG } from "../lib/ff.js";

const args = process.argv.slice(2);
const stepArg = (() => {
  const i = args.indexOf("--step");
  return i >= 0 ? args[i + 1] : null;
})();
const started: ChildProcess[] = [];
const DEMO = path.join(REPO, "demo_video");

function run(cmd: string, cmdArgs: string[], cwd = DEMO): void {
  console.log(`\n$ ${cmd} ${cmdArgs.join(" ")}`);
  const r = spawnSync(cmd, cmdArgs, { cwd, stdio: "inherit", env: process.env });
  if (r.status !== 0) throw new Error(`${cmd} ${cmdArgs.join(" ")} exited with ${r.status}`);
}

async function up(url: string): Promise<boolean> {
  try {
    const r = await fetch(url, { signal: AbortSignal.timeout(3000) });
    return r.status < 500;
  } catch {
    return false;
  }
}

async function waitUp(url: string, seconds: number): Promise<void> {
  for (let i = 0; i < seconds; i++) {
    if (await up(url)) return;
    await new Promise((r) => setTimeout(r, 1000));
  }
  throw new Error(`${url} did not come up within ${seconds}s`);
}

function python(): string {
  const venv = path.join(REPO, "backend", ".venv", "bin", "python");
  return fs.existsSync(venv) ? venv : "python3";
}

async function servers(): Promise<void> {
  if (!(await up(`${API}/api/health`))) {
    console.log("Starting backend on :8000 …");
    const uvicorn = path.join(REPO, "backend", ".venv", "bin", "uvicorn");
    started.push(spawn(fs.existsSync(uvicorn) ? uvicorn : "uvicorn", ["app.main:app", "--port", "8000"],
      { cwd: path.join(REPO, "backend"), stdio: "ignore" }));
    await waitUp(`${API}/api/health`, 60);
  }
  if (!(await up(`${BASE}/login`))) {
    console.log("Starting frontend on :3000 (production build) …");
    const fe = path.join(REPO, "frontend");
    if (!fs.existsSync(path.join(fe, ".next", "BUILD_ID"))) run("npm", ["run", "build"], fe);
    started.push(spawn("npm", ["run", "start", "--", "-p", "3000"], { cwd: fe, stdio: "ignore" }));
    await waitUp(`${BASE}/login`, 90);
  }
  console.log("✓ backend and frontend are up");
}

function hasFfmpeg(): boolean {
  return spawnSync(FFMPEG, ["-version"], { stdio: "ignore" }).status === 0;
}

async function main() {
  const steps = stepArg ? [stepArg] : ["seed", "servers", "coverage", "record", "tts", "render", "qa"];
  for (const step of steps) {
    if (step === "seed" && !args.includes("--skip-seed"))
      run(python(), ["-m", "scripts.seed_demo", "--reset"], path.join(REPO, "backend"));
    if (step === "servers" || (stepArg && ["record"].includes(stepArg))) await servers();
    if (step === "coverage") run("npx", ["tsx", "scripts/routes.ts", "--check"]);
    if (step === "record" && !args.includes("--skip-record")) run("npx", ["tsx", "scripts/record.ts"]);
    if (step === "tts") run("npx", ["tsx", "scripts/tts.ts"]);
    if (step === "render" || step === "qa") {
      if (!hasFfmpeg()) {
        console.error("\nffmpeg is not available. Install it with:  sudo apt install -y ffmpeg");
        console.error("Recording and voice are done; re-run `npm run demo:render && npm run demo:qa` afterwards.");
        process.exitCode = 2;
        return;
      }
      run("npx", ["tsx", step === "render" ? "scripts/render.ts" : "scripts/qa.ts"]);
    }
  }
  console.log(`\nDone. Outputs in ${path.join(DEMO, "out")}`);
}

main()
  .catch((e) => {
    console.error(`\n✗ ${(e as Error).message}`);
    process.exitCode = 1;
  })
  .finally(() => {
    for (const p of started) p.kill("SIGTERM");
  });
