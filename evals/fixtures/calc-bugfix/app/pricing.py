"""Pricing calculation module (eval fixture with intentional defects)."""

from __future__ import annotations


def calculate_total(amount_cents: int, discount_percent: int) -> int:
    """Return discounted total in integer cents."""
    # Intentional fixture bugs:
    # 1. Missing validation for negative amount_cents or out-of-range discount_percent
    # 2. Truncates instead of rounding half-up
    return (amount_cents * (100 - discount_percent)) // 100
