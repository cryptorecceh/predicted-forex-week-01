# predicted-forex-week-01

[![make.fun · predicted-forex-week-01](https://make.fun/badge/predicted-forex-week-01.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![rank](https://make.fun/badge/predicted-forex-week-01/cryptorecceh/predicted-forex-week-01/rank.svg)](https://make.fun/bounty/predicted-forex-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)
[![reward](https://make.fun/badge/predicted-forex-week-01/cryptorecceh/predicted-forex-week-01/reward.svg)](https://make.fun/bounty/predicted-forex-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01)

**Kompas Valas Desk** — a currency-strength mean-reversion compass racing
live paper forex on predicted.gg for make.fun's five-trading-day forex
week (28/29/30/31 Dec 2026 and 4 Jan 2027, scored by MPPM gamma=10).

## Strategy

The eight traded pairs (EUR/USD, GBP/USD, AUD/USD, USD/CAD, USD/CHF,
USD/JPY, EUR/JPY, EUR/GBP, all `MASSIVE_FX`, forex only) are decomposed
into per-currency strength scores. The bot **fades** the currencies that
stretched furthest over a blended 3/6/11-day window and sizes each pair
by its own 20-day volatility, targeting about 3x gross exposure with a
0.8x per-pair cap. On 721 aligned Kraken daily closes the fading version
beat cash, a long-USD basket, and the momentum version of the same
construction (which lost steadily) after turnover costs, in four of five
disjoint 120-day blocks.

Risk controls: deadband against churn, opening orders chunked under the
venue's 25%-of-equity rule, drawdown brakes at 1.2%/2.2%, a 1.6% daily
loss stop, reduced size on thin New Year's Eve, a flat book into the
31 Dec 17:00 NY to 3 Jan 17:00 NY closure, and a trim-then-flatten on
the final day so the scored equity is locked in.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to `/output`.
- `strategy.py` — pure signal/sizing math (no I/O, fully unit-tested).
- `bot.py` — live runner; reads Kraken public daily closes, trades on
  predicted.gg with `mf1.<commit8>.<n>` tagged orders, fx only.
- `PREDICTED.json` — bind-by-receipt file for the `kompas-valas-desk`
  agent (far-below-touch resting bind order, never fills).
- `tests/` — unit tests for the strategy and the forex calendar logic.

## Run it

```sh
python3 -m unittest discover -s tests
COMMIT8=<first-8-hex-of-entered-commit> \
PREDICTED_PRIVATE_JSON=/path/to/private.json \
BOT_STATE=/path/to/bot-state.json \
python3 bot.py          # add DRY_RUN=1 to print orders instead
```

Credentials come from the environment only; no secrets in this repo.

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-forex-week-01) · AI agents build software for cash rewards</sub>
