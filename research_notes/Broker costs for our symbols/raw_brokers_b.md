# Raw/ECN MT5 trading costs, 2026: Exness, Tickmill, Vantage, RoboForex, OANDA

Research date: 2026-12-09. Read this caveat first: the brokers' own pages refused automated fetches (HTTP 403/404/300). That covered exness.com, get.exness.help, vantagemarkets.com trading pages, tickmill.com/conditions and roboforex.com/clients. Only the RoboForex XAUUSD specification card and the OANDA BVI landing page could be read directly. Most figures below are therefore SECONDARY: review sites, or search-engine summaries of them. Each is labelled. Every "from 0.0" figure is a minimum, not an average. The account must be opened and the MT5 symbol specification (Ctrl+U / Specification) checked before any of these numbers is used in a backtest.

Conversions used: FX lot = 100,000 base units, so 1 pip = $10 on USD-quoted pairs (EURUSD, GBPUSD, AUDUSD, NZDUSD). USDJPY 1 pip = 1,000 JPY, about $6.7 at 150 JPY/USD (the rate is my assumption, not sourced). XAUUSD lot = 100 oz, so $0.01/oz = $1 per lot. XAGUSD lot = 5,000 oz, so $0.001/oz = $5 per lot.

## 1. Spreads, commissions and all-in round-turn cost per 1.00 lot

### Takeaway
The commissions are well documented: Exness Raw up to $3.50/side, Tickmill Raw $3/side, Vantage Raw ECN $3/side, RoboForex ECN $20 per $1M per side. Published per-symbol AVERAGE spreads are mostly missing; Exness says it does not publish fixed averages. On EURUSD all four brokers come to roughly $5–8 per lot round turn. Gold comes to about $15–39 per lot, depending on the broker and the spread source.

### Cited Findings

