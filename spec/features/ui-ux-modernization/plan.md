# Implementation plan — ui-ux-modernization

Base: new worktree/branch `feat/ui-ux-modernization` from `main` at `b68a7fd` (do not use dirty `feat/b15-forecasting` worktree). Keep commits per slice. Run frontend tests after each slice.

## Slice 1 — Design tokens + CSS foundation
- Files: `frontend/src/styles.css`.
- Refresh tokens (keep `--ls-*` names), define modern surfaces/shadows/radii, focus-visible, reduced-motion, responsive shell rules; define currently-undefined classes; style existing page markup consistently without breaking existing tests.
- Verify: build + existing vitest green at this point (or only intended markup test updates).

## Slice 2 — UI primitives
- New `frontend/src/components/ui/`: `Button.tsx`, `Card.tsx` (Card/StatCard), `Badge.tsx`, `PageHeader.tsx`, `EmptyState.tsx`, `Skeleton.tsx`, `Toast.tsx`, `Tabs.tsx`, `Field.tsx`, `Table.tsx`, `Drawer.tsx`; enhance `Modal.tsx` (focus trap/restore, scroll lock) and `Alert.tsx`.
- Add `ui` tests + extend `a11y.test.tsx` for Modal focus trap.
- All strings via `strings.ts` props.

## Slice 3 — AppShell reboot
- `frontend/src/components/AppShell.tsx`: grouped NAV sections (per role), inline SVG icon map, collapsible sidebar (persisted in localStorage safe try/catch), mobile drawer, polished topbar/user menu/notifications button.
- Preserve skip link, `#main-content`, nav link "Users & invitations", accessible button names from strings.
- Verify a11y tests + responsive manually.

## Slice 4 — Page-by-page application
- Auth pages + ErrorPages + ForgotPassword/ChangePassword/AcceptToken; HomePage polish/consistency.
- Admin pages: UsersList/Create/Edit, AdminSignupRequests, Settings, AuditLog, Backups, Imports, SystemStatus, SetupWizard.
- Org pages: Sites, Teams, JobRolesSkills, ShiftBlocks, ShiftTemplates, ShiftPatterns.
- Workforce/planning: Associates/Detail, Holidays, DemandGrid, Forecast, TimeOffReview.
- ESS: MyTimeOff, MySchedule, EssAvailabilityPage/AvailabilityPanel.
- Remove inline styles except dynamic values; use primitives; keep existing labels/testids/classes asserted by tests where possible; add new strings to `strings.ts`.
- Checkpoint: `npm test -- --run`, `npm run lint`, `npx tsc --noEmit`, `npm run build`.

## Slice 5 — Dashboard + ESS placeholder upgrades
- DashboardPage: real API summary cards (`users`, `signup requests`, `time off`, `holidays`/`system status` depending permissions), setup checklist, quick actions; loading/error/empty states.
- MySchedulePage/EssAvailabilityPage: meaningful ESS overview/links, no fake schedule data.
- Update/add page tests.

## Slice 6 — Sample data seeder
- New `backend/libreschedule/sample_data.py` CLI (`python -m libreschedule.sample_data`), idempotent: apply `office-mon-fri` preset via `services.setup` if org unconfigured (or create minimal org config), ensure sample site/team/job roles/skills/shift blocks/templates/patterns, ~12 sample employees with skills/pattern assignments, availability rules, a few time-off requests, demand history rows, optionally trigger forecast creation via service if appropriate. Deterministic names/email pattern; skip existing; `--dry-run`, `--force` maybe; summary output.
- Tests `backend/tests/test_sample_data.py` (unit/integration per existing test DB patterns); ruff.
- CLI runs inside `api` container or `migrate` image with DATABASE_URL.

## Slice 7 — Merge, deploy, seed prod, verify
- Merge branch to main, push.
- On server: `cd /opt/libreschedule/src && git pull --ff-only`, backup DB (`./deploy/backup.sh` if viable / pg_dump), rebuild/recreate `web` and `api` via `docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env -f deploy/docker-compose.yml up -d --build` (check existing images; use build for web).
- Run seeder inside api container; verify summary/idempotency.
- Verify `/healthz`, `/readyz`, login 200 via https://app.openschedule.in, sample pages render; optionally Playwright smoke.
- Write `spec/features/ui-ux-modernization/plan.md` deployment notes; report.

## Test commands
- `cd frontend && npm test -- --run`
- `cd frontend && npm run lint && npx tsc --noEmit && npm run build`
- `cd backend && python -m pytest tests/test_sample_data.py -q && python -m ruff check`
- `make api-check && make web-gen-check`
- prod checks via `sh .opencode/ssh-prod.sh '<cmd>'` (SSH helper exists; never print secrets)
