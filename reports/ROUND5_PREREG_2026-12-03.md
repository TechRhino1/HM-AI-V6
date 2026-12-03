# Round 5 pre-registration: gold and intraday momentum (2026-12-03)

Written before any code or run. Operator request 2026-12-03: "improve gold features, methods and strategies,
improve the profit in all symbols and improve multi time frame combinations, deep research before
implementing".

## What the research found (before choosing tests)

Local inventory (reports 2026-11-29 .. 12-03): about 40 variants were already tested on gold - stops,
break-even, trails, time stops, 12 limit-entry variants, vetoes, vol-managed sizing, meta-labeling, regime
gates, D1 trend gates, a multi-timeframe predictor (V1-V3), M1 execution, ORB, pair trade, breakouts, trend.
Only the plain Asia-session long passed. Multi-timeframe gating was tested four ways (gold MTF predictor,
D1 > SMA20 gate, D1-252 trend gate on the intraday book, carry + D1 trend): all failed, three of them
significantly negative.

Literature (web, 2026-12-03): no published study shows that gating a lower-timeframe entry by a
higher-timeframe trend adds after-cost return; vol-managed sizing fails out of sample (Cederburg et al. 2020);
stops lower expectancy on a drift strategy (Kaminski & Lo 2014); gold cross-asset lead-lag has negative
out-of-sample R2; the gold autumn effect reversed after 2010; gold macro-release drift has no documented rule.
So: **no new multi-timeframe test, no new overlay on the gold Asia rule** - they would be re-tests.

Untested here and with a published rule: the three tests below. Nothing else is run.

## Tests (one fixed config each; nothing is selected or tuned)

Data root `D:\HM_V5.0\market_traded`, M5 bars, each symbol from its first month of real M5 bars
(reports/DATA_VALIDATION_2026-12-02.md: indices 2016-10, gold 2014-06). Costs and booking: tools/research/replay
(half the bar spread + 0.25 pip per side; daily mark-to-market).

**Noise-band rule** (Zarattini, Aziz & Barbon 2024, "Beat the Market", base version without VWAP and without
vol-target sizing). Per session day, O = open of the first session bar, PC = close of the previous session's
last bar. For each bar, move = |close / O - 1|; sigma(minute) = mean of that minute's move over the previous
14 session days. Upper = max(O, PC) x (1 + sigma), Lower = min(O, PC) x (1 - sigma). At every bar close on a
clock HH:00 / HH:30 at least 30 minutes after the open: long if close > Upper, short if close < Lower, flat
otherwise; changes fill at the next bar's open. Flat at the session close. No stop.

- **T1 noise-band, index book**: equal-weight mean of US500, NAS100, US30 (session 09:30-16:00 New York) and
  GER40, UK100 (08:00-16:30 London). Extra condition: at least 4 of 5 symbols positive before the holdout.
- **T2 noise-band, gold**: XAUUSD, session 08:20-13:30 New York (COMEX floor hours).
- **T3 gold PM-fix short**: XAUUSD, short at the open of the 14:55 London bar, cover at the open of the 15:10
  London bar, every weekday (Caminschi & Heaney 2014; Abrantes-Metz).

## Gate (the Round 3 gate)

PASS needs all of: t >= 2 at 1x cost and at 1.5x cost on the daily series before the holdout; deflated Sharpe
> 0.95 against the 3 trials of this round; >= 60% of calendar years positive; holdout (from 2025-12-01) > 0;
T1 also its breadth condition. The holdout has been viewed in earlier rounds: necessary, not sufficient.

A pass earns a paper/shadow forward module and an operator decision, not real orders. A fail is final for
that rule on this history: no variants (other sessions, lookbacks, VWAP stop, sizing) will be run after
seeing the result.
