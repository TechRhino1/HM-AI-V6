# TSMOM study (D1, real MT5) — 2026-11-29

Research only (`tools/tsmom_study.py`). Nothing here trades, changes settings or selects a strategy.

```
Pre-registered rules (fixed before any result was looked at)
- Universe: the 16 symbols of tools/revalidate.py SYMBOLS; real MT5 D1 bars, deepest history the
  broker serves (provenance MT5_TERMINAL_REAL). No symbol is dropped for any reason.
- Signal: sign of the trailing 252-bar close-to-close return, read at the close of the last bar
  of each ISO week (broker date); position held from the next bar. The 21- and 63-bar variants are
  reported only and are never selected; they count as DSR trials (trials = 3).
- Size: |weight| = 10% / realised vol, vol = std of the last 63 daily returns x
  sqrt(measured bars/year of that symbol). Weight = position notional / equity.
- Cap: one 14-bar ATR adverse move of the position may not exceed risk.max_risk_per_trade_pct
  of equity (config/settings.json): |weight| <= cap_pct / (ATR/close). (A 1-ATR stop is how the bot
  sizes risk; TSMOM has no stop, so this is the cap's translation.)
- Costs: full spread x |change of weight| on every position change, spread = max(today's
  symbol_info.spread, the bar's own spread) as a fraction of price; nightly swap at today's
  symbol_info swap_long / swap_short on every held position, triple on swap_rollover3days (broker
  weekday). Positive swaps are credited. (Conversion corrected after the first run, see below.)
- Book: equal-risk = mean of the per-symbol net daily returns over symbols with a live signal.
  Sharpe on weekly sums (x sqrt 52). DSR on weekly book returns, trials = 3, variance =
  across the variants' weekly Sharpe.
- Years: calendar years (UTC) with >= 26 weekly book observations count; shorter stubs
  are shown but not counted.
- ACCEPT only if: book DSR >= 0.95 AND book net positive in >= 60% of counted years AND net positive
  after costs on >= half the symbols (252-bar rule only).
```

## Verdict: REJECT (252-bar rule)

- FAIL — book DSR >= 0.95: DSR = 0.005
- FAIL — positive in >= 60% of years: 7/19 counted years
- FAIL — positive after costs on >= half the symbols: 4/16 symbols

max_risk_per_trade_pct = 1.0. Equity 451.66 from MT5 account on XMGlobal-MT5 5 (DEMO). Requested depth 7300 calendar days.

## Book (equal-risk) by variant

| lookback | span | net Sharpe (weekly x√52) | gross Sharpe (info) | net max DD % | DSR | role |
|---|---|---|---|---|---|---|
| 252 | 2007-11-16 → 2026-11-29 | -0.47 | 0.18 | -48.7 | 0.005 | pre-registered |
| 21 | 2007-03-05 → 2026-11-29 | -0.72 | 0.16 | -79.7 | 0.0 | reported only |
| 63 | 2007-03-05 → 2026-11-29 | -0.55 | 0.21 | -63.6 | 0.002 | reported only |

## Per year (252-bar book, walk-forward, no fitting)

| year | weeks | return % | Sharpe | max DD % | counted |
|---|---|---|---|---|---|
| 2007 | 7 | 0.72 | None | -1.8 | stub |
| 2008 | 52 | -1.12 | -0.17 | -9.4 | yes |
| 2009 | 52 | -5.17 | -1.02 | -8.2 | yes |
| 2010 | 52 | 0.47 | 0.1 | -5.8 | yes |
| 2011 | 52 | -4.2 | -0.62 | -10.6 | yes |
| 2012 | 53 | -5.53 | -1.36 | -7.8 | yes |
| 2013 | 52 | 2.89 | 0.7 | -3.7 | yes |
| 2014 | 52 | -2.89 | -0.66 | -4.9 | yes |
| 2015 | 52 | 0.54 | 0.1 | -3.9 | yes |
| 2016 | 52 | -8.49 | -2.25 | -9.9 | yes |
| 2017 | 53 | 3.22 | 0.94 | -2.0 | yes |
| 2018 | 52 | -8.1 | -1.97 | -11.4 | yes |
| 2019 | 52 | -5.65 | -1.57 | -5.1 | yes |
| 2020 | 52 | -2.34 | -0.41 | -5.6 | yes |
| 2021 | 52 | -1.01 | -0.21 | -4.8 | yes |
| 2022 | 52 | 1.76 | 0.32 | -4.1 | yes |
| 2023 | 53 | -4.23 | -1.22 | -7.0 | yes |
| 2024 | 52 | 1.18 | 0.28 | -3.5 | yes |
| 2025 | 52 | 1.12 | 0.29 | -3.8 | yes |
| 2026 | 48 | -5.88 | -1.57 | -8.1 | yes |

