# Round-number barriers and stop-loss clustering: gold, silver, equity indices, crypto

Scope note: researched 2026-12-09. Primary texts were read in full for Aggarwal & Lucey (2005 working-paper version of the 2007 RFE paper), Lucey & O'Connor (2016, FRL, author version) and Osler (2002 NY Fed staff report 150, "Stop-loss orders and price cascades", plus staff report 125, "Currency orders and exchange-rate dynamics"). The other papers were seen only as abstracts or search-result summaries, and this is flagged per item. **No paper found tests a tradable rule net of costs on any of the target instruments.** Search budget was capped at about 15 calls, so this is not exhaustive.

## 1. Gold and silver: do barriers at 00 / 50 / 100 USD hold, and is there intraday evidence?

### Takeaway
Gold shows a statistically significant *scarcity* of prices at round levels (fewer prints at $X00, and weaker at $X0). The barrier's main measurable effect is on **variance**, not on direction. Conditional-mean (direction) effects are mixed and mostly insignificant. Silver shows no significant barriers. The only intraday gold evidence is 15-minute data from 2001-2003, and there the evidence is *weaker* than in daily data. No study tests $50 levels separately, and none includes costs.

### Cited Findings
- **Aggarwal & Lucey, "Psychological barriers in gold prices?", Review of Financial Economics 16(2):217-230 (2007)**. [RePEc](https://ideas.repec.org/a/eee/revfin/v16y2007i2p217-230.html); [working-paper PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - Data: London AM fix daily, 2 Jan 1980 to 31 Dec 2000 (5,478 obs.); COMEX cash and front futures daily, 1982 to Nov 2002 (5,255 obs.); UBS London **15-minute** 24h data, 28 Aug 2001 to 9 Jan 2003 (12,938 obs.). Prices were all below $1,000, so only the 100s barriers (M=00 on the tens and units digits, e.g. $300) and the 10s barriers (e.g. $330) were tested. No $50 test. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - Barrier definition: M-values are the two trailing digits. Barrier proximity dummies are strict (M=00), 98-02, and 95-05. Event windows: UB/DB are the **5 days before** an upward/downward crossing, UA/DA the **5 days after**. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - Barrier-proximity test: the 100s-level (tens-digit) dummy is negative and significant in all four series (strict-barrier coefficient about -21.0 for the AM fix, p=0.000). Units-digit ($X0) barriers are not significant in the daily data but "also seem to exist" in the 15-minute data. The barrier-hump test shows "little evidence" of a persistent barrier. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - GARCH means: all "after" dummies are negative and the "before" dummies are mostly positive. Example coefficients: AM fix after-down +0.00170 (p=0.04); cash after-down +0.00235 (p=0.00), after-up -0.00193 (p=0.00). Daily-return magnitudes are about 0.1-0.2% per day, and **mean effects are significant in only a few cells**. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - Wald tests: no change in conditional mean before vs after an upward crossing is rejected for the fix (p=0.02) and cash (p=0.00) but not for front futures (p=0.95). Variance changes after crossings are significant in all series (p=0.00). Authors: "in general there is no significant change in the conditional mean returns associated with breaching a barrier", but "in all cases" conditional volatility changes. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - Intraday: "For high frequency gold the evidence is weaker". The $300 barrier could not be tested in the 15-minute data because price jumped from 294 to 317 on 11 Sep 2001. — [PDF](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
  - No costs and no trading rule.
- **Lucey & O'Connor, "Mind the Gap: Psychological barriers in gold and silver prices", Finance Research Letters 17:135-140 (2016)**. [Author PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)
  - Data: gold London AM and PM fixes (twice daily, 11:00 and 15:00), 2 Jan 1975 to 30 Jun 2015 (20,452 obs.); silver daily fix over the same period. Barriers at 00 (e.g. $200) and 0 (e.g. $450). Proximity dummies D98-02, D95-04, D90-09. — [PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)
  - Gold closes about **0.2265% less often than uniform in each of the five cells around M=00** (D98-02, 100s digits). Only the 100s dummies are significant. — [PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)
  - Conditional-returns test (average return of fixes whose move passed through cell M, regressed on M): significant negative slope at the **10s level for gold, but not at the 100s level**. For silver, no-barriers cannot be rejected at either level. Conclusion: "no evidence that any statistically significant barriers exist" for silver. — [PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)
  - The same paper cites Dowling, Cummins & Lucey (2014, Energy Economics): barriers in Brent at $10 levels but not in WTI, "with the effect dissipating post financial crisis". — [PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)
  - No costs and no trading rule. Fix data are auction prices, not continuous trading.
- Mitchell (2001, Journal of Futures Markets 21(5)) and Mitchell & Izan (2006, JIFMIM 16(4)) found **clustering but little evidence of barriers** in exchange rates. "Clustering is a necessary, but not a sufficient condition" for a barrier. (As summarized in Lucey & O'Connor; I did not read the originals.) — [Lucey & O'Connor PDF](https://ray.yorksj.ac.uk/id/eprint/1438/1/The%20Gap%20Psychological%20Barriers%20in%20Gold%20and%20Silver%20Prices.pdf)

### Inferences
- The academic gold evidence supports "round levels are visited less and volatility changes around them". It does **not** support a signed intraday rule, whether fade at $X00 or buy the break. The two papers even disagree on which level matters: Aggarwal & Lucey find the 100s level, Lucey & O'Connor find 10s levels in the return test.
- At 2026 gold prices ($2,000-4,000+), a $10 level is about 0.3% away and a $100 level about 3%. The old samples ($250-850) had much larger relative spacing. Barrier digits do not scale, so 1980-2015 results transfer poorly to current gold. This is my reasoning; no source tests it.
- Silver: nothing to backtest from the literature.

### Gaps
- No peer-reviewed intraday (M1/M5) gold or silver barrier study after 2003 was found. None tests $50 levels separately, and none uses spot XAUUSD tick data in the 2015+ era.
- I did not find "Mitchell" gold-specific work. The Mitchell papers found concern clustering in general and FX.

## 2. Equity indices: reversal at round numbers or acceleration through them?

### Takeaway
The early DJIA evidence (Donaldson & Kim 1993) found barriers at 100s. Later index studies find them weak, inconsistent, or disappearing after publication (Ley & Varian 1994; Dorfleitner & Klein 2009). Cyree et al. (1999) find mean effects that are stronger after **upward** crossings, i.e. continuation, plus volatility effects in 7 of 8 indices. Nothing found is intraday, post-2015 or net of costs on S&P/Nasdaq/DAX/FTSE.

### Cited Findings
- **Cyree, Domian, Louton & Yobaccio (1999), Review of Financial Economics 8(1):73-91**: eight indices including the DJIA and S&P 500 plus six foreign indices, with barriers at multiples of 100. Upward crossings bring significantly **higher** mean returns in 5 of 8 indices, versus 2 of 8 for downward crossings. Conditional variance effects are significant in 7 of 8. (Abstract-level only; full text not read.) — [RePEc](https://ideas.repec.org/a/wly/revfec/v8y1999i1p73-91.html)
- **Dorfleitner & Klein (2009), "Psychological barriers in European stock markets: Where are they?", Global Finance Journal 19(3):268-285**: four European indices and eight German stocks. Barriers "do not exist on a consistent basis", and some "disappeared after these anomalies have been published". (Abstract-level.) — [Regensburg ePub](https://epub.uni-regensburg.de/5770/); [RePEc](https://econpapers.repec.org/RePEc:eee:glofin:v:19:y:2009:i:3:p:268-285)
- **Kalaichelvan & Lim (2012)**, five European indices including DAX and FTSE: barrier evidence only for the SMI at 1000 (assuming uniformity), and none at 100 or 1000 elsewhere. The Monte-Carlo-adjusted version finds clustering at 1000 in CAC and DAX. (As quoted in search results; venue not verified.) — [MPRA 40960](https://mpra.ub.uni-muenchen.de/40960/)
- Donaldson & Kim (1993, JFQA 28(3):313-330), Ley & Varian (1994, Applied Financial Economics 4(3):217-224) and Koedijk & Stork (1994, Economics Letters 44(4)) are cited in the reference lists of the gold papers above. I **could not retrieve their results** in this session. — [Aggarwal & Lucey bibliography](https://www.tcd.ie/triss/assets/PDFs/iiis/iiisdp53.pdf)
- Practitioner, not evidence: Schaeffer's commentary treats even Dow levels as resistance from below and support once passed. Brooks Trading uses E-mini round numbers as reversal or breakout references. Neither is tested. — [Schaeffer's 2016](https://www.schaeffersresearch.com/content/analysis/2016/04/20/indicator-of-the-week-why-sentiment-matters-after-the-dows-defeat-of-18k); [Brooks](https://www.brookstradingcourse.com/analysis/e-mini-bears-testing-7300-round-number/)

### Inferences
- The index evidence is daily-close, pre-2010 in the studies I could find, and shows decay after publication. It does not give a pre-registerable intraday rule. If anything, the Cyree result (larger returns after upward crossings) points to continuation, not fade.
- Barrier spacing matters again. A 100-point level on US500 (~6,000+) is ~1.5%, and on GER40 (~20,000) ~0.5%. These are 1-2 day moves, not M5 events. A 1000-point level is rarely hit. An intraday test would need 50- or 10-point levels, which the literature hardly addresses.

### Gaps
- No intraday, post-2015 or cost-inclusive study was found on S&P 500/Nasdaq 100/DAX/FTSE round-number reversal or continuation. Donaldson & Kim and Ley & Varian effect sizes were not retrieved. A specific search for E-mini round-number studies returned only practitioner material.

## 3. Crypto (BTC/ETH): clustering, barriers, stop hunts, liquidation cascades

### Takeaway
Bitcoin prices **cluster** at round numbers, and peer-reviewed tests find barriers at 1,000 and 10,000 USD on daily data. Urquhart (2017) reportedly finds no return pattern after round numbers. One 2026 high-frequency paper finds buy pressure just below and sell pressure just above round prices across 18 cryptos. That fits limit-order clustering, not a cascade. Evidence linking liquidation cascades to round numbers is practitioner or working-paper only.

### Cited Findings
- **Urquhart (2017), "Price clustering in Bitcoin", Economics Letters 159:145-148**: clustering at whole numbers, with more than 10% of prices ending in .00. Clustering rises with price and volume (negotiation hypothesis). Reported: no significant pattern of returns after a round number. (Search-summary level; repository page blocked.) — [RePEc](https://ideas.repec.org/a/eee/ecolet/v159y2017icp145-148.html); [Southampton ePrints](https://eprints.soton.ac.uk/412873/)
- Follow-ups: clustering is highest on Fridays and lowest on Mondays (Mbanga, Applied Economics Letters 2019), and clustering decreased after the launch of Bitcoin futures (Applied Finance Letters). — [Mbanga](https://bearworks.missouristate.edu/articles-cob/431); [AFL](https://ojs.aut.ac.nz/applied-finance-letters/article/download/200/82)
- **Fonseca, Pacheco & Lobão (2019), Review of Behavioral Finance**: uniformity, barrier-hump, proximity and conditional-effects tests on **daily closes** of six cryptos. Barriers were found in BTC, Dash, NEM and XRP. The authors attribute this to inexperienced investors. They also say that barriers "do not necessarily imply predictability" of returns. — [RePEc](https://ideas.repec.org/a/eme/rbfpps/rbf-03-2019-0041.html); [UPT repository](https://repositorio.upt.pt/bitstreams/d51ddf5d-267b-4b39-94f1-ba85a5a03486/download)
- **Lee & Seong (ICIS 2019, conference)**: Coinbase, Bitstamp and Bitfinex. Barriers at 1,000 and 10,000, clustering at 10 and 100. The 1,000 barrier weakened after record highs while a 10,000 barrier appeared ("barrier jumping"). — [AIS eLibrary](https://aisel.aisnet.org/icis2019/blockchain_fintech/blockchain_fintech/12)
- **"Buy-sell imbalances on and around round numbers in cryptocurrencies" (2026, ScienceDirect)**: high-frequency data on 18 cryptos. Abnormally high buy (sell) pressure just below (above) round-number prices. The effect is larger where institutional trading is absent. (Abstract via search; full text returned 403, so authors, journal and effect sizes were not verified.) — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S106297692600058X)
- Working paper, not peer reviewed: Kavya, "Stop-loss density and liquidation cascades: a threshold theory and its measurement" (SSRN). It claims a round-number prediction holds in both directions over 1,883,520 minutes and strengthens with roundness. — [SSRN 7293038](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7293038)
- Preprint: an arXiv paper on seven BTC perpetual liquidation cascades (2022-2025, including 10 Oct 2025) finds early-warning signals are event-heterogeneous. It notes that Binance per-event liquidation snapshots are no longer served. — [arXiv 2607.27070](https://arxiv.org/pdf/2607.27070)
- Practitioner, unverified: stop-hunt and liquidation-heatmap articles (Substack, CoinCasso, TradingView). — [example](https://halleytech.substack.com/p/stop-hunts-liquidation-cascades-and-the-predator)

### Inferences
- Crypto evidence supports clustering and order imbalance at round numbers, which matches Osler's limit or take-profit clustering. It does not establish a tradable reversal or cascade rule after costs.
- Daily-data barrier "jumping" (1k to 10k) again says barrier relevance scales with price level. A fixed digit rule is fragile.

### Gaps
- I found no peer-reviewed intraday study linking BTC/ETH liquidation cascades to round numbers with effect sizes. Kocoglu and Corbet et al. barrier papers were not located in this pass. ETH-specific round-number evidence was not found.

## 4. Mechanism and direction: reversal AT the level vs continuation THROUGH it; horizon; costs

### Takeaway
The best microstructure evidence is FX, not the target assets. Osler's order-book data show **take-profit orders sit exactly on round numbers, which produces reversal**, and **stop-losses sit just beyond them, which produces continuation once crossed**. Continuation after a cross lasts **hours, not days**. The measured size is tiny: about 0.7 bp extra over 15 minutes in DEM/USD.

### Cited Findings
- **Osler order data** (Royal Bank of Scotland order book, 1 Aug 1999 to 11 Apr 2000): 9,655 orders worth more than $55bn in USD/JPY, GBP/USD and EUR/USD. Stop-losses are 43% of orders by volume. Almost 10% of all orders are at rates ending in 00, about 3% at each other 0-ending, and about 2% at each 5-ending. — [NY Fed SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Executed stop-loss buys cluster just **above** 00/50: 14.3% in the [01,10] band vs 6.9% in [90,99]. Stop-loss sells cluster just **below**. Executed take-profits sit **exactly at 00** 9.9% of the time, vs 3.8% for stop-losses. — [SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Implication stated by Osler: round numbers should act as **"partially reflecting barriers"** (take-profit, reversal), and "rates should trend strongly after crossing" them (stop-loss, continuation). — [NY Fed SR125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- **Exact cascade test** (minute quotes from Reuters, DEM, JPY and GBP vs USD, NY hours 9:00-16:00, Jan 1996 to Apr 1998):
  - Round number = rate ending in 00 or 50. "Reach" = within 0.01% of it. "Cross" = beyond it 15 minutes after reaching it.
  - Signed 15-minute move after a cross compared with 10,000 bootstrap sets of 30 arbitrary levels, over 58 ten-day blocks.
  - Bid prices were used for down-moves and ask prices for up-moves.
  - Result: DEM moves **0.061% in 15 minutes after crossing a round number vs 0.054% after an arbitrary number**, with round > arbitrary in 51 of 58 blocks (p<0.001%). — [SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Rates "reverse course relatively frequently upon reaching clusters of take-profit orders". The stop-loss response is larger and lasts longer than the take-profit response, and is "statistically significant for hours, although not for days". Osler says causality is not proven. — [SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Later work (Osler & Savaser) estimates that price-contingent trading could account for over half of the realized excess kurtosis in currency returns. (Search summary.) — [Brandeis WP](https://www.brandeis.edu/economics/RePEc/brd/doc/Brandeis_WP04.pdf)
- A secondary summary describes these effects as real, intraday and small, with direct evidence mostly from FX between about 1996 and 2005. (Practitioner site.) — [indicatoredge simulation](https://indicatoredge.io/static/sims/round-number-orders-2003/index.html)

### Inferences
- **Candidate fixed rule (from Osler, transplanted)**:
  - Level grid: XAUUSD $10 and $50 levels; US500 25 or 50 points; BTC $1,000.
  - Event: price reaches within 0.01% of a level and is beyond it 15 minutes later.
  - Trade: enter in the crossing direction at t+15 minutes and hold for H in {15, 60, 240} minutes.
  - Benchmark: the same statistic at random levels, block-bootstrapped as Osler did.
  - Mirror test: fade at first touch, for the take-profit reflection.
- Expected edge is about **0.7 bp per event** at Osler's FX scale. That is an order of magnitude below a retail CFD spread on gold or indices. Given the memory note that XM costs exceed every edge found so far, an after-cost pass is very unlikely. The test is only worth running as a cheap screen with costs charged.
- Decay: Dorfleitner & Klein (index barriers vanished after publication), Dowling et al. (oil barriers dissipated after the crisis), Lee & Seong (BTC barrier jumping) and the drop in BTC clustering after futures launched all point the same way. These effects are unstable over time.

### Gaps
- No study found reports round-number reversal or continuation returns **after transaction costs** for any asset. No post-2015 intraday study on gold or indices was found. Osler's journal versions (reported as JF 2003 and JIMF 2005) were not verified in this session; I read the NY Fed staff-report versions.
