# Governance

LibreSchedule is an open-source project with a human Product Owner, volunteer domain champions, contributors, testers, and maintainers. This document describes who decides what and how work moves from idea to release.

Status: starter governance. The Product Owner confirms this document before the first release.

## Roles and decision rights

| Role | Who | Responsibilities | Decision rights |
|---|---|---|---|
| Product Owner | The human project owner | Sets priorities and scope; gives Tier-1 sign-off; breaks ties; represents the project | Final call on priorities, scope, Tier-1 items, and escalation |
| Maintainer | Trusted human contributors confirmed by the Product Owner | Triage, review, independent validation, release management, repository administration, and process health | Merge and release within the gates; cannot waive Tier-1 sign-off |
| Module Champion | 1–2 domain experts per area, confirmed by the Product Owner | Clarify workflows, refine glossary terms, review acceptance criteria, collect anonymized examples and golden scenarios, lead UAT for the area | Domain review agreement (G1) for their area; recommendations on priorities |
| Contributor | Anyone who submits an issue, contract, code, docs, or review | Propose and build changes through the pipeline | Proposes changes; no merge rights by default |
| Tester | A domain expert or contributor helping with verification | Run UAT scenarios, record pass/fail with reproduction details, confirm fixes | UAT sign-off (G4) for tested scope |
| Member | Anyone participating in the community | Follow the Code of Conduct, join discussions, report ideas and bugs | No formal decision rights |

Module Champion areas are Forecasting, Scheduling, ESS, Reporting/Insights, and Import/Admin. AI agents may draft contracts, code, validation reports, and docs under maintainer direction, but they do not hold decision rights or provide human sign-off.

## Tier-1 decisions

The following require **Product Owner sign-off before build starts or before merge/release**, even when the change is small:

1. Data model or schema.
2. RBAC or permissions.
3. Deployment, upgrade, or security model.
4. License or governance.
5. Releases.

Tier-1 approval is recorded in writing on the issue or pull request (gate G1b). A maintainer must not merge a Tier-1 change without it.

Priorities and scope are also set by the Product Owner. Maintainers, champions, and contributors may propose changes and must be able to explain their reasoning, but the Product Owner decides.

## Normal flow

1. **Intake.** An idea or bug arrives through GitHub Discussions, Discord, or an issue form. A maintainer triages it, applies labels, and assigns an area and, when relevant, a milestone.
2. **Spec.** A feature gets a contract at `spec/features/<id>/contract.md` with numbered acceptance criteria and a test plan.
3. **Domain review (G1).** The relevant Module Champion or domain expert agrees the acceptance criteria in writing within the 48-hour Tuesday–Thursday target.
4. **Tier-1 approval (G1b).** If the change touches a Tier-1 area, the Product Owner signs off in writing.
5. **Build.** One issue, one feature, one pull request, on a branch and with DCO sign-off.
6. **Review and independent validation.** CI is green (G2), and an independent validator records PASS against the contract (G3).
7. **Staging preview and UAT (G4).** A champion or tester runs the scripted scenarios on the preview and records pass or fail.
8. **Merge and release (G5).** Docs and glossary are updated, a maintainer squash-merges the PR, and the change ships under its milestone.

If a PR needs rework, there are at most two fix rounds before the issue is escalated.

## Escalation

- Discuss the disagreement on the issue first and record the options.
- If it remains unresolved, escalate to the Product Owner.
- The Product Owner's decision is written back to the issue, contract, or plan document so it becomes part of the project record.
- A decision made in Discord is not final until it is written back to GitHub.

## Becoming a maintainer

Maintainers are trusted with review, validation, and release access. The path is earned through sustained, reliable contributions: code, tests, docs, validation, triage, or domain work. A candidate should show good judgement, follow the Code of Conduct and security rules, and respect the gates.

To become a maintainer:

1. Contribute consistently and review others' work in your area.
2. Ask a maintainer or the Product Owner, or be nominated by a maintainer.
3. The Product Owner confirms the appointment, and a maintainer updates repository access and `.github/CODEOWNERS` as appropriate.

Maintainer access is a responsibility, not a reward. It may be reviewed when roles change or activity lapses.

## Changing this governance

Open an issue describing the problem and the proposed change, then submit a pull request to this file. Governance is a Tier-1 area, so the change requires Product Owner sign-off and a maintainer merge. The same rule applies to role definitions, decision rights, and the Tier-1 list.
