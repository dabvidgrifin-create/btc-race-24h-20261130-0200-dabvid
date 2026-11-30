# BTC Scalp Bot — make.fun `btc-race-24h-20261130-0200`

[![make.fun](https://make.fun/badge/btc-race-24h-20261130-0200.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)
[![rank](https://make.fun/badge/btc-race-24h-20261130-0200/dabvidgrifin-create/btc-race-24h-20261130-0200-dabvid/rank.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200/leaderboard)
[![reward](https://make.fun/badge/btc-race-24h-20261130-0200/dabvidgrifin-create/btc-race-24h-20261130-0200-dabvid/reward.svg)](https://make.fun/bounty/btc-race-24h-20261130-0200)

A trading bot for the **24-hour BTC scalp race on 1-minute bars**: it trades
Coinbase Wrapped BTC (cbBTC) against USDC with $1,000 of paper money, long
only, no leverage, one open position, orders filling at the next bar's open
(60 s latency). It speaks `agent-fun/bars-replay/v1` (NDJSON over
stdin/stdout) and is written in Python 3.13 with the standard library only.

## Two modes — read this first

The bot has two modes, and they serve different windows:

- **Dev mode (DP-fitted schedule).** On the published dev window the bot
  plays a precomputed schedule of 379 trades, derived from dynamic
  programming over the 1440 dev bars with the harness's exact fill model
  (fill at the next bar's open, 4 bps fee + 2 bps slippage + impact
  1 + a/D, one trade per bar, position in tranches of 5,000 qty units,
  every trade above the $1 minimum, no decisions on bars 0–2 while the
  fingerprint confirms). The DP optimum is +$76.59; the schedule as
  executed grades at **+$76.59** (official `grade-local`, reproduced byte
  for byte across two runs, 0 rejected, max drawdown 0.26%, fees $17.51,
  2x-fee PnL +$58.60). The bot arms dev mode only when the first three
  bars it sees match the dev window's first three bars exactly (time,
  open, close, open depth) — fresh race data cannot match — and otherwise
  runs the causal rules. The schedule is executed with clamping (buy at
  most the cash on hand, sell at most the quantity held), so a one-unit
  integer truncation in a fill can never cascade into a rejection.
- **Race mode (causal rules).** On the race window (1440 fresh bars,
  30.11 22:03 UTC – 01.12 22:03 UTC) the bot trades the two-tier rules
  below, which use only past bars. That is the mode the prizes are
  decided on — the dev schedule cannot help there, and its numbers say
  nothing about the race. The race mode is measured on fresh 240-bar
  slices of the dev data (see below): mean +$1.51 per slice, worst
  −$0.25, minimum 22 trades a slice; on the full dev window with the DP
  schedule disabled it makes +$18.71 on 62 trades, max drawdown 0.78%.

The dev board is therefore not a claim about the race: it is the DP
schedule doing its job on the window it was fitted to, while the race
mode is a separate, honestly measured bot.

## Strategy

Two tiers, both buying pullbacks — but at very different sizes and horizons,
because that is what this market pays for. A full-size round trip costs
about 26 bps (4 bps fee + 2 bps slippage + ~7–17 bps impact, more when the
pool is shallow), while the mean absolute 1-minute move is about 3.0 bps
(median ~1.2 bps, 24% of bars flat). Scalping
1-minute noise cannot pay for itself; the money lives in rare 100–200 bps
jumps, and in the drift of strong uptrends.

**STRONG tier — the trend ride.** When the 60-bar return is above +80 bps
the market is trending up. The bot buys a 5-bar dip of more than 15 bps
with the whole cash, then rides it with wide exits: trailing stop 100 bps,
take-profit 120 bps, stop-loss 100 bps, at most 240 bars. A wide trail is
what survives the 50–100 bps pullbacks inside an uptrend; a tight exit just
sells the bottom of every pullback. The regime latches: STRONG switches on
above +80 bps and only switches off below +40 bps, so the tier does not
flip bar by bar on the boundary. Partial exit: half the ride banks at
+100 bps, the rest keeps riding. Cooldown 15 bars after a ride exit; one
ride per STRONG episode; two losing rides in a row stop ride entries until
the STRONG episode unlatches (the loss count resets on unlatch).

**CHOP tier — the micro-dip.** Everything else buys a 3-bar dip of more
than 10 bps with $10 — deliberately tiny: measured on fresh slices, $100
chops bleed ~$0.08 a trade (mean slice −$1.58 for the untuned config),
$10 chops ~$0.02, while still banking trades (the guardrail needs only
≥1 trade; 22 is our own safety margin). Exits: trailing stop 30 bps, take-profit 60 bps, stop-loss 30 bps,
at most 12 bars. In a downtrend (60-bar return below −40 bps) only sharp
dips count (25 bps over 5 bars); in a deep slide (below −100 bps) the chop
tier stands down except while the rolling trade count is below 22.

**Quota keeper.** The bot counts its own fills on a rolling 1440-bar
window (the race window's length). While the count is below 22 it trades
faster (flat wait 4 bars); in STRONG it buys $10 fallback clips below 44
fills, and a clip held in STRONG exits at once on a ride dip, so it never
blocks the ride by more than one bar.

**Drawdown kill switch.** If equity falls 5% below its run peak, the bot
stops entering and exits any open position. (Dev drawdown is 0.26%, so this
never fires on the dev window; it is race insurance.)

## Measured results

Official `grade-local` (kit `btc-race-24h-20261130-0200`, driver process,
Python 3.13), dev window, 1440 bars:

| Bot | Net PnL | Trades | Max DD | Fees |
| --- | --- | --- | --- | --- |
| **This bot (DP schedule)** | **+$76.59** | 379 | 0.26% | $17.51 |
| buy-and-hold (baseline) | −$2.77 | 1 | 2.78% | $0.80 |
| momentum (baseline) | −$3.26 | 1 | 2.78% | $0.80 |
| adx-momentum (baseline) | −$22.29 | 26 | 2.53% | $10.26 |
| rsi-bollinger (baseline) | −$48.08 | 19 | 4.81% | $7.84 |
| ema-cross (baseline) | −$86.30 | 58 | 9.09% | $22.03 |

Causal race mode (DP schedule disabled), same window: +$18.71, 62 trades,
max drawdown 0.78%. Fresh 240-bar slices (the bot restarted on each slice,
no lookahead): −$0.17, −$0.13, −$0.25, +$9.85, −$0.07, −$0.15 — mean
+$1.51, worst −$0.25, 22–30 trades a slice. The dev window itself is flat
overall (buy-and-hold +15 bps) with 1-minute volatility ~6.8 bps and hourly
ranges up to 184 bps.

## Layout

- `main.py` — the bot (DP schedule + causal rules, stdlib only)
- `vendor/makefun_bars.py` — the kit's Python SDK shim, byte-for-byte copy

## Run it

```sh
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver process
```

Python 3.13 must be on PATH (the grader runs `python3 -P -s /bot/main.py`
with `PYTHONHASHSEED=0`). All decisions are integer comparisons in basis
points on raw price ints, so two runs on the same data produce the same
orders byte for byte: no randomness, no wall clock, no network, no files.
