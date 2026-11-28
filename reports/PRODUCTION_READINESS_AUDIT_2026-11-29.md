# Production readiness audit: safety, measurement parity and per-cell edge (2026-11-29)

**Headline: no exit policy produces a positive book.** Across every per-cell engine run, each exit variant loses
in total. On the live lock with PR 2's parity fixes, the book is **−70.43R on train** (48 cells, 1,415 trades) and
**−54.26R on the holdout** (64 cells, 2,552 trades). Exits can only lose less; any edge has to come from entry
selection. Under the live-switch rule (below) the result is **zero deployable cells**. Four cells are positive on
both windows and three of them are affordable at $466; none has DSR ≥ 0.95 (the maximum is 0.597). They go to a demo
forward test at the minimum lot, not to live.

Scope: three PRs on `main` (35aae12).
- [PR #34](https://github.com/TechRhino1/HM-AI-V6/pull/34): fail-closed safety, sizing ceiling, weekend flatten.
- [PR #35](https://github.com/TechRhino1/HM-AI-V6/pull/35): measurement parity.
- PR 3 (`feat/adaptive-edge`): journal-refit confidence curve, one style per symbol, edge and entry-veto studies,
  and this report.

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
the holdout it is −73.6R across 882 trades. The evidence the gate reads today, `data/models/mode_evidence`, was
built before parity. **After merge, run `python tools/revalidate.py` in the main checkout.** Cells that stop
passing are refused at once (tightening). Cells that would start trading wait PENDING for
`promote_model.py approve mode_evidence`.

## 4. Per-cell evidence after parity

From `tools/edge_study.py --train reports/parity/train_lock --holdout reports/parity/holdout_lock --equity 466`.
DSR is deflated over 128 trials (64 cells × lock and TP@p70).

**Positive on both windows (n ≥ 10 on each):**

| Cell | n hold | Train R | Hold R | PF | Stall | DSR | Min-lot risk @$466 | Affordable |
|---|---:|---:|---:|---:|---:|---:|---:|:-:|
| USDCAD DAY_TRADING | 58 | +0.029 | +0.122 | 1.28 | 29% | 0.138 | 0.54% / cap 2.5% | yes |
| USDCAD SWING | 22 | +0.099 | +0.208 | 1.78 | 50% | 0.389 | 1.13% / cap 2.5% | yes |
| NZDUSD H4_SWING | 18 | +0.118 | +0.202 | 1.76 | 44% | 0.467 | 1.17% / cap 2.5% | yes |
| XAGUSD H4_SWING | 26 | +0.002 | +0.042 | 1.09 | 35% | 0.129 | 9.55% / cap 2.5% | **no** |

Before parity there were 10 such cells. Six fell out because their train or holdout figure turned negative under
honest measurement: XAGUSD SWING/DAY, XAUUSD H4, ETHUSD DAY, SOLUSD DAY and NAS100 SWING. For example, ETHUSD DAY
train went from +0.014 to −0.020 and SOLUSD DAY train from +0.055 to −0.268.

**Affordability at $466:**
- Silver cannot be traded at the minimum lot in any style (5.3–9.6% risk against a 2.5% cap).
- Gold is affordable only on SCALP (refused). Gold H4 and SWING need 3.91% against a 3.5% cap, which is about
  **$521 of equity**.
- BTCUSD DAY/H4/SWING are unaffordable (2.6–10.3%).
- These cells are labelled "unaffordable at current equity", not "rejected".

**Regime split (the regime-luck check, holdout R by the trade's regime):**

| Cell | Split | Verdict |
|---|---|---|
| GER40 DAY | TREND_BEAR +4.67 (28), TREND_BULL −4.04 (25) | regime luck: reject |
| USDCHF DAY | TREND_BULL +6.12 (40), TREND_BEAR −2.72 (27) | regime luck: reject |
| USDCAD DAY | TREND_BULL +5.28 (34), TREND_BEAR +2.85 (21) | spread across regimes: evidence queue |
| USDCAD SWING | TREND_BULL +4.65 (9), TREND_BEAR +0.33 (12) | thin: evidence queue |
| NZDUSD H4 | TREND_BEAR +2.71 (11), TREND_BULL −0.27 (5) | thin: evidence queue |

## 5. Rejection table: every variant tried, chosen on train only

| Hypothesis (pre-registered) | Train | Holdout | Verdict |
|---|---|---|---|
| TP at each cell's train MFE p70 (43 cells) | chosen here | Σ Δ net **−41.19R** (pre-parity −17.58R) | **rejected** |
| Entry veto, label MFE ≥ +0.5R, GBM depth 2, purged 5-fold, uniqueness weights | purged-CV AUC 0.614 | AUC 0.523; vetoed trades made **+68.66R**, kept −49.30R | **rejected** |
| Entry veto, label "closes positive" | purged-CV AUC 0.579 | AUC 0.507; vetoed **+74.83R** | **rejected** |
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
- Weekend flatten: the FX week closes at Friday 17:00 New York (DST-aware). Non-crypto entries are blocked from 240
  minutes before the close. Every non-crypto position, winner or loser, is closed from 30 minutes before, and
  pending orders are cancelled. The close retries every tick, and if anything is still open at the close a
  CRITICAL alert is raised. Crypto is exempt.
- Allowed cells: 7 before, 4 after.

**PR 2, parity:** listed in §3. Not changed, with reasons:
- The time stop stays as is, because `max_bars` is H1-calibrated and the engine already scales it.
- The ML style/strategy features stay constant, because model v1 was trained with them constant.

**PR 3, adaptive edge:**
- The confidence curve is refit from the journal at start-up. This is live only; it never runs offline.
- AUTO trades one style per symbol: the gate-allowed style with the best **train** expectancy. Others are refused
  as `not_primary_style`.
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
- weekend entry cut-off and flatten;
- margin ladder;
- reduce-only LLM governor;
- single-instance engine lock.

**Recommended, not built:**
- gap-adjusted sizing from real MT5 weekend gaps;
- a margin stress test on the whole book;
- VaR/ES, plus the correlation input to portfolio heat, which is currently dead;
- per-asset-class notional caps;
- an external dead-man switch;
- a holiday calendar (reuse `us_holidays`);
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
- **Forward demo evidence:** about 30 trades per cell on USDCAD DAY, USDCAD SWING and NZDUSD H4. At their trade
  rates this takes roughly 3–8 months.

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
