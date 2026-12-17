# System audit: faults found, reproduced and fixed (2026-12-16)

Every fault below was reproduced (failing test, live API answer or both) before the code changed.
Tests: `tests/test_audit_2026_12_16.py` unless another file is named. Nothing in `config/settings.json` was changed.

The Python fixes run only after an engine restart. The rebuilt page was live at once, so until then it still shows the old server's
numbers: 8 of 8 symbols cleared, refused setups with the generic reason, and the consensus tab hanging.

## Order and safety faults

| Fault | Proof | Fix |
|---|---|---|
| A forward-test trade stayed open when its close failed or the broker could not be read: the record said "closed" and nothing retried (gold, IBS, dip-buy) | 6 failing tests; MT5 did return `positions_get None: IPC recv failed` on 15 Dec 22:13 UTC | The exit stays due and is retried until the broker confirms (IBS and dip-buy give up after 36 hours, as before) |
| Emergency stop skipped closing positions when pending orders could not be read (`orders_get` error raised first) | failing test | Cancel and close are independent; the answer says what was left |
| "Close all" and emergency stop answered SUCCESS when closes failed or positions could not be read | 3 failing tests | FAILED with the count and reason |
| The portfolio "Management" selector said SUCCESS for engine trades, which ignore it | failing test | Refused for engine trades; the page shows "Engine rules" |
| Emptying the target of a pending order, or typing an unreadable number, was ignored but shown as saved | code path, `orderEdit.test.ts` | An empty target clears it; a bad price or stop cannot be sent |
| Opening the dashboard could trip and store a module's kill switch | failing test | Display reads no longer store it |

## Faults that stopped a feature

| Fault | Proof | Fix |
|---|---|---|
| Signals > AI consensus hung for good after about a minute (a lock taken twice), and Style reliability with it, until the engine restarts | live: no answer in 110 s; failing test | Re-entrant lock |
| The daily summary waited up to 170 s for a slow AI answer | live timing | 20 s limit, then the plain summary |
| The test suite never finished: a research script ran a full replay when imported | stack dump | Import sweep skips `research_out` |

## Wrong numbers on screen

| Where | Was | Now |
|---|---|---|
| Deployment gate | 8 of 8 symbols "Cleared"; all 8 trade only by demo override | "Demo override" with the evidence |
| Refused setups | Listed every setup, the accepted one too, with one generic reason and an "outcome" that was not one | Only setups with a side, with the failed check; those that passed the gate are shown as waiting |
| Gate statistics, 7 days | Stopped at 1,000 attempts | All (1,988 on 16 Dec) |
| F&O turnover | 100,000 times too large (NSE sends rupees) | Correct |
| Spread/ATR in the market-condition score | Wrong pip size for several symbols | Symbol registry; its evidence window restarts |
| Performance by symbol | USDJPY and USDJPY# (and gold, oil) split | One row per market |
| Broker-only history rows | Entry price equal to the exit price | Opening deal's price, or "-" |
| Also | Out-of-sample win rate 0.0% when unknown; style table zeros when unmeasured; session always "global"; no badge on breaking news; adviser record cut at 200; equity comparison without its figures | Fixed |
| Monitor | Warned about engine order affordability while engine orders are off | Quiet while off |

## Calibration

The daily job ran on 16 Dec at 03:30 without error: 55 cells, 404 scored setups, 0 cells earned, 0 changes. The refusal
switch has 46 of the 100 refused paper trades it needs (mean -0.008R), so it stays in shadow. The weekly run is next due
19 Dec. No threshold was changed: there is no evidence that a different value is better.

## Profit

No symbol has a proven edge, and this audit does not create one. The table is demo trades only. The dashboard's all-account
total, live accounts included, is -$1,693.88 over 1,088 closed trades (XAUUSD -$1,305.18). Closed demo trades, all time:

| Symbol | Trades | Net $ | Profit factor | t |
|---|---|---|---|---|
| XAUUSD | 93 | -73.20 | 0.79 | -0.82 |
| GOLD.i# | 5 | -36.50 | 0.39 | -0.87 |
| EURUSD | 111 | -31.81 | 0.66 | -1.43 |
| US30 | 3 | -25.61 | 0.00 | -5.83 |
| GBPUSD | 32 | -16.11 | 0.33 | -2.21 |
| SOLUSD | 27 | -9.22 | 0.24 | -2.96 |
| USDJPY and USDJPY# | 21 | -4.02 | - | - |
| GER40 | 2 | -7.87 | 0.00 | - |
| USDCHF | 3 | -6.65 | 0.00 | -2.12 |
| ETHBTC | 17 | -4.93 | 0.10 | -3.36 |
| UK100 | 6 | -4.70 | 0.57 | -0.57 |
| USDCAD | 8 | -2.15 | 0.54 | -0.70 |
| NZDUSD | 8 | +3.41 | 1.75 | 0.60 |
| BTCUSD | 102 | +7.03 | 1.05 | 0.17 |
| ETHUSD | 96 | +11.04 | 1.34 | 0.72 |

A t between about -2 and 2 is not distinguishable from luck, so no winner here is proven; SOLUSD, ETHBTC and GBPUSD lose by more than
luck explains (US30, GER40 and USDCHF have 2-3 trades each, too few to judge). Earlier searches found 0 passing cells of 976 and 0 of 384; the
long-only test of 16 Dec failed its own rule. Another search over the same history would only find luck, so none was run.

## Not checked or left open

- The exit retry, emergency stop and close-all fixes were tested against a simulated broker, not by failing real orders.
- The history entry price has a test but has not run against the connected broker.
- The SOLUSD H4 forward test forgets its last bar on a restart. It could enter twice only if a fresh crossover trade was stopped
  out within the same 4-hour bar as the restart.
- A throwaway server used for checking read the MT5 terminal in paper mode for about two minutes; it sent no orders.

## Operator state, left as found

- `trading.engine_dispatch` and `trading.calibrated_policy_trader` are `false` in the uncommitted `config/settings.json`. The last
  version recorded in the settings registry (v33, 13 Dec) has engine dispatch on, set by the operator.
- The uncommitted $440 equity gate keeps gold in shadow at about $420, although XAUUSD is in `risk.min_lot_override_symbols`.
