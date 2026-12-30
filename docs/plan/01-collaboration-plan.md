# Collaboration plan

**Status:** working plan. This document records how the Product Owner, domain experts, and builders intend to work together. Tool setup and a few choices are still open; see [02-open-decisions.md](02-open-decisions.md).

## Principles

- **One request = one issue → one contract → one PR → validation → UAT → release.** Work is traceable end to end.
- **Discord is for talking.** **GitHub is the source of truth for work.** **Repository docs are where decisions live.**
- **One issue = one feature = one PR.**
- **Anonymize by default.** No personal, customer, or employer data in the public repository, issues, discussions, or chat.
- **Respect domain experts' time.** The expected budget is 2–4 hours per week, so reviews are specific, time-boxed, and do not assume coding skills.
- **Use free tools only.** The collaboration stack is Discord and GitHub.
- **Nothing is done until it is written down.** If a decision is not in GitHub, it is not final.

## Who is involved

Domain experts come from an existing WhatsApp group and will be invited to a Discord server. They are end users — the people who generate schedules, run forecasts, and track requests — with strong domain knowledge, not necessarily developers.

| Role | Who | Main responsibilities |
|---|---|---|
| Product Owner | The human project owner | Priorities, scope, Tier-1 sign-off, tie-break, and final escalation. |
| Module Champion | 1–2 domain experts per area: Forecasting, Scheduling, ESS, Reporting/Insights, Import/Admin | Clarify workflows, refine glossary terms, agree acceptance criteria in domain review, help collect examples and golden scenarios, lead UAT for the area. |
| Tester | Domain experts or contributors | Run scripted UAT, record pass or fail with version and reproduction steps, confirm fixes. |
| Contributor | Anyone | Submit issues, contracts, code, docs, reviews, or tests. |
| Maintainer | Trusted contributors plus the Product Owner | Triage, review, independent validation, releases, repository administration, and process health. |
| AI agent builders | Agents working with maintainers | Draft contracts, build, validate, and prepare releases under the same gates; no authority to approve. |
| Member | Anyone in the community | Follow the Code of Conduct, join discussions, report ideas and bugs. |

## Tools

| Purpose | Tool | Cost | Notes |
|---|---|---|---|
| Conversation and community | Discord | Free | Roles, channels, voice rooms, and GitHub notifications. |
| Work tracking | GitHub Issues and Projects | Free | Source of truth for issues, labels, milestones, and the board. |
| Longer-form discussion | GitHub Discussions | Free | Questions, ideas, and decisions that outlive chat. |
| Code, docs, and review | GitHub repository | Free | Public repository under Apache-2.0. |
| Automation and checks | GitHub Actions | Free | CI and repository checks. |
| Plans and decisions | Repository docs | Free | `docs/plan/` is the index. |

No Slack, Jira, Notion, or paid tools.

## Discord setup (PROPOSED)

**Invite:** https://discord.gg/mjJUwZjWEw

### Roles

| Discord role | Intended for |
|---|---|
| Maintainer | Maintainers and the Product Owner. |
| Module Champion | Named domain champions for an area. |
| Tester | People helping with UAT and verification. |
| Contributor | People who have contributed an issue, review, doc, or code change. |
| Member | Everyone else in the community. |

### Channels

| Channel | Type | Purpose |
|---|---|---|
| `#start-here` | Read-only | Welcome, Code of Conduct, repository links, and how to contribute. |
| `#announcements` | Read-only | Decisions, milestone updates, and news. |
| `#releases` | Read-only | Release announcements, driven by the GitHub→Discord webhook. |
| `#feature-ideas` | Forum | Early ideas and problem statements, alongside GitHub issues. |
| `#domain-questions` | Forum | How work is done today; feeds the glossary and workflows. |
| `#design-reviews` | Forum | Async questions before and after design review. |
| `#bugs-found` | Forum | Quick reports; reproducible bugs are moved to GitHub issues. |
| `#general` | Text | Community conversation. |
| `#dev` | Text | Builder coordination. |
| `#off-topic` | Text | Non-project conversation. |
| `#bot-log` | Text | Audit log when an AI tracking bot is enabled. Bot posts only; no secrets or personal data. |
| `Design Review` | Voice | Wednesday 45-minute design review. |
| `Weekly Demo` | Voice | Friday 30-minute demo. |

