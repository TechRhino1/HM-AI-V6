# Position-monitor layer replay 2026-11-25

301 closed live demo trades (2026-09-25 to 2026-11-24, `D:/HM_V5.0/HM_Algo_5.0/data/jarvis_history.db` read-only), each replayed on its real MT5 M1 bars: 48 h of trading bars from entry (so Friday entries carry through the real Friday-close to Monday-open gap), adverse extreme before favourable inside a bar, a gap through the stop fills at the bar open, SELL paths at the ask (bar spread), layer market closes at the bar close (TP-zone harvest at the zone edge). Costs are spread and gaps only: no commission or extra slippage, and the broker min stop distance uses today's `trade_stops_level`/`trade_freeze_level`. 54 more trades (2026-09-25 to 2026-10-09) are excluded: the first M1 bar after the recorded entry already opens beyond the stop, so the recorded entry/time does not match the broker's bars (the earlier live-trade report scored these at exactly -1R).

**Baseline** = live core: `institutional_lock`, hold list ['BTCUSD', 'ETHUSD', 'SOLUSD'] to the original stop/target. **Variant** = baseline + one layer. Halves are chronological by entry (H1 = first 150 trades). Affected = trades whose R changes.

Baseline: total +94.5R, expectancy +0.314R, H1 +26.9 / H2 +67.6, top-decile share 39%, MaxDD 20.2R. (Recorded actual exits on the same trades: -20.7R.)

| Layer | Affected | Exp R base -> variant | Delta R | Delta H1 | Delta H2 | Delta / affected | Top-decile share | MaxDD base -> variant | DSR | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| news_floor | 1 | +0.314 -> +0.317 | +0.8 | +0.8 | +0.0 | +0.844 | 39% | 20.2 -> 20.2 | nan | **KEEP SHADOW** |
| news_bank | 5 | +0.314 -> +0.303 | -3.3 | -3.3 | +0.0 | -0.663 | 39% | 20.2 -> 20.2 | 0.08 | **KEEP SHADOW** |
| weekend_floor | 2 | +0.314 -> +0.309 | -1.6 | +0.0 | -1.6 | -0.778 | 39% | 20.2 -> 20.2 | nan | **KEEP SHADOW** |
| weekend_bank | 0 | +0.314 -> +0.314 | +0.0 | +0.0 | +0.0 | +0.000 | 39% | 20.2 -> 20.2 | nan | **KEEP SHADOW** |
| tp_zone_harvest | 46 | +0.314 -> +0.332 | +5.4 | +1.6 | +3.8 | +0.117 | 38% | 20.2 -> 13.9 | 0.11 | **KEEP SHADOW** |
| scalp_stagnation | 28 | +0.314 -> +0.282 | -9.7 | +0.0 | -9.7 | -0.346 | 42% | 20.2 -> 18.5 | 0.00 | **KEEP SHADOW** |

PROMOTE needs Delta > 0 in both halves, >= 30 affected trades and DSR > 0.95. DSR is the deflated Sharpe (`jarvis/learning/deflated_sharpe.py`) of the per-trade improvement (variant - baseline) over the affected trades, against the expected best of 6 trials (the layers tested here) with the variance of their improvement Sharpes. Top-decile share = share of the variant's gross winning R made by its best 10% of trades.

## Delta R by style (affected trades in brackets)

| Layer | DAY_TRADING (n=22) | H4_SWING (n=1) | SCALP (n=37) | SWING (n=8) | UNTAGGED (n=233) |
|---|---|---|---|---|---|
| news_floor | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.8 (1) |
| news_bank | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) | -3.3 (5) |
| weekend_floor | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) | -1.6 (2) |
| weekend_bank | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) |
| tp_zone_harvest | -0.0 (1) | +0.0 (0) | +1.9 (5) | +0.0 (0) | +3.5 (40) |
| scalp_stagnation | +0.0 (0) | +0.0 (0) | -9.7 (28) | +0.0 (0) | +0.0 (0) |

## Delta R by asset class (affected trades in brackets)

| Layer | COMMODITY (n=46) | CRYPTO (n=157) | FOREX (n=91) | INDEX (n=7) |
|---|---|---|---|---|
| news_floor | +0.0 (0) | +0.0 (0) | +0.8 (1) | +0.0 (0) |
| news_bank | +0.0 (0) | -4.6 (4) | +1.3 (1) | +0.0 (0) |
| weekend_floor | +0.0 (0) | +0.0 (0) | -1.6 (2) | +0.0 (0) |
| weekend_bank | +0.0 (0) | +0.0 (0) | +0.0 (0) | +0.0 (0) |
| tp_zone_harvest | +0.7 (1) | +6.8 (41) | -2.1 (4) | +0.0 (0) |
| scalp_stagnation | -1.2 (3) | -12.7 (17) | +2.6 (3) | +1.6 (5) |

