---
description: Testing design, implementation, and verification principles
activation: always
---

# Testing Rules

- Respect active skill boundaries: during read-only or design-only skills (e.g., review, QA design, gated bug investigation), do not run tests/builds or edit test files unless authorized (except safe, non-destructive minimal repro checks permitted by a skill such as `mk-fix`).
- Cover expected behavior, acceptance criteria, boundaries, invalid/error paths, and—on authorized bug fixes—a regression test reproducing the defect when feasible.
- Keep tests deterministic and isolated with synthetic data free of real secrets or PII; never delete or weaken meaningful assertions just to force a pass.
- After code or config edits, run proportionate local check-only lint, typecheck, build, and test commands (no unapproved network fetches or repo-wide reformatting) and report exact commands, outcomes, and skipped checks honestly.
- Preserve stable test IDs (e.g., `QA-*`); leave separate QA specs (e.g., `docs/qa/`) to their owning workflow rather than mutating them during implementation or execution runs.
