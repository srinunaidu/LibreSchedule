# OpenSchedule

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Status: pre-alpha](https://img.shields.io/badge/status-pre--alpha-orange.svg)](ROADMAP.md)

OpenSchedule (repository: `LibreSchedule`) is a self-hosted, open-source, end-to-end workforce scheduling platform for teams that run fixed shifts. It brings demand forecasting, constraint-based schedule generation, employee self-service, reporting, and operational admin into one install. One install serves one company, runs on a single VM with Docker Compose, and is designed to be installed in under an hour. Payroll is explicitly out of the MVP.

- Public portal: [openschedule.in](https://openschedule.in)
- App host: [app.openschedule.in](https://app.openschedule.in)
- Source: [github.com/srinunaidu/LibreSchedule](https://github.com/srinunaidu/LibreSchedule)
- Community: [GitHub Discussions](https://github.com/srinunaidu/LibreSchedule/discussions) · [Discord](https://discord.gg/mjJUwZjWEw)
- License: [Apache-2.0](LICENSE)

## Quick start (pre-alpha, evaluation only)

There is no supported release yet. To evaluate the current development tree:

1. Run `deploy/install.sh --base-url http://<host>:8080` (or follow [docs/install.md](docs/install.md) for online/offline installs, internal TLS, and sizing profiles).
2. Create the first Admin with `deploy/init-admin.sh --email admin@example.com` and sign in with the one-time password.
3. Open the app, complete the setup wizard, and import/seed sample data.

Quickstart: [docs/quickstart.md](docs/quickstart.md). Deployment notes: [docs/auto-deploy.md](docs/auto-deploy.md), [docs/backup-restore.md](docs/backup-restore.md), and [docs/marketing/07-deploy-verification.md](docs/marketing/07-deploy-verification.md). SEO and launch planning: [docs/marketing/README.md](docs/marketing/README.md).

## What's in the MVP

| Module | What it covers |
|---|---|
| Foundation | Sites, teams, job roles, skills, shift blocks, shift templates, fixed shift patterns, availability, time-off, and audit. |
| Import wizard | CSV and XLSX import with column mapping, validation, dry-run preview, and commit. |
| Demand and forecasting | Daily demand per team × job role × shift block; seasonality and trend; overrides; accuracy. |
| Scheduling engine | OR-Tools CP-SAT scheduling with draft → edit → publish, and constraints for coverage, availability, time-off, skills, max hours, max consecutive days, fairness, and stability. |
| ESS | Employee self-service: my schedule, availability, time-off, swaps, and in-app notifications. |
| Reporting | Coverage, fill rate, absences, hours and overtime hours only, and scheduled vs. actual. |
| Insights | Forecast accuracy, variability, fairness, trends, and alerts. |
| Admin and ops | Users, settings, backup and restore, and update check. |

**Not in the MVP:** payroll, pay rates, and tax; hourly flexible-shift optimization; HRIS connectors beyond files; mobile app; custom report builder; multi-tenancy. The extensible RBAC model also includes a scoped Manager role for advanced schedule editing and approval submission.

**Future suite direction (not MVP):** time and attendance, and payroll, as flag-gated modules in the same application.

## Design principles

- **Simple to run.** Single-VM Docker Compose, one stateful service, scripted backup and restore, and a target install time of under one hour.
- **Runs anywhere.** The customer chooses the host — an existing office PC or mini-PC running Linux and Docker, or an optional cloud VPS — and the location. LAN-first, with optional public domain and TLS, plus offline-capable install and upgrade bundles.
- **No hidden costs.** Free and open source under Apache-2.0, no paid external dependencies, one-time cost envelope of ≤ ₹2,000, and no outbound telemetry as part of the design.
- **Configured at install.** An install wizard and one declarative, idempotent, exportable, and re-appliable config file. Policy knobs stay editable by an Admin later, with audit.
- **Three roles.** Admin, Analyst, and ESS, backed by an extensible permission model.

## Project status

**Pre-alpha — planning and architecture phase.** There is no released software yet. OpenSchedule is pre-alpha; features, interfaces, and deployment details may change. The foundation contract in [spec/features/foundation/contract.md](spec/features/foundation/contract.md) is a designer draft for planning input only; it is unapproved and not validated. See [ROADMAP.md](ROADMAP.md) for the planned phases.

## Get involved

Contributions are welcome, especially domain expertise from people who build schedules, run forecasts, or handle scheduling requests today. You do not need to be a developer.

- Read [CONTRIBUTING.md](CONTRIBUTING.md) and [GOVERNANCE.md](GOVERNANCE.md).
- Join the conversation in [GitHub Discussions](https://github.com/srinunaidu/LibreSchedule/discussions).
- Chat on Discord: [https://discord.gg/mjJUwZjWEw](https://discord.gg/mjJUwZjWEw)
- Follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) in all project spaces.
- Report security vulnerabilities privately as described in [SECURITY.md](SECURITY.md).

## Documentation

| Document | What it covers |
|---|---|
| [Glossary](docs/glossary.md) | Shared vocabulary for the MVP. Starter definitions, refined by domain champions. |
| [Plan index](docs/plan/README.md) | Index and status rules for the planning documents. |
| [Project brief](docs/plan/00-project-brief.md) | Mission, scope, locked decisions, cost and hosting envelope, and sizing. |
| [Domain workflows](docs/domain/workflows.md) | Placeholder for how scheduling work is done today. |
| [Draft foundation contract](spec/features/foundation/contract.md) | Designer DRAFT only; unapproved planning input. |
| [Marketing & SEO plan](docs/marketing/README.md) | Positioning, keyword plan, launch plan, measurement, and owner actions. |
| [SEO deploy verification](docs/marketing/07-deploy-verification.md) | DNS/TLS, host Caddy, web image prerender, and prod curl checklist. |
| [Install](docs/install.md) | Single-VM online/offline install, LAN-first access, optional TLS, sizing profiles, and backup cron. |
| [Quickstart](docs/quickstart.md) | Local evaluation setup, first Admin, setup wizard, imports, forecast, and scheduling. |
| [Upgrade](docs/upgrade.md) | Backup-first one-tag upgrades, rollback, and restore drills. |
| [Admin guide](docs/admin-guide.md) | Users, settings, imports, compliance, backups, and operations. |
| [User guide](docs/user-guide.md) | ESS: my schedule, availability, time-off, swaps, notifications, and fairness stats. |
| [API](docs/api.md) | OpenAPI contract, cookie auth, CSRF, and permissions. |
| [Runbook](docs/runbook.md) | Health checks, logs, migrations, restore, retention, and secret rotation. |
| [Feature build plan](docs/feature-build-plan.md) | Status of the prioritized P0/P1/P2 product features and deferred scope. |
| [Auto-deploy](docs/auto-deploy.md) | Deployment workflow notes for the VPS environments. |
| [Backup and restore](docs/backup-restore.md) | Backup, restore, and update-check operations. |

## License

Licensed under the [Apache License, Version 2.0](LICENSE). Contributions are accepted under Apache-2.0 with a Developer Certificate of Origin sign-off; see [CONTRIBUTING.md](CONTRIBUTING.md).
