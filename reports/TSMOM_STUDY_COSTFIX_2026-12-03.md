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

- FAIL — book DSR >= 0.95: DSR = 0.033
- FAIL — positive in >= 60% of years: 7/19 counted years
- FAIL — positive after costs on >= half the symbols: 4/16 symbols

max_risk_per_trade_pct = 1.0. Equity 449.65 from MT5 account on XMGlobal-MT5 5 (DEMO). Requested depth 7300 calendar days.

## Book (equal-risk) by variant

| lookback | span | net Sharpe (weekly x√52) | gross Sharpe (info) | net max DD % | DSR | role |
|---|---|---|---|---|---|---|
| 252 | 2007-11-22 → 2026-12-03 | -0.35 | 0.17 | -38.7 | 0.033 | pre-registered |
| 21 | 2007-03-09 → 2026-12-03 | -0.5 | 0.16 | -62.2 | 0.006 | reported only |
| 63 | 2007-03-09 → 2026-12-03 | -0.36 | 0.22 | -52.7 | 0.028 | reported only |

## Per year (252-bar book, walk-forward, no fitting)

| year | weeks | return % | Sharpe | max DD % | counted |
|---|---|---|---|---|---|
| 2007 | 6 | -0.94 | None | -2.4 | stub |
| 2008 | 52 | -0.36 | -0.05 | -8.9 | yes |
| 2009 | 52 | -4.64 | -0.91 | -8.1 | yes |
| 2010 | 52 | 1.46 | 0.3 | -5.4 | yes |
| 2011 | 52 | -3.17 | -0.47 | -10.2 | yes |
| 2012 | 53 | -4.84 | -1.19 | -7.5 | yes |
| 2013 | 52 | 3.46 | 0.84 | -3.5 | yes |
| 2014 | 52 | -2.66 | -0.61 | -4.7 | yes |
| 2015 | 52 | 0.53 | 0.09 | -3.9 | yes |
| 2016 | 52 | -7.73 | -2.05 | -9.1 | yes |
| 2017 | 53 | 4.01 | 1.16 | -1.8 | yes |
| 2018 | 52 | -7.58 | -1.84 | -11.0 | yes |
| 2019 | 52 | -5.2 | -1.43 | -4.7 | yes |
| 2020 | 52 | -1.47 | -0.26 | -5.4 | yes |
| 2021 | 52 | -0.49 | -0.1 | -4.5 | yes |
| 2022 | 52 | 1.97 | 0.36 | -4.1 | yes |
| 2023 | 53 | -3.46 | -1.0 | -6.4 | yes |
| 2024 | 52 | 2.12 | 0.49 | -3.3 | yes |
| 2025 | 52 | 1.97 | 0.52 | -3.3 | yes |
| 2026 | 49 | -4.43 | -1.15 | -7.5 | yes |