## Per symbol (252-bar — pre-registered)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.0 | 1.38 | 0.14 | -49.0 | 6.8 | 74.9 | 0.9 | -47.7 | 48.6 | 26.3 | 0.65 |
| XAGUSD | 19.0 | 2.17 | 0.21 | -31.7 | 3.4 | 78.8 | 7.5 | -30.2 | 37.7 | 41.1 | 0.48 |
| BTCUSD | 7.5 | 2.17 | 0.18 | -25.8 | 1.2 | 55.2 | 20.9 | -18.1 | 39.0 | 16.2 | 0.71 |
| ETHUSD | 9.4 | -5.45 | -0.46 | -69.1 | 1.5 | 17.7 | 53.5 | -15.2 | 68.7 | -51.0 | 3.89 |
| SOLUSD | 4.5 | -5.2 | -0.45 | -39.0 | 1.5 | -3.7 | 3.4 | -16.3 | 19.7 | -23.4 | 5.36 |
| EURUSD | 19.0 | -1.1 | -0.11 | -56.6 | 11.7 | 7.3 | 4.2 | -24.1 | 28.3 | -21.0 | 3.87 |
| GBPUSD | 19.0 | -3.85 | -0.4 | -84.2 | 13.3 | -33.3 | 16.1 | -23.7 | 39.8 | -73.1 | 1.19 |
| USDJPY | 19.0 | -1.19 | -0.12 | -100.1 | 13.0 | 40.6 | 6.9 | -56.5 | 63.3 | -22.7 | 1.56 |
| USDCHF | 19.0 | -6.5 | -0.6 | -142.9 | 14.4 | -47.9 | 17.2 | -58.5 | 75.7 | -123.6 | 1.58 |
| USDCAD | 19.0 | -4.12 | -0.41 | -89.6 | 16.8 | -27.3 | 34.0 | -17.0 | 50.9 | -78.3 | 1.86 |
| AUDUSD | 19.0 | -2.64 | -0.27 | -59.5 | 8.5 | -4.3 | 24.3 | -21.7 | 46.0 | -50.3 | 10.71 |
| NZDUSD | 19.0 | -4.51 | -0.45 | -96.6 | 10.5 | -34.8 | 23.4 | -27.4 | 50.8 | -85.7 | 1.46 |
| US30 | 14.5 | -1.67 | -0.16 | -52.0 | 6.0 | 45.1 | 0.8 | -68.5 | 69.3 | -24.1 | 1.53 |
| NAS100 | 14.4 | 1.66 | 0.17 | -28.5 | 3.8 | 76.2 | 0.8 | -51.6 | 52.4 | 23.8 | 0.69 |
| GER40 | 14.5 | -2.14 | -0.21 | -70.7 | 4.5 | 7.1 | 0.6 | -37.5 | 38.1 | -31.0 | 5.39 |
| UK100 | 14.5 | -6.47 | -0.64 | -110.0 | 7.8 | -29.2 | 2.0 | -62.4 | 64.5 | -93.7 | 2.21 |

