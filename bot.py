"""Live runner for Kompas Valas Desk on predicted.gg (paper, fx only).

Runs outside the make.fun sandbox on the entrant's own machine, once
per scheduler tick.  Each tick it:

1. reads daily closes for the eight pairs from Kraken's public API,
2. computes target weights with strategy.target_weights,
3. reads equity and open positions from predicted.gg,
4. sends at most one market order per pair toward the target, tagged
   client_order_id mf1.<commit8>.<n>, opening chunks capped below the
   venue's 25%-of-equity single-order rule, and
5. respects the forex calendar: the daily 16:55-17:15 New York pause,
   the New Year / weekend closure (31 Dec 17:00 to 3 Jan 17:00 NY),
   a flat book into that closure, and a trim then flatten on the
   final trading day so the scored equity is locked in, not gambled.

Credentials come from the environment only (PREDICTED_API_KEY, or
PREDICTED_PRIVATE_JSON pointing at a local file with an api_key field).
Nothing secret is in this repository.  Set DRY_RUN=1 to print the
orders instead of sending them.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

from strategy import DEADBAND, ORDER_CHUNK, PAIRS, base_usd_value, target_weights

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
KRAKEN = "https://api.kraken.com/0/public/OHLC"
STATE_PATH = os.environ.get("BOT_STATE", "bot-state.json")
DRY_RUN = os.environ.get("DRY_RUN") == "1"

# Race calendar, UTC (New York is EST = UTC-5 all race week).
WEEKEND_CLOSE = datetime(2026, 12, 31, 22, 0, tzinfo=timezone.utc)   # 17:00 NY
WEEKEND_OPEN = datetime(2027, 1, 3, 22, 0, tzinfo=timezone.utc)      # 17:00 NY
FLATTEN_BEFORE_CLOSE = datetime(2026, 12, 31, 20, 30, tzinfo=timezone.utc)
FINAL_TRIM = datetime(2027, 1, 4, 19, 0, tzinfo=timezone.utc)        # 14:00 NY
FINAL_FLATTEN = datetime(2027, 1, 4, 21, 15, tzinfo=timezone.utc)    # 16:15 NY
RACE_END = datetime(2027, 1, 4, 22, 0, tzinfo=timezone.utc)          # 17:00 NY


def http_json(url, api_key=None, payload=None):
    headers = {"Accept": "application/json", "User-Agent": "kompas-valas-desk/1.0"}
    data = None
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode())


def api_key():
    key = os.environ.get("PREDICTED_API_KEY")
    if key:
        return key
    path = os.environ.get("PREDICTED_PRIVATE_JSON")
    if path:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)["api_key"]
    raise SystemExit("set PREDICTED_API_KEY or PREDICTED_PRIVATE_JSON")


def load_state():
    try:
        with open(STATE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"counter": 0, "peak_equity": 0.0, "day": "", "day_start_equity": 0.0}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=1)
    os.replace(tmp, STATE_PATH)


def fetch_closes():
    """Daily closes per (base, quote) from Kraken, oldest first."""
    closes = {}
    for base, quote, _symbol in PAIRS:
        pair = base + quote
        _status, doc = http_json(f"{KRAKEN}?pair={pair}&interval=1440")
        result = doc.get("result") or {}
        rows = next((v for k, v in result.items() if k != "last"), None)
        if not rows or len(rows) < 30:
            raise SystemExit(f"Kraken returned no usable history for {pair}")
        closes[(base, quote)] = [float(r[4]) for r in rows]
        time.sleep(0.4)  # stay polite with the public endpoint
    return closes


def market_open(now):
    """False during the daily pause and the New Year/weekend closure."""
    if WEEKEND_CLOSE <= now < WEEKEND_OPEN:
        return False
    minute = now.hour * 60 + now.minute
    if 21 * 60 + 55 <= minute < 22 * 60 + 15:
        return False  # daily rollover pause, 16:55-17:15 New York
    return True


def gross_scale(now, state, equity):
    """Book-size multiplier from the calendar and drawdown brakes."""
    if now >= FINAL_FLATTEN or FLATTEN_BEFORE_CLOSE <= now < WEEKEND_OPEN:
        return 0.0  # flat into the closure and at the scored finish
    scale = 1.0
    if now.date().isoformat() == "2026-12-31":
        scale *= 0.65  # thin New Year's Eve book, gap risk priced in
    if now >= FINAL_TRIM:
        scale *= 0.35  # lock in most of the final day's result early
    peak = max(state.get("peak_equity", 0.0), equity)
    drawdown = 1.0 - equity / peak if peak > 0 else 0.0
    if drawdown > 0.022:
        scale *= 0.30
    elif drawdown > 0.012:
        scale *= 0.55
    day_start = state.get("day_start_equity", 0.0)
    if day_start > 0 and equity < day_start * 0.984:
        scale = 0.0  # daily loss brake: sit out the rest of the day
    return scale


def main():
    now = datetime.now(timezone.utc)
    commit8 = os.environ.get("COMMIT8", "")
    if not DRY_RUN and len(commit8) != 8:
        raise SystemExit("COMMIT8 (first 8 hex of the entered commit) is required")
    if now >= RACE_END:
        print("race over; nothing to do")
        return
    if not market_open(now):
        print(f"{now.isoformat()} market closed (pause or holiday); no orders")
        return

    key = api_key()
    state = load_state()
    _s, account = http_json(API + "/v1/account", key)
    equity = float(account["equity"])
    _s, positions_doc = http_json(API + "/v1/positions", key)
    positions = {p["symbol"]: float(p["qty"]) for p in positions_doc.get("items", [])}

    today = now.date().isoformat()
    if state.get("day") != today:
        state["day"] = today
        state["day_start_equity"] = equity
    state["peak_equity"] = max(state.get("peak_equity", 0.0), equity)

    closes = fetch_closes()
    scale = gross_scale(now, state, equity)
    targets = target_weights(closes, gross_scale=scale)
    usd_value = base_usd_value(closes)
    print(f"{now.isoformat()} equity={equity:.2f} scale={scale:.2f} dry={DRY_RUN}")
    ranked = sorted(targets.items(), key=lambda kv: -abs(kv[1]))
    print("  targets: " + " ".join(f"{s.split('.')[0]}={w:+.2f}x" for s, w in ranked))

    sent = 0
    for base, quote, symbol in PAIRS:
        target_usd = targets[symbol] * equity
        held_qty = positions.get(symbol, 0.0)
        held_usd = held_qty * usd_value[base]
        delta_usd = target_usd - held_usd
        if abs(delta_usd) < DEADBAND * equity and scale > 0:
            print(f"  {symbol:20s} hold  target={targets[symbol]:+.3f}x drift small")
            continue
        if abs(delta_usd) < 250:  # dust; not worth the spread
            continue
        # Opening/add chunks stay under the 25%-of-equity order rule;
        # reducing or closing may go in one order.
        opening = held_usd == 0 or (delta_usd > 0) == (held_usd > 0)
        if opening and abs(delta_usd) > ORDER_CHUNK * equity:
            delta_usd = ORDER_CHUNK * equity if delta_usd > 0 else -ORDER_CHUNK * equity
        # MASSIVE_FX lists qty_increment 1: whole base-currency units
        # only (a fractional qty is refused with HTTP 422).
        qty = max(1, round(abs(delta_usd) / usd_value[base]))
        side = "buy" if delta_usd > 0 else "sell"
        state["counter"] = int(state.get("counter", 0)) + 1
        tag = f"mf1.{commit8 or 'dryrun00'}.{state['counter']}"
        order = {
            "client_order_id": tag,
            "symbol": symbol,
            "asset_class": "fx",
            "side": side,
            "type": "market",
            "time_in_force": "day",
            "qty": str(qty),
        }
        print(f"  {symbol:20s} {side:4s} qty={qty:.2f} (~${abs(delta_usd):,.0f}) "
              f"target={targets[symbol]:+.3f}x tag={tag}")
        if DRY_RUN:
            continue
        save_state(state)  # persist the counter before sending (idempotency)
        try:
            status, doc = http_json(API + "/v1/orders", key, order)
            placed = doc.get("order", {})
            print(f"    -> HTTP {status} status={placed.get('status')} "
                  f"filled={placed.get('filled_qty')}")
            sent += 1
        except Exception as exc:  # never retry blind in the same tick
            detail = ""
            body = getattr(exc, "read", None)
            if body is not None:
                try:
                    detail = " " + body().decode()[:200]
                except Exception:
                    pass
            print(f"    -> order failed, will re-check next tick: {exc}{detail}")
    save_state(state)
    print(f"done: {sent} order(s) sent, counter={state['counter']}")


if __name__ == "__main__":
    sys.exit(main())
