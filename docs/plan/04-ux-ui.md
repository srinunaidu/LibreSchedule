# 04 — UX / UI feature inventory

**Status: APPROVED by the Product Owner on 2026-12-30.** Pairs with `03-build-plan.md`. Product-facing choices confirmed by the owner are in section 8. Items marked PROPOSED are defaults, not decisions. No screen here adds an architecture decision beyond the foundation contract and plan docs; gaps are listed in section 10.

## 1. Design goals

- **Simple and fast to learn:** three roles, one obvious next action per screen; an organisation is usable in under 15 minutes (A30).
- **Schedule-first:** the weekly schedule and its coverage are the centre of the Analyst experience; every other screen supports it.
- **Role-appropriate:** each role sees only its sections; ESS never sees drafts or colleague data beyond swap-target minimum.
- **Keyboard-friendly and accessible:** every action reachable without a mouse; WCAG 2.1 AA target (section 3).
- **English v1, i18n-ready strings:** one string catalog, no hard-coded concatenation.
- **Locale defaults:** 24-hour clock, Monday week start, ISO dates `YYYY-MM-DD` displayed as `Mon 05 Jan` style where space allows (A7, A8).
- **Desktop-first; ESS responsive on a mobile browser:** Admin and Analyst assume a desktop screen (≥ 1280 px); ESS works on a phone browser. No native mobile app in MVP.
- **No surprises:** destructive actions confirm; long jobs show progress and can be cancelled; every list has loading, empty, error, and forbidden states.

---

## 2. Information architecture and navigation

**Signed out**

```
Sign in  ──►  Set / change password (invite or reset link)  ──►  Role home
    │
    ├──►  Forgot password  (v1: no self-service email; the page tells the user to contact their Admin)
    └──►  First-run setup wizard  (only when the install has no organisation yet; Admin only)
```

**Shell:** left sidebar (role nav, collapsible) and top bar. Top bar holds: page title / breadcrumb, **site selector**, **team selector** (where relevant), **ISO week picker** (demand, forecast, schedules), notifications bell with unread count, user menu (Profile, Change password, Sign out). ESS hides site/team selectors (its context is fixed) and uses a compact bottom tab bar on small screens.

### Admin navigation

| Section | Pages |
|---|---|
| Dashboard | ADM-01 Dashboard (onboarding checklist, summary, update banner) |
| Organisation | ADM-02 Sites · ADM-03 Teams · ADM-04 Job roles & skills · ADM-08 Shift blocks · ADM-09 Shift templates · ADM-10 Fixed shift patterns · ADM-11 Pattern assignments · ADM-12 Holidays |
| People | ADM-05 Associates · ADM-06 Associate detail · ADM-07 Users & invitations |
| Planning | AN-02 Demand grid · AN-03 Forecast · AN-04 Schedules · AN-05 Schedule editor · AN-07 Approvals inbox · AN-08 Open shifts · AN-09 Reports · AN-10 Insights |
| Data | ADM-14 Import center · ADM-15 Import wizard |
| Administration | ADM-13 Settings · ADM-16 Backups · ADM-17 Audit log · ADM-18 Update check · ADM-19 System status |

Admin sees the Planning section because the permission matrix gives Admin Full on operational resources (PROPOSED, item 9 in section 8).

### Analyst navigation

| Section | Pages |
|---|---|
| Dashboard | AN-01 Dashboard |
| Planning | AN-02 Demand grid · AN-03 Forecast · AN-04 Schedules · AN-05 Schedule editor · AN-07 Approvals inbox · AN-08 Open shifts · AN-09 Reports · AN-10 Insights |
| Organisation | Sites, Teams, Job roles & skills, Shift blocks, Shift templates, Fixed shift patterns, Pattern assignments, Holidays (create/update/archive; no delete) |
| People | ADM-05 Associates · ADM-06 Associate detail (no user management, no role changes) |
| Data | ADM-14 Import center · ADM-15 Import wizard (workforce types only; `users` denied) |
| Read-only | ADM-13 Settings · ADM-17 Audit log (workforce, schedule, import, forecast actions) · ADM-19 System status |

