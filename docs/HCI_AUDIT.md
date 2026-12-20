# HCI & Usability Audit

Date: 2026-12-20 · Branch `feature/hci-demo-video` · Theme, routes, API contracts and behaviour unchanged.

**Method**
- Full-page screenshots of every route for every role (patient, doctor, pending doctor, onboarding patient, admin, public) at 390×844, 768×1024 and 1440×900, with the synthetic demo data (`python -m scripts.seed_demo --reset`).
  - Before: [`docs/hci/before/`](hci/before/) · After: [`docs/hci/after/`](hci/after/) (`<role>/<route>-<width>.png`; the doctor patient workspace also has one file per tab).
  - Script: `cd demo_video && npm run demo:screens -- --out docs/hci/after`
- Automated checks (`demo_video/tests/`): `layout.spec.ts` (no horizontal scroll, no element overflowing the viewport, targets ≥ 40 px at 390) and `a11y.spec.ts` (axe-core, WCAG 2.0/2.1/2.2 A+AA, fails on serious/critical) for 38 route/role targets.
- Code review of the shared components (`ui.tsx`, `Portal.tsx`, `charts.tsx`, `FamilySelect.tsx`, `SiteFooter.tsx`, `globals.css`) and every `page.tsx`.

**Result summary**

| Check | Before | After |
|---|---|---|
| Layout checks (114 = 38 targets × 3 widths) | 77 passed / 37 failed | **114 passed** |
| Pages with horizontal scroll at 390 px | 1 (`/patient/overview`, 438 px wide) | **0** |
| Targets < 40 px at 390 px | 37 pages affected (≈ 330 elements) | **0** (documented exceptions: native checkboxes inside ≥ 44 px label rows, footer copy) |
| axe serious/critical (76 = 38 targets × 2 widths) | 4 passed / 72 failed | **76 passed, 0 violations** |
| axe moderate/minor | 0 | 0 |

Severity: 4 = blocks a task · 3 = major friction or WCAG AA failure · 2 = minor · 1 = cosmetic.

