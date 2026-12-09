# Round 8 pre-registration: SMC sweep near-misses on unseen history (2026-12-09)

Written before any return from these cells on this data is computed. Only a mechanics check was run first: setup
counts and dates, no R. The code, this file and the bar files are hashed into
`research_out/prereg/FREEZE_2026-12-09b.json` before the single run. Nothing below changes after the run. Operator
choice 2026-12-09: "Clean re-test (Recommended)".

## Why these rules
`reports/SMC_ENTRY_EXIT_RESEARCH_2026-11-17.md` (`tools/smc_research.py`) tested about 150 SMC/ICT configs:
liquidity sweep → displacement → FVG → CHoCH, HTF bias, premium/discount, sessions, partials and trails. None passed.
Its two near-misses are re-tested here on years that study never saw. It used M15 from Oct 2024 and crypto H1 from
2020; real XM bars now go back further (`reports/DATA_VALIDATION_2026-12-02.md`).

The live engine already has sweep, order-block, FVG and BOS/CHoCH detectors (`jarvis/market/liquidity.py`,
`market_structure.py`, `fair_value_gap.py`), so no new detector is built.

## Rule B (round-number stop hunts) is dropped at the screen, untested
The literature check is in `research_notes/Stop hunts at round numbers/` and `reports/Stop hunts at round numbers.md`.
- **Osler 2005:** the strongest published effect, continuation after crossing a 00/50 FX level, is +0.33 to
  +0.91 bp over 15 minutes (1996–98). Osler's own crossing definition looks 15 minutes ahead.
- **Gold, indices and crypto:** barrier studies show clustering and volatility effects with no stable signed
  return edge, and some barriers faded after publication.
- **SMC/ICT sweeps:** no peer-reviewed test exists. The one mechanical walk-forward study (Mahadzva 2026,
  SSRN 7430998) found that sweeps continue rather than reverse.

XM's round trip is about 1–2 pips on the majors. The gross edge is about 10× below the screen's 3× cost line, so
rule B is not pre-registered and gets no backtest. This was decided before any rule-B code existed.

## A1 and A2: tools/smc_research.py unchanged
- **The code:** `smc_research.build`, `run_cfg`, `fill`, `outcome` and `walk_partial`, with its own cost model:
  - the real per-bar spread (zero-spread eras modeled by `strategy_research.prep`);
  - half the median spread as slippage on stops;
  - broker swap from today's spec;
  - the stop is hit first whenever it shares a bar with the target.
- **The data:** `tools/research/round8.py` builds the blob `strategy_research.fetch` would have written:
  - real XM M5 bars (`HM_MARKET_DATA=D:\HM_V5.0\market_traded`), broker clock, tick volume, raw spread;
  - M15, H1, H4 and D1 resampled from M5 (verified equal to an M1-built resample);
  - the `broker_specs.json` snapshot.
- **No look-back into seen data:** bars stop at the window end, so no bar from the 17 Nov sample enters.

| Cell | Symbols | Style / entry TF | Config | Window (trade entry time) |
|---|---|---|---|---|
| A1 | EURUSD, GBPUSD, USDJPY (pooled) | DAY / M15 (bias H1+H4) | E1, filter `+session` (07–10, 12–15 UTC), exit X0 2.5R | 2012-01-01 to 2024-09-30 |
| A2 | BTCUSD, ETHUSD (pooled) | SWING / H1 (bias H4+D1) | E1, no filter, exit X3 (3-ATR chandelier from +1R) | 2017-07-01 to 2019-12-31 |

The mechanics check found 7,630 A1 setups and 264 A2 setups in the windows, before the one-position-at-a-time rule
and the session filter.

## Gate (per cell; PASS needs every line)
1. Mean R per trade > 0, with t ≥ 2.0 at 1x spread and t ≥ 2.0 at 1.5x spread (the same entries).
2. Profit factor > 1.2.
3. At least 60% of calendar years with a positive R sum.
4. At least 30 trades.
5. Mean R above both the flipped and the always-long benchmarks at the same entries and exits.

There is no holdout line: the 2025-12+ data sits inside the 17 Nov sample. The deflated Sharpe isn't used either:
this is a confirmation of 2 pre-named cells on unseen data, not a selection. The 150-config selection is what the
unseen window corrects for.

Recorded, not gated: win rate, per-year R and the 1.5x expectancy.

## What a pass or fail means
- **Pass:**
  - The existing demo modules FT_SMCD (A1) and FT_SMCS (A2) in `jarvis/forward_tests/research_leads.py` are
    already coded. They are switched off with `forward_tests.legacy_leads` (false since about 30 Nov).
  - Turning one back on needs a narrow per-lead switch, `HARD_SYMBOL_LIMIT` slots (most of their November signals
    were rejected there), and a demo restart. Each is the operator's decision.
  - Forward verdict: at least 30 demo trades, then t ≥ 2 with net > 0. A lead with t ≤ −2 is switched off. Real
    money stays the operator's call.
- **Fail:** the SMC sweep family is closed. No other filter, exit, timeframe or symbol is tried, and FT_SMCD and
  FT_SMCS stay off.