## Per symbol (21-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | -0.66 | -0.07 | -75.0 | 15.9 | 30.8 | 2.1 | -41.7 | 43.8 | -13.0 | 1.42 |
| XAGUSD | 19.7 | -1.78 | -0.17 | -91.8 | 9.4 | 19.4 | 21.4 | -33.0 | 54.5 | -35.1 | 2.81 |
| BTCUSD | 8.2 | -9.56 | -0.7 | -93.3 | 5.8 | 58.1 | 118.6 | -17.9 | 136.5 | -78.3 | 2.35 |
| ETHUSD | 9.9 | -1.14 | -0.08 | -89.7 | 3.3 | 103.2 | 99.4 | -15.1 | 114.5 | -11.3 | 1.11 |
| SOLUSD | 5.0 | 2.72 | 0.24 | -32.3 | 3.4 | 39.6 | 8.3 | -17.7 | 26.0 | 13.6 | 0.66 |
| EURUSD | 19.7 | -0.34 | -0.03 | -67.7 | 32.2 | 28.9 | 11.7 | -24.0 | 35.7 | -6.8 | 1.23 |
| GBPUSD | 19.7 | -2.84 | -0.29 | -75.3 | 29.7 | 6.0 | 37.1 | -24.9 | 62.0 | -56.0 | 10.26 |
| USDJPY | 19.7 | -4.9 | -0.48 | -107.9 | 32.5 | -14.7 | 17.9 | -64.1 | 82.0 | -96.7 | 5.59 |
| USDCHF | 19.7 | -3.68 | -0.34 | -112.3 | 32.4 | 20.1 | 40.1 | -52.6 | 92.6 | -72.5 | 4.61 |
| USDCAD | 19.7 | -4.4 | -0.43 | -105.9 | 36.1 | 14.7 | 75.5 | -26.0 | 101.5 | -86.8 | 6.9 |
| AUDUSD | 19.7 | -4.13 | -0.4 | -123.5 | 25.8 | 15.4 | 75.7 | -21.2 | 97.0 | -81.5 | 6.28 |
| NZDUSD | 19.7 | -5.25 | -0.51 | -143.6 | 25.3 | -15.2 | 58.6 | -29.6 | 88.3 | -103.5 | 5.79 |
| US30 | 15.1 | -3.61 | -0.34 | -58.0 | 18.6 | 0.4 | 2.5 | -52.3 | 54.9 | -54.5 | 131.18 |
| NAS100 | 15.0 | -0.86 | -0.09 | -38.7 | 13.3 | 29.5 | 2.5 | -39.9 | 42.4 | -12.9 | 1.44 |
| GER40 | 15.2 | -9.49 | -0.92 | -151.2 | 17.2 | -112.0 | 2.3 | -29.4 | 31.7 | -143.8 | 0.28 |
| UK100 | 15.1 | -8.97 | -0.88 | -138.0 | 20.6 | -84.1 | 5.6 | -46.0 | 51.6 | -135.7 | 0.61 |