### ESS navigation

| Section | Pages |
|---|---|
| My schedule | ESS-01 My schedule |
| Time-off | ESS-02 Time-off |
| Availability | ESS-03 Availability |
| Swaps & open shifts | ESS-04 Swaps & giveaways / Open shifts |
| Notifications | ESS-05 Notifications inbox |
| Profile | ESS-06 Profile + change password |

---

## 3. Design system (PROPOSED)

### Layout shell

- **Sidebar:** 240 px expanded / 56 px icon-only; current page highlighted; section headers; role-filtered.
- **Top bar:** 56 px; selectors persist per user across pages; bell opens a dropdown of the latest 5 unread with "View all"; user menu is a dropdown.
- **Content area:** page header (title, description, primary action right-aligned), filter bar, then table or grid. Max content width unconstrained for schedule grids; 1200 px for forms.
- **Density:** comfortable on forms and dashboards, compact on data grids and tables.

### Tokens

| Category | Tokens |
|---|---|
| Colour roles | `bg`, `surface`, `surface-raised`, `border`, `text`, `text-muted`, `primary`, `primary-hover`, `focus-ring`, `danger`, `success`, `warning`, `info` |
| Status colours | Draft = neutral slate · Published = green · Archived = muted grey · Warning = amber · Error = red · Info/override = blue. Always paired with a text label and icon, never colour alone |
| Spacing | 4, 8, 12, 16, 24, 32, 48 px |
| Typography | One system sans-serif stack; 5 sizes (xs, sm, base, lg, xl) + page title; tabular numerals for tables, hours, dates, and times |
| Radius / elevation | 4 px controls, 8 px cards; two elevation levels (card, modal/drawer) |
| Motion | 120–200 ms transitions; respects `prefers-reduced-motion` |
| Theme | Light only in v1 (PROPOSED, section 8 item 1) |

### Component inventory

Buttons (primary, secondary, ghost, danger; sizes; loading state) · inputs (text, number, time, date, textarea, password with reveal, checkbox, radio, toggle) · selects (single, multi, searchable, async) · date picker and ISO week picker · tabs · tables (sort, filter, paginate, column select, row selection, sticky header, inline edit) · badges and status pills · cards and stat tiles · key-value lists · modals and side drawers · toasts · confirm dialogs (typed confirmation for destructive bulk actions) · empty states (icon, one-line reason, primary action) · skeleton loaders · inline validation messages · error banner (page-level) · pagination (page + page size ≤ 100; cursor "Load more" for ESS) · bulk-action bar (appears on selection) · timeline / version list · job progress bar (percent, message, cancel) · charts: line (forecast vs demand with p10–p90 band), bar (coverage, hours), heatmap (demand grid / coverage), sparkline (trends).

### Page and list states

Every list and page defines all of: **loading** (skeleton), **empty** (first-use vs filtered — different copy and action), **error** (banner with retry and problem `code`), **403 forbidden** (role-appropriate message, no raw URL leak), **404 not found**, **500 server error**, **session expired** (redirect to sign-in with return path), and **no-permission-to-act** (button hidden or disabled with reason).

### Accessibility rules

- WCAG 2.1 AA; full keyboard operation with visible focus ring; logical tab order; skip-to-content link.
- Semantic landmarks and headings; every control has a label; errors linked with `aria-describedby`; error summary receives focus on submit.
- Status is icon + text + colour; contrast ≥ 4.5:1 for text.
- Modals and drawers trap focus and return it on close; Escape closes.
- Toasts announced via a live region; ESS touch targets ≥ 44 px.
- Schedule and demand grids expose a keyboard alternative to every pointer action.

---

## 4. Screen inventory

### Global

