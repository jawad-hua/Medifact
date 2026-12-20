---
name: voiceover-narration
description: Use when writing or editing demo-video narration text in demo_video/scenes.yaml, or generating/aligning the male AI voiceover, loudness and subtitles (demo_video/scripts/tts.ts and render.ts).
---

# Voiceover & narration

## Voice (male), in order of preference
1. **Kokoro TTS** locally via `kokoro-js` (ONNX, free, offline after first model download). Male voices: `am_michael` (default, calm US), `am_adam`, `am_eric`, `bm_george` (UK), `bm_lewis`. Run `npm run demo:voices` to list voices.
2. **edge-tts** (free, needs internet): `en-US-GuyNeural` or `en-GB-RyanNeural`. Verify with `edge-tts --list-voices`.
3. **ElevenLabs** only if `ELEVENLABS_API_KEY` is set (never required).
Override with `TTS_ENGINE=kokoro|edge|elevenlabs` and `TTS_VOICE=...`. The engine/voice used is written to `out/qa_report.md`.

## Style
- Calm, confident, professional. Simple English. 2–3 short sentences per scene. No filler ("So,", "Basically").
- ~140–150 words per minute → ~2.4 words/second. A 10 s scene holds ~22 words.
- Say only what is visible on screen at that moment.

## Medical-safety wording
- The app **organizes and explains** records. It never diagnoses, prescribes, or changes doses.
- Say "the patient verifies…", "answers cite the patient's own records", "shared only with consent", "the doctor signs".
- Never: "MediFact diagnoses", "AI recommends a dose", "the app treats".
- Lab status comes from the **printed** reference range only.

## Alignment
1. Generate audio per scene first; measure duration with ffprobe.
2. Scene on-screen time ≥ audio + 0.5 s. Freeze the last frame if actions end early; speed idle waits up to 2× if long.
3. Never cut speech mid-sentence.

## Audio polish
- Loudness normalized to −16 LUFS (`loudnorm=I=-16:TP=-1.5:LRA=11`), 0.3 s fades between scenes. No background music.

## Subtitles
- `.srt` from narration with real timings (sentence-level cues, split by word count proportional to audio length).
- One MP4 with burned-in subtitles and one without.

## Optional Urdu track
- edge-tts `ur-PK-AsadNeural` (verify with `--list-voices`), separate MP4. English is required; Urdu is optional.
