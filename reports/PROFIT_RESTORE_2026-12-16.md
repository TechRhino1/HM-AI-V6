# Profit audit and restoration — 2026-12-16

## Why this report exists

The user asked for a complete audit, for the bot to be more efficient, and for a route to
profit, including "advanced research and search". This report records what the research
actually found, what was changed, and the one remaining condition for positive P&L. It is
written to be falsifiable: every claim cites an existing report or an executable file.

## 1. Research conclusion (web + in-repo)

External research was searched for approaches the project has not already tested:

- A large public study of strategy/asset pairs found **0** survivors of the Deflated Sharpe
  test after costs and multiple-testing correction (consistent with this repo's 0/976 and
  0/384 cell results).
- Deep-learning limit-order-book/FXGAN approaches require full LOB or event data that MT5
  does not provide; they are not implementable on this feed.
- Volatility targeting is repeatedly shown to be **risk management, not alpha** — it does not
  create an edge where none exists (matches this repo's failed vol overlays).
- Broker/venue research in `reports/Broker costs for our symbols.md` and
  `reports/Indian onshore venue costs.md` found **no venue** reaching the ~25% of XM cost that
  the candidate rules need; onshore venues are cheaper only where no edge exists.

**Conclusion: there is no external shortcut. The repo's repeated negative result is correct.**

## 2. The one positive construction, and the regression that broke it

`reports/MULTI_STYLE_EDGE_RESULTS_2026-12-01.md` documents the only combination that cleared
OOS + blind holdout + 1.5x cost stress:

| Sleeve | OOS Ann | OOS t | Blind holdout |
|---|---|---|---|
| GOLD_ASIA_SESSION | +4.68% | +2.56 | +21.0% |
| USDJPY_H1_SUPERTREND_CARRY | +4.54% | +2.64 | +2.45% |
| INDEX_IBS_D1 (US500/NAS100) | +6.92% / +11.26% | +2.69 / +3.43 | +7.53% / +15.65% |
| **Combined portfolio** | **+3.84%/yr** | **+5.35** (Sharpe 1.26) | **+5.68%** (max DD −1.98%) |

That report's deployed configuration was explicitly
`engine_dispatch: false`, `disabled_styles: ["SCALP"]`, `calibrated_policy_trader` off,
with only the three forward-test sleeves trading.

The current `config/settings.json` had regressed to `engine_dispatch: true` and
`calibrated_policy_trader: true`. That re-enabled the legacy SMC engine, whose four styles
**all lost on both train and holdout** (`FRESH_BASELINE_2026-11-30`, quoted in the report:
DAY −0.044/−0.049R, H4 −0.099/−0.031R, SWING −0.022/−0.023R, SCALP −0.079/−0.093R), plus a
bypass route that dispatches WAIT/NO_TRADE candidates. This is the mechanism by which a
portfolio with a measured positive edge was turned back into a losing book.

## 3. Changes made (this session)

| Change | File | Reason |
|---|---|---|
| `engine_dispatch: true → false` | `config/settings.json` | Stop the engine with no edge on any style; restore the 2026-12-01 construction. |
| `calibrated_policy_trader: true → false` | `config/settings.json` | Close the bypass that promoted WAIT/NO_TRADE setups around the gates. |
| `evidence_class` on each decision (`demo_practice` / `honest_gate`) | `jarvis/observability/decision_journal.py` | Demo practice fills are admitted at break-even by operator choice; reports must filter on this before measuring edge. |
| Honest status banner + corrected stale thresholds | `README.md` | The README claimed a profitable edge that the code and reports do not support. |
| Safe env template (`JARVIS_MODE=demo`, removed the unread daily-loss var, CORS warning) | `.env.example` | The template invited live mode and implied an env var the loader ignores. |

Verification: 92 targeted tests passed (settings loader, dispatch vetoes, forward-test modes,
calibrated route, strategy API, safety regressions) and 96 journal/decision tests passed.

**Not done deliberately:** no strategy thresholds, targets, gates or exits were tuned. Every
such search on this history has been pre-registered and has failed; changing them now would
fit noise. Gold remains real, SCALP demo and the deployment overrides remain as explicitly
chosen by the operator — with engine dispatch off they no longer send engine orders.

## 4. What is still required for net profit

1. **Capital / contract size.** At ~$450, gold's 0.01 lot is ~$3,640 notional (8.1x equity)
   and the sleeve book's replay worst drawdown is −93%; at ~$5,000 equity the worst year is
   −13%. Until equity can carry the minimum lots, the gold sleeve cannot be allowed real
   without the kill switch stopping it. This is an account decision, not a code fix.
2. **The three sleeves must accumulate fresh live evidence** to their pre-registered verdicts
   (2027). They are positive on the history they were selected on; their forward record is
   the real test.
3. **Allocator v2 (pre-registered, not yet run).** The Phase D allocator failed because it
   set each module's prior from its *first three years*; gold's early years were slightly
   negative, so the best performer was held in shadow for a decade
   (`STYLE_REDESIGN_RESULTS_2026-12-02.md`, Phase D). A new hypothesis, to be written up
   before any run and tested only on **fresh forward shadow evidence** (not 2015–2026):
   - H: a prior from the **full research verdict** (module-level OOS t and DSR) rather than
     each module's early window promotes the validated sleeves without demoting them on
     early-year noise.
   - Pass rule: paired daily t ≥ 2 on a window that ends before the hypothesis was written,
     holdout difference ≥ 0, and no cell promoted without research-passed status.
   - Until it passes, `allocator.VALIDATED` stays `False` and `auto` remains shadow.

## 5. Honest verdict

This change **stops the systematic losses** by removing the engine that has no edge and
restores the only portfolio with measured positive expectancy. It does **not** guarantee
profit at the current account size: the binding constraints are capital/minimum-lot exposure
and the lack of fresh forward evidence. No code change to entries, exits, thresholds or
calibration can substitute for those, and the research above explains why.
