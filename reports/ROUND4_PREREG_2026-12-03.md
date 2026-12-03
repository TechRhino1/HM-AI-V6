# Round 4 pre-registration: paper-only forward tests of published rules (2026-12-03)

Written before any code. Operator request 2026-12-03: "add GitHub-sourced strategies as paper-only forward
tests on live demo prices". The 2011-2026 history is spent (about 230 rule sets tested on it), so these rules
get **no backtest**: the only evidence is the forward journal at the live ask/bid.

No rule here sends an order. Code: `jarvis/forward_tests/paper_lab.py`. Journals:
`data/forward_tests/lab_<rule>_shadow.jsonl`.

## Rules (fixed; no variants, no parameter changes after today)

Entry = first fresh tick within 30 minutes after the entry time (a missed window skips that day).
Exit = first fresh tick at or after the exit time. Longs book ask -> bid, shorts bid -> ask, plus the
symbol's swap per rollover crossed. No stops.

| Rule | Symbol | Side | Entry | Exit | Condition | Source |
|---|---|---|---|---|---|---|
| eurusd_ny_long | EURUSD# | long | Mon-Fri 16:00 London | 16:55 New York same day | none | Breedon & Ranaldo 2013; quantrocket-codeload/fx-bizday |
| eurusd_eu_short | EURUSD# | short | Mon-Fri 08:00 London | 16:00 London | none | same |
| btc_weekend_high | BTCUSD# | long | Fri 16:00 New York | Mon 10:00 New York | bid >= highest of the last 10 completed D1 closes | Quantpedia, BTC overnight sessions |
| btc_late_utc | BTCUSD# | long | daily 21:00 UTC | 23:00 UTC | none | Quantpedia, seasonality of Bitcoin |
| us500_turnaround_tue | US500Cash# | long | Mon 16:00 New York | Tue 16:00 New York | bid <= 0.99 x last completed D1 close | QuantifiedStrategies (second-hand) |
| wti_thu_fri | OILCash# | long | Thu 14:30 New York | Fri 14:30 New York | none | QuantifiedStrategies (second-hand); Meek & Hoelscher 2023 |

Deviations from the sources, fixed now: EURUSD exits 16:55 New York, not 17:00 (the rollover spread);
"Friday's close" for US500 is the broker D1 close (about 17:00 New York), not the 16:00 cash close.

## Known before the first trade (2026-12-03 live quotes)

- EURUSD# spread 1.1 bp (~1.2 pip); the published break-even is ~0.7 pip. Expect the EURUSD rules to lose.
- BTCUSD# spread 2.8 bp and long swap ~4.6 bp a night, charged every day. `btc_late_utc` crosses the
  17:00 New York rollover in winter; the published gross edge is ~9 bp a trade.
- Natural gas EIA-day short was dropped unbuilt: NGASCash# spread is 50 bp against a published ~34 bp edge.

## Verdict rule

Read once on 2027-03-03 and once on 2027-06-03 (`python -m jarvis.forward_tests.paper_lab`). A rule passes
only with >= 30 closed trades, mean net > 0 and t >= 2.0. With six rules, one pass by luck is likely (~13%
each look), so a pass earns only a fresh pre-registered check and an operator decision; nothing here ever
switches itself to real orders. A rule with t <= -2.0 after 30 trades is removed.

## Addendum 1 (2026-12-03, before any live row): nas100_noise_band

Operator decision 2026-12-03 ("Yes, paper only") after Round 5 (reports/ROUND5_RESULTS_2026-12-03.md). The
noise-band rule of reports/ROUND5_PREREG_2026-12-03.md on US100Cash# only, session 09:30-16:00 New York,
unchanged (14-session band, decisions at HH:00 / HH:30, flat at the close, no stop). Paper journal
`data/forward_tests/lab_nas100_noise_band_shadow.jsonl`; code `paper_lab.NoiseBandPaper`. A decision not
acted on within 3 minutes is skipped.

This symbol was picked after seeing Round 5 (the 5-index book failed; NAS100 alone was +46%), so its history
counts for nothing. Same verdict rule and dates as above, on the forward journal only.

## Addendum 2 (2026-12-04, before any live row): usdjpy_st20_4

Named as "the one variant worth a shadow run" in reports/STYLE_REDESIGN_RESULTS_2026-12-02.md. It did not pass
there (holdout −0.30), and it was picked after seeing that history, so the history counts for nothing.

Rule: the live USDJPY rule (`jarvis/forward_tests/usdjpy_carry.py`: H1 SuperTrend, long only, band ratchet
stop, stop to entry at +1R) with period 20 and multiplier 4 instead of 10 and 3. Nothing else differs. Paper
only: built with `real=False`, which returns before any order code. Journal
`data/forward_tests/lab_usdjpy_st20_4_shadow.jsonl`. Same verdict rule and dates as above.

## Addendum 3 (2026-12-04, before any live row): IBS limit-then-chase fill

From reports/LOWTF_RESEARCH_2026-12-02.md, next step 2. It failed the holdout there at every setting, and its
backtest fills were on touch, so this is a measurement of the fill, not a rule that passed.

At every IBS shadow entry (US500, US100, UK100, GER40) the journal row also records `alt_entry`:
- limit = entry ask − 0.5 × Wilder ATR14 of completed M5 bars;
- window = the 6 completed M5 bars after the bar that was forming at entry (that bar is skipped);
- filled at the limit if any window bar's bid low + the entry spread ≤ the limit (`alt_filled` true);
- otherwise the window's last bid close + the entry spread (the "chase").
The exit is the live rule's exit. `alt_entry` is empty when the trade closed or the engine was down before
the window completed.

Read once after 60 resolved signals: mean of (entry_ask − alt_entry) / entry_ask, with a t-stat. It changes
the live fill only with t ≥ 2.0 and an operator decision. Nothing switches itself.

## Scalping screen (2026-12-04): nothing new is registered

Screen fixed before the search: the published gross edge per trade must be at least 3 × the measured XM
spread (US100 0.71 bp, gold 0.71 bp, US30 0.78 bp, USDJPY 0.87 bp, US500 and GER40 0.88 bp, EURUSD 1.02 bp,
BTC 2.64 bp, ETH 12 bp; snapshot 2026-12-03).

| Rule | Source | Published gross edge | Needed | Result |
|---|---|---|---|---|
| Overnight drift, S&P 500 futures | NY Fed Staff Report 917 | 1.48 bp a day | 2.6 bp | fails the screen |
| VWAP trend, QQQ | Zarattini & Aziz 2023 (SSRN 4631351) | per trade not published; turnover about 2,100% in an independent replication, which did not reproduce the result | — | dropped: XM index CFDs have no real volume, so VWAP cannot be computed from real data |
| Long-only gold trend with ATR stops | arXiv 2511.08571 | 6.0 bp gain per active day; its own cost table turns negative at 1.5 × 0.7 bp | — | dropped: multi-day long gold pays XM's swap; about 40 gold trend variants already failed here |
| BTC / ETH session reversal | J. Risk Financial Manag. 19(9) 692 | not read (the page refused the fetch) | 7.9 bp / 36 bp | not built: no rule is registered from a paper that was not read |
| Intraday momentum, FTSE / EuroStoxx futures | Gao, Han, Li, Zhou | same family as the half-hour rule that tested negative here (t −2.15) | — | already rejected |

Already tested and rejected on this account's data, so not eligible: opening-range breakout, first-hour
continuation, London 4pm fix reversal, crypto 08:00 reversal, noise-band momentum (5-index book), turn of the
month, pre-FOMC, month-end FX, gold PM fix, M5 Bollinger/trend scalps.
