# Review of the uncommitted 2026-12-07 changes — 2026-12-08

## Background
- 83 code files in the live checkout were changed on 2026-12-07 between 02:59 and 03:25 and never committed. By line count that is +1,911/−1,265; ignoring whitespace and line endings it is about +1,225/−508 across 68 files.
- A new test file came with them, `tests/test_audit_hardening_regressions.py`, along with a rebuilt dashboard.
- The running engine (started 2026-12-06 05:51 UTC) never loaded any of it.

**What was done to make it safe:**
- Backups: `D:\HM_V5.0\HM_arch_scratch\wip_2026-12-07\wip.patch` and `untracked.tar`.
- The work was moved to branch `review/wip-2026-12-07` (worktree `D:\HM_V5.0\HM_wip_wt`).
- The live checkout's code was stashed (`stash@{0}`: "wip 2026-12-07 code (under review in HM_wip_wt)"), so a watchdog restart runs the published code.
- The live dashboard still loads (index and script both return 200).

## How it was reviewed
- Three independent reviewers read the diff against `main` by area, each reading the code around every hunk:
  - the order path
  - risk, the orchestrator and data
  - the API, login, startup scripts, AI providers and markets data
- Each finding below was checked in the code before acting on it.

## Verdict
Most of the work is correct and worth keeping:
- **Thread safety:** locks on shared caches and state, atomic file writes, and SQLite `busy_timeout`.
- **Order sending:** a broker call that times out can no longer be sent again by its worker after the caller has given up (the `cancelled` event). The retry on retcode 10031 (connection) is gone, because it could duplicate an order.
- **Partial closes:** volumes are floored to the broker step, and paper P&L is fixed.
- **Fail closed:** the pre-send re-check runs whenever the order type, stop, target or lots changed after verification.
- **Login and remote access:**
  - Forwarded headers from the tunnels (`CF-Connecting-IP`, `CF-Ray`, `X-Real-IP`, `Forwarded`) now count as remote.
  - The IPv6 Host parsing is fixed.
  - The lockout is checked before the user lookup, and a pending or rejected status is revealed only after the password matches, so user names can't be probed.
  - The login response carries no token.
  - Error responses no longer include exception text.
  - Static file serving now uses `commonpath`, which fixes a path traversal.
  - The admin password is no longer printed at startup.
  - Admin is now required for mode, kill switch, drawdown reset, symbol toggles and settings rollback.
- **Risk:** every sizing change tightens. Zero risk now means zero lots, and a governor multiplier of 0 halts instead of becoming 1×. The loss cooldown covers 3–4 losses. No limit was loosened, and no saved state or database schema changed.

## Corrected (wrong or risky in the 7 Dec work)
| # | Where | Problem | Fix |
|---|---|---|---|
| 1 | `execution_engine.py` `_pre_send_verify` | `callable(is_paper_or_offline)` is False for a property, so "require a live price before sending" never switched on | Read the property |
| 2 | `mt5_client.get_open_positions` | The "read ok" flag was only reset inside the lock, so a reconnect error or busy lock left the last read's True with `[]`, meaning a false "flat" | Reset the flag first |
| 3 | `execution_engine._pre_send_verify`, `orchestrator` mode switch, `server.py` post-action re-sync (4 places) and manual desk risk check | A failed positions read (`[]`) was taken as "no positions": duplicate and stacking checks passed, the mode could switch with open trades, and the state manager's positions were wiped | Each now fails closed, or skips the re-sync |
| 4 | `trade_guard._r_price_drift` | Matched only the word "LIMIT", while the engine now records "BUY_LIMIT"/"SELL_LIMIT", so limit orders were judged as market orders on the re-check | Match any limit type |
| 5 | `orchestrator` sweep and arbiter dispatch | Risk was reserved before the duplicate claim. The losing dispatch then released it, wiping the winner's reservation for its 15 s window. The sweep path had this bug on `main` too | Reserve only after winning the claim (both paths) |
| 6 | `tradingview_provider.py` | Removed the 1 s process-wide socket timeout, so a network call without its own timeout could hang a worker | Restored (it is what the live engine runs with) |
| 7 | `remote_auth.verify_credentials` | bcrypt (~0.1–0.3 s) ran inside the lock that every authenticated request takes, so login spam stalled the API, including close and cancel | Hash outside the lock |
| 8 | `server._effective_client_ip` | Used the leftmost `X-Forwarded-For` entry, which the caller chooses, so the per-IP lockout could be dodged | Use the entry the tunnel appended (rightmost) |
| 9 | `mt5_client` symbol and spec caches | Plain dictionary reads went under the broker lock, which raises while a hung broker call holds it, so cached lookups failed | Cache reads and writes are off the broker lock (single dict operations are atomic) |

Tests for 1–4 and 7–8: `tests/test_wip_review_fixes.py`.

