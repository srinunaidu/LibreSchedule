# Contributing to LibreSchedule

Thanks for your interest in LibreSchedule. This project is pre-alpha and being shaped in the open. The most valuable contribution right now is often **domain knowledge**, not code.

This is a starter document. The Product Owner confirms process details before the first release.

## Three ways to contribute

### 1. Domain expertise (no code required)

You know how scheduling actually works: how rosters are built, how leave is approved, how demand is estimated, how swaps are handled, or what makes a schedule unfair. That knowledge is a first-class contribution here.

Domain experts can:

- Explain how work is done today in `#domain-questions` or a GitHub Discussion.
- Review feature contracts and acceptance criteria during domain review.
- Help collect the discovery pack: workflow maps, glossary terms, anonymized samples, and golden scenarios.
- Test preview builds and run UAT with realistic but anonymized scenarios.
- Flag gaps, edge cases, and constraints the builders would miss.

No engineering background is needed. The expected time commitment is about 2–4 hours per week. Start in the [LibreSchedule Discussions](https://github.com/srinunaidu/LibreSchedule/discussions) or on Discord: [https://discord.gg/mjJUwZjWEw](https://discord.gg/mjJUwZjWEw)).

### 2. Testing and UAT

- Run scripted UAT scenarios against a staging preview.
- Report bugs with the bug report form, including version or commit, steps, and an anonymized sample.
- Confirm fixes and record a clear pass or fail.
- Check that acceptance criteria are met, not just that the screen loads.

Use synthetic or properly anonymized data. Never test with real personal or employer data in public spaces.

### 3. Code, docs, and design

- Pick an issue labeled `good first issue` or `help wanted`, or propose a new one.
- Write code, tests, documentation, or a design proposal through the pipeline described in [docs/plan/01-collaboration-plan.md](docs/plan/01-collaboration-plan.md).
- Review pull requests in your area of knowledge.

## Ground rules

- **One issue = one feature = one PR.** Keep unrelated changes out.
- **DCO sign-off on every commit.** Use `git commit -s`; this adds a `Signed-off-by` line. Contributions are licensed under Apache-2.0. There is no CLA.
- **No personal, customer, or employer data** in the repository, issues, discussions, chat, screenshots, logs, or test fixtures. Anonymize or synthesize samples.
- **Never post tokens or credentials** in chat, issues, pull requests, docs, or files. See [SECURITY.md](SECURITY.md) for vulnerability reports.
- **Follow the [Code of Conduct](CODE_OF_CONDUCT.md)** in all project spaces.
- **GitHub is the source of truth.** If a decision is made in Discord, it is written back to the relevant issue or document.
- **Decisions live in the repository.** If it is not written down in an issue, contract, or doc, it is not a project decision yet.
- **Disagreement escalates to the Product Owner**, who has the final call.
- **Recurring questions become glossary or contract entries.**

## Code and docs workflow

1. **Find or open an issue.** Use the issue forms; blank issues are disabled. A maintainer triages it and applies labels and, when relevant, a milestone.
2. **Agree the contract for feature work.** The contract lives at `spec/features/<id>/contract.md` and includes numbered acceptance criteria and a test plan. Domain review agrees the criteria in writing (gate G1). If a change touches a Tier-1 area, the Product Owner signs off (gate G1b). See [GOVERNANCE.md](GOVERNANCE.md).
3. **Fork and branch.** Create a branch from `main`:
   - `feat/<issue#>-<slug>` for features
   - `fix/<issue#>-<slug>` for fixes
   - Use the same pattern for docs and chores, for example `docs/<issue#>-<slug>`.
4. **Commit with Conventional Commits and a sign-off.** Examples: `feat(scheduling): add draft generation endpoint`, `fix(import): reject unknown site code`, `docs: clarify swap approval`. Sign off every commit with `git commit -s`.
5. **Open a pull request** against `main` using the pull request template. Link the issue with `Closes #<issue>`, link the contract, and describe what changed.
6. **Pass validation.** CI must be green (G2) and an independent validator records PASS against the contract (G3).
7. **Review and merge.** A maintainer reviews and squash-merges. The issue is closed by the PR.
8. **Docs gate.** Before merge and release, update docs and the glossary where behavior or terminology changed (G5).

If a fix round is needed, there is a maximum of two fix rounds before the issue is escalated.

## What a good PR looks like

- Focused on one issue and one feature, with a clear link to both.
- Maps changes to the contract's acceptance criteria.
- Includes tests for new behavior and relevant edge cases.
- Lists the exact test commands run and their results.
- Updates docs and `docs/glossary.md` when terms or behavior change.
- Contains no secrets, credentials, personal data, or employer data.
- Includes screenshots or a short recording for UI changes.
- Is honest about what is not done or still uncertain.
- Keeps unrelated refactors and formatting out.

## Domain review expectations

- Issues needing domain input carry the `status/needs-domain-review` label.
- Domain review has a **48-hour response target, Tuesday through Thursday**.
- Review the problem, the current workflow, and the acceptance criteria. You do not need to read code.
- Reply with agreement, or with specific questions or requested changes. If you cannot review within 48 hours, say so on the issue so it can be reassigned.
- Written agreement is gate G1. Once agreed, the acceptance criteria are the shared definition of done for UAT.

## How to become a Module Champion

Module Champions are 1–2 domain experts for an area: Forecasting, Scheduling, ESS, Reporting/Insights, or Import/Admin.

Champions help clarify workflows, refine glossary terms, review acceptance criteria, collect anonymized examples and golden scenarios, and lead UAT for their area. The role needs domain judgement, not coding. It is expected to take about 2–4 hours per week.

To become a champion, contribute consistently in an area and tell the Product Owner or a maintainer that you are interested. Champions are named on the issue tracker and added to `.github/CODEOWNERS` for their area as the module is set up.

## Where decisions live

| What | Where |
|---|---|
| Work items and priorities | GitHub Issues and the project board |
| Feature requirements | `spec/features/<id>/contract.md` |
| Project direction and open questions | `docs/plan/` |
| Shared vocabulary | `docs/glossary.md` |
| Current workflows | `docs/domain/workflows.md` |
| Real-time conversation | Discord; decisions are written back to GitHub |

If you are unsure where something belongs, ask in Discord or GitHub Discussions. A question that keeps recurring should become a glossary entry or a contract clarification.
