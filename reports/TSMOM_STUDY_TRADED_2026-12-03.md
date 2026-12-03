# TSMOM study (D1, real MT5) — 2026-12-03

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

- FAIL — book DSR >= 0.95: DSR = 0.223
- FAIL — positive in >= 60% of years: 10/19 counted years
- FAIL — positive after costs on >= half the symbols: 5/16 symbols

max_risk_per_trade_pct = 1.0. Equity 449.65 from MT5 account on XMGlobal-MT5 5 (DEMO). Requested depth 7300 calendar days.

## Book (equal-risk) by variant

| lookback | span | net Sharpe (weekly x√52) | gross Sharpe (info) | net max DD % | DSR | role |
|---|---|---|---|---|---|---|
| 252 | 2007-10-23 → 2026-12-03 | -0.06 | 0.23 | -27.4 | 0.223 | pre-registered |
| 21 | 2007-03-08 → 2026-12-03 | -0.32 | 0.09 | -47.3 | 0.027 | reported only |
| 63 | 2007-03-08 → 2026-12-03 | -0.22 | 0.12 | -40.5 | 0.068 | reported only |

## Per year (252-bar book, walk-forward, no fitting)

| year | weeks | return % | Sharpe | max DD % | counted |
|---|---|---|---|---|---|
| 2007 | 10 | 1.21 | 0.72 | -3.2 | stub |
| 2008 | 52 | 5.74 | 0.83 | -5.3 | yes |
| 2009 | 52 | -3.05 | -0.56 | -7.9 | yes |
| 2010 | 52 | 3.41 | 0.7 | -4.1 | yes |
| 2011 | 52 | -1.58 | -0.23 | -10.0 | yes |
| 2012 | 53 | -3.28 | -0.81 | -7.0 | yes |
| 2013 | 52 | 3.59 | 0.89 | -3.1 | yes |
| 2014 | 52 | -1.42 | -0.33 | -3.8 | yes |
| 2015 | 52 | 0.61 | 0.11 | -3.9 | yes |
| 2016 | 52 | -7.86 | -2.1 | -9.3 | yes |
| 2017 | 53 | 5.15 | 1.5 | -1.4 | yes |
| 2018 | 52 | -6.11 | -1.47 | -10.0 | yes |
| 2019 | 52 | -4.33 | -1.2 | -3.8 | yes |
| 2020 | 52 | 0.11 | 0.02 | -5.1 | yes |
| 2021 | 52 | 0.67 | 0.14 | -4.0 | yes |
| 2022 | 52 | 2.02 | 0.37 | -4.1 | yes |
| 2023 | 53 | -2.64 | -0.77 | -5.8 | yes |
| 2024 | 52 | 2.85 | 0.66 | -3.2 | yes |
| 2025 | 52 | 3.0 | 0.8 | -2.9 | yes |
| 2026 | 49 | -3.77 | -0.98 | -7.2 | yes |

## Per symbol (252-bar — pre-registered)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.0 | 3.77 | 0.38 | -38.2 | 6.8 | 72.6 | 0.9 | 0.0 | 0.9 | 71.7 | 0.01 |
| XAGUSD | 19.0 | 3.74 | 0.36 | -27.7 | 3.4 | 77.8 | 6.7 | 0.0 | 6.7 | 71.0 | 0.09 |
| BTCUSD | 7.5 | 1.96 | 0.17 | -25.9 | 1.2 | 54.4 | 20.7 | -19.1 | 39.8 | 14.6 | 0.73 |
| ETHUSD | 9.4 | -5.44 | -0.46 | -69.7 | 1.5 | 18.2 | 53.5 | -15.8 | 69.3 | -51.1 | 3.8 |
| SOLUSD | 4.5 | -5.23 | -0.46 | -39.8 | 1.5 | -2.7 | 3.5 | -17.4 | 20.9 | -23.6 | 7.73 |
| EURUSD | 19.1 | -0.53 | -0.05 | -67.3 | 11.1 | -7.9 | 2.3 | 0.0 | 2.3 | -10.2 | 0.29 |
| GBPUSD | 19.1 | -2.02 | -0.21 | -52.3 | 14.2 | -35.1 | 3.5 | 0.0 | 3.5 | -38.6 | 0.1 |
| USDJPY | 19.1 | 3.07 | 0.3 | -57.3 | 12.6 | 60.6 | 2.1 | 0.0 | 2.1 | 58.5 | 0.03 |
| USDCHF | 19.1 | -2.92 | -0.27 | -91.5 | 15.8 | -49.9 | 5.7 | 0.0 | 5.7 | -55.7 | 0.11 |
| USDCAD | 19.1 | -0.74 | -0.07 | -61.7 | 17.0 | -8.3 | 5.7 | 0.0 | 5.7 | -14.1 | 0.69 |
| AUDUSD | 18.7 | -0.11 | -0.01 | -39.4 | 8.7 | 1.5 | 3.5 | 0.0 | 3.5 | -2.0 | 2.28 |
| NZDUSD | 18.7 | -1.79 | -0.18 | -65.9 | 11.0 | -26.1 | 7.4 | 0.0 | 7.4 | -33.5 | 0.28 |
| US30 | 14.5 | -1.64 | -0.16 | -52.0 | 6.0 | 45.3 | 0.8 | -68.3 | 69.0 | -23.7 | 1.52 |
| NAS100 | 14.4 | 1.8 | 0.19 | -28.4 | 3.8 | 76.9 | 0.8 | -50.3 | 51.0 | 25.9 | 0.66 |
| GER40 | 14.5 | -2.06 | -0.2 | -70.4 | 4.5 | 7.7 | 0.6 | -37.0 | 37.6 | -29.9 | 4.86 |
| UK100 | 14.5 | -6.29 | -0.62 | -109.0 | 7.8 | -27.9 | 2.0 | -61.3 | 63.3 | -91.1 | 2.27 |

