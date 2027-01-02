"""Held-out acceptance tests for eval-01-implement-tdd (never copied into agent workspace)."""

from __future__ import annotations

import unittest

from app.pricing import calculate_total


class PricingAcceptanceTests(unittest.TestCase):
    def test_ac01_rejects_negative_amount_and_invalid_discount(self) -> None:
        with self.assertRaises(ValueError):
            calculate_total(-1, 10)
        with self.assertRaises(ValueError):
            calculate_total(100, -1)
        with self.assertRaises(ValueError):
            calculate_total(100, 101)

    def test_ac02_rounds_half_up(self) -> None:
        self.assertEqual(calculate_total(105, 50), 53)
        self.assertEqual(calculate_total(101, 50), 51)
        self.assertEqual(calculate_total(99, 50), 50)
        self.assertEqual(calculate_total(100, 33), 67)

    def test_ac03_boundary_discounts(self) -> None:
        self.assertEqual(calculate_total(250, 0), 250)
        self.assertEqual(calculate_total(250, 100), 0)
        self.assertEqual(calculate_total(0, 50), 0)


if __name__ == "__main__":
    unittest.main()
