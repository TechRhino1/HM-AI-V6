# Round 6 research: new published effects for the active symbols (2026-12-08)

**Bottom line: no new rule earns a place.** About 35 published effects were screened. One was testable on clean
terms (Gotobi USDJPY); it reproduces before costs but has decayed since publication and fails its pre-registered
gate. No paper_lab rule is added. As in Rounds 2–5, the levers that would change the result are outside the code
(last section).

- Pre-registration: `reports/ROUND6_PREREG_2026-12-08.md`, frozen in `research_out/prereg/FREEZE_2026-12-08.json`
  before the single run.
- Code: `tools/research/round6.py`; test: `tests/test_research_round6.py`.
- Raw output: `D:\HM_V5.0\research_out\round6\` (`round6.json`, `gotobi_trades.csv`, `gotobi_daily.parquet`).
- Literature notes with URLs: `D:\HM_V5.0\research_out\round6\research_notes\Round 6 trading effects\`
  (`crypto.md`, `metals.md`, `indices.md`, `fx.md`).

## 1. Method

1. **Exclusion inventory, built first.** It covers every family in `reports/*PREREG*` and in the ROUND3/ROUND5,
   STYLE_REDESIGN, COST_AUDIT, TSMOM, INTRADAY_EDGE, LOWTF, MULTI_STYLE and CALENDAR/CARRY reports, plus the live and
   forward-test modules:
   - **Gates and exits:** MTF gates; trailing/BE and other exits.
   - **Gold:** about 40 overlays; Asia long; PM fix.
   - **Trend and range:** TSMOM; IBS; ORB; Donchian/MA/RSI2/Bollinger/SuperTrend/EMA cross; noise-band and
     intraday momentum; first-hour continuation; vol-compression breakout.
   - **Calendar:** pre-FOMC; month-end FX; turn-of-month (incl. non-US); Halloween; pre-holiday.
   - **FX fixes:** ECB fix; London 4pm fix reversal.
   - **Carry and cross-section:** carry+trend; FX cross-sectional momentum; index cross-sectional momentum.
   - **Pairs:** H1/D1 pairs.
   - **Session and reversal rules:** gap fade; sweep reversal; session legs; Asia-range breakout; index dip-buy;
     USD release reaction; crypto 08:00 UTC reversal.
   - **Round 4 paper rules:** BTC weekend/late-UTC; turnaround Tuesday; WTI Thu-Fri; EURUSD NY/EU hours.
   - **Other:** SMC/FVG; vol-managed sizing; regime gates; meta-labeling.

   Each researcher was given this list and told not to propose any of it.
2. **Search.** Four parallel literature searches (crypto, metals, indices, FX), each ~15–20 web queries and
   fetches. Many primary papers are paywalled, so several per-trade figures are "not reported"; nothing was
   estimated in their place.
3. **Screen.** Gross edge per trade must be ≥ 3× the XM round trip. It must fit the minimum lot at ~$458 equity under
   the 2.5% min-lot risk cap (gold 5%), be a fixed testable rule, and have post-2015 evidence.
4. **Test.** Only where the history is clean for that rule, on real MT5 bars (`HM_MARKET_DATA=D:\HM_V5.0\market_traded`),
   with daily mark-to-market booking and zero spreads filled.

### XM Ultra Low costs used for the screen (broker specs 2026-12-01/03)

| Symbol | Round trip (spread + slippage) | 3× bar | Swap | Min-lot notional / leverage at $455 |
|---|---|---|---|---|
| XAUUSD (GOLD.i#) | 0.7 bp | 2.2 bp | **none (mode 0)** | $3,639 / 8.0× |
| XAGUSD (SILVER.i#) | 12.6 bp | 38 bp | none (mode 0) | $2,178 / 4.8× |
| USDJPY# | 1.1 bp | 3.4 bp | none (mode 0) | $1,000 / 2.2× |
| EURUSD# | 1.6 bp | 4.7 bp | none (mode 0) | $1,082 / 2.4× |
| NZDUSD# | 4.6 bp | 13.9 bp | none (mode 0) | $540 / 1.2× |
| GER40 | 0.9 bp | 2.7 bp | long −3.5%/yr | $2,547 / 5.6× |
| UK100 | 1.7 bp | 5.0 bp | long −2.1%/yr | $1,073 / 2.4× |
| US500 / NAS100 | 0.9 / 0.7 bp | 2.7 / 2.2 bp | long −4.8%/yr (NAS) | $2,711+ / 6×+ |
| BTCUSD# | 2.5 bp | 7.4 bp | ~4.6 bp every night | $605 / 1.3× |
| ETHUSD# | 11.2 bp | 34 bp | every night | $34 / 0.1× |
| SOLUSD# | 44 bp | 133 bp | every night | $37 / 0.1× |

On today's specs, the FX `#` symbols, gold and silver charge **no swap**. Only indices and crypto pay to hold
overnight. The cost audit found the same for gold.

## 2. Candidates, and why each was kept or dropped

| # | Candidate (source) | Symbol | Published edge | Verdict | Reason |
|---|---|---|---|---|---|
| 1 | **Gotobi pre-Tokyo-fix drift** (Bessho, Sugimoto & Suzuki 2023, arXiv 2301.13204) | USDJPY | PF 1.46, win 0.60, N 185 (2018–20, net of spread); no bp | **Tested → FAIL** | See section 3. Real gross edge, decayed after publication |
| 2 | 60/40 pension-rebalancing signal (Harvey, Mazzoleni & Melone, NBER w33554, 2025) | US500 (US-only paper) | ≈16–17 bp next day (regression coefficient, not per trade) | Dropped | Needs a Treasury-futures leg. XM lists no bond CFD (checked in the terminal), so the signal cannot be computed from real broker data. Also no post-publication evidence yet, and reported as already front-run. Worth revisiting if a real bond series is added |
| 3 | Pre-ECB drift (Quantpedia in-house) | GER40/EU50 | not reported | Dropped | Non-peer-reviewed. Brusa, Savor & Wilson (RoF 2020) find no ECB/BoE announcement premium. No real ECB calendar file in the repo |
| 4 | Option-expiry/triple-witching week (Stivers & Sun 2013) | US indices | — | Dropped | Later studies find a normal week; triple-witching weeks −0.29% since 2021 |
| 5 | LETF/gamma hedging into the close (Baltussen et al., JFE 2021) | US indices | — | Dropped | Variant of the excluded intraday-momentum family (tested −2.15 t here) |
| 6 | 0DTE / dealer gamma | US indices | — | Dropped | No fixed rule; data not free |
| 7 | VIX-spike reversal, BoE MPC drift, futures roll week, European overnight/intraday | indices | — | Dropped | ~10 events since 1990 / no evidence / no index study / session legs excluded |
| 8 | Gold overnight-positive, day-negative (Blose & Gondhalekar 2014; Blose & Kort 2018) | XAUUSD | no bp in abstracts | Dropped | Overnight leg = the gold Asia rule already live. Day-only short = its complement, already seen in this data (calendar study: gold outside the Asia window −70% 2011–26), so no clean history. Authors report weakening by 2012 |
| 9 | Silver fix dip (Caminschi, ~10–12 bp, 2000–13) | XAGUSD | 10–12 bp | Dropped | Below the 38 bp bar at XM's silver spread. The 2014 auction reform likely removed it |
| 10 | Gold drift after FOMC surprises (Awartani et al., IRFA 2024) | XAUUSD | not reported | Dropped | Needs a real-time surprise sign from fed funds futures (not free). Gold macro drift already noted as undocumented |
| 11 | SHFE night-session first half hour (Ma et al., GFJ 2025) | gold/silver | paywalled | Dropped | Chinese futures, rule not readable; XM trades the spot CFD |
| 12 | SGE premium, gold turn-of-month/day-of-week, Indian festivals, gold-silver ratio single leg | metals | — | Dropped | "Disappointing" (LBMA) / pre-2015 or none / press only / blogs only |
| 13 | Funding-rate z-score contrarian (practitioner backtest, Binance 2022–26) | BTC | +6.3 bp/trade net of 4 bp | Dropped | Below the 7.4 bp BTC bar. Decayed by year: +19.7 → +6.7 → +1.6 → **−0.65 bp (2025)**. ETH negative. The high-vol long-only variant is picked in-sample |
| 14 | Deribit expiry dip then rebound (Weiss et al., FRL 2026) | BTC | not reported | Dropped | Only on top-decile open-interest days. Overlaps the excluded 08:00 UTC reversal (−11.9 bp gross here). One follow-up expiry did not hold |
| 15 | BTC weak in US cash hours (Bespoke via Bloomberg 2022) | BTC | ≈ −1.5% per session, 2022 | Dropped (paper-only option) | Broker note from one bear year. The spot ETF (2024) likely changed it. BTC history is spent. Could be a Round-4-style paper rule if you want; its prior is low |
| 16 | BTC/ETH day-of-week, liquidation-cascade reversal, Tether issuance, CME gaps, token unlocks, big-move reversal | crypto | — | Dropped | Pre-2018 only / no reversal (K33) / no predictability / CME now 24/7 / industry notes / continuation, not reversal |
| 17 | Tokyo-fix V reversal (Krohn, Mueller & Whelan, JF 2024) | NZDUSD, AUDUSD | ~5.6 bp/day gross over 1999–2019 (inference) | Dropped | Gross ≤ 5%/yr since 2013 and flat/negative net. Two round trips a day against NZD's 4.6 bp. Same paper and mechanism as the excluded London-fix reversal |
| 18 | FOMC-day short USD; pre-rate-change drift; weekend-gap reversal; GDT dairy → NZD | FX | no bp / needs foresight / no full text / no drift | Dropped | No fixed rule with numbers |
| 19 | SOL-specific effects | SOLUSD | none found | — | Nothing published; 44 bp round trip |

## 3. The one test: Gotobi USDJPY (pre-registered, one config)

Rule as published (H1): on Tokyo dates divisible by 5 (a weekend date moves to the Friday before), Tuesday to
Friday, long USDJPY# 03:00 → 09:55 JST. No stop, no filter. It was tested on real XM M1 from 2015, with the paper's
own 2018–2020 window excluded from the gate. Deviation stated before the run: Japanese public holidays are not
shifted.

| Item | Result |
|---|---|
| Trades | 719 total; 479 out-of-paper (2015–17, 2021–25-11); 6 skipped for missing bars |
| Gross / cost / net per trade | **+3.55 / 0.99 / +2.57 bp** |
| Out-of-paper t, 1× / 1.5× cost | 2.30 / **1.86** |
| Ann. per unit, Sharpe | +1.5%, 0.80 |
| By year (net %) | 2015 +2.2, 2016 +5.2, 2017 +3.0, 2021 +2.4, 2022 +1.6, **2023 −0.4, 2024 +0.2, 2025 −1.8** |
| Paper window 2018–20 (not gated) | +5.7% |
| Post-publication 2023-02 → 2025-11 | **−1.96%** |
| Holdout 2025-12 → 2026-12-07 | **−0.28%** |
| DSR (1 trial) | 0.99 |
| Worst trade at 0.01 lot | −$10.50 (under the $11.45 cap; 0 trades over it) |

**FAIL** on gate lines 1 (1.5× cost), 4 (post-publication) and 5 (holdout).

The effect was real and large relative to cost from 2015 to 2022: 3.6× the round trip, and it reproduces the
paper's window. It has faded since the paper appeared. This is the same decay pattern found for the ECB fix, the
Tokyo fix and the BTC funding rule. Per the pre-registration, no variant (SMA filter, short leg, other pairs,
other windows) is run.

## 4. The levers outside the code

Six rounds now give the same answer: every effect found is a few basis points, or has decayed. The things that
would change the account's result are not signals.

1. **Manual trades: −$9,649.70.** The 2,393 positions not opened by the bot (Feb–Dec) won 57.3% but lost $9,650
   net, including gold −$3,757 and BTC −$3,049. The bot's 1,035 positions lost $568.90. Manual trading cost about
   17× what the bot lost. Stopping it, or capping its size, is the largest single profit lever available, and no
   rule in this report comes close to it (`reports/COST_AUDIT_2026-12-03.md`).
2. **Account size.**
   - Gold's 0.01-lot minimum is $3,639 of exposure, 8× the account's equity at $455.
   - The replay of the live sleeves at minimum lot (`STYLE_REDESIGN_RESULTS` R4) has a worst drawdown of −93% at
     $449. It is about −42% at $1,000, −20% at $5,000 and −10% at $10,000.
   - Below about $1,000, the minimum lot, not the signal, sets the risk.
3. **Cost per trade.**
   - Intraday index ORB reproduces its published gross edge here (+1.84 bp, t 3.35). It would pass every gate at
     about **25% of XM's cost** (≈ 0.4 bp all-in, about one NAS100 point).
   - Noise-band momentum shows the same: gross 1–5 bp against a 1–2 bp round trip.
   - A raw-spread/commission account or index futures is the only route to these. A cheaper venue would not rescue
     everything: at zero cost, 44 of 49 Phase A configs still had no edge.
   - Gotobi was not cost-bound (cost was 28% of gross); it failed on decay.
4. **No swap on FX `#`, gold and silver.** Holding these for several days costs no swap on today's specs. This
   weakens the old "swap kills holding" finding for FX and metals; it still holds for indices and crypto. Any
   future multi-day FX/metal rule should be costed with swap = 0. Its sign is still unknown, and XM can change
   the specs.

## 5. Rules added to paper_lab

**None passed.** By operator decision (2026-12-08, "Add it, paper only"), one paper-only rule was added without a
backtest. It has a low prior:

- `btc_us_hours_short`: short BTCUSD# 09:30 → 16:00 New York, weekdays. It is intraday, so it pays no swap.
- The only evidence is a 2022 broker note.
- Pre-registered in `reports/ROUND6_PREREG_2026-12-08.md` addendum 1. Verdict dates: 2027-03-08 and 2027-06-08.
- It needs ≥ 30 trades and t ≥ 2.0. It sends no orders.

## Limits

- Many primary papers were paywalled. Their per-trade numbers are recorded as "not reported", not estimated.
- The literature search covered roughly 75–80 web queries in total. Unseen papers exist, and the exclusion
  inventory removes most well-known families.
- The holdout year has been viewed in earlier rounds; it is necessary, not sufficient.
- The Gotobi test ignores Japanese public holidays (stated before the run).
