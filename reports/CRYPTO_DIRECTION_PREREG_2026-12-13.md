# One direction for BTC and ETH: rules fixed before the test (2026-12-13)

Written before any rule below was run on 2025-26 data. Tool: `tools/research/crypto_direction.py`.

## Question
Is there one simple direction rule for BTC and ETH that makes money after XM's costs, so the chart, the
engine and a weekend module can all use it?

## Data
Real XM M5 bars: BTC from 2013, ETH from November 2016, to 1 December 2026, resampled to H1 and H4 on the broker clock
(the broker day starts at the 17:00 New York rollover). Only closed bars decide; entries fill at the next bar's open.
- **Selection:** everything before 2025-01-01.
- **Test:** 2025-01-01 to 2026-12-01, run once.

2025-26 is not perfectly unseen: earlier rounds of other BTC/ETH trend rules, and the 365-day check of the engine's own
direction, covered parts of it.

## Rules compared (6)
State of a coin on a closed bar (same as the chart, `_trend_state` in `jarvis/markets/levels.py`): **up** = close above EMA 50
and EMA 50 above its value 5 bars earlier; **down** = the mirror; otherwise **no call**.
- `own`: each coin follows its own state.
- `btc`: both coins follow BTC's state.
- `own3`: `own`, and the last three candles all closed in that direction.

Each on H1 and H4.

## Trades
One position per coin. Open at the next bar's open when there is a call, close when the call changes or ends. No
overlapping trades. Every trade carries a stop 3 x ATR(14) of the signal bar from the entry (filled at the open when price
gaps through it); after a stop the coin stays flat until the next trade would start. The live module uses the same stop. On
ETH's minimum lot it risks about $1.9 at today's volatility, inside the $2.25 a $90 balance allows.
- **Main version:** everything closes by the daily rollover and may reopen on the next day's first bar.
- **Overnight version:** held through the rollover, paying swap per night. Reported separately; it cannot pass the main rule.

## Costs
Each round trip pays the 2026 median spread of that coin as a share of price, plus 25% for slippage, in every year.
Spreads at the rollover (23:55 and 00:00 broker time), where the main version trades, were checked on 2026 and equal the
all-day median (BTC 2.9 bp, ETH 15 bp). The recorded spreads of 2017-2021 are unusable (up to 1,787 bp), and today's cost is what a trade would pay now.
Swap: XM's points per night from the broker spec, at the last price in the data.

## Choosing one
The main version with the highest day-clustered t on the selection data (a day = the mean of the two coins' summed net returns).

This selection was run on 13 December 2026, first without the stop and again with it, before the freeze; both chose the rule
recorded in the freeze file. 2025-26 had not been run.

## Pass rule (test period, main version, all required)
1. Net mean per trading day > 0 with day-clustered t >= 2.
2. Both halves (2025 and 2026) net positive.
3. Better than being long both coins all day, every day, at the same costs.
4. Short trades net >= 0 on their own.
5. Each coin net positive on its own.

Weekend trades (entered Saturday or Sunday, broker clock) are reported separately and do not decide.

## What happens next
- **Pass:** the rule becomes the BTC/ETH direction, and the weekend module trades it on demo.
- **Fail:** the chart shows the trend as "trend, not a tested prediction", and the weekend module is paper only.
- **Only the overnight version positive with t >= 2:** the user is asked first.

## Also measured (selection data only)
- The engine's own candle pattern reading (H1, its primary pattern, 12 bars ahead, non-overlapping).
- The engine's ETH/BTC ratio rule (ETH over the next 12 H1 bars after a BEARISH reading against all other readings).

If neither has value (t < 2 in the direction the engine uses it), they stop influencing crypto entries.
