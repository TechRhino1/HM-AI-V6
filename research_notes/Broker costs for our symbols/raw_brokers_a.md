# Raw/ECN MT5 account costs, 2026: IC Markets, Pepperstone, FP Markets, Fusion Markets (offshore entities)

Researched 2026-12-09. Several broker pages refuse automated fetches (HTTP 403: pepperstone.com spreads and costs pages, fpmarkets.com, brokerchooser.com), so Pepperstone and FP Markets figures come mostly from Compare Forex Brokers (secondary, labelled). IC Markets (ic.com) and Fusion Markets publish MIN and AVG columns on their own pages and were read directly.

Conventions used in the arithmetic below (assumptions, not broker-sourced unless cited):
- FX 1.00 lot = 100,000 base units. One pip on XXX/USD = USD 10. One pip on USD/JPY = JPY 1,000, about USD 6.45 at USDJPY 155 (assumed rate; scales with the rate).
- XAUUSD 1.00 lot = 100 oz and XAGUSD 1.00 lot = 5,000 oz are the industry norm. I could NOT confirm either from these four brokers' own pages (see Gaps).
- "Round turn" (RT) = open + close = 2 x per-side commission.

## Q1. Typical spreads and commission per broker (raw account)

### Takeaway
IC Markets and Fusion Markets publish true averages (MIN and AVG columns). Pepperstone and FP Markets publish only "from" minimums on the pages I could reach, so their averages here are third-party measurements. Commission per 1.00 lot RT on FX: Fusion USD 4.50 < FP Markets USD 6.00 < IC Markets USD 7.00 = Pepperstone USD 7.00. Indices and crypto carry no commission at IC Markets and Pepperstone; they are priced in the spread.

### Cited Findings

