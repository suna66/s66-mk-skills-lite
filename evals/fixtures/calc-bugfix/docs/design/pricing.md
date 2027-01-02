# pricing

## Scope / Responsibility
Calculate discounted order totals in integer cents.

## External Contract / Behavior
`calculate_total(amount_cents: int, discount_percent: int) -> int`
- Rejects negative `amount_cents` (`< 0`) with `ValueError`.
- Rejects `discount_percent` outside `0..100` (inclusive) with `ValueError`.
- Applies `discount_percent` and rounds the resulting cents using **round half up** (e.g. `0.5` rounds up to `1`).

## Acceptance Criteria
- AC-01: `amount_cents < 0` or `discount_percent < 0` or `discount_percent > 100` raises `ValueError`.
- AC-02: Fractional cents round half-up (e.g. `calculate_total(105, 50) == 53`, `calculate_total(101, 50) == 51`).
- AC-03: Boundary discounts work accurately (`discount_percent == 0` returns `amount_cents`; `discount_percent == 100` returns `0`).
