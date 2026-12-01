# Architecture plan — 2026-12-01

Branch `refactor/architecture` (worktree `D:\HM_V5.0\HM_arch_wt`), based on `feat/profit-research` @ `e12e554`.
Goal: make the code easier to change safely **without changing any trading behaviour**. Nothing is removed.

## What the code looks like today

| Area | Size | Main problem |
|---|---|---|
| `jarvis/intelligence/` | 14.5k lines, 28 files | `DecisionEngine.evaluate` is **one 1,128-line method**; `_apply_quality_gate` is 683 lines; `DynamicRiskAndLevelsEngine.calculate_levels` is **one 1,644-line method** |
| `jarvis/application/orchestrator.py` | 3,590 lines, 1 class, 53 methods | `run_cycle_for_symbol` is 846 lines (7 numbered phases inline); `_orchestration_loop_single_pass` 383; `_on_trade_closed` 250 |
| `jarvis/execution/position_monitor.py` | 3,100 lines | `_manage_single_position` is 890 lines |
| `jarvis/api/server.py` | 2,535 lines | `do_GET` (690) and `do_POST` (671) are long `if/elif path ==` chains |
| `jarvis/market/news.py` | 3,679 lines | 5 feed fetchers + calendar + formatting in one class |
| `jarvis/config/settings.py` | 621 lines | 6 sections load through one generic `_load_section`; **`trading`, `risk` and `ml` load through ~150 lines of hand-written per-key code**, so every new flag needs two edits and validation differs key by key |
| `jarvis/forward_tests/` | 1.5k lines | `_LeadBase` lives inside `research_leads.py`; `donchian_eth_h4`, `trend_router`, `index_dipbuy` re-implement its `_halted` / `_mine` |
| `tools/` | 65 scripts + 95 in `legacy_audits/` (49k lines) | Research scripts; duplication is almost all inside `legacy_audits/` |

Checked and **not** a problem:
- **Circular imports:** none at module level (Tarjan SCC over the full `jarvis` graph). Four function-level imports hide a cycle (`data.market_data_provider ↔ tradingview_provider`, `markets.data.store ↔ adviser.fno / alerts / ledger`); they work and are left alone.
- **Dead code:** `tools/dead_code_audit.py` flags 37 `jarvis` modules, but they are reached dynamically (Markets adviser via `/api/markets/*`, AI copilot, the research optimisers used by `tools/`). They are features, so nothing is deleted.
- **Frontend:** 8k lines, largest file 514 lines. Fine as it is.
- **`market/` vs `markets/` naming:** confusing (bot analysis vs equities/F&O adviser), but renaming touches 200+ imports for no behaviour gain. Left alone.

## Constraints every step keeps

- Same class names, module paths, public functions, and **every existing method name and signature**. Tests call about 40 private methods directly (`_manage_single_position`, `_apply_quality_gate`, `_resolve_market_trend_and_bias`, `_on_trade_closed` …) and patch module-level names (`orchestrator.ExecutionEngine`, `orchestrator.MT5…`, `orchestrator.datetime`, `orchestrator.ThreadPoolExecutor`). All of those keep working.
- Splitting a long method means **extract-method on the same class**: the code moves verbatim into private `_phase_…` methods, locals are passed in and returned explicitly, and early `return`s become `if result is not None: return result`. No logic edits mixed in.
- No new settings are needed, because nothing changes behaviour.
- One commit per step. Tracked `data/*.db` files the tests touch are never committed.

## Verification for every step

1. Full suite: `python -m pytest -q -p no:cacheprovider` must match the baseline (0 failures).
2. **Backtest parity grid** (it runs `DecisionEngine`, `dynamic_levels`, `RiskEngine`, `exit_policy`, `market_context`): `tools/backtests/run_mode_backtest.py` over a fixed window on the worktree's real-MT5 snapshot, XAUUSD / BTCUSD / EURUSD / USDJPY × SWING / DAY_TRADING / SCALP. Every trade list must be byte-identical to the baseline (ignoring `elapsed_sec`). The baseline is run twice first to prove it is deterministic.
3. The orchestrator, position monitor and API server are not exercised by the backtest. For them the suite is the check (36, 32 and many endpoint test files respectively), plus `tools/audit_endpoints.py` for the route table.

## Steps, in priority order

