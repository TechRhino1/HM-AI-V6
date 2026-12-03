# Preregistration: traded-instrument re-run (cost audit addendum), written before any code or data change

Written 2026-12-03, after `reports/COST_AUDIT_2026-12-03.md` section A1, on the user's instruction
"Yes, fix and re-run". It supersedes nothing: the first cost-fixed run (`D:\HM_V5.0\research_out\phase_a_costfix`,
`reports/TSMOM_STUDY_COSTFIX_2026-12-03.md`) stays as published, and both runs are reported.

## Defect being corrected (verified before this document)

For the 7 FX majors (EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF, NZDUSD), the research data came from
XM's plain symbols, not the `#` Ultra Low symbols the account trades:
- the 15-year M5 files (`*_M5_5475d`)
- the M1-since-2015 files (`*_M1_full`)
- the specs in `real/broker_specs.json`

Evidence:
- Manifests record `broker_symbol` EURUSD vs EURUSD#.
- The plain symbols have swap_mode 1 and a current spread of 21 points (EURUSD). The `#` symbols have swap_mode 0
  and 11 points.
- All 7,041 account deals are on `#` symbols.
- Metals, indices and crypto already use the traded symbols, and the D1 files are already `#`.

Root cause: `jarvis/data/mt5_history.resolve_broker_symbol` returns the canonical name whenever the broker lists
it. `jarvis/data/broker_symbols.BROKER_ALIASES`, the account's own alias list, puts `EURUSD#` first.

## Fix (the only code change)

`mt5_history.resolve_broker_symbol` tries `BROKER_ALIASES[symbol]` in order before the canonical name. Its
contract is unchanged: it returns the input symbol on failure, and it is still a separate function. The live
engine does not use this resolver (it imports only `SyntheticDataError` from the module). A unit test pins the
order.

## Data (real MT5 bars only; nothing generated)

- New root `D:\HM_V5.0\market_traded`, a copy of `D:\HM_V5.0\HM_scalp_impl\data\market`. The originals are
  never modified, so the earlier results stay reproducible.
- In the copy, for the 7 FX majors only:
  - `*_M5_5475d` is re-fetched from the `#` symbol, from the same start (2011-12-05).
  - `*_M1_full` is re-fetched from 2015-01-01.
  - Both use `tools.research.fetch_history` (provenance MT5_TERMINAL_REAL).
  - `real/broker_specs.json` FX entries are replaced from `symbol_info("<SYM>#")`. The FX swap mode becomes 0.
- XM recorded spread 0 on `#` symbols before about 2019 (probe: EURUSD# M5 spread 0 in 2012 and 2015, 6 in
  2019). The loader's existing `fill_missing_spread` fills those zeros from the symbol's own median relative
  spread, as it already does for gold before 2019. This is the one material assumption of the re-run: pre-2019
  FX costs are the `#` symbol's later median spread, not a recorded one. Reported as such.

## Runs (once each; no change after results)

1. Phase A families S1 S2 S3 S4 S5 D1 D2 W2 H1 H2 X1 X2 SLEEVES. Command:
   `HM_MARKET_DATA=D:\HM_V5.0\market_traded HM_RESEARCH_OUT=D:\HM_V5.0\research_out\phase_a_traded`. Then
   `tools.research.verdict`.
2. `tools/tsmom_study.py`, which fetches D1 from the terminal through the fixed resolver. Its
   `symbol_info` (`#`) gives swap mode 0 for FX. Report: `reports/TSMOM_STUDY_TRADED_2026-12-03.md`.

## Acceptance (unchanged)

- Phase A: the preregistered gates of `reports/STYLE_REDESIGN_PREREG_2026-12-02.md` (`tools/research/verdict.py`).
- TSMOM: book DSR ≥ 0.95, ≥ 60% of counted years positive, and net positive on ≥ half the symbols.
- A pass here is still research evidence, not deployment. Every result is reported, passes and fails alike.
- Trials so far are counted in the deflated statistics as each tool already does. This run adds no new configs.

## Not re-run (stated limits)

- The development exit study and the diagnostic counterfactual. Their FX shorts were priced with plain-symbol
  spreads, which is conservative. The diagnostic period was already consumed, so it is not re-opened.

## Amendment A (before the freeze and before any study ran): AUDUSD# / NZDUSD# history depth

The `#` fetch showed MT5 serves no intraday history for AUDUSD# and NZDUSD# before 2018-10: about 260 bars a
year, one per day, against about 74,000 M5 bars a year after that. The other 5 majors are dense from 2011.
Over the overlap, `#` and plain closes differ by a median of 0.4 pip (AUD) and 0.6 pip (NZD), so it is the same
price feed.

For those two pairs only, before the first broker day with at least 200 `#` M5 bars (and the same cut for M1):
- the bars are the plain symbol's real bars, with `spread` set to 0, so the loader's existing
  `fill_missing_spread` prices them at the `#` median relative spread;
- the sparse daily `#` rows before the cut are dropped;
- the manifest records the cut and both sources.

This keeps the sample identical to the first cost-fixed run, so the re-run isolates the cost correction. No
price is generated.