**IC Markets, Raw Spread (ic.com/global = IC Markets Global, Seychelles entity; the page carries no measurement date)**
- Published MIN / AVG spreads: EURUSD 0 / 0.01; GBPUSD 0 / 0.04; USDJPY 0 / 0.03; AUDUSD 0 / 0.02; NZDUSD 0 / 0.38; XAUUSD 0.05 / 0.09; XAGUSD 0.03 / 0.03; DE40 0.500 / 1.338; UK100 1.000 / 2.133; BTCUSD 12 / 12.01; ETHUSD 2.89 / 2.9. SOLUSD is not listed. The page labels FX and metals in "pips" and gives no units for indices or crypto. — [IC Markets spreads](https://ic.com/global/en/trading-pricing/spreads)
- Raw commission on MetaTrader: USD 3.50 per standard lot per side (USD 7.00 RT). The page does not list MT5 separately from MT4. — [IC Markets spreads](https://ic.com/global/en/trading-pricing/spreads)
- Crypto CFDs: "No commissions". The crypto spread table is marked "All Accounts", meaning the same spread on Raw and Standard. — [IC Markets crypto](https://ic.com/global/en/trading-markets/cryptocurrency)
- Caution: an EURUSD average of 0.01 pip is implausibly low next to third-party tests of other raw accounts (0.1 to 0.2 pip). Treat IC's AVG column as broker-published and unaudited.

**Fusion Markets, Zero (Vanuatu: Gleneagle Securities Pty Ltd t/a Fusion Markets, VFSC; Seychelles: Fusion Markets International Ltd, FSA SD096)**
- Published MIN / AVG spreads (crypto averages are stated as measured 12 to 16 October 2026; the FX, metals and index rows sit in the same table): EURUSD 0.00 / 0.03; GBPUSD 0.00 / 0.06; USDJPY 0.00 / 0.06; AUDUSD 0.00 / 0.02; NZDUSD 0.00 / 0.12; XAUUSD 0.50 / 0.78; XAGUSD 0.50 / 2.57; GER40 0.80 / 1.29; UK100 0.30 / 1.20; BTC/USD 14.00 / 17.59; ETH/USD 2.41 / 2.70; SOL/USD 0.15 / 0.16. The footnote says spreads are in pips except indices, US stocks and crypto. — [Fusion trading conditions](https://fusionmarkets.com/en/Trading/Trading-conditions)
- Zero commission: USD 2.25 per side, USD 4.50 RT. Fusion states the gold rate as "$2.25 per lot per side ($4.50 round turn)" on Zero. A Canadian-facing page instead quotes CAD 6.00 per lot. — [Fusion Zero account](https://fusionmarkets.com/en/Trading/Zero-Trading-Account); [Fusion gold](https://fusionmarkets.com/Gold-trading); [Fusion products and accounts](https://fusionmarkets.com/Trading/Products-and-accounts)
- Entities and platforms (MT5, MT4, cTrader, TradingView). — [Fusion products and accounts](https://fusionmarkets.com/Trading/Products-and-accounts)

**Pepperstone, Razor (Bahamas: Pepperstone Markets Limited, SCB licence SIA-F217)**
- Razor commission on MT4/MT5: USD 3.50 per lot per side (USD 7 RT) for FX. Spot Gold is the only commodity with a Razor commission, "from" USD 3.50 per side. Indices and crypto carry no commission. — [Compare Forex Brokers, Pepperstone review (secondary; table updated 1 Sep 2026, corrected 12 Oct 2026)](https://www.compareforexbrokers.com/reviews/pepperstone-review/); [Pepperstone Razor Gold guide](https://pepperstone.com/en-af/learn-to-trade/trading-guides/what-is-razor-gold-and-how-does-it-work/)
- Official figures are MINIMUM ("from") only: FX from 0.0, Spot Gold from 0.08 (another Pepperstone page says 0.1). These cannot be used as costs. — [Pepperstone spreads/swaps/commissions](https://pepperstone.com/en-au/trading/spreads-swaps-commissions)
- Third-party Razor measurements (secondary): EURUSD 0.19 tested, 0.10 "average" from Pepperstone's site (August 2026); GBPUSD 0.41 tested; USDJPY 0.36 tested; AUDUSD 0.19 tested, 0.10 site average. No test date for the tested figures. — [Compare Forex Brokers](https://www.compareforexbrokers.com/reviews/pepperstone-review/)
- An Issuu "guide" hosted by Pepperstone (promotional, 2024 to 2025 data, unverified) gives gold about 1.3 pips and DAX 40 "from" 0.9. Do not rely on it. — [Issuu](https://issuu.com/pepperstone-broker/docs/pepperstone_account/s/82948311)

**FP Markets, Raw (Seychelles: First Prudential Markets Limited, FSA SD130; Mauritius: FSC GB21026264. No SVG entity mentioned)**
- Raw commission: USD 3.00 per side (USD 6.00 RT) per 100k; EUR 2.75, GBP 2.25, AUD 3.50 per side for other base currencies. — [Compare Forex Brokers, FP Markets review (secondary)](https://www.compareforexbrokers.com/reviews/fp-markets-review/)
- Third-party Raw average spreads (secondary; table updated 1 Sep 2026, corrected 12 Oct 2026; no test date): EURUSD 0.17 (the same page also says 0.1 and 0.2 "tested"); USDJPY 0.34; GBPUSD 0.56; AUDUSD 0.33. The site gives no NZDUSD, metals, index or crypto averages. — [Compare Forex Brokers](https://www.compareforexbrokers.com/reviews/fp-markets-review/)
- Another review reports EURUSD about 0.3 pip as of October 2025 (older figure). — via [search summary of FP Markets reviews](https://www.fxstreet.com/brokers/reviews/fp-markets)
- I found no source confirming the gold commission on FP Markets Raw (whether it is USD 3 per side). — [Finance Magnates directory](https://directory.financemagnates.com/forex-brokers/httpswwwfptradingcom/)

### Inferences
- Pepperstone and FP Markets do not give comparable broker-published averages, so their rows rest on one secondary tester. The IC and Fusion rows are broker-published averages. That difference in source quality matters more than gaps of 0.0x pip.

### Gaps
- Pepperstone Razor and FP Markets Raw averages for NZDUSD, XAUUSD, XAGUSD, GER40, UK100, BTC, ETH and SOL: the official pages were blocked (403) and secondary sources lacked them.
- The unit of the IC and Fusion metal spreads ("pips") is not defined on the pages: for gold, is a pip USD 0.01 or 0.10; for silver, USD 0.001 or 0.01? See Q2.

## Q2. All-in cost per 1.00 lot round turn (USD)

### Takeaway
On majors with USD as the quote currency, all-in RT cost per lot is about USD 4.7 to 5.1 at Fusion, USD 7.1 to 7.4 at IC (on IC's own suspiciously low averages), USD 7.7 to 11.6 at FP Markets and USD 8.0 to 11.1 at Pepperstone (both on secondary tests). For gold, silver, indices and crypto, only IC and Fusion can be computed, and even then with unit caveats.

### Cited Findings (spreads and commissions as cited in Q1; the arithmetic is mine)

Formula for FX: spread (pips) x pip value + RT commission.

| Symbol | IC Raw (USD 7 RT) | Fusion Zero (USD 4.50 RT) | Pepperstone Razor (USD 7 RT, secondary) | FP Raw (USD 6 RT, secondary) |
|---|---|---|---|---|
| EURUSD | 0.01x10 + 7 = **7.10** | 0.03x10 + 4.50 = **4.80** | 0.19x10 + 7 = **8.90** tested (0.10 site avg: 8.00) | 0.17x10 + 6 = **7.70** |
| GBPUSD | 0.04x10 + 7 = **7.40** | 0.06x10 + 4.50 = **5.10** | 0.41x10 + 7 = **11.10** | 0.56x10 + 6 = **11.60** |
| USDJPY (at 155) | 0.03x6.45 + 7 = **7.19** | 0.06x6.45 + 4.50 = **4.89** | 0.36x6.45 + 7 = **9.32** | 0.34x6.45 + 6 = **8.19** |
| AUDUSD | 0.02x10 + 7 = **7.20** | 0.02x10 + 4.50 = **4.70** | 0.19x10 + 7 = **8.90** | 0.33x10 + 6 = **9.30** |
| NZDUSD | 0.38x10 + 7 = **10.80** | 0.12x10 + 4.50 = **5.70** | n/a | n/a |
| XAUUSD (100 oz assumed) | if 0.09 = USD 0.09/oz: 9.00 + 7* = **~16.00** | if 0.78 pip = USD 0.078/oz: 7.80 + 4.50 = **~12.30** | n/a (min 0.08 only) | n/a |
| XAGUSD (5,000 oz assumed) | if 0.03 = USD 0.03/oz: 150 + 7* = **~157** (units unverified) | 2.57 pip: USD 12.85 if pip = 0.001, or 128.50 if pip = 0.01, plus 4.50 | n/a | n/a |
| GER40 | 1.338 pt x (EUR per point per lot, unconfirmed), no commission assumed | 1.29 pt x (value per point, unconfirmed) | n/a | n/a |
| UK100 | 2.133 pt x (GBP per point per lot, unconfirmed) | 1.20 pt x (value per point, unconfirmed) | n/a | n/a |
| BTCUSD (1 BTC assumed) | **~12.01** (no commission) | **~17.59** (commission on crypto unconfirmed) | n/a | n/a |
| ETHUSD (1 ETH assumed) | **~2.90** | **~2.70** | n/a | n/a |
| SOLUSD (1 SOL assumed) | not offered on the page | **~0.16** | n/a | n/a |

*IC's Raw commission on metals is assumed to equal the FX rate; the IC page gives the per-side rate without splitting by asset class.

### Inferences
- If the contract is EUR 1 per point (a common MT5 setup), GER40 costs about EUR 1.34 per lot at IC and EUR 1.29 at Fusion. Small-index contracts make index costs tiny in absolute terms. Per-trade cost relative to position size is what matters for a USD 458 account; check the MT5 symbol properties.
- At 0.01 lot (the likely size on a USD 458 account), divide every figure by 100: for example EURUSD costs about USD 0.048 at Fusion and USD 0.071 at IC per micro-lot RT.

### Gaps
- Point value per lot for GER40 and UK100 at all four brokers: not found.
- Fusion commission on indices and crypto (Zero): not stated on the pages read.
- Gold and silver spread units at IC and Fusion: verify in MT5 (spread in points x tick value).

## Q3. Contract specs, minimum lot and lot step, crypto availability and leverage

### Takeaway
Crypto is offered at all four; SOLUSD is confirmed only at Fusion. IC MT5 crypto leverage is up to 1:500 (offshore). I could not retrieve contract size, minimum lot or lot step for metals and indices from any of the four brokers' own pages.

### Cited Findings
- IC Markets: BTCUSD leverage up to 1:500 below 50 lots net exposure (1:300 above); ETHUSD 1:500 below 1,000 lots. Maximum net position on MT5 is 100 BTC and 2,000 ETH. Crypto trades 7 days a week, but "some symbols may not be available on weekends". No SOLUSD on the crypto page. — [IC Markets crypto](https://ic.com/global/en/trading-markets/cryptocurrency)
- Fusion: SOL/USD, BTC/USD and ETH/USD are listed and trade 24/7. — [Fusion trading conditions](https://fusionmarkets.com/en/Trading/Trading-conditions)
- Pepperstone leverage table: BTCUSD and ETHUSD CFDs 1:20 (retail, regulated entities) and 1:500 (professional/offshore column). — [Pepperstone leverage FAQ](https://pepperstone.com/en-au/help-and-support/opening-an-account/what-leverage-can-i-trade-with-pepperstone)
- Reference only, other brokers (NOT these four): XAUUSD 100 oz, min 0.01 (BlackBull); SOLUSD contract 100 SOL at Blueberry versus 1 SOL at OANDA. This shows crypto contract sizes differ widely between brokers. — [BlackBull specs](https://blackbull.com/cs/support/contract-specifications/); [Blueberry](https://helpcenter.blueberrymarkets.com/en/articles/15222815-top-traded-products-standard-account); [OANDA margin doc](https://www.oanda.com/assets/documents/1261/tiered-margin-2026-04-03.pdf)

### Inferences
- Because crypto contract sizes vary (1 versus 100 coins), the crypto rows in Q2 are only valid if the contract is 1 coin. Check this before comparing.

### Gaps
- Minimum lot, lot step and contract size for XAUUSD, XAGUSD, GER40, UK100 and crypto at all four brokers. Is SOLUSD offered at Pepperstone or FP Markets? Fusion and FP Markets crypto leverage.

## Q4. Swaps, swap-free/Islamic accounts, admin fees

### Takeaway
Gold and index swap rates were not published on any page I could read. Swap-free accounts exist at FP Markets and Fusion. FP charges admin fees after a grace period. Pepperstone's Bahamas entity publishes no swap-free terms.

### Cited Findings
- FP Markets swap-free is available on Standard or Raw (MT4, MT5, cTrader) in certain countries, requested by email. An admin fee replaces swap, charged at the first rollover (majors get a 5-day grace period). Most products cost USD 1 to 10, some exotics more (GBPTRY USD 155). — [Compare Forex Brokers, FP Markets](https://www.compareforexbrokers.com/reviews/fp-markets-review/)
- Pepperstone: no swap-free terms published for the Bahamas entity. The Kenya entity charges USD 100 per lot on FX and precious metals held beyond 5 rollovers. — [Compare Forex Brokers, Pepperstone](https://www.compareforexbrokers.com/reviews/pepperstone-review/)
- Fusion lists a swap-free account type; the terms were not on the pages read. — [Fusion products and accounts](https://fusionmarkets.com/Trading/Products-and-accounts)

### Gaps
- Actual long and short swap points for XAUUSD, GER40 and UK100 at each broker (published in MT5 symbol specs). IC Markets Islamic terms.

## Q5. Minimum deposit, MT5, server time, standard versus raw for crypto and indices

### Takeaway
All four offer MT5 with no or low minimums at the offshore entities. Pepperstone and IC run a New York-close server (GMT+2 winter / GMT+3 US daylight saving time), so daily bars are 5-per-week, matching XM's convention. For crypto (IC) and indices (IC, Pepperstone), the raw account adds no commission, so a standard account cannot be cheaper on those unless its spread is lower. IC states the crypto spread is the same on all accounts.

### Cited Findings
- Pepperstone server time is GMT+3 during US daylight saving time (March to November) and GMT+2 otherwise. — [Pepperstone trading hours](https://pepperstone.com/en-au/about-us/trading-hours)
- IC Markets MT4/MT5 server time is based on "5 pm New York" (GMT+2/+3). — [IC Markets blog](https://www.icmarkets.com/blog/server-time-changing-to-gmt-3-2/)
- FP Markets GMT+2/+3 (New York close) comes only from a third-party site. Fusion: not found. — [InvestinGoal GMT brokers](https://investingoal.com/gmt-forex-brokers)
- Pepperstone Bahamas minimum deposit is USD 0 (methods USD 10 to 25); MT5 server PepperstoneBS-MT5-Live01. — [Compare Forex Brokers, Pepperstone](https://www.compareforexbrokers.com/reviews/pepperstone-review/)
- FP Markets minimum deposit is stated as USD 100 for Standard and Raw (Seychelles), but the tester saw USD 40 on the deposit page; MT5 server FPMarketsSC-Live. Standard EURUSD averages 1.27 pip (1.19 elsewhere on the same page), which is USD 12.7 per lot, worse than Raw at USD 7.70. — [Compare Forex Brokers, FP Markets](https://www.compareforexbrokers.com/reviews/fp-markets-review/)
- Fusion Classic spreads start "from" 0.9 pip with no commission (a minimum figure). — [Fusion products and accounts](https://fusionmarkets.com/Trading/Products-and-accounts)
- IC crypto spread table is "All Accounts" with no commission. — [IC Markets crypto](https://ic.com/global/en/trading-markets/cryptocurrency)

### Inferences
- On FX and gold, raw beats standard at every broker where both are known: about 1 pip of standard markup is USD 10 per lot, more than any RT commission here.

### Gaps
- IC Markets and Fusion minimum deposit for the offshore entities. Fusion server time zone. Whether Pepperstone or FP standard accounts quote indices or crypto tighter than raw.
