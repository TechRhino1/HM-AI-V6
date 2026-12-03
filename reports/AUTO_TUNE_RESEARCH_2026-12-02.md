# Dynamic auto-tune walk-forward on live trades 2026-12-02

377 clean closed live demo trades. Before each entry, DYNAMIC selects symbols from the closes known at that moment. `actual R` is what each trade made; `lock R` is the same trade under the shipped exits (lock + hold list). Priors are the calibrated profiles of 2026-11-19 (730 days of bars, which overlaps this period); the live-only row uses no prior.

| Selection | trades kept | actual R | 1st half | 2nd half | lock R | 1st half | 2nd half |
|---|---|---|---|---|---|---|---|
| all symbols (today) | 377/377 | -45.2 | -40.3 | -5.0 | +53.4 | -29.2 | +82.6 |
| DYNAMIC (priors + live) | 142/377 | -20.3 | -12.4 | -7.9 | +42.4 | +5.6 | +36.8 |
| DYNAMIC (live only) | 160/377 | -14.9 | -10.0 | -4.9 | +24.9 | -18.5 | +43.4 |
| DYNAMIC (priors + live, learns lock R) | 173/377 | -14.3 | -9.4 | -4.9 | +79.3 | +9.9 | +69.4 |
| DYNAMIC (live only, learns lock R) | 218/377 | -14.8 | -10.9 | -3.8 | +70.7 | -2.4 | +73.1 |
| DYNAMIC (prior by sample, learns lock R) | 171/377 | -14.0 | -9.1 | -4.9 | +78.7 | +9.3 | +69.4 |
| DYNAMIC (prior by sample, learns lock R, ENTER 0R) | 171/377 | -14.0 | -9.1 | -4.9 | +78.7 | +9.3 | +69.4 |
| DYNAMIC (prior by sample, actual R, ENTER 0R) | 146/377 | -24.5 | -17.9 | -6.6 | +26.1 | -10.2 | +36.3 |

Rows now run at the shipped `DYN_ENTER_R = 0.0`. The "ENTER 0R" rows were added when it was still −0.05, and the earlier rows give the same numbers at −0.05.

## Reading (2026-12-02)

- **The prior weighted by its own OOS sample** (K = min(oos_trades, 30)) gives +78.7R vs +79.3R for a fixed K = 30. That is one trade apart, so the two are not distinguishable. It ships because the fixed weight claimed more evidence than a thin prior has (ETHUSD: 10 OOS trades counted as 30).
- **ENTER at 0R gives the same history as −0.05R**, so it is no worse in both halves. It ships: a newcomer must not be expected to lose net of costs (USDCAD at −0.03R stays off).
- On the R the ledger actually recorded, every selection loses (−14R to −45R). DYNAMIC loses less, but it does not make the old engine profitable.

## Why gold is not in the list, and what is trading (live, 12:00–12:30 UTC)

- **XAUUSD is refused by the deployment gate, not by Auto-tune** (its DYNAMIC edge is −0.002R). The gate refuses gold in all four engine styles. The closest is H4_SWING: holdout +0.067R over 46 trades, against a 50-trade minimum. Only ETHUSD, SOLUSD, USDCAD and XAGUSD pass the gate.
- **The symbol list feeds only the legacy engine, and it sends no orders**: `trading.engine_dispatch = false` since a3c7a2a (2026-12-01). Today it reached TRADE 37 times, and it made 0 dispatch attempts.
- **The strategy modules ignore the list, but none of them may send real orders right now.** All four were set to `auto` at 11:59 UTC, and `auto` is shadow-only while `allocator.VALIDATED = False` (`jarvis/intelligence/allocator.py`). Result: no real orders on any symbol, gold included, until a module is set back to `real`.

## Engine fixes (auto_tune_engine.py)

1. The deployment gate now runs before selection. Refused symbols no longer use USD or universe slots (EURUSD had taken a USD slot before it was refused).
2. Weekends no longer activate gate-refused crypto (BTCUSD, ETHBTC). DYNAMIC keeps its incumbents over the weekend instead of re-qualifying them every Monday. A weekend where every crypto is refused falls back to the anchors and no longer returns an empty list.
3. A closed or spread-spiked incumbent keeps its seat and is still judged on its edge and the caps. A closed newcomer stays out.
4. A refusal reason is one line naming the style closest to passing; the full text stays in `detail`.
5. The System › Symbol universe card now states when engine dispatch is off and which strategies, if any, can send real orders.
