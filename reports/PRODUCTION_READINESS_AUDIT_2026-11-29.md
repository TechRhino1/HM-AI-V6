# Production readiness audit: safety, measurement parity and per-cell edge (2026-11-29)

**Headline: no exit policy produces a positive book.** Across every per-cell engine run, each exit variant loses
in total. On the live lock with PR 2's parity fixes and the live weekend rules, the book is **−72.00R on train**
(48 cells, 1,562 trades) and **−83.39R on the holdout** (64 cells, 2,782 trades). Exits can only lose less; any
edge has to come from entry selection. Under the live-switch rule (below) the result is **zero deployable cells**.
Four cells are positive on both windows, all affordable at $466; two of them pass the regime check (USDCAD DAY and
USDCAD SWING); none has DSR ≥ 0.95 (the maximum among them is 0.588). They go to a demo forward test at the minimum
lot, not to live.

Scope: three PRs on `main` (35aae12).
- [PR #34](https://github.com/TechRhino1/HM-AI-V6/pull/34): fail-closed safety, sizing ceiling, weekend flatten.
- [PR #35](https://github.com/TechRhino1/HM-AI-V6/pull/35): measurement parity.
- [PR #36](https://github.com/TechRhino1/HM-AI-V6/pull/36): journal-refit confidence curve, one style per symbol,
  edge and entry-veto studies, and this report.
- Each PR carries the fixes from the 2026-11-29 review: 4 important, 4 minor.

The account stays on demo. This report extends
[LOSS_ROOT_CAUSE_AUDIT_2026-11-27.md](LOSS_ROOT_CAUSE_AUDIT_2026-11-27.md).

## 1. Baseline

`python -m pytest -q` on clean `main` 35aae12 gives **8 failures**, all in the analysis/arbiter layers and none on
the order path:
- options_math no_edge;
- arbiter_intermarket smt;
- dynamic_profit elite_fx;
- llm_governor_is_reduce_only;
- market_direction_ai timeframe_hierarchy;
- multi_style_radar single_pass;
- opportunity_arbiter grade_b_c and orchestration_loop.

Frontend: typecheck clean, vitest 38/38. `npm run build` was not run (the frontend is unchanged).

## 2. Every exit variant loses across the book (governed evidence, before parity)

| Variant | Cells | Trades | Total R |
|---|---:|---:|---:|
| train chandelier | 48 | 1,951 | −16.24 |
| train default | 48 | 1,660 | −41.69 |
| train lock (live) | 48 | 1,716 | −48.74 |
| train hold (pure calibrated geometry, no locks) | 48 | 1,188 | −76.45 |
| holdout chandelier | 48 | 2,383 | −29.67 |
| holdout lock (live) | 64 | 3,174 | −74.90 |
| holdout default | 64 | 3,202 | −122.83 |

The lock "beating" the default by 48R is the gap between two losing policies, not a gain. The pure calibrated
geometry is the worst exit on train.

## 3. PR 2 measurement parity: before/after on the live lock

PR 2 changes what the backtest measures so it matches live:
- the score gate uses the profile's calibrated attribute, not `max(conf, ai_score/100)`;
- stops gap-fill at the bar open;
- the backtest-only quarter-Kelly is removed;
- the unvalidated upward probability boosts are off;
- the bandit uses its posterior mean;
- regime classification has hysteresis.

| Window | Before (governed) | After (parity) | Non-SCALP before | Non-SCALP after |
|---|---:|---:|---:|---:|
| Train (48 cells, no SCALP) | 1,716 tr, −48.74R | 1,415 tr, **−70.43R** | same | same |
| Holdout (64 cells) | 3,174 tr, −74.90R | 2,552 tr, **−54.26R** | 2,003 tr, +40.08R | 1,670 tr, **+19.35R** |

Honest measurement halves the non-SCALP holdout edge and makes train 22R worse. SCALP is still the main loss: on
the holdout it is −73.6R across 882 trades.

### 3a. The weekend rules in the backtest (review fix, 2026-11-29)

The review found that live trading now flattens before every weekend but the backtest let trades carry, so the
evidence measured a different exit. The engine now applies the live rules: no non-crypto entry within 240 min of the
symbol's broker week close, and every open trade closes at the bar that ends within 30 min of it. Both grids were
rerun (`reports/parity_wk/`). Crypto rows are identical to the previous run, as they should be.

| Style | Holdout before → after | Train before → after | Flatten exits (holdout) |
|---|---:|---:|---:|
| DAY_TRADING | 995 tr +21.11R → 1,119 tr **−21.58R** | 809 tr −37.88R → 898 tr −43.03R | 158 tr, +16.47R |
| SWING | 451 tr +3.59R → 539 tr +7.10R | 441 tr −16.53R → 498 tr −12.81R | 139 tr, +41.43R |
| H4_SWING | 224 tr −5.34R → 250 tr +5.61R | 165 tr −16.03R → 166 tr −16.14R | 68 tr, +17.37R |
| SCALP | 882 tr −73.63R → 874 tr −74.49R | — | 0 |
| **Book** | **−54.26R → −83.39R** | **−70.43R → −72.00R** | |

The flatten exits themselves book positive R: they close trades that were ahead at the Friday close. The 29R
holdout drop is almost all DAY_TRADING, through a different trade sequence rather than the flatten exits. "Day"
trades had been held a median of 20.5 h and 29% stayed open more than 48 h, so many carried weekends. The flatten
frees those slots, and they refill on Monday (196 → 266 trades) and Tuesday (200 → 249). Monday entries lose in both
runs (−17.9R before, −28.2R after). The style the rule was meant for, SWING/H4, improves on the holdout (+14.5R)
and is flat on train (+3.6R). A path-dependent rerun of about 1,000 trades moves by roughly ±30R from sequencing
alone, so the drop is weak evidence against the flatten. The holdout's 26 weekends also do not sample the gap tail
the flatten exists for. **The flatten stays (your choice, "flatten all").** A Monday entry delay is a candidate
hypothesis. It is untested and must be chosen on train first. The evidence the gate reads today, `data/models/mode_evidence`, was
built before parity. **After merge, run `python tools/revalidate.py` in the main checkout.** Cells that stop
passing are refused at once (tightening). Cells that would start trading wait PENDING for
`promote_model.py approve mode_evidence`.

## 4. Per-cell evidence after parity

From `tools/edge_study.py --train reports/parity_wk/train_lock --holdout reports/parity_wk/holdout_lock --equity 466`
(parity and the weekend rules). DSR is deflated over 128 trials (64 cells × lock and TP@p70).

**Positive on both windows (n ≥ 10 on each):**

| Cell | n hold | Train R | Hold R | PF | Stall | DSR | Min-lot risk @$466 | Affordable |
|---|---:|---:|---:|---:|---:|---:|---:|:-:|
| USDCAD DAY_TRADING | 74 | +0.029 | +0.113 | 1.32 | 35% | 0.124 | 0.53% / cap 2.5% | yes |
| USDCAD SWING | 33 | +0.016 | +0.187 | 2.28 | 55% | 0.588 | 1.11% / cap 2.5% | yes |
| USDCHF DAY_TRADING | 73 | +0.007 | +0.047 | 1.13 | 45% | 0.040 | 0.83% / cap 2.5% | yes |
| GER40 SWING | 32 | +0.084 | +0.056 | 1.22 | 50% | 0.149 | 0.87% / cap 2.5% | yes |

Before parity there were 10 such cells. After parity, before the weekend rules, there were four: USDCAD DAY,
USDCAD SWING, NZDUSD H4 and XAGUSD H4. Under the weekend rules NZDUSD H4 (train −0.110) and XAGUSD H4 (train −0.023)
fall out, and USDCHF DAY and GER40 SWING come in on thin train figures. The highest DSR in the book is AUDUSD H4 at
0.875, which loses on train (−0.428).

**Affordability at $466:**
- Silver cannot be traded at the minimum lot in any style (5.3–9.6% risk against a 2.5% cap).
- Gold is affordable only on SCALP (refused). Gold H4 and SWING need 3.91% against a 3.5% cap, which is about
  **$521 of equity**.
- BTCUSD DAY/H4/SWING are unaffordable (2.6–10.3%).
- These cells are labelled "unaffordable at current equity", not "rejected".

**Regime split (the regime-luck check, holdout R by the trade's regime):**

| Cell | Split (weekend-rule run) | Verdict |
|---|---|---|
| USDCAD DAY | TREND_BULL +4.34 (48), TREND_BEAR +4.39 (22) | spread across regimes: evidence queue |
| USDCAD SWING | TREND_BULL +5.15 (15), TREND_BEAR +1.43 (17) | spread, thin: evidence queue |
| USDCHF DAY | TREND_BULL +4.88 (44), TREND_BEAR −2.45 (28) | regime luck: reject |
| GER40 SWING | TREND_BEAR −1.28 (14), TREND_BULL +0.59 (12), 6 trades in other regimes +2.48 | gain in 6 minor-regime trades: reject |
| GER40 DAY (pre-weekend run) | TREND_BEAR +4.67 (28), TREND_BULL −4.04 (25) | regime luck: reject |

## 5. Rejection table: every variant tried, chosen on train only

| Hypothesis (pre-registered) | Train | Holdout | Verdict |
|---|---|---|---|
| TP at each cell's train MFE p70 (43 cells) | chosen here | Σ Δ net **−35.55R** with weekend rules (parity −41.19R, pre-parity −17.58R) | **rejected** |
| Entry veto, label MFE ≥ +0.5R, GBM depth 2, purged 5-fold, uniqueness weights | purged-CV AUC 0.634 (parity 0.614) | AUC 0.576; vetoed trades made **+39.55R**, kept −48.42R (parity: +68.66R / −49.30R) | **rejected** |
| Entry veto, label "closes positive" | purged-CV AUC 0.584 (parity 0.579) | AUC 0.507; vetoed **+47.86R** (parity +74.83R) | **rejected** |
| Exit selection by PBO (CSCV, 8 blocks) | XAGUSD SWING PBO 0.643, XAUUSD SWING 0.200 | — | only 2 cells meet n ≥ max(100, 8 × variants); XAGUSD SWING fails PBO < 0.5; XAUUSD SWING is negative on the parity holdout |
| LLM governor authority | DEFENSIVE windows −0.190R vs others −0.165R | — | no discrimination: authority not widened (it stays reduce-only) |
| XAUUSD SCALP override | +0.010R vs +0.020R hurdle | — | **removed** (PR 1) |
| Gold SWING → default exit | train ranks chandelier first | — | not selected from the holdout; kept as a forward-demo hypothesis only |
| Confidence curve refit from the journal (341 rows, time split 170/171) | fit | Brier **0.2374** vs hand-set 0.2664 vs base rate 0.2547 | **adopted** (PR 3, live only) |

Both vetoes predict their own label out of sample. Yet the trades they would remove are the book's winners. A
stall-before-+0.5R entry is not the same as a losing entry, because the winners in this book are mostly wide-stop,
slow trades. The veto is not shipped in any cell.

## 6. What changed in the code

**PR 1, safety:**
- Fail closed: a strategy-quarantine read error refuses the trade; an unreadable operator halt reads as halted;
  the exit router falls back to the institutional lock, never the unlocked policy; and the swallowed errors are
  logged.
- Sizing: the ceiling is captured from the caller's cap before `vol_scalar` (up to ×1.25) is applied, and the
  orchestrator tier risk is capped at `max_risk_per_trade_pct`.
- The deployment gate refuses insufficient train evidence (n < 10) and negative train.
- `live` is removed from `forward_test_modes`.
- Weekend flatten:
  - The week close is set per symbol in New York time (DST-aware), from real MT5 M1 bars (last Friday bar / first
    Sunday bar): FX 16:57/17:00, metals 16:57/18:00, US30 and NAS100 16:59/18:00, GER40 and UK100 15:59/18:05. The
    broker clock follows New York: GER40 still closed at 15:59 NY on 2026-10-30, after Europe had left DST.
  - Live, the Nasdaq Trader US calendar moves the close: a closed Friday ends the week on Thursday, and an early
    close comes forward. Christmas and New Year 2026/27 both fall on a Friday. Offline there is no calendar, so
    backtests stay deterministic.
  - Non-crypto entries are blocked from 240 minutes before the close. Every non-crypto position, winner or loser,
    is closed from 30 minutes before, and pending orders are cancelled.
  - The close retries every tick while the market is open. Once it is shut, a CRITICAL alert is raised (debounced)
    and no order is sent. A position that carried a weekend anyway is closed 60 minutes after the reopen.
  - Crypto is exempt.
- Review fixes:
  - a flatten that does not act (layer off/shadow) no longer skips the other protocols;
  - the exit-router fallback keeps the hold variant for the hold list and raises offline;
  - an unreadable operator halt halts in memory but is not written back.
- Allowed cells: 7 before, 4 after.

**PR 2, parity:** listed in §3 and §3a. Regime hysteresis keeps its internal state per symbol (one classifier is
shared across symbols in the API loop). Not changed, with reasons:
- The time stop stays as is, because `max_bars` is H1-calibrated and the engine already scales it.
- The ML style/strategy features stay constant, because model v1 was trained with them constant.

**PR 3, adaptive edge:**
- The confidence curve is refit from the journal at start-up. This is live only; it never runs offline.
- AUTO trades one style per symbol: the gate-allowed style with the best **train** expectancy. Others are refused
  as `not_primary_style`. A style whose last setup the min-lot cap refused at this equity (within 24 h) is skipped,
  so the next-best train style can trade.
- Tools `tools/edge_study.py` and `tools/entry_veto_study.py`.
- **This changes the live trade flow.** Roll back with `JARVIS_AUTO_STYLE_LIVE=0` or by reverting the commit.

## 7. Risk-control inventory

**Enforced:**
- per-trade risk cap and min-lot ladder;
- `volume_max` clamp (the claim that it is unenforced is false: `position_sizing.py` clamps to `max_vol`);
- daily/total drawdown breakers;
- circuit breaker and operator halt;
- loss cooldown;
- strategy quarantine;
- deployment gate on governed evidence;
- spread and RR guards;
- rollover blackout;
- weekend entry cut-off and flatten, per-symbol broker hours, US holiday closes (live);
- margin ladder;
- reduce-only LLM governor;
- single-instance engine lock.

**Recommended, not built:**
- gap-adjusted sizing from real MT5 weekend gaps;
- a margin stress test on the whole book;
- VaR/ES, plus the correlation input to portfolio heat, which is currently dead;
- per-asset-class notional caps;
- an external dead-man switch;
- a holiday calendar for mid-week closures (the weekend close uses `us_holidays`; a mid-week holiday gap does not);
- swap and triple-swap modelling;
- enforcing the pre-send verifier and `news_floor`.

## 8. Live-switch rule

A cell may go live only with **all** of:
- DSR ≥ 0.95;
- positive train and positive holdout (n ≥ 10 each);
- ≥ 30 forward demo trades at ≥ +0.1R after costs.

Today no cell meets the first condition, so the system stays on demo.

## 9. Evidence limits

- **SCALP:** real M1 history starts **2026-09-09 15:03 UTC**. That gives a 68-day holdout window and no train
  window. SCALP is labelled "short window, no train", is frozen at the live lock, and cannot be selected.
- **D1_SWING:** not evaluated (it needs W1, which is unsupported).
- **Crypto 730d:** not extended in this audit. Any extension must come from real MT5 broker history only, never
  synthetic bars.
- **No live smoke test was run:** the demo bot holds the engine instance lock. After merge, restart the bot in the
  main checkout.

## 10. Levers outside the code

- **Equity of about $521 or more** makes gold H4/SWING tradeable inside the cap.
- **A lower-commission or smaller-contract feed** lowers the cost floor that kills SCALP.
- **Forward demo evidence:** about 30 trades per cell on USDCAD DAY and USDCAD SWING. At their holdout trade rates
  (74 and 33 trades in six months) this takes roughly 2.5 and 5.5 months.

## Sources

- López de Prado, *Advances in Financial Machine Learning* (meta-labeling, purged k-fold, uniqueness weights).
- Hudson & Thames and MQL5 meta-labeling articles.
- Bailey, Borwein, López de Prado & Zhu, "The Probability of Backtest Overfitting", J. Comput. Finance 2017 (SSRN
  2326253).
- Bailey & López de Prado, the Deflated Sharpe Ratio.
- Harvey, Liu & Zhu, "… and the Cross-Section of Expected Returns" (Duke).
- Moreira & Muir, "Volatility-Managed Portfolios" (NBER 22208).
- Shu, Yu & Mulvey, regime switching (arXiv 2402.05272).
- MPRA 121552 and 21154.
- arXiv 2512.23847, 2309.17322 and 2603.26797 (LLM look-ahead bias and forecasting).
- Risk.net on Sunday gap risk; FXCM weekend execution notes; DailyFX on weekend gaps.