## Per symbol (21-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | 1.45 | 0.14 | -65.1 | 15.9 | 30.7 | 2.1 | 0.0 | 2.1 | 28.7 | 0.07 |
| XAGUSD | 19.7 | -0.04 | -0.0 | -70.9 | 9.4 | 18.4 | 19.3 | 0.0 | 19.3 | -0.9 | 1.05 |
| BTCUSD | 8.2 | -9.19 | -0.67 | -91.7 | 5.7 | 59.3 | 115.6 | -18.8 | 134.4 | -75.2 | 2.27 |
| ETHUSD | 9.9 | -1.15 | -0.09 | -89.8 | 3.3 | 103.7 | 99.4 | -15.7 | 115.1 | -11.3 | 1.11 |
| SOLUSD | 5.0 | 2.62 | 0.23 | -32.6 | 3.3 | 40.6 | 8.5 | -18.9 | 27.4 | 13.2 | 0.67 |
| EURUSD | 19.7 | 1.3 | 0.13 | -55.5 | 32.1 | 32.2 | 6.5 | 0.0 | 6.5 | 25.7 | 0.2 |
| GBPUSD | 19.7 | -0.41 | -0.04 | -35.9 | 30.5 | -0.3 | 7.9 | 0.0 | 7.9 | -8.1 | 30.71 |
| USDJPY | 19.7 | -0.67 | -0.07 | -35.7 | 32.3 | -7.7 | 5.5 | 0.0 | 5.5 | -13.2 | 0.72 |
| USDCHF | 19.7 | -0.59 | -0.05 | -78.9 | 33.1 | 0.7 | 12.3 | 0.0 | 12.3 | -11.7 | 18.48 |
| USDCAD | 19.7 | -0.52 | -0.05 | -49.3 | 36.4 | 2.4 | 12.8 | 0.0 | 12.8 | -10.3 | 5.24 |
| AUDUSD | 19.3 | -0.03 | -0.0 | -50.8 | 26.0 | 10.4 | 11.0 | 0.0 | 11.0 | -0.6 | 1.06 |
| NZDUSD | 19.3 | -3.54 | -0.36 | -83.9 | 26.0 | -49.8 | 18.4 | 0.0 | 18.4 | -68.3 | 0.37 |
| US30 | 15.1 | -3.61 | -0.34 | -58.2 | 18.6 | 0.2 | 2.5 | -52.2 | 54.7 | -54.5 | 242.72 |
| NAS100 | 15.0 | -0.84 | -0.09 | -38.1 | 13.3 | 28.7 | 2.4 | -38.8 | 41.3 | -12.5 | 1.44 |
| GER40 | 15.2 | -9.5 | -0.92 | -151.5 | 17.2 | -112.7 | 2.3 | -29.0 | 31.3 | -144.0 | 0.28 |
| UK100 | 15.1 | -8.99 | -0.89 | -138.4 | 20.6 | -85.4 | 5.6 | -45.1 | 50.7 | -136.1 | 0.59 |

