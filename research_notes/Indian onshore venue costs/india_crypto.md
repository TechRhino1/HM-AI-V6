# Onshore India crypto trading costs (BTC, ETH, SOL) vs offshore XM CFDs, small account (~INR 38-40k)

Research date: 2026-12-09. Many primary pages (exchange fee pages, the Income Tax Department's VDA PDF, DeFiLlama, Zee Biz) returned 403/404/402 to the fetch tool, so several figures come from search snippets or secondary sources. These are marked as such. Facts only; not tax or investment advice.

**Reference prices (CoinGecko simple-price API, last_updated 1796769376 = approx. 2026-12-08 22:36 UTC)** — [CoinGecko API](https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana,tether&vs_currencies=usd,inr&include_last_updated_at=true)
- BTC $47,556 / INR 44,03,367; ETH $1,435.86 / INR 1,32,953; SOL $59.91 / INR 5,547; USDT INR 92.54.
- Implied USD/INR = 4,403,367 / 47,556 = **92.59**. Account INR 38-40k ≈ $410-432 at that rate (the brief's ≈$458 implies a lower INR rate, about 83-87).

**Offshore baseline in bp at those prices (computed):**
| Coin | XM round turn ($/coin) | bp of notional | Swap 16%/32% per yr, per night |
|---|---|---|---|
| BTC | 15-22.50 | 3.2-4.7 bp | 16%/365 = 4.4 bp/night |
| ETH | 1.90-3.45 | 13.2-24.0 bp | 4.4 bp/night |
| SOL | 0.32-0.45 | 53.4-75.1 bp | 32%/365 = 8.8 bp/night |

## 1. Which exchanges are FIU-IND registered and operating in 2026, and which have APIs?

### Takeaway
About 50-54 VDA service providers were registered with FIU-IND by late 2025 to March 2026, but FIU-IND publishes no list. Named onshore venues (CoinDCX, WazirX, Delta Exchange India, Pi42, CoinSwitch) are operating. WazirX restarted on 24 Oct 2025 after its 2024 hack.

### Cited Findings
- A Lok Sabha answer, as reported by CryptoSlate, put the number of VDA SPs registered with FIU-IND as reporting entities at **54 as of 9 Mar 2026**. The same profile says FIU-IND does not publish the registered list. — [CryptoSlate PMLA profile](https://cryptoslate.com/crypto-laws/india-pmla-vda-service-provider-aml-cft-regime/)
- A government statement (Oct 2025) gave **50** registered VDA SPs — [PIB](https://pib.gov.in/PressReleasePage.aspx?PRID=2173758). An FIU annual report figure of 49 (45 onshore, 4 offshore) is also reported — [Yahoo Finance](https://finance.yahoo.com/news/crypto-oversight-strengthens-india-49-130745613.html). Earlier, a government answer named CoinDCX and WazirX among 28 registered VDA SPs — [Inc42](https://inc42.com/buzz/coindcx-wazirx-28-vda-service-providers-registered-fiu-govt).
- **WazirX:** the Singapore High Court approved the Zettai scheme of arrangement on 13 Oct 2025. Trading restarted in phases from **24 Oct 2025**, first with selected crypto-crypto pairs and USDT/INR, with zero fees for 30 days. BitGo is the custodian. — [Business Standard](https://www.business-standard.com/markets/cryptocurrency/wazirx-to-resume-operations-in-india-on-oct-24-here-s-all-you-need-to-know-125102300424_1.html); [Cointelegraph](https://cointelegraph.com/news/wazirx-restart-zero-fee-trading-after-hack). Recovery tokens were distributed on 8 Jan 2026. WazirX says it launched INR-margined futures on **13 May 2026** and that monthly futures volume rose about 243% from July to September 2026 (company-reported). — [Outlook Money](https://www.outlookmoney.com/invest/wazirx-sees-increase-in-trading-activity-after-restart-monthly-futures-volume-up-243-per-cent)
- Delta Exchange India offers INR-settled crypto futures and options, sold to residents with small lot sizes. — [Outlook Business](https://www.outlookbusiness.com/spotlight/news-wire/how-delta-exchange-india-makes-crypto-trading-simple-and-affordable); [Bitcoinist PR](https://bitcoinist.com/making-crypto-fo-trading-accessible-delta-exchanges-small-lot-sizes/)
- Pi42 is an INR perpetual-futures exchange founded by ex-ZebPay CEO Avinash Shekhar and WazirX's Nischal Shetty. It also offers USDT markets with INR margin. — [Inc42](https://inc42.com/buzz/ex-zebpay-ceo-avinash-shekhar-wazirxs-nischal-shetty-launch-crypto-future-trading-platform/); [Pi42 blog](https://pi42.com/blog/introducing-crypto-usdt-markets-with-inr-margins)

### Inferences
- Registration status for any single venue has to be checked against parliamentary annexures or the exchange's own disclosure, because FIU-IND publishes no list.

### Gaps
- I could not confirm the 2026 status or registration of Mudrex, ZebPay, Giottus or Bitbns from a dated source.
- I could not verify API availability or rate limits for any venue (the fee and API pages were blocked). From background knowledge, not verified in this session: CoinDCX, Delta Exchange India and Pi42 publish public REST/WebSocket APIs, and CoinSwitch PRO offers an API. Confirm before relying on this.

## 2. Spot fees, GST, spreads, INR deposit and withdrawal costs

### Takeaway
Onshore spot fees run about 0.1-0.5% per side before 18% GST on the fee. That is roughly **24-118 bp per round trip in fees alone**, before spread and the 1% TDS. This is far above XM's BTC cost (3-5 bp) and comparable to or above its SOL cost (53-75 bp).

### Cited Findings
- CoinDCX's own blog gives spot fees of **0.1% maker and 0.15% taker**, plus a 0.001% liquidity fee on orders priced at least 1% from best bid or ask (undated). — [CoinDCX blog](https://coindcx.com/blog/cryptocurrency/maker-and-taker-fee-for-crypto-traders-explained/)
- The CoinDCX VIP page notes that **18% GST on fees** applies and shows tier rates including 0.50% at entry and 0.17% at VIP (the table was hard to parse in the snippet). — [CoinDCX VIP](https://coindcx.com/vip/)
- DeFiLlama, data as of Oct 2026, lists CoinDCX spot at **0.50% maker and taker** — [DeFiLlama](https://defillama.com/exchange/coindcx/information). TradersUnion lists 0.2%/0.2% — [TradersUnion](https://tradersunion.com/brokers/crypto/view/coindcx/fees/). These sources conflict, and the live fee page could not be fetched.
- CoinSwitch's "Spot Trading Fees 2026" page (7 Jul 2026) names fee categories (maker/taker, INR deposit, fiat and crypto withdrawal) but gives no figures. — [CoinSwitch](https://coinswitch.co/switch/crypto/coinswitch-spot-trading-fees-2026/)

### Inferences (computed from the cited rates)
- Fees per round trip (two sides, each fee × 1.18 GST):
  - CoinDCX at 0.10% maker: 2 × 0.118% = **23.6 bp**
  - CoinDCX at 0.15% taker: 2 × 0.177% = **35.4 bp**
  - CoinDCX at 0.50% (entry tier per DeFiLlama): 2 × 0.59% = **118 bp**
- Adding the 1% TDS on each sell (see section 4) gives **124-218 bp of cash outflow per spot round trip**, of which 100 bp is a recoverable tax credit.

### Gaps
- No dated BTC/INR or BTC/USDT bid-ask spread or order-book depth data was found for any Indian venue.
- INR deposit and withdrawal fees per venue were not found (the pages were blocked or gave no numbers).

## 3. Onshore futures and perpetuals: fees, leverage, funding, lot sizes, legal status

### Takeaway
Onshore futures are much cheaper than spot. Delta India charges 0.02% maker and 0.05% taker plus 18% GST, which is about **4.7-11.8 bp per round trip** before spread, and lot sizes are small enough for an INR 38k account. Commentators say exchanges do not apply the 1% TDS to futures. Funding rates and official contract specs were not verified.

### Cited Findings
- **Delta Exchange India futures:** **0.02% maker and 0.05% taker**, plus 18% GST, charged on notional. This comes from a 2026 review and a guide citing an April 2026 rate card, both third-party. — [CoinSwitch comparison](https://coinswitch.co/switch/uncategorized/coinswitch-pro-vs-delta-exchange-india/); [Delta help article (title only)](https://deltaexchange.freshdesk.com/support/solutions/articles/80001140285-fees-on-options-and-futures-trading)
- **Delta India lot size, conflicting sources:** a Delta-linked explainer gives 1 BTC contract = 0.001 BTC. Marketing material gives minimums of "INR 5,000 for BTC, INR 2,500 for ETH", and other material gives "BTC from INR 1,000, ETH from INR 800". — [Bitcoinist PR](https://bitcoinist.com/making-crypto-fo-trading-accessible-delta-exchanges-small-lot-sizes/); [Outlook Business](https://www.outlookbusiness.com/spotlight/news-wire/how-delta-exchange-india-makes-crypto-trading-simple-and-affordable)
- **Pi42:** the fee-structure page snippet shows **0.0127% maker and 0.0169% taker**. Its blog gives 0.02%/0.05% (VIP 0, INR market) and 0.045%/0.08% as "beginner" figures, and a 2024 help article gives 0.02%/0.06%. GST at 18% applies on top in every case. Temporary 0% maker promotions have run on INR pairs. — [Pi42 fee structure](https://pi42.com/fee-structure); [Pi42 blog](https://pi42.com/blog/fee-structure/); [Pi42 zero-fee INR pairs](https://pi42.com/blog/zero-fees-on-inr-pairs)
- **WazirX** has offered INR-margined futures since 13 May 2026 — [Outlook Money](https://www.outlookmoney.com/invest/wazirx-sees-increase-in-trading-activity-after-restart-monthly-futures-volume-up-243-per-cent)
- **CoinDCX** runs a futures product (fees not retrieved) — [CoinDCX futures](https://coindcx.com/blog/announcements/coindcx-futures-a-step-towards-smarter-more-affordable-trading/)
- **Legal status:** no specific law bans residents from trading crypto derivatives on FIU-registered onshore venues. Tax treatment is unsettled (see section 4).

### Inferences (computed)
- Delta India at maker 0.02% × 1.18 × 2 = **4.7 bp RT**; at taker 0.05% × 1.18 × 2 = **11.8 bp RT**.
- Pi42 at its page's 0.0127%/0.0169% gives 3.0-4.0 bp RT. At 0.02%/0.05% it is the same as Delta (4.7-11.8 bp).
- Compared with XM: onshore futures fees beat XM for SOL (53-75 bp) and ETH (13-24 bp) by a wide margin. For BTC they are roughly equal to XM's 3.2-4.7 bp (maker) or worse (taker). Onshore spread was not measured, so these are fee-only.
- Lot sizing: a 0.001 BTC contract is about $47.6 or INR 4,400 at today's price, so a 38-40k account can hold about 9 lots at 1x. Leverage is available but was not verified.
- Funding replaces the CFD swap. It is not a fixed 16-32%/yr; it floats and can be paid or received.

### Gaps
- Funding rate history for Delta India, Pi42 and CoinDCX perps was not found.
- Official contract specs (SOL lot size, tick size) and maximum leverage were not verified on any venue spec page.
- Mudrex and CoinSwitch futures fees were not found.

## 4. Tax frictions: 1% TDS, 30% flat tax, no loss set-off, futures treatment, TDS drag

### Takeaway
For spot trades, a 1% TDS is withheld on every sell (100 bp of notional per round trip). It is credited against tax but locks capital until the return is filed. Gains are taxed at 30% plus cess with no loss set-off. From 1 Apr 2026 the same regime continues under the Income-tax Act, 2025. Onshore INR-settled futures are argued, but not officially confirmed, to fall outside VDA rules: no TDS and business-income treatment.

### Cited Findings
- The Income Tax Department says **1% TDS under Section 194S** applies on payment to a resident for the transfer of a VDA, and payments to non-residents fall under s.195. — [Income Tax Dept](https://www.incometaxindia.gov.in/w/tds-on-payment-for-the-transfer-of-virtual-digital-assets-vdas-)
- **Thresholds (1961 Act):** Rs 50,000 per FY for specified persons (individuals or HUFs with no business income, or turnover ≤ Rs 1 crore / receipts ≤ Rs 50 lakh), Rs 10,000 for others. TDS is a credit, not a final tax. The tax is 30% under s.115BBH plus surcharge and 4% cess. Only cost of acquisition is deductible, VDA losses cannot be set off against other income or carried forward, and the article advises against netting a loss on one coin against a gain on another. (Updated 14 Mar 2026.) — [CAclubindia](https://www.caclubindia.com/articles/taxation-of-cryptocurrency-trading-in-india-current-law-and-postbudget-2026-position-54895.asp)
- **Income-tax Act, 2025 (effective 1 Apr 2026):** a tax guide says VDA TDS moves to **s.393(1), Table S.No. 8(vi)**, replacing s.194S, and the 30% VDA tax continues. CryptoSlate says the earlier of credit or payment decides which Act applies: up to 31 Mar 2026 the 1961 Act, after that the 2025 Act. On thresholds, one source says they are unchanged and another says the thresholds were proposed for removal; this was not resolved. — [CryptoSlate tax profile](https://cryptoslate.com/crypto-laws/india-income-tax-act-vda-tax-tds-regime/); [TaxGuru](https://taxguru.in/income-tax/vda-tax-income-tax-act-2025-cross-border-gaps-carf.html)
- Budget 2026 proposes reporting penalties on crypto reporting entities under s.446/509(1) of the 2025 Act (Rs 200/day; Rs 50,000), from 1 Apr 2026. — [CAclubindia](https://www.caclubindia.com/articles/taxation-of-cryptocurrency-trading-in-india-current-law-and-postbudget-2026-position-54895.asp)
- **Futures treatment:** commentators say perpetual futures involve only exchanges of margin, with no "transfer" of a VDA, so s.115BBH would not apply and gains would be business income, possibly speculative, at slab rates. They also say exchanges generally do not deduct the 1% TDS on futures. No CBDT circular addresses this. — [BDO India (2024)](https://www.bdo.in/en-gb/news/2024/budget-2024-why-crypto-f-o-investors-are-happy-no-stt,-no-tds,-no-30-tax); [Mondaq](https://www.mondaq.com/india/fin-tech/1597288/taxing-cryptocurrencies-in-india)
- KoinX (24 Jun 2026, updated 26 Nov 2026) separates the cases. INR-settled futures (Delta India) are more likely business income with loss set-off; one trader reports Delta told him they attract neither the 30% VDA tax nor the 1% TDS (anecdote, not Delta documentation). USDT-settled perps are more likely under s.115BBH because USDT is itself a VDA. — [KoinX](https://www.koinx.com/in/crypto-tax-stories/crypto-futures-traders-in-india-are-filing-taxes-under-two-different-systems)

### Inferences (computed)
- **TDS drag per spot round trip** = 1% of sell value = **100 bp of notional**. It is not lost, but it is withheld until refunded after the ITR, which typically means months.
- **Compounding for a fully reinvested account:** if each round trip redeploys the remaining cash, deployable capital after N sells is 0.99^N.
  - 20 round trips: about 82% of capital remains deployable (18% locked in TDS).
  - 69 round trips: about 50% locked.
  - 250 round trips: about 92% locked.
  - On a 38-40k account, the Rs 50,000 aggregate-consideration threshold is passed within about two round trips, so TDS applies to almost all trades.
- **30% tax with no loss set-off on spot:** if losing trades cannot offset winning ones (the conservative reading above), tax ≈ 31.2% (30% + 4% cess) of gross winning-trade profits. That acts as a large friction on any high-turnover, low-win-size strategy. Even a strategy that is net-zero before tax pays tax.
- **For futures on the business-income reading:** no TDS, losses can be set off, slab-rate tax. Only exchange fees, GST, spread and funding remain as frictions. This treatment is unconfirmed.

### Gaps
- No official CBDT circular on crypto futures was found.
- The 2025 Act TDS threshold question (kept or removed) was not settled from a primary source; the Income Tax Department PDF returned 403.

## 5. FIU blocking of offshore exchanges (brief)

### Takeaway
FIU-IND has issued three rounds of PMLA s.13 notices against unregistered offshore platforms, with URL and app blocking requested from MeitY: 9 platforms in Dec 2023, 25 in Oct 2025, and 15 in Sep 2026.

### Cited Findings
- **28 Dec 2023:** notices to 9 offshore exchanges (Binance, Kraken, KuCoin, Huobi, Bittrex, MEXC, Gate.io, Bitstamp, Bitfinex), with MeitY asked to block their URLs. — [Business Standard](https://www.business-standard.com/economy/news/finmin-sends-notices-to-offshore-crypto-exchanges-asks-meity-to-block-them-123122801230_1.html); [TechCrunch](https://techcrunch.com/2023/12/28/india-government-agency-seeks-to-block-binance-and-kraken)
- **Oct 2025:** notices to 25 offshore platforms for PMLA non-compliance. — [Business Standard](https://www.business-standard.com/finance/news/fiu-notices-offshore-crypto-platforms-pmla-non-compliance-125100101180_1.html); [Outlook Business](https://www.outlookbusiness.com/news/govt-issues-notices-to-25-offshore-crypto-assets-cos-for-non-compliance-of-money-laundering-law)
- **Sep 2026:** notices to 15 platforms, including Weex, BloFin, WOO X and WhiteBIT, with takedown of apps and URLs sought. Blocking had not been confirmed as of 9 Sep 2026. — [News On AIR](https://newsonair.gov.in/fiu-ind-cracks-down-on-15-vda-service-providers-over-pmla-non-compliance/); [YourStory](https://yourstory.com/2026/09/india-orders-takedown-15-offshore-crypto-platforms-aml-non-compliance); [crypto.news](https://crypto.news/india-targets-weex-blofin-woo-x-and-12-other-crypto-platforms/)
- Platforms serving Indian users must register with FIU-IND whether or not they have a presence in India. — [CryptoSlate FIU guidelines profile](https://cryptoslate.com/crypto-laws/india-fiu-ind-aml-cft-guidelines-vda-service-providers/)

### Inferences
- The FIU actions target VDA exchanges. Whether XM's crypto CFDs fall within them was not established by any source found.

### Gaps
- No primary FIU-IND order text was retrieved. Whether the Sep 2026 blocks were carried out is unconfirmed.
