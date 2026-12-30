# 03 — Build plan

**Status: APPROVED by the Product Owner on 2026-12-30.** It aligns with `spec/features/foundation/contract.md` (APPROVED FOR BUILD), `00-project-brief.md`, `01-collaboration-plan.md`, `02-open-decisions.md`, and `ROADMAP.md`. Items marked PROPOSED or OPEN are listed in section 7, with the owner's decisions recorded there.

## 1. How to read this

- **Scope:** the build order from an empty repository to the v1.0 release: environments, delivery pipeline, cross-cutting workstreams, 28 build slices across milestones v0.1–v1.0, sequencing, and risks.
- **Units:** one slice ≈ one feature contract → one issue → one PR (1–3 days of AI-assisted build). Sizes: **S** ≤ 1 day, **M** 2 days, **L** 3 days.
- **Mapping:** each slice names the foundation contract slice it comes from (`F#n` = section 11 of the foundation contract). Slices marked **NEW** have no foundation slice yet and need a contract addition (section 7).
- **Defaults in use:** proposed defaults for Q1–Q8 from `02-open-decisions.md` (e.g. Q1 Analyst approves swaps, Q2 work email + password with Admin-shared invite links, Q6 ESS UI in v0.4).
- **Owner review happens now** (this document). After that, each slice goes through its own contract, domain review, and gates **G1–G5** from `01-collaboration-plan.md`.

### Definition of done — every slice

Done means all of the following, in one PR:

1. **Code** implementing the slice's contract, with one Alembic migration and OpenAPI update where the data model or API changes.
2. **Tests:** unit + integration (+ perf where the contract names it); synthetic fixtures only.
3. **Acceptance criteria mapped to evidence:** every numbered criterion of the slice's contract names the test or command that proves it; results recorded in the PR.
4. **Independent validator PASS** (not the PR author): PASS/FAIL per criterion with commands and evidence — G3.
5. **CI green:** lint, type-check, unit + API tests, OpenAPI diff, multi-arch image build — G2.
6. **UAT** by the Module Champion or tester on QA for user-visible slices — G4.
7. **Docs and glossary updated**, release-notes entry — G5.
8. **Fix rounds:** at most **2**; then the issue escalates to the Product Owner.

---

## 2. Environments and delivery

Our reference installs only. Customer installs are their own single-VM Docker Compose stack and **do not require Cloudflare**.

| | Local (developer) | QA | Prod |
|---|---|---|---|
| Purpose | Development, demos, experiments | UAT by champions/testers, pre-release verification | Reference production install of the latest promoted release |
| URL | `http://localhost:8080` (PROPOSED) | `https://qa.<domain>` → Cloudflare Access (email OTP) → tunnel `libreschedule-qa` → origin `http://localhost:8081` | `https://app.<domain>` → tunnel `libreschedule-prod` → origin `http://localhost:8080`; app login only |
| Data | Synthetic fixtures / seed script | Synthetic demo data; may be reset | Synthetic demo data only; never wiped |
| Deploy trigger | Developer (`docker compose up`) | Every merge to `main`; pre-release tags `vX.Y.Z-rc.N` | Manual promotion of the same image digests QA validated, after QA UAT |
| Access control | None (localhost) | Cloudflare Access email OTP, then app login | App login only |
| Database | Local compose volume | Own compose project and `pgdata` volume | Own compose project and `pgdata` volume; never shared with QA |
| Backups | None | Ad hoc if needed; not relied on | Nightly `backup.sh` (local disk, 7-day retention) plus a backup before every promotion |
| Reset policy | Anytime | May be wiped or reset between releases | Never reset; recovery only via `restore.sh` drill |

