# Allocator v2 — validation result (2026-12-16)

Contract: `reports/ALLOCATOR_V2_PREREG_2026-12-16.md` (frozen before any v2 code was written).
Raw output: `research_out/allocator_v2/allocator_v2.json`. Nothing was tuned after these runs.

## Verdict: FAIL — hypothesis rejected at Gate 1

| Gate | Rule (frozen) | Result |
|---|---|---|
| 1 — historical replay, no demotion of a research-PASSED module | every PASSED module stays real through its replay | **FAIL**: gold_asia demoted at replay trade **29**; USDJPY and IBS stayed real |
| 2 — fresh evidence from the 2026-12-16T06:12:16Z cutover | paired daily t ≥ 2 and holdout ≥ 0, min 60 days / 40 trades per module | **INSUFFICIENT_EVIDENCE**: 0 fresh shadow trades, 0 fresh days |

Both gates are required, so the hypothesis is rejected. `allocator.VALIDATED` remains `False`,
`auto` still sends no real orders, and no config, gate, or order path was changed.

## What Gate 1 actually observed

Gold's replay starts with a run of roughly twenty stop-outs (`net_pct` about −0.43 % each).
With the v2 prior (full-replay mean 0.0200 % haircut to 0.0100, sd = 0.4286/√30 ≈ 0.0782),
`P(mu > 0)` falls from 0.55 at trade 1 to **0.17 at trade 29**, below the frozen demote
threshold of 0.20. The rules therefore demote gold at 29; it later re-promotes and ends real.

This is a genuine falsification of the stated hypothesis, not an implementation bug: the
no-demotion criterion was written into the pre-registration before the run. The pre-registration
contains an internal wording tension — the main clause says "stays real for the whole replay"
while a parenthetical says "zero unjustified demotions" — and the **stricter main clause was
applied**. A demotion after 29 trades at P = 0.17 could reasonably be called justified, but
re-interpreting the rule after seeing the data would be tuning, so it was not done.

The original v1 failure it aimed at (gold held in shadow from 2015 to 2026 by an early-window
negative prior) is therefore **not securely fixed**: v2 starts gold real but can still demote
it on the same early bad run, and only re-promotes after 40 trades with strong evidence.

## Gate 2 status

The cutover is after the newest shadow row in every module's journal, so the fresh window is
empty. The tool returns `INSUFFICIENT_EVIDENCE` by design and does not relax the minimum
sample to force a verdict. It can be re-run at any time:

```bash
python -m tools.research.allocator_v2_validate
```

## Consequence and next step

Per the pre-registration: **no re-cut, no threshold tuning, no second run on the same window**.
A revised allocator (e.g. a demotion rule that requires more trades or a lower probability
threshold, or a state that cannot flap) is a **new hypothesis** requiring a new pre-registration
and a fresh cutover. That was not done here. The study infrastructure, the frozen cutover and
the read-only evidence view remain in place so fresh forward data keeps accumulating.