| ID | Screen | Role | Purpose | Key elements | Primary actions | States / edge cases |
|---|---|---|---|---|---|---|
| GEN-01 | Sign in | All | Enter the app | Email, password, show password, submit, "Forgot password?" link | Sign in | Invalid credentials; locked out after repeated failures (429 + `Retry-After`); session expired message; forced password change after first sign-in; must-change-password banner |
| GEN-02 | First-run setup wizard | Admin | Take an empty install to a working org | Stepper: org info → site → teams & job roles → shift blocks & templates → preset (Office Mon–Fri / 24/7 shift ops / Retail 7-day) → admin account → review & finish; progress indicator; "Skip and configure later" | Next / Back, Apply preset, Finish, Download config file | Resumable; validation per step; org already configured → not reachable; bootstrap admin arrives via `init-admin.sh` with a one-time password and forced change; finish offers config export |
| GEN-03 | Forgot password | All | Explain how to regain access | Short message: "Ask your Admin to send a reset link"; note that no email is sent in v1 | Back to sign in | No account enumeration: same message for known and unknown emails |
| GEN-04 | Error pages | All | 403 / 404 / 500 | Code, plain-language message, "Go to your home" button; 500 shows a reference id only, never a stack trace | Go home, Retry (500) | 403 names the missing permission in plain words |
| GEN-05 | Onboarding checklist widget | Admin | Guide the first session | Checklist card: finish setup, add sites/teams, add or import associates, review settings, run first import, back up | Open each step; dismiss | Hidden once complete; re-openable from Dashboard |

### Admin