## Per symbol (252-bar — pre-registered)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.0 | 3.77 | 0.38 | -38.2 | 6.8 | 72.8 | 1.0 | 0.0 | 1.0 | 71.7 | 0.01 |
| XAGUSD | 19.0 | 3.72 | 0.36 | -27.8 | 3.4 | 78.0 | 7.3 | 0.0 | 7.3 | 70.6 | 0.09 |
| BTCUSD | 7.5 | 1.96 | 0.17 | -25.9 | 1.2 | 54.3 | 20.7 | -19.0 | 39.7 | 14.6 | 0.73 |
| ETHUSD | 9.4 | -5.44 | -0.46 | -69.6 | 1.5 | 18.2 | 53.5 | -15.8 | 69.2 | -51.1 | 3.81 |
| SOLUSD | 4.5 | -5.23 | -0.45 | -39.7 | 1.5 | -2.9 | 3.5 | -17.2 | 20.7 | -23.6 | 7.22 |
| EURUSD | 19.0 | -0.95 | -0.1 | -56.9 | 11.7 | 10.8 | 4.7 | -24.2 | 28.9 | -18.1 | 2.68 |
| GBPUSD | 19.0 | -3.12 | -0.32 | -73.1 | 13.3 | -31.6 | 3.7 | -24.0 | 27.7 | -59.3 | 0.88 |
| USDJPY | 19.0 | -0.96 | -0.09 | -98.4 | 13.0 | 41.9 | 4.2 | -55.9 | 60.2 | -18.3 | 1.44 |
| USDCHF | 19.0 | -5.91 | -0.55 | -134.2 | 14.3 | -45.9 | 8.9 | -57.6 | 66.5 | -112.4 | 1.45 |
| USDCAD | 19.0 | -2.66 | -0.27 | -68.8 | 16.9 | -26.4 | 7.1 | -16.9 | 24.0 | -50.5 | 0.91 |
| AUDUSD | 19.0 | -1.71 | -0.17 | -48.6 | 8.6 | -4.4 | 6.2 | -21.8 | 28.0 | -32.4 | 6.29 |
| NZDUSD | 19.0 | -3.8 | -0.38 | -86.1 | 10.5 | -34.1 | 10.5 | -27.6 | 38.1 | -72.2 | 1.12 |
| US30 | 14.5 | -1.63 | -0.16 | -51.9 | 6.0 | 45.4 | 0.8 | -68.2 | 69.0 | -23.7 | 1.52 |
| NAS100 | 14.4 | 1.8 | 0.19 | -28.4 | 3.8 | 76.9 | 0.8 | -50.3 | 51.1 | 25.9 | 0.66 |
| GER40 | 14.5 | -2.06 | -0.2 | -70.4 | 4.5 | 7.8 | 0.6 | -37.0 | 37.6 | -29.9 | 4.85 |
| UK100 | 14.5 | -6.29 | -0.62 | -109.0 | 7.8 | -27.9 | 2.0 | -61.3 | 63.3 | -91.2 | 2.27 |

## Per symbol (21-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | 1.45 | 0.14 | -65.3 | 15.9 | 30.9 | 2.4 | 0.0 | 2.4 | 28.5 | 0.08 |
| XAGUSD | 19.7 | -0.12 | -0.01 | -72.0 | 9.4 | 18.6 | 20.9 | 0.0 | 20.9 | -2.3 | 1.13 |
| BTCUSD | 8.2 | -9.19 | -0.67 | -91.7 | 5.7 | 59.2 | 115.6 | -18.7 | 134.4 | -75.2 | 2.27 |
| ETHUSD | 9.9 | -1.15 | -0.09 | -89.8 | 3.3 | 103.7 | 99.4 | -15.6 | 115.0 | -11.3 | 1.11 |
| SOLUSD | 5.0 | 2.64 | 0.23 | -32.6 | 3.3 | 40.4 | 8.4 | -18.7 | 27.1 | 13.3 | 0.67 |
| EURUSD | 19.7 | -0.33 | -0.03 | -69.0 | 32.1 | 30.7 | 13.0 | -24.2 | 37.2 | -6.5 | 1.21 |
| GBPUSD | 19.7 | -1.29 | -0.13 | -51.7 | 29.7 | 8.5 | 8.7 | -25.2 | 33.8 | -25.4 | 3.99 |
| USDJPY | 19.7 | -4.53 | -0.45 | -100.8 | 32.5 | -14.6 | 11.4 | -63.4 | 74.8 | -89.3 | 5.13 |
| USDCHF | 19.7 | -2.69 | -0.25 | -99.8 | 32.4 | 19.2 | 20.6 | -51.6 | 72.3 | -53.1 | 3.77 |
| USDCAD | 19.7 | -1.37 | -0.14 | -51.8 | 36.0 | 15.0 | 16.2 | -26.0 | 42.1 | -27.1 | 2.81 |
| AUDUSD | 19.7 | -1.27 | -0.13 | -73.2 | 25.7 | 15.6 | 19.4 | -21.3 | 40.7 | -25.1 | 2.61 |
| NZDUSD | 19.7 | -3.64 | -0.36 | -113.8 | 25.3 | -15.3 | 26.7 | -29.8 | 56.5 | -71.8 | 3.7 |
| US30 | 15.1 | -3.61 | -0.34 | -58.2 | 18.6 | 0.2 | 2.5 | -52.1 | 54.7 | -54.5 | 281.36 |
| NAS100 | 15.0 | -0.84 | -0.09 | -38.1 | 13.3 | 28.7 | 2.4 | -38.9 | 41.3 | -12.5 | 1.44 |
| GER40 | 15.2 | -9.5 | -0.92 | -151.5 | 17.2 | -112.7 | 2.3 | -29.0 | 31.3 | -144.1 | 0.28 |
| UK100 | 15.1 | -8.99 | -0.89 | -138.4 | 20.6 | -85.4 | 5.6 | -45.1 | 50.7 | -136.1 | 0.59 |

