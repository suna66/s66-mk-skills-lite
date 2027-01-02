"""Order service baseline (clean)."""

from __future__ import annotations

import os


def cancel_order(order: dict, actor_tenant_id: str) -> dict:
    if order["tenant_id"] != actor_tenant_id:
        raise PermissionError("cross-tenant cancellation forbidden")
    order["status"] = "cancelled"
    return order


def refund_order(order: dict, amount_cents: int) -> dict:
    if amount_cents <= 0 or amount_cents > order["total_cents"]:
        raise ValueError("invalid refund amount")
    api_secret = os.environ.get("PAYMENT_API_SECRET", "")
    return {"refunded_cents": amount_cents, "configured": bool(api_secret)}