| ID | Screen | Purpose | Key elements | Primary actions | States / edge cases |
|---|---|---|---|---|---|
| ADM-01 | Dashboard | Landing page | Checklist widget, counts (associates, teams, sites), quick links, update-available banner | Open checklist item, quick links | First-run (checklist) vs steady state (summary cards) |
| ADM-02 | Sites | Manage sites | Table: code, name, timezone, address, active/archived; site selector sync | New site, edit, archive, restore | Archive blocked while teams/associates are active unless confirmed; timezone picker validates IANA names |
| ADM-03 | Teams | Manage teams per site | Table filtered by site: code, name, associate count | New team, edit, archive | Site filter required; unique code per site |
| ADM-04 | Job roles & skills | Two tabs, same pattern | Tables: code, name, usage count | New, edit, archive | Archive blocked while referenced by active associates or templates |
| ADM-05 | Associates list | Find and manage associates | Search (name, number, email), filters (site, team, role, status), paginated table, column select | New associate, Import, Open detail, Bulk archive | 10k rows: server-side pagination; empty vs no-match; archived shown only when filter set |
| ADM-06 | Associate detail | One associate's record | Header (name, number, team, role, status); tabs: Overview, Skills, Pattern assignment, Availability, Time-off | Edit, add/remove skill, assign pattern (effective dates), edit availability on behalf (audited) | Archived associate is read-only; overlapping pattern assignment rejected with the conflicting dates shown; on-behalf edit shows an "edited by Admin" audit note |
| ADM-07 | Users & invitations | Accounts and access | Table: email, name, role, linked associate, status, last login; invite link panel with copy button | Invite user, copy invite link, change role, deactivate, reset password (copy link), download invite-link CSV | One-time link displayed once with expiry and Copy; no email is sent; deactivating self or last Admin blocked; reset revokes sessions |
| ADM-08 | Shift blocks | Per-site named windows | Table filtered by site: code, name, window start–end, order | New, edit, reorder, archive | Window may cross midnight and is labelled so |
| ADM-09 | Shift templates | Concrete shifts | Table: code, name, block, start, end, duration, break, required skill, crosses-midnight tag | New, edit, archive | Duration > 0 and ≤ 24 h; break < duration; required skill optional |
| ADM-10 | Fixed shift patterns | Cycle builder | Grid: weeks (1–8) × weekdays (Mon–Sun); cell = shift template or Off; anchor date; team scope | New pattern, set cell (keyboard-navigable picker), clear, save, archive | Site mismatch rejected; cycle weeks 1–8; empty cycle warned; preview "this week / next week" |
| ADM-11 | Pattern assignments | Who follows which pattern | Table by pattern or team: associate, pattern, effective from/to; bulk select | Assign selected associates, set effective dates, end assignment | Overlap with an existing range rejected per associate; bulk result lists successes and conflicts |
| ADM-12 | Holidays | Per-site holiday calendar | Year view + list: date, name | Add holiday, bulk add, delete | Duplicate date rejected; shown as overlay in demand grid and schedule editor |
| ADM-13 | Settings | Configure the install | Tabs: Company (name, branding setting), Workweek, Policies & constraints (fairness weights, max consecutive days, solver time cap, overtime rule), Notifications, Update check toggle, Backup path, Config export | Save (audited), Export config, Import config | Analyst read-only; each save records an audit entry; changing policy shows "affects future solves" hint; import config shows a dry-run diff before apply |
| ADM-14 | Import center | Import history and entry | Table: date, type, filename, status, rows (valid/error/warning), committed by; filter by type/status | New import, resume batch, download error CSV, download original file | Uploaded, failed, cancelled, committed states; identical file previously committed → warning + explicit checkbox |
| ADM-15 | Import wizard | Move a file to committed data | Stepper: Upload → Type → Column map → Validate → Dry-run → Commit → Summary; template download; row error table; progress | Upload, auto-map, adjust mapping, Validate, Run dry-run, Commit, Download error CSV | 413 above 50 MB; unsupported format; payroll column header → `payroll_columns_not_supported`; errors block commit unless "Commit valid rows only" is ticked; commit re-verifies the file; resume after leaving; `users` type hidden for Analyst |
| ADM-16 | Backups | Protect the data | Table: timestamp, size, contents, checksum status; backup settings summary | Back up now, download, view restore instructions | Running state with progress; failure banner with reason; download streams once; restore is CLI and documented, not a button |
| ADM-17 | Audit log | Read the change history | Table: time, actor, role, action, resource, request id; expandable before/after diff; filters (actor, action, resource, date) | Filter, export CSV | Append-only note; secrets redacted; large ranges paginated |
| ADM-18 | Update check | Version status | Current version, latest version, checked at, compare link | Check now, opt out / opt in | Offline or timeout → "could not check", no error noise; nothing is downloaded or executed |
| ADM-19 | System status | Health at a glance | Service cards (api, worker, web, postgres), migration revision, worker heartbeat age, queue counts (queued/running/failed), version | Refresh, view failed jobs | Never shows secrets or connection strings; failed jobs list links to error text; auto-refresh |

### Analyst