| # | Route | Width | Principle | Issue (what the user experiences) | Severity 1–4 | Fix | Status | Verified |
|---|---|---|---|---|---|---|---|---|
| 1 | `/patient/overview` | 390 | Layout / no horizontal scroll | Page is 438 px wide; cards and the lab list are cut off on the right and the page scrolls sideways. | 4 | Implicit grid tracks grew to their content. Added `grid-cols-1` to every responsive grid (74 grids app-wide) and `min-w-0` on the lab/appointment column. | Fixed | layout.spec ✓, [after](hci/after/patient/patient_overview-390.png) |
| 2 | `/patient/overview` | 390 | Fitts / recognition | Today's doses: Taken/Skip/Missed buttons squeeze the medicine name to "C…" and "Gl…"; the buttons are 28 px tall. | 3 | Dose actions wrap to their own row under the name on phones (aligned with the name); buttons ≥ 44 px; full name in `title`. | Fixed | layout.spec ✓, after screenshot |
| 3 | `/patient/overview` | all | Match with the real world / accuracy | "Wellness this week" *adds up* measurements: "BP systolic 1069 mmHg", "Heart rate 577 bpm", "Weight 217.6 kg". | 3 | Measurements (BP, heart rate, weight, sleep) show the **average**, counts (minutes, glasses) show the **total**, each labelled "avg"/"total". Display only; API unchanged. | Fixed | after screenshot (133.6 mmHg avg) |
| 4 | Portal header (all signed-in pages) | all | Accessibility (WCAG 2.5.3 label in name) | Notification bell's accessible name "Notifications" does not include its visible unread count. | 3 | `aria-label="Notifications, 3 unread"`, badge `aria-hidden`, `aria-expanded`. | Fixed | a11y.spec ✓ |
| 5 | All pages (footer) | all | Contrast (WCAG 1.4.3) | Footer text 4.39:1 on the page background. | 3 | `text-slate-500` → `text-slate-600`, 11 px → 12 px. | Fixed | a11y.spec ✓ |
| 6 | Overview, prescriptions, medications, timeline, doctor workspace… | all | Contrast | Metadata in `text-slate-400` at 10–12 px (2.45–2.56:1). | 3 | Every text use of `slate-400` → `slate-500` (same family, 48 class lists); on tinted backgrounds `slate-600`. Placeholders unchanged. | Fixed | a11y.spec ✓ |
| 7 | `/login`, `/patient/medications`, `/patient/notifications` | all | Contrast | Grey text on tinted surfaces (4.34–4.39:1). | 3 | `slate-500` → `slate-600` on those surfaces. | Fixed | a11y.spec ✓ |
| 8 | Labs, insights, records, doctor-access, agents, doctor workspace, charts | all | Keyboard access (WCAG 2.1.1) | Wide tables/charts scroll horizontally but cannot be reached or scrolled with the keyboard. | 3 | 24 scroll wrappers: `tabIndex=0`, `role="region"`, `aria-label`, visible focus ring. | Fixed | a11y.spec ✓ |
| 9 | `/doctor/consultations`, `/doctor/prescriptions`, `/patient/records` | all | Labels (WCAG 4.1.2) | Filter dropdowns have no accessible name. | 3 | `aria-label="Filter by status/category"`. | Fixed | a11y.spec ✓ |
| 10 | `/patient/family` | all | Semantics | `<dl>` contains a `<p>` (screen readers misreport the list). | 2 | Notes rendered as a `dt`/`dd` pair (`dt` visually hidden). | Fixed | a11y.spec ✓ |
| 11 | All pages | 390 | Fitts (WCAG 2.5.8) | Buttons 28–32 px, inputs 38 px, menu/logout/close icons 22–32 px, tabs 28 px, chips 27–30 px, card-header links 16 px. | 3 | Mobile-only rules: `.btn-base` and `.input-base` ≥ 44 px; new `.tap-target` utility (≥ 44 px on phones, same look) on text links, tabs, chips, segment controls; icon buttons `h-11 w-11` on phones; sidebar items ≥ 44 px in the drawer. Desktop density unchanged. | Fixed | layout.spec ✓ (0 small targets) |
| 12 | `/patient/timeline` | 390 | Layout | Search box squeezed to 30 px beside the filters. | 3 | Search form takes a full row on phones (`basis-full`). | Fixed | layout.spec ✓ |
| 13 | All pages | all | Spacing scale | Mixed off-scale steps (`gap-5`, `space-y-5`, `p-5`, `mt-5`, `mb-5`, `px-5`, `py-7`, `mt-7`) next to 4/6 steps. | 2 | Normalized to the 4/8 scale (5 → 6, 7 → 8); `Card` padding `p-4 sm:p-6` with header aligned to the body; `PageHeader` `mb-6`. | Fixed | before/after screenshots |
| 14 | `/patient/labs`, `/patient/labs/trends` | all | Hierarchy / alignment | Numeric results left-aligned; trend chart clips the first/last date label ("N…"). | 2 | Results `text-right tabular-nums`; end labels anchored start/end. | Fixed | after screenshots |
| 15 | Charts (labs, trends, activities, adherence) | all | Accessibility (text alternative) | Charts announced only as "Trend chart"/"Bar chart". | 2 | One-line summary in `aria-label` (count, unit, first → latest value; bar values). | Fixed | code + a11y.spec ✓ |
| 16 | Status/loading/info messages | all | Visibility of system status | Every `Alert` was `role="alert"` (info interrupts screen readers); spinner not announced. | 2 | `role="alert"` only for error/warn, `status` for info/success; `Spinner` is a polite live region. | Fixed | code review |
| 17 | `Modal` (all dialogs) | 390 | Fitts | Close button 24 px. | 2 | 44 px on phones (36 px desktop), `aria-label="Close dialog"`. | Fixed | code review |
| 18 | Overview lists | 390 | Recognition | Long record titles and lab names truncate with no way to read them; status badge wraps to 2 lines ("3 / flagged"). | 2 | `title` tooltip with the full text; badges `shrink-0 whitespace-nowrap`. | Fixed | after screenshot |
| 19 | Doctor views | all | Consistency | Consultation author shows "Imran Siddiqui" (no "Dr.") while prescriptions show "Dr. Imran Siddiqui". | 1 | Comes from stored data (`doctor_name`); changing it would alter API output. | Noticed, not fixed | — |
| 20 | Patient sidebar | all | Hick's law | 22 items in the patient menu. | 1 | Already grouped into 6 labelled sections; no change needed. | No change | — |
| 21 | Full-page screenshots | 1440 | — | The sticky sidebar ends at the viewport height in full-page captures. | — | Capture artefact only (sidebar is `position: fixed`); not a UI issue. | N/A | — |

**Moderate axe findings:** none after the fixes (and none before; all findings were serious).

**Exceptions to the 40 px rule (layout.spec):** native 16 px checkboxes inside a `Checkbox` label that is ≥ 44 px tall on phones (the label is the target), and footer copy.
