# Gold audit: sessions, timeframes, styles (2026-12-02)

This answers the brief "Deep Research, Audit & Optimization of Gold Trading…", phase 1: find the real reasons gold trades only in Asia and on one timeframe, then propose evidence-based improvements **before** touching production logic. **Nothing in production was changed.**

The data is real XM MT5 history: M1 from 2015-01 to 2026-12-02, 4.2 M bars. Times are on the broker clock (New York + 7 h). The holdout is 2025-12 onward, and it has been looked at before, so it is a necessary check, not a blind one. To reproduce, run `python -m tools.research.gold_sessions`.

## 1. Why gold trades only in Asia: code facts

It is not a bug or a session filter. Two deliberate settings combine:

1. **The only gold module that can send orders is `gold_asia`.**
   - `jarvis/forward_tests/gold_asia.py:41`: `ENTRY_AT, ENTRY_LATEST, EXIT_AT = "01:00", "01:30", "10:00"`.
   - It buys once per weekday at 01:00 broker and exits at 10:00, with an account-sized stop (`stop_pct_for_equity`, :71).
   - This window was pre-registered in CALENDAR_EDGES_PREREG_2026-12-01. It is the only gold rule that has passed the gate.
2. **The legacy engine, which could trade gold in any session, does not send orders.**
   - `config/settings.json`: `trading.engine_dispatch = false`, `disabled_styles = ["SCALP"]`, `trade_style = "AUTO"`.
   - The master switch is checked at `jarvis/application/orchestrator.py:3227`. The per-style list at :3237 is unset.
   - The engine still scans every style, but every setup ends in the journal, not at the broker. Dispatch was switched off after all legacy styles lost money on training data and in the holdout (STYLE_REDESIGN_RESULTS, Phase A).
   - The gold symbol profile has **no** session limit: `jarvis/intelligence/symbol_profile_config.py:482`, `session_restriction=False` (24/5 since 2026-11-14).

So gold trading follows the evidence: one rule passed, and it lives in Asia.

### Integration finding: AUTO is wired but has nothing to choose from

- **`trade_style = "AUTO"`** (`_apply_auto_style`, orchestrator.py:3144; `jarvis/intelligence/auto_style.py`) ranks only legacy-engine candidates. With dispatch off, its picks never become orders.
- **Module `auto` mode** (`jarvis/forward_tests/modes.py`) runs as shadow because `allocator.VALIDATED = False` (`jarvis/intelligence/allocator.py:23`). The allocator failed its walk-forward: paired t −2.82, holdout −7.1 %.
- **The timeframe hierarchy** (`STYLE_SPEED` / `faster_style_conflict`, orchestrator.py:82–107) is top-down by design. It only filters the legacy engine, which doesn't dispatch.

These parts are connected correctly. They are inert because no candidate they choose between has a proven edge. A selector cannot create edge from components that have none: picking the best of 72 each year already failed (holdout −8.1 %).

## 2. Why Asia: the market facts (new measurement)

### Long drift by session, 2015–2025-11, net of XM cost

| Session (broker) | Days | Long drift %/day | t | Positive years | Holdout % | Avg range % | Cost / range | Net long %/yr |
|---|---|---|---|---|---|---|---|---|
| **Asia 01:00–10:00** | 2806 | **+0.048** | **6.04** | **10/11** | **+17.9** | 0.72 | 1.7 % | **+9.7** |
| London 10:00–16:30 | 2816 | +0.004 | 0.40 | 8/11 | −8.6 | 0.81 | 1.3 % | −1.3 |
| Overlap 16:30–19:00 | 2815 | +0.001 | 0.11 | 5/11 | −15.8 | 0.69 | 1.6 % | −2.1 |
| NY late 19:00–23:00 | 2724 | −0.000 | −0.06 | 6/11 | −10.3 | 0.52 | 2.2 % | −2.4 |

Almost all of gold's rise happens in Asian hours; London and New York contribute nothing net. The session-level numbers here are on bid bars with a flat cost; the tradeable figure is the live-rule replay (t 2.24, 3514 trades, holdout +21.25 %).

### Hour by hour (pre-holdout, broker hour, basis points)

| Hour | 0 | **1** | **2** | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10–23 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Mean bp | 2.5 | **2.7** | **0.8** | 0.3 | 0.4 | 0.3 | 0.0 | 0.3 | 0.2 | −0.1 | each between −0.9 and +0.8 |
| t | 0.9 | **8.4** | **3.4** | 0.9 | 1.1 | 1.0 | −0.1 | 1.2 | 0.7 | −0.3 | all \|t\| < 1.5 |

- About 73 % of the 01:00–10:00 drift (3.5 of 4.8 bp) arrives in the first two hours.
- **This is not a spread artefact:** the median spread is 21 points at 01:00 and 20 points at 01:59, a 0.01 move against a drift of about $1.
- Hour 0 (rollover, median spread 11 points over thin bars) is noisy (t 0.9). The live rule correctly waits until 01:00.

## 3. Why only one timeframe: cost against bar size

XM's median round trip on gold is $0.175/oz: spread plus slippage, with no commission. As a share of the median bar range:

| Timeframe | Asia | London | Overlap |
|---|---|---|---|
| M1 | **56 %** | 35 % | 23 % |
| M5 | 22 % | 14 % | 10 % |
| M15 | 12 % | 8 % | 5 % |
| H1 | 6 % | 4 % | 3 % |

On M1 a scalp pays a third to half of a typical bar's move before it starts. That is why every M1/M5 gold rule tested has failed:
- the LOWTF overlays (1 of 149 passed, and not on gold);
- the 30-minute opening-range breakout (best XAUUSD t 0.82);
- the Phase A SCALP family (0 of 49 configs).