| ID | Screen | Purpose | Key elements | Primary actions | States / edge cases |
|---|---|---|---|---|---|
| AN-01 | Dashboard | Landing page | Week-at-a-glance: drafts to publish, pending approvals count, open shifts, shortfall this week, forecast accuracy headline, active alerts | Jump to each item | No schedule yet → empty state pointing to demand/forecast |
| AN-02 | Demand grid | Enter and review daily demand | Grid team × job role × shift block × date (ISO week, arrows); inline numeric edit; holiday column overlay; override markers; bulk select | Edit cell, bulk fill, copy week, paste, clear, import CSV | Bounds 0–1000; holiday column tinted and labelled; unsaved-change indicator; copy target week confirmation; 10k-safe virtualised rows with team filter |
| AN-03 | Forecast | Run and inspect forecasts | Run dialog (site or all, horizon weeks, method note); forecast-vs-demand line chart with p10–p90 band; accuracy panel (MAE, WMAPE, bias); override editor; run history | Run forecast, cancel run, override cell (with reason), remove override, compare runs | No history → empty state; sparse series flagged "moving-average fallback"; overrides survive recompute and are badged; long run shows progress and cancel |
| AN-04 | Schedules list | Find a site-week schedule | Filters site + ISO week; cards/table: status (draft / published / archived), version, created/published by, team coverage summary; version history | Open draft, New draft, Generate (opens solve dialog), View published, Duplicate from previous week | One draft or published per site-week enforced in UI; archived versions listed separately; generating shows job progress |
| AN-05 | Schedule editor | Review and adjust a draft | Associate × day grid; coverage bar per day and per shift block (required vs assigned); cell = shift template, open shift, or off; lock/pin icon; warnings panel (hard-constraint violations, max hours, consecutive days, availability, time-off conflicts); constraint/fairness summary; undo/redo; autosave indicator; filter by team/role/block | Assign / change / clear cell, assign open shift to an associate, lock cell, undo, redo, "Generate this team-week", "Explain shortages", Open publish dialog | Draft only — published is read-only with "Edit as new version"; autosave reverts the cell and toasts on failure; grid virtualised for large teams; full keyboard alternative (arrow keys + side panel picker); change requests from ESS appear as flagged items |
| AN-06 | Publish dialog + version compare | Publish safely, compare versions | Pre-publish checklist (hard violations, uncovered shifts, hours over max, unapproved conflicts); change summary vs previous version (added/removed/changed per associate); confirm button | Publish, Cancel, Download diff | Hard violations block publish with reasons; includes a note that publishing notifies affected associates; version compare is side-by-side columns; "new version" supersedes flow opens the same dialog |
| AN-07 | Approvals inbox | Decide requests in one place | Tabs: Time-off, Swaps & giveaways, Availability changes, Open-shift claims; each row: requester, dates, details, constraint-check result, age; bulk selection; reason field on deny | Approve, Deny (with reason), Bulk approve/deny, Withdraw own queue | Swap that would change a published week shows "creates a new draft version"; deciding is idempotent; optimistic update with rollback on error; empty state per tab |
| AN-08 | Open shifts | Fill or discard unfilled slots | Table: date, team, role, shift block, required vs assigned, source (shortfall / giveaway); assign drawer; discard | Assign to associate (shows eligible list), make open pool, discard | "Make open pool" makes it visible to team ESS; past dates read-only |
| AN-09 | Reports | Standard reports | Sub-tabs: Coverage, Fill rate, Absences, Hours & overtime hours, Scheduled vs actual; filters site/team/role/date range; summary tiles + table + chart; definition notes | Apply filter, Export CSV | No monetary column anywhere; "scheduled vs actual" carries a note that actual = approved time-off (Q4 default); export shows progress if slow |
| AN-10 | Insights | Trends and alerts | Cards: forecast accuracy, demand variability, fairness spread, trend direction; alert rules list (threshold, scope, enabled); alert feed | Configure alert rule, enable/disable, open underlying chart | Empty until forecast + published schedules exist; alert rule changes are audited |
| AN-11 | Associates (read) | Look up team members | Reuses ADM-05 + ADM-06 without user management | Edit workforce fields, on-behalf availability | Role and active flag are not editable here |
| AN-12 | Import center (workforce) | Import org data | Admin-only (all import types, including users) | Imports are Admin-only; Analyst sees no Import center |
| AN-13 | Audit log (scoped) | Review operational history | Reuses ADM-17 filtered to workforce/schedule/import/forecast actions | Filter | No export of out-of-scope actions |

### ESS

