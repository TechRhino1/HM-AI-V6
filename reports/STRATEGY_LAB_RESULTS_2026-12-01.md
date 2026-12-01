# Strategy lab: results (2026-12-01)

Pre-registration: `reports/STRATEGY_LAB_PREREG_2026-12-01.md`. Tool: `tools/strategy_lab.py`; per-symbol
detail (every block's chosen configuration and return) in `reports/strategy_lab_results.json`.
72 configurations per symbol (Donchian, MA cross, TSMOM, Connors RSI(2), Bollinger reversion; both sides and
long only; H1, H4, D1), real XM M5 bars 2011-2026, net of real spread, slippage and today's swap.
Each 12-month block trades the configuration with the best net Sharpe over the 3 blocks before it.

**Correction made after the first run:** XM history records spread = 0 for years on many symbols (gold
and silver to 2018, GER40 to 2021, the other indices to 2015, early crypto). Those bars were first charged
as free; they are now filled with the symbol's median recorded spread as a fraction of price
(`fill_missing_spread`), which only raises cost. Acceptance rules unchanged. Results below are corrected.

## Verdict: 0 of 16 symbols pass; nothing is deployed

| Symbol | OOS ann. | OOS t | OOS blocks + | Holdout | Why rejected |
|---|---|---|---|---|---|
| XAUUSD | +15.69% | **+5.44** | 7/11 | −8.10% | holdout negative (selection switched to D1 BOLL; H1 Donchian made +26.7% gross that year) |
| ETHUSD | +31.54% | +1.60 | 5/7 | −7.52% | t < 2, holdout negative |
| SOLUSD | +35.86% | +1.06 | 1/2 | +0.90% | t < 2, 1 of 2 blocks |
| AUDUSD | +2.64% | +1.48 | 7/11 | −4.84% | t < 2, holdout negative |
| BTCUSD | +10.78% | +0.84 | 6/10 | −1.39% | t < 2, holdout negative |
| NAS100 | +2.90% | +0.75 | 7/11 | +2.33% | t < 2 |
| GER40 | +2.47% | +0.65 | 7/11 | +1.63% | t < 2 |
| UK100 | +1.95% | +0.60 | 8/11 | +6.59% | t < 2 |
| US30 | +0.59% | +0.16 | 7/11 | −20.74% | t < 2, holdout negative |
| USDCAD | +0.32% | +0.25 | 7/11 | −5.39% | t < 2, holdout negative |
| NZDUSD | +0.05% | +0.02 | 4/11 | −5.39% | all |
| USDCHF | −0.02% | −0.01 | 6/11 | +1.68% | OOS ≤ 0 |
| USDJPY | −0.15% | −0.11 | 6/11 | −1.39% | all |
| EURUSD | −0.26% | −0.21 | 2/11 | +2.06% | OOS ≤ 0 |
| GBPUSD | −1.06% | −0.58 | 5/11 | +4.82% | OOS ≤ 0 |
| XAGUSD | −5.04% | −1.05 | 4/11 | −28.27% | all |

Returns are per unit of notional. Gold's out-of-sample strength is real price data (checked: its largest
moves are the April 2013 crash, the Brexit vote and the August 2021 flash crash), but it comes mostly from
2015-2017, and choosing the best of 72 every year chased noise.

## Exploratory (not pre-registered): the 16-symbol book
Every symbol trading its own walk-forward choice, each scaled to 10% trailing volatility, equal weight:
OOS 2015-2025 +1.12% a year, Sharpe +0.31, t +1.11; holdout −1.93%. Diversification does not rescue it.

## Conclusion
With trend, momentum, mean-reversion and breakout rules at three timeframes, chosen per symbol and
re-chosen every year, no symbol on this XM account shows an edge that survives costs and a final unseen
year. Together with the earlier studies (TSMOM D1, last-half-hour momentum, the D1 trend gate, the
intraday ORB / fix / crypto studies), the binding constraint is the cost of trading on this account. The
only lead that passes every rule is the index 5-minute ORB at about 25% of XM's cost
(`INTRADAY_EDGE_RESULTS_2026-12-01.md`): a lower-cost execution venue is the lever, not more strategies.
