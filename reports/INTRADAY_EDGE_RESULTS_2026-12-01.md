# Intraday edge study: results (2026-12-01)

Pre-registration: `reports/INTRADAY_EDGE_PREREG_2026-12-01.md`. Tool: `tools/intraday_edge_study.py`.
Real XM MT5 M5 bars: FX and indices 2011-12-05 → 2026-12-01, BTCUSD from 2013, ETHUSD from 2016,
SOLUSD from 2021. Holdout 2025-12-01 onward. Net = real per-bar spread + 0.5 pip slippage.

**Corrected 2026-12-01 (after the first results):** XM history records spread = 0 for years on many
symbols (GER40 to 2021, NAS100/US30/UK100 to 2015, gold and silver to 2018, early crypto), which the first
run charged as free. Zero spreads are now filled with the symbol's median recorded spread as a fraction
of price (`strategy_lab.fill_missing_spread`); this only raises cost. Numbers below are the corrected run.

## Verdict: all three rejected at this broker's costs

| Study | gross train (bp/trade) | net train | net holdout | years net + | Accept |
|---|---|---|---|---|---|
| S1 index opening-range breakout (n 9,252 / 1,019) | **+1.84, t +3.35** | +0.03, t +0.05 | +0.96, t +0.61 | 5/11 | no |
| S2 London 4pm fix reversal (n 24,760 / 1,791) | **+0.42, t +2.73** | −2.08, t −13.5 | −2.28, t −4.76 | 2/16 | no |
| S3 crypto 08:00 UTC reversal (n 6,462 / 1,092) | −11.9, t −2.92 | −312.5 | −22.4 | 0/11 | no |

S1 and S2 reproduce the published effects **before costs** on this broker's own prices; XM's spread is
larger than the effect. S3 has no gross effect here, and XM's early crypto spreads are hundreds of bp
per round trip, so it would fail even with one.

## Cost what-if (report only; acceptance stays at the real spread)

| Cost vs XM today | S1 net train | S1 net holdout | S1 years + | S1 Accept | S2 net train |
|---|---|---|---|---|---|
| 100% | +0.03bp, t +0.05 | +0.96bp | 5/11 | no | −2.08bp |
| 50% | +0.93bp, t +1.70 | +1.56bp | 7/11 | no | −0.83bp |
| 25% | +1.39bp, t +2.53 (+0.086R) | +1.86bp | 8/11 | **yes** | −0.21bp |

The index ORB would pass every pre-registered rule if a round trip cost about a quarter of what XM
charges today (≈0.4bp all-in, roughly one index point on NAS100). That is an account/venue question,
not a code change.

## Root cause for the whole system
Every effect found so far, on this book and in the literature, is a few basis points per trade before
costs. XM's spread on the traded symbols is the same size or larger, and its swap kills multi-day
holding (`TSMOM_STUDY_2026-11-29`). No signal tested here survives those costs.

## What would change the answer
1. A lower-cost execution venue (raw-spread/commission account or index futures) with all-in round-trip
   cost ≤ ~0.4bp on the indices, then the ORB built as a switchable style and forward-tested on demo.
2. Until then, the switches that cut losses (filter A, the SCALP switches) limit damage; they do not
   create an edge.

Sources: Zarattini & Aziz, "Can Day Trading Really Be Profitable?" (SSRN 4416622); an MQL5 replication
(gross reproduced, net ≈ 0); Krohn, Mueller & Whelan, "FX Premia Around the Clock"; Bank of Canada
SWP 2021-48; MDPI JRFM 19(9):692 (crypto session reversal).