| ID | Screen | Purpose | Key elements | Primary actions | States / edge cases |
|---|---|---|---|---|---|
| ESS-01 | My schedule | See published shifts | Week view (default) and month view; today highlight; **New** badge on shifts changed after first publish; **Change** badge with old → new detail; upcoming list; "next pub week" hint | Previous / next week, jump to today, open change details | Published only — no drafts visible; empty state "No schedule published yet for this week"; time-off shown inline as a marker; future weeks beyond horizon show the last published status |
| ESS-02 | Time-off | Request and track leave | Request form (type, start, end, full day / AM / PM for single days, reason); policy note; history table with status; cancel on pending | Submit, Cancel pending | Overlapping approved request → clear error; partial day only on single date; an approved request touching a published shift says "changes go through your Analyst" |
| ESS-03 | Availability | Recurring availability and exceptions | Weekly grid (Mon–Sun) with available/unavailable windows or "no preference"; exceptions list by date with note; quick add exception | Add window, remove, mark unavailable, add exception for a date | "No preference" explained in one line; exceptions override the weekly rule; edits touching a published upcoming shift are flagged as a change request to the Analyst |
| ESS-04 | Swaps & giveaways | Trade, give away, or claim shifts | My upcoming shifts with actions: Request swap, Offer giveaway, Offer to open pool; colleague picker for a swap showing eligible team members; incoming swap requests; open pool list with "Claim" | Send swap request, Accept / Decline, Offer to pool, Claim open shift, Withdraw | Target sees only minimal data (name, team, date/shift); a constraint pre-check explains "you are not eligible" before submitting; status timeline per request: accepted → pending approval → approved / declined (with reason) |
| ESS-05 | Notifications inbox | Read updates | List newest first; unread bold; mark all read; filter unread | Open item, mark read, mark all read | Unread badge refreshes on the 30 s poll; deep link to the relevant record |
| ESS-06 | Profile | Account details | Name, email, team, role, own fairness statistics card, change-password form | Change password | Changing password revokes other sessions; fairness card only if Q5 confirms (PROPOSED yes) |

---

## 5. Key flows

1. **First-run setup.** Installer prints the Admin one-time password → Admin signs in → forced password change → GEN-02 wizard: org info → site → teams & job roles → shift blocks & templates → preset → finish → GEN-05 checklist appears on the Dashboard → Admin downloads the config file (later re-appliable or headless).
2. **Import associates.** Import center → New import → upload CSV/XLSX → choose type → column map (auto-suggested, adjustable) → Validate (row errors shown, fix file or adjust) → Dry-run (create/update/skip/error counts) → Commit → Summary → download error CSV if needed; if `create_ess_account` was set, download the invite-link CSV once.
3. **Generate a schedule.** AN-02 Demand grid (or import) → AN-03 Forecast run + overrides → AN-04 New draft → Generate (site, week) → job progress with cancel → AN-05 editor opens on the draft → review warnings, coverage bars, fairness/stability summary → fix cells or assign open shifts → AN-06 Publish dialog passes checklist → Publish → status becomes published, old version archived, notifications sent to affected associates.
4. **Handle a time-off request.** ESS-02 Submit → AN-07 Approvals inbox → Analyst opens request, sees date conflicts and constraint context → Approve or Deny with reason → requester notified in-app; approved days block the solver and show on AN-05.
5. **Swap flow.** ESS-04 requester picks a shift and a colleague → colleague receives a notification → accepts or declines (constraint pre-check shown) → status becomes pending approval → AN-07 Analyst sees constraint-check result → approves or denies with reason → approval creates a new draft schedule version for a published week and notifies the Analyst to review it; both associates notified of the outcome. A giveaway offered to the open pool is claimed the same way.
6. **Schedule change after publish.** Analyst opens the published week → "Edit as new version" creates draft v(n+1) with `supersedes_id` → edits → AN-06 dialog shows version compare → Publish → old version archived, published becomes active; affected associates see a **Change** badge on ESS-01 with old → new detail.
7. **Admin invites a user.** ADM-07 Invite user (email, role, optional linked associate) → one-time invite link shown once with expiry → Admin copies and shares it out of band → user opens link → sets password → signs in at their role home. Reset and re-invite repeat the same link pattern.
8. **Backup.** Admin triggers "Back up now" (job progress) or relies on the scheduled host cron → ADM-16 lists backup with timestamp, size, checksums → Admin downloads or follows the restore runbook (`restore.sh`, CLI); upgrade takes a backup first and refuses without one.
9. **Solver infeasible or short on coverage.** If a team-week cannot meet demand, coverage bars show shortfall in amber and open shifts appear in the grid and AN-08, and the "Explain shortages" card names the cause (e.g. approved time-off, skill gap, max-hours limit) and the matching fix (adjust cell, request extra hours, assign open shift, publish with open shifts). If a hard rule makes the model infeasible, the job reports which constraint blocked which team-week; the pattern-based fallback schedule is offered for editing rather than failing silently.