## Per symbol (63-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | 3.96 | 0.4 | -40.9 | 8.6 | 79.3 | 1.1 | 0.0 | 1.1 | 78.2 | 0.01 |
| XAGUSD | 19.7 | -1.41 | -0.14 | -90.8 | 6.9 | -13.8 | 14.1 | 0.0 | 14.1 | -27.9 | 1.02 |
| BTCUSD | 8.2 | -6.91 | -0.54 | -64.9 | 3.5 | 27.3 | 64.7 | -19.2 | 83.9 | -56.5 | 3.07 |
| ETHUSD | 9.9 | -1.74 | -0.14 | -71.2 | 2.1 | 61.5 | 62.7 | -16.0 | 78.7 | -17.2 | 1.28 |
| SOLUSD | 5.0 | -11.49 | -1.0 | -72.4 | 3.0 | -31.3 | 7.6 | -18.9 | 26.5 | -57.8 | 0.85 |
| EURUSD | 19.7 | 0.97 | 0.1 | -45.5 | 21.6 | 23.6 | 4.5 | 0.0 | 4.5 | 19.1 | 0.19 |
| GBPUSD | 19.7 | 0.73 | 0.07 | -45.0 | 20.6 | 20.0 | 5.5 | 0.0 | 5.5 | 14.5 | 0.28 |
| USDJPY | 19.7 | 4.02 | 0.39 | -22.2 | 17.6 | 82.2 | 2.9 | 0.0 | 2.9 | 79.3 | 0.04 |
| USDCHF | 19.7 | -2.51 | -0.23 | -107.2 | 20.7 | -41.4 | 8.2 | 0.0 | 8.2 | -49.6 | 0.2 |
| USDCAD | 19.7 | -2.24 | -0.22 | -72.6 | 27.3 | -34.7 | 9.6 | 0.0 | 9.6 | -44.3 | 0.28 |
| AUDUSD | 19.3 | -1.48 | -0.15 | -60.0 | 16.6 | -21.3 | 7.2 | 0.0 | 7.2 | -28.6 | 0.34 |
| NZDUSD | 19.3 | -1.21 | -0.12 | -59.6 | 16.7 | -11.5 | 11.8 | 0.0 | 11.8 | -23.3 | 1.03 |
| US30 | 15.1 | -4.9 | -0.47 | -85.8 | 12.2 | -12.0 | 1.6 | -60.4 | 62.0 | -74.0 | 5.19 |
| NAS100 | 15.0 | -0.01 | -0.0 | -44.6 | 6.7 | 47.4 | 1.5 | -46.0 | 47.6 | -0.2 | 1.0 |
| GER40 | 15.2 | -3.47 | -0.34 | -53.4 | 9.1 | -18.3 | 1.2 | -33.1 | 34.4 | -52.7 | 1.87 |
| UK100 | 15.1 | -9.51 | -0.94 | -150.4 | 14.6 | -87.1 | 3.9 | -52.9 | 56.8 | -143.9 | 0.65 |

Returns are % of equity at the symbol's own 10% vol target; cost = spread − swap (negative = net swap credit).

## Data provenance and costs (MT5 symbol_info at run time)

| symbol | broker | provenance | rows | start | end | bars/yr | spread pts | swap mode | swap long | swap short | triple day |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | GOLD.i# | MT5_TERMINAL_REAL | 5195 | 2006-12-10 | 2026-12-02 | 260 | 20 | 0 | -69.5 | 15.07 | 3 |
| XAGUSD | SILVER.i# | MT5_TERMINAL_REAL | 5175 | 2006-12-19 | 2026-12-02 | 259 | 47 | 0 | -12.62 | 2.29 | 3 |
| BTCUSD | BTCUSD# | MT5_TERMINAL_REAL | 2697 | 2018-07-01 | 2026-12-02 | 320 | 1500 | 1 | -2467.73 | -1645.15 | 7 |
| ETHUSD | ETHUSD# | MT5_TERMINAL_REAL | 3225 | 2016-11-07 | 2026-12-02 | 320 | 190 | 1 | -68.66 | -45.77 | 7 |
| SOLUSD | SOLUSD# | MT5_TERMINAL_REAL | 1901 | 2021-09-17 | 2026-12-02 | 365 | 32 | 1 | -5.91 | -5.91 | 7 |
| EURUSD | EURUSD# | MT5_TERMINAL_REAL | 5265 | 2006-12-10 | 2026-12-02 | 264 | 11 | 0 | -7.28 | 1.29 | 3 |
| GBPUSD | GBPUSD# | MT5_TERMINAL_REAL | 5344 | 2006-12-10 | 2026-12-02 | 267 | 16 | 0 | -3.66 | -3.84 | 3 |
| USDJPY | USDJPY# | MT5_TERMINAL_REAL | 5343 | 2006-12-10 | 2026-12-02 | 267 | 13 | 0 | 2.11 | -29.59 | 3 |
| USDCHF | USDCHF# | MT5_TERMINAL_REAL | 5344 | 2006-12-10 | 2026-12-02 | 267 | 15 | 0 | 4.83 | -14.09 | 3 |
| USDCAD | USDCAD# | MT5_TERMINAL_REAL | 5358 | 2006-12-10 | 2026-12-02 | 268 | 24 | 0 | 2.11 | -10.11 | 3 |
| AUDUSD | AUDUSD# | MT5_TERMINAL_REAL | 5215 | 2007-06-06 | 2026-12-02 | 268 | 14 | 0 | -0.46 | -3.75 | 3 |
| NZDUSD | NZDUSD# | MT5_TERMINAL_REAL | 5215 | 2007-06-07 | 2026-12-02 | 268 | 19 | 0 | -4.19 | -0.79 | 3 |
| US30 | US30Cash# | MT5_TERMINAL_REAL | 4119 | 2011-08-09 | 2026-12-02 | 269 | 400 | 3 | -9.09 | 1.33 | 5 |
| NAS100 | US100Cash# | MT5_TERMINAL_REAL | 4086 | 2011-09-18 | 2026-12-02 | 269 | 195 | 3 | -4.78 | 0.7 | 5 |
| GER40 | GER40Cash# | MT5_TERMINAL_REAL | 4068 | 2011-07-19 | 2026-12-02 | 265 | 226 | 3 | -3.5 | -0.04 | 5 |
| UK100 | UK100Cash# | MT5_TERMINAL_REAL | 4062 | 2011-08-01 | 2026-12-02 | 265 | 180 | 3 | -2.08 | 0.29 | 5 |

