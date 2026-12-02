# Style redesign: pre-registration (2026-12-02)

Written and committed **before any result of these candidates exists**. Nothing below may be changed after the first run. A change gets a dated addendum, and every result produced before the addendum is reported as well.

Harness: `tools/research/` (commit 6724c4d), with known-answer tests pinned to published numbers.

Data:
- Real XM MT5 bars only (`reports/DATA_VALIDATION_2026-12-02.md`).
- M5 runs 2011-12 → 2026-12-01; M1 (`*_M1_full`) runs 2015-01 → 2026-12-01, for 14 symbols.
- USD high-impact release times come from `data/news_history_usd.json` (2018+).

## Universes (fixed)
- **Design set (traded):** EURUSD, GBPUSD, USDJPY, AUDUSD, USDCAD, USDCHF, NZDUSD, XAUUSD, XAGUSD, US500, NAS100, US30, GER40, UK100. These are the 14 symbols with 2015+ M1.
- **Fresh set (indices never used to design a rule):** AUS200CASH, CHN50CASH, EU50CASH, FRA40CASH, HK50CASH, IT40CASH, JP225CASH, NETH25CASH, SPAINCASH, SWI20CASH, US2000CASH, CHINAHCASH, SING30CASH (M5 only).
- **Cross-sectional index universe:** the design-set indices plus the fresh set; 18 symbols with M5 since ≤ 2017.

## Costs, booking, periods (all candidates)
- **Costs:** half the bar's recorded spread + 0.5 pip slippage per side, with zero spreads filled at the median. Today's XM swap rate applies per rollover, tripled on the broker's triple day.
- **Returns:** per unit notional, **daily mark-to-market** (fixed lots: day P&L = price change / entry price). Trade candidates go through `tools.research.replay`; position candidates through `tools.strategy_lab.net_daily`.
- **Periods:**
  - OOS: 2011-12 (M5) or 2015-01 (M1) → 2025-11-30.
  - Holdout: 2025-12-01 → 2026-12-01. It has been viewed repeatedly this week, so it is a necessary check, not sufficient alone.
- **Sessions on the broker clock (New York + 7 h):**
  - London open 10:00;
  - New York cash open 16:30, close 23:00;
  - Xetra and FTSE cash open 10:00, close 18:30.

## The gate (a candidate passes only if every line holds)
1. **Walk-forward:**
   - Each calendar year trades the config of its family with the best trailing 3-year Sharpe, or stands aside if none is positive.
   - The resulting stream needs OOS t ≥ 2.0 at 1x **and** at 1.5x cost.
2. **The single config shipped:**
   - OOS t ≥ 2.0 at 1x and 1.5x;
   - deflated Sharpe ratio > 0.95 against **all** configs tried within its style (per-day Sharpe; `tools.research.stats.deflated_sharpe`).
3. **Consistency:** ≥ 60% of OOS years positive; holdout sum > 0.
4. **Fresh check** (rules that are not symbol-specific): the same config is positive in sum on the fresh set (equal-weight book), where the rule applies to indices.
5. **Multi-day holds:** OOS mean > 0 with swap ×2.
6. **Account:** the minimum-lot loss at the rule's typical stop, against $449 equity at a 3.5% cap, is recorded; if it does not fit, the equity at which it would fit is recorded. This is not a pass/fail line.

Overlays on existing sleeves (vol-managed scaling, meta-labeling, regime gate) are judged as a **paired** difference against the same sleeve unmodified:
- paired daily difference OOS t ≥ 2.0;
- holdout difference ≥ 0;
- variant OOS t ≥ 2.0 at 1x and 1.5x.

## Candidates and fixed grids

