# Plan documents

This folder is where project direction, open questions, and decisions are written down. GitHub is the source of truth; decisions made in Discord or meetings are written back here or to the linked issue.

## Index

| Document | State | What it covers |
|---|---|---|
| [00-project-brief.md](00-project-brief.md) | Planning input | Mission, repository details, MVP scope, locked decisions, cost and hosting envelope, sizing profiles, reference architecture direction, and the draft foundation contract. |
| [01-collaboration-plan.md](01-collaboration-plan.md) | Working plan | Principles, roles, tools, Discord and GitHub setup, the issue-to-release pipeline and gates, discovery pack, cadence, house rules, and AI-in-Discord options. |
| [02-open-decisions.md](02-open-decisions.md) | Open | The resolved cost decision, 8 open architecture forks, proposed answers to the designer's questions, assumed defaults, and next steps. |
| 03-architecture.md | Not yet written | Planned after the 8 architecture forks in 02 are decided. |

Related documents:

- [ROADMAP.md](../../ROADMAP.md) — phases and milestones.
- [docs/glossary.md](../glossary.md) — shared vocabulary.
- [docs/domain/workflows.md](../domain/workflows.md) — placeholder for how work happens today.
- [spec/features/foundation/contract.md](../../spec/features/foundation/contract.md) — **DRAFT, unapproved planning input only.**

## Status legend

| Status | Meaning |
|---|---|
| **LOCKED** | Decided by the Product Owner. Reopening it requires a new Product Owner decision. |
| **PROPOSED** | A recommended direction or default. It is not final until the Product Owner signs off. |
| **OPEN** | A decision is still needed. Options may be listed, but no default is in force. |
| **ASSUMED** | A working assumption for planning. It is not confirmed, can be challenged at any time, and should be confirmed or overridden by the Product Owner. |

LOCKED is a planning status. It does not mean implementation is approved, validated, or released; feature work still goes through a contract and the normal gates.

## How to update

1. Raise the question in Discord or GitHub Discussions if discussion helps, then open a GitHub issue for the change.
2. Make the edit by pull request. Keep it to one decision or topic where practical, and link the issue.
3. Change a status only when a decision is recorded:
   - **OPEN → LOCKED** when the Product Owner chooses an option.
   - **PROPOSED → LOCKED** when the Product Owner accepts it.
   - **ASSUMED → LOCKED** when the owner confirms it, or mark it overridden if the answer differs.
4. Write the decision in the entry and link the issue or PR. Do not silently delete unchosen options.
5. Update this index when adding or renaming a document.
6. Sign off commits with `git commit -s` and keep personal or employer data out of the repository.
