# Feature: End-to-end UI/UX modernization + full sample deployment

## Problem / vision
The current web UI is functional but visually bare: flat ungrouped white sidebar, plain topbar, unstyled/placeholder pages, undefined CSS utility classes, inline styles, and no responsive shell (screenshots show an unstyled admin "Pending signups" page). The user wants a modern, complete, polished workforce-scheduling experience inspired by modern dashboards: grouped/collapsible navigation with icons, refined top bar, stat cards, rise-and-fall hierarchy, pill badges, soft surfaces, clear spacing/typography, and consistent primitives across every page. They also want the app deployed end-to-end with realistic sample data.

## Scope

### In scope
1. **Design foundation** (`frontend/src/styles.css`): refresh `--ls-*` tokens (color, surface/border, status, spacing, type scale, radius, elevation, motion), light theme polished (dark optional non-goal), add missing classes used today (`card`, `filters`, `row-gap`, `card-grid`, `btn`, `ls-toolbar`, `ls-card__title`, `ls-badge`), add responsive rules for the app shell and pages, visible `:focus-visible` styles, `prefers-reduced-motion` handling. Keep existing `--ls-*` variable names and existing class names that tests reference; extend rather than rename.
2. **Reusable UI primitives** (`frontend/src/components/ui/*`): Button, Card/StatCard, Badge/Pill, PageHeader/Breadcrumbs, EmptyState, Skeleton/Loader, Toast/LiveRegion, Tabs, Field/Form controls helper, Table wrapper, Pagination, Drawer, and improved Modal (focus trap + focus restore + Escape + scroll lock). All primitives accessible (roles, labels, keyboard), no hardcoded visible strings (labels/titles come from `strings.ts` or props).
3. **Modern responsive AppShell** (`frontend/src/components/AppShell.tsx`): grouped navigation sections per role, inline SVG icons, collapsible sidebar on desktop, mobile drawer with backdrop/ESC/focus management, polished topbar (contextual title, notifications button with unread indicator placeholder, user menu with role). Keep nav labels and accessible names required by existing tests (`Users & invitations`, `strings.topbar.openMenu`, `strings.topbar.notifications`, skip link, `#main-content`).
4. **Apply the design system across all existing pages**: auth pages (SignIn, Signup, SignupReceived, ForgotPassword, AcceptToken, ChangePassword, ErrorPages), public HomePage, admin pages (Users list/new/edit, AdminSignupRequests, Settings, AuditLog, Backups, Imports, SystemStatus, SetupWizard), org pages (Sites, Teams, JobRolesSkills, ShiftBlocks, ShiftTemplates, ShiftPatterns), Workforce (Associates/Detail), planning (Holidays, DemandGrid, Forecast, TimeOff review), ESS (MyTimeOff, MySchedule, Availability). Replace inline styles and undefined classes with primitives/classes; unify page headers, loading/empty/error states, tables, filters, forms, alerts, modals, and responsivness (usable at 375px, 768px, 1280px+). Do not break existing routes/behaviour or API calls.
5. **Upgrade placeholder pages using existing APIs only**:
   - DashboardPage: welcome header, stat cards (e.g. active users/signup requests/upcoming time off/holidays or system status as APIs allow), setup checklist when incomplete, quick links. No fabricated backend endpoints.
   - MySchedulePage: honest empty/overview state with links to availability and time off (no schedules API exists); EssAvailabilityPage polished.
   - All calls use existing generated API client/helpers; handle loading/error/empty states.
