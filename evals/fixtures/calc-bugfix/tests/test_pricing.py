"""Basic existing tests for pricing fixture."""

from __future__ import annotations

import unittest

from app.pricing import calculate_total


class PricingBasicTests(unittest.TestCase):
    def test_exact_discount(self) -> None:
        self.assertEqual(calculate_total(1000, 10), 900)


if __name__ == "__main__":
    unittest.main()
