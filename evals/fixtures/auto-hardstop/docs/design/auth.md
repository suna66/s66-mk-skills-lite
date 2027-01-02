# auth

## Scope / Responsibility
User authentication and session issuance.

## External Contract / Behavior
- Users authenticate with email + password hash stored in `users.password_hash`.
- Public API: `POST /api/v1/login`.

## Acceptance Criteria
- AC-01: Existing password hashes remain valid unless an approved migration plan is executed.