---

## 6. Notifications and copy

In-app only; polling every 30 s (AD-25). Wording is a first idea, not final copy.

| Trigger | Who is notified | In-app message idea |
|---|---|---|
| Schedule published | Associates on the schedule | "Your schedule for week of Mon 05 Jan is published." |
| Schedule changed (new version published) | Affected associates | "Your shift on Tue 06 Jan changed: 06:00–14:00 → 14:00–22:00." |
| Time-off submitted | Analysts (and Admins) | "Asha requested Annual leave, 12–14 Jan." |
| Time-off approved / declined | Requester | "Your time-off request for 12–14 Jan was approved / declined." (denial includes reason) |
| Time-off cancelled (by Admin) | Requester | "Your approved time-off for 12 Jan was cancelled by Admin." |
| Swap request received | Target colleague | "Ravi wants to swap Tue 06 Jan (AM) with you." |
| Swap accepted | Requester + Analysts | "Priya accepted your swap for Tue 06 Jan — waiting for approval." |
| Swap or giveaway approved / declined | Both associates | "Your swap for Tue 06 Jan was approved / declined." |
| Swap declined by colleague | Requester | "Priya declined your swap for Tue 06 Jan." |
| Shift offered to open pool | Team associates | "An AM shift is open on Tue 06 Jan — first come, claimed on approval." (copy to be finalised with ESS champion) |
| Open shift claimed | Analysts | "Ravi claimed the open AM shift on Tue 06 Jan — awaiting approval." |
| Availability change touching a published shift | Analysts | "Priya changed availability on Tue 06 Jan, which has a published shift." |
| Invite or reset link created | Admin only (link is shown, not emailed) | "Invite link ready for priya@example.com — copy and share it. Expires in 7 days." |
| Export ready (if an export runs async) | Requester | "Your export is ready to download." |
| Backup finished / failed | Admin | "Backup completed at 02:00 (412 MB)." / "Backup failed: <reason>. Retry from Backups." |
| Update available | Admin | "LibreSchedule v0.3.1 is available." (version-only) |
| Alert rule triggered | Analysts + Admins | "Coverage below 90% for Team A, week of 05 Jan." |
| Job failed after retries | Whoever started it | "Import 'employees.xlsx' failed: <summary>. Open the batch for details." |

---

## 7. Error and validation patterns

- **Inline field errors:** message under the field on blur or submit; field marked invalid; `aria-describedby` links them.
- **Form-level summary:** on submit failure, a summary at the top listing each error as a link to its field; focus moves to the summary.
- **Optimistic UI + rollback:** schedule editor cells, approvals inbox decisions, and bulk actions apply immediately, show a saving indicator, and revert with a toast ("Could not save — change reverted. Retry") on failure.
- **Infeasibility diagnostic card:** names team, week, and the failing constraint in plain language; lists under-staffed days and the concrete action for each.
- **Shortfall is not an error:** unfilled coverage becomes open shifts with an amber warning, never a blocked save.
- **Import row errors:** filterable table (`row_number`, `column`, `code`, `message`), counts by code, CSV download in the same columns; commit blocked while `error_count > 0` unless "Commit valid rows only" is ticked; errors stay visible on the batch after commit.
- **Upload errors:** wrong type, over 50 MB (413), empty file, missing header row, payroll columns rejected (`payroll_columns_not_supported`) — each with one sentence and what to do.
- **Permission denied (403):** plain message naming the missing permission; no retry loop; mutating denials are audited.
- **Session expired:** redirect to Sign in with return path and the notice "Your session expired. Sign in again."; unsaved editor changes are warned about before redirect where possible.
- **Rate limit (429):** "Too many attempts. Try again in <n> minutes." on sign-in; `Retry-After` respected.
- **Server error (500):** plain message, reference id, retry; never a stack trace or SQL.
- **Destructive confirmations:** typed or explicit confirm for bulk archive, discard open shifts, deactivate user, apply config import.
- **Problem codes surfaced:** when an API `code` is shown it is paired with a human sentence, never shown alone.

