---
name: hci-usability-nextjs
description: Use before editing any page, component, or user-facing text in frontend/ (Next.js app). Covers the spacing scale, page rhythm, alignment and hierarchy rules, Nielsen/Gestalt/Fitts/Hick checklists, WCAG 2.2 AA checks, empty/loading/error states, and the "theme unchanged, no redesign" rule.
---

# HCI & usability rules for the MediFact frontend

## Hard rule: no redesign
- Do **not** change colors, fonts, the logo, the sidebar design, page structure, routes, API contracts or business logic.
- Allowed: Tailwind spacing/size classes, small markup, `aria-*`, `title`, empty/loading/error states, clearer copy, and `data-testid` hooks.
- If a color fails contrast, use a darker shade **of the same family** (`slate-400` → `slate-500`/`slate-600`, `teal-500` → `teal-700`).
- Fix shared components first (`src/components/ui.tsx`, `Portal.tsx`, `charts.tsx`), then individual pages.

## Spacing scale (Tailwind 4/8 steps only)
| Use | Classes |
|---|---|
| Page padding | `px-4 sm:px-6 lg:px-8` (already provided by `Portal.tsx` `<main>`) |
| Section gap | `space-y-6` |
| Card padding | `p-4 sm:p-6` |
| Inside a card | `space-y-3` or `space-y-4` |
| Grid gaps | `gap-4` or `gap-6` (`gap-2/3` only for inline chips/buttons) |

Avoid arbitrary values (`mt-[13px]`), odd steps (`p-7`, `gap-5`) and mixed sibling gaps.

## Alignment and hierarchy
- One consistent left edge per page for heading, cards and tables. Card header aligns with card body.
- Labels above inputs, full-width inputs inside forms, numbers right-aligned in tables (`text-right tabular-nums`).
- Prose blocks capped at about 80 characters (`max-w-prose` / `max-w-3xl`).
- One `<h1>` per page (the `PageHeader`), then `h2` for section/card titles, `h3` below that. Same size per level on every page.
- Body text ≥ 14 px (`text-sm`); inputs on mobile keep the 16 px rule in `globals.css`.
- One primary action per view (`btn-primary`), secondary lighter (`btn-secondary`/`btn-ghost`), destructive separated and `btn-danger`.
- No horizontal page scroll at 390 px. Tables live in `overflow-x-auto` wrappers. Long names: `truncate` + `title`, with `min-w-0` on flex children.

## Nielsen's 10 heuristics checklist
1. Visibility of status: specific loading text ("Loading lab reports…"), success/error feedback after every action.
2. Real-world match: plain words; expand abbreviations (BD = twice daily, SOS = when needed).
3. Control & freedom: Cancel on multi-step flows; confirm only destructive actions.
4. Consistency: same button order (secondary left, primary right), same date format (`formatDate`), same badge for the same status.
5. Error prevention: disable submit until valid; show file type/size hints before upload.
6. Recognition over recall: clear labels, helpful empty states, active family profile always visible.
7. Efficiency: quick actions on overview pages.
8. Minimalism: no duplicated text; progressive disclosure for long details.
9. Error recovery: say what happened and what to do; never raw JSON or stack traces.
10. Help: short helper text or tooltips on non-obvious fields.

## Gestalt, Fitts, Hick
- Proximity: related fields grouped in one card. Similarity: same status = same `StatusBadge`.
- Fitts: interactive targets ≥ 44×44 px on mobile (sidebar items, Taken/Skip, row actions, modal buttons). Use `min-h-[44px]` / `h-11 w-11` for icon buttons.
- Hick: keep visible choices short; sidebar stays grouped into sections (grouping only, same items).

## WCAG 2.2 AA
- Contrast ≥ 4.5:1 for text (≥ 3:1 large text/UI). Do not use `slate-400` for text on white; `slate-500` is the minimum for small text.
- Status never by color alone: badges carry text (and an icon where available).
- Every input has a visible `<label>` (use the `Field` component). Icon-only buttons need `aria-label`.
- Never remove focus rings. Modals: `role="dialog"`, `aria-modal`, focus trapped, close on Esc.
- Images/logos have `alt`; charts have a one-line text summary (`aria-label` or caption).
- Respect `prefers-reduced-motion` (global rule in `globals.css`).

## State pattern (every list, table and chart)
```tsx
if (loading) return <LoadingBlock label="Loading medications…" />;
if (error)   return <ErrorBlock message={error} onRetry={load} />;
if (!items.length) return <EmptyState title="No lab reports yet" hint="Upload your first report to see results here." action={<Link className="btn-primary" href="/patient/records/upload">Upload report</Link>} />;
```

## Audit table template (`docs/HCI_AUDIT.md`)
| # | Route | Width | Principle | Issue (what the user experiences) | Severity 1–4 | Fix | Status | Verified |
|---|---|---|---|---|---|---|---|---|

Severity: 4 = blocks a task, 3 = major friction or a WCAG AA failure, 2 = minor, 1 = cosmetic. Fix all 3–4, and 1–2 when the fix is small and safe.

## Verify
- `cd frontend && npx tsc --noEmit && npm run build`
- `cd demo_video && npx playwright test tests/a11y.spec.ts tests/layout.spec.ts`
- `npx tsx scripts/screenshot-all.ts --out docs/hci/after`