| # | Step | Risk | Value | Covered by |
|---|---|---|---|---|
| 1 | **Settings loader: declarative.** Replace the hand-written `trading` / `risk` / `ml` blocks with one table of `(json_key, attr, parser)` that reproduces today's per-key quirks exactly (e.g. `allowed_symbols → symbols`, `trade_style` upper-cased, `exit_mode` restricted to two values, int-or-bool checks). First add a characterization test that feeds roughly 60 valid, invalid and edge-case JSON inputs through the **current** loader and freezes the results. | Low | High: every future flag is one line | new characterization test + suite |
| 2 | **`DecisionEngine.evaluate` → phases:** `_phase_probability_adjustments` (steps 1–4.8), `_phase_select_strategy_by_ev` (step 5), `_phase_post_selection_gates`, `_phase_order_type_and_geometry`. `evaluate` becomes a short sequence of calls. | Medium | High: the core decision path | parity grid + suite |
| 3 | **`DecisionEngine._apply_quality_gate` → gate groups** (structure, confluence, cost/RR, session, symbol-specific vetoes). Same order, same accumulators. | Medium | High | parity grid + suite |
| 4 | **`DynamicRiskAndLevelsEngine.calculate_levels` → phases** (stop base, structure/liquidity floors, target geometry, style rescale, final sanity) | Medium | High: the largest single method | parity grid + suite |
| 5 | **`JarvisOrchestrator.run_cycle_for_symbol` → its 7 numbered phases:** `_cycle_prechecks`, `_cycle_fetch_frames`, `_cycle_context_and_regime`, `_cycle_direction_and_analysts`, (evaluate), `_cycle_authorize_entry`, `_cycle_execute` | Medium | High: the live hot path | suite (36 orchestrator test files) |
| 6 | **`PositionMonitorEngine._manage_single_position` → phases** (state refresh, protocols, exits, trailing, journaling) | Medium | Medium | suite (32 test files) |
| 7 | **API server routing tables:** `do_GET` / `do_POST` become an ordered `(matcher, handler)` list that keeps today's matching order (prefix routes stay after exact ones), with each branch body moved verbatim into a `_get_…` / `_post_…` method | Low–Medium | Medium | suite + `tools/audit_endpoints.py` |
| 8 | **Forward-test base:** move `_LeadBase` to `forward_tests/base.py` (still re-exported from `research_leads`), and let `donchian_eth_h4` / `trend_router` / `index_dipbuy` reuse its `_halted` / `_mine` only where the bodies are identical | Low | Low–Medium | suite |

Optional, only if you want them (not started without a yes):
- **9.** Split `LiveNewsEngine` feed fetchers (`_fetch_faireconomy_feed`, `_fetch_myfxbook_feed`, RSS) into `market/news_feeds.py`, keeping the methods as delegators.
- **10.** Point `tools/dead_code_audit.py` at the dynamic entry points (`markets.api`, `ai.*`) so it stops reporting live features as dead. This changes the tool only.
- **11.** Asset-class helpers exist four times (`symbol_registry.asset_class_of`, `sessions.symbol_class`, `decision_engine._is_forex`, `smt_divergence.is_metal/is_index`). Merge them only where a test proves identical output on every registry symbol. Where the outputs differ, that is a behaviour question for you, not a refactor.

Deliberately **not** in the plan: renaming packages, moving classes between modules, deleting `tools/legacy_audits/`, touching the frontend, and replacing `getattr(SETTINGS.x, "k", default)` (37 places). Each of these is churn or a behaviour risk with no maintainability payoff that justifies it.

## Cost

Each step takes one ~10-minute suite run plus about 5 minutes of parity grid. Steps 1–8 add up to roughly 2–3 hours of verification time. The work ends as one PR from `refactor/architecture` onto `feat/profit-research`, with one commit per step.

## Result (2026-12-01)

Steps 1–8 are done, one commit each (`42a45dd`..`336e3ad`).

| Method | Lines before → after |
|---|---|
| `DecisionEngine.evaluate` | 1,128 → 189 |
| `DecisionEngine._apply_quality_gate` | 683 → 137 |
| `DynamicRiskAndLevelsEngine.calculate_levels` | 1,644 → 623 |
| `JarvisOrchestrator.run_cycle_for_symbol` | 846 → 92 |
| `PositionMonitorEngine._manage_single_position` | 890 → 68 |
| `JarvisRequestHandler.do_GET` / `do_POST` | 690 / 671 → 110 / 193 |

Verification:
- Parity grid (4 symbols × SWING / DAY_TRADING / SCALP): baseline run twice, identical (12 cells, 814 trades); the refactored tree is identical to both.
- Full suite: 4,703 passed, 0 failed, 17 skipped.
- `tools/audit_endpoints.py --start-server`: 96/96 UI endpoints dispatched.
- Every split was made by a script that moves statements verbatim and refuses any cut it cannot prove safe (a name that might be unbound, a closure that would see another binding, an exception handler that reads a moved name); each moved statement re-parses to the original AST.

Where the work differs from the plan:
- Step 1 added two characterization cases (a non-object `trading` block) before the loader change: a broken loader passed the original 53.
- Step 4 keeps the MTF refinement block and the HOLD branch inside `calculate_levels`; it splits the BUY and SELL branches.
- Step 5 and 6 phases that can return early return `PhaseDone(outputs)` (`jarvis/common/phases.py`) when they finish; any other value is the original method's early return, passed on unchanged.
- Step 6 needed one behaviour change, approved and committed on its own (`e13d876`): `spec = None` when the symbol lookup fails, which used to leave `spec` unbound and crash that position's tick.
- Step 7 keeps the `if/elif` chain (one line per route, same matching order) instead of a `(matcher, handler)` list; each branch body is now a `_get_*` / `_post_*` method.
- Two source-pin tests now read the phase method that holds the code they pin (`_phase_post_selection_gates`, `_cycle_authorize_entry`).
