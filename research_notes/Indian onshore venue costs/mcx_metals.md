# MCX gold and silver (onshore India): contract specs, all-in round-turn cost vs XM CFDs, margin for an INR 38-40k account

Research date: 2026-12-09. Prices are from 8 Dec 2026. Every figure carries its date. Facts only, not investment or tax advice.

**Reference inputs used for the cost arithmetic**
- MCX gold: Gold M LTP ₹1,29,116 per 10 g; Gold Petal LTP ₹12,993 and ₹13,113 per g (two rows, presumably different expiries), all 8 Dec 2026 — [IIFL most active](https://www.indiainfoline.com/commodity/mcx/top-traded-volume). Gold Petal Dec futures ₹12,966 at 23:54, 8 Dec 2026 — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/). MCX gold ₹1,30,344 per 10 g at 09:30, 8 Dec 2026 — [Business Today](https://businesstoday.in/markets/story/gold-silver-prices-today-gold-hits-three-week-high-ahead-of-us-fed-decision-silver-jumps-nearly-2-571782-2026-12-08).
- MCX silver: Silver Micro ₹1,61,330 per kg and Silver M ₹1,61,378 per kg, 8 Dec 2026 — [IIFL](https://www.indiainfoline.com/commodity/mcx/top-traded-volume).
- International spot: gold about $3,786/oz and silver $45.93/oz, 8 Dec 2026 (search-result summary of [Goodreturns](https://www.goodreturns.in/news/gold-silver-rates-today-8-12-2026-live-updates-spot-gold-steady-silver-jumps-1-as-fed-meet-begin-1552137.html)). Business Today gave futures at $3,812 and $46 — [Business Today](https://businesstoday.in/markets/story/gold-silver-prices-today-gold-hits-three-week-high-ahead-of-us-fed-decision-silver-jumps-nearly-2-571782-2026-12-08).
- USD/INR: 93.00, provisional close on 4 Dec 2026 — [Metrovaartha](https://english.metrovaartha.com/economy/market/rupee-falls-3-paise-to-close-at-93-against-us-dollar-after-rbi-policy-decision). At 93.00, INR 38,000-40,000 is about **$409-430**, not $458; $458 implies about 83-87 INR/USD.
- Notional values used, from 8 Dec 2026 prices: gold ₹12,912/g (Gold M LTP) and ₹12,966/g (Petal); silver ₹1,61,330/kg.

## 1. MCX contract specifications

### Takeaway
MCX lists five gold sizes (1 kg, 100 g, 10 g, 8 g, 1 g) and four silver sizes (30 kg, 5 kg, 1 kg, 100 g). Ticks are ₹1 in the quotation unit. Hours run 09:00-23:30 (Apr-Oct) and 09:00-23:55 (Nov-Mar). Gold futures go to compulsory delivery at expiry, after a tender period.

### Cited Findings
- Specification table, retrieved 11 Nov 2026. The source says the tick and quote basis come from broker publications — [Navia, 20 Nov 2026](https://navia.co.in/blog/?p=20602):

| Contract | Symbol | Lot | Quoted per | Tick | Tick value per lot |
|---|---|---|---|---|---|
| Gold | GOLD | 1 kg | 10 g | ₹1 | ₹100 |
| Gold Mini | GOLDM | 100 g | 10 g | ₹1 | ₹10 |
| Gold Ten | GOLDTEN | 10 g | 10 g | ₹1 | ₹1 |
| Gold Guinea | GOLDGUINEA | 8 g | 8 g | ₹1 | ₹1 |
| Gold Petal | GOLDPETAL | 1 g | 1 g | ₹1 | ₹1 |
| Silver | SILVER | 30 kg | 1 kg | ₹1 | ₹30 |
| Silver Mini | SILVERM | 5 kg | 1 kg | ₹1 | ₹5 |
| Silver Micro | SILVERMIC | 1 kg | 1 kg | ₹1 | ₹1 |
| Silver 100 | SILVER100 | 100 g | 10 g | ₹1 | ₹10 |

- Gold Petal tick is "Re. 1 per 1 gram", quoted in rupees per gram — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/).
- Expiries. GOLD expires on the 5th of the expiry month and is listed every second month. GOLDM expires on the 5th of every month. GOLDTEN, GOLDGUINEA and GOLDPETAL expire on the last calendar day of the month. A holiday moves expiry to the prior working day. Gold Ten launched 1 Apr 2025 — [AlgoTest, 26 Oct 2026](https://algotest.in/blog/gold-lot-size/).
- Settlement. Gold futures held into expiry face compulsory delivery, and the tender period for Ten, Guinea and Petal is the last 3 trading days — [AlgoTest](https://algotest.in/blog/gold-lot-size/). Dhan's page conflicts with itself: its metrics say "compulsory on expiry", while its FAQ says the broker auto-squares off positions and does not allow physical delivery. That is broker policy, not exchange policy — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/). Zerodha Varsity says delivery is not mandatory for Silver Mini and Silver Micro (undated module) — [Zerodha Varsity](https://zerodha.com/varsity/?p=3868).
- Trading hours: 09:00-23:30 from April to October and 09:00-23:55 from November to March — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/).
- Options. Gold (monthly) and Gold Mini (since Apr 2022) have options. Gold Ten, Guinea and Petal do not. The Gold Mini option premium tick is ₹0.50 per 10 g, or ₹5 per lot. Gold Mini options expire 3 business days before the futures tender period — [AlgoTest](https://algotest.in/blog/gold-lot-size/).
- Silver 100 (100 g lot) was introduced to widen retail participation — [Sahi](https://www.sahi.com/news/mcx-introduces-silver-100-futures-with-100g-contract-size-to-boost-retail-participation-3496-PE1_COR).

### Inferences
- Tick size in bp of notional at 8 Dec prices:
  - GOLD and GOLDM: 0.077 bp
  - GOLDTEN: 0.077 bp
  - GOLDGUINEA: 0.096 bp
  - GOLDPETAL: 0.77 bp
  - SILVER, SILVERM and SILVERMIC: 0.062 bp
  - SILVER100: about 6.4 bp (₹1 on a ₹1,562 quote per 10 g)
- Petal's tick is coarse. It is 10 times Gold Mini's in bp terms, and about 1.7 times XM's entire gold round-turn cost (0.46 bp).

### Gaps
- I did not get the specifications from mcxindia.com itself. The table is from a broker summary that recommends checking against MCX.
- Silver 100's quote basis is unverified. Its LTP of ₹1,562 per 10 g (₹1,56,200/kg) sits about 3% below Silver Micro, which is unexplained. Its tick-in-bp figure is therefore tentative.
- MCX gold traded about 15% above spot × 93.00 ÷ 31.1035 (₹1,13,200 per 10 g), and silver about 17% above (₹1,37,330/kg). Duty and premium would explain only part of that gap unless the rupee was weaker than 93 on 8 Dec or the duty changed in 2026. I did not resolve this. It does not change bp costs, because each venue's bp is computed on its own notional.

## 2. Liquidity in 2026

### Takeaway
Gold Petal, Silver Micro, Silver Mini and Gold Mini all trade in size, with thousands to hundreds of thousands of lots a day. No source gave quoted bid-ask spreads. Gold Ten and Gold Guinea did not appear among the most-active contracts.

### Cited Findings
- Most-active contracts on 8 Dec 2026, intraday snapshot — [IIFL](https://www.indiainfoline.com/commodity/mcx/top-traded-volume):
  - Gold Petal: 1,35,976 lots (₹176.7 cr), plus a second row of 29,370 lots
  - Gold M: 16,160 lots (₹2,086 cr)
  - Silver Micro: 48,746 lots (₹789 cr)
  - Silver M: 16,962 lots (₹1,373 cr)
  - Silver 100: 14,615 lots (₹22.9 cr)
- Gold Petal by expiry, 8 Dec 2026, end of day — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/):
  - Dec: volume 3,14,063, OI 1,59,311
  - Jan: volume 65,139, OI 74,996
  - Feb: volume 24,262, OI 38,874
- Turnover share in Apr-Jun 2026: gold 34.5% and silver 29.7% of MCX futures turnover — [AlgoTest](https://algotest.in/blog/best-commodity-to-trade-in-india/).
- Earlier in 2026, silver averaged ₹41,370 cr ADT (44%) and gold ₹32,426 cr (35%), and MCX futures turnover passed NSE stock futures — [Mint via Magzter](https://www.magzter.com/de/stories/newspaper/Mint-Mumbai/IN-A-FIRST-MCX-STEALS-A-MARCH-OVER-NSE-ON-SILVER-GOLD-RALLY).
- One forum and guide claims liquidity is poor outside Big Gold and Gold Mini, and tells Petal traders to work limit orders inside the spread (opinion, not data) — [HW Online](https://hw.online/faq/advanced-gold-petal-trading-strategy-comprehensive-guide/).

### Inferences
- Petal volume of 1.3-3.1 lakh lots a day is large relative to a 1-25 lot algo, but each lot is only ₹13k. In rupees, Petal trades about ₹177-407 cr a day against Gold M's ₹2,086 cr.
- With this volume, a 1-tick spread on Petal and Silver Micro is plausible but unverified. The cost tables below assume a 1-tick round-turn spread.

### Gaps
- I found no published bid-ask spread in ticks for any contract. Measuring it needs market-depth data from a broker API such as Kite or Dhan.
- No volume figures were found for Gold Ten or Gold Guinea.

## 3. Charges per round turn and all-in cost vs XM

### Takeaway
Statutory charges alone are about 1.72 bp of notional per round turn, and CTT accounts for 1.0 bp of that. XM's whole gold round turn is about 0.46 bp, so every MCX gold contract costs at least about 4 times XM in bp. For silver, XM is about 10.7 bp, and Silver Mini (about 22% of XM) and Silver 30 kg (about 18%) come in under the 25% bar. No contract reaches the 7% bar.

### Cited Findings
- Zerodha commodity futures charges, current page — [Zerodha charges](https://zerodha.com/charges):
  - Brokerage: 0.03% or ₹20 per executed order, whichever is lower
  - CTT: 0.01% on the sell side (non-agri)
  - MCX transaction charge: 0.0021%
  - SEBI fee: ₹10 per crore
  - Stamp duty: 0.002% on the buy side
  - GST: 18% on brokerage, transaction charges and SEBI fee
- Zerodha commodity options charges, same page:
  - CTT: 0.05% of premium on the sell side
  - MCX transaction charge: 0.0418% of premium
  - Stamp duty: 0.003% on the buy side
  - Brokerage: ₹20 flat
- Exchanges had to stop slab-wise transaction charges by 1 Oct 2024 — [Zerodha support](https://support.zerodha.com/category/account-opening/charges-at-zerodha/articles/what-is-the-logic-behind-mcx-transactions-and-why-is-it-not-the-same-for-all-brokers).
- Budget 2026 raised STT on equity F&O (futures 0.02% to 0.05%, effective 1 Apr 2026) but left CTT unchanged — [Business Today, 10 Feb 2026](https://www.businesstoday.in/opinion/columns/story/stt-hike-without-ctt-reform-a-missed-chance-for-true-market-parity-515403-2026-02-10), [ICICI Direct](https://www.icicidirect.com/ilearn/futures-and-options/articles/stt-changes-in-budget-2026-what-f-o-traders-should-know). Angel One reported a CTT hike, which conflicts — [Angel One](https://www.angelone.in/news/taxation/union-budget-2026-ltcg-tax-unchanged-at-12-5-stt-on-commodity-futures-hiked). Zerodha's live page still shows 0.01%, so this note uses 0.01%.
- Other brokers' commodity futures brokerage:
  - Upstox: ₹20 or 0.05% per order, whichever is lower — [Upstox pricing](https://upstox.com/pricing)
  - Dhan: ₹20 or 0.03% (2025 comparison) — [AlgoTest](https://algotest.in/blog/7-best-commodity-brokers-in-india/)
  - Angel One: reported as ₹20 per order, but sources conflict — [AlgoTest](https://algotest.in/blog/7-best-commodity-brokers-in-india/)
  - Kotak Neo Trade Free: ₹10 per order — [AlgoTest](https://algotest.in/blog/7-best-commodity-brokers-in-india/)

### Inferences: the cost model
- Per round turn, as a share of notional N:
  - CTT: 1.00 bp
  - Exchange charge: 0.42 bp (0.21 bp each side)
  - Stamp duty: 0.20 bp
  - SEBI fee: 0.02 bp
  - GST on exchange charge and SEBI fee: 0.08 bp
  - **Statutory total: about 1.72 bp**, before brokerage and GST on brokerage
- Brokerage at Zerodha's rates is 2 × min(₹20, 0.03% × N), plus 18% GST.

**Round-turn cost: Zerodha pricing, 8 Dec 2026 prices, 1-tick spread**

| Contract | Notional (₹) | Fees (₹) | +1 tick (₹) | All-in (₹) | All-in (bp) | vs XM gold 0.46 bp / silver 10.7 bp |
|---|---|---|---|---|---|---|
| GOLD 1 kg | 1,29,11,600 | 2,267 | 100 | 2,367 | 1.83 | 4.0× |
| GOLDM 100 g | 12,91,160 | 269 | 10 | 279 | 2.16 | 4.7× |
| GOLDTEN 10 g | 1,30,000 | 69.6 | 1 | 70.6 | 5.43 | 11.7× |
| GOLDGUINEA 8 g | ~1,04,000 | 65.1 | 1 | 66.1 | 6.35 | 13.7× |
| GOLDPETAL 1 g | 12,966 | 11.4 | 1 | 12.4 | 9.57 | 20.7× |
| SILVER 30 kg | 48,41,340 | 879 | 30 | 909 | 1.88 | 18% of XM |
| SILVERM 5 kg | 8,06,890 | 186 | 5 | 191 | 2.37 | 22% of XM |
| SILVERMIC 1 kg | 1,61,330 | 74.9 | 1 | 75.9 | 4.71 | 44% of XM |
| SILVER100 100 g* | ~15,620 | ~13.8 | 10 | ~23.8 | ~15.2 | 1.4× |

*Silver 100's quote basis is unverified (see section 1). The Guinea notional assumes ₹13,000/g. For Petal and Silver 100, the 0.03% cap applies, so brokerage is ₹3.89 and ₹4.69 per order rather than ₹20. At Upstox's 0.05% cap, Petal brokerage rises to about 10 bp per round turn and the all-in to about 13.6 bp.

- XM baseline in bp of notional, at gold $3,786 and silver $45.93:
  - Gold, $17.50 per 100 oz (notional $378,600): **0.46 bp**. The $26 snapshot is 0.69 bp.
  - Silver, $245 per 5,000 oz (notional $229,650): **10.67 bp**.
- Research bars:
  - Gold: the 25% bar is 0.116 bp and the 7% bar is 0.032 bp. CTT alone is 1.0 bp, about 8.6 times the 25% bar, so **no MCX gold contract can meet either bar**.
  - Silver: the 25% bar is 2.67 bp and the 7% bar is 0.75 bp. SILVER (1.88 bp) and SILVERM (2.37 bp) pass the 25% bar. SILVERMIC (4.71 bp) fails it. Nothing passes the 7% bar, because the statutory floor is 1.72 bp.
- In USD at 93.00: Gold Mini costs ₹279, about $3.00 per 3.215 oz, or about $93 per 100 oz equivalent, against XM's $17.50. Silver Mini costs ₹191, about $2.05 per 160.75 oz, or about $64 per 5,000 oz equivalent, against XM's $245.
- Options: CTT is 0.05% plus exchange 0.0418% of premium. Per lot the rupee cost is small, but it is large relative to premium. I did not model it.

### Gaps
- I did not confirm 2026 rate cards for Dhan and Angel One on their own pages.
- Clearing charges are bundled into the exchange charge at these brokers. I found no separate figure.
- The 1-tick spread is an assumption.

## 4. Margin per lot and what INR 38k can carry

### Takeaway
At 8 Dec 2026 margins (about 11% for gold and about 21% for silver), INR 38k covers about 25 Petal lots, 2 Gold Ten, 3 Guinea, or 1 Silver Micro with almost no buffer. It covers zero Gold Mini or Silver Mini lots. The smallest gold contract, Petal, is about 0.34 times equity in notional, against about 8 times equity for XM's 0.01 lot.

### Cited Findings
- Margin percentages from Dhan's MCX margin list, as of 08:30 on 8 Dec 2026, identical for Normal and Intraday — [Dhan margin list](https://dhan.co/mcx-margin-list/):
  - GOLDPETAL Dec: 11.35%
  - GOLDTEN Dec: 11.39%
  - GOLDGUINEA Dec: 11.28%
  - GOLDM Jan: 11.42%
  - GOLD Feb: 11.64%
  - SILVERMIC Feb: 21.50%
  - SILVERM Feb: 21.53%
  - SILVER Mar: 22.03%
- Exchange minimums: initial margin of at least 6% or SPAN, whichever is higher, plus ELM of at least 1% — [Dhan](https://dhan.co/commodity/gold-petal-futures-summary/).

### Inferences: lots per ₹38,000 at 8 Dec margins

| Contract | Margin per lot (₹) | Lots on ₹38k | Notional of 1 lot vs ₹38k equity |
|---|---|---|---|
| GOLDPETAL | ~1,472 | ~25 | 0.34× |
| GOLDGUINEA | ~11,730 | 3 | 2.7× |
| GOLDTEN | ~14,810 | 2 | 3.4× |
| SILVERMIC | ~34,690 | 1 (₹3.3k buffer) | 4.2× |
| GOLDM | ~1,47,450 | 0 | 34× |
| SILVERM | ~1,73,700 | 0 | 21× |
| GOLD / SILVER | ~15 lakh / ~10.7 lakh | 0 | — |

- Offshore comparison: an XM 0.01 lot is 1 oz, about $3,786, which is 8.3 times $458 (or about 9 times $409 at 93.00).

### Gaps
- Margins are revised daily. The near-month Petal and Ten contracts enter tender or delivery margins in the last days, and those were not checked.
- Broker add-on margins were not checked.

## 5. ETFs (Gold BeES, Silver BeES) as an unleveraged alternative

### Takeaway
Gold BeES costs about 0.81% a year in total expenses. Zerodha charges no brokerage on delivery trades and 0.03% or ₹20 on intraday trades. Sources say no STT applies to gold ETFs, but I could only confirm that from a blog.

### Cited Findings
- Gold BeES total expense ratio: 0.81% as of 30 Nov 2026, of which 0.69% is the base ratio — [Multibagg](https://www.multibagg.ai/market-pulse/articles/goldbees-expense-ratio-comparison-cmx6um063002l28mlt9fvllxc). The AMC page is the authority — [Nippon India](https://mf.nipponindiaim.com/FundsAndPerformance/Pages/NipponIndia-ETF-Gold-BeES.aspx).
- Zerodha equity charges: delivery brokerage ₹0; intraday 0.03% or ₹20. Equity STT is 0.1% on delivery and 0.025% on the intraday sell side, and the page does not separately address ETFs — [Zerodha charges](https://zerodha.com/charges).
- STT does not apply to gold ETFs (blog source, not a fund document) — [search result summary; see GoldenPi](https://goldenpi.com/blog/gold-etf-expense-ratio-sbi-vs-nippon-vs-hdfc/).

### Gaps
- No intraday bid-ask spread data was found for Gold BeES or Silver BeES.
- No Silver BeES expense ratio was found.
- STT treatment is not confirmed from a primary source.

## 6. Tax classification of MCX futures P&L

### Takeaway
Under the 1961 Act, section 43(5) proviso (e), trading in commodity derivatives on a recognised exchange that is chargeable to CTT is a non-speculative transaction. Gold and silver futures are non-agri and pay CTT, so their P&L is generally treated as non-speculative business income.

### Cited Findings
- Clause (e) of the first proviso to s.43(5) treats CTT-chargeable commodity derivatives on a recognised association as non-speculative. Agri commodities are exempt from CTT and are not covered — [ITAT order](https://itat.gov.in/public/files/upload/1652935207-RAMESH-40.pdf), [PwC alert, 9 Mar 2018](https://www.pwc.in/assets/pdfs/news-alert-tax/2018/pwc_news_alert_9_march_2018_trading_in_commodity_derivatives.pdf).

### Gaps
- I did not verify the equivalent provision under the new Income-tax Act 2025, which applies from tax year 2026-27, or its section number.