The only gross edge found anywhere, the M1 overshoot fade (t 9.6 gross), needs costs at about 7 % of XM's.

## 4. Everything already tested on gold (all failed the pre-registered gate)

| Idea | Result | Source |
|---|---|---|
| Vol-managed sizing (21 d / 63 d) | OOS t 2.2 → 3.1, but holdout −17.6 % vs base | STYLE_REDESIGN_RESULTS X3 |
| Regime gate (vol percentile + efficiency ratio) | Same pattern: better in-sample, worse holdout | A2 |
| Meta-labeling (triple barrier, purged CV) | Paired t −0.44, holdout −19.5 % | A1 |
| Trend filter (only above SMA20) | Paired t −2.53 | R2 L5 |
| Break-even at +0.5R | Paired t +1.72, holdout −1.6 % (near miss) | LOWTF §1 |
| Time stop 05:00 | Paired t +0.63, holdout +3.6 % | LOWTF §1 |
| Exit at 16:30 (hold into London) | Paired t −0.13, holdout +8.0 % | R2 L6 |
| M1 execution vs M5 | Paired t −19 (bar/spread recording difference) | Phase A |
| Multi-timeframe prediction (D1/H4/H1/EURUSD/US session, logistic, ridge, rule) | Holdout −18 % vs base | Addendum 4 |
| Legacy SMC styles on gold, all timeframes | Lost on training data and holdout | Phase A |
| Allocator choosing modules dynamically | Paired t −2.82, holdout −7.1 % | Phase D |

## 5. The binding constraint is account size, not session or timeframe

At $449 equity, gold's minimum 0.01 lot is about $3,640 of exposure (8.1×). The replay's worst drawdown at that size is **−92.8 %** (R4). Gold's mode is your decision (kept real on 2026-12-02); this report doesn't reopen it. Every proposal below has to work at that size or wait for more equity.

## 6. Proposals, ranked by expected value

Each is research or shadow only until it passes. Acceptance criteria are fixed here, **before** any run.

### P1. Shorter hold (exit 03:00) as a risk cut, judged forward
- **Why:** it keeps about 73 % of the drift for 2 of the 9 hours of exposure. Less time in the market at 8× leverage means smaller overnight and London shocks.
- **Caveat:** the idea comes from looking at this history (section 2), so a backtest on the same data can't prove it. The 05:00 time stop already showed "not worse" (paired t +0.63).
- **Test:** a virtual shadow variant (same 01:00 entries, exit 03:00), run next to the live rule. Booking and costs follow the live journal.
- **Accept only if,** after ≥ 120 paired trading days:
  - mean paired difference ≥ 0;
  - realized daily volatility of the variant ≤ 60 % of live;
  - worst variant day no worse than live's worst.
- **If accepted,** it is a production change, so ask the operator before switching.
- **Cost:** small. One more `_LeadBase`-style shadow sleeve reusing `gold_asia` signals.

### P2. Capture live gold fills before any cost-sensitive work
- **Why:** every scalping verdict depends on cost. The model uses historical bar spreads, and only a few live fills store `spread_at_fill`. Fill capture now exists in `gated_forward_entry`, so the evidence will build up.
- **Test:** after ≥ 30 gold fills, compare the measured round trip with $0.175/oz.
- **Accept:** if measured cost is ≤ 50 % of the model, re-run the Phase A SCALP grid at measured cost (pre-registered as a new addendum). Otherwise, close the M1/M5 gold scalping line for this broker.

### P3. Cost venue study for the M1 overshoot fade (research only)
- **Finding:** the only gross M1 edge needs about 7 % of XM's cost. That suggests a raw-spread account with commission.
- **Test:** for each candidate account type, compute the break-even from published spread plus commission. No data purchase, no account opening (both are operator decisions).
- **Accept:** a venue whose all-in cost is ≤ 7 % of XM's; only then pre-register a full gate run.

### P4. Leave unchanged (evidence says no)
- **No trading gold in London or New York:** no drift, negative holdout.
- **No dynamic timeframe or style switching for gold:** no component has edge for a selector to pick, and both the MTF predictor and the allocator lost in the holdout.
- **Keep legacy dispatch off for gold:** the counterfactual tracker keeps collecting evidence. Revisit when a style has ≥ 100 counterfactual trades with SPRT "edge".

### P5. Small integration clarity fix (optional, UI only)
The dashboard shows `trade_style = AUTO`, but with dispatch off it picks nothing that trades. A one-line status ("AUTO: inactive, engine dispatch off") on the Strategies tab would make that clear. Behaviour doesn't change.

## 7. Phases 2–6 of the brief: what the evidence supports

| Brief phase | Status |
|---|---|
| Dynamic timeframe selection (M1–D1) | **Not supported.** Timeframe choice doesn't create gold edge (sections 3–4). Keep the existing hierarchy as a filter for the legacy engine only. |
| M1/M5/M15 scalping | **Blocked by cost** at XM (section 3). P2 and P3 are the only open routes. |
| Dynamic style selection / AUTO | **Exists and wired** (`auto_style.py`, allocator). Inert until a component passes. The allocator needs a fresh pre-registration and forward evidence. |
| Multi-timeframe intelligence | **Tested, failed** (addendum 4). |
| Trade management and risk | P1 (shorter hold) is the only open candidate; break-even at 0.5R stays a near miss. Account size is the real risk lever. |
| Walk-forward, paired tests, costs | Done for every row above; harness in `tools/research/`. |

**Bottom line:** gold trades only in Asia because that is the only place its edge exists after XM's costs, and only on one timeframe because shorter bars are eaten by cost. The production strategy stays as it is. The only change worth testing next is P1, a shorter hold run forward in shadow.