### SCALP (M1; design set; liquid hours only)
| ID | Rule | Grid |
|---|---|---|
| S1 | Session-open range break (momentum ignition) | Opening range = first N M1 bars after the session open (London 10:00 for FX/metals/GER40/UK100; 16:30 for US indices). Trade only if range ≥ 10 × round-trip cost. Enter on the first M1 close beyond the range in its direction, at the next bar's open; stop at the opposite side; exit after H minutes. **N ∈ {5, 15} × H ∈ {30, 60}** |
| S2 | Overshoot reversion | Within 10:00–19:00 (FX/metals) or 16:30–23:00 (US indices): if \|close − close[−5]\| ≥ k·ATR14(M1), fade at the next open. Stop at entry ∓ k·ATR; exit after H minutes. **k ∈ {3, 4} × H ∈ {15, 30}** |
| S3 | USD release reaction (2018+) | On EURUSD, USDJPY, XAUUSD and US500 at each high-impact USD release: the direction of the first M minutes after the release, then follow (cont) or fade it from release + M to release + 30 min. Stop at 2·ATR14(M1). **M ∈ {1, 5} × {cont, fade}** |
| S4 | Index opening-gap fade | US500, NAS100, US30 (16:30) and GER40, UK100 (10:00). Gap = first cash-session open vs the prior cash close. If \|gap\| ≥ g·ATR14(D1), fade toward the prior close; exit at the prior close (gap filled) or at time T. Stop at 1·ATR14(D1). **g ∈ {0.25, 0.5} × T ∈ {+90 min, cash close}** |
| S5 | Prior-day sweep reversal (M5) | Price exceeds the prior day's high (low) by ≥ x·ATR14(D1), then an M5 close comes back inside within 3 bars: fade at the next open. Stop at the sweep extreme; exit after H minutes. **x ∈ {0.1, 0.2} × H ∈ {60, 240}** |

### DAY_TRADING (M15/H1)
| ID | Rule | Grid |
|---|---|---|
| D1 | Index session leg | Design indices: long the cash session (open → close) or the overnight leg (close → next open, paying swap). **{intraday, overnight} × {all days, only after a down cash session}** |
| D2 | Asia-range London open | FX majors + XAUUSD. Asia range 00:00–10:00 broker; at 10:00, follow or fade the first M15 close beyond the range. Stop at the opposite side; exit at 19:00. **{follow, fade} × {all days, only when the Asia range < its 60-day median}** |

Gold Asia (live) is the DAY_TRADING baseline and is not retested.

### SWING (H1)
| ID | Rule | Grid |
|---|---|---|
| W1 | **Carry basket: EXCLUDED** | No historical swap or interest-rate series exists. Ranking 2015 currencies by today's swap is look-ahead. Recorded as untestable. |
| W2 | H1 pairs | EURUSD/GBPUSD, AUDUSD/NZDUSD, US500/NAS100, XAUUSD/XAGUSD. z = (log A − β log B − mean) / sd over a rolling L bars (β by rolling OLS, known at the bar). Enter at \|z\| > e, exit at z crossing 0, stop at \|z\| > 4. Costs on both legs. **L ∈ {120, 480} × e ∈ {2.0, 2.5}** |

USDJPY H1 SuperTrend carry (live) is the SWING baseline.

### H4_SWING
| ID | Rule | Grid |
|---|---|---|
| H1 | Volatility-compression breakout | Design indices + XAUUSD + XAGUSD on H4. Squeeze = 20-bar Bollinger bandwidth in the bottom 20% of its last S bars. Then a close beyond the 20-bar high (low) enters at the next open; exit on a close beyond the 10-bar opposite extreme. **S ∈ {120, 250} × {long only, both sides}** |
| H2 | Risk-parity trend book | All 14 design symbols, D1 signal = sign of the L-day return (long and short). Each position is scaled to 10% annualized vol on a trailing 60-day estimate (full position, rebalanced weekly), equal risk across symbols. **L ∈ {63, 126, 252}** |

### D1_SWING
| ID | Rule | Grid |
|---|---|---|
| X1 | Cross-sectional index momentum | Cross-sectional universe. Monthly, rank by the L-day return skipping the last 21 days; hold the top 3 long (or top 3 long / bottom 3 short), each scaled to 10% vol. **L ∈ {63, 126, 252} × {long-only, long-short}** |
| X2 | D1 index pairs | US500/NAS100, US30/US500, GER40/EU50CASH, same z-score rule as W2 on D1. **L ∈ {60, 120} × e ∈ {2.0, 2.5}** |
| X3 | Vol-managed scaling (overlay) | Each live sleeve (gold Asia, USDJPY carry, IBS US500, IBS NAS100) scaled by min(2, σ_target² / σ̂²), σ̂ = realized vol of the sleeve's daily returns over the trailing W days, σ_target = the sleeve's OOS mean vol (fixed from data before 2016). **W ∈ {21, 63}** |

