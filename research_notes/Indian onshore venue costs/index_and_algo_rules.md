# Indian onshore index derivatives and retail algo/API rules (as of Dec 2026)

Scope: a resident individual with about INR 38,000-40,000 (about USD 458) considering a move from offshore index CFDs (XM GER40/UK100/NAS100) to Indian exchanges. Facts only. This is not investment, tax or legal advice. Research done 2026-12-09 with 13 web searches and fetches. Most sources are broker or press summaries. Primary SEBI/NSE circular text was not fetched except where linked.

Offshore baseline (from the project's own measurements, not from web sources): XM GER40 about 2.26 points per round turn (about 1 bp at 23,000-24,000), UK100 about 1.80 points, research bar about 25% of XM cost (about 0.4 bp on NAS100).

## A1. Contract specs, minimum capital, SEBI retail F&O measures: can INR 38k hold one lot?

### Takeaway
No for futures, and no for short options. After the Nov 2024 SEBI measures, one Nifty lot is about INR 16 lakh notional and needs about INR 1.5-1.9 lakh of margin. That is 4-5 times the whole account. The only position INR 38k can hold is a long option (buying), with the full premium paid upfront.

### Cited Findings
- SEBI circular of 1 Oct 2024: minimum contract value for index derivatives raised from INR 5-10 lakh to INR 15 lakh at introduction. Lot sizes are reviewed so the contract value stays within INR 15-20 lakh. — [Business Today, 2024-10-01](https://businesstoday.in/markets/stocks/story/sebi-floats-new-guidelines-for-high-risk-derivative-trading-check-details-fo-448379-2024-10-01); [Zerodha Z-Connect](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- Effective date for new contracts: 20 Nov 2024 per most sources. Zerodha says 21 Nov 2024; the circular itself should be checked. — [Angel One](https://www.angelone.in/news/market-updates/sebi-strengthens-index-derivative-rules); [Zerodha](https://zerodha.com/z-connect/business-updates/sebis-new-rules-for-index-derivatives-heres-whats-changing)
- Weekly expiry: each exchange may offer weekly contracts on only one benchmark index (effective 20 Nov 2024). Weekly Bank Nifty, FinNifty and similar were dropped. The NSE weekly is Nifty 50; the BSE weekly is Sensex. — [Business Standard, 2024-10-01](https://www.business-standard.com/amp/markets/news/sebi-announces-six-key-changes-to-curb-speculation-in-derivatives-trading-124100101316_1.html); [Upstox explainer](https://upstox.com/news/market-news/financial-regulations/an-explainer-on-the-recent-f-and-o-changes-announced-by-sebi/article-121346)
- Extreme loss margin: an extra 2% ELM on short index options. Most sources say it applies on expiry day, from 20 Nov 2024. Business Standard's wording suggests it applies to all short options open at the start of expiry day. The Taxmann "3% / 5%" figure is from the consultation paper, not the final rule. — [Business Standard](https://www.business-standard.com/amp/markets/news/sebi-announces-six-key-changes-to-curb-speculation-in-derivatives-trading-124100101316_1.html); [Angel One](https://www.angelone.in/news/market-updates/sebi-strengthens-index-derivative-rules)
- Upfront collection of option premium from buyers and removal of the calendar-spread margin benefit on expiry day are reported effective 1 Feb 2025. Intraday monitoring of position limits is reported effective 1 Apr 2025. — [Business Today](https://businesstoday.in/markets/stocks/story/sebi-floats-new-guidelines-for-high-risk-derivative-trading-check-details-fo-448379-2024-10-01); [Outlook Business](https://www.outlookbusiness.com/markets/sebis-new-fo-rules-begin-this-week-what-traders-need-to-know)
- Lot sizes from the Jan 2026 series (NSE circular NSE/FAOP/70616 of 3 Oct 2025): Nifty 50 cut from 75 to 65, Bank Nifty from 35 to 30, FinNifty from 65 to 60, Midcap Select from 140 to 120, Nifty Next 50 unchanged at 25. The first weekly Nifty on lot 65 expired 6 Jan 2026 and the first monthly on 27 Jan 2026. Some sources give 28 Oct 2025 or 30 Dec 2025 as the effective date for existing long-dated contracts. — [Sahi](https://www.sahi.com/blogs/nifty-lot-size-2026-bank-nifty-sensex); [Angel One](https://www.angelone.in/news/market-updates/nse-revises-lot-sizes-for-index-derivatives-from-december-2025-nifty-lot-size-to-reduce-to-65); [Zerodha bulletin](https://zerodha.com/marketintel/bulletin/429705/revision-in-lot-size-of-index-derivative-contracts-from-december-30-2025)
- BSE Sensex lot size: 20 (raised from 10 for new contracts from 20 Nov 2024, existing contracts from 27 Dec 2024). Not changed in the Jan 2026 revision per this source. — [Sahi](https://www.sahi.com/blogs/nifty-lot-size-2026-bank-nifty-sensex)
- Expiry days since 1 Sep 2025: NSE (Nifty) weekly and monthly expire on Tuesday, BSE (Sensex) on Thursday. If the day is a holiday, expiry moves to the previous trading day. — [Business Standard](https://www.business-standard.com/markets/news/nse-bids-adieu-to-thursday-expiry-as-dates-swap-come-into-effect-explained-125082800635_1.html); [Business Today](https://www.businesstoday.in/markets/stocks/story/nse-receives-sebi-nod-for-tuesday-expiry-bse-thursday-480736-2025-06-17)
- Margin, one data point: a broker margin calculator on 13 Nov 2026 showed the Nifty Nov-2026 future at INR 25,214.2, lot 65, margin INR 1,86,381 (about 11.37% of contract value). One 2026 explainer gives INR 1.5-1.8 lakh. Margin changes daily via NSE SPAN files. — via search summary of [Alice Blue 2026 margin guide](https://aliceblueonline.com/blog/fo-margin-requirements-india-2026) and [NSE SPAN files](https://www.nseindia.com/static/products-services/equity-derivatives-span-risk-parameter-files) (the 13 Nov figure came from a search-result summary; the exact page was not fetched)
- Tick size: 5 paise (INR 0.05) for NSE futures. — [Bajaj Finserv](https://www.bajajfinserv.in/nifty-futures)

### Inferences
- Nifty futures notional = 25,214 x 65 = about INR 16.39 lakh (about USD 19,700 at about 83 INR/USD, an assumed rate). That is about 43 times the account. Margin of about INR 1.86 lakh is about 4.9 times the account. **The account cannot hold one futures lot.**
- Short options need margin of the same order as futures (SPAN-based, plus 2% ELM on expiry day), so **the account cannot write options either.**
- Long options: the premium is paid in full upfront and there is no margin. One lot costs 65 x premium. An option priced below about INR 585 per unit (38,000 / 65) fits the account. Any premium a trader picks is a choice; no market premium levels were collected here.
- Bank Nifty (lot 30) and Sensex (lot 20) are also sized to INR 15-20 lakh by rule, so the same conclusion holds for them.
- A long option is not a substitute for a CFD position. It has decay and a non-linear payoff, and the account could hold about one lot. Position sizing would be one lot or nothing.

### Gaps
- Current (Dec 2026) Nifty, Bank Nifty and Sensex index levels and exact margins: not fetched. Bank Nifty and Sensex notional are inferred from the INR 15-20 lakh rule only.
- The SEBI circular text (SEBI/HO/MRD/TPD-1/P/CIR/2024/132, as commonly cited) was not fetched. The circular number is from memory and should be confirmed.
- Whether SEBI or the exchanges made further F&O tightening in 2026, beyond the STT change below and the lot revision, was not searched.

## A2. All-in round-turn cost in INR and bp of notional

### Takeaway
STT now dominates. Since 1 Apr 2026, STT on futures is 0.05% of the sell side, which is 5 bp on its own. One Nifty futures round turn costs about INR 975, or **about 5.9 bp, about 15 Nifty points**. That is about 6 times XM's GER40 cost (about 1 bp) and about 15 times the project's 0.4 bp research bar. Options are charged on premium. In underlying-notional terms they look cheaper, but the flat INR 40 brokerage and the option bid-ask spread (not measured) dominate at small premiums.

### Cited Findings
- Budget 2026-27 (1 Feb 2026) raised STT: futures from 0.02% to 0.05% (sell side), options premium from 0.10% to 0.15% (sell side), exercised options from 0.125% to 0.15% of intrinsic value. Effective for trades on or after 1 Apr 2026 (notified 31 Mar 2026 per ICICI Direct). — [Business Standard, 2026-02-01](https://www.business-standard.com/markets/news/markets-fm-hikes-stt-on-fo-trades-surprise-move-126020100888_1.html); [Business Today, 2026-03-26](https://www.businesstoday.in/markets/story/stt-hike-on-fo-trades-to-take-effect-from-april-1-trading-costs-to-rise-522428-2026-03-26); [ICICI Direct](https://www.icicidirect.com/ilearn/futures-and-options/articles/stt-changes-in-budget-2026-what-f-o-traders-should-know)
- The futures STT of 0.02% from 1 Oct 2024 that the brief mentions was superseded on 1 Apr 2026. — same sources.
- Zerodha charges page (fetched 2026-12-09):
  - Futures: brokerage 0.03% or INR 20 per executed order, whichever is lower. STT 0.05% sell. NSE transaction charge 0.00183%, BSE 0. SEBI fee INR 10 per crore. Stamp duty 0.002% buy. IPFT INR 0.01 per crore. GST 18% on (brokerage + SEBI + transaction).
  - Options: INR 20 per order. STT 0.15% sell on premium (0.15% of intrinsic value if exercised). NSE transaction charge 0.03553% of premium, BSE 0.0325%. Stamp duty 0.003% buy. Brokerage also applies to expired, exercised and assigned contracts.
  - [Zerodha charges](https://zerodha.com/charges/)
- Nifty futures bid-ask: typically INR 0.05-0.10 (1-2 ticks) per a secondary glossary source. NSE publishes impact cost as the better measure. No 2026 exchange-published Nifty futures spread was found. — [VestAI glossary](https://www.vestai.io/glossary/bid-ask-spread); [NSE impact cost](https://www.nseindia.com/static/products-services/indices-impact-cost)

### Inferences (my arithmetic from the cited rates; Zerodha-style INR 20 brokerage assumed)
**Nifty futures, 1 lot, notional N = 25,214 x 65 = INR 16,38,923, one round turn:**

| Item | INR |
|---|---|
| Brokerage 2 x 20 | 40.00 |
| STT 0.05% x N (sell) | 819.46 |
| NSE transaction charge 0.00183% x 2N | 59.98 |
| SEBI fee (INR 10/crore) x 2N | 3.28 |
| Stamp 0.002% x N (buy) | 32.78 |
| GST 18% x (40 + 59.98 + 3.28) | 18.59 |
| **Total** | **about 974** |

- About 5.94 bp of notional, or about 15.0 Nifty points. Adding a 1-2 tick spread (0.05-0.10 points) adds only about 0.02-0.04 bp.
- At the pre-Apr-2026 STT of 0.02%, the same trade was about INR 483, or about 2.9 bp. The STT hike doubled the cost.
- Sensex futures (BSE transaction charge 0), assuming a similar INR 16.4 lakh notional: about INR 903, or about 5.5 bp. The Sensex futures spread and liquidity were not verified.
- Bank Nifty futures: same rate structure, so about 5.9 bp at INR 15-20 lakh notional.
- **Comparison:** XM GER40 is about 1 bp and UK100 about 1.80 points. Nifty futures cost about 6 bp, about 6 times XM and about 15 times the 0.4 bp bar. Statutory STT alone (5 bp) is 12 times the bar.

**Nifty options, buy then sell 1 lot, premium value V = 65 x P:**
- Cost is about INR 47.2 fixed (brokerage + GST on brokerage) plus about 0.237% of V (STT 0.15% + NSE 2 x 0.03553% + stamp 0.003% + GST on transaction charges).
- Illustration at P = 100 (V = INR 6,500): about INR 63. That is about 0.97 index points of premium, or about 0.38 bp of underlying notional. Per unit of delta exposure (ATM delta about 0.5) it is about 0.77 bp. The option bid-ask spread is extra and not measured here; it is likely the main cost.
- At P = 20 (V = INR 1,300): about INR 50, or about 3.8% of the premium paid. The flat brokerage dominates.
- If an ITM option is held to expiry, STT is 0.15% of intrinsic value instead of premium.

### Gaps
- No live or recent measured bid-ask for Nifty weekly ATM options, Bank Nifty, or Sensex futures and options. The all-in options cost cannot be stated without it.
- Exchange transaction-charge rates were taken from Zerodha's page, not the NSE/BSE circulars. NSE changed rates in Oct 2024 (flat-rate regime); the current figures should be cross-checked with the NSE circular.
- Some brokers offer zero brokerage on some products; not surveyed. Brokerage is a small part of the futures cost anyway.

## A3. Onshore routes to GER40 / UK100 / NAS100 exposure

### Takeaway
No onshore route to DAX/FTSE derivatives was found for resident individuals. GIFT City derivatives (including GIFT Nifty) are not open to residents under LRS. NSE IX Global Access (Feb 2026) offers US cash stocks and ETFs only, with no derivatives. NAS100 exposure is available only through unlevered ETFs or funds (e.g. Motilal Oswal Nasdaq 100 ETF, MON100), which have a history of trading at a premium to NAV. None of these suits leveraged intraday index trading.

### Cited Findings
- NSE IX Global Access (launched Feb 2026) lets resident Indians buy US-listed stocks and ETFs in USD under the LRS limit of USD 250,000 per financial year. Derivatives and crypto are not enabled. There is a plan to expand to about 30 overseas equity markets by FY27-end. — [Business Today, 2026-02-25](https://www.businesstoday.in/markets/stocks/story/nse-ix-to-offer-indian-investors-access-to-30-global-markets-in-3-6-months-md-ceo-v-balasubramaniam-517901-2026-02-25); [Moneylife](https://moneylife.in/article/nse-ix-opens-direct-us-stock-trading-for-indians-sparks-regulatory-debate/79796.html); [5paisa news](https://www.5paisa.com/news/nse-ix-launches-us-stock-access-under-global-access-platform)
- Residents cannot trade GIFT Nifty under LRS. Remitting abroad to trade IFSC-listed derivatives is not permitted. — [5paisa explainer (Dec 2025)](https://www.5paisa.com/blog/where-to-trade-gift-nifty-contracts)
- MON100: Value Research moved it from Buy to Hold because of a persistent "significant premium" to NAV (article date not shown). A TradingView snapshot showed a 0.73% premium, with holdings data as of 31 Aug 2025. A Motilal Oswal leaflet says that from 7 Sep 2026 the price-band reference for international ETFs changed to the T-1 closing price, and explains premium spikes (its worked example is the Nasdaq Q50 ETF). — [Value Research](https://www.valueresearchonline.com/stories/50842/we-move-motilal-oswal-nasdaq-100-etf-to-hold/); [TradingView MON100](https://www.tradingview.com/symbols/NSE-MON100/analysis); [Motilal Oswal leaflet, Sep 2026](https://www.motilaloswalmf.com/content/dam/motilal-mf/downloads/mf/leafletsbrochures/2026/sep/Understanding%20the%20spike%20in%20trading%20pricing%20of%20Int.%20ETF.pdf)
- The Motilal Oswal Nasdaq 100 FoF invests in MON100 units. — [FoF document](https://www.motilaloswalmf.com/CMS/assets/uploads/Documents/01ef8-motilal-oswal-nasdaq-100-fund-of-fund-1-.pdf)

### Inferences
- The premium to NAV on MON100 floats. A round trip can lose or gain several percent from premium changes alone, which is orders of magnitude above the 0.4 bp bar. It is a buy-and-hold instrument, not a CFD substitute.
- No DAX (GER40) or FTSE (UK100) ETF listed in India was found in this search.

### Gaps
- Current MON100 premium, expense ratio, and whether the FoF accepts fresh subscriptions (it has been capped in the past by the industry overseas-investment limit) were not confirmed for 2026.
- Whether RBI/IFSCA changed the LRS rules on IFSC derivatives for residents in 2026 was not checked against primary RBI text.

## B1. SEBI retail algorithmic trading framework (2025-2026)

### Takeaway
Fully in force since 1 Apr 2026. A self-built algo used only by the trader (or shared with family) needs no exchange registration if it stays at or below 10 orders per second per exchange segment. It must still run through the broker's registered API app, from a whitelisted static IP, with daily 2FA login. Market orders are converted to market-price-protection orders, and every order is tagged with an exchange algo ID (generic below the threshold).

### Cited Findings
- SEBI circular "Safer participation of retail investors in algorithmic trading", 4 Feb 2025. API access only via the broker. Algos above the exchange order-per-second threshold must be registered with the exchange and get a unique algo ID. Self-built algos below the threshold need no registration, and strategies may be shared only with family. White-box algos (disclosed logic) need one-time exchange registration; black-box providers need a SEBI Research Analyst licence plus reporting. — [Zerodha explainer, 2025-02-06](https://zerodha.com/z-connect/business-updates/explaining-the-latest-sebi-algo-trading-regulations)
- Timeline: originally 1 Aug 2025, moved to 1 Oct 2025 (circular of 29 Jul 2025). The SEBI circular of 30 Sep 2025 set a glide path (broker milestones 31 Oct 2025, 30 Nov 2025, mock trading by 5 Jan 2026) with full implementation from 1 Apr 2026. — [SEBI circular 30 Sep 2025](https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html); [Business Standard](https://www.business-standard.com/markets/news/sebi-extends-retail-algo-trading-framework-rollout-to-2026-125093000956_1.html); [Taxscan](https://www.taxscan.in/top-stories/sebi-extends-timeline-for-retail-algo-trading-framework-full-implementation-from-apr-1-2026-1433982)
- Threshold: 10 orders per second per exchange segment. Above that, the algo must be registered. Orders below the threshold carry a generic exchange-defined algo ID. The 10 OPS count reportedly includes modifications and cancellations in any rolling one-second window (forum commentary questions this). — [Kotak Neo](https://www.kotakneo.com/investing-guide/articles/retail-algo-trading-rules-nse-circular/); [Business Standard on NSE rules, May 2025](https://www.business-standard.com/markets/capital-market-news/nse-lays-down-new-ground-rules-for-retail-algo-trading-to-boost-safety-and-compliance-125050600690_1.html)
- Operational rules from 1 Apr 2026, as implemented by Fyers:
  - Orders are accepted only from a registered App ID mapped to a whitelisted static IP.
  - 2FA once per trading day; continuous refresh-token sessions are not supported.
  - Market orders are converted to MPP orders.
  - Up to 10 orders per second.
  - Third-party platforms must be empanelled and hosted within the broker's infrastructure.
  - Old API apps work in data-only mode.
  - [Fyers support](https://support.fyers.in/portal/en/kb/articles/what-are-the-new-sebi-rules-for-retail-algo-trading-from-april-01-2026)
- Kotak: one static IP required, and a backup IP is allowed. — [Kotak Neo static IP](https://www.kotakneo.com/platform/kotak-neo-trade-api/static-ip-details/)

### Inferences
- For an unattended system this means a static IP (a VPS or a static-IP broadband line) and a daily manual or 2FA login step. A 24/7 unattended token refresh is no longer allowed.
- The project's order rate (a few orders per hour) is far below 10 OPS, so no algo registration would be needed.

### Gaps
- The text of the NSE/BSE implementation circulars (exact OPS definition, per-segment counting, rules on family sharing of a static IP) was not fetched.
- An Angel One headline mentions a deadline extension "to August 1". This is the 2025 extension, not a 2026 one; no post-April-2026 relaxation was found.

## B2. Broker API availability and cost (2026)

### Takeaway
Order-placement APIs are free or cheap at most discount brokers. Zerodha's free Personal API excludes market data; INR 500/month per key adds live and historical data. Fyers and Angel One are reported free, including historical data. Upstox and Dhan figures are inconsistent across sources. Minute-bar depth claims (30 days to 1-2 years) come from secondary sources only.

### Cited Findings
- Zerodha Kite Connect: free Personal API (orders, positions, holdings, funds; no live or historical data) launched Apr 2025. The historical-data add-on fee (INR 2,000) was dropped from 8 Feb 2025. Current support page: the paid Kite Connect plan costs INR 500/month per API key and includes live and historical data. From Oct 2026, users who generate at least INR 2,000 of brokerage in a month get 500 developer credits (INR 500) toward the next month. — [Zerodha update, 24 Apr 2025](https://zerodha.com/z-connect/updates/free-personal-apis-from-kite-connect); [Zerodha support: API charges](https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/what-are-the-charges-for-kite-apis); [Kite forum](https://kite.trade/forum/discussion/14806/historical-data-is-now-free-with-base-kite-connect-subscription)
- Angel One SmartAPI: reported free, with flat INR 20 per executed order brokerage. One secondary source says historical data is limited to 30 days of minute data and 2 years of daily data. — [Angel One SmartAPI intro](https://www.angelone.in/knowledge-center/smartapi/detailed-introduction-to-smartapi); [Chittorgarh](https://www.chittorgarh.com/broker/angel-broking/api-for-algo-trading-review/14/)
- Fyers: API reported free, including historical data, with about 1-2 years of minute data per community posts. — [Stratzy comparison](https://stratzy.in/blog/cost-comparison-algo-trading-apis-india); [onetradejournal](https://onetradejournal.com/trading-apis/algo-trading-charges)
- Upstox: one comparison says about 1 year of minute data. Another reports INR 10 per executed API order until 31 Dec 2026 (per Upstox staff posts), but warns its price pages show older end dates. — [onetradejournal](https://onetradejournal.com/trading-apis/choosing-a-broker-api)
- Dhan: sources conflict on whether the API is free or about INR 500/month with data charges. — [multibagg](https://www.multibagg.ai/market-pulse/articles/dhan-api-alternatives-indian-brokers-cmpgarbdyhotqp40j24hrogv2)

### Inferences
- The API cost (at most about INR 500/month, about 1.3% of a INR 38k account per month) is small next to the STT drag per trade.

### Gaps
- ICICI Breeze pricing and data depth: not researched in this pass.
- Official rate limits (requests per second) and exact minute-history depth for each broker were not confirmed from official docs.
- Indian brokers keep 1-minute history only for live and recent contracts. Expired-contract minute history (needed to backtest futures and options) is generally not available from broker APIs. This was not verified here.

## B3. Tax treatment of F&O P&L (brief, factual)

### Takeaway
Exchange-traded F&O P&L is non-speculative business income. A tax audit is triggered above INR 1 crore of turnover, or INR 10 crore if cash receipts and payments are each at most 5%. The presumptive-scheme 6% rule can trigger an audit at lower turnover. The Income Tax Act 2025 renumbered the sections from 1 Apr 2026. Sources conflict on details.

### Cited Findings
- F&O on a recognised exchange is excluded from "speculative transaction" (old s.43(5), now s.66 under the Income Tax Act 2025, effective 1 Apr 2026), so it is non-speculative business income. The audit provision moves from old s.44AB to s.63. — [Upstox, ITA 2025 explainer](https://upstox.com/news/personal-finance/tax/income-tax-act-2025-f-and-o-taxation-turnover-calculation-loss-set-off-and-carry-forward-explained/article-200609/); [ClearTax](https://cleartax.in/s/fo-trader-return-filing)
- Audit threshold: INR 1 crore of turnover, raised to INR 10 crore if cash receipts and cash payments are each at most 5% of the total. Sources differ on whether F&O traders meet this automatically. Under the presumptive scheme (old 44AD, now s.58), declaring less than 6% profit with income above the exemption limit can trigger an audit. — [ClearTax](https://cleartax.in/s/fo-trader-return-filing); [carajput](https://carajput.com/blog/tax-audit-applicability-for-fo-traders-ay-2026-27/); [calcguru](https://calcguru.in/tax-audit-for-fno-trading/)
- F&O "turnover" for audit purposes is not contract notional. It is computed per ICAI guidance (sum of absolute trade-wise P&L, plus premium on options sold). Sources describe this differently. — [ClearTax](https://cleartax.in/s/tax-filing-security-traders)

### Inferences
- For an account of this size, turnover is far below INR 1 crore. The audit question then depends mainly on the presumptive-scheme / loss rules, which is a question for a chartered accountant.

### Gaps
- No CBDT or statute text was fetched. Loss carry-forward (8 years for non-speculative business losses) and set-off rules are not cited here.
- The tax treatment of offshore CFD P&L, for comparison, was out of scope.
