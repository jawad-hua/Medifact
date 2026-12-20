import fs from "node:fs";
import path from "node:path";
import YAML from "yaml";
import { DEMO_DIR, REPO } from "./common.js";

export interface Scene {
  id: string;
  title?: string;
  route?: string;
  also_routes?: string[];
  role?: string;
  card?: "title" | "closing";
  highlight?: boolean;
  min_seconds?: number;
  expect_text?: string[];
  narration: string;
  /** shorter narration used in the highlights cut (falls back to narration) */
  highlight_narration?: string;
  actions?: unknown[];
}

export function loadScenes(file = path.join(DEMO_DIR, "scenes.yaml")): Scene[] {
  const doc = YAML.parse(fs.readFileSync(file, "utf8")) as { scenes: Scene[] };
  const ids = new Set<string>();
  for (const s of doc.scenes) {
    if (ids.has(s.id)) throw new Error(`duplicate scene id ${s.id}`);
    ids.add(s.id);
    if (!s.narration) throw new Error(`scene ${s.id} has no narration`);
  }
  return doc.scenes;
}

/** Routes a scene visits: route, also_routes and every goto/waitUrl target (templated ids become [id]). */
export function sceneRoutes(s: Scene): string[] {
  const out = new Set<string>();
  const norm = (r: string) =>
    r
      .split("?")[0]
      .replace(/\{state\.record_ids\.\w+\}|\{state\.pending_record_id\}|\{var\.record_id\}/g, "[id]")
      .replace(/\{state\.patient_user_id\}/g, "[id]")
      .replace(/\/$/, "") || "/";
  if (s.route) out.add(norm(s.route));
  for (const r of s.also_routes || []) out.add(norm(r));
  for (const a of (s.actions || []) as Record<string, unknown>[]) if (typeof a.goto === "string") out.add(norm(a.goto));
  return [...out];
}

function logoDataUri(): string {
  const p = path.join(REPO, "frontend", "public", "logo.png");
  return `data:image/png;base64,${fs.readFileSync(p).toString("base64")}`;
}

/** Title / closing card rendered in the app's own palette (navy #0B2545, teal #0F766E). */
export function cardHtml(scene: Scene): string {
  const closing = scene.card === "closing";
  const lines = closing
    ? `<p class="tag">Your health records, verified by you, shared only with your consent.</p>
       <p class="url">github.com/jawad-hua/Medifact</p>
       <p class="built">Built with FastAPI, Next.js, Groq/Gemini and Tesseract</p>
       <p class="note">All people, clinics, laboratories and documents in this video are synthetic.</p>`
    : `<p class="tag">Your health records, verified by you,<br/>shared only with your consent.</p>
       <p class="note">Product walkthrough · synthetic demo data</p>`;
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    html,body{margin:0;height:100%;font-family:Inter,"Segoe UI",Roboto,"Noto Sans",Arial,sans-serif}
    body{display:flex;align-items:center;justify-content:center;color:#fff;
      background:radial-gradient(1200px 600px at 80% -10%,rgba(15,118,110,.45),transparent 60%),
                 radial-gradient(900px 500px at -10% 110%,rgba(15,118,110,.25),transparent 55%),#0B2545}
    .wrap{text-align:center;animation:in .9s ease-out both}
    @keyframes in{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
    img{width:200px;height:200px;border-radius:40px;background:#fff;padding:14px;box-shadow:0 20px 60px rgba(0,0,0,.35)}
    h1{font-size:84px;margin:36px 0 8px;letter-spacing:-1.5px}
    h1 span{color:#4db5a6}
    .tag{font-size:38px;line-height:1.35;color:#e2ebf5;margin:10px 0 0}
    .url{font-size:34px;color:#82d1c3;margin:44px 0 0;font-weight:600}
    .built{font-size:28px;color:#c5d5e9;margin:18px 0 0}
    .note{font-size:22px;color:#9bb5d3;margin:40px 0 0}
  </style></head><body><div class="wrap">
    <img src="${logoDataUri()}" alt="MediFact AI logo"/>
    <h1>MediFact <span>AI</span></h1>${lines}
  </div></body></html>`;
}