Notes: `<domain>` and the Cloudflare zone are pending (owner is arranging the domain); `app.` / `qa.` hostnames and origin ports above are placeholders. Tunnels `libreschedule-prod` and `libreschedule-qa` already exist. The reference host is currently macOS arm64; every image is built for **linux/amd64 + linux/arm64**. The QA stack sits behind Access; prod relies on the app's own session login. No real employee or employer data in either environment. The domain is being arranged as a free DigitalPlat subdomain (`libreschedule.us.kg`, fallback `libreschedule.dpdns.org`); Cloudflare zone status pending.

### CI/CD pipeline

1. **PR checks:** lint (ruff, eslint), type-check (mypy, tsc), unit + API tests (pytest, vitest), OpenAPI diff (`make api-check`), schema guard (`test_no_payroll_schema`).
2. **Merge to `main`:** build `api` and `web` images for linux/amd64 and linux/arm64 (buildx); tag `sha-<commit>` and `main`; `latest` only from `main`.
3. **Push to GHCR** (public packages) and record the image digests.
4. **Deploy QA:** pull by digest → one-shot `migrate` → `up -d` → wait for `/readyz`.
5. **Smoke tests on QA:** `/healthz`, `/readyz`, sign-in, one authenticated read. Failure blocks promotion.
6. **UAT on QA** for user-visible changes (G4); issues reopen the slice (max 2 fix rounds).
7. **Manual promotion** of the same digests (flow below) → Prod.
8. **Post-deploy check on Prod:** `/readyz`, smoke, record promoted digests and time.
9. **Release:** semver tag `vX.Y.Z` on the promoted commit also tags the same image digests; update check reads GitHub Releases (version only).

### Promotion flow (Prod)

1. QA runs the exact digests to be promoted and its smoke tests pass.
2. Owner/champion signs off UAT on QA for any user-visible change in the release.
3. Record the release contents and the `api` + `web` digests (sha256) in the release notes.
4. On the reference host: take a backup, set the Prod `.env` digest pins, `docker compose pull`, run `migrate`, `up -d`, wait for `/readyz` (the `upgrade.sh` form of this arrives in v1.0, slice B27).
5. Run Prod smoke checks; record the promoted digests and timestamp; announce.

### Secrets handling

- GitHub Actions uses the scoped `GITHUB_TOKEN` (`packages: write`); no long-lived registry tokens in the repo.
- Each environment has its own host env file (`0600`, outside version control): distinct DB passwords, session secrets, encryption keys.
- Cloudflare tunnel credentials live on the reference host only; Access policy is managed in the Cloudflare dashboard. Neither is in the repo.
- `.env.example` uses `<REPLACE: ...>` placeholders only. Never put secrets in repo, issues, chat, screenshots, logs, or prompts; rotate immediately if exposed.

### Cost (our reference installs)

| Item | Tier | Cost |
|---|---|---|
| Cloudflare DNS, Tunnel (×2), Access (email OTP, QA only) | Free | ₹0 |
| GHCR public image hosting, GitHub Actions (public repo) | Free | ₹0 |
| TLS at Cloudflare edge | Free | ₹0 |
| Host for both stacks | Existing hardware today (macOS arm64); Linux mini-PC/VPS later | ₹0 today |
| Domain for `app.<domain>` / `qa.<domain>` | Optional | Only optional cost; fits the ≤ ₹2,000 one-time envelope if not already owned |
| Customer installs | Customer-paid, no Cloudflare required | ₹0 to us |

---

## 3. Horizontal workstreams

Run alongside slices; the slice that first needs a piece lands it and later slices reuse it.

