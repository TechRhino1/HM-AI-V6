# Gold and crypto: why no automatic trades, and what the research changes (2026-12-11)

Follows reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md (which predates Rounds 3–9).

## 1. Why the bot took no automatic trades today

The engine was running (demo, MT5 attached, 8 symbols). Today's decision journal has 3,361 verdicts and none passed the honest probability gate (`gates.consistent_probability_gates`, d0e20f0).

| Gate reason | Rows | Verdict |
|---|---|---|
| SCALP: no measured base rate (only XAUUSD measured) | ~1,600 | Gap: closed by the all-symbol M5 audit |
| History does not support break-even at this RR | 834 | Correct: these setups lose after XM costs |
| RR outside the measured widths 1.5–3.0 | 588 | Gap: widths 3.5–5.0 now measured for H1/M15 |
| p below break-even + 0.03 margin | 138 | Near-miss: best is XAUUSD SWING SELL, EV +0.03R |
| H4_SWING / D1_SWING read H1 SWING's rate | — | Bug: fixed, own blocks now |

Before that gate:
- The arbiter disqualified gold, silver and crypto BUYs into an agreed bearish D1/H4/H1 trend.
- SELL limits were refused as "missed the boat" (price already 60% of the way to target).
- Some setups were refused because an adversarial barrier left under 0.5R of room.

All three behave as written. Forward-test modules kept trading on their own schedules (gold_asia, usdjpy_carry).

**No code bug blocks trading.** Nothing the engine generates has measured edge after XM costs (selection study 0/976; Rounds 1–9). The user chose to keep the honest gates (2026-12-11).

## 2. Direction check

- **Engine orders.** There are two order sites in `orchestrator.py`, the direct path and the arbiter dispatch. Both carry the M1–D1 ladder veto (`dispatch_vetoes`, enforce mode since 2026-12-04). The arbiter also disqualifies counter-trend BUYs when D1/H4/H1/M15 agree.
- **Forward tests.** They enter through `forward_tests/base.gated_forward_entry`, which applies the risk gates but not the trend gates.
  - `gold_asia` is long-only by design. It buys at 01:00 broker time whatever the trend.
  - It is the one gold rule that passed (t 3.40 over 15 years). Trend gates on it were tested four ways and failed (Round 5).
  - So "it bought while gold was falling" is the rule working as tested, not a direction bug.
- **Manual orders.** Dashboard orders (`api/server.py`) are the user's own.

## 3. Literature (web, 2026-12-11), mapped to what we already know

| Idea | Evidence | Status here |
|---|---|---|
| Trailing / break-even stops | Kaminski & Lo 2014: a stop lowers expected return without momentum. Clare et al. 2013: popular trailing stops added nothing (S&P 1988–2011). | BE +0.3/+0.6R, ratchet, partials, time stops, reversal exit all failed on gold. Chandelier was never tested, so it is tested now (section 4). |
| Chandelier (3×ATR from the best price) | In-sample practitioner tests only | Pre-registered test, section 4 |
| Parabolic SAR, Supertrend, Keltner, swing-structure trails | No after-cost evidence (Park & Irwin: 2 of 17 futures profitable after snooping correction) | Not tested: no evidence to test |
| Gold time-series momentum (monthly) | Hurst/Ooi/Pedersen, but gold not reported alone | Fails on XM holding cost |
| Gold vs real yields | Weekly correlation fell from 84% to under 10% after 2022 | Not usable |
| Gold overnight up, day down (Blose et al. 2018) | Peer-reviewed, gross, decaying | Already live as gold_asia; Round 6 dropped the duplicate. Not re-tested. |
| BTC/ETH momentum (Liu & Tsyvinski) | Mostly gone after realistic costs (Han et al.) | Weekly long: **skipped on cost**. XM BTCUSD long swap is −2,467.73 points/night = $24.68 per BTC; at $43,656 that is ~20.6%/yr, above the 10% limit fixed before looking. |
| Crypto CFD failure modes | Financing ~16–25%/yr; time-of-day effects not persistent | Matches the measured swap drag (MULTI_STYLE_EDGE_RESULTS_2026-12-01) |

Open-source frameworks (freqtrade, jesse): no published after-cost, out-of-sample exit results. Freqtrade's intrabar trailing assumes the high came before the low, which is optimistic.

## 4. Pre-registered chandelier test on gold

Script: `D:\HM_V5.0\scratch\gatefix\gold_chandelier.py`. Same 365-day gold setups as the break-even test.
- **Baseline:** the live institutional lock at 2.5R.
- **Variants:**
  - `chandelier_tp`: break-even at +1R, stop at best price − 3.0×ATR, 2.5R target kept;
  - `chandelier_run`: same trail, no target.
- **Pass rule:** paired gain ≥ +0.01R, t ≥ 2, positive in both halves.

## 5. Results

### Chandelier (365 days, XAUUSD, mean R per setup)

| TF | Lock (live) | chandelier_tp | chandelier_run | run − lock | naive t | day-clustered t |
|---|---|---|---|---|---|---|
| H1 (5,105 setups, 255 days) | +0.033 | +0.034 | +0.171 | +0.138 | 5.0 | **1.92** |
| M15 (20,270, 257 days) | −0.008 | −0.004 | +0.052 | +0.060 | 6.4 | **1.60** |
| M5 (60,531) | −0.002 | +0.001 | +0.049 | +0.051 | 11.1 | not run |

