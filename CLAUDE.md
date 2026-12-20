# MediFact AI — notes for Claude Code

Monorepo: `frontend/` (Next.js 15, React 19, TypeScript, Tailwind) and `backend/` (FastAPI, SQLAlchemy, SQLite). See `README.md` and `docs/`.

## HCI, demo data & demo video

Skills (read the matching one before working in that area):
- [`hci-usability-nextjs`](.claude/skills/hci-usability-nextjs/SKILL.md): before editing any page, component or UI text in `frontend/`.
- [`demo-data-seeding`](.claude/skills/demo-data-seeding/SKILL.md): when creating or changing demo/synthetic data.
- [`demo-video-pipeline`](.claude/skills/demo-video-pipeline/SKILL.md): when recording, rendering or fixing the demo video.
- [`voiceover-narration`](.claude/skills/voiceover-narration/SKILL.md): when writing narration or generating the voice.

Commands:
```bash
# backend
cd backend && source .venv/bin/activate
uvicorn app.main:app --port 8000
python -m scripts.seed_demo --reset      # synthetic demo data (demo accounts only)
pytest -q

# frontend
cd frontend && npm run dev               # :3000
npx tsc --noEmit && npm run build

# demo video (dev-only tooling, own package.json)
cd demo_video && npm install && npx playwright install chromium
npm run demo:video                       # seed, record, voice, render, QA → demo_video/out/
npm run demo:screens                     # HCI screenshots of every route
npx playwright test                      # a11y + layout + route coverage
```

Never commit `.env`, `*.db`, `backend/storage/` or `demo_video/out/`.
