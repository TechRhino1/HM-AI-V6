# Can scalps be made profitable? (2026-12-13)

**No. Nothing was changed in the engine.** Scripts and raw output: `research_out/scalp_2026-12-13/`.

## Where the loss comes from (last 365 days, M5 setups, 2.5R target, one trade at a time)
Before costs the entries are about zero at every cost level (-0.008R to +0.015R). The spread is the loss.

| Cost as a share of the stop | Trades | Before costs | After costs | t |
|---|---|---|---|---|
| under 2% | 3,618 | +0.014R | 0.000R | 0.0 |
| 2-5% | 12,468 | -0.006R | -0.040R | -3.0 |
| 5-8% | 14,429 | +0.015R | -0.049R | -3.9 |
| 8-15% | 20,435 | -0.008R | -0.121R | -11.4 |
| over 15% | 24,066 | -0.007R | -0.284R | -29.4 |

- No symbol is above zero after costs except gold (+0.019R, t 0.6, second half negative).
- Setups with the fewest failed checks (3 or fewer): -0.045R, t -2.5. No setup in the table passed every check.
- A perfect cost filter therefore reaches zero, not a profit.

## The one lead, tested once and failed
Gold SELL made +0.086R (t 2.6) in that year, while gold fell 13%. Rule fixed first in
`SCALP_GOLD_SELL_PREREG_2026-12-13.md`, then run on 2022-12 to 2025-12:

| | Trades | After costs | t |
|---|---|---|---|
| Engine SELL | 2,754 | -0.079R | -3.4 |
| Control: SELL at the engine's BUY bars | 3,192 | -0.083R | -3.9 |
| Engine BUY (reported only) | 2,897 | +0.059R | 2.5 |

Fails 2 of 3 checks: negative overall and negative in all three years (the control is beaten by only 0.004R).
Gold rose from 1,796 to 4,232 then, so BUY won; in the falling year SELL won. The side that matched gold's yearly
trend made the money, which is only known afterwards. BUY is not a rule to switch on: it lost 0.053R in the last year.

## Limits
Stops are tested before targets inside one M5 bar, which is slightly pessimistic. The scanner is today's version, and
results are for the replay's fixed stop and target, not the live trailing.
