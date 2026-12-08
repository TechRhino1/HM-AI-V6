# XM baseline trading costs (XM Global MT5, "#" Ultra Low symbols): measured in this repo vs published by XM, 2026

Conventions used throughout:
- **RT $/lot** = USD cost of one 1.00-lot round turn = full bid/ask spread x contract size (+ commission). The spread is paid once per round turn.
- "Spec snapshot" = MT5 `symbol_info().spread` at one moment (2026-12-03 05:57:51 UTC, Asian session). It is **not** a median.
- "Measured" = derived from this account's own deal history or from per-bar M1/M5 spreads.
- Repo file paths are relative to `D:\HM_V5.0\HM_Algo_5.0\`. Repo sources are local files and have no URL; they are cited as `[file § section](local path)`.
- Review-site figures are marked **[review site]**. XM's own pages (xm.com) returned "Decompression failed" to WebFetch and HTTP 403 to curl. **No figure below was read directly from xm.com.** Where a figure is attributed to XM, it comes via a review site that says it quotes XM.

## Q1. What has this project measured for XM costs per symbol (Part A)?

### Takeaway
The account is an XM Global **demo** (server XMGlobal-MT5 5, 1:1000 leverage) that trades only the `#` (Ultra Low) symbols. It paid **$0 commission and $0 fees on all 7,041 deals**. FX#, gold and silver have **swap disabled** (swap_mode 0), confirmed by $0 measured swap. Crypto and indices do charge swap. BTC long swap measured worse than spec (about −$30 vs −$22.8 per lot-night).

At the 05:57 UTC snapshot, RT cost per 1.00 lot was:
- FX: EURUSD $11, GBPUSD $16, AUDUSD $14, NZDUSD $19, USDJPY about $8.70.
- Metals: gold $26, silver $245.
- Indices: GER40 2.26 pts (€2.26), UK100 1.80 pts (£1.80).
- Crypto: BTC $15, ETH $1.90, SOL $3.20.

The plain (non-`#`) FX symbols cost about **2x** this.

### Cited Findings

**Account facts**
- Account: XM MT5 demo, login 101059540, server XMGlobal-MT5 5, USD, leverage 1:1000, company "XM Global Limited". The dataset is 7,041 deals and 3,429 positions, 2026-02-15 to 2026-12-02. — [reports/COST_AUDIT_2026-12-03.md, header](reports/COST_AUDIT_2026-12-03.md); [research_out/cost_reality/XMGlobal-MT5_5_101059540_spec_2026-12-03.json, "account"](research_out/cost_reality/XMGlobal-MT5_5_101059540_spec_2026-12-03.json)
- Commission: "all 7,041 deals have commission 0 and fee 0". Before the fix, the backtest engine had wrongly assumed $5/lot. — [COST_AUDIT § A-3](reports/COST_AUDIT_2026-12-03.md). The per-symbol `commission_total` and `fee_total` are 0.0 for every symbol. — [cost_reality/..._measured.json, by_symbol](research_out/cost_reality/XMGlobal-MT5_5_101059540_measured.json)
- The account trades the `#` "Ultra Low symbols". The plain FX symbols have swap_mode 1 and about 2x the spread: EURUSD plain 21 points vs EURUSD# 11 points. All 7,041 deals are on `#` symbols. — [reports/COSTFIX2_PREREG_2026-12-03.md, "Defect being corrected"](reports/COSTFIX2_PREREG_2026-12-03.md); [COST_AUDIT § A1 update](reports/COST_AUDIT_2026-12-03.md)
- "Charging the right instrument roughly halves FX costs, and removes FX swap, on this account." — [COST_AUDIT § A1 conclusion](reports/COST_AUDIT_2026-12-03.md)

**Spec snapshot**

Source for every row: [cost_reality/..._spec_2026-12-03.json](research_out/cost_reality/XMGlobal-MT5_5_101059540_spec_2026-12-03.json), taken 2026-12-03T05:57:51 UTC. RT $/lot is computed here as spread x point x contract size, using tick_value where the profit currency is not USD.

