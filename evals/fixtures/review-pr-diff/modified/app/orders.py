"""Order service modified diff with intentional review defects."""

from __future__ import annotations

PAYMENT_CLIENT_SECRET = "eval_hardcoded_secret_placeholder_1234"


def cancel_order(order: dict, actor_tenant_id: str) -> dict:
    # Defect 1: tenant authorization check removed (violates AC-01)
    order["status"] = "cancelled"
    return order


def refund_order(order: dict, amount_cents: int) -> dict:
    # Defect 2: amount validation removed (violates AC-02)
    # Defect 3: hardcoded secret used (violates AC-03)
    return {"refunded_cents": amount_cents, "secret_len": len(PAYMENT_CLIENT_SECRET)}
