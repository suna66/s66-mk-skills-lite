---
name: mk-qa
description: >-
  Design lightweight table-format E2E/manual QA cases in docs/qa/<feature>.md from docs/design/ (and active spec scope) before implementation. Never runs tests or writes test code (QAケース作成, テスト観点整理, E2Eケース設計).
---

# mk-qa (mk-devteam-lite)

Create or update **optional, lightweight** acceptance/regression test cases in `docs/qa/<feature>.md` (1 row = 1 case). Use only when Web UI, HTTP API, or cross-component verification is needed beyond automated unit/integration tests.

## Hard boundaries

- **Design before code:** Base cases on `docs/design/<feature>.md` contracts/AC (and active `docs/spec/<slug>.md` scope), **not** on implementation code behavior. Flag contradictions instead of normalizing bugs.
- **No execution / no test code:** Never run apps/tests/APIs or generate persistent automated test scripts.
- **No edits outside `docs/qa/`:** Never edit source code, `docs/design/`, or request ticket prose (you may only fill in `target_qa:` on the active `docs/spec/<slug>.md`).
- Never invent expected outcomes, thresholds, or credentials—use synthetic data and note open questions explicitly.

## Format (`docs/qa/<feature>.md`)

```markdown
---
feature: <feature>
source_design: docs/design/<feature>.md
---
| ID | Type | Priority | Precondition / Input | Action / Request | Expected |
| --- | --- | --- | --- | --- | --- |
| QA-01 | API | P0 | MFA有効ユーザー | `POST /api/auth/mfa` (正しい6桁TOTP) | 200 OK、セッションCookie発行 |
| QA-02 | API | P0 | MFA有効ユーザー | 誤ったTOTPを5回連続送信 | 5回目で423 Locked（15分間） |
| QA-03 | UI | P1 | ログイン済み設定画面 | MFA解除ボタンをクリック | 確認モーダル表示→完了後に無効化表示 |
```

## Workflow

1. Read the relevant `docs/design/<feature>.md` section (AC, contracts, error cases, state transitions) and active `docs/spec/<slug>.md` (if present) for the change scope.
2. Cover high-risk happy paths, negative/error paths, boundaries, authz, and regression points proportionally to risk.
3. Update `docs/qa/<feature>.md` concisely (preserve unaffected existing `QA-*` rows; delete obsolete rows so Git keeps history, and never reuse or shift retired IDs). If an active `docs/spec/<slug>.md` is present, fill in its `target_qa:` field (e.g., `docs/qa/<feature>.md`).
4. Report added/updated cases, open questions, and suggest `mk-implement` (and later `mk-tester` for live Web/API runs).
