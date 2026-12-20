---
name: demo-video-pipeline
description: Use when recording, rendering, re-recording or fixing the MediFact automated demo video (demo_video/ folder, scenes.yaml, Playwright recorder, ffmpeg render, QA report, contact sheet).
---

# Demo video pipeline

One command: `cd demo_video && npm run demo:video` (seed → servers → record → TTS → align → render → QA).
Partial runs: `npm run demo:record -- --only C2,C5`, `npm run demo:tts`, `npm run demo:render`, `npm run demo:qa`.

## Folder layout
```
demo_video/
  package.json            dev-only deps (playwright, axe, yaml, tsx, kokoro-js, ffmpeg-static, ffprobe-static)
  playwright.config.ts    test config (a11y/layout specs)
  scenes.yaml             the scene plan (data, read by the player)
  scripts/
    run-all.ts            orchestrator for demo:video
    servers.ts            checks/starts backend :8000 and frontend :3000
    record.ts             per-scene Playwright recorder (1920x1080, video on)
    tts.ts                male voice per scene (Kokoro → edge-tts → ElevenLabs)
    render.ts             align, normalize, concat, subtitles, highlights
    qa.ts                 frames, contact sheet, checks, qa_report.md
    screenshot-all.ts     before/after HCI screenshots
    routes.ts             route discovery + coverage check
  lib/                    cursor overlay, helpers, ffmpeg wrappers
  tests/                  a11y.spec.ts, layout.spec.ts, coverage.spec.ts
  assets/docs/            synthetic documents (committed)
  out/                    renders, frames, audio, recordings (gitignored)
```

## scenes.yaml schema
```yaml
- id: C2                      # unique, sorted order = playback order
  title: Upload and verify     # shown in QA report
  route: /patient/records/upload   # every discovered route must appear in ≥1 scene (route or also_routes)
  also_routes: []
  role: patient | doctor | doctor_pending | admin | public | onboarding
  card: title | closing        # optional: rendered card instead of a browser recording
  highlight: true              # included in the highlights cut
  min_seconds: 12
  expect_text: ["Verify"]      # key text that must be in the DOM at the end (QA)
  narration: "…"               # EN, 2–3 short sentences (full cut)
  highlight_narration: "…"     # optional shorter line for the highlights cut
  actions:                     # Playwright steps, interpreted by lib/actions.ts
    - goto: /patient/records/upload
    - upload: { selector: 'input[type=file]', file: assets/docs/live_upload_prescription.png }
    - waitText: Review extracted
    - click: { role: button, name: Verify and save }
    - highlight: { text: Confidence }
    - scroll: bottom
    - type: { label: Search, text: HbA1c }
    - pause: 1000
```

## Recording quality rules
- Chromium, 1920×1080, `deviceScaleFactor: 1`, `recordVideo` per scene (one context per scene).
- Visible cursor overlay with click ripple; typing 40–60 ms/char.
- Wait on content: selectors/text, `networkidle`, spinners gone. Pacing pause 0.6–1.2 s after meaningful changes. Never end a scene on a spinner, skeleton, blank page or error toast.
- Smooth scrolling; highlight key elements (confidence badges, citations, verify button, QR, sign button).
- Prefer role/text selectors; add `data-testid` only when unavoidable, and log it.
- Retries: each scene up to 2 retries (3 attempts). After 3 failures: skip, record in QA, continue.
- Coverage: `npm run demo:coverage` fails if any `frontend/src/app/**/page.tsx` route has no scene.

## ffmpeg
- Binary from `ffmpeg-static` (no sudo needed); system `ffmpeg` is used if present.
- Encode: `-c:v libx264 -preset veryfast -crf 20 -r 30 -pix_fmt yuv420p -c:a aac -b:a 160k`.
- Frame grabs: put `-ss` **before** `-i` for fast seeking: `ffmpeg -ss 12.5 -i in.mp4 -frames:v 1 out.png`.
- Freeze last frame to extend: `tpad=stop_mode=clone:stop_duration=N`. Speed up footage: `setpts=PTS/1.5` (≤ 2×).
- Idle spans (the recorder logs waits > 1.5 s on loading/OCR/AI in `out/scenes/<id>.json` → `idle`) are fast-forwarded to ~2.5 s at up to 4× before the overall ≤ 2× fit, so long processing never dominates a scene.
- Loudness: `loudnorm=I=-16:TP=-1.5:LRA=11`. Fades 0.3 s between scenes (`afade`).
- Subtitles burned with `subtitles=file.srt:force_style=...`.

## Outputs (`demo_video/out/`)
`medifact_full_walkthrough.mp4`, `..._subtitled.mp4`, `medifact_highlights.mp4`, `..._subtitled.mp4`, `.srt` for each, `narration_script.md`, `qa_report.md`, `frames/`, `contact_sheet.png`.

## QA steps
1. Route coverage table (route → scene id → timestamp).
2. Midpoint + end frames per scene → contact sheet.
3. Frame checks: not blank (variance), DOM text captured at scene end has no spinner/skeleton/error text and contains `expect_text`.
4. Audio: scene audio ≤ video segment, integrated loudness ≈ −16 LUFS, no silent gap > 4 s outside cards.
5. Write `qa_report.md`. Then **open the contact sheet and sample frames yourself**, fix bad scenes, re-record with `--only`, re-render.