## Per symbol (63-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | 1.59 | 0.16 | -45.0 | 8.6 | 80.0 | 1.1 | -47.4 | 48.6 | 31.5 | 0.61 |
| XAGUSD | 19.7 | -3.17 | -0.3 | -113.1 | 6.9 | -12.7 | 15.7 | -34.1 | 49.7 | -62.5 | 3.9 |
| BTCUSD | 8.2 | -7.28 | -0.56 | -65.6 | 3.5 | 26.2 | 67.6 | -18.2 | 85.8 | -59.6 | 3.28 |
| ETHUSD | 9.9 | -1.74 | -0.14 | -70.8 | 2.1 | 60.9 | 62.7 | -15.4 | 78.1 | -17.2 | 1.28 |
| SOLUSD | 5.0 | -11.43 | -1.0 | -71.3 | 3.0 | -32.2 | 7.4 | -17.7 | 25.1 | -57.3 | 0.78 |
| EURUSD | 19.7 | -0.48 | -0.05 | -74.2 | 21.1 | 23.3 | 7.8 | -25.1 | 32.9 | -9.6 | 1.41 |
| GBPUSD | 19.7 | 0.04 | 0.0 | -56.4 | 20.0 | 50.7 | 25.0 | -24.9 | 49.9 | 0.8 | 0.98 |
| USDJPY | 19.7 | 0.8 | 0.08 | -31.5 | 17.4 | 86.1 | 9.5 | -60.9 | 70.4 | 15.7 | 0.82 |
| USDCHF | 19.7 | -5.84 | -0.54 | -147.0 | 20.4 | -34.9 | 25.4 | -55.0 | 80.4 | -115.3 | 2.3 |
| USDCAD | 19.7 | -4.4 | -0.43 | -111.5 | 25.1 | -10.1 | 52.5 | -24.2 | 76.7 | -86.8 | 7.6 |
| AUDUSD | 19.7 | -4.33 | -0.43 | -106.3 | 16.5 | -15.6 | 48.6 | -21.2 | 69.8 | -85.4 | 4.49 |
| NZDUSD | 19.7 | -4.03 | -0.4 | -108.9 | 15.6 | -13.6 | 36.0 | -29.9 | 65.9 | -79.5 | 4.84 |
| US30 | 15.1 | -4.91 | -0.47 | -86.0 | 12.2 | -11.8 | 1.6 | -60.7 | 62.3 | -74.0 | 5.29 |
| NAS100 | 15.0 | -0.05 | -0.01 | -44.8 | 6.7 | 48.1 | 1.5 | -47.3 | 48.9 | -0.7 | 1.02 |
| GER40 | 15.2 | -3.46 | -0.33 | -53.2 | 9.1 | -17.7 | 1.2 | -33.6 | 34.8 | -52.5 | 1.97 |
| UK100 | 15.1 | -9.5 | -0.94 | -150.0 | 14.6 | -85.7 | 4.0 | -54.0 | 57.9 | -143.7 | 0.68 |

Returns are % of equity at the symbol's own 10% vol target; cost = spread − swap (negative = net swap credit).

## Data provenance and costs (MT5 symbol_info at run time)

| symbol | broker | provenance | rows | start | end | bars/yr | spread pts | swap mode | swap long | swap short | triple day |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | GOLD.i# | MT5_TERMINAL_REAL | 5195 | 2006-12-04 | 2026-11-26 | 260 | 20 | 0 | -69.5 | 15.07 | 3 |
| XAGUSD | SILVER.i# | MT5_TERMINAL_REAL | 5171 | 2006-12-19 | 2026-11-26 | 259 | 50 | 0 | -12.62 | 2.29 | 3 |
| BTCUSD | BTCUSD# | MT5_TERMINAL_REAL | 2697 | 2018-06-25 | 2026-11-28 | 320 | 1500 | 1 | -2467.73 | -1645.15 | 7 |
| ETHUSD | ETHUSD# | MT5_TERMINAL_REAL | 3221 | 2016-11-07 | 2026-11-28 | 320 | 190 | 1 | -68.66 | -45.77 | 7 |
| SOLUSD | SOLUSD# | MT5_TERMINAL_REAL | 1897 | 2021-09-17 | 2026-11-28 | 365 | 32 | 1 | -5.91 | -5.91 | 7 |
| EURUSD | EURUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-04 | 2026-11-26 | 261 | 20 | 1 | -7.28 | 1.29 | 3 |
| GBPUSD | GBPUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-04 | 2026-11-26 | 261 | 83 | 1 | -3.66 | -3.84 | 3 |
| USDJPY | USDJPY | MT5_TERMINAL_REAL | 5221 | 2006-12-04 | 2026-11-26 | 261 | 44 | 1 | 2.11 | -29.59 | 3 |
| USDCHF | USDCHF | MT5_TERMINAL_REAL | 5222 | 2006-12-04 | 2026-11-26 | 261 | 52 | 1 | 4.83 | -14.09 | 3 |
| USDCAD | USDCAD | MT5_TERMINAL_REAL | 5223 | 2006-12-04 | 2026-11-26 | 261 | 151 | 1 | 2.11 | -10.11 | 3 |
| AUDUSD | AUDUSD | MT5_TERMINAL_REAL | 5222 | 2006-12-04 | 2026-11-26 | 261 | 99 | 1 | -0.46 | -3.75 | 3 |
| NZDUSD | NZDUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-04 | 2026-11-26 | 261 | 64 | 1 | -4.19 | -0.79 | 3 |
| US30 | US30Cash# | MT5_TERMINAL_REAL | 4115 | 2011-08-09 | 2026-11-26 | 269 | 400 | 3 | -9.09 | 1.33 | 5 |
| NAS100 | US100Cash# | MT5_TERMINAL_REAL | 4082 | 2011-09-18 | 2026-11-26 | 269 | 195 | 3 | -4.78 | 0.7 | 5 |
| GER40 | GER40Cash# | MT5_TERMINAL_REAL | 4064 | 2011-07-19 | 2026-11-26 | 265 | 226 | 3 | -3.5 | -0.04 | 5 |
| UK100 | UK100Cash# | MT5_TERMINAL_REAL | 4058 | 2011-08-01 | 2026-11-26 | 265 | 180 | 3 | -2.08 | 0.29 | 5 |