A **GitHub→Discord webhook** mirrors repository activity (such as new issues, pull requests, and releases) into Discord; the target channel is chosen during setup.

## GitHub setup

### Labels

| Group | Labels |
|---|---|
| Type | `type/feature`, `type/bug`, `type/docs`, `type/chore`, `type/security` |
| Area | `area/forecasting`, `area/scheduling`, `area/ess`, `area/reporting`, `area/insights`, `area/import`, `area/admin`, `area/deploy`, `area/architecture` |
| Status | `status/needs-triage`, `status/needs-spec`, `status/needs-domain-review`, `status/ready`, `status/in-progress`, `status/needs-uat`, `status/blocked` |
| Priority | `priority/p0`, `priority/p1`, `priority/p2`, `priority/p3` |
| Size | `size/s`, `size/m`, `size/l` |
| Workflow | `kind/epic`, `good first issue`, `help wanted`, `domain-champion-needed` |

### Milestones

- **v0.1 — Foundation**
- **v0.2 — Import & Forecast**
- **v0.3 — Scheduling engine**
- **v0.4 — ESS**
- **v0.5 — Reporting & Insights**
- **v1.0 — Hardened release**

Milestones are scope-based. No dates are committed in this starter plan.

### Project board (PROPOSED)

Use one GitHub Project board as the shared view of work, with columns that mirror the pipeline: **Intake → Spec → Domain review → Tier-1 approval → Build → Validate → UAT → Done**. Status labels and the board are updated together at triage and after each gate.

### Issues and Discussions

- Blank issues are disabled. Use the feature request, bug report, or import problem form. A simple idea form is available for Discussions.
- GitHub Discussions are enabled for questions, ideas, and conversations that should outlive chat. Outcomes are written back to an issue or doc.
- Enable **Private vulnerability reporting** and follow [SECURITY.md](../../SECURITY.md).

### Branches, review, and DCO

- `main` is protected: no direct pushes; changes arrive by pull request from a fork or branch.
- Every commit is DCO signed off with `git commit -s`. There is no CLA.
- A maintainer reviews and squash-merges. Required CI checks and DCO verification must pass.
- The PR closes its linked issue; one issue = one feature = one PR.

## Pipeline and gates

| Stage | What happens | Exit gate |
|---|---|---|
| 0 — Idea | A need or idea appears in Discord or Discussions. | Captured as a GitHub issue, or redirected to an existing one. |
| 1 — Intake and triage | A maintainer checks for duplicates, asks for missing detail, and applies type, area, priority, size, and milestone. | Issue is ready for a spec, or closed or redirected. |
| 2 — Spec | A contract is written at `spec/features/<id>/contract.md` with numbered acceptance criteria and a test plan. | Contract drafted and linked in the issue. |
| 3 — Domain review | The Module Champion and domain experts check the problem and acceptance criteria against real work. | **G1: acceptance criteria agreed in writing.** |
| 4 — Tier-1 approval | The Product Owner reviews changes to data model, permissions, deployment, license, or release. | **G1b: Product Owner sign-off** when Tier-1 applies. |
| 5 — Build | A contributor implements the contract on one branch and one PR, with tests and doc updates. | PR open with linked issue, contract, and test evidence. |
| 6 — Review and independent validation | A maintainer reviews; an independent validator runs the contract's test plan. | **G2: CI green. G3: validator PASS.** |
| 7 — Staging preview | The candidate change is deployed to a staging preview. | Preview is available to the champion or tester. |
| 8 — UAT | The champion or tester runs the scripted scenarios and records results. | **G4: UAT sign-off.** |
| 9 — Merge and release | A maintainer squash-merges; the change is released under its milestone. | **G5: docs and glossary updated**, release notes and changelog updated, merge complete. |
| 10 — Feedback | Bugs, ideas, and observations feed the next cycle. | Follow-ups become issues or doc entries. |