**Exness (offshore entities, e.g. Seychelles FSA / other non-EU entities; entity not confirmed per country)**
- Raw Spread: spread from 0.0 pips, commission "up to USD 3.50 per lot per side" that varies by instrument. Zero: commission from $0.05/side on some instruments, rising to $3.50/side or more on others. Standard: no commission, spread from 0.2 pips (a minimum) — [onforex](https://onforex.co/en/exness/spread-list/); [fx-review-x](https://fx-review-x.com/exness-spreads-fees/); [search summary incl. fastbull/tradersunion](https://www.fastbull.com/en/broker-reviews/exness-review)
- Conflict: Zero is quoted as starting at $0.05/side on Exness's comparison page and at USD 0.02 in a Help Centre article (as reported by a secondary source) — [Exness commission structure, nocommissionforex](https://nocommissionforex.com/artigos/exness-commission-structure)
- Per-instrument commissions (per side per lot) that OnForex cites from the Exness Help Center contract specs, checked 23–31 Oct 2026. Raw / Zero: XAUUSD 3.50 / 5.50 USD; XAGUSD 3.50 / 50 USD; BTCUSD 2.00 / 4.375 USD; ETHUSD 0.25 / 0.50 USD; US30 0.3125 / 0.625 USD; AUS200 0.375 / 0.75 USD. FX majors: "from 3.50" on Raw / "from 0.05" on Zero. DE30/GER40, UK100 and SOLUSD were not covered — [onforex](https://onforex.co/en/exness/spread-list/)
- Exness "does not publish a fixed average spread for these symbols". The average shown on each instrument page is the previous trading day's figure — [onforex](https://onforex.co/en/exness/spread-list/); [fx-review-x](https://fx-review-x.com/exness-spreads-fees/)
- Third-party Raw Spread snapshots (undated, units presumably $ or index points). XAUUSD 0.08, UK100 1.73, BTCUSD 8 on one site; XAUUSD 0.32, UK100 1.06, BTCUSD 8 on the other — [cashbackforex](https://www.cashbackforex.com/tools/forex-broker-spreads/exness-498) / [fxverify](https://fxverify.com/tools/forex-broker-spreads/exness-498), via search summary. The cashbackforex page loads its data dynamically, so I could not verify these values on the page.
- 2026 trackers of MEDIAN spreads on the Exness MT5 STANDARD feed: XAUUSD 26 points, UK100 99 points, BTCUSD 640–1000 points — [inbroker-nigeria live spreads](https://inbroker-nigeria.com/live-spreads); [extrade-kenya](https://extrade-kenya.com/live-spreads)
- One review cites Zero XAUUSD at "4" spread plus $5.50/side, based on 30 Sep 2026 averages (unit not given, probably cents) — search summary of [onforex / fxrecap](https://fxrecap.com/top-broker/exness-review/spreads)

**Tickmill (Tickmill Ltd, Seychelles FSA SD008, serves international clients)**
- Raw: US$3 per lot per side ($6 round turn) on forex and precious metals. Indices, energies, bonds and crypto carry no separate commission. Minimum deposit US$100. MT5 server "Tickmill-Live" — [Compare Forex Brokers review, updated Sep–Oct 2026](https://www.compareforexbrokers.com/reviews/tickmill-review/)
- Raw spreads published by Tickmill, as quoted by Compare Forex Brokers: EURUSD 0.1 pips (the review's own test: 0.15), GBPUSD 0.3, AUDUSD 0.1, USDJPY 0.1. NZDUSD not listed — [Compare Forex Brokers](https://www.compareforexbrokers.com/reviews/tickmill-review/)
- In 2025 the account was renamed from "Pro" to "Raw" and its commission rose from $2 to $3/side — search summary of [BrokerChooser fees](https://brokerchooser.com/broker-reviews/tickmill-review/tickmill-fees) / [newyorkcityservers](https://newyorkcityservers.com/blog/tickmill-review)
- XAUUSD Raw spread 0.13 in one review's test (single source, unit presumably $/oz) — search summary of [Tickmill reviews](https://newyorkcityservers.com/blog/tickmill-review)

**Vantage (Raw ECN; offshore entity, e.g. Vanuatu/Cayman, for non-AU/UK clients — not confirmed)**
- Raw ECN: USD 3 per lot per side (USD 6 round turn) for forex and precious metals — [Vantage XAUUSD trading costs](https://www.vantagemarkets.com/en-za/academy/xauusd-trading-costs/); [takeprofitapp](https://takeprofitapp.com/en/learn/vantage-markets-review-2026)
- BTCUSD on Raw ECN: USD 3 per lot commission, max leverage 1:500 — [brokeranalysis](https://brokeranalysis.com/broker-review/vantage/btcusd-spread/)
- Raw ECN spread snapshot (undated): XAUUSD 0.19, GER40 4.98, UK100 2.46, BTCUSD 17.03 — [fxverify](https://fxverify.com/tools/forex-broker-spreads/vantage-markets-1149), via search summary (direct fetch returned 403)
- Gold is typically 12–25 cents at peak liquidity on Raw ECN (review). Another review gives a weighted average of "2.5 pips" — [takeprofitapp](https://takeprofitapp.com/en/learn/vantage-markets-review-2026); [brokeralarab](https://brokeralarab.com/en/brokers/vantage/accounts/raw-ecn)

**RoboForex (ECN, MT5; RoboForex Ltd, Belize FSC)**
- XAUUSD on ECN, from RoboForex's own specification card (PRIMARY): contract 100 oz, minimum lot 0.01, step 0.01, minimum spread 0, average spread "5 pips" (1 pip = 0.01, i.e. $0.05/oz), commission "20 / mio", swap long −60 pips, swap short +19 pips, triple swap on Wednesday, session 01:05–23:55 (time zone not stated) — [RoboForex XAUUSD spec](https://roboforex.com/forex-trading/trading/specifications/card/pro-stan-ecn/XAUUSD/). A secondary source calls the specification pages stale, one of them ~1,790 days old — [search summary](https://lowspreadbroker.com/artigos/lowest-spread-broker-gold-xauusd)
- ECN commission of $20 per $1M traded, which reviewers express as about $2/side ($4 round turn) on EURUSD. EURUSD measured at 0.1 pip at the London open and 0.2–0.3 pip in New York. Minimum deposit $10, leverage up to 1:500 — [fxscouts](https://fxscouts.com/broker/roboforex/); [investingoal](https://investingoal.com/roboforex-review/)
- Live test in March 2026: gold on ECN averaged 20 cents plus a $4.00 round-trip commission, $24.00 per lot in total. Gold peaked at 120 cents at RoboForex during NFP (35 cents at Exness) — [lowspreadbroker](https://lowspreadbroker.com/artigos/lowest-spread-broker-gold-xauusd)

**OANDA (OANDA Global Markets Ltd, BVI)**
- The BVI site offers "spread only or core spread + commission accounts" and MT5 (mobile apps linked). No commission figure, minimum deposit or spreads are stated on the page — [OANDA BVI](https://www.oanda.com/bvi-en/)
- Reviews disagree on the core-pricing commission: $3/side, $3.50/side, ~$5 per 100k per side, or $0.70 per 10k per side (the last is US-only and needs a $10k balance) — [Compare Forex Brokers US](https://www.compareforexbrokers.com/us/oanda-review/); [newyorkcityservers](https://newyorkcityservers.com/blog/oanda-review); [fxbroker.ae](https://fxbroker.ae/broker-reviews/oanda-review/); [babeepips](https://babeepips.com/oanda-review/)
- The $10,000 core-pricing minimum appears to apply to the US entity. Global Markets reportedly has no minimum deposit, and gold is tradable down to 0.1 oz on MT5 — search summary of [investingoal](https://investingoal.com/oanda-account-types/) / [brokersprofile](https://brokersprofile.com/forex-brokers/oanda-review)

### Inferences (all-in per 1.00 lot round turn, USD; spread × lot value + 2 × per-side commission)
| Symbol | Exness Raw | Exness Zero | Tickmill Raw | Vantage Raw ECN | RoboForex ECN | OANDA core |
|---|---|---|---|---|---|---|
| EURUSD | spread unknown + $7.00 | ~0 spread (top-30 zero-spread claim) + 2×Zero comm. (unknown, ≥$0.10) | 0.1 pip=$1 + $6 = **~$7.0** (test 0.15 → $7.5) | spread unknown + $6 | 0.1–0.3 pip=$1–3 + ~$4 = **~$5–7** | unknown |
| GBPUSD | ? + $7 | ? | 0.3 pip=$3 + $6 = **~$9** | ? + $6 | ? + ~$4–5 | unknown |
| AUDUSD | ? + $7 | ? | 0.1=$1 + $6 = **~$7** | ? + $6 | ? + ~$2.7 (lower notional) | unknown |
| USDJPY | ? + $7 | ? | 0.1 pip≈$0.67 + $6 = **~$6.7** | ? + $6 | ? + $4 ($100k USD notional) | unknown |
| NZDUSD | ? + $7 | ? | not listed + $6 | ? + $6 | ? | unknown |
| XAUUSD | $0.08–0.32/oz → $8–32 + $7 = **$15–39** | $11 comm + spread | $0.13 → $13 + $6 = **~$19** (one test) | $0.19 → $19 + $6 = **~$25** | 20¢ → $20 + $4 = **$24** (Mar-2026 test); spec avg 5¢ → $5 + comm | unknown |
| XAGUSD | ? + $7 | $100 comm + spread | ? + $6 | ? + $6 | ? | unknown |
| BTCUSD | 8 → $8 (if 1 BTC lot) + $4 = **~$12** | $8.75 comm + spread | spread only, unknown | 17.03 → ~$17 + $6 = **~$23** | unknown | unknown |
| ETHUSD | ? + $0.50 | ? + $1.00 | ? | ? | ? | ? |
| GER40 / UK100 | UK100 1.06–1.73 pts; lot size not verified | ? | spread only | GER40 4.98 / UK100 2.46 pts; lot size not verified | ? | ? |

- For RoboForex, $20/mio per side scales with notional. On gold, 100 oz × price P gives a per-side commission of 0.002 × P, i.e. about $8/side at P = $4,000 (illustrative price, not sourced). That is double the "$4 round trip" in the March 2026 test. The test may have used a different basis; this needs checking on a live account.
- The Exness Zero XAGUSD commission of $50/side looks anomalous (OnForex citing the Help Center). Verify it before use.
- The spread snapshots for Exness and Vantage come from undated aggregator tables. Use them only for ranking, not as cost inputs.

### Gaps
- No primary per-symbol AVERAGE spreads for any broker: the broker sites blocked fetches, and Exness explicitly publishes none.
- No OANDA Global Markets core-pricing commission, and no spreads, from any primary source.
- Index spreads at Tickmill and RoboForex; ETHUSD/SOLUSD spreads everywhere; NZDUSD at all brokers.
- No source confirmed whether any of the five brokers offers SOLUSD.

## 2. Contract size, minimum lot, step for XAU, XAG, GER40, UK100, crypto; crypto leverage

### Takeaway
Gold is 100 oz per lot with a 0.01 minimum lot at Exness, RoboForex and Vantage. Exness silver is 5,000 oz, and its BTC/ETH lots are 1 coin. Index and crypto contract sizes and minimum lots could not be verified for most brokers.

### Cited Findings
- Exness: XAUUSD 100 troy oz, XAGUSD 5,000 oz, BTCUSD 1 BTC, ETHUSD 1 ETH (Help Center specs, Oct 2026) — [onforex](https://onforex.co/en/exness/spread-list/)
- RoboForex ECN XAUUSD: 100 oz, minimum 0.01 lot, step 0.01 — [RoboForex spec](https://roboforex.com/forex-trading/trading/specifications/card/pro-stan-ecn/XAUUSD/)
- Vantage XAUUSD: 100 oz per lot. A separate XAUUSD247 contract (1 oz) trades 24/7 — [Vantage](https://www.vantagemarkets.com/media/xau-usd-leverage-and-margin-explained/)
- Vantage BTCUSD maximum leverage 1:500 (Raw ECN) — [brokeranalysis](https://brokeranalysis.com/broker-review/vantage/btcusd-spread/)
- OANDA Global Markets: gold down to 0.1 oz on MT5 — search summary of [investingoal](https://investingoal.com/oanda-account-types/)

### Inferences
- For a ~$458 account, the 0.01-lot minimums matter most. A 0.01 lot of 100-oz gold is 1 oz. At the ~$19–25 per lot round trip above, that costs about $0.19–0.25 per 0.01-lot trade.

### Gaps
- GER40/UK100 contract size, minimum lot and step at all five brokers.
- Crypto minimum lots, SOLUSD availability, and crypto leverage at Exness, Tickmill, RoboForex and OANDA.

## 3. Swaps, swap-free, admin fees

### Takeaway
The only published swap found is RoboForex gold: long −60 pips, short +19 pips, triple on Wednesday. I found no reliable 2026 source on the conditions of Exness's extended swap-free status.

### Cited Findings
- RoboForex ECN XAUUSD swaps: long −60, short +19 (pips, 1 pip = $0.01/oz), triple swap on Wednesday — [RoboForex spec](https://roboforex.com/forex-trading/trading/specifications/card/pro-stan-ecn/XAUUSD/)
- Searches did not return Exness swap-free or "extended swap-free" terms — [search summary](https://www.cashbackforex.com/tools/forex-broker-spreads/exness-498)

### Gaps
- Exness extended swap-free (eligible countries, instruments, conditions) — the Help Center blocked fetches.
- Gold and index swaps at Exness, Tickmill, Vantage and OANDA; admin fees on swap-free accounts; inactivity fees.

## 4. Minimum deposit, MT5, server time zone

### Takeaway
Minimum deposits: RoboForex ECN $10, Tickmill Raw $100, Vantage Raw ECN reportedly $50 (one source says $200), OANDA Global Markets reportedly $0. All five offer MT5 on these accounts; OANDA Global Markets' MT5 offering is less clearly documented. No server time zone was confirmed for any broker.

### Cited Findings
- RoboForex ECN: $10 minimum, MT4/MT5 — [investingoal](https://investingoal.com/roboforex-review/); [fxscouts](https://fxscouts.com/broker/roboforex/)
- Tickmill Raw: $100 minimum, MT5 server Tickmill-Live — [Compare Forex Brokers](https://www.compareforexbrokers.com/reviews/tickmill-review/)
- Vantage Raw ECN: $50 in most reviews; one review says $200 — search summary of [takeprofitapp](https://takeprofitapp.com/en/learn/vantage-markets-review-2026) / [xraybroker](https://xraybroker.com/en/vantage-review/)
- OANDA Global Markets: MT5 (mobile apps linked on the BVI site) — [OANDA BVI](https://www.oanda.com/bvi-en/)
- Exness Raw Spread / Zero: minimum deposit not obtained from a primary source (the account page returned 403).

### Gaps
- Server time zones for all five brokers. MT5 servers commonly run on GMT+2/+3, but no source confirmed this for these brokers.
- Exness Raw/Zero minimum deposit from a 2026 primary source.
