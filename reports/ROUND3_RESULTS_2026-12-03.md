# Research round 3: results (2026-12-03)

Pre-registration: `reports/ROUND3_PREREG_2026-12-03.md`, frozen with the code and data hashes in
`research_out/prereg/FREEZE_2026-12-03c.json` (2026-12-03T09:48:42Z) before the single run. Code:
`tools/research/round3.py` (rule logic tested in `tests/test_research_round3.py`). Raw output:
`D:\HM_V5.0\research_out\round3\`. Data: real MT5 bars under `D:\HM_V5.0\market_traded`.

## Verdict: 0 of 3 pass. Nothing is deployed, nothing changed in settings.

| Rule | From | Trades | OOS %/yr | OOS t (1x / 1.5x cost) | Years + | Holdout | DSR | Fails on |
|---|---|---|---|---|---|---|---|---|
| T1 pre-FOMC drift, US500 | 2018-01 | 70 | +1.64 | 1.95 / 1.88 | 6/8 | −2.25% | 0.85 | t < 2, holdout negative, DSR |
| T3 month-end FX rebalancing, EURUSD + GBPUSD | 2012-01 | 334 | +0.48 | 1.74 / 1.53 | 10/14 | −0.38% | 0.65 | t < 2, holdout negative, DSR |
| T2 IBS on the 13 fresh indices | 2016-10 | 5,624 | −0.86 | −0.42 / −0.93 | 5/10 | +5.82% | 0.06 | everything but the holdout; 4 of 13 symbols positive (needs 8) |

## Reading
- **T1 pre-FOMC** is the nearest miss of the whole project outside the three live rules: positive in 6 of 8 years
  and affordable at $449 (worst trade $13.54 on the minimum lot). It is still a fail: t 1.95 on 62 OOS trades, and
  the last 12 months lost 2.25%. With 8 trades a year it cannot be told from noise on this sample.
- **T3 month-end FX** has the right sign in 10 of 14 years but earns about 0.5%/yr per unit: too small to clear
  costs with confidence, and negative in the holdout.
- **T2 IBS does not generalise.** The rule that passes on US500/NAS100 loses on the equal-weight book of the 13
  indices it was never fitted on; only 4 are positive. This is evidence that the live IBS edge is specific to the US
  indices, not a general index effect, and a reason not to add IBS symbols.

## Account record at $449 (3.5% cap; not a gate line)
T1 and T3 fit the minimum lot. For T2, 7 of 13 indices do not (JP225 needs about $3,455, IT40 $2,826, HK50 $1,301).

## Limits
- One run, no variants, per the freeze. The first freeze call ran in the same command as a failing unit test (a
  wrong expected sign in the test fixture, not in the rule); the rule code was already final and hashed, and no study
  had run. The test was corrected afterwards; `round3.py` is unchanged since the freeze (the run checks its hash).
- T1 has low power (stated before the run). A shadow-only forward journal is the only honest way to learn more; that
  is an operator decision and is not done here.
- The holdout year has been viewed many times; the DSR counts only this round's 3 trials.