| Workstream | What it covers | First lands in |
|---|---|---|
| CI + test harness | `ci.yml`, ruff, mypy, pytest, vitest, fixtures under `tests/fixtures`, 10k synthetic seed generator, compose smoke | B01 |
| Migrations (Alembic) | Forward-only; one migration per slice; `migrate` service; `/readyz` 503 when behind head; schema guard test | B01 |
| Seeds / demo data | `seed` script, three presets, synthetic 10k dataset, anonymized golden scenarios from the discovery pack | B01, B10, B28 |
| Logging + audit | Structured JSON to stdout with `request_id`; audit events per contract §9; redaction of `password_hash` and tokens | B01, B02 |
| Error handling | RFC 7807 `application/problem+json` with a stable `code`; no stack traces or SQL in responses | B01 |
| API docs (OpenAPI) | Committed `api-spec/openapi.yaml`, `x-permission` per route, generated TS client used by the SPA only | B01, B02 |
| Security baseline | Argon2id, cookie sessions, CSRF, rate limits and lockout, headers and CSP, upload limits, secrets rules | B02 |
| Accessibility + i18n-ready strings | Keyboard and focus rules, labelled controls, contrast; all UI strings in one catalog (English only in v1) | B03 |
| Multi-arch build | buildx for linux/amd64 + linux/arm64 on `api` and `web`; verified on the arm64 reference host | B01 |
| Observability | `/healthz`, `/readyz`, worker heartbeat, `/jobs/{id}` progress, queue visibility, System status page | B04, B11 |

---

## 4. Build slices

