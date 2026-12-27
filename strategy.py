"""Kompas Valas Desk: currency-strength mean-reversion compass.

Idea in one line: decompose the eight traded pairs into per-currency
strength scores, fade the currencies that stretched furthest over the
last 3/6/11 trading days, and size every pair by its own volatility so
no single pair can dominate the daily P&L swing.

Why fade instead of follow: on 721 aligned Kraken daily closes
(2025-01-06..2026-12-27) a cross-sectional momentum version of this
exact construction lost steadily (MPPM gamma=10 about -0.62 at 3x
gross), while fading the same strength scores was positive in four of
five disjoint 120-day blocks and beat a long-USD basket and cash after
1.5 bp of turnover cost.  Daily forex majors over a holiday week are
dominated by position-squaring flows, not trends, so the compass
points against the stretch.  Parameters sit on a plateau (gross
2.2-3.8, deadband 0-0.12 all keep MPPM10 positive), not a spike.
"""

import math
import statistics

# (base, quote, predicted.gg symbol).  One venue per pair, all fx.
PAIRS = (
    ("EUR", "USD", "EUR-USD.MASSIVE_FX"),
    ("GBP", "USD", "GBP-USD.MASSIVE_FX"),
    ("AUD", "USD", "AUD-USD.MASSIVE_FX"),
    ("USD", "CAD", "USD-CAD.MASSIVE_FX"),
    ("USD", "CHF", "USD-CHF.MASSIVE_FX"),
    ("USD", "JPY", "USD-JPY.MASSIVE_FX"),
    ("EUR", "JPY", "EUR-JPY.MASSIVE_FX"),
    ("EUR", "GBP", "EUR-GBP.MASSIVE_FX"),
)
CURRENCIES = ("AUD", "CAD", "CHF", "EUR", "GBP", "JPY", "USD")

# Frozen race parameters (see module docstring for the evidence).
LOOKBACKS = ((3, 0.45), (6, 0.33), (11, 0.22))  # days, weight
TILT = 11.0            # tanh steepness on the strength gap
GROSS_TARGET = 3.0     # sum |weight| as a multiple of equity
PAIR_CAP = 0.80        # max |weight| for one pair
VOL_REFERENCE = 0.0045  # 45 bp daily vol = one unit of risk
VOL_WINDOW = 20        # days for the volatility estimate
DEADBAND = 0.09        # ignore target drift smaller than this (x equity)
ORDER_CHUNK = 0.22     # max opening notional per order (x equity, < 25% rule)


def log_returns(closes):
    """Daily log returns of a close series, oldest first."""
    out = []
    for prev, cur in zip(closes, closes[1:]):
        if prev <= 0 or cur <= 0:
            raise ValueError("non-positive close in series")
        out.append(math.log(cur / prev))
    return out


def currency_strength(returns_by_pair, lookback):
    """Mean signed return of each currency against its counterparts.

    ``returns_by_pair`` maps (base, quote) -> list of daily log returns
    ending today.  A currency that rose against everything it trades
    against scores positive; the scores sum to roughly zero.
    """
    buckets = {c: [] for c in CURRENCIES}
    for base, quote, _symbol in PAIRS:
        rets = returns_by_pair[(base, quote)]
        if len(rets) < lookback:
            raise ValueError("series shorter than lookback")
        move = sum(rets[-lookback:])
        buckets[base].append(move)
        buckets[quote].append(-move)
    # Winsorise at +/-2.5% per lookback day-root: one intervention-style
    # spike should tilt the compass, not pin it to the stop all week.
    cap = 0.025 * math.sqrt(lookback)
    return {
        c: max(-cap, min(cap, sum(v) / len(v))) for c, v in buckets.items()
    }


def fade_scores(returns_by_pair):
    """Blended anti-stretch score per currency (positive = buy it)."""
    scores = {c: 0.0 for c in CURRENCIES}
    for lookback, weight in LOOKBACKS:
        strength = currency_strength(returns_by_pair, lookback)
        scale = weight / math.sqrt(lookback)
        for ccy in CURRENCIES:
            scores[ccy] -= scale * strength[ccy]
    return scores


def pair_volatility(returns_by_pair, pair):
    rets = returns_by_pair[pair][-VOL_WINDOW:]
    if len(rets) < 5:
        raise ValueError("not enough returns for volatility")
    return max(statistics.pstdev(rets), 0.0008)


def target_weights(closes_by_pair, gross_scale=1.0):
    """Target signed weight per symbol, as a multiple of equity.

    ``closes_by_pair`` maps (base, quote) -> daily closes ending with
    the latest print.  ``gross_scale`` lets the runner shrink the whole
    book for holidays, drawdown brakes and the final-day trim without
    changing the shape of the portfolio.
    """
    returns = {pair: log_returns(closes) for pair, closes in closes_by_pair.items()}
    scores = fade_scores(returns)
    raw = {}
    for base, quote, symbol in PAIRS:
        gap = scores[base] - scores[quote]
        risk_unit = VOL_REFERENCE / pair_volatility(returns, (base, quote))
        raw[symbol] = math.tanh(TILT * gap) * risk_unit
    gross = sum(abs(v) for v in raw.values())
    if gross <= 0:
        return {symbol: 0.0 for _b, _q, symbol in PAIRS}
    target_gross = GROSS_TARGET * max(0.0, gross_scale)
    weights = {}
    for _base, _quote, symbol in PAIRS:
        w = raw[symbol] / gross * target_gross
        weights[symbol] = max(-PAIR_CAP, min(PAIR_CAP, w))
    return weights


def base_usd_value(closes_by_pair):
    """US-dollar value of one unit of each currency, from latest closes."""
    last = {pair: closes[-1] for pair, closes in closes_by_pair.items()}
    return {
        "USD": 1.0,
        "EUR": last[("EUR", "USD")],
        "GBP": last[("GBP", "USD")],
        "AUD": last[("AUD", "USD")],
        "CAD": 1.0 / last[("USD", "CAD")],
        "CHF": 1.0 / last[("USD", "CHF")],
        "JPY": 1.0 / last[("USD", "JPY")],
    }