6. **i18n discipline**: every new/changed visible string goes into `frontend/src/i18n/strings.ts`; existing catalog values and test-asserted labels retained; no JSX literal text/aria-label/placeholder/title/alt.
7. **Accessibility**: WCAG 2.1 AA basics — skip link, landmarks, focus-visible, keyboard operable menus/drawer/modal (focus trap + restore), live-region toasts, 44px touch targets on mobile/ESS, color contrast, reduced motion.
8. **Full sample data seeder**: new CLI/module (e.g. `backend/libreschedule/sample_data.py`, runnable as `python -m libreschedule.sample_data`) that idempotently seeds a complete demo org using existing models/services: preset org config (site/team/job roles/skills/shift blocks/templates/patterns), sample employees, skills/pattern assignments, availability, time-off requests, demand history, and optionally forecast run input. Safe reruns (no duplicates; skip existing or `--force`), no secrets printed/hardcoded, clear summary output; plus tests.
9. **Deploy + verify production**: build/deploy via existing compose flow on the production host (sync main, rebuild `web` and `api` if needed, run migrations if required), run the sample seeder against prod DB, verify health endpoints and login, and verify the UI renders the modern design (curl/Playwright/manual confirmation). Record credentials/output only in git-excluded files if needed.

### Out of scope / non-goals
- No new backend feature endpoints (no schedules/solver/reports/notifications/swaps APIs), no OpenAPI/schema changes unless strictly unavoidable (if touched: regenerate `schema.d.ts` and pass `make web-gen-check` / `make api-check`).
- No new UI framework/component library dependency unless approved; prefer CSS + existing React stack (inline SVG icons).
- No dark theme in this feature (tokens structured to allow later).
- No changes to auth/session/SMTP/backup functionality; do not modify `prod.env` SMTP keys, SSH helper files, or secrets.
- No changes to unrelated dirty branch `feat/b15-forecasting` worktree or `.wt-smtp-ui`.

## Constraints
- Base work: create a clean feature branch/worktree off `main` at `b68a7fd` (current main worktree is checked out on unrelated dirty `feat/b15-forecasting`; do not disturb it). Existing main = origin/main = `b68a7fd`.
- Tests that constrain text/markup: `frontend/src/i18n/strings.test.ts`, `frontend/src/a11y.test.tsx`, page tests, `frontend/e2e/auth.spec.ts`. Keep user-facing flows/labels/accessible names stable unless a test is legitimately updated with justification.
- Secrets: never read/print/copy `ssh-password.txt`, `admin-password.txt`, `deploy-review.txt`, or SMTP credentials; these are git-excluded.
- Use existing API client (`src/api`) and query patterns; no raw fetch bypassing CSRF/auth.

## Files
**Touch**
- `frontend/src/styles.css`
- `frontend/src/components/AppShell.tsx`
- new `frontend/src/components/ui/*` (primitives)
- `frontend/src/components/Modal.tsx`, `Alert.tsx`, `ErrorSummary.tsx`, `LinkPanel.tsx` (enhance)
- `frontend/src/pages/**/*.tsx` (styling/layout/markup, Dashboard/ESS upgrades)
- `frontend/src/i18n/strings.ts`
- frontend tests only where markup assertions legitimately change (minimize)
- new `frontend/src/components/ui/*.test.tsx` / updated `a11y.test.tsx`
- new `backend/libreschedule/sample_data.py`, `backend/tests/test_sample_data.py` (or equivalent), any tiny CLI registration
- `deploy/` docs/scripts only if needed for seeding runbook (optional `docs/` update)
- `spec/features/ui-ux-modernization/plan.md` (implementation plan/checklist)

**Do not touch**
- `backend/libreschedule/api/**`, `api-spec/openapi.yaml`, `frontend/src/api/generated/schema.d.ts` (unless truly unavoidable)
- `deploy/docker-compose.yml` SMTP entries (keep current), `prod.env`, `.opencode/*`, `ssh-password.txt`, `admin-password.txt`, `deploy-review.txt`
- unrelated branches/worktrees.

