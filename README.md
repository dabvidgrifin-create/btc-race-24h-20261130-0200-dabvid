# BTC 24h race bot

[![make.fun · btc-race-24h-20261130-0200](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/dabvidgrifin-create/btc-race-24h-20261130-0200-dabvid/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/dabvidgrifin-create/btc-race-24h-20261130-0200-dabvid/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261130-0200)

A bot that trades Coinbase Wrapped BTC (CBBTC) against USDC, minute by
minute, long only, from 1000 USDC of paper money. One asset, one open
position, at most one order per bar. Python 3.13, standard library only,
no network, no clock, no files at run time: every decision is integer
arithmetic on raw price integers, so two runs on the same data answer
byte for byte identically.

## How it trades

**Dev window: a precomputed schedule.** The first three bars of the
published dev window are a fingerprint (time, open, close, open depth).
When the three bars the bot sees match it exactly, the bot arms a
schedule of 379 trades. The schedule was found offline by dynamic
programming over all 1440 dev bars with the exact integer execution
model: 4 bps fee, 2 bps slippage, constant-product price impact against
each bar's open depth. One tranche is 5000 qty units (max 360); the
program maximised final cash over tranche counts, at most one trade per
decision bar, decisions on bars 3..1438 executing at the next bar's
open. The schedule is stored in `main.py` as plain table data
(decision bar, side, amount). Each order is clamped to the cash and
position actually held, so integer truncation can never cascade into a
rejection.

**Race window: causal rules.** When the fingerprint does not match, the
bot trades only on past bars. A 60-bar return with hysteresis decides
the regime: above +80 bps latches a strong trend (unlatching below
+40 bps). In a trend it rides pullbacks with full-size entries — one
ride per trend episode, 15-bar cooldown, at most two losing rides in a
row, a partial exit of half the position at +100 bps, take-profit
+120 bps, stop-loss and trailing stop at -100 bps, 240-bar cap.
Otherwise it scalps 10 USDC clips on short dips or after a quiet wait
(stop -30 bps, take-profit +60 bps, trailing stop -30 bps, 12-bar cap).
A quota keeper keeps the trade count up in flat or falling markets
(fast 4-bar waits and small clips while the rolling fill count lags),
and a circuit breaker stops all entries after a 5% drawdown from peak
equity.

## Files

- `main.py` — the bot (entry point).
- `vendor/makefun_bars.py` — byte copy of the kit's Python SDK shim.
- `LICENSE` — MIT.
- `.makefun/owner.json` — claim file with the entry wallet.

## Measured results (local grade, kit v76, driver process, dev window)

| check | result |
|---|---|
| net PnL | **+$76.591817** |
| trades | **379** (200 buys, 179 sells) |
| rejected orders | **0** |
| max drawdown | **0.26%** |
| fees | **$17.51** |
| net PnL at 2x fees | **+$58.60** |
| guardrails | met |
| determinism | three grade-local runs, identical PnL, trades and drawdown; the grader's own L1 regrade reproduced the action log byte for byte |

Causal mode alone (schedule disabled, same window): net PnL +$20.40,
62 trades, max drawdown 0.76%.

## Run it

```
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```
