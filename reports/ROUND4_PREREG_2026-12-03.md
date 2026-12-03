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