## Per symbol (63-bar, reported only)

| symbol | years | ann. net % | Sharpe | max DD % | turnover/yr | gross % | spread % | swap % | cost % | net % | cost share |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | 19.7 | 3.96 | 0.4 | -41.0 | 8.6 | 79.5 | 1.3 | 0.0 | 1.3 | 78.2 | 0.02 |
| XAGUSD | 19.7 | -1.46 | -0.14 | -91.6 | 6.9 | -13.6 | 15.3 | 0.0 | 15.3 | -28.9 | 1.13 |
| BTCUSD | 8.2 | -6.91 | -0.54 | -64.8 | 3.5 | 27.2 | 64.7 | -19.1 | 83.8 | -56.5 | 3.08 |
| ETHUSD | 9.9 | -1.74 | -0.14 | -71.2 | 2.1 | 61.4 | 62.7 | -16.0 | 78.7 | -17.2 | 1.28 |
| SOLUSD | 5.0 | -11.47 | -1.0 | -72.2 | 3.0 | -31.4 | 7.6 | -18.7 | 26.3 | -57.7 | 0.84 |
| EURUSD | 19.7 | -0.45 | -0.04 | -75.0 | 21.0 | 25.1 | 8.6 | -25.4 | 34.0 | -8.8 | 1.35 |
| GBPUSD | 19.7 | 1.11 | 0.11 | -51.1 | 20.0 | 53.1 | 6.1 | -25.2 | 31.3 | 21.8 | 0.59 |
| USDJPY | 19.7 | 1.13 | 0.11 | -30.1 | 17.4 | 88.6 | 6.0 | -60.3 | 66.3 | 22.2 | 0.75 |
| USDCHF | 19.7 | -4.95 | -0.46 | -136.3 | 20.2 | -30.1 | 13.3 | -54.3 | 67.6 | -97.7 | 2.25 |
| USDCAD | 19.7 | -2.29 | -0.23 | -85.2 | 25.0 | -9.8 | 11.3 | -24.1 | 35.4 | -45.3 | 3.61 |
| AUDUSD | 19.7 | -2.5 | -0.25 | -77.0 | 16.5 | -15.4 | 12.7 | -21.3 | 34.0 | -49.4 | 2.21 |
| NZDUSD | 19.7 | -3.04 | -0.31 | -90.1 | 15.6 | -13.6 | 16.4 | -30.0 | 46.4 | -60.0 | 3.4 |
| US30 | 15.1 | -4.9 | -0.47 | -85.8 | 12.2 | -12.0 | 1.6 | -60.4 | 62.0 | -74.0 | 5.17 |
| NAS100 | 15.0 | -0.01 | -0.0 | -44.6 | 6.7 | 47.4 | 1.5 | -46.0 | 47.6 | -0.2 | 1.0 |
| GER40 | 15.2 | -3.47 | -0.34 | -53.4 | 9.1 | -18.4 | 1.2 | -33.1 | 34.4 | -52.7 | 1.87 |
| UK100 | 15.1 | -9.51 | -0.94 | -150.4 | 14.6 | -87.1 | 3.9 | -52.9 | 56.8 | -143.9 | 0.65 |

