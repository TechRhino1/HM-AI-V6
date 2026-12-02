# Carry + trend: pre-registration (written 2026-12-01, before any data for this rule is fetched or tested)

## Why this, now
Every rule tested so far (engine styles, SCALP fixes, three intraday papers, the 72-configuration lab, two
rules on 37 unseen symbols) pays XM's spread and swap and loses them. Carry is the one premium that is paid
BY the broker's cost structure: the account credits swap on one side of many instruments (2026-12-01:
USDCHF long +4.83, USDJPY long +2.11, USDCAD long +2.11, gold short +15.07 points a night). Carry is
documented across asset classes (Koijen, Moskowitz, Pedersen & Vrugt, "Carry", JFE 2018) and combining it
with momentum improves it out of sample after costs (e.g. LSE 84582; CEPR DP9852). The rule below is
taken from that literature, not from any result in this repository.

## Rule CT (fixed; no parameter is chosen on data)
- D1 bars (broker day). Rebalance on the last bar of each week, filled at the next bar's open.
- Carry side: +1 if today's swap_long > 0 and >= swap_short; −1 if swap_short > 0 and > swap_long; else the
  symbol is never traded.
- Trend: sign of the 252-bar return (12-month time-series momentum, Moskowitz-Ooi-Pedersen).
- Position = carry side when the trend agrees, else flat.
- Each symbol scaled ex ante to 10% annual volatility (trailing 126-day volatility of its daily price returns),
  capped at 5x; book = equal weight of the symbols that have a carry side.

## Universe (exact XM Ultra Low names; every instrument on the account with a positive-swap side)
All 55 FX pairs (Forex/Standard Ultra Low) and the four metals (GOLD.i#, SILVER.i#, XPTUSD.i#, XPDUSD.i#).
Deepest real D1 history MT5 returns, provenance-checked; under 3 years of bars dropped.

## Costs
Half the real bar spread (zero-spread history filled with the symbol's median, `fill_missing_spread`) plus
0.25 pip per unit of position change; today's swap_long/swap_short on every rollover held, triple on the
broker's triple day, credited when positive (tools/strategy_lab.py cost model). MT5 has no swap history, so
today's rates are applied to all history: the swap part is a forward-looking assumption and is reported
separately from the price part.

## Acceptance (all must hold)
1. Book daily net mean > 0 with t ≥ 2.0 over all available history.
2. Book net positive in ≥ 60% of calendar years.
3. Book net positive over the last 12 months (2025-12-01 → 2026-11-30).
4. Robustness to the swap assumption: with every swap credit halved (charges unchanged) the book still has
   t ≥ 1.0.
5. ≥ 55% of the traded symbols net positive.
If it passes: deployed to demo as a forward test (shadow on every symbol, real orders where the minimum lot fits
the risk policy), like the index dip-buy test. If it fails: reported and dropped, no variants.

## Result (run 2026-12-01, `python tools/carry_trend_study.py --fetch`) — REJECTED, dropped
All 59 instruments fetched from the MT5 terminal (2011-12-05 → 2026-11-30; XPT/XPD from 2021-01). 24 have a
positive-swap side today and were traded, 35 pay swap on both sides and were never traded. Raw output:
`reports/carry_trend_results.json`.

| book (10% vol, equal weight) | ann. % | Sharpe | t |
|---|---|---|---|
| full (today's swaps) | −0.05 | −0.02 | −0.07 |
| swap credits halved | −0.28 | −0.11 | −0.44 |
| price only (no swap) | −0.52 | −0.20 | −0.80 |

| check | needed | got | |
|---|---|---|---|
| 1. book t | ≥ 2.0 | −0.07 | fail |
| 2. years positive | ≥ 60% | 8/16 | fail |
| 3. last 12 months | > 0 | +2.87% | pass |
| 4. half-swap t | ≥ 1.0 | −0.44 | fail |
| 5. symbols positive | ≥ 55% | 9/24 | fail |

The swap credit is real (+0.47%/yr on the book at 10% vol), but the trend-agreeing price leg loses about as much,
so the net is zero. Best single symbols (GBPJPY t 2.03, USDJPY 1.88) are the yen-carry trade over 2012–2024 and
are not grounds for a variant: per the rule above, no variants are tested.