### v0.1 — Foundation (B01–B11)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B01 | **Repo scaffold, compose, CI, health** — a PR runs the full pipeline; compose serves a healthy empty app. (F#1) | Monorepo, LICENSE + SPDX, `.env.example`, compose skeleton (`postgres`, `api`, `web`, `migrate`), FastAPI `/healthz` + `/readyz`, React + Vite shell behind Caddy, Alembic baseline, CI incl. buildx multi-arch | M | — | CI green; failing OpenAPI diff fails CI; `/healthz` 200 without auth; `/readyz` 200 only with DB at head (AC-2); amd64 + arm64 images build |
| B02 | **Auth, sessions, RBAC, audit core** — email + password sign-in over cookie sessions; every route permission-checked; mutations audited. (F#2) | `roles`, `users`, `sessions`, `user_tokens`, `audit_log`; Argon2id; cookie sessions; CSRF; rate limits + lockout; permission map + `x-permission`; invite/reset tokens; append-only audit trigger; audit event set | L | B01 | AC-4, AC-5, AC-6, AC-7, AC-8 PASS |
| B03 | **Web shell, sign-in, Admin user management** — Admin creates users, copies one-time invite links, changes roles, deactivates, resets passwords. (F#3) | App shell (sidebar, top bar, user menu), design tokens from `04-ux-ui.md`, sign-in, forced password change, CSRF in generated client, Users & invitations UI, 403/404/500 pages | M | B02 | Sign-in → forced change → dashboard E2E; invite single-use flow; role change/deactivate takes effect immediately; UAT |
| B04 | **Job queue + worker** — background work with retries, cancel, progress; survives a killed worker. (F#4) | `jobs` table; runner (`FOR UPDATE SKIP LOCKED`, `NOTIFY` + 2 s poll); retry/backoff; heartbeat/reclaim; cooperative cancel; `/jobs/{id}`; worker healthcheck; `migrate` wiring | M | B01 | AC-9 PASS |
| B05 | **Org configuration** — sites, teams, job roles, skills, shift blocks, shift templates, fixed shift patterns and slots maintained by Admin/Analyst. (F#5) | Schema for 8 entities; validation (IANA timezone, site match, cycle 1–8, midnight crossing); CRUD APIs; Admin + Analyst screens including pattern cycle builder | L | B02, B03 | Validation tests; RBAC CRU for Analyst, delete denied; audit events; AC-24 DST fixtures; UAT |
| B06 | **Workforce registry** — associates with skills and pattern assignments, effective-dated, searchable. (F#6) | `employees`, `employee_skills`, `pattern_assignments` (overlap rejection, bulk assign, effective dates), archive semantics, paginated search; Associates list + detail | M | B05 | Overlap and archive tests; service checks (team.site = employee.site); list p95 < 300 ms on 10k seed (AC-23 harness); UAT |
| B07 | **Holidays + settings** — per-site holiday calendar, workweek, and org/policy settings with audit. (**NEW**, A5/A7/A8/A26/A28) | `holidays` table + APIs; workweek; settings keys `org`, `schedule.defaults`, `forecast.defaults`, `overtime.rules`, `update_check`, `backup`; Holidays page; Settings page | S | B02, B05 | Per-site holiday CRUD; settings writes audited (`settings.update`); Analyst read-only; holiday data exposed to demand grid |
| B08 | **Availability** — weekly rules and date exceptions, editable by Admin/Analyst and (API) by ESS. (F#9) | `availability_rules`, `availability_overrides`; validation; `/me/availability` self endpoints; Analyst on-behalf edits (audited); Availability tab on associate detail | S | B06 | Validation tests; self endpoints ignore client-supplied employee id; on-behalf audited; resolution query feeds scheduling (AC-13) |
| B09 | **Time-off** — types and requests follow the state machine with day claims and overlap enforcement. (F#10) | `time_off_types`, `time_off_requests`, `time_off_days`; state machine; `time_off_overlap` 409; ESS submit/cancel endpoints; approve/decline with reason; notification rows on decision; time-off review UI | M | B06, B03 | AC-12 PASS; notifications created on decision; UAT |
| B10 | **First-run setup wizard, declarative config, presets** — a new install reaches a working org in under 15 minutes; config exports, re-applies idempotently, and applies headless. (**NEW**, A26/A29/A30) | Wizard (org info → site → teams/roles → shifts → preset → admin account); config export/apply; presets Office (Mon–Fri), 24/7 shift ops, Retail 7-day; headless `config apply --file`; audit | M | B02, B05, B06, B07 | Wizard E2E on an empty DB; export → apply twice = no-op second time, both audited; each preset yields a valid org; UAT |
| B11 | **Ops admin** — backups, audit viewer, update check, system status. (F#19) | `deploy/backup.sh` + `backup` job; Backups UI (list, run, download, restore instructions); update check job + banner (opt-out); Audit log viewer (filter, export); System status (health, migration head, worker heartbeat, queue, version) | M | B02, B04 | AC-22 (backup + update check, mocked GitHub, 5 s timeout, disable flag, no download/exec); Admin-only access; UAT |

### v0.2 — Import & Forecast (B12–B15)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B12 | **Import engine + wizard UI** — any supported file goes upload → type → column map → validate → dry-run → commit → summary, atomic by default. (F#7) | `import_batches`, `import_rows`; uploads volume (`<sha256>`), 50 MB cap; CSV streaming (UTF-8, BOM ok) + XLSX first sheet; saved column mapping; dry-run; commit (atomic, partial opt-in); error CSV; CSV + XLSX templates; import jobs; 30-day raw-file purge job; wizard UI | L | B03, B04 | AC-10 PASS (10k validate ≤ 60 s, commit ≤ 120 s, injected failure rolls back, templates round-trip) |
| B13 | **Import adapters + ESS account provisioning** — all 16 import types in dependency order with dedupe; optional account creation. (F#8) | Adapters for sites, teams, job_roles, skills, shift_blocks, shift_templates, shift_patterns, pattern_slots, employees, employee_skills, pattern_assignments, availability, time_off, users (Admin only); dependency order; upsert on natural keys; duplicate-file warning; `deactivate_missing`; payroll columns rejected; provisioning: ESS user + 7-day invite token + audited invite-link CSV | L | B06, B08, B09, B12 | AC-11 PASS; re-import is a no-op; every template validates clean; stable error codes; UAT with anonymized sample files |
| B14 | **Demand history + demand grid** — daily demand per team × role × shift block, editable in a grid with holiday overlay and bulk actions. (F#11) | `demand_history`; manual entry + bulk upsert; `demand_history` adapter; grain validation; grid UI (inline edit, bulk fill/copy, holiday overlay, 0–1000 bounds); 3-year retention job | M | B05, B07, B12, B13 | AC-13 demand tests PASS; idempotent bulk upsert; grid UAT |
| B15 | **Forecast engine + forecast UI** — run a forecast per site or all sites, compare with demand, see accuracy, override cells. (F#12) | `forecast_runs`, `forecasts`, `forecast_overrides`, `forecast_evaluations`; numpy day-of-week + damped trend model, p10/p90, backtest MAE/WMAPE/bias; overrides never overwritten; run job with progress/cancel; UI run dialog, forecast-vs-demand chart, accuracy panel, override editor, history | L | B04, B07, B14 | AC-14 PASS (deterministic; ≤ 5 min on 10k synthetic); UAT |

### v0.3 — Scheduling engine (B16–B20)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B16 | **Schedule store, lifecycle, policy settings + presets** — versioned site × ISO-week schedules with draft → published → archived; constraint knobs configurable. (F#13 store part) | `schedules`, `schedule_assignments`, `solver_runs`; one draft-or-published per (site, week_start); publish/archive/supersede; new-version-from-published; manual edit API incl. open shifts; `/me/schedule` read (published only); settings for fairness weights, max consecutive days, solver time cap, overtime rule; constraint presets; change-request routing per Q6 | L | B06, B07, B08, B09 | AC-15 PASS; invalid transitions 409 `invalid_transition`; settings audited; UAT |
| B17 | **Solver core** — CP-SAT builds a team-week that honors hard constraints and weighted soft objectives, deterministically. (F#14) | CP-SAT model per (team, ISO week), single thread, fixed seed; hard: availability, approved time-off, required skill, one shift/day, max hours/week, max consecutive days, fixed pattern; soft lexicographic: shortfall > hours deviation (if Q3) > fairness (Q5 order) > stability; shortfall → open shifts; pattern fallback; `solver_runs` params/stats; golden scenario fixtures | L | B16, B04 | AC-16 PASS (no hard violation; byte-identical for same inputs + seed; P95 ≤ 10 s, cap 30 s) |
| B18 | **Solver orchestration** — a site-week fans out across teams with progress, cancel, and bounded time; 10k 4-week plans within budget. (F#15) | Parallel sub-models (`SOLVER_PARALLELISM`), time caps, warm start from previous published week + pattern, progress in team-weeks, cancel ≤ 15 s, stats (`shortfall`, `stability_pct`, `fairness_spread`, `fallback`), incremental team-week regenerate, benchmark harness | L | B17, B04 | AC-17 PASS (10k 4-week ≤ 15 min P95 on reference hardware, A6; fallback flagged) |
| B19 | **Schedule editor UI** — edit a draft on a grid with coverage, warnings, locks, undo, autosave; publish through a dialog with version compare. (F#13 UI part + NEW) | Associate × day grid; coverage bar per day/shift block; warnings panel; constraint/fairness summary; lock/pin; undo/redo; autosave with rollback; open-shift cells; shortfall/infeasibility explanation card; Schedules list (site × week, status, versions); publish dialog + version compare | L | B16 (parallel with B17–B18) | Editor E2E (add/remove/lock/undo/autosave conflict); publish blocked on violations; version compare renders; keyboard accessible; UAT |
| B20 | **Reports v1** — coverage, fill rate, absences, hours and overtime hours only, scheduled vs actual, with filters and CSV export. (F#17) | Report endpoints with site/team/date filters + pagination; CSV export; definitions reconciled with fixtures; scheduled vs actual from approved time-off per Q4 default; Reports UI tabs | M | B16, B09 | AC-19 PASS; no monetary field; payroll-column guard green; UAT |

### v0.4 — ESS (B21–B23)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B21 | **ESS portal + notifications service** — every associate sees their published schedule, manages availability and time-off, reads notifications, edits profile. (F#16 part) | ESS nav; My schedule (week/month, upcoming, change/new badges, published only); Time-off form/history/cancel; Availability weekly grid + exceptions; Notifications inbox; Profile + change password; notifications API (list/read/unread, owner-scoped) + 30 s polling; creation hooks on schedule publish/change, time-off decision, swap state change, alert trigger; cursor pagination on `/me/*` | L | B03, B08, B09, B16 | AC-21 PASS; ESS isolation and draft invisibility tests; my-schedule p95 < 500 ms; UAT on a mobile browser |
| B22 | **Swaps & giveaways + open shifts** — request a swap or giveaway, colleague accepts or claims an open shift; approval creates a new draft version without touching published data. (F#16 part) | `swap_requests` state machine; target minimal-view API (display name, team, date/shift name only); hard-constraint check; giveaway to open pool; open-shift claim; decision path per Q1 (PROPOSED: Analyst approves); approved → new draft version + notify Analyst; expiry job | L | B16, B17, B21 | AC-18 PASS; illegal transitions 409; UAT |
| B23 | **Analyst approvals inbox + open shifts management** — time-off, swaps, giveaways, availability change requests, and open shifts handled in one place. (**NEW**) | Unified inbox API + UI (type filter, approve/deny with reason, bulk time-off decisions); open shifts management (view, assign, discard); requester notifications | M | B09, B21, B22 | Approve/deny/bulk E2E; every decision audited and notified; UAT |

### v0.5 — Reporting & Insights (B24–B25)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B24 | **Insights & alerts** — forecast accuracy, demand variability, fairness, trends, and alerts; associates see their own fairness statistics. (F#18) | Insight computations from `forecast_evaluations`, schedules, `solver_runs.stats`; `alert_rules` + evaluation job + notifications; Insights UI; own-stats endpoint on `/me` (per Q5 default) | M | B15, B18, B20 | AC-20 PASS; alert evaluation deterministic; own stats owner-scoped; UAT |
| B25 | **Complete reports + role dashboards** — each role lands on a dashboard that answers its first question; reports complete. (extends F#17) | Admin dashboard (onboarding checklist, system summary, update banner); Analyst dashboard (drafts to publish, pending approvals, shortages, alerts); ESS home = My schedule; remaining report definitions and exports | M | B20, B23, B24 | Dashboards p95 < 300 ms at 10k seed; UAT per role |

### v1.0 — Hardened release (B26–B28)

| ID | Slice / outcome | Key deliverables | Size | Depends | Exit criteria (evidence) |
|---|---|---|---|---|---|
| B26 | **Installer + offline bundle + headless config** — a clean Linux host installs in under an hour from prebuilt images, with or without internet. (F#20 part) | `deploy/install.sh` (preflight, `.env` 0600, TLS mode, pull, postgres, migrate, up, `/readyz` wait, cron lines), `init-admin.sh`; offline image bundle + load path; headless config apply; sizing profiles; `deploy/test-install.sh` CI smoke; `docs/install.md` | M | B01, B10, B11 | AC-1 PASS (documented install ≤ 60 min; CI smoke ≤ 15 min warm); offline install with network disabled; AC-25 for install doc |
| B27 | **Upgrade, restore drill, retention jobs** — upgrades back up first, roll forward on pinned digests, and roll back via restore; retention runs. (F#20 part) | `upgrade.sh [--tag X]` (preflight, backup-or-refuse, pull, migrate, up, post-check, rollback instructions); `restore.sh <dir>` (empty-DB guard, row counts, uploads, revision); CI restore drill; retention jobs (uploads 30 d, demand 3 y, backups 7 d); offline update bundle; `docs/upgrade.md`, `docs/backup-restore.md`, runbook | M | B11, B26 | AC-22 full PASS; restore drill green in CI; one-tag upgrade proven on QA with backup verified |
| B28 | **Hardening, performance validation, docs, release** — evidence-backed at 10K scale, approved for v1.0. (F#20 part) | Perf validation: 10k associates, 50 sites / 500 teams, 3-year demand (~8M rows) — API p95 < 300 ms, ESS < 500 ms, solver/forecast/import budgets; security hardening pass (headers/CSP, sessions, lockout, uploads, dependency and secret scan); docs: admin, user, API, runbook (AC-25 `scripts/check_docs.sh`); UAT pack per champion; release notes; `v1.0.0` tag | L | B01–B27 | AC-1 to AC-25 PASS with evidence; module UAT sign-off; check_docs green; release notes published |

**Cut line:** MVP is usable after B25 (v0.5); B26–B27 gate a supported public v1.0 release. If v0.1 must shrink, see section 8 for candidates.

---

## 5. Sequencing

Slices in the same wave can run in parallel when their dependencies are met.

| Wave | Sequential start | Runs parallel with | Notes |
|---|---|---|---|
| 0 | B01 | — | Everything blocks on the scaffold |
| 1 | B02 (auth backend) | B04 (queue/worker) | Frontend shell work from `04-ux-ui.md` starts inside B03 alongside B02 |
| 2 | B05 (org config) | B03 (Admin UI) | Backend org APIs and their screens are in the same slice |
| 3 | B06 (workforce) | B07 (holidays/settings), B11 (ops admin) | B07 needs B05; B11 needs only B02 + B04 |
| 4 | B08 (availability) | B09 (time-off) | Both need B06; independent of each other |
| 5 | B10 (setup wizard) | — | Needs B02 + B05–B07; closes v0.1 |
| 6 | B12 (import engine) | — | Import backend and importer UI are in one slice; B13 adapters start when B12 merges |
| 7 | B13 (adapters) | — | Needs B06, B08, B09, B12 |
| 8 | B14 (demand grid) | — | Needs B05, B07, B12, B13 |
| 9 | B15 (forecast) | — | Needs B04, B07, B14; closes v0.2 |
| 10 | B16 (schedule store) | — | Needs B06–B09; opens v0.3 |
| 11 | B17 (solver core) | B19 (editor UI), B20 (reports) | Independent after B16 |
| 12 | B18 (orchestration) | B19 finish | Needs B17 + B04; closes v0.3 |
| 13 | B21 (ESS portal) | — | Needs B03, B08, B09, B16; opens v0.4 |
| 14 | B22 (swaps) | B24 (insights) | B24 needs B15, B18, B20 |
| 15 | B23 (approvals inbox) | B26 (install) | B23 needs B09, B21, B22; B26 needs B01, B10, B11 |
| 16 | B25 (reports completion, dashboards) | — | Needs B20, B23, B24; closes v0.5 |
| 17 | B27 (upgrade/restore) | — | Needs B11, B26 |
| 18 | B28 (hardening/release) | — | Needs all |

Every slice starts with its own contract (`spec/features/<id>/contract.md`) and passes the gates: **G1** domain review, **G1b** owner sign-off when Tier-1 (data model, permissions, deployment, license, release), **G2** CI green, **G3** validator PASS, **G4** UAT, **G5** docs/glossary updated.

---

## 6. Risks and mitigations

| Risk | Mitigation |
|---|---|
| CP-SAT solve time at 10K | One sub-model per team-week, single thread, fixed seed; P95 ≤ 10 s, cap 30 s; pattern fallback; benchmark harness built in B18 and re-run in B28; progress and cancel |
| XLSX parsing edge cases | Read-only first sheet, single header row; CSV + XLSX templates round-trip test; stable error codes per row/column; 50 MB cap; malformed-file fixtures |
| Validation tooling | Validator is never the PR author; scripted test plan with recorded commands; 2 fix rounds; shared synthetic 10k seed and benchmark harness so perf claims are reproducible |
| arm64 images | buildx multi-arch in CI for `api` and `web`; verify CP-SAT + numpy wheels on linux/arm64; run QA on the arm64 reference host every deploy |
| Demo data | Seed script + three presets + anonymized golden scenarios from the discovery pack; synthetic generator only; no real PII in the repo |
| Golden scenarios late from champions | Budget 2–4 h/week; time-boxed scripted UAT packs; solver starts on synthetic fixtures and swaps in golden weeks when collected |
| Scope creep | Slice list fixed by owner review; new asks become issues and need owner triage; contract non-goals enforced; Q1–Q8 defaults are the baseline until overridden |

---

## 7. Open items for owner

Contradictions or gaps found against the foundation contract (or decisions to confirm). Each has a PROPOSED handling; the owner's decision is recorded against each item (2026-12-30).

1. **Holidays entity is missing from the foundation contract.** A5 assumes a per-site holiday list, and the demand grid/schedule warnings need it, but section 4 has no `holidays` table and section 8 has no holiday import type. PROPOSED: add `holidays` (site_id, date, name) + `holidays` import type later; slice B07. **Decision (owner, 2026-12-30): APPROVED as proposed.**
2. **Setup wizard, declarative config, presets have no home.** The foundation contract installs via CLI (`init-admin.sh`, AD-22); A26/A29 require a config file, idempotent apply, headless apply, and three presets. PROPOSED: CLI bootstrap Admin → in-app first-run wizard → export/apply config; slice B10. **Decision (owner, 2026-12-30): APPROVED as proposed.**
3. **Attendance import conflict (Q4).** The Q4 default says scheduled vs actual uses approved time-off, attendance import is post-MVP, while the foundation contract has `attendance_records`, an `attendance` import type, and F#17 includes the attendance importer. PROPOSED: B20 builds scheduled vs actual from approved time-off; the attendance importer ships only if the owner confirms Q4 attendance import is in MVP. **Decision (owner, 2026-12-30): APPROVED as proposed. Attendance import is post-MVP; MVP `scheduled vs actual` uses approved time-off only.**
4. **Reference host and ports.** The foundation contract targets Linux x86_64/arm64 and publishes only 80/443 on `web`; our reference host is macOS arm64 with tunnel origins on `http://localhost:8080` (prod) and `http://localhost:8081` (qa). PROPOSED: the reference host is a development/QA/reference environment, not a supported customer install target; `web` port is configurable. **Decision (owner, 2026-12-30): APPROVED as proposed.**
5. **Change-request routing has no table or endpoint.** Q6 says ESS changes touching published shifts become Analyst-reviewed requests; the foundation contract only defines admin-cancelled time-off and swap-driven new versions. PROPOSED: B16 + B23 contract one "schedule change request" flow before build; no new architecture assumed here. **Decision (owner, 2026-12-30): APPROVED as proposed; the schedule change-request flow is approved for B16 + B23.**
6. **Slice count differs from the foundation contract's 20.** This plan has 28: it adds B07 (holidays/settings), B10 (wizard/config/presets), B23 (approvals inbox), B25 (dashboards), and splits the schedule editor UI (B19) and the last three v1.0 slices (B26–B28). PROPOSED: the per-feature contracts replace the section 11 list as the build record, and the foundation contract notes the split. **Decision (owner, 2026-12-30): APPROVED as proposed.**
7. **Environment ownership.** QA sits behind Cloudflare Access email OTP, so every champion/tester needs an Access grant before UAT. PROPOSED: owner maintains the Access allow-list; QA creds and test users are synthetic. **Decision (owner, 2026-12-30): APPROVED as proposed.**

---

## 8. Owner sign-off

**Approved for build by the Product Owner on 2026-12-30.** The plan, the 28-slice list, and the wave order in section 5 are approved as written, together with the decisions recorded in section 7.

Default proposals accepted: **light theme only in v1**; **no email sending in v1** (in-app notifications; copyable one-time invite links); **no native mobile app in v1** (ESS via mobile browser); the **prod + QA stacks as described in section 2**; **promotion to Prod approved by the owner only for v0.1–v0.5**.

Domain: the domain is being arranged via a free DigitalPlat subdomain (`libreschedule.us.kg`, fallback `libreschedule.dpdns.org`); the hostnames `app.<domain>` / `qa.<domain>` are unchanged.