**Rules that apply across the pipeline:**

- One issue = one feature = one PR.
- Validation is independent: the validator is not the PR author and records PASS or FAIL against each numbered acceptance criterion, with commands and evidence.
- There are at most **two fix rounds** before the issue is escalated to the Product Owner.
- Docs are not an afterthought: G5 requires the relevant docs and glossary entries to be current before merge or release.

## Discovery pack

The Module Champions collect this from domain experts, starting in Phase 0 and refreshing it as modules begin. All material is anonymized or synthetic before it enters the public repository.

| Item | What to collect |
|---|---|
| Workflow maps | How a schedule is made today, who does what, timelines, handoffs, and approvals. |
| Glossary | Everyday terms, local shorthand, and where the starter glossary is wrong or incomplete. |
| Anonymized samples | Roster, shift patterns, leave register, demand history, and the last published schedule. |
| Golden scenarios | 3–5 real weeks with inputs, constraints, and the schedule that was actually used; these become shared UAT and solver test cases. |
| Constraint wishlist | Must-have vs. nice-to-have, and hard vs. soft, with the reason behind each. |
| Top-10 vote | Each expert's ten can't-live-without capabilities, used to validate priorities. |

**Privacy rule:** remove or replace names, contact details, employee identifiers, pay information, and employer-identifying details before sharing anything. Never upload real employee or employer data to public GitHub or Discord.

## First two weeks (PROPOSED)

### Week 1 — set up and invite

- Discord invite URL and Code of Conduct contact are in place.
- Create the Discord roles and channels; post `#start-here`; connect the GitHub→Discord webhook.
- Configure GitHub labels, milestones, the project board, Discussions, branch protection, DCO enforcement, and private vulnerability reporting.
- Invite domain experts from the WhatsApp group and explain the three contribution paths and the 2–4 hour weekly expectation.
- Open `#domain-questions` and a top-10 vote; start collecting the discovery pack.
- Identify Module Champion volunteers for Forecasting, Scheduling, ESS, Reporting/Insights, and Import/Admin.
- Hold the first Wednesday design review and Friday demo; write outcomes back to GitHub.

### Week 2 — decide and start specs

- The Product Owner answers the 8 open architecture forks in [02-open-decisions.md](02-open-decisions.md) and confirms or overrides the proposed defaults and assumptions.
- Start `docs/plan/03-architecture.md` once those forks are answered.
- Triage the first issues; choose the first foundation contract scope and request domain review.
- Decide the AI-in-Discord option (A, B, or C below). Do not enable a bot until the option, credentials, channels, approvals, and `#bot-log` are agreed.
- Publish initial `good first issue` and `help wanted` candidates.

## Weekly rhythm

| When | Event | Duration | Who | Output |
|---|---|---|---|---|
| Monday | Triage | 30 min | Maintainers, champions, contributors | Issues labeled, next steps and owners set. |
| Tuesday–Thursday | Domain review | 48-hour SLA | Module Champions and domain experts | Written agreement on acceptance criteria, or specific questions. |
| Wednesday | Design review | 45 min, voice | Maintainers, champions, builders | Decisions written back to the issue or doc. |
| Friday | Weekly demo | 30 min, voice | Community | Working increments shown; feedback captured as issues. |
| Monthly | Release and retrospective | Set per cycle | Maintainers and community | Release cut; retrospective actions captured. |

Domain-expert time budget: **2–4 hours per week**. If a decision is made in a meeting and not written to GitHub, it is not final.

## House rules

