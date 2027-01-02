# Feature Build Plan (Prioritized Product List)

This plan maps the 24-item product priority list to the current repository,
records what is already shipped, the integration waves delivered in this pass,
and what remains explicitly deferred. The app deployment is intentionally not
part of this pass; all code is integrated and pushed to `main` once.

## Priority map

### P0 — must-have (credibility + core product)

| # | Feature | Status | Evidence / next action |
|---|---|---|---|
| 1 | Single-VM install (<1 hr), Docker Compose, scripted backup/restore, offline bundle | **Delivered in this wave** | `deploy/install.sh`, `deploy/offline-bundle.sh`, `deploy/upgrade.sh`, `deploy/test-install.sh`, `deploy/init-admin.sh`, `docs/install.md`, `docs/upgrade.md`; compose + `backup.sh` + `restore.sh` already existed |
| 2 | Self-hosted, single-tenant, no telemetry, offline-capable; LAN-first + optional TLS | **Delivered in this wave** | `deploy/docker-compose.tls.yml`, `deploy/Caddyfile.lan-tls`, `install.sh --tls internal`; no telemetry by default (portal analytics is opt-in build args only); PWA shell (`manifest.webmanifest`, `/sw.js`) |
| 3 | Fixed-shift CP-SAT scheduling (coverage, availability, time-off, skills, max hours, consecutive days, fairness, stability, explainable shortfalls) | **Already shipped** | `services/solver.py`, solver tests, schedule editor shortage explanation; retained and covered by full suite |
| 4 | Demand forecasting (seasonality, trend, overrides, MAE/WMAPE/bias) | **Already shipped** | `services/forecasting/`, forecast UI and evaluation tests |
| 5 | ESS basics (my schedule, availability, time-off, swaps, in-app notifications) | **Already shipped** | `/me/*` APIs and ESS pages; PWA responsive shell |
| 6 | Import wizard (CSV/XLSX map → validate → dry-run → commit; all 16 types, atomic) | **Already shipped + mapping templates** | 16 supported adapters (sites→users + demand_history), atomic commit tests, saved local mapping templates in Imports UI; attendance is explicitly post-MVP |
| 7 | Admin/ops essentials (users/RBAC/audit/settings/backup/restore/update check) | **Already shipped** | Admin center, sessions, audit, backups/restore, update check (version-only, timeout, opt-out) |
| 8 | Setup wizard + declarative config (Office, 24/7, Retail presets) | **Already shipped** | `SetupWizardPage`, `deploy/config-apply.sh`, presets and idempotency tests |
| 9 | Holidays + settings (per-site calendar, workweek, policy knobs) | **Already shipped** | Holidays API/UI, typed settings + compliance settings |
| 10 | Workforce registry (associates, skills, effective-dated patterns, overlap rejection) | **Already shipped** | Workforce APIs/UI and overlap tests |

### P1 — high value

| # | Feature | Status | Evidence / next action |
|---|---|---|---|
| 11 | Reports v1 (coverage, fill rate, absences, hours/overtime, scheduled vs actual, CSV/XLSX export) | **Already shipped** | Reports API/UI, analytics overview, XLSX export, scheduled report runs |
| 12 | Insights & alerts (forecast accuracy, variability, fairness, trends, alert rules, `/me` fairness) | **Delivered in this wave** | `services/insights.py`, `api/v1/insights.py`, migration `0024_insights_alerts` (`alert_rules`), `alerts.evaluate` job (deduped Admin/Analyst notifications), `InsightsPage`, ESS profile fairness card; tests `test_insights.py` |
| 13 | Swap/giveaway + open shifts + approvals inbox (ESS + Analyst workflow) | **Already shipped** | Swap state machine, ESS swaps UI, open shifts management, unified approvals inbox |
| 14 | Role dashboards (Admin onboarding/system, Analyst drafts/approvals/shortages/alerts, ESS my schedule) | **Delivered in this wave** | `GET /api/v1/dashboard` role-shaped payload, `DashboardPage` admin/analyst panels with deep links, ESS role home `/my-schedule`; tests `test_dashboards.py` + frontend tests |
| 15 | Update check (version-only, opt-out, mocked GitHub, 5s timeout) | **Already shipped** | `services/system_ops.py`, system status API/UI and update-check tests |
| 16 | Docs site + install/quickstart (long-tail SEO + adoption) | **Delivered in this wave** | `docs/index.md`, `install.md`, `quickstart.md`, `upgrade.md`, `admin-guide.md`, `user-guide.md`, `api.md`, `runbook.md`; public `/docs` page prerendered and in sitemap |
| 17 | Comparison/truthful positioning pages (SEO + competitive clarity) | **Delivered in this wave** | Public `/compare` page with truthful spreadsheet/SaaS comparison and fit/non-fit positioning; prerendered and in sitemap, linked from landing |

### P2 — later / out of MVP

| # | Feature | Decision |
|---|---|---|
| 18 | Mobile app | **Explicitly excluded for now** (user instruction). v1 remains responsive web + PWA shell only. |
| 19 | HRIS connectors beyond files | Deferred; file imports cover v1. |
| 20 | Hourly flexible-shift optimization | Out of scope for fixed-shift MVP; solver remains fixed-shift CP-SAT. |
| 21 | Custom report builder | Deferred; reports + CSV/XLSX + scheduled exports cover v1. |
| 22 | Manager role (RBAC extensible) | **Already shipped**; Manager scopes, approval workflow and editor permissions are present. |
| 23 | Multi-tenancy | Not supported by design (single-tenant install). |
| 24 | Payroll / time & attendance flag-gated future modules | Out of MVP; schema guard test keeps payroll/rates out, attendance import remains explicitly unsupported until a flag-gated future module is approved. |

## Integration waves in this pass

1. **Plan + schema**: alert rule model/migration `0024_insights_alerts`, permissions (`insights.read`, `insights.configure`, `insights.read_self`, `dashboard.read`), job handler `alerts.evaluate`.
2. **P1 backend**: insights computations + alert CRUD/evaluation + owner-scoped fairness; role dashboard read model; API + OpenAPI.
3. **P1 frontend**: Insights UI, profile fairness card, role dashboards, navigation/routes.
4. **P0/P1 install + docs**: installer, offline bundle, upgrade, init-admin, TLS override, docs set and docs checks.
5. **P1 public web**: `/compare` and `/docs` pages with SEO meta, prerender, sitemap and landing links.
6. **Verification + single push**: backend lint/type/tests, frontend lint/type/tests/build, OpenAPI/TS sync, commit once and push to `main` without deploying the app.

## Notes

- No app/VPS deployment is performed in this pass.
- No new third-party runtime dependencies are introduced.
- Secrets are never printed or committed; install scripts generate random values into a `0600` `.env`.

## Verification evidence (local)

- Backend: `ruff check . ../scripts`, `mypy libreschedule tests migrations`, full `pytest` **654 passed** against PostgreSQL (includes new insights, dashboards, bootstrap-admin and feature-matrix tests).
- Frontend: ESLint, `tsc --noEmit`, Vitest **163 passed**, production build + prerender of `/`, `/signin`, `/signup`, `/compare`, `/docs`.
- Install/docs: `bash scripts/check_docs.sh` passes; `SKIP_LIVE=1 bash deploy/test-install.sh` **42 passed, 0 failed, 1 skipped**.
- OpenAPI: `scripts/check_openapi.py` up to date and generated TypeScript schema matches.