IBS US500/NAS100 (live) is the D1_SWING baseline.

### All styles: M1 execution refinement (overlay)
For every module that passes, plus the live sleeves:
- the M5 entry/exit is re-timed on M1 — enter at the first M1 bar after the signal instead of the M5 bar; stops checked on M1;
- judged as a paired difference over 2015-01 → 2026-12.

## Advanced methods (overlays on the live sleeves and any passing module)
| ID | Method | Fixed design |
|---|---|---|
| A1 | Meta-labeling | Label = trade net > 0. Features known at entry: 20-day realized-vol percentile (trailing 252), entry-bar spread / 20-day median spread, close vs SMA50(D1) sign, weekday, the sleeve's mean net over its previous 20 trades. Model: L2 logistic regression (C = 1.0, fixed). Purged K-fold (K = 5, embargo 1 % of samples, `jarvis.learning.walk_forward.PurgedKFold`) on OOS for out-of-fold probabilities; skip a trade if p < 0.5. Holdout: model fit on all OOS trades, applied once. Judged as a paired overlay. |
| A2 | Regime gate | Trade the sleeve only when 20-day realized vol is below its trailing-252 80th percentile (A2a), or only when the 60-day efficiency ratio of the symbol is above its trailing median (A2b). Paired overlay. |
| A3 | Near-miss ensemble | Every candidate config with OOS t in [1.0, 2.0) at 1x and holdout > 0, equal-risk weighted (10% vol each) into one book; judged by the full gate as one candidate. |

## Portfolio and account simulation (after the gate)
- All passing modules plus the live sleeves are combined on one $449 account: minimum lots, lot rounding, the 3.5% minimum-lot risk cap and margin.
- Reported: concurrent positions, total heat, pairwise correlation, worst day and worst month. This sets the Phase D caps.

## Counts (for multiple-testing control)
| Style | Configs |
|---|---|
| SCALP | 20 (S1–S5) |
| DAY_TRADING | 8 |
| SWING | 4 |
| H4_SWING | 7 |
| D1_SWING | 6 + 4 + 2 |
| Advanced | A1 4 sleeves, A2 2 × 4, A3 1 |

The deflated Sharpe uses each style's full count. Results go to `reports/STYLE_REDESIGN_RESULTS_<date>.md` with every config's row, passing or not.

