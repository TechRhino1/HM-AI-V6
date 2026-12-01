# Fresh-universe test: results (2026-12-01)

Pre-registration: `reports/FRESH_UNIVERSE_PREREG_2026-12-01.md`. Tool: `tools/fresh_universe_test.py`;
detail in `reports/fresh_universe_results.json`. Real XM Ultra Low M5 bars for 37 symbols no earlier study
used (kept in `data/market/research/`, outside the traded registry), same cost and swap model as the lab.

## Verdict: both rules rejected

| Rule | Fresh symbols | Symbols net + | Book ann. (10% vol each) | Book t | Years + | Last 12 months | Accept |
|---|---|---|---|---|---|---|---|
| R-IDX: D1 Bollinger 50/2.5 long-only | 19 (2 dropped, < 3 years) | **18/19** | +1.68% | +0.95 | 9/16 | **+14.08%** | no (t, years) |
| R-TREND: H1 Donchian 20 | 16 | 0/16 | −11.41% | −14.40 | 4/16 | −24.28% | no |

- **R-TREND does not generalise.** Gold's hourly breakout result (lab OOS t +5.4) is specific to gold. On oil,
  gas, platinum, palladium and 11 coins it loses everywhere: XM's spreads on those instruments are far
  larger than an hourly breakout earns. The origin symbols (gold, silver, BTC, ETH, SOL) together lose too.
- **R-IDX is the most consistent effect found in this work, but too weak to accept.** It made money on
  18 of 19 indices it had never seen (net of spread and swap) and on 17 of them in the last 12 months.
  But the book earns about 1.7% a year at 10% volatility per index (Sharpe 0.24), with losing years
  (2012, 2018, 2020, 2025), and indices are correlated, so 18/19 is not 18 independent results. On its
  four origin indices it passes in-sample (t +2.19, 13/16 years), which is why it was chosen; on unseen
  indices it does not reach t ≥ 2.

## Bug fixed during this test
`jarvis/data/mt5_history._category_of` classified any unregistered 6-letter name ending in USD as FX, so
the real weekend bars of ADAUSD, DOTUSD, LINKUSD, DOGEUSD, XLMUSD, EOSUSD, DASHUSD and ETCUSD were rejected
as impossible and the fetch failed. It now asks the broker's symbol path ("Cryptocurrencies/...") first.

## Conclusion
Across this session: the current engine (all styles), three SCALP fixes, three published intraday
strategies, 72 walk-forward configurations on 16 symbols and two fixed rules on 37 unseen symbols. On
this XM Ultra Low account, nothing clears a pre-registered out-of-sample bar after real costs. The only
consistently positive effect is buying deep daily dips in equity indices, and it is small.