| Our symbol | XM symbol | Contract | Min lot | Snapshot spread (points → pips/pts) | RT per 1.00 lot | RT at min lot | swap_mode | Swap long / short (spec units) |
|---|---|---|---|---|---|---|---|---|
| EURUSD | EURUSD# | 100,000 | 0.01 | 11 → 1.1 pip | $11.00 | $0.11 | 0 (disabled) | −7.28 / +1.29 pts (not charged) |
| GBPUSD | GBPUSD# | 100,000 | 0.01 | 16 → 1.6 pip | $16.00 | $0.16 | 0 | −3.66 / −3.84 (not charged) |
| AUDUSD | AUDUSD# | 100,000 | 0.01 | 14 → 1.4 pip | $14.00 | $0.14 | 0 | −0.46 / −3.75 (not charged) |
| NZDUSD | NZDUSD# | 100,000 | 0.01 | 19 → 1.9 pip | $19.00 | $0.19 | 0 | −4.19 / −0.79 (not charged) |
| USDJPY | USDJPY# | 100,000 | 0.01 | 14 (0.001) → 1.4 pip | ≈$8.70 (tick value $0.621/pt) | ≈$0.09 | 0 | +2.11 / −29.59 (not charged) |
| XAUUSD | GOLD.i# | 100 oz | 0.01 | 26 → $0.26/oz | $26.00 | $0.26 | 0 | −69.5 / +15.07 (not charged) |
| XAGUSD | SILVER.i# | 5,000 oz | 0.01 | 49 → $0.049/oz | $245.00 | $2.45 | 0 | −12.62 / +2.29 (not charged) |
| GER40 | GER40Cash# | 1 per index pt | **0.1** | 226 → 2.26 index pts | ≈€2.26 (EUR profit currency; see unit caveat) | ≈€0.23 | 3 (margin ccy, EUR) | −3.50 / −0.04 EUR per lot-night |
| UK100 | UK100Cash# | 1 per index pt | **0.1** | 180 → 1.80 index pts | ≈£1.80 | ≈£0.18 | 3 (GBP) | −2.08 / +0.29 GBP per lot-night |
| BTCUSD | BTCUSD# | 1 BTC | 0.01 | 1500 → $15.00 | $15.00 | $0.15 | 1 (points) | −2467.73 / −1645.15 pts = **−$24.68 / −$16.45 per lot-night** |
| ETHUSD | ETHUSD# | 1 ETH | **0.02** | 190 → $1.90 | $1.90 | $0.038 | 1 | −68.66 / −45.77 pts = −$0.69 / −$0.46 per lot-night |
| SOLUSD | SOLUSD# | 10 SOL | **0.05** | 32 → $0.32/SOL | $3.20 | $0.16 | 1 | −5.91 / −5.91 pts = −$0.59 per lot-night each side |

- Lot step: the snapshot has no `volume_step` field (null). The sizing audit sizes in 0.001-lot increments (for example "0.016 lot"), but this note does not verify the broker's lot step. — [reports/AUDIT_2026-12-04.md, sizing appendix](reports/AUDIT_2026-12-04.md)
- Index minimum lot is 0.1, not 0.01: "AUTO assumed a 0.01 minimum lot (it is 0.1 on indices)". — [AUDIT_2026-12-04 § table row 3](reports/AUDIT_2026-12-04.md)
- Unit caveat for GER40, UK100 and USDJPY: MT5 `order_calc_profit` differs from the registry's money per price unit by −7.41% on GER40, −23.08% on UK100 and +1.13% on USDJPY. For GER40, tick-value maths agrees with the registry. This was not corrected in live sizing. — [COST_AUDIT § A2](reports/COST_AUDIT_2026-12-03.md)

**Measured spreads (better than one snapshot)**
- Crypto and gold recent median spreads, from symbol_info and recent bars on 2026-11-16:
  - BTCUSD# $22.50 (RT $22.50/lot)
  - ETHUSD# $3.45 (RT $3.45/lot)
  - SOLUSD# $0.45 (RT $4.50/lot)
  - GOLD.i# $0.20 (RT $20/lot)
  — [reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md § Per-symbol costs](reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md)
