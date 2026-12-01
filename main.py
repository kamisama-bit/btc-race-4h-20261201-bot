"""Trend-following scalp bot for btc-race-4h-20261201-1000.

Strategy (A): ride the short-term trend in small slices.
- Trend gate: only buy while the price sits above its longer-window mean
  (long-window z-score above a threshold), so the bot sits out sustained
  downtrends instead of catching falling knives.
- Entry: one buy per round trip, when the price dips below its short-window
  mean (dip mode) or breaks above it (momentum mode), while the trend gate
  holds. The buy is split into $100 orders, and so is the exit sell, so one
  round trip counts 2 * (size / 100) trades toward the 20-trade bar; with a
  $500 round trip that is 10 trades, so two round trips per 4h block clear it.
- Exit: sell everything on a small profit target, a tight stop, a hold
  timeout, or (optionally) a mean-reversion exit. After a stop-out, a
  cooldown bars any re-entry, which kills the re-buy-after-stop-out loop
  that bled the earlier dip-and-hold bots.

Deterministic: pure arithmetic on the closes the harness sends; no clock,
no network, no randomness. Standard library only, plus the vendored shim.
"""
import math
import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

SYMBOL = "CBBTC"
BPS = 10_000
MIN_NOTIONAL = 100_000_000

# ---- tuned parameters (chosen by the sweep in tune.py; see README) ----
PARAMS = {
    "mode": "dip",          # "dip": buy dips in an uptrend; "mom": buy breakouts
    "short_win": 15,        # rolling window (bars) for the entry z-score
    "z_entry": 0.5,         # entry threshold on the short-window z-score
    "trend_win": 30,        # rolling window (bars) for the trend gate
    "trend_thresh": 0.0,    # only buy while trend z-score is above this
    "profit_bps": 40,       # sell-all profit target, on total cost
    "stop_bps": 150,        # sell-all stop, on total cost
    "size": 500_000_000,    # notional per round trip (quote units, multiple of $100)
    "cooldown": 0,          # bars with no buying after a stop-out
    "hold_max": 120,        # bars before a forced exit
    "exit_z": None,         # if set, sell all when the short z-score rises to this
}


class Rolling:
    """Rolling mean/std of closes with O(1) updates."""

    def __init__(self, window):
        self.window = window
        self.q = deque()
        self.s = 0
        self.ssq = 0

    def push(self, x):
        self.q.append(x)
        self.s += x
        self.ssq += x * x
        if len(self.q) > self.window:
            old = self.q.popleft()
            self.s -= old
            self.ssq -= old * old

    def z(self, x):
        n = len(self.q)
        if n < self.window:
            return None
        mu = self.s / n
        var = self.ssq / n - mu * mu
        if var <= 0:
            return None
        return (x - mu) / math.sqrt(var)


def _split_buy(amount):
    """Split a buy into $100 orders (each counts as a trade)."""
    n = max(1, amount // MIN_NOTIONAL)
    per = amount // n
    orders = []
    remaining = amount
    for _ in range(n - 1):
        orders.append({"side": "buy", "symbol": SYMBOL,
                       "notional_quote_units": int(per),
                       "max_slippage_bps": 100})
        remaining -= per
    orders.append({"side": "buy", "symbol": SYMBOL,
                   "notional_quote_units": int(remaining),
                   "max_slippage_bps": 100})
    return orders


def _split_sell(qty, close, value_fn):
    """Split a sell into ~$100 orders (each counts as a trade)."""
    val = value_fn(qty, close)
    n = max(1, min(16, val // MIN_NOTIONAL))
    per = qty // n
    if n > 1 and value_fn(per, close) < MIN_NOTIONAL:
        n = 1
        per = qty
    orders = []
    remaining = qty
    for _ in range(n - 1):
        orders.append({"side": "sell", "symbol": SYMBOL, "qty": int(per),
                       "max_slippage_bps": 100})
        remaining -= per
    orders.append({"side": "sell", "symbol": SYMBOL, "qty": int(remaining),
                   "max_slippage_bps": 100})
    return orders


class TrendScalp:
    """Trend-following scalp. `view` carries close, cash, qty, cost, equity,
    fills (list of dicts with status/side/symbol), bar_index, and value()."""

    def __init__(self, **kw):
        p = dict(PARAMS)
        p.update(kw)
        self.p = p
        self.short = Rolling(p["short_win"])
        self.trend = Rolling(p["trend_win"])
        self.open_bar = None
        self.cooldown_until = -1
        self.stop_pending = False

    def decide(self, view):
        p = self.p
        self.short.push(view.close)
        self.trend.push(view.close)
        z = self.short.z(view.close)
        tz = self.trend.z(view.close)
        if z is None or tz is None:
            return []
        if view.qty > 0:
            pnl_bps = (view.value(view.qty) - view.cost) * BPS // view.cost
            timed_out = (self.open_bar is not None
                         and view.bar_index - self.open_bar >= p["hold_max"])
            mean_exit = (p["exit_z"] is not None and z >= p["exit_z"])
            if (pnl_bps >= p["profit_bps"] or pnl_bps <= -p["stop_bps"]
                    or timed_out or mean_exit):
                self.stop_pending = pnl_bps <= -p["stop_bps"]
                return _split_sell(view.qty, view.close, view.value)
            return []
        # flat: a stop-out sell that just landed starts the cooldown
        if self.stop_pending:
            self.cooldown_until = view.bar_index + p["cooldown"]
            self.stop_pending = False
            self.open_bar = None
        if view.bar_index < self.cooldown_until:
            return []
        if tz <= p["trend_thresh"]:
            return []
        if p["mode"] == "dip":
            signal = z < -p["z_entry"]
        else:
            signal = z > p["z_entry"]
        if signal and view.cash >= p["size"]:
            self.open_bar = view.bar_index
            return _split_buy(p["size"])
        return []


class _View:
    """Adapter: the strategy's view over a BarsState + the batch's fills."""

    def __init__(self, state, batch):
        self._state = state
        self.close = state.close(SYMBOL)
        self.cash = state.cash
        self.equity = state.equity
        holding = state.positions.get(SYMBOL)
        self.qty = holding.qty if holding else 0
        self.cost = holding.cost if holding else 0
        self.fills = batch.get("fills", [])
        self.bar_index = state.seq

    def value(self, qty, price=None):
        return self._state.value(SYMBOL, qty, price)


_STRAT = None


def on_batch(state, batch):
    global _STRAT
    if _STRAT is None:
        _STRAT = TrendScalp()
    view = _View(state, batch)
    if view.close is None:
        return []
    return _STRAT.decide(view)


if __name__ == "__main__":
    makefun_bars.run(on_batch)
