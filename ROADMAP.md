# Roadmap

**Status: planning and architecture phase.** LibreSchedule is pre-alpha. There is no released software yet, and this roadmap describes scope, not promised dates.

Work is tracked in GitHub milestones and issues. Every item moves through the pipeline: one issue → one contract → one PR → validation → UAT → release. See [docs/feature-build-plan.md](docs/feature-build-plan.md) for the current status map of the prioritized P0/P1/P2 feature list.

## Phases

| Phase | Focus | Status | What "done" means |
|---|---|---|---|
| Phase 0 — Decisions and architecture plan | Resolve the open architecture forks; write the architecture document; review the foundation contract and Tier-1 decisions. | In progress | Architecture direction and foundation contract are approved; open forks have written owner decisions. |
| v0.1 — Foundation | Installable skeleton, authentication, Admin/Analyst/ESS roles, organisation configuration, workforce registry, availability, time-off, audit, settings, backup and restore, update check. | Planned | A clean Linux + Docker host installs in under one hour; foundation acceptance criteria pass. |
| v0.2 — Import and Forecast | CSV/XLSX import wizard (map → validate → dry-run → commit); demand history; forecasting with seasonality and trend; overrides; accuracy measurement. | Planned | Realistic anonymized files import cleanly; forecasts and accuracy results pass UAT. |
| v0.3 — Scheduling engine | OR-Tools CP-SAT generation; draft → edit → publish; coverage, availability, time-off, skills, max hours, max consecutive days, fairness, and stability. | Planned | Golden scenarios produce publishable schedules that meet the agreed constraints and are accepted in UAT. |
| v0.4 — ESS | My schedule, availability, time-off, swaps, and in-app notifications. | Planned | Associates can complete self-service flows on a published schedule; champions and testers sign off UAT. |
| v0.5 — Reporting and Insights | Coverage, fill rate, absences, hours and overtime hours only, scheduled vs. actual; forecast accuracy, variability, fairness, trends, and alerts. | Planned | Reports and insights match agreed definitions and pass UAT on realistic data. |
| v1.0 — Hardened release | Documentation, upgrade path, backup and restore drill, performance validation at target scale, security hardening, and full UAT. | Planned | Release checklist, supported upgrade path, and validation evidence are complete. |

## Future suite (not in MVP)

Time & attendance and payroll are future suite modules: flag-gated additions in the same application, not part of the MVP or any phase above. Payroll, pay rates, and tax remain explicitly out of the MVP.
