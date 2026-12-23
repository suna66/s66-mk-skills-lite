---
name: mk-tester
description: >-
  Execute existing docs/qa/<feature>.md cases against live Web UI or HTTP APIs, isolating detailed logs/screenshots in gitignored .runner/ and outputting only a concise summary in chat or PR comment (Web/APIテスト実行, E2E動作確認, QA実行).
---

# mk-tester (mk-devteam-lite)

Execute existing `docs/qa/<feature>.md` cases in the current session. **Do not create `docs/qa/executions/` files or persistent automated test suites.**

## Boundaries & safety gate

- **Read-only toward project artifacts:** Never edit source code, automated tests, `docs/design/`, `docs/spec/`, or `docs/qa/<feature>.md`.
- **Allowed writes only:** Ephemeral details/logs/screenshots/one-run scripts inside `.runner/<run-id>/` (UTC timestamp, e.g., `20261222T094500Z`). If `.runner/` is missing from `.gitignore`, ask before appending `/.runner/` (do not leave unignored artifacts behind).
- **Safety gate:** Ordinary checks on an explicitly authorized disposable test environment may proceed. Require **explicit approval** before targeting production/unknown environments, running destructive/costly actions, sending external notifications, or affecting real users.
- **Secrets & honesty:** Redact tokens, cookies, credentials, and PII from logs, URLs, and screenshots. Never claim a case ran without observing the actual response/UI. Do not diagnose root causes or fix bugs—report evidence for `mk-fix` or `mk-qa`.

## Verdicts

- `PASS`: executed; all observable expectations met.
- `FAIL`: executed; expected result demonstrably differed.
- `BLOCKED`: could not run due to environment, prerequisites, permissions, or missing tools.
- `SKIPPED`: explicitly excluded with reason.
- `INCONCLUSIVE`: executed, but evidence or expectation was insufficient to judge.

## Workflow

1. **Resolve scope & target:** Read target `docs/qa/<feature>.md` rows and confirm base URL, auth approach, test data, allowed side effects, and cleanup (`AGENTS.md` / user input). Missing blocking details → `BLOCKED`.
2. **Verify `.gitignore`:** Ensure `.runner/` is ignored before saving local evidence.
3. **Execute:** Use approved browser/Playwright tool for UI cases or HTTP client / safe single-use `curl` for API cases. Keep retries bounded; never auto-retry non-idempotent requests.
4. **Cleanup & report:** Run approved cleanup and output a concise summary in chat / PR comment following the configured language (default: English), including counts, `FAIL`/`BLOCKED` details with `.runner/<run-id>/` pointers, limitations, and suggested `mk-fix` / `mk-qa` follow-ups.