- `chandelier_tp` (target kept) changes nothing (t 0.07 / 0.74 / 1.37).
- `chandelier_run` passes the simple paired rule as written. Three checks done before acting on it overturn that:
  1. **The naive t counts the same setup many times.** Setups repeat hour after hour. Counted by day, t is 1.92 (H1) and 1.60 (M15), both under 2.
  2. **All of the gain is overnight.** Runner trades that cross the 17:00 New York rollover make +1.62R against +0.72R for the lock on H1 (34% of setups). Trades closed the same day do worse with the runner: H1 −0.59R against −0.33R, M15 −0.18R against −0.10R. The engine now flattens before rollover (b6c9648, user's no-overnight rule), so live it would get only the same-day part, which is worse than today's lock.
  3. **Two months carry it.** H1 run − lock was +1.18R in Jan 2026 and +0.57R in Nov 2026; 7 of 13 months were negative.

**Verdict: REJECT for live; the institutional lock stays.** Consistent with the literature: a trail cannot add value without direction skill. The apparent gain is overnight trend exposure in a year when gold moved ~1,000 points. Scripts: `scratch/gatefix/gold_chandelier.py`, `gold_chandelier_check.py`.

### Base-rate gaps
- **H4_SWING(H4):** measured for 16 symbols at 365 days and merged. H4 rows now carry their own rate (e.g. ETHUSD n 1,874).
- **D1_SWING(D1):** measured, then removed. In the first ~85 post-restart verdicts, BTCUSD and ETHUSD D1 SELLs passed the honest gate at 1.5R (p 0.45 and 0.48), and only the RR rule stopped them. 365 days of D1 is about 250 overlapping setups in one falling crypto year, so this is trend exposure, not measured edge. D1 is refused (proxy) until it is measured on a multi-year window.
- **SCALP(M5) all symbols and H1/M15 widths 3.5–5.0:** audits still running. `scratch/gatefix/watch_and_merge.sh` merges each one into the report when it finishes. The gate reloads on file change.
- **Known limit:** `consistent_gate`'s n_eff is bars/24, which assumes H1 bars. It only widens the upper bound (p_used = min(p, upper)), so it never loosens the gate.

### Pre-registered decisions with no run
- Gold overnight long: duplicate of the live gold_asia rule (Round 6 decision). Not run.
- BTC weekly momentum long: skipped on cost (swap ~20.6%/yr > 10% limit).

## Addendum 2026-12-12 — base rates measured with the live rollover flatten

Two audit bugs made the base rates look better than anything live can take:

1. **Overnight holds.** `tools/audit_trade_quality.py` let every replayed trade run until stop or target, often for days.
   The live engine closes every engine position, crypto included, before the 17:00 New York rollover (`position_monitor`
   ROLLOVER_FLATTEN, since b6c9648). The audit now closes each trade at the last bar of its entry broker day by default
   (`--hold-overnight` restores the old behaviour). With the flatten **0 of 384 H1/M15/H4 cells clear the gate**. Closest:
   gold and silver at 3-5R, about 1-1.6 points above break-even where the gate needs 3. These are biased upward: the audit
   still takes entries the engine blocks in the 21-23 and 00-06 UTC blackouts, which have the most time before the rollover.

   Is the flatten blocking a real edge? Re-measured on aligned candidates, held overnight, net of spread, slippage and swap
   (day-clustered t; `scratch/gatefix/overnight_check.py`):

   | Cell (4R target) | Held overnight | Closed at rollover | Why the overnight number is not an edge |
   |---|---|---|---|
   | ETHUSD H4 | +0.32R, t 3.0 | +0.01R | first half -0.38R, second +1.02R; all from SELLs (BUY -0.01R) |
   | BTCUSD H4 | +0.21R, t 1.9 | +0.01R | first half -0.43R, second +0.86R; SELLs only |
   | USDCAD H4 | +0.24R, t 2.3 | -0.03R | BUYs only (SELL -0.25R); second half +0.03R |
   | USDCAD H1 | +0.25R, t 2.4 | -0.03R | BUYs only; second half +0.16R |
   | XAUUSD H1 | +0.10R, t 1.7 | +0.06R | not significant |

   The overnight gains are one-directional trends of this one year (the crypto sell-off, the USDCAD rise), which fail the
   house rule of both halves positive. The rollover flatten is not costing a measured edge.
2. **Stale bar indices.** Candidates carry a row number into the bars file the scan read; the 02:00 daily refresh rolls
   that 365-day window forward, so every candidate pointed at another day's bar (gold H1 showed -2.2R per trade).
   Candidates are now re-anchored on their bar timestamp.

With the flatten, most FX H1 setups never reach stop or target within the day (EURUSD H1: 91% closed at the rollover,
11 of 5,186 hit a 2.5R target). The engine's swing targets assume a multi-day hold that the rollover rule no longer allows.
The 4-hour block was taken out of the live report while it was overnight-measured and is back with flattened numbers.
M15 re-measured with the flatten (0 of 128 pass). The M5 re-run is pending. The 11 Dec gold exit comparison and chandelier test read the candidate files by row number; re-run on aligned candidates (12 Dec) the chandelier numbers barely move (H1 lock +0.030R, run +0.159R; same-day trades run -0.18R vs lock -0.10R), so its rejection stands.