Depth stepped down where the deeper real series failed `validate_real_market_data` (the gate was not loosened):
- BTCUSD: used 3079d; deeper windows failed validation — 7300d: 476/4004 irregular inter-bar gaps; 5475d: 476/4004 irregular inter-bar gaps; 4106d: 335/3317 irregular inter-bar gaps

## Minimum-lot affordability at equity 451.66

Target notional = |last weight| x equity (one symbol alone at the full vol target); book share = / 16. Unaffordable symbols are labelled, not dropped.

| symbol | min lot | min-lot notional | target notional | book-share notional | min lot / target | label |
|---|---|---|---|---|---|---|
| XAUUSD | 0.01 | 3646 | 155 | 10 | 23.5 | UNAFFORDABLE |
| XAGUSD | 0.01 | 2178 | 81 | 5 | 26.8 | UNAFFORDABLE |
| BTCUSD | 0.01 | 600 | 85 | 5 | 7.1 | UNAFFORDABLE |
| ETHUSD | 0.02 | 33 | 67 | 4 | 0.5 | affordable |
| SOLUSD | 0.05 | 36 | 67 | 4 | 0.5 | affordable |
| EURUSD | 0.01 | 1093 | 745 | 47 | 1.5 | UNAFFORDABLE |
| GBPUSD | 0.01 | 1309 | 763 | 48 | 1.7 | UNAFFORDABLE |
| USDJPY | 0.01 | 1000 | 594 | 37 | 1.7 | UNAFFORDABLE |
| USDCHF | 0.01 | 999 | 622 | 39 | 1.6 | UNAFFORDABLE |
| USDCAD | 0.01 | 999 | 938 | 59 | 1.1 | UNAFFORDABLE |
| AUDUSD | 0.01 | 664 | 486 | 30 | 1.4 | UNAFFORDABLE |
| NZDUSD | 0.01 | 546 | 486 | 30 | 1.1 | UNAFFORDABLE |
| US30 | 0.1 | 5079 | 187 | 12 | 27.1 | UNAFFORDABLE |
| NAS100 | 0.1 | 2673 | 108 | 7 | 24.8 | UNAFFORDABLE |
| GER40 | 0.1 | 2549 | 203 | 13 | 12.6 | UNAFFORDABLE |
| UK100 | 0.1 | 1071 | 248 | 15 | 4.3 | UNAFFORDABLE |

## Correction log

- Run 1 (same day) divided today's absolute swap/spread (points, or money per lot) by each historical close, which multiplies today's carry rate by today/then price (gold 2007: ~6%/yr became ~39%/yr). That was a units error, not a rule: rates are now converted to a fraction of notional at today's close and applied as that fraction. Signal, sizing, cap, book, years and acceptance thresholds were not changed. Run 1 verdict was REJECT (book Sharpe -0.89, 3/19 years, 2/16 symbols).

## Known limits

- Swap and spread are today's rates applied to the whole history (MT5 exposes no swap history). symbol_info.spread read on a weekend is the wide closing quote, so FX spread cost is an upper bound.
- Crypto trades 7 days a week, so its 252-bar lookback is ~8.3 calendar months (the rule is fixed in bars).
- Returns are simple sums of fraction-of-equity P&L (no compounding); fills at the D1 close.
- Symbols with short broker history join the book late; the book averages over live symbols only.