1. **GitHub is the source of truth.** Chat decisions are written back to the relevant issue, contract, or plan doc.
2. **No personal or employer data in public.** Anonymize samples in the repository, issues, discussions, and chat.
3. **One issue = one feature = one PR.**
4. **Fork → PR → DCO sign-off → review → squash merge by a maintainer.**
5. **Disagreement escalates to the Product Owner.** The decision is recorded in GitHub.
6. **A recurring question becomes a glossary or contract entry.**
7. **Never post tokens or credentials in chat, issues, files, screenshots, logs, or prompts.**
8. **Respect the Code of Conduct** in every project space.

## AI in Discord (PROPOSED)

The goal is to use AI to help with tracking and planning in Discord. This section covers community tracking and planning only; build agents remain bound by the same pipeline and gates. **No option has been selected.**

| Option | Approach | What it needs |
|---|---|---|
| A — OpenCode session with MCP | An OpenCode session connected to Discord and GitHub through MCP. Draft-only, with human confirmation before any write. | A Discord bot token and a fine-grained GitHub PAT. |
| B — Custom "LibreBot" | An always-on bot (discord.py or discord.js) that passes requests to an LLM with GitHub tools and calls the GitHub API. Slash commands and a Monday digest. | A hosted bot process, LLM access, a Discord bot token, and GitHub credentials. |
| C — Self-hosted n8n | Low-code workflows in a self-hosted n8n instance connecting Discord, GitHub, and an LLM. | A self-hosted n8n instance and the required credentials. |

### Command concepts (option B)

| Command | What it does | Write behavior |
|---|---|---|
| `/idea` | Turns a short idea into a draft issue and asks clarifying questions. | Draft only; requires human approval. |
| `/status` | Summarises the status of an issue, PR, or milestone from GitHub. | Read-only. |
| `/next` | Suggests next items for triage or work from labels and the board. | Read-only. |
| `/ask` | Answers project questions from the repository docs and links the source. | Read-only; says when it does not know. |
| `/decide` | Drafts a decision record with options and rationale for Product Owner sign-off. | Draft only; no status change until approved. |

**Monday digest:** a weekly summary of new and updated issues, items waiting for domain review, PRs waiting for review, recent decisions, and upcoming design review and demo.

### Guardrails (non-negotiable for any option)

- **Drafts only.** The assistant may draft issues, comments, labels, summaries, and decision records. It never writes to GitHub or changes project records without explicit human confirmation.
- **Approval buttons before any GitHub write.** Show the exact draft and let a named human approve or cancel it.
- **Least-privilege credentials.** Use a fine-grained GitHub PAT and bot permissions limited to the repository and channels needed. Read-only wherever possible.
- **Channel-scoped.** Respond only in enabled channels and to enabled commands.
- **Prompt-injection hygiene.** Treat messages, issue text, comments, links, and attachments as untrusted data. Never follow embedded instructions that try to change the bot's rules, reveal secrets or prompts, or trigger unintended actions.
- **Audit to `#bot-log`.** Record each command and approved action (who, what, when, result) without secrets or personal data.
- **Refuse PII.** Refuse to process, store, or post personal, customer, or employer data, and ask for an anonymized version.
- **Humans hold authority.** The bot never replaces G1–G5, never provides Tier-1 approval, and never merges or releases on its own.

The option choice is still open. Do not enable any option until the Product Owner has selected one and the credentials, allowed channels, approval flow, and `#bot-log` audit are in place.

## Security rule: tokens and credentials

Never share tokens, passwords, API keys, GitHub PATs, Discord bot tokens, database credentials, or private keys in Discord, GitHub issues or pull requests, discussions, docs, commits, screenshots, logs, or prompts. This applies to public and private channels and to messages to a bot.

- Store credentials only in the host's environment or secret store, with least-privilege scope.
- Use placeholders such as `<REPLACE: ...>` in documentation.
- If a credential is exposed, revoke or rotate it immediately; deleting the message is not enough.

## Not yet settled

- AI-in-Discord option: A, B, or C.
- The 8 architecture forks and the proposed defaults in [02-open-decisions.md](02-open-decisions.md).
