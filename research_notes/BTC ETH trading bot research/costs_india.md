# Cost and access constraints for a BTCUSD/ETHUSD bot from India (~USD 468 account)

Compiled 2026-12-10. "bps" = basis points of notional (1 bp = 0.01%). Round trip (RT) = open + close.

## 1. XM MT5 crypto CFDs (BTCUSD#, ETHUSD#): spread, swap, lots, leverage, hours

### Takeaway
On the user's own XM MT5 terminal (server XMGlobal-MT5 5, **demo** account), BTCUSD# costs about 2.5 bps per round trip in spread with no commission. ETHUSD# costs about 11 bps. Swaps are charged every calendar night: about 3.6 bps per night long and 2.4 bps short, which is roughly 13% (long) and 9% (short) a year. BTC's minimum lot is worth about the whole $468 account.

### Cited Findings
All figures below were queried read-only on 2026-12-10, around 20:23 UTC, through the MetaTrader5 Python API from the local XM terminal (`symbol_info`, `symbol_info_tick`, `order_calc_margin`, `copy_rates_range` M5 for 2026-11-10 to 2026-12-10). Source: the local XM MT5 terminal, demo account (trade_mode 0), symbol path `Cryptocurrencies\Ultra Low\`. There is no web URL. This is primary broker data.

| Item | BTCUSD# | ETHUSD# |
|---|---|---|
| Price (bid/ask at snapshot) | 47,684.35 / 47,699.35 | 1,472.12 / 1,474.02 |
| Spread at snapshot | $15.00 = **3.15 bps** | $1.90 = **12.9 bps** |
| Spread, 30-day M5 bars, p10 / median / p90 | 2.18 / **2.49** / 3.16 bps | 9.83 / **11.28** / 13.17 bps |
| Weekday vs weekend median spread | 2.48 vs 2.52 bps | 11.2 vs 11.5 bps |
| Spread by UTC hour (median) | flat 2.5 bps at every hour | flat 11.2-11.3 bps at every hour |
| Commission | none observed (the "Ultra Low" `#` symbols are spread-only) | same |
| Contract size | 1 coin per lot | 1 coin per lot |
| Min lot / step / max lot | 0.01 / 0.01 / 80 | 0.02 / 0.01 / 1,180 |
| Min-lot notional | ~$477 | ~$29.5 |
| Margin for min lot (demo, account leverage 1:1000) | $0.48 (implied 1:1000) | $0.03 (implied ~1:1000) |
| Swap mode | 1 (points) | 1 (points) |
| Swap long, per lot per night | -1,729.15 pts = **-$17.29** = **-3.63 bps/night** | -52.95 pts = **-$0.53** = **-3.59 bps/night** |
| Swap short, per lot per night | -1,152.77 pts = **-$11.53** = **-2.42 bps/night** | -35.30 pts = **-$0.353** = **-2.40 bps/night** |
| Swap annualised (x365) | long ~13.2%, short ~8.8% | long ~13.1%, short ~8.8% |
| `swap_rollover3days` | 7 (outside the 0-6 weekday range, so no triple-swap weekday is set) | 7 |
| Trading days | 24/7: 8,616 M5 bars in 30 days (24/7 maximum is 8,640), 2,280 of them on weekends | same |

