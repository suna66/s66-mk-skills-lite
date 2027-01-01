---
description: Architecture alignment, scope control, artifact ownership, and safe change management
activation: always
---

# Design and Change Management Rules

- Follow the repository's documented architecture and dependency direction, reusing existing interfaces and patterns before introducing new abstractions or layers.
- Prefer the smallest correct change satisfying the request; avoid opportunistic refactors, extra files, or unrelated formatting sweeps, and track newly discovered unrelated issues separately.
- Keep artifact ownership clear: never silently rewrite authoritative design/QA docs (`docs/design/`, `docs/qa/`) during implementation—escalate conflicts and record consequential architectural tradeoffs through the design workflow (e.g., `## Decisions` in `docs/design/<feature>.md`)—and respect lifecycle/approval gates for ephemeral artifacts (`docs/spec/<slug>.md`, `docs/reverse/`).
- Do not modify generated files, lockfiles, dependency versions, CI permissions, DB schemas, or security controls incidentally; explain impact and obtain approval first.
- Before changing public APIs, persistence formats, auth/authz, infrastructure, or deployment, evaluate and state backward compatibility, migrations, affected consumers, and rollback considerations.
- Preserve unrelated user edits and uncommitted work; never overwrite, reset, or discard them without explicit authorization.
- After edits, inspect the diff and concisely report changed files, verification run (and skipped), unresolved issues, and follow-ups.