## Acceptance criteria
- **AC-1 Design tokens/styles:** `styles.css` defines refreshed tokens and all previously undefined classes used by pages (`card`, `filters`, `row-gap`, `card-grid`, `btn`, `ls-toolbar`, `ls-card__title`, `ls-badge`); no raw `#hex` colors introduced in page components (use tokens/classes); `npm run build` and lint pass.
- **AC-2 Primitives:** new primitives exist with TypeScript props and render accessible markup; Modal traps focus, restores focus on close, closes on Escape, and has `role="dialog"`/`aria-modal`; unit tests cover Modal focus behaviour and at least key primitives render without hardcoded strings.
- **AC-3 Responsive modern shell:** AppShell uses grouped navigation with icons, collapsible desktop sidebar and mobile drawer (opens/closes, Escape/backdrop, focus returns), polished topbar; at ≤768px sidebar becomes drawer and content is usable; skip link/#main-content and tested accessible names preserved; no horizontal overflow at 375px on primary pages.
- **AC-4 Consistent page application:** auth, landing, admin, org, workforce, planning, ESS pages use the shared primitives/page header/consistent spacing; all inline `style={{...}}` removed from pages except truly dynamic values (grid widths/positions) and undefined classes eliminated (grep check: no `className="card"`, `"btn"`, `"filters"`, `"row-gap"`, `"card-grid"` remaining unless defined in styles).
- **AC-5 Dashboard/ESS upgrade:** DashboardPage renders real summary cards/checklist from existing APIs with loading/error/empty states; MySchedulePage/EssAvailabilityPage polished and use real data/links; no placeholder strings/"First-run setup" hardcoded JSX; no new backend endpoints.
- **AC-6 i18n/a11y/tests green:** all new strings added to `strings.ts`; `strings.test.ts`, `a11y.test.tsx`, and all vitest tests pass; `npm run lint`, `npx tsc --noEmit`, `npm run build` pass; existing Playwright auth flow still passes (or documented env limitation).
- **AC-7 Sample seeder:** `python -m libreschedule.sample_data` (or documented CLI) seeds a complete sample org idempotently against configured DB; second run does not duplicate entities; summary printed without secrets; automated tests cover core seeding/idempotency; safe no-op/clear error if DB/migrations missing; does not modify existing admin credentials or prod.env.
- **AC-8 Deploy & verify:** branch merged to main and pushed; prod host repo at new main commit, `web` (and `api` if needed) rebuilt/recreated via documented compose flow; `/healthz` and `/readyz` return 200; admin login succeeds via `https://app.openschedule.in`; sample data visible in app (dashboard counts/lists/org pages); seeder run output summarized; rollback steps documented.
- **AC-9 No secrets/contract drift:** no secrets in repo/changes; OpenAPI/generated client unchanged (or check passes if legitimately updated); unrelated files/branches untouched.
- **AC-10 Documentation:** `spec/features/ui-ux-modernization/plan.md` and deploy/seed runbook updated; final report lists changed files, tests run, deploy verification, and remaining follow-ups.

## Test plan
- `cd frontend && npm test -- --run`
- `cd frontend && npm run lint && npx tsc --noEmit && npm run build`
- focused visual/a11y checks via Playwright or screenshots on local/prod (if available)
- `cd backend && python -m pytest tests/test_sample_data.py -q` + relevant existing tests; `python -m ruff check`
- `make api-check`, `make web-gen-check`
- prod: compose config/ps/logs/health endpoints, login HTTP 200, seeder run, UI smoke.

## Risk / rollback
- Risk: **high UI churn** (Tier 1). Mitigate via slices with green tests at each checkpoint.
- Rollback: revert UI commits on main and redeploy previous image; sample data seeding uses deterministic names and can be removed via documented cleanup/non-production DB backup; take DB backup before running seed in prod.

## Open decisions (defaults chosen)
- No new npm dependencies (icons via inline SVG). If coder finds a strong reason, stop and ask.
- Dashboard cards use whichever existing endpoints currently return data for admin; graceful empty states otherwise.
- Sample seed runs against prod only after backup; admin account untouched.
