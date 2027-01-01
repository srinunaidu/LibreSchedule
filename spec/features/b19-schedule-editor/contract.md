# Feature: B19 — Schedule editor UI

**Status:** APPROVED FOR BUILD — Product Owner sign-off 2026-12-30 (Tier 2, sequenced)  
**Plan ref:** `docs/plan/03-build-plan.md` B19 (F#13 UI part) · Depends: B16 (store/lifecycle APIs, settings). Parallel with B17–B18; solver-generate/explain data is consumed when available.  
**Foundation refs:** `spec/features/foundation/contract.md` F#13/F#14/F#15, AC-15/AC-16/AC-17 (UI surface), §5 RBAC (schedules, schedule_assignments, solver_runs).  
**UX refs:** `docs/plan/04-ux-ui.md` AN-04/AN-05/AN-06, §3 (a11y/keyboard), §5 flows 3/6/9, §7 (optimistic+rollback, infeasibility card).  
**Existing UI:** `frontend/src/pages/SchedulesPage.tsx` (basic list/create), `frontend/src/pages/ScheduleDetailPage.tsx` (basic table edit/publish/new-version).

## Behavior
Analyst/Admin can open a site-week schedule and edit a **draft** on an associate × day grid (Mon–Sun, ISO week). Cells represent a shift assignment, an open shift (`employee_id=null`), or off; edits use a keyboard-accessible side-panel picker (no drag-and-drop). The editor shows per-day/per-shift-block coverage (required vs assigned), a warnings panel, a constraint/fairness summary, and a shortfall/infeasibility explanation card. Draft edits support lock/pin, undo/redo, and autosave with conflict rollback. Publishing is a separate explicit action via a dialog with pre-publish checklist and version compare against the prior published version. Published/archived schedules are read-only with "Edit as new version".

## Acceptance criteria
1. **AC-B19-1 (grid editor, draft-only):** `ScheduleDetailPage` renders an associate × day grid for the schedule week (7 day columns, Mon start) with rows per associate (filterable by team/role/shift block) and cells showing assigned shift template, open-shift, or off. Draft status allows edit; published/archived render read-only with visible "Edit as new version" CTA (published only) and no mutating controls. Open-shift cells are visually distinct and labelled.
2. **AC-B19-2 (keyboard cell edit):** In draft, focusing a cell and activating it opens a side-panel picker to assign/change/clear a shift template or mark open shift; all actions reachable by keyboard (arrow nav, Enter/Space activate, Escape closes panel, focus returns to cell). No drag-and-drop. Mutations call B16 assignment APIs; invalid/forbidden responses surface inline/toast with problem `code` message.
3. **AC-B19-3 (lock/pin):** Draft cells support lock/pin toggle (persists `locked` via B16 assignment update). Locked cells show a lock indicator and are excluded from bulk clear/regenerate actions exposed by UI; lock state survives reload.
4. **AC-B19-4 (coverage bars):** Editor displays coverage bars per day and per shift block showing required vs assigned counts. Required counts come from demand/forecast target for the site/team/role/block/date when available; otherwise UI shows assigned count with "no demand target" state (no fabricated requirement). Shortfall is amber + text (never a blocking error by itself).
5. **AC-B19-5 (warnings panel):** A warnings panel lists structural/hard-constraint issues for the draft: duplicate employee-day, invalid/out-of-week ref, availability conflict, approved time-off conflict, max-hours/week exceedance, max-consecutive-days exceedance. Each warning names employee/date/constraint in plain language and links/focuses the affected cell. Panel updates after edits and reload.
6. **AC-B19-6 (constraint/fairness summary):** Editor shows a summary of active policy/constraint values (`schedule.constraints` / `solver.defaults` read via settings API) and draft stats: total assigned, open shifts, shortfall count, hours min/max/spread, and weekend/evening distribution when computable from shift templates. Values are labelled; missing inputs render "not available" (no guessing).
7. **AC-B19-7 (undo/redo + autosave/conflict rollback):** Cell edits push to a local undo/redo stack (Ctrl/Cmd+Z undo, Ctrl/Cmd+Shift+Z or Ctrl/Cmd+Y redo, buttons). Edits autosave optimistically (saving indicator); on save failure the affected cell reverts to last confirmed server state and a toast states "Could not save — change reverted." On 409/version conflict (`invalid_transition`/`schedule_version_conflict`/stale state) UI rolls back optimistic change and prompts reload; unsaved local stack is cleared only after explicit reload/confirm.
8. **AC-B19-8 (shortfall/infeasibility explanation card):** An "Explain shortages" card lists under-staffed day/shift-block cells with cause and concrete action (assign open shift, adjust cell, request coverage, publish with open shifts). When solver run/result data exists for the schedule (B17/B18 `solver_runs`/stats), card shows infeasibility/shortfall reason per team-week and offers "use pattern fallback" only when fallback is flagged by solver metadata; before solver data exists card renders demand/assignment shortfall only (no solver error).
9. **AC-B19-9 (publish dialog + version compare):** "Publish" opens a dialog with pre-publish checklist: hard violations (blocking), uncovered shifts/open shifts (warning), hours over max (blocking), unapproved conflicts (blocking). Hard violations block confirm. Dialog shows version compare vs prior published version for same site/week (added/removed/changed assignments per associate; "no previous published version" state). Confirm calls B16 publish with Idempotency-Key; success refreshes to published read-only state and shows "publishing notifies affected associates" note. Compare view is keyboard reachable and side-by-side/tabular.
10. **AC-B19-10 (schedules list + a11y):** `SchedulesPage` lists site × ISO week schedules with status, version, team coverage summary (assigned/open/shortfall when available), version history access; filters by site/week/status. Grid/editor passes axe/keyboard checks: semantic table/grid roles or equivalent ARIA, visible focus, labelled controls, live-region for toasts/save status, no pointer-only actions; large team lists virtualized (row windowing) to keep interaction responsive.

## Non-goals
- No CP-SAT solver implementation (B17) or orchestration/generate execution (B18); UI only invokes/displays when those endpoints/data exist.
- No swap/giveaway/open-pool decision workflow (B22/B23).
- No attendance, payroll, or cost display.
- No drag-and-drop scheduling.
- No offline/conflict-free replicated editing; single-user optimistic autosave only.
- No new backend data model beyond B16/B17/B18 contracts (UI consumes existing APIs).

## Interfaces / data
- **Frontend routes:** `/schedules` (list, existing) and `/schedules/:scheduleId` (editor/detail, existing) enhanced; optional query `?week=&site_id=&team_id=`.
- **Consumed APIs (existing/planned):** B16 `GET/POST /schedules`, `GET /schedules/{id}`, `POST /schedules/{id}/publish|new-version|archive`, `GET/POST/PATCH/DELETE /schedules/{id}/assignments` (incl. `locked`), `GET/PUT /settings/schedule.constraints|solver.defaults`; demand targets from B14 demand grid APIs; solver run/status/stats from B18 when present (`GET /solver-runs?schedule_id=...`); employee/team/shift-template reference data from B05/B06.
- **UI state:** local undo/redo stack (client-only), autosave queue per cell mutation, last-confirmed assignment snapshot for rollback; no PII beyond existing authorised schedule data.
- **Accessibility:** WCAG 2.1 AA per `04-ux-ui.md` §3; status uses icon+text+colour; `prefers-reduced-motion` respected.

## Test plan
Commands (validator runs from repo root unless noted):
- `cd frontend && npm run test -- --run ScheduleEditor` — component/unit tests for grid render, keyboard picker, lock toggle, undo/redo, autosave rollback on mocked 409/500 (AC-B19-1/2/3/7).
- `cd frontend && npm run test -- --run ScheduleCoverage` — coverage bar/shortfall/warnings/summary rendering with fixture data (AC-B19-4/5/6/8).
- `cd frontend && npm run test -- --run PublishDialog` — checklist blocking, version-compare rendering, idempotent publish call, success/blocked states (AC-B19-9).
- `cd frontend && npm run test -- --run SchedulesPage` — list filters/status/version history/coverage summary (AC-B19-10).
- `cd frontend && npm run test` — full vitest suite green (no regressions).
- `cd frontend && npm run build` — type-check/build passes.
- `cd frontend && npx playwright test e2e/schedules.spec.ts` (or project e2e path) — E2E: create draft → edit cell → lock → undo → autosave conflict rollback → publish blocked on violation → fix → publish → version compare visible; published read-only/new-version CTA (AC-B19-1..9).
- `cd frontend && npx playwright test e2e/schedules.a11y.spec.ts` — keyboard-only edit path and axe scan on list/editor/publish dialog (AC-B19-10).
- Manual UAT (Analyst, QA): desktop 1280px + mobile-width browser sanity for read-only views; confirm no draft data visible to ESS role.

## Risk tier
**Tier 2 (normal).** Frontend-only slice over existing B16 APIs; no migration/auth/crypto/deployment change. Main risks: autosave/conflict races causing lost edits (mitigated by optimistic rollback + explicit reload) and large-grid performance (mitigated by row virtualization).

## Rollback
Revert the frontend PR and redeploy prior web image; no data migration. B16 APIs remain compatible. Any drafts edited before rollback remain valid server-side.

## Decisions (owner, 2026-12-30)
1. **Demand/coverage source of truth (AC-B19-4/6/8):** "Required" = solver run demand snapshot/stats for this schedule when present (from B18 `solver_runs`/stats for the schedule). If no solver snapshot exists, fall back to B14 demand grid target for the same site/team/role/block/date. If neither exists, render assigned count with "no demand target" (no fabricated requirement). UI labels which source is used.
2. **Publish/autosave conflict model (AC-B19-7):** v1 uses 409 + reload/refetch (no new ETag mechanism). Optimistic UI with rollback on save error; on 409/version conflict (`invalid_transition`/`schedule_version_conflict`/stale state) roll back optimistic change and prompt reload. Unsaved local undo stack is cleared only after explicit reload/confirm. No B16 concurrency token change required for B19.

## Open decisions
None (owner decisions recorded above).