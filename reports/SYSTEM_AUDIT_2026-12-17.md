# System audit, 17 December 2026

Second pass after the 16 December audit: 84 read endpoints, all 27 dashboard pages and tabs, the signal,
risk, execution, options and dashboard code. Each fault below was reproduced by a failing test, or seen in
the stored data, before its fix. Tests: `tests/test_audit_2026_12_17.py`, `tests/markets/test_markets_ledger.py`.

## Fixed

| Fault | Effect | Fix |
|---|---|---|
| Expired option recommendations were scored on the next expiry's prices | 133 of 699 closed ledger trades had wrong results (+2,945 shown, -671,624 after settlement, rupees per lot) | Settle on the underlying's close on the expiry date; the 133 stored rows were re-settled |
| NSE answers "Open" around 05:30 IST | 165 ledger trades closed on quotes of a shut market | The Indian market counts as open from 09:00 IST |
| Stop-and-reverse: the final check still saw the trade just closed | The reversal was refused as a conflict, leaving no position | The closed trade leaves the position book at once |
| A filled order left the risk count before the broker sync listed it (up to 1 s) | An order on another symbol could miss it; fills 0.3-0.8 s apart have happened | The reservation is kept for 2 s after a fill |
| Gold and silver daily break fixed at winter hours | One hour wrong in US summer time | Follows 17:00 New York |
| An empty first read of closed bars fell back to the bar still forming | A signal could be computed on an unfinished bar | The retry asks for closed bars again |
| Broker clock was the last EURUSD tick | At the weekend crypto limit orders got an expiry already past | Newest tick, crypto included |
| Quarantine counted XAUUSD and GOLD.i# separately | Could delay a block; changes nothing on today's figures | One key per instrument |
| Two safety switches read an unreadable request as "off" | A bad script call could switch them off | Refused with 400 |
| Concentration warning compared lots | Named the wrong symbol | Compares money at risk to the stop |
| AI answers counted as slow pages | Health page on WARN | Those routes are left out |
| Overview, Research, Open positions, Performance, `/api/history?symbol=` | Wrong example text, a red error for "no report yet", P&L without swap, long trades missing from "closed today", symbol filter applied after the row limit | Corrected |
| Tests read the operator's live switches | Two tests failed after the 17 December feature switches | Tests start from code defaults |

## Results on the demo account (29 November to 17 December)

57 closed trades, net -$30.16 (t = -0.54): no proven edge on any symbol. Gold Asia alone: 8 trades, -$58.90.
Everything else: 49 trades, about +$28.7, within chance.

## Left as it is

- The loss-streak guard stops new trades at a realised daily loss of 4% of peak equity (about $18.91), before the
  5% daily limit. It is hard-coded; kept because it is the stricter of the two.
- `reports/mode_backtest_report.json` holds no style results, so all styles weigh the same.
- Authorising and reserving risk are two steps: two symbols approved in the same instant can both pass.
- The gold portfolio-heat allowance applies to every gold order on an account under $2,500.
- Ledger trades closed early in the morning before their expiry cannot be re-scored: no quotes were stored.