## Entry quality: MFE / MAE (ATR(14, H1) units) and edge ratio at fixed M1 bar counts

Mean MFE / mean MAE over the first k bars after entry; edge ratio > 1 means entries move further for than against. Exits do not affect it.

| Symbol | n | MFE / MAE / edge @15 bars | @60 bars | @240 bars |
|---|---|---|---|---|
| BTCUSD | 55 | 0.25 / 0.32 / 0.76 | 0.47 / 0.46 / 1.01 | 1.21 / 0.87 / 1.39 |
| ETHBTC | 9 | 0.01 / 2.40 / 0.00 | 0.09 / 2.49 / 0.04 | 0.41 / 3.11 / 0.13 |
| ETHUSD | 69 | 0.19 / 0.41 / 0.46 | 0.48 / 0.65 / 0.74 | 1.15 / 0.98 / 1.17 |
| EURUSD | 52 | 0.40 / 0.39 / 1.03 | 0.56 / 0.74 / 0.76 | 1.31 / 1.34 / 0.98 |
| GBPUSD | 23 | 0.51 / 0.41 / 1.23 | 0.68 / 0.78 / 0.87 | 1.24 / 1.60 / 0.78 |
| GER40 | 2 | 0.37 / 0.42 / 0.89 | 0.37 / 1.18 / 0.32 | 1.36 / 1.38 / 0.99 |
| NZDUSD | 1 | 0.20 / 0.10 / 1.91 | 0.21 / 0.37 / 0.56 | 0.21 / 1.08 / 0.19 |
| SOLUSD | 24 | 0.11 / 0.82 / 0.14 | 0.28 / 1.04 / 0.27 | 0.94 / 1.44 / 0.65 |
| UK100 | 4 | 0.40 / 0.57 / 0.70 | 0.45 / 1.16 / 0.39 | 1.14 / 1.53 / 0.74 |
| US30 | 1 | 0.31 / 0 / - | 0.31 / 0.52 / 0.61 | 0.37 / 0.64 / 0.57 |
| USDCAD | 8 | 0.11 / 0.71 / 0.16 | 0.18 / 1.21 / 0.15 | 0.67 / 1.67 / 0.40 |
| USDJPY | 7 | 0.21 / 0.28 / 0.76 | 0.32 / 0.69 / 0.46 | 1.03 / 1.51 / 0.69 |
| XAUUSD | 46 | 0.27 / 0.31 / 0.90 | 0.48 / 0.44 / 1.09 | 1.00 / 1.04 / 0.97 |

| Style | n | MFE / MAE / edge @15 bars | @60 bars | @240 bars |
|---|---|---|---|---|
| DAY_TRADING | 22 | 0.36 / 0.45 / 0.80 | 0.61 / 0.96 / 0.63 | 0.91 / 1.48 / 0.61 |
| H4_SWING | 1 | 0.00 / 0.57 / 0.00 | 0.04 / 0.66 / 0.06 | 0.04 / 2.90 / 0.01 |
| SCALP | 37 | 0.18 / 0.41 / 0.44 | 0.36 / 0.76 / 0.47 | 0.85 / 1.23 / 0.69 |
| SWING | 8 | 0.24 / 0.29 / 0.81 | 0.31 / 0.58 / 0.53 | 0.62 / 1.63 / 0.38 |
| UNTAGGED | 233 | 0.27 / 0.49 / 0.56 | 0.48 / 0.70 / 0.68 | 1.20 / 1.17 / 1.02 |

## Data limits

- News layers: the only recorded calendar with exact historical release times is `data/news_history_usd.json` (USD NFP / CPI / FOMC, built from BLS and Fed schedules). 2 of those releases fall inside the replayed trades' windows; news_floor changed 1 trades and news_bank 5. The live feed also de-risks on other HIGH events (EUR, GBP, JPY, ... and other USD releases) whose historical times were not recorded, so that part of both news layers is UNTESTABLE and no time was invented for it.
- Weekend layers exclude crypto (it trades through the weekend); the live `_weekend_verdict` does not.
- weekend_floor is replayed for any trade >= 0.05R on Friday evening, including those >= 0.9R that the live code would hand to weekend_bank instead.
- Trades are scored over their first 48 trading hours, as in the earlier live-trade exit research; a trade still open then is marked at that bar's close.

Re-run: `python tools/exit_research.py --monitor-layers <out.md> [db]`.