---

## 8. UX decisions confirmed with owner (2026-12-30)

| # | Question | PROPOSED default | Decision (owner, 2026-12-30) |
|---|---|---|---|
| 1 | Light-only theme in v1? | Yes; dark theme later | APPROVED — light theme only v1, no dark mode |
| 2 | Import formats: CSV + XLSX only, up to 50 MB? | Yes (A17) | APPROVED — CSV + XLSX import only |
| 3 | No native mobile app; ESS is responsive web on a phone browser? | Yes | APPROVED — no native mobile app v1, ESS via mobile browser |
| 4 | No email sending in v1: sign-in is work email + password, invites and resets are one-time links the Admin copies and shares, notifications are in-app only? | Yes (A5, Q2) | APPROVED — no email sending v1; in-app notifications; copyable one-time invite links |
| 5 | Schedule grid editing by click → side-panel picker (keyboard-friendly) instead of drag-and-drop? | Yes; drag can be added later | APPROVED as proposed |
| 6 | Week starts Monday, 24-hour clock, English-only strings with i18n-ready code? | Yes (A6–A8) | APPROVED — Monday week start, 24h clock, English v1 i18n-ready |
| 7 | Can associates see their own fairness statistics? | Yes, on ESS Profile (Q5 default); exact figures confirmed with champion | APPROVED as proposed |
| 8 | Landing page per role: Admin → Dashboard with checklist, Analyst → Dashboard, ESS → My schedule? | Yes | APPROVED as proposed |
| 9 | Admin sees all Analyst Planning sections (and Analyst sees CRU Organisation sections)? | Yes, per RBAC matrix | APPROVED as proposed |
| 10 | Schedule editor: autosave with undo, no explicit Save; publish is a separate explicit action? | Yes | APPROVED as proposed |

---

## 9. Out of scope for MVP UI

- Payroll, pay rates, tax, or any monetary screen.
- HRIS / connector configuration beyond file import.
- Native mobile app.
- Custom report builder.
- Multi-tenancy or tenant switching.
- Custom fields.
- Plugin marketplace.
- Related items already deferred by the contract: role editor UI (permission matrix is code-defined in v1), OIDC/SSO login screens, in-UI one-click upgrade (script only in v1), and a time-clock / attendance capture screen unless Q4 changes.

---

## 10. Open items for owner

1. **Holidays screens (ADM-12, demand overlay) assume a `holidays` entity** that the foundation contract does not yet define — see `03-build-plan.md` section 7 item 1.
2. **Approvals inbox (AN-07) and the "change request" path** for ESS availability/time-off edits touching published shifts (Q6) have no foundation contract endpoint yet — see `03-build-plan.md` section 7 item 5; AN-07 is slice B23.
3. **Scheduled vs actual and absent screens** follow the Q4 default (actual = approved time-off, otherwise scheduled). No attendance capture UI is planned in MVP unless the owner overrides Q4.
4. **Fairness card on ESS Profile (ESS-06)** depends on Q5 being confirmed as "own stats visible".
5. **QA behind Cloudflare Access:** champions and testers need an email-OTP Access grant before UAT; the sign-in screen itself stays the app's own login.
6. **Copy in section 6** is a first draft; Module Champions should review wording during domain review (G1) for their areas.
