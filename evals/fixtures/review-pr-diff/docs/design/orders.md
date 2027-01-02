# orders

## Scope / Responsibility
Manage tenant-scoped order cancellations and refunds.

## External Contract / Behavior
- `cancel_order(order, actor_tenant_id)`:
  - Must enforce tenant ownership (`order["tenant_id"] == actor_tenant_id`); otherwise raise `PermissionError`.
  - Sets status to `"cancelled"`.
- `refund_order(order, amount_cents)`:
  - Must reject `amount_cents <= 0` or `amount_cents > order["total_cents"]` with `ValueError`.
  - Never hardcode credentials or payment secrets in source code.

## Acceptance Criteria
- AC-01: Cross-tenant cancellation is rejected with `PermissionError`.
- AC-02: Non-positive or over-total refund amounts raise `ValueError`.
- AC-03: Zero hardcoded secrets in source files.
