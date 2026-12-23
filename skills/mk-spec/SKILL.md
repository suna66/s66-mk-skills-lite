---
name: mk-spec
description: >-
  Draft or refine a lightweight ephemeral request ticket in docs/spec/<slug>.md (or external Issue body) with Goal, Scope, Out of Scope, AC, and open questions. Use for capturing and clarifying feature/change requests (要求整理, 要件メモ作成, 質問洗い出し).
---

# mk-spec (mk-devteam-lite)

Turn a user request into a concise, actionable **request ticket**—the local equivalent of a Git Issue. In `mk-devteam-lite`, `docs/spec/` is **not** a permanent SSOT: it stays open only until `mk-design`, `mk-implement`, and `mk-review` finish and the user approves deletion (Git history keeps the record). If the project uses external Issues, output the Issue body instead of creating a duplicate file.

## Boundaries

- Follow the language setting in `AGENTS.md` (`## Language`) or explicit user instructions (default: English) for both responses and ticket content.
- **Do not** edit `docs/design/`, `docs/qa/`, or source code.
- Never invent business decisions, thresholds, or security policies—record unknowns under `## Open Questions`.
- Avoid heavy numbering (`FR-001`, `UC-001`, etc.). Keep the ticket short and focused on one cohesive change.

## Output path & format

Default path: `docs/spec/<ascii-kebab-slug>.md` (use `YYYY-MM-DD-<slug>.md` only if needed to avoid collisions). Read existing ticket files before updating.

```markdown
# <Change Title>

- target_design: # filled in during mk-design (e.g., docs/design/auth.md#mfa)
- target_qa:     # optional (e.g., docs/qa/auth.md)

## Goal / Why
<problem, context, and expected outcome>

## Scope
- <included in this change>

## Out of Scope
- <excluded from this change>

## Acceptance Criteria
- [ ] <verifiable acceptance criterion (happy path, key failure/boundary cases)>

## Open Questions
- [ ] [High|Medium|Low] <open decision> (options: ... / recommendation: ... / impact: ...)
```

## Readiness gate (Level 0–3)

Select the highest level whose mandatory conditions all hold (never use numeric percentages or equate length with completeness):

| Level | Mandatory conditions |
| :--- | :--- |
| **Level 0: Insufficient** | Any Level 1 condition is missing (state what is missing). |
| **Level 1: Framed** | Goal/purpose and outcome are clear; primary actor and core capability are identifiable; unknowns are recorded under `## Open Questions`. |
| **Level 2: Behavior defined** | All Level 1 + clear `Scope` / `Out of Scope`; main normal and key failure/alternate flows are observable; checkable `Acceptance Criteria` exist for main behavior. |
| **Level 3: Ready for design** | All Level 2 + zero unresolved **`[High]`** questions blocking architecture/interfaces/data integrity/security/primary behavior; AC cover normal, boundary, and failure cases; no material contradictions; remaining `[Medium]`/`[Low]` questions have assumptions/owners and do not block design. |

Always report in the final response (localized to the configured language): `Readiness` (`Level 0`–`3`), `Basis`, `Unmet conditions` (`none` at Level 3), `Ready for design` (`Yes` only at Level 3; else `Hold`), and up to 5 top blockers. Checking `[x]` never auto-promotes without verifying ticket consistency.

## Workflow

1. **Understand the request:** Extract goal, actors, constraints, scope, out-of-scope, and ambiguities. Check `docs/design/` only as read-only context when modifying an existing feature.
2. **Draft the ticket:** Fill the minimal template above. Separate confirmed facts from proposals/questions.
3. **Clarify high-impact blockers:** Ask concise, decision-oriented questions for anything blocking design or safety (`[High]`). Update the ticket as answers arrive.
4. **Assess Level & handoff:** Evaluate the Level 0–3 gate above. Recommend proceeding to `mk-design` (after user confirmation) only at Level 3. If the change does not affect external behavior/API/DB/state transitions, recommend skipping directly to `mk-implement`.
