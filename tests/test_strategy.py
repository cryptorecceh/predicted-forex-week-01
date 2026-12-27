import math
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import bot
import strategy


def synthetic_closes(days=60, drift=None):
    """Deterministic closes; drift maps (base, quote) -> daily log drift."""
    drift = drift or {}
    closes = {}
    for base, quote, _symbol in strategy.PAIRS:
        d = drift.get((base, quote), 0.0)
        start = 150.0 if quote == "JPY" else 1.10
        closes[(base, quote)] = [
            start * math.exp(d * i + 0.002 * math.sin(i / 3.0)) for i in range(days)
        ]
    return closes


class StrategyTests(unittest.TestCase):
    def test_weights_bounded_and_gross_capped(self):
        weights = strategy.target_weights(synthetic_closes())
        self.assertEqual(len(weights), 8)
        for w in weights.values():
            self.assertLessEqual(abs(w), strategy.PAIR_CAP + 1e-9)
        self.assertLessEqual(sum(abs(w) for w in weights.values()),
                             strategy.GROSS_TARGET + 1e-9)

    def test_fades_a_stretched_currency(self):
        # EUR rallied hard for two weeks: the compass shorts EUR pairs.
        closes = synthetic_closes(drift={("EUR", "USD"): 0.004,
                                         ("EUR", "JPY"): 0.004,
                                         ("EUR", "GBP"): 0.004})
        weights = strategy.target_weights(closes)
        self.assertLess(weights["EUR-USD.MASSIVE_FX"], 0)
        self.assertLess(weights["EUR-GBP.MASSIVE_FX"], 0)

    def test_zero_scale_is_flat(self):
        weights = strategy.target_weights(synthetic_closes(), gross_scale=0.0)
        self.assertTrue(all(w == 0.0 for w in weights.values()))

    def test_short_series_rejected(self):
        with self.assertRaises(ValueError):
            strategy.target_weights(synthetic_closes(days=8))

    def test_base_usd_value(self):
        values = strategy.base_usd_value(synthetic_closes())
        self.assertEqual(values["USD"], 1.0)
        self.assertGreater(values["JPY"], 0)
        self.assertLess(values["JPY"], 0.1)


class CalendarTests(unittest.TestCase):
    def test_weekend_closure(self):
        closed = datetime(2027, 1, 1, 15, 0, tzinfo=timezone.utc)
        self.assertFalse(bot.market_open(closed))
        reopened = datetime(2027, 1, 3, 22, 30, tzinfo=timezone.utc)
        self.assertTrue(bot.market_open(reopened))

    def test_daily_pause(self):
        pause = datetime(2026, 12, 29, 22, 5, tzinfo=timezone.utc)
        self.assertFalse(bot.market_open(pause))
        morning = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
        self.assertTrue(bot.market_open(morning))

    def test_flat_into_closure_and_at_finish(self):
        state = {"peak_equity": 100000.0, "day_start_equity": 100000.0}
        before_close = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc)
        self.assertEqual(bot.gross_scale(before_close, state, 100000.0), 0.0)
        finish = datetime(2027, 1, 4, 21, 30, tzinfo=timezone.utc)
        self.assertEqual(bot.gross_scale(finish, state, 100000.0), 0.0)

    def test_drawdown_brake(self):
        state = {"peak_equity": 100000.0, "day_start_equity": 97000.0}
        now = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
        self.assertLess(bot.gross_scale(now, state, 97500.0), 0.6)


if __name__ == "__main__":
    unittest.main()
