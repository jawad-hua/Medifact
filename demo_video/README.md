# demo_video (dev-only)

Tooling for HCI screenshots, accessibility/layout tests and the automated narrated MediFact demo video.
Nothing here is a runtime dependency of the app. See `.claude/skills/demo-video-pipeline/SKILL.md`.

```bash
npm install && npx playwright install chromium
npm run demo:video      # full pipeline → out/
```