## Addendum 1 (2026-12-02, written while coding, BEFORE any candidate was run)
These are interpretations of wording that was ambiguous. No grid value or gate line changes.
1. **D2 "fade" stop:** the stop sits beyond the breakout by one Asia-range width (the same distance as the follow stop). The wording "opposite side" only makes sense for follow.
2. **Multi-symbol candidates:** the family stream is the equal-weight mean of the per-symbol daily series, over every design symbol the rule applies to (days with no trade = 0).
3. **Fresh check for session-based rules (S4, D1):** these use the European fresh indices with the 10:00–18:30 cash session (EU50CASH, FRA40CASH, IT40CASH, SPAINCASH, NETH25CASH, SWI20CASH), on M5. Non-session rules (S5, H1, X1) use the whole fresh set. The fresh check runs only for configs that pass gate lines 1–3.
4. **A1 embargo:** `PurgedKFold(n_splits=5, embargo_frac=0.05)`. Its embargo is a fraction of each fold, so 5% of a fold equals 1% of samples.
5. **Output:** daily series and per-config rows go to `D:\HM_V5.0\research_out\phase_a\`, outside the repo. Every config's row appears in the results report.

## Addendum 2: Phase D allocator (2026-12-02, written BEFORE its validation run)
**Scope.** Two Phase A results bound the allocator:
- Vol-managed scaling (X3) failed on every sleeve, so the allocator does not scale by volatility.
- At $449 every module trades the minimum lot, and `max_real_positions` = 1, so a module is either real or not; fractional weights cannot be executed.

The allocator therefore decides, for each module in `auto` mode, whether it may trade real.

**Posterior per module (net % per trade):**
- **Prior:** μ ~ N(m0, s0²), with m0 = 0.5 × the replay mean (a 50% haircut for backtest optimism) and s0 = |replay mean|.
- **Likelihood:** x ~ N(μ, σ²), σ = the replay sd per trade.
- **Output:** P(μ > 0). With no live trades it is Φ(0.5) = 0.69.

**Rules (auto modules only; the kill switch always overrides to shadow):**
1. **Starting state:** a module starts in the state it had when switched to auto (real if its previous mode was real, else shadow).
2. **real → shadow:** at least 20 shadow trades and P(μ > 0) < 0.20.
3. **shadow → real:** research gate PASSED, at least 40 shadow trades, and (P(μ > 0) > 0.90 or SPRT verdict "edge").
4. **Never auto-real:** FAILED or PROVISIONAL modules and legacy styles.

**Validation (walk-forward, no look-ahead):**
- **Modules:** gold Asia, USDJPY carry, IBS (US500 + NAS100), on their M5 replay daily mark-to-market streams.
- **Prior per module:** built from its first 3 years of trades only (m0 = 0.5 × that mean, s0 = |that mean|, σ = that sd).
- **Start:** real if its 3-year mean is positive.
- **Replay:** the rules then run trade by trade through 2026-12; a state change applies from the next day.
- **Book:** the equal-weight mean of the modules' daily streams while they are real.
- **Baseline:** the equal-weight book with all three always real, which is what runs live today.

**Pass:** paired daily difference (allocator − baseline) OOS t ≥ 2.0 **and** holdout difference ≥ 0.

**If it fails:** `auto` stays shadow-equivalent, and the dashboard marks it "not validated". The allocator still computes and shows its posterior and recommendation, but cannot place real orders.

## Addendum 3: profit research round 2 (2026-12-02, written BEFORE any of these runs)
Four studies. Same data, costs, mark-to-market booking and periods as above.

### R1. Cost break-even (descriptive, no gate)
Costs are linear in the spread multiple, so for every Phase A config and the four live sleeves the cost per day is c = 2·(r1 − r15) and the gross is g = r1 + c. The return at cost multiple m is r(m) = g − m·c (swap unchanged).
- **Reported per config:** OOS t and annual % at m ∈ {0, 0.25, 0.5, 0.75, 1.0}, and the largest m with OOS t ≥ 2 and holdout > 0 (the break-even cost).
- **Reading:** a rule with break-even m ≥ 0.5 would be worth it on an account with half XM's all-in cost. Those accounts are an operator decision; this study only measures.

### R2. Lower-turnover variants of the live rules (paired overlays, gate as for X3/A1/A2)
| Sleeve | Variant | Why it is slower |
|---|---|---|
| IBS | L1: entry IBS < 0.15 | Fewer trades |
| IBS | L2: exit only on close > prior high | Drops the IBS > 0.75 exit, so holds are longer |
| USDJPY | L3: SuperTrend(20, 4) on H1 | Fewer flips |
| USDJPY | L4: SuperTrend(10, 3) on H4 | Fewer flips |
| Gold Asia | L5: trade only when the D1 close > SMA20 | Fewer trades |
| Gold Asia | L6: exit at 16:30 broker instead of 10:00 | Longer hold, same count |

### R3. New families from the literature (full gate; DSR over these 7 configs)
| ID | Family | Rule | Configs |
|---|---|---|---|
| N1 | FX cross-sectional momentum (Menkhoff et al. 2012) | The 7 majors as foreign-vs-USD (USDJPY, USDCAD, USDCHF inverted). Monthly, rank by the L-day return; long the top 2 and short the bottom 2 (in pair terms), each scaled to 10% vol, with swap. | L ∈ {21, 63, 126} |
| N2 | Turn-of-month (Lakonishok & Smidt 1988) | US500, NAS100, US30: long from the close of the k-th last trading day of the month to the close of the 3rd trading day of the next. | k ∈ {1, 4} |
| N3 | Pre-holiday (Ariel 1990) | US500, NAS100, US30: long from the close before a US cash holiday to the next session's close. A holiday is a weekday with no US cash session; the exchange calendar is published in advance. | 1 |
| N4 | Halloween (Bouman & Jacobsen 2002) | Design indices: long November–April, flat May–October, with swap. Fresh check on the European fresh set. | 1 |

### R4. Account size (descriptive)
For equity E ∈ {449, 1000, 2000, 5000, 10000}, the live sleeves (with IBS NAS100 only where its minimum lot fits the 3.5% cap):
- **(a) Minimum lots:** fixed notional at today's prices.
- **(b) Risk-targeted lots:** each position sized to 1% equity risk at its stop, rounded down to the lot step, at least the minimum lot.
- **Reported:** %/yr, worst day, worst month, worst calendar year and max drawdown since 2016-10 (all sleeves have real intraday bars from then).

## Addendum 4: gold Asia dynamic multi-timeframe prediction (2026-12-02, written BEFORE any run)
**Question:** can features from several timeframes, known at the 01:00 broker entry, predict which gold Asia trades to skip?

**Sample:**
- Gold Asia trades on real M5 bars only (2014-06 onward). Each trade's net % per trade comes from the live-rule replay (`tools.research`).
- First training window: 2014-06 → 2015-12. Out-of-sample predictions start 2016-01.

**Features** (all from bars that closed before the entry bar):
1. D1 trend: prior D1 close ÷ SMA50 − 1.
2. H4 momentum: return of the last 6 H4 bars (24 h).
3. H1 momentum: return of the last 4 H1 bars.
4. Prior US cash-session return (16:30 → 23:00 broker).
5. Volatility regime: 5-day H1 realized vol ÷ its trailing 1-year median.
6. USD proxy: EURUSD return over the last 24 h.
7. Prior-day IBS: (close − low) ÷ (high − low) of the prior D1 bar.
8. Weekday (one-hot).

**Dynamic fitting:** at the start of each calendar year Y, refit on every trade that exited before Y. Predict Y's trades, then refit for Y+1. The holdout year is predicted by a model fit on all earlier trades.

**Variants (3; the deflated Sharpe counts all 3):**

| Variant | Rule |
|---|---|
| V1 | L2 logistic regression (C = 1.0, standardised features) on sign(net); take the trade if P ≥ 0.5 |
| V2 | Ridge regression (alpha = 1.0, standardised features) on net %; take the trade if the predicted net > 0 |
| V3 (no ML) | Take the trade only if D1 trend > 0 and H4 momentum > 0 |

**Gate (paired overlay, as for X3/A1/A2):** paired daily OOS t ≥ 2.0 against the unfiltered sleeve, holdout difference ≥ 0, variant OOS t ≥ 2.0 at 1x and 1.5x cost, and DSR > 0.95 over the 3 variants.

**Shipping:** a passing variant ships as a shadow-first filter inside `gold_asia` (a real entry is skipped when the filter says skip). If nothing passes, nothing ships.

## Addendum 5: gold Asia 03:00 exit, forward shadow (2026-12-02, written BEFORE any code or run)
**Origin:** reports/GOLD_AUDIT_2026-12-02.md section 2. About 73 % of the 01:00–10:00 drift arrives by 03:00 broker. That was seen on this history, so no backtest on it counts; **only forward data decides.**

**Design:** paired by construction. The live `gold_asia` trade is unchanged. For every entry made after this ships, the module also books a virtual exit at the first fresh tick at or after 03:00 broker (live bid, same entry ask). It goes to `data/forward_tests/gold_asia_exit0300_shadow.jsonl`. If the live trade is stopped or closed before 03:00, the variant books that same exit. No orders are sent.

**Decision**, evaluated once ≥ 120 paired trades exist (`gold_asia.p1_verdict()`). Adopt the 03:00 exit only if all three hold:
1. mean(variant net − live net) ≥ 0;
2. sd(variant net) ≤ 0.60 × sd(live net);
3. min(variant net) ≥ min(live net).

Otherwise the variant is dropped and the live exit stays at 10:00. Adopting is a production change, so it needs the operator's OK. No interim peeking changes the rule, and the thresholds are not tuned.