## Checked and kept
- **`exit_policy.py` `import dataclasses`:** a reviewer thought this would switch on exit variants that used to crash. `main` already imported it locally, so live exits are unchanged.
- **`opportunity_arbiter.is_exec_ready` accepting "BUY_LIMIT"/"SELL_LIMIT":** only the execution engine writes those values, after placing a limit. It keeps the arbiter consistent and doesn't widen what is sent.
- **The new `/health` "monitor never started" rule:** the live engine's monitor refreshes every ~21 s (`monitor_age_sec` 21.2), so it won't fire in normal running.
- **Recording the executable stop distance on the decision:** only the backtester and the record output read it.
- **`get_pending_orders` cache path under the broker lock:** it raises when the lock is busy. That fails closed in the same way as its existing "orders_get failed" error.

## Left as is, noted
- **`circuit_breaker`:** the 0.25× streak multiplier now applies from 4 losses up to the limit minus 1. That's identical at the default limit of 5.
- **`winrate_targeting`:** regime geometry is refitted with each regime's own threshold. This is a leakage fix, and the calibration profile will change at the next recalibration.
- **Scalp cost for non-FX:** now 0.15 × spread. Scalp is paper only.
- **`hm_supervisor`:** an empty or non-JSON 5xx health reply now counts as unreachable, which leads to a restart after `UNREACHABLE_S`. It also loads `.env`.
- **`remote_auth`:** the `_tokens` dict lookup is not constant time (unchanged from `main`; the HMAC check precedes it).
- **Tunnel providers:** we still trust that none of them lets a caller set `Host: localhost` (the same assumption as `main`).

# Phase 2: code upgrades from the audit (same branch)

| Item | Change |
|---|---|
| H1: broker calls without the broker lock | `broker_lock.SHARED` is now the one process-wide lock (`MT5Client._shared_lock` is the same object). `broker_lock.locked(fn, ...)` runs a call under it. Routed through it: `trade_math.order_profit_ccy`, `smt_divergence` (12 rate fetches), `market_context` (2), `intermarket` (1), `drawdown` broker clock, `gold_asia`/`index_ibs` `symbol_info`, `decision_engine` `terminal_info`, and `market_data_provider` (its private lock was replaced by the shared one). The `jarvis.market` modules import it lazily to avoid an import cycle |
| H2: a failed positions read taken as flat | Fixed in Phase 1, items 2–3 |
| H3: tunnel traffic as local admin | Kept the 7 Dec fix; the forwarded-header and Host checks were verified |
| M3: final EV cost on the pre-adjustment stop | The final EV gate prices cost on the final stop distance (`_trade_cost_r`) |
| M4: equity-tier risk | Setups are scored at the configured `max_risk_per_trade_pct`. At $458 this is unchanged (1.0%); above $500 the old tier scored 0.5% while orders risked 1% |
| Fail-open | The strategy-quarantine check in the decision engine fails closed and logs. A failed `note_sent` and an unparseable pending order are now logged instead of silently passed |
| Log noise | The metals SMT divergence line moved from WARNING to DEBUG (~5k lines a day) |

## Checked and not a bug
- **index_ibs / index_dipbuy `last_bar` "stuck on 3 Dec":** `2026-12-03 22:00` UTC is broker midnight of Friday 4 Dec, which is the latest closed D1 bar until Monday's bar closes at 22:00 UTC on 7 Dec. The state was saved at 22:15 UTC.
- **Decision journal `executed` is null on every row:** the scan cycle never sends; orders go through the arbiter, whose `kind: dispatch` rows carry the status.
- **AUDUSD/NZDUSD left open over the weekend:** caused by the 6.9 h engine outage (4 Dec 21:23 to 5 Dec 04:15 UTC). The watchdog task added on 5 Dec covers it.

## Done 2026-12-09
- **COST #5: `initial_sl` backfilled** in the live `jarvis_history.db` from broker records only, after a backup to `D:\HM_V5.0\backups\2026-12-09\`. Rows with a stop went from 31 to 830 of 2,652 (799 from the opening order's stop). 1,822 stay unknown. Low-confidence journal matches were left out. Checked: no stop is on the wrong side of entry or more than 20% from it.
- **Unlocked MT5 calls in `database.py` (deal sync and probe) and `broker_symbols.py` (symbol probe)** now run under `broker_lock.SHARED`.

## Left alone
- **Orphan trades with no `closed_at`:** the broker has no deal history for them, so any close would be made up.
- **M2: GER40/UK100/USDJPY static fallback money values.** They're only used when the live broker spec is unreadable, and then orders can't be sent anyway.
- **`mt5_history.py`:** only offline tools call it, never the engine.
- **Not doing:** splitting the very large functions (M7), unifying the 10 ATR versions (M5), frontend major upgrades, and dependency pinning.
