# Round 8 results: SMC sweep near-misses on unseen history (2026-12-09)

Pre-registration: `reports/ROUND8_PREREG_2026-12-09.md`, frozen as `research_out/prereg/FREEZE_2026-12-09b.json`.
Code: `tools/research/round8.py`, which runs `tools/smc_research.py` unchanged. Output:
`D:\HM_V5.0\research_out\round8\`. Literature check: `reports/Stop hunts at round numbers.md`.

**Verdict: 0/2 pass. Rule B (round-number stop hunts) was screened out before any code.** The SMC sweep family is
closed under the prereg. FT_SMCD and FT_SMCS stay off.

| Gate line | A1: forex DAY M15 + session, X0 (2012-01 to 2024-09) | A2: crypto SWING H1, X3 chandelier (2017-07 to 2019-12) |
|---|---|---|
| Trades | 2,182 | 95 |
| Mean R (1x / 1.5x) | +0.024 / +0.017 | −1.277 / −1.427 |
| t (1x / 1.5x), needs ≥ 2 | 0.69 / 0.50 ✗ | −12.0 / −15.5 ✗ |
| Profit factor, needs > 1.2 | 1.03 ✗ | 0.06 ✗ |
| Years positive, needs ≥ 60% | 6/13 ✗ | 0/3 ✗ |
| Beats flipped / always-long | yes (−0.008 / +0.001) ✓ | no (−1.349 / −1.267) ✗ |
| Win rate | 29.6% | 18.9% |

## Reading
- **A1:** the 17 Nov near-miss (+0.195R, PF 1.29 on 2024–26) shrinks to +0.024R (t 0.69) over 13 unseen years.
  - Most of the gain is in 2014–2019; 2021–2024 are all negative.
  - It beats the flipped benchmark by only 0.03R.
  - This is the expected selection effect: the best of about 150 configs regressed to zero.
- **A2: the test is not informative, and the FAIL stands.**
  - Strategy, flipped and always-long all lose about 1.3R per trade, so costs dominate, not the signal.
  - The costs at the same entries are about 0.7R per trade:
    - spread ≈ 0.37R;
    - swap ≈ 0.25R (today's points swap on 2017–19 prices);
    - stop slippage.
  - These come from XM's 2017–19 crypto spread records, which `strategy_research.prep` already flags as
    implausible. It models them from the window's last 12 months, which are inflated too.
  - No clean unseen crypto window remains: 2020+ was in the 17 Nov sample.
- **Rule B:**
  - The best published round-number effect (Osler 2005, continuation after crossing 00/50 in FX) is 0.3–0.9 bp
    over 15 minutes, defined with 15 minutes of look-ahead. That is about 10× under the 3× cost screen.
  - Gold, index and crypto barrier studies show volatility effects, not direction.
  - The one mechanical SMC test (Mahadzva 2026, a preprint) found that sweeps continue rather than reverse.

## What this means for the system
- The live sweep, order-block and FVG code stays as it is: it shapes SL/TP and scoring, and nothing here shows a
  better use for it.
- No SMC entry rule has now passed across three studies (Sept FVG 0/20, Nov 17 about 150 configs, this round).
- Under this round's prereg, re-enabling FT_SMCD/FT_SMCS is not supported.
