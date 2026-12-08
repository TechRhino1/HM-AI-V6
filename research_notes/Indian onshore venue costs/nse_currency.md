# NSE/BSE exchange-traded currency derivatives as an onshore alternative to offshore FX CFDs (as of 2026-12-09)

Prices used (stated once, used throughout):
- EURUSD 1.08262, GBPUSD 1.2984, USDJPY 160.69, AUDUSD 0.65815, NZDUSD 0.53768: last D1 closes (broker day 2026-12-04) in the project's own real-data store `data/market/real/<SYM>/<SYM>_D1_365d.parquet` (XM feed). They agree with the NSE futures LTPs on the HDFC Securities page (EURUSD 1.0875, GBPUSD 1.3000, USDJPY 160.25).
- USDINR 92.84: NSE USDINR Dec-2026 futures LTP on the [HDFC Securities currency page](https://www.hdfcsec.com/market/currency), fetched 2026-12-09. The page carries no quote timestamp; a news item on the same page reports USDINR futures at 93.30 at 16:00 on 08 Dec 2026. A 0.5% change in USDINR does not change any conclusion below.

## 1. Contract specifications (NSE; BSE has almost no trading)

### Takeaway
NSE lists 4 INR pairs (USD-INR, EUR-INR, GBP-INR, JPY-INR) and 3 cross pairs (EUR-USD, GBP-USD, USD-JPY). All are cash-settled in INR, and every lot is 1,000 units of the base currency. AUD-USD and NZD-USD are not listed. One tick on a cross pair is worth about 0.6–0.9 bp of notional.

### Cited Findings
- NSE offers cash-settled futures and options on 4 INR pairs and 3 cross pairs (EUR-USD, GBP-USD, USD-JPY). No AUD-USD or NZD-USD contract exists. — [NSE, About currency derivatives](https://www.nseindia.com/static/products-services/about-currency-derivatives) (via search snippet); [RBI circular RBI/2015-16/267](https://www.rbi.org.in/scripts/BS_CircularIndexDisplay.aspx?Id=10172) permitted only EUR-USD, GBP-USD and USD-JPY as cross pairs.
- Cross pairs: the lot is 1,000 base units (1,000 EUR, 1,000 GBP, 1,000 USD). Tick is 0.0001 USD for EURUSD and GBPUSD and 0.01 JPY for USDJPY. There are 12 serial monthly contracts, options are European-style, and trading runs Monday to Friday until 17:00 IST (hours extended by a 2020 circular). — [NSE contract specifications, cross currency](https://www.nseindia.com/static/products-services/currency-derivatives-contact-specification-cross-currency) (direct fetch timed out; figures from search snippets); [Zerodha Varsity](https://zerodha.com/varsity/chapter/eur-gbp-and-jpy/); [Fyers community, NSE launch notice](https://community.fyers.in/post/nse-introducing-forex-trading-in-cross-currency-pairs-5f3fff9881636e5f47f37ab6)
- Cross-pair settlement is in INR. EUR-USD and GBP-USD convert at the RBI USD-INR reference rate, and USD-JPY at a JPY-INR rate. — [NSE clearing circular CD37031](https://nsearchives.nseindia.com/content/circulars/CD37031.pdf) (via search snippet)
- Tick value = tick × 1,000 × INR conversion. For EURUSD that is 0.0001 × 1,000 = USD 0.10 per tick per lot. — [Fyers community](https://community.fyers.in/post/nse-introducing-forex-trading-in-cross-currency-pairs-5f3fff9881636e5f47f37ab6)
- INR pairs: the USDINR tick is 0.0025 INR (₹2.50 per tick per lot), and NSE has weekly contracts on EUR-INR, GBP-INR and JPY-INR. — [NSE INR-pair specifications](https://www.nseindia.com/products-services/currency-derivatives-contract-specification-inr); [NSE weekly-contract release](https://www.nseindia.com/mediacoverage/nse-introduces-trading-of-weekly-futures-and-options-contracts-on-eur-inr-gbp-inr-and-jpy-inr-currency-pairs) (search snippets)
- BSE's currency segment has had almost no trading since January 2025. — [Kotak Neo, 06 Jul 2026](https://www.kotakneo.com/news/regulations/nse-rbi-approval-quanto-cross-currency-derivatives-2026/)
- NSE has asked the RBI to approve quanto cross-currency derivatives (foreign pairs, INR-settled, no underlying-exposure requirement). This was disclosed in its IPO DRHP and was not approved as of July 2026. — [Kotak Neo, 06 Jul 2026](https://www.kotakneo.com/news/regulations/nse-rbi-approval-quanto-cross-currency-derivatives-2026/); [FOW, Jul 2026](https://www.fow.com/insights/nse-plans-to-launch-quanto-cross-currency-derivatives)

### Inferences
- Tick value per lot at the prices above: EURUSD and GBPUSD USD 0.10 = ₹9.28, which is 0.92 bp for EURUSD and 0.77 bp for GBPUSD. USDJPY: 10 JPY = USD 0.062 = ₹5.78 = 0.62 bp. USDINR: ₹2.50 = 0.27 bp.
- Notional per lot: EURUSD ≈ ₹100,510 (USD 1,083), GBPUSD ≈ ₹120,543 (USD 1,298), USDJPY and USDINR ≈ ₹92,840 (USD 1,000).
- No onshore listed substitute exists for AUDUSD or NZDUSD.

### Gaps
- I could not load the NSE specification page (timeout), so I did not verify the exact last-trading-day rule and the options strike intervals against the 2026 page.

## 2. Liquidity in 2026 and the purpose (underlying-exposure) restriction

### Takeaway
The cross-pair futures are nearly untraded. In a December 2026 snapshot, EURUSD showed 2 contracts of volume and a quote about 96 ticks wide. Since the RBI rule of 5 January 2024 (effective 3 May 2024), INR-pair contracts are for hedging an underlying exposure only. Cross pairs were permitted without an underlying exposure under the 2015 circular. Even so, retail brokers have kept the whole currency segment in square-off-only mode since April 2024.

### Cited Findings
- HDFC Securities currency page, fetched 2026-12-09 (no timestamp; the latest dated item is 08 Dec 2026), Dec-2026 futures:

| Contract | LTP | Open interest (lots) | Volume (lots) | Quote shown ("Buy" / "Sell") | Width |
|---|---|---|---|---|---|
| USDINR | 92.84 | 943,342 | 139,344 | 92.8400 / 92.8500 | 0.01 = 4 ticks |
| EURUSD | 1.0875 | 1,001 | 2 | 1.0868 / 1.0964 | 96 ticks |
| GBPUSD | 1.3000 | 34 | 3 | 1.2991 / 1.3086 | 95 ticks |
| USDJPY | 160.25 | 203 | 100 | 160.17 / 160.99 | 82 ticks |
| EURINR | 100.965 | 10,317 | 1,700 | 100.8750 / 100.9725 | 39 ticks |
| GBPINR | 120.7125 | 2,552 | 738 | 120.7175 / 120.7650 | 19 ticks |
| JPYINR | 56.50 | 6 | 3 | 56.96 / 59.15 | — |

  — [HDFC Securities](https://www.hdfcsec.com/market/currency). The bid/ask table lists different expiry dates from the OI table, so treat the widths as indicative.
- NSE average daily currency-derivatives turnover was about ₹33,165 crore in March 2024 and about ₹5,000 crore in June 2026. — [Kotak Neo, 06 Jul 2026](https://www.kotakneo.com/news/regulations/nse-rbi-approval-quanto-cross-currency-derivatives-2026/)
- Volume fell about 70–80% after 4 April 2024 as retail traders closed positions. Before the change, proprietary traders and individuals made up about 80% of notional turnover (NSE data for February 2024). — [Business Standard, 2 May 2024](https://www.business-standard.com/markets/news/currency-derivatives-volumes-decline-sharply-before-norms-kick-in-124050201155_1.html); [ThePrint/Reuters](https://theprint.in/india/indian-rupee-exchange-derivative-volumes-to-plummet-on-cenbanks-hedging-rule-brokers-say/2024036)
- Part of the rupee futures activity moved to SGX. — [Business Standard, 20 Jun 2025](https://www.business-standard.com/markets/news/rupee-future-trade-shrinks-on-nse-partly-shifts-to-singapore-exchange-125062000348_1.html)
- RBI press release of 4 Apr 2024: derivative contracts involving the INR, OTC or exchange-traded, are permitted only to hedge foreign-exchange exposure. The no-documentation limit (now USD 100 million combined across exchanges) never removed the need to have an exposure. — [RBI press release](https://rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=57628)
- Cross pairs (not involving the INR): residents and FPIs may take positions without establishing an underlying exposure, within position limits (USD 5 million for non-USD-INR contracts per exchange at that time). — [RBI circular RBI/2015-16/267](https://www.rbi.org.in/scripts/BS_CircularIndexDisplay.aspx?Id=10172) (search snippet). NSE's FPI brochure also states that cross-currency derivatives need no underlying exposure. — [NSE FPI brochure](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/Web-layout-NSE_FII_Brochure_.pdf)
- Broker access:
  - Fyers put the currency segment (NSE and BSE) in square-off mode on 2 Apr 2024: "no new positions will be allowed… until further notice" (no carve-out for cross pairs). — [Fyers notice](https://fyers.in/notice-board/currency-derivatives-segment-in-square-off-mode/)
  - Fyers' support pages and its margin calculator (exchange file 07/12/2026) still say the segment is in square-off mode with new trades restricted. — [Fyers support](https://support.fyers.in/portal/en/kb/articles/can-i-trade-in-bse-derivatives); [Fyers margin calculator](https://fyers.in/calculators/currency-futures-margin)
  - Upstox requires an underlying-exposure declaration to trade currency derivatives (4 Apr 2024). — [Upstox](https://upstox.com/announcements/updates/squaring-off-currency-derivatives-positions)
  - Angel One allowed no fresh positions in the currency segment from 3 Apr 2024. — [Angel One](https://www.angelone.in/announcements/market/restriction-on-trades-under-currency-segment)
- Regulators were reported in November 2025 to be considering a review of the strict rules. I found no change in force as of December 2026. — [Business Standard/Reuters, 27 Nov 2025](https://www.business-standard.com/amp/finance/news/regulators-considering-review-of-strict-currency-derivatives-rules-125112700327_1.html) (headline only; page returned 403)

### Inferences
- For a speculator, INR pairs are closed: they require a genuine FX exposure. Cross pairs are legally open under the 2015 circular, but at least Fyers and Angel One do not let retail clients open new currency positions, and I found no broker notice that re-enables cross pairs alone.
- USDINR is the only liquid contract (OI about 0.94 million lots, spread about 4 ticks), and a speculator cannot use it.
- At 2 lots a day of EURUSD volume, the market cannot absorb even a few lots per trade without paying a large part of the ~96-tick quoted width.

### Gaps
- I found no official 2026 NSE series of cross-pair volume and OI, nor an exchange-published bid-ask time series. The HDFC snapshot is a single undated observation.
- I could not confirm whether the January 2024 RBI directions changed the 2015 no-exposure treatment of cross pairs, or whether any broker (e.g. Zerodha) allows new cross-pair positions in 2026. Zerodha's charges page still lists currency fees but says nothing about availability.

## 3. Statutory and exchange charges per round turn

### Takeaway
STT/CTT does not apply. Exchange, SEBI, stamp and IPFT charges plus their GST come to about 0.107 bp of notional per round turn. That is negligible: the fixed ₹20-per-order brokerage dominates small tickets.

### Cited Findings
Zerodha charges page, fetched 2026-12-09, currency futures:
- Brokerage: 0.03% or ₹20 per executed order, whichever is lower.
- STT/CTT: none.
- NSE transaction charge: 0.00035% of turnover (BSE: 0.00045%), effective 1 Oct 2024, previously 0.0009%.
- SEBI fee: ₹10 per crore (0.00001%).
- Stamp duty: 0.0001% on the buy side only.
- IPFT (NSE): ₹0.05 per lakh (0.00005%) plus GST.
- GST: 18% on brokerage, SEBI fee and transaction charges.
- Currency options are charged differently: NSE 0.0311% of premium, ₹20 per order brokerage.

Sources: [Zerodha charges](https://zerodha.com/charges); [Zerodha support, transaction charges](https://support.zerodha.com/category/account-opening/resident-individual/ri-charges/articles/exchange-transaction-charges)

### Inferences
- Statutory round turn (2 × transaction + 2 × SEBI + 2 × IPFT + 1 × stamp + GST on the taxable items) = 1.0676e-5 × turnover = 0.107 bp. That is ₹1.07 per EURUSD lot, ₹1.29 per GBPUSD lot and ₹0.99 per USDJPY or USDINR lot.
- Brokerage with GST per round turn: 2 × ₹20 × 1.18 = ₹47.20. At 1 lot the ₹20 cap binds, because 0.03% of ₹93k–121k is ₹28–36.
- I did not check the clearing charges separately. Zerodha's schedule shows no separate clearing line for currency.

### Gaps
- I did not fetch the 2026 currency-segment pricing of a second broker (Dhan, Upstox) because the segment is closed to new retail positions at the brokers I checked.

## 4. Margin per lot and lots carried by INR 38–40k

### Takeaway
EURUSD needs about ₹3,050 per lot (about 3% of notional). INR 38–40k supports about 12–13 EURUSD lots (≈ EUR 12–13k notional, about 0.12 of an XM lot) at full margin use.

### Cited Findings
- Fyers margin calculator, exchange file dated 07/12/2026, near month: EURUSD (29 Dec 2026) ₹3,050 per lot; EURINR (11 Dec 2026) ₹2,707; GBPINR ₹3,603. GBPUSD, USDJPY and USDINR were not listed. — [Fyers currency futures margin calculator](https://fyers.in/calculators/currency-futures-margin)
- Earlier Fyers files showed EURUSD at ₹3,342–3,382 (14/10/2026) and ₹3,248–3,289 (05/11/2026). — same source, via search snippet
- NSE margin parameters: the price-scan-range floor is 1.50% for USDINR and 2.50% for EURUSD, and the futures ELM is 0.50% for both. — [NSE currency derivatives parameters](https://www.nseindia.com/static/products-services/currency-derivatives-parameters) (search snippet)

### Inferences
- EURUSD: ₹3,050 out of ₹38–40k gives 12–13 lots.
- GBPUSD and USDJPY: no figure found. If they follow EURUSD's ~3% of notional, the estimate is about ₹3,600 per GBPUSD lot and about ₹2,800 per USDJPY lot (≈ 10 and 13 lots). This is an estimate, not a quoted figure.
- USDINR: the floor of 1.5% + 0.5% gives at least about ₹1,860 per lot. This is an estimate, and speculators are barred from the contract anyway.

### Gaps
- I have no official NSE Clearing SPAN file values for GBPUSD, USDJPY or USDINR in 2026.

## 5. All-in round-turn cost and comparison with XM

### Takeaway
At 1 lot, the all-in cost is 4.8–5.8 bp, about 4–7× XM. That assumes a 1-tick spread, which is far tighter than the ~80–96 ticks actually quoted. At 10 lots with a 1-tick spread it falls to 1.2–1.5 bp, still about 100–150% of XM. One tick alone (0.62–0.92 bp) is 2.5–3.6× the "25% of XM" bar (0.22–0.31 bp), so NSE cross futures cannot meet that bar under any spread assumption.

### Cited Findings
- XM measured round-turn cost per 100k units (from the user's brief): EURUSD $11, GBPUSD $16, USDJPY ~$8.70, AUDUSD $14, NZDUSD $19. NSE charges and margins are as cited in sections 3 and 4.

### Inferences (computed 2026-12-09 at the rates stated at the top)

XM in bp of notional, and the 25% bar:

| Pair | XM round turn | XM bp | 25% bar |
|---|---|---|---|
| EURUSD | $11 / $108,262 | 1.016 bp | 0.254 bp |
| GBPUSD | $16 / $129,840 | 1.232 bp | 0.308 bp |
| USDJPY | $8.70 / $100,000 | 0.870 bp | 0.217 bp |
| AUDUSD | $14 / $65,815 | 2.127 bp | 0.532 bp (no NSE contract) |
| NZDUSD | $19 / $53,768 | 3.534 bp | 0.883 bp (no NSE contract) |

NSE futures round turn (2 orders, Zerodha-style brokerage, statutory charges with GST), plus a spread of 1 tick in total (half-spread per side), the minimum possible:

| Pair, lots | Notional ₹ | Brokerage + statutory ₹ (bp) | 1-tick spread ₹ (bp) | All-in ₹ (bp) | % of XM |
|---|---|---|---|---|---|
| EURUSD ×1 | 100,510 | 48.27 (4.80) | 9.28 (0.92) | 57.56 (5.73) | 564% |
| EURUSD ×10 | 1,005,104 | 57.93 (0.58) | 92.84 (0.92) | 150.77 (1.50) | 148% |
| GBPUSD ×1 | 120,543 | 48.49 (4.02) | 9.28 (0.77) | 57.77 (4.79) | 389% |
| GBPUSD ×10 | 1,205,435 | 60.07 (0.50) | 92.84 (0.77) | 152.91 (1.27) | 103% |
| USDJPY ×1 | 92,840 | 48.19 (5.19) | 5.78 (0.62) | 53.97 (5.81) | 668% |
| USDJPY ×10 | 928,400 | 57.11 (0.62) | 57.78 (0.62) | 114.89 (1.24) | 142% |
| USDINR ×1 (hedgers only) | 92,840 | 48.19 (5.19) | 2.50 (0.27) | 50.69 (5.46) | n/a |
| USDINR ×10 (hedgers only) | 928,400 | 57.11 (0.62) | 25.00 (0.27) | 82.11 (0.88) | n/a |

- With the quoted widths from the HDFC snapshot (EURUSD 96 ticks ≈ ₹891 per lot ≈ 89 bp; GBPUSD 95 ticks ≈ ₹882 per lot ≈ 73 bp; USDJPY 82 ticks ≈ ₹474 per lot ≈ 51 bp), crossing the spread costs 50–90× XM.
- Brokerage is per order, not per lot (₹20 cap), so its bp cost falls as ticket size grows. The tick-size floor does not fall: 1 tick is 0.62–0.92 bp at any size.
- Conclusion on the numbers: NSE cross-currency futures are no cheaper than XM even in the best case, and their liquidity is far worse. A retail speculator also faces practical access barriers (brokers in square-off mode) and the INR-pair hedging-only rule.

### Gaps
- The spread figures come from one undated broker-page snapshot. A real executable spread for 1–12 lots in 2026 was not observed.
- These figures are facts and arithmetic, not legal advice on eligibility to trade.