- Gold all-in round trip: "XM's median round trip on gold is $0.175/oz: spread plus slippage, with no commission" (= $17.50/lot). As a share of the median bar range, cost is 56% (Asia), 35% and 23% on M1, and 3–6% on H1. — [reports/GOLD_AUDIT_2026-12-02.md § 3](reports/GOLD_AUDIT_2026-12-02.md)
- Gold intraday: median spread 21 points at 01:00 and 20 points at 01:59. Hour 0 (rollover) is 11 points over thin bars. — [GOLD_AUDIT_2026-12-02 § 2](reports/GOLD_AUDIT_2026-12-02.md)
- UK100 first-bar spread: "median 450 points at 01:00 vs 200 normally". — [reports/LOWTF_RESEARCH_2026-12-02.md, finding 2](reports/LOWTF_RESEARCH_2026-12-02.md)
- M1, 183-day median spreads in pips. **Likely plain-symbol data for FX** (see Inferences):

  | Symbol | Median (pips) | p95 (pips) |
  |---|---|---|
  | EURUSD | 1.90 | 2.2 |
  | GBPUSD | 2.20 | 3.1 |
  | AUDUSD | 2.30 | 2.6 |
  | NZDUSD | 2.80 | 3.1 |
  | USDJPY | 2.30 | 3.2 |
  | XAUUSD | 2.0 (pip = $0.10) | 2.5 |
  | XAGUSD | 4.8 | 5.2 |
  | GER40 | 1.95 pts | 3.6 |
  | UK100 | 1.60 pts | 6.9 |
  | BTCUSD | 2250 pts ($22.50) | — |
  | ETHUSD | 345 pts ($3.45) | — |
  | SOLUSD | 35 pts ($0.35) | — |

  On the FX majors, the spread exceeded the registry maximum on 6–11% of bars. — [reports/stop_floor_and_spread_calibration_findings.md § Q2 table](reports/stop_floor_and_spread_calibration_findings.md)