- In the 30-day data, ETH's spread in bps is about 4.5 times BTC's.
- The non-USD crosses are wider. At the snapshot: BTCEUR# 26 bps, BTCGBP# 47 bps, ETHEUR# 66 bps, ETHGBP# 92 bps, ETHBTC# 32 bps, BTCJPY# 5.8 bps. Same local terminal source.
- Third-party searches found **no XM-published BTCUSD swap or spread figure**. One review lists XM's BTC/USD spread as "N/A" for its regulated entities, which suggests the crypto CFDs are offered only through the offshore XM Global entity — [BrokerAnalysis](https://brokeranalysis.com/broker-review/xm/btcusd-spread/). XM's own crypto page (xm.com/cryptocurrencies) could not be fetched (decompression error).
- Retail crypto-CFD brokers generally charge financing on weekends too and do not defer it — [FXNX](https://fxnx.com/en/blog/btcusd-cfd-contract-specs-lot-size-margin-weekend-swap).

### Inferences
- Swap mode 1 means the swap is in points. Dollar value = points x point (0.01) x contract size (1), so BTC long = $17.29 per 1 BTC per night. Dividing by the mid price gives the bps above.
- The 7-days-a-week trading and the rollover3days value of 7 together suggest a swap is charged every night, Saturday and Sunday included, with no single triple day. A 7-calendar-day hold therefore pays 7 swaps. This is inferred from the terminal fields, not confirmed by an XM document.
- The M5 `spread` field in MT5 bar history is usually the spread recorded at bar formation, and it can understate the spread seen intraday. The live snapshot (3.15 bps BTC, 12.9 bps ETH) sits at or above the 30-day p90, so a realistic planning figure is **~3 bps for BTC and ~12-13 bps for ETH**, before slippage.
- With $468 equity, one 0.01 BTC lot (~$477) is already ~1.0x notional leverage, and position size can only step in units of ~$477. ETH's $29.5 minimum gives much finer sizing.

### Gaps
- All XM figures come from the **demo** server. Live-account swaps, spreads and crypto leverage caps may differ: XM's offshore entity is commonly reported to cap crypto leverage well below the account leverage. No XM document was retrieved to confirm the live crypto leverage.
- The session-hours API (`symbol_info_session_trade`) is not in the installed MetaTrader5 package version. Weekend trading is inferred from bar counts.
- No history of swap changes was found, and brokers can change swap rates at any time.

## 2. Crypto exchange fees and funding (global and Indian venues)

### Takeaway
Base-tier perpetual futures fees are about **2 bps maker / 5 bps taker per side** on Binance, CoinDCX and Delta Exchange India. Delta adds 18% GST, giving about 2.36 / 5.9 bps. A taker round trip costs about 10-12 bps, which beats XM ETH (~12 bps) only slightly and loses to XM BTC (~3 bps). Perpetuals carry funding instead of swap. The baseline rate of 0.01% per 8h (~3 bps/day, ~11%/yr) is close to XM's long swap, but funding changes sign and the short side can receive it.

### Cited Findings
- **Binance USDⓈ-M futures:** example base rates 0.02% maker / 0.05% taker, which fall with VIP level — [Binance Fee Structure FAQ](https://www.binance.com/support/faq/360033544231). Funding is settled every 8h at 00:00, 08:00 and 16:00 UTC. BTCUSDT funding is capped at +/-0.3% per interval, and the interval can shorten to 1h after a cap or floor hit — [Binance funding FAQ](https://www.binance.com/en/support/faq/360033525031), [Binance announcement 2025-05-02](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc).
- **Typical funding magnitude:** the BitMEX BTC perpetual funding rate printed exactly 0.01% (the baseline) for 78.19% of Q3 2025 — [Coincub](https://coincub.com/blog/perpetual-futures-funding-rates-78-of-a-quarter-at-0-01/). At 3 settlements a day, 0.01% per 8h is about 3 bps/day and ~10.95%/yr (own arithmetic).
- **Delta Exchange India futures:** most sources give 0.02% maker / 0.05% taker, plus 18% GST on fees (0.05% becomes ~0.059%). Taker fees also apply at expiry settlement. A Tribune partner piece says the rates were cut from 0.030%/0.058% to 0.020%/0.050% effective 1 Oct 2026; this is unconfirmed elsewhere — [Tribune India partner content](https://www.tribuneindia.com/partner-exclusives/suncrypto-updates-fees-for-inr-and-usdt-crypto-futures-contracts/), [Delta help: fee calculation](https://deltaexchangeindia.freshdesk.com/support/solutions/articles/80001177869-how-is-the-trading-fee-calculated-on-delta-exchange-), [Delta blog](https://www.delta.exchange/blog/how-to-minimize-your-crypto-trading-fees-and-keep-more-profit). Options fees conflict between sources (0.01% vs 0.03% of notional, capped).
- **CoinDCX futures:** the VIP page lists USDT-M futures at 0.02% / 0.05% at entry tier — [CoinDCX VIP](https://coindcx.com/vip/). An older CoinDCX blog and a third-party site give 0.025% / 0.075% — [CoinDCX blog](https://coindcx.com/blog/crypto-futures-trading/how-much-it-cost-to-trade-in-crypto-futures/), [ZeeBiz comparison 2026](https://www.zeebiz.com/branded/report-crypto-exchange-futures-fees-comparison-2026-396633). It is unconfirmed which schedule is current.
- **Mudrex perpetuals:** 0.03%-0.05% per side, tier-based; Tier 0 (< $500K volume) is 0.05%. Page last modified 2025-12-13 — [Mudrex support](https://mudrex653095807156433837.freshdesk.com/support/solutions/articles/1060000084321-what-are-the-fees-associated-with-trading-perpetual-contracts-on-mudrex-). Mudrex has launched INR-margined crypto futures — [PR Newswire](https://www.prnewswire.com/in/news-releases/mudrex-rolls-out-inr-margined-crypto-futures-simplifying-digital-assets-for-indian-traders-302710972.html).
- **WazirX:** resumed trading on 24 Oct 2025 (full functionality by 27 Oct) after the July 2024 hack (~$230-235M), with 30 days of zero fees after relaunch. The Singapore court approved the scheme on 13 Oct 2025 — [The Block](https://www.theblock.co/news/macro/2025-10-23-wazirx-resume-trading-friday-375835), [Business Standard](https://www.business-standard.com/markets/cryptocurrency/wazirx-to-resume-operations-in-india-on-oct-24-here-s-all-you-need-to-know-125102300424_1.html).

### Inferences
Per-side fees are 2 bps maker and 5 bps taker everywhere except Mudrex (3-5 bps taker, no maker figure) and Delta incl. GST (2.36 / 5.9 bps):

| Venue | Taker RT | Maker RT | Overnight carry |
|---|---|---|---|
| Binance | 10 bps | 4 bps | funding, ~3 bps/day at baseline |
| Delta India | 11.8 bps | 4.7 bps | funding |
| CoinDCX | 10 bps (15 on the older schedule) | 4 bps | funding |
| Mudrex | 6-10 bps | n/a | funding |
| XM BTCUSD# | ~2.5-3.2 bps | n/a | swap, 3.6 bps long / 2.4 bps short per night |
| XM ETHUSD# | ~11-13 bps | n/a | swap, same as BTC |

- For BTC, XM's spread-only cost is the cheapest *entry/exit* of all venues found, about a third of an exchange taker round trip. For ETH, XM costs about the same as an exchange taker round trip and roughly 3x a maker-maker round trip.
- For holding, XM's long swap (3.6 bps/night) is about the same as baseline perp funding (3 bps/day). XM, though, charges both sides, while perp shorts usually *receive* funding at baseline. Multi-day shorts are therefore structurally cheaper on perps.

### Gaps
- Spot taker/maker fees for Binance, CoinDCX, WazirX and Mudrex were not retrieved, so no sourced spot figure is given.
- No sourced 2025-2026 average funding rate exists for Binance BTC/ETH. Only the BitMEX Q3 2025 baseline-frequency statistic was found.
- Order-book depth and slippage for a ~$470 order were not measured, though they are likely negligible at this size on major venues.

## 3. Indian regulation for residents

### Takeaway
Gains from VDA transfers are taxed at a flat 30% plus surcharge and 4% cess, with no deductions except cost of acquisition and no loss set-off. A 1% TDS applies to VDA transfers. From 1 Apr 2026 it sits under s.393 of the Income-tax Act 2025. XM is on the RBI Alert List of unauthorised forex/ETP entities. RBI says LRS cannot be used to remit for online forex trading or for margin to overseas counterparties. Tax treatment of crypto *futures* is unsettled.

### Cited Findings
- **s.115BBH:** VDA transfer income is taxed at 30% (+ surcharge + 4% cess). Only cost of acquisition is deductible, and losses cannot be set off, including one VDA's loss against another's gain — [Income Tax Dept s.115BBH](https://www.incometaxindia.gov.in/w/section-115bbh-5), [Taxmann](https://www.taxmann.com/post/blog/opinion-all-about-section-115bbh-taxation-of-virtual-digital-assets/), [ITD VDA taxation PDF (2026-01-06)](https://www.incometaxindia.gov.in/documents/20117/42998/Taxation-of-Virtual-Digital-Asset-VDA_2026-01-06_06-43-57_cfe04a_en.pdf/153706c8-7b5c-77d4-fc56-624c50ece1b0).
- **s.194S TDS:** 1% on consideration for VDA transfers to a resident. Thresholds are Rs 50,000/yr for specified persons and Rs 10,000/yr for others — [ITD 194S](https://www.incometaxindia.gov.in/w/tds-on-payment-for-the-transfer-of-virtual-digital-assets-vdas-). From 1 Apr 2026 it moves to s.393(1) (Table S. No. 8(vi)) of the Income-tax Act 2025 with the same rate and thresholds — [CryptoSlate law profile](https://cryptoslate.com/crypto-laws/india-income-tax-act-vda-tax-tds-regime/). A Budget 2026 proposal would set a Rs 200/day penalty for not furnishing crypto-asset transaction statements; it is a proposal, not confirmed as enacted — same source.
- **Crypto futures tax is unsettled.** The government has not explicitly clarified how crypto futures are treated under 115BBH — [Mudrex Learn](https://mudrex.com/learn/crypto-tax-on-futures-trading-india/).
  - One view is that INR-settled futures (e.g. Delta India) fall outside 115BBH and TDS and are treated as business income with loss set-off — [KoinX](https://www.koinx.com/in/crypto-tax-stories/crypto-futures-traders-in-india-are-filing-taxes-under-two-different-systems), [BDO India 2024](https://www.bdo.in/en-gb/news/2024/budget-2024-why-crypto-f-o-investors-are-happy-no-stt,-no-tds,-no-30-tax).
  - Others say perpetuals attract 115BBH and 194S — [Mudrex](https://mudrex.com/learn/crypto-tax-on-futures-trading-india/), [Tax2Win](https://tax2win.in/guide/crypto-derivatives).
- **FIU-IND registration:** since March 2023, all VDA service providers serving India, offshore ones included, must register with FIU-IND under PMLA — [TechCrunch 2025-10-02](https://techcrunch.com/2025/10/02/india-cracks-down-on-25-crypto-exchanges-including-bingx-lbank-coinw-over-compliance-failures/).
  - *Binance:* fined Rs 18.82 cr (~$2.25M) in June 2024, after a Dec 2023 show-cause notice and URL blocking in Jan 2024. Registration completed by Aug 2024 — [The Block](https://www.theblock.co/amp/post/300984/binance-ordered-to-pay-2-25-million-fine-by-indias-financial-watchdog), [Decrypt](https://decrypt.co/244850/binance-registers-with-indias-fiu-after-paying-2-25-million-fine).
  - *KuCoin:* registered after a Rs 34.5 lakh penalty — [Entrepreneur India](https://www.entrepreneur.com/en-in/news-and-trends/binance-to-pay-inr-1882-crore-fine-to-restart-india/475880).
  - *Bybit:* FIU order of 31 Jan 2025 imposed Rs 9.27 cr (~$1.06M) — [FIU order](https://fiuindia.gov.in/pdfs/judgements/Bybit_Order_15_2024.pdf), [Inc42](https://inc42.com/buzz/fiu-slaps-inr-9-3-cr-penalty-on-crypto-platform-bybit). Bybit announced its FIU registration on 6 Feb 2025 — [Bybit press](https://www.bybit.com/en/press/post/bybit-registers-with-fiu-ind-and-commits-to-the-indian-markets-blt14d9bda6a4701245). Cointelegraph later said a spokesperson retracted the registration/settlement information, so the status is unclear — [Cointelegraph](https://cointelegraph.com/news/bybit-registers-with-india-s-fiu-settles-for-monetary-fine).
  - *1 Oct 2025:* notices to 25 offshore VDASPs (BingX, LBank, CoinW, ProBit, BTCC, AscendEX, Zoomex, CEX.IO, Poloniex, others), with takedown of apps and URLs — [Business Standard](https://www.business-standard.com/finance/news/fiu-notices-offshore-crypto-platforms-pmla-non-compliance-125100101180_1.html), [PIB](https://pib.gov.in/PressReleasePage.aspx?PRID=2173758).
  - *Sep 2026:* a further round of notices and takedowns against 15 platforms — [The Block 2026-09-09](https://www.theblock.co/news/regulation/2026-09-09-india-seeks-takedowns-of-15-crypto-platforms-over-aml-compliance-413975).
- **RBI Alert List:**
  - XM (xm.com) appears on the RBI Alert List of entities neither authorised to deal in forex under FEMA nor to operate forex ETPs (list version Nov 2023). OctaFX also appears — [RBI alert list page](https://website.rbi.org.in/web/rbi/alert-list), [RBI Bs_viewcontent 4235](https://rbi.org.in/scripts/bs_viewcontent.aspx?Id=4235), [Gulf News](https://gulfnews.com/business/banking/etoro-forexcom-among-95-unauthorised-forex-platforms-in-india-flagged-by-rbi-1.500352489).
  - On 19 Nov 2025 RBI added 7 entries, taking the list to 95 — [RBI press release](https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=61646).
  - The list is not exhaustive; absence from it does not mean an entity is authorised — same RBI source.
- **LRS / FEMA:**
  - Residents cannot remit under LRS for online forex trading — [RBI Forex FAQ](https://www.rbi.org.in/scripts/FS_FAQs.aspx?Id=146).
  - The LRS scheme excludes remittances for margins or margin calls to overseas exchanges or counterparties — same RBI FAQ.
  - Using unauthorised platforms exposes residents to penal action under FEMA — [RBI forex transactions doc](https://website.rbi.org.in/documents/d/rbi/foreign-exchange-forex-transactions).

### Inferences
- An XM CFD account funded from India is a forex/margin product with an entity on the RBI Alert List, and RBI says LRS cannot fund margin trading abroad. The regulatory exposure sits with the resident. This is a statement of RBI's published position, not legal advice. (Consistent with the project memory note that XM and most MT5 alternatives are on the Alert List.)
- Under 115BBH, losses are ignored and each profitable VDA transfer is taxed. A bot taxed this way pays 30% of *gross winning trades*, not of net P&L. A strategy with gross wins W and losses L keeps W x 0.7 - L, so the net-positive condition is W > L / 0.7 ≈ 1.43 L. If 115BBH applies, the break-even win/loss ratio needs about 43% more winners in rupee terms.
- 1% TDS on each spot sale (above thresholds) locks up cash that can be claimed back only through the tax return. For a high-turnover spot bot that is a large liquidity drag: 100 bps of notional per sell, creditable but not usable until refund.
- FIU-registered domestic perp venues (Delta India, CoinDCX, Mudrex) avoid the FIU blocking risk. Whether their INR-settled perps escape 115BBH is still interpretive.

### Gaps
- No official CBDT circular on crypto futures or perps taxation was found.
- Tax treatment of XM crypto *CFDs* (cash-settled, no VDA transferred) was not found. It is probably not a VDA, but that is unsourced.
- The current (Dec 2026) RBI Alert List PDF was not opened, so XM's continued presence after Nov 2025 is inferred from the 2023 list and news, not re-verified.
- No explicit statute or regulator statement was found on the *legality* of INR-settled crypto perpetuals on Delta India or CoinDCX. They operate as FIU-registered VDASPs; SEBI has not regulated them.
- Bybit's current FIU status is unresolved because of the conflicting 2025 reports.

## 4. Implied minimum edge per trade (bps of notional), before tax and slippage

### Takeaway
Pre-tax break-even per trade:
- **XM BTC:** ~3 bps intraday, ~7 bps for 1 night long, ~21 bps for a 5-night long.
- **XM ETH:** ~12 bps intraday, ~30 bps for 5 nights long.
- **Exchange perps:** ~10-12 bps intraday as a taker (4-5 bps maker/maker), plus funding of ~3 bps/day paid by longs at baseline.

If 115BBH applies, gross winners must also exceed losers by about 1.43x.

### Cited Findings
- Inputs are the XM terminal figures in section 1 (local MT5, 2026-12-10) and the exchange fee and funding figures in section 2 (sources cited there).

### Inferences
Own arithmetic. Cost = RT spread or fees + carry x nights. Slippage is excluded.

| Venue / instrument | Intraday (0 nights) | 1 night long / short | 5 nights long / short | 20 nights long / short |
|---|---|---|---|---|
| XM BTCUSD# (spread ~3 bps) | ~3 | ~6.6 / ~5.4 | ~21 / ~15 | ~76 / ~51 |
| XM ETHUSD# (spread ~12 bps) | ~12 | ~15.6 / ~14.4 | ~30 / ~24 | ~84 / ~60 |
| Binance perp, taker both sides (10) | 10 | ~13 / ~7 * | ~25 / ~-5 * | ~70 / ~-50 * |
| Binance perp, maker both sides (4) | 4 | ~7 / ~1 * | ~19 / ~-11 * | ~64 / ~-56 * |
| Delta India, taker incl. GST (11.8) | 11.8 | ~14.8 / ~8.8 * | ~27 / ~-3 * | ~72 / ~-48 * |
| Delta India, maker incl. GST (4.7) | 4.7 | ~7.7 / ~1.7 * | ~20 / ~-10 * | ~65 / ~-55 * |

\* Assumes funding at the 0.01%/8h baseline (3 bps/day), paid by longs and received by shorts. Funding varies and can invert, so treat the short-side figures as optimistic.

- At these bps figures the cost in dollars on a $468 notional is small: 3 bps is $0.14 and 12 bps is $0.56. XM's min lot, though, forces BTC notional to ~$477 per 0.01 lot.
- Compared with the project's earlier XM findings ([[broker-costs-kill-holding]]): the BTC CFD has an unusually low spread relative to price (2.5 bps, against an ETH spread ~4.5x wider), but its swap of ~13%/yr long makes multi-week holding expensive, much like the FX and index results.
- For multi-day *long* holding, XM and perps cost about the same. For multi-day *shorts* perps are usually cheaper, because funding is normally received rather than paid. For intraday BTC, XM's spread-only pricing is the cheapest of the venues found.

### Gaps
- No realised slippage or fill-quality data for XM crypto or for the exchanges.
- Funding is assumed to be at baseline rather than measured, and ETH funding can differ from BTC's.
- The tax-adjusted break-even depends on the unresolved 115BBH treatment of futures and CFDs (section 3).
