# Round 5 results: gold and intraday momentum (2026-12-03)

Pre-registration: reports/ROUND5_PREREG_2026-12-03.md. Freeze: research_out/prereg/FREEZE_2026-12-03d.json.
Run: `python -m tools.research.round5` (output D:\HM_V5.0\research_out\round5\round5.json).

**0 of 3 pass.**

| Test | Trades | Ann % | t (1x cost) | t (1.5x) | Years + | Holdout % | DSR | Verdict |
|---|---|---|---|---|---|---|---|---|
| T1 noise-band, 5 indices | 11,035 | -0.03 | -0.02 | -1.09 | 4/10 | +3.19 | 0.20 | FAIL (3/5 symbols positive) |
| T2 noise-band, gold | 2,156 | +2.42 | 1.63 | 1.10 | 9/12 | -8.79 | 0.77 | FAIL |
| T3 gold PM-fix short | 3,215 | -0.31 | -0.38 | -1.85 | 6/12 | +8.89 | 0.10 | FAIL |

T1 per symbol, % before the holdout: US500 +1.5, NAS100 +46.1, US30 -25.1, GER40 +3.5, UK100 -27.4.

## Why (diagnostic, run after the verdict; changes nothing)

Gross edge exists but is the size of the cost:

| | Gross bp / trade | Cost bp / trade | Gross t |
|---|---|---|---|
| US500 | 1.79 | 1.67 | |
| NAS100 | 4.67 | 1.71 | |
| US30 | -0.20 | 1.00 | |
| GER40 | 1.18 | 0.89 | |
| UK100 | 0.86 | 1.93 | |
| T1 book | | | 2.13 |
| T2 gold | 1.81 | 0.89 | 2.68 |
| T3 gold fix | 1.07 | 0.90 | 2.56 |

Same picture as ORB (2026-12-01): a real but 1-2 bp gross effect against a 1-2 bp round trip. NAS100 alone
looks good (4.7 bp gross) but it is one symbol picked after the fact out of five; the pre-registered book
failed, so it is not promoted.

## Decisions

- No variants are run (other sessions, lookbacks, VWAP stop, vol sizing, NAS100 alone): the prereg forbids it.
- No new overlay on the gold Asia rule and no new multi-timeframe gate: the inventory in the prereg shows
  about 40 gold variants and four multi-timeframe gates already failed here, and the literature gives no
  support for either.
- Nothing is implemented. The gold Asia module is unchanged.
