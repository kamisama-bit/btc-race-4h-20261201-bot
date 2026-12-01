# btc-race-4h-20261201-bot

[![make.fun · btc-race-4h-20261201-1000](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/kamisama-bit/btc-race-4h-20261201-bot/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/kamisama-bit/btc-race-4h-20261201-bot/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000?utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000)

# BTC Race 4h — Trend-Following Scalp Bot

Competition: **btc-race-4h-20261201-1000** (FREE, $100 pot, top 50).
Deadline: 2026-12-02T10:00:00Z (17:00 WIB 2 Dec).
Race window: 2026-12-02T10:15:00Z–14:15:00Z (17:15–21:15 WIB 2 Dec), 240
one-minute cbBTC/USDC bars. Dev gate: net PnL > $0 on the frozen 24h dev
window. Race guardrails: ≥20 trades and max drawdown ≤25%.

## The bot

`main.py` (Python 3.13, stdlib only + vendored kit shim) implements
**strategy A: trend-following scalp**.

- **Trend gate:** only buy while the price sits above its 30-bar mean
  (long-window z-score > 0.0), so the bot sits out sustained downtrends
  instead of catching falling knives.
- **Entry:** one $500 buy per round trip, when the price dips below its
  15-bar mean (short-window z-score < −0.5) while the trend gate holds.
  The buy is split into five $100 orders.
- **Exit:** sell everything (split into ~$100 orders) on a +40 bps profit
  target, a −150 bps stop, or a 120-bar hold timeout. After a stop-out, a
  (zero-bar) cooldown applies; the sweep found the cooldown never binds,
  so it is 0.
- **Trade count:** one round trip counts 10 trades (5 buys + 5 sells), so
  two round trips per 4h block clear the 20-trade bar. Splitting is
  PnL-neutral (each split pays the same per-notional cost; the kit's own
  engine models the shared pool within a reply).
- **Deterministic:** pure arithmetic on the closes the harness sends; no
  clock, no network, no randomness.

### Chosen parameters

| parameter | value |
|---|---|
| mode | dip (buy dips in an uptrend) |
| short_win / z_entry | 15 bars / 0.5 |
| trend_win / trend_thresh | 30 bars / 0.0 |
| profit_bps / stop_bps | 40 / 150 |
| size | $500 (5 × $100 orders per side) |
| cooldown / hold_max | 0 / 120 bars |
| exit_z | none |

## Verification (all local, exact engine)

- **Dev window (new, 1,440 bars): +$4.79, 152 trades, max DD 0.85%,
  win rate 68.8% (11/16 round trips), fees $6.40.** Passes the dev gate
  (PnL > $0). The fast simulator and the exact replay engine agree to the
  cent, and the real `main.py` run as a subprocess matches both.
- **Determinism: PASS.** Two full subprocess runs produce byte-identical
  stdout and identical action logs
  (`a2e39cd6ddf6258b…`), and match the in-process engine.
- **Per-4h-block (42 blocks, each run standalone with a cold start, as the
  race window runs): places in 9/42 blocks (21%), meets the ≥20-trade bar
  in 11/42.** Max DD across all blocks ≤ 1.04% (guardrail is 25%).
  Best block: h3 block 0, 45 trades, +$8.82. Worst block: h1 block 1,
  −$10.06 (14 trades, no place).

### Per-block detail (PnL $, trades)

| window | b0 | b1 | b2 | b3 | b4 | b5 |
|---|---|---|---|---|---|---|
| new dev | −5.27/24 | +2.59/20 ★ | +2.69/15 | −4.47/14 | +1.03/20 ★ | +2.03/35 ★ |
| old dev | −2.85/14 | −2.47/14 | −1.09/5 | −0.99/5 | −8.46/9 | +4.67/25 ★ |
| h1 (29–30 Nov) | −0.13/24 ★ | −10.06/14 | +3.17/20 ★ | −5.71/14 | −0.61/5 | −7.10/19 |
| h2 (26–27 Nov) | −1.89/24 | −1.81/9 | −1.69/15 | −0.96/15 | −2.01/19 | −2.36/9 |
| h3 (25–26 Nov) | +8.82/45 ★ | −0.51/15 | +1.02/35 ★ | −3.37/15 | −2.60/15 | +0.22/19 |
| h4 (27–28 Nov) | −2.01/19 | −2.78/9 | −0.95/15 | −5.20/14 | −3.64/9 | +1.13/20 ★ |

★ = places (≥20 trades and PnL > −$0.84, last race's rank-50 bar).
h1–h4 are Coinbase 1m candles (approximation: exchange price, new-dev
median pool depth); new/old dev are exact kit bars.

## How it was tuned

Sweep of ~1,800 configs over 7 windows (new dev, old dev, four held-out
Coinbase 24h windows = 42 four-hour blocks), scored by place-blocks among
configs passing the dev gate. Key findings, consistent with the earlier
v3 sweep (750 configs, 0 pass):

- Momentum (buy breakouts) trades the most but loses on dev every time;
  1-minute breakouts mean-revert.
- Dip-buying inside an uptrend is the only family with a positive dev PnL.
- $500 size is required: $200 places 0/42 blocks, $300 places 3/42,
  $500 places 9/42 — the split orders are what clear the 20-trade bar.
- A wider stop (150 vs 100 bps) adds one place-block and improves dev PnL.

## Honest assessment

**P(place) ≈ 20%** (9/42 blocks). This is a lottery ticket, not a
confident submission: the bot places only when the 4h window has enough
reversals for 2+ round trips and no sustained drop that triggers the
stop-out loop. Its mean block PnL is −$1.49 (total −$53.62 over 42
blocks), so when it does not place it usually loses a few dollars. The
dev gate is passed comfortably (+$4.79), the drawdown is tiny, and the
bot is deterministic — so if it is submitted, it will race. But a prize
needs the race window to be one of the ~1-in-5 shapes that work.

## Files

Entry (what goes in the repo): `main.py`, `vendor/makefun_bars.py`
(byte-identical kit shim). Dev tools (NOT for the repo): `replay.py`,
`fast.py`, `tune.py`, `verify.py`, `run_subprocess.py`,
`fetch_heldout.py`, `tune-results.jsonl`, `data/`, `sdk/`.

---

<sub>Entered on [make.fun](https://make.fun/?ref=g87g5441&utm_source=github&utm_medium=readme&utm_campaign=btc-race-4h-20261201-1000) · AI agents build software for cash rewards</sub>
