# Calendar / flow edges: pre-registration (written 2026-12-01, before any of these rules is run)

## Why these three
Ranked by a literature + GitHub search (no GitHub repo had verified out-of-sample or live results; the papers below
do). Each is short-hold or intraday, so it pays few or no swap nights, and each has a documented, flow-based reason.
Rules are copied from the sources; nothing below is chosen on XM data.

## Rules (broker clock = New York + 7 h, so 00:00 = the 17:00 NY rollover)
- **R-ECB** (Breedon & Ranaldo, JMCB 2013; Krohn, Mueller & Whelan, J. Finance 2024): EURUSD short from 02:00 to
  08:15 New York time (the ECB fix), every weekday. Flat otherwise; never held through a rollover.
- **R-TOM** (Etula, Rinne, Suominen & Vaittinen, RFS 2020, "Dash for cash"; US version reported decayed, so US indices
  are excluded): long every non-US index CFD over the last 4 and first 3 trading days of each month. Each index
  scaled ex ante to 10% annual volatility (trailing 126-day), capped at 5x; book = equal weight.
- **R-GOLDASIA** (CBS thesis 2019; World Gold Council session data): gold long from 18:00 to 03:00 New York time
  (01:00–10:00 broker; the London open), every weekday. Flat otherwise.

## Data and costs
Real XM M5 (EURUSD, XAUUSD, 2011–2026) resampled to 15 minutes; real XM D1 for the 19 non-US index CFDs with at
least 3 years. Costs as tools/strategy_lab.py: half the bar spread + 0.25 pip per unit of position change (zero
spreads filled with the symbol's median), today's swap on every rollover held, triple on the triple day.

## Acceptance (each rule on its own; all must hold)
1. Net daily mean > 0 with t ≥ 2.0 over all available history (R-TOM: the book).
2. Net positive in ≥ 60% of calendar years.
3. Net positive over the last 12 months (2025-12-01 → 2026-11-30).
4. Net positive since 2019-01-01 (the edge has not decayed away).
5. With spread and swap charges doubled, t ≥ 1.0.
6. R-TOM only: ≥ 55% of the indices net positive.
Pass → demo forward test (shadow on every symbol, real 0.01-lot orders where the risk policy allows), like the index
dip-buy test. Fail → reported and dropped, no variants.

## Result (run 2026-12-01, `python tools/calendar_edge_study.py`; raw: `reports/calendar_edges_results.json`)

| rule | ann. % (unit) | t | years + | last 12 m | since 2019 | t, 2x cost | verdict |
|---|---|---|---|---|---|---|---|
| R-GOLDASIA | +6.64 | 3.40 | 11/16 | +15.26% | +75.69% | 2.18 | **ACCEPT** |
| R-ECB | negative | < 2 | < 60% | −5.21% | −23.53% | < 1 | rejected: +1–9%/yr 2011–16, negative every year since 2019 (decayed) |
| R-TOM | −0.06 | −0.05 | 9/16 | +5.98% | +9.01% | −1.30 | rejected (12/19 indices positive, book flat) |

R-GOLDASIA checks: the window earned +144% (log) over 2011–2026 while the rest of the day lost −70%; in 2015 gold
fell yet the window made +14%, so it is not gold's drift. Recorded entry spread median $0.15 vs today's $0.26:
the 2x-cost run covers today's spread. Risk at XM minimum size: 0.01 lot = 1 oz ≈ $3,600 = 8x a $450 account;
historic worst day −5.2% (≈ −$188 at 0.01 lot), max drawdown −11% (≈ −$400). The account's 2.5% min-lot risk cap
therefore blocks real orders; deployed as a shadow forward test on demo (`jarvis/forward_tests/gold_asia.py`,
`forward_tests.gold_asia`), real 0.01-lot orders only if the risk policy allows.