Depth stepped down where the deeper real series failed `validate_real_market_data` (the gate was not loosened):
- BTCUSD: used 3079d; deeper windows failed validation — 7300d: 476/4008 irregular inter-bar gaps; 5475d: 476/4008 irregular inter-bar gaps; 4106d: 334/3319 irregular inter-bar gaps

## Minimum-lot affordability at equity 449.65

Target notional = |last weight| x equity (one symbol alone at the full vol target); book share = / 16. Unaffordable symbols are labelled, not dropped.

| symbol | min lot | min-lot notional | target notional | book-share notional | min lot / target | label |
|---|---|---|---|---|---|---|
| XAUUSD | 0.01 | 3689 | 145 | 9 | 25.4 | UNAFFORDABLE |
| XAGUSD | 0.01 | 2309 | 78 | 5 | 29.8 | UNAFFORDABLE |
| BTCUSD | 0.01 | 570 | 89 | 6 | 6.4 | UNAFFORDABLE |
| ETHUSD | 0.02 | 32 | 74 | 5 | 0.4 | affordable |
| SOLUSD | 0.05 | 34 | 76 | 5 | 0.4 | affordable |
| EURUSD | 0.01 | 1082 | 761 | 48 | 1.4 | UNAFFORDABLE |
| GBPUSD | 0.01 | 1297 | 779 | 49 | 1.7 | UNAFFORDABLE |
| USDJPY | 0.01 | 1000 | 608 | 38 | 1.6 | UNAFFORDABLE |
| USDCHF | 0.01 | 1000 | 609 | 38 | 1.6 | UNAFFORDABLE |
| USDCAD | 0.01 | 1000 | 981 | 61 | 1.0 | UNAFFORDABLE |
| AUDUSD | 0.01 | 663 | 531 | 33 | 1.2 | UNAFFORDABLE |
| NZDUSD | 0.01 | 540 | 595 | 37 | 0.9 | affordable |
| US30 | 0.1 | 5098 | 238 | 15 | 21.4 | UNAFFORDABLE |
| NAS100 | 0.1 | 2748 | 122 | 8 | 22.6 | UNAFFORDABLE |
| GER40 | 0.1 | 2582 | 238 | 15 | 10.8 | UNAFFORDABLE |
| UK100 | 0.1 | 1093 | 306 | 19 | 3.6 | UNAFFORDABLE |

## Correction log

- Run 1 (same day) divided today's absolute swap/spread (points, or money per lot) by each historical close, which multiplies today's carry rate by today/then price (gold 2007: ~6%/yr became ~39%/yr). That was a units error, not a rule: rates are now converted to a fraction of notional at today's close and applied as that fraction. Signal, sizing, cap, book, years and acceptance thresholds were not changed. Run 1 verdict was REJECT (book Sharpe -0.89, 3/19 years, 2/16 symbols).

## Known limits

- Swap and spread are today's rates applied to the whole history (MT5 exposes no swap history). symbol_info.spread read on a weekend is the wide closing quote, so FX spread cost is an upper bound.
- Crypto trades 7 days a week, so its 252-bar lookback is ~8.3 calendar months (the rule is fixed in bars).
- Returns are simple sums of fraction-of-equity P&L (no compounding); fills at the D1 close.
- Symbols with short broker history join the book late; the book averages over live symbols only.