Returns are % of equity at the symbol's own 10% vol target; cost = spread − swap (negative = net swap credit).

## Data provenance and costs (MT5 symbol_info at run time)

| symbol | broker | provenance | rows | start | end | bars/yr | spread pts | swap mode | swap long | swap short | triple day |
|---|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | GOLD.i# | MT5_TERMINAL_REAL | 5195 | 2006-12-10 | 2026-12-02 | 260 | 26 | 0 | -69.5 | 15.07 | 3 |
| XAGUSD | SILVER.i# | MT5_TERMINAL_REAL | 5175 | 2006-12-19 | 2026-12-02 | 259 | 51 | 0 | -12.62 | 2.29 | 3 |
| BTCUSD | BTCUSD# | MT5_TERMINAL_REAL | 2697 | 2018-07-01 | 2026-12-02 | 320 | 1500 | 1 | -2467.73 | -1645.15 | 7 |
| ETHUSD | ETHUSD# | MT5_TERMINAL_REAL | 3225 | 2016-11-07 | 2026-12-02 | 320 | 190 | 1 | -68.66 | -45.77 | 7 |
| SOLUSD | SOLUSD# | MT5_TERMINAL_REAL | 1901 | 2021-09-17 | 2026-12-02 | 365 | 32 | 1 | -5.91 | -5.91 | 7 |
| EURUSD | EURUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-10 | 2026-12-02 | 261 | 22 | 1 | -7.28 | 1.29 | 3 |
| GBPUSD | GBPUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-10 | 2026-12-02 | 261 | 17 | 1 | -3.66 | -3.84 | 3 |
| USDJPY | USDJPY | MT5_TERMINAL_REAL | 5221 | 2006-12-10 | 2026-12-02 | 261 | 26 | 1 | 2.11 | -29.59 | 3 |
| USDCHF | USDCHF | MT5_TERMINAL_REAL | 5221 | 2006-12-10 | 2026-12-01 | 261 | 26 | 1 | 4.83 | -14.09 | 3 |
| USDCAD | USDCAD | MT5_TERMINAL_REAL | 5222 | 2006-12-10 | 2026-12-01 | 261 | 30 | 1 | 2.11 | -10.11 | 3 |
| AUDUSD | AUDUSD | MT5_TERMINAL_REAL | 5221 | 2006-12-10 | 2026-12-01 | 261 | 25 | 1 | -0.46 | -3.75 | 3 |
| NZDUSD | NZDUSD | MT5_TERMINAL_REAL | 5220 | 2006-12-10 | 2026-12-01 | 261 | 28 | 1 | -4.19 | -0.79 | 3 |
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
| XAUUSD | 0.01 | 3665 | 145 | 9 | 25.3 | UNAFFORDABLE |
| XAGUSD | 0.01 | 2281 | 78 | 5 | 29.4 | UNAFFORDABLE |
| BTCUSD | 0.01 | 573 | 89 | 6 | 6.5 | UNAFFORDABLE |
| ETHUSD | 0.02 | 32 | 74 | 5 | 0.4 | affordable |
| SOLUSD | 0.05 | 34 | 76 | 5 | 0.4 | affordable |
| EURUSD | 0.01 | 1082 | 761 | 48 | 1.4 | UNAFFORDABLE |
| GBPUSD | 0.01 | 1296 | 779 | 49 | 1.7 | UNAFFORDABLE |
| USDJPY | 0.01 | 1000 | 615 | 38 | 1.6 | UNAFFORDABLE |
| USDCHF | 0.01 | 995 | 609 | 38 | 1.6 | UNAFFORDABLE |
| USDCAD | 0.01 | 999 | 981 | 61 | 1.0 | UNAFFORDABLE |
| AUDUSD | 0.01 | 663 | 531 | 33 | 1.2 | UNAFFORDABLE |
| NZDUSD | 0.01 | 543 | 593 | 37 | 0.9 | affordable |
| US30 | 0.1 | 5101 | 238 | 15 | 21.4 | UNAFFORDABLE |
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