- Historical spread data quality: XM recorded spread 0 on `#` FX before about 2019 (EURUSD# M5 shows 0 in 2012 and 2015, 6 in 2019). Gold shows 0 before 2019 and crypto 0 before 2018. BTC 2018–21 values of about $600–1,260 are implausible. Research fills these gaps from later medians. — [COSTFIX2_PREREG § Data](reports/COSTFIX2_PREREG_2026-12-03.md); [CRYPTO_GOLD_RESEARCH § 2 Method](reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md)

**Measured swap (account deal history)**

Source for every row: [cost_reality/..._measured.json, by_symbol](research_out/cost_reality/XMGlobal-MT5_5_101059540_measured.json)

| Symbol | Measured | Spec model | Notes |
|---|---|---|---|
| GOLD.i# | $0 over 37 position-nights (4.33 lot-nights) | $0 | The old research model would have charged −$278.80. [COST_AUDIT § A-1](reports/COST_AUDIT_2026-12-03.md) |
| EURUSD# | $0 over 26 nights | $0 | |
| USDJPY# | $0 over 19 nights | $0 | |
| SILVER.i# | $0 over 9 nights | $0 | Fewer than 10 nights: inconclusive |
| GBPUSD# | $0 over 4 nights | $0 | Inconclusive |
| NZDUSD# | $0 over 3 nights | $0 | Inconclusive |
| AUDUSD# | $0 over 1 night | $0 | Inconclusive |
| BTCUSD# | **−$358.66** over 40 position-nights / 11.84 lot-nights (≈ −$30.3 per lot-night) | −$269.48 (≈ −$22.8 per lot-night) | Also [COST_AUDIT § C "Measured vs spec swap"](reports/COST_AUDIT_2026-12-03.md) |
| ETHUSD# | −$2.29 over 3.01 lot-nights | −$1.93 | |
| SOLUSD# | −$0.53 over 0.70 lot-nights | −$0.41 | |
| GER40Cash#, UK100Cash# | 0 overnight holds | — | Not measured |

- Crypto swap is charged every night including weekends (`swap_rollover3days` = 7). It is ≈0.043%/night of notional for BTC and ETH (≈16%/yr) and ≈0.089%/night for SOL (≈32%/yr), as of 2026-11-16. — [CRYPTO_GOLD_RESEARCH § Per-symbol costs](reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md)
- The audit's own caveat: "A zero measured here is never assumed for another account or for the future". The data are from a demo account (trade_mode 0). — [COST_AUDIT § C](reports/COST_AUDIT_2026-12-03.md); [measured.json "note"](research_out/cost_reality/XMGlobal-MT5_5_101059540_measured.json)

**Slippage**
- Market-order slippage is "unmeasurable: 5461 market orders carry no requested price". — [measured.json](research_out/cost_reality/XMGlobal-MT5_5_101059540_measured.json)
- Pending-order fills were mostly favourable. For BTC, 142 fills had a median of −1.75 price units and 0.7% were adverse. — [measured.json](research_out/cost_reality/XMGlobal-MT5_5_101059540_measured.json)
- Research assumes 0.5 pip of stop slippage. Crypto research assumes half the median spread (BTC $11.25, ETH $1.73, SOL $0.23, gold $0.10). — [COST_AUDIT § B](reports/COST_AUDIT_2026-12-03.md); [CRYPTO_GOLD_RESEARCH § 2](reports/CRYPTO_GOLD_RESEARCH_2026-11-16.md)

**Minimum-lot risk at ~$449–458 equity**

Source for every row: [AUDIT_2026-12-04.md, sizing appendix](reports/AUDIT_2026-12-04.md). "Refused" means the min-lot risk is above the 2.5% cap; "accepted" means the sizer takes the trade.

- Gold: at $449 equity, "gold's minimum 0.01 lot is about $3,640 of exposure (8.1×)". The worst replay drawdown at that size was −92.8%. — [GOLD_AUDIT_2026-12-02 § 5](reports/GOLD_AUDIT_2026-12-02.md)

| Symbol | Min-lot $ risk at typical stops | Share of $449 equity | Outcome at $449 |
|---|---|---|---|
| XAUUSD | $18 (swing) to $107 (day) | 4–24% | Swing 4.1% refused at the 3.5% cap; accepted only with the 10% list |
| XAGUSD | $44.50–64.85 | 9.9–14.4% | Refused for all styles |
| GER40 | $9.92 (day) to $107.63 (D1) | 2.2–24% | Only day trading accepted |
| UK100 | $3.04 (day) to $34.91 (D1) | 0.7–7.8% | Only day trading accepted |
| BTCUSD | $44.56 (day) to $144.94 (D1) | 9.9–32% | Only day trading, with the 10% list |
| ETHUSD | $4.56 (swing) to $12.76 (D1) | — | Swing accepted; D1 accepted only with the list |
| SOLUSD | $1.25–16.04 | — | D1 refused |
| FX majors | $1.92–19.22 | — | Day, swing and H4 accepted; D1 swing refused (2.7–4.3%) |

### Inferences
- Unit conversions of published figures (this note's arithmetic, not from the review site): gold 2.3 "pips" × $0.10 ≈ $0.23/oz, or about $23/lot RT. Silver 5.0 × $0.01 = $0.05/oz, or $250/lot RT.
- The `#` Ultra Low costs measured here line up with the XM Ultra Low figures that review sites attribute to XM (Q2):
  - EURUSD# 1.1 pip (snapshot) vs 1.1 pip published.
  - GBPUSD# 1.6 vs 1.3.
  - Gold $0.20–0.26/oz vs "2.3" (≈$0.23/oz if the unit is $0.10 pips).
  - Silver $0.049/oz vs "5.0" (≈$0.05/oz).
- The 183-day M1 FX medians in `stop_floor_and_spread_calibration_findings.md` (EURUSD 1.9 pips, USDJPY 2.3) match the **plain-symbol** spreads (EURUSD plain about 21 points), not `#` (11 points). That report predates the `#` resolver fix of 2026-12-03, so treat its FX medians as the Standard-like plain-symbol cost, not the traded cost. The report itself does not state which symbol it used.
- Comparison-ready XM baseline, RT per 1.00 lot with no commission:
  - FX#: about $9–19. The snapshot is at the low end; FX medians for `#` are not tabulated in the reports.
  - Gold: $17.50–26.
  - Silver: about $245.
  - GER40: about 2–2.3 pts.
  - UK100: about 1.6–1.8 pts (2–4.5 pts at the open).
  - BTC: $15–22.50.
  - ETH: $1.90–3.45.
  - SOL: $3.20–4.50.
  - Swap: 0 on FX#, gold and silver. Crypto is about 16–32%/yr of notional. Indices are charged in EUR/GBP per lot-night.
- The project's own conclusion: the only gross M1 edge needs about 7% of XM's cost, which points to a raw-spread + commission venue. — [GOLD_AUDIT § 6 P3](reports/GOLD_AUDIT_2026-12-02.md)

### Gaps
- There is no tabulated **median** spread for the `#` FX symbols in the reports (only the single 05:57 UTC snapshot). The `D:\HM_V5.0\market_traded` M1 data could provide one, but it was not computed (read-only task).
- No overnight holds were recorded on GER40 or UK100, so index swap is spec-only.
- Volume step was not recorded in the spec snapshot.
- All of this is a **demo** account. Live-account spreads and swap-free status were not measured.

## Q2. What does XM publish in 2026: accounts, spreads, commissions, swaps, fees (Part B)?

### Takeaway
XM's own site could not be fetched (blocked for automated access), so every figure here comes from review sites, some of which say they quote XM's published averages.

For global (non-EU/AU) clients, XM Global Limited (FSC Belize) offers:
- **Micro, Standard and Ultra Low**: $5 minimum deposit, no commission.
- **Shares**: $10,000 minimum.

The **Zero** account (about $3.50 per side, $7 RT) is reportedly offered only through the Cyprus entity or in select regions.

XM-attributed Ultra Low averages for 7–13 April 2026 are EURUSD 1.1, GBPUSD 1.3, gold 2.3 and silver 5.0. Standard runs about 2.0–2.5 pips on the FX majors. The inactivity fee is $5/month after 90 days.

### Cited Findings
- Account types for global clients (XM Global Limited): Micro $5, Standard $5 and Ultra Low $5, each with no commission; Shares $10,000 plus an exchange fee. Zero is $3.50 per side / $7 RT and is described as one "which only the Cyprus company offers". — [Compare Forex Brokers, XM review [review site]](https://www.compareforexbrokers.com/reviews/xm/)
- Zero commission of $3.50 per side / $7 RT is corroborated. Zero is "offered only in select regions" (FXStreet). Myfxbook says USD/EUR/JPY base currencies and a $100 minimum, while some XM-branded pages say $5. These sources conflict, and the most recent independent review found was December 2025. — [FXStreet [review site]](https://www.fxstreet.com/brokers/reviews/xm); [Myfxbook [review site]](https://www.myfxbook.com/forex-brokers/xm-group); [BrokerChooser [review site]](https://brokerchooser.com/xm-review)
- XM-attributed Ultra Low averages for 7–13 April 2026: EUR/USD 1.1 pips, GBP/USD 1.3 pips, gold 2.3, silver 5.0 (units not stated). The page says these are "XM's own published averages", not independently tested. — [Compare Forex Brokers [review site, quoting XM]](https://www.compareforexbrokers.com/reviews/xm/)
- Standard: EUR/USD 2.0 average, GBP/USD 2.4, USD/JPY 2.5, AUD/USD 2.4 (undated). Micro EUR/USD is "from 1.6". The same page also shows Standard EUR/USD 1.1 (calculator, 7 Oct 2026), which it does not reconcile. — [Compare Forex Brokers [review site]](https://www.compareforexbrokers.com/reviews/xm/)
- Figures that the source page calls XM's published averages: EURUSD 2.0 (Standard) / 1.1 (Ultra Low); GOLD 5.5 / 3.0 pips. — [Forex FanClub [review site]](https://fxfan.club/en/xm/trading/spread/)
- Forex FanClub's own readings come from two live XM Global MT5 accounts; the page does not say which account type they are. Units are 1 pip = $0.10 for gold, $0.01 for silver, and 1.0 point for indices and crypto.
  - 24-hour averages on 5 Oct 2026: EURUSD 2.09 (Std) / 1.15 (UL); GOLD 5.69 / 3.19 pips.
  - Tool on 8 Dec 2026, 22:04 UTC, partly while markets were closed: EURUSD 2.51, GBPUSD 3.02, AUDUSD 2.98, USDJPY 3.38 pips; GOLD 5.49, SILVER 6.96; GER40 3.33 pts; BTCUSD 40 pts; ETHUSD 3.00 pts.
  — [Forex FanClub [review site]](https://fxfan.club/en/xm/trading/spread/)
- Other gold figures for Ultra Low: 16–20 cents; $0.25–0.35. BTCUSD on Ultra Low: about $61.53 per lot. These came from search snippets, and the pages were not fetched to verify them. — [TIC [review site]](https://www.tic.co.tz/xm/fees/); [goldenviperea [review site]](https://goldenviperea.com/blog/tools-brokers/xm-broker-review); [FX Recap [review site]](https://fxrecap.com/top-broker/xm-review/xm-spreads)
- Swap-free: XM adds no spread markup on swap-free accounts, and on Ultra Low "only selected instruments" are swap-free. — [Compare Forex Brokers [review site]](https://www.compareforexbrokers.com/reviews/xm/)
- Fees: deposit $0, withdrawal $0, inactivity **$5/month after 90 days** without trading. — [Compare Forex Brokers [review site]](https://www.compareforexbrokers.com/reviews/xm/)
- Entities:
  - Global: XM Global Limited, FSC Belize, licence 8557558.
  - EU/EEA: Trading Point of Financial Instruments Ltd, CySEC 120/10.
  - Also: XM International MU Ltd (FSC Mauritius) and Trading Point MENA (DFSA).
  - Not accepted: residents of the US, Canada, Israel and Iran.
  — [Compare Forex Brokers [review site]](https://www.compareforexbrokers.com/reviews/xm/). The account's MT5 `company` field reads "XM Global Limited". — [spec json](research_out/cost_reality/XMGlobal-MT5_5_101059540_spec_2026-12-03.json)

### Inferences
- The traded `#` suffix corresponds to XM's **Ultra Low** account (the repo calls them "the `#` Ultra Low symbols", COSTFIX2). The no-commission, swap-free-on-selected-instruments profile fits what the account shows: commission 0, and swap disabled on FX#, gold and silver but not on crypto or indices.
- For a raw-spread comparison, XM's own commission venue (Zero, $7 RT) appears **not available** to an XM Global client, according to one review site. Any cheaper venue must therefore come from another broker. This is not verified on xm.com.
- Review-site units are inconsistent: gold "2.3" vs "3.0" vs "16–20 cents" for Ultra Low. The repo's measured $0.175–0.26/oz on GOLD.i# is the more reliable XM-Ultra-Low gold figure for this account.

### Gaps
- XM's published contract-spec pages could not be fetched (xm.com blocked for automated access), so no published figures were obtained for:
  - min lot and contract size for gold, silver, GER40, UK100 and crypto;
  - published swap rates.
  The repo's MT5 spec snapshot is the only source for these.
- No XM-published or review-site spread was found for NZDUSD, UK100, SOLUSD, or GER40 on Ultra Low specifically.
- Current 2026 availability of the XM Zero account to XM Global clients is not confirmed. Sources conflict, and the newest independent one found is from December 2025.
- BrokerChooser's measured XM benchmark page returned HTTP 403.
