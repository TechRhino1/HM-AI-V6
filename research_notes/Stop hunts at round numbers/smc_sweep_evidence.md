# Evidence for liquidity-sweep / stop-hunt / SMC-ICT reversal setups

Research date: 2026-12-09. Status labels used below: **[PEER-REVIEWED]**, **[CENTRAL BANK WP]** (staff report or policy review, edited but not refereed like a journal), **[PREPRINT]** (SSRN/arXiv, unrefereed), **[PRACTITIONER]**, **[MARKETING/FORUM]**.

## Is there any peer-reviewed or working-paper test of SMC/ICT concepts (order blocks, FVG, liquidity sweeps)?

### Takeaway
No peer-reviewed test exists. The only systematic test found is an unrefereed SSRN preprint on G10 FX (Mahadzva 2026). It found no evidence that ICT/SMC works as taught. Its three liquidity-sweep rules predicted **continuation, not reversal**, in 65 of 66 fold selections. The other SMC "evidence" is unrefereed or vendor material with no costs, no baseline and no out-of-sample test.

### Cited Findings
- [PREPRINT] Mahadzva (2026), "Smart Money or Costly Folklore? A Systematic Evaluation of ICT/Smart-Money-Concepts Trading Rules in G10 FX", SSRN 7430998. The abstract snippet says "We find no evidence that ICT/SMC concepts work as literally taught". Three independently built liquidity-sweep rules agree, in 65 of 66 combined fold selections, that a swept level predicts continuation, not the textbook reversal — [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7430998) (abstract seen only as a search snippet; the page returned 403 to the fetcher).
- [PREPRINT, via secondary summary] Mahadzva's design: six mechanically coded rules on intraday EURUSD, GBPUSD, AUDUSD and USDJPY, tested with walk-forward, bootstrap, permutation and holdout tests. The best result was a *faded* (inverted) CHoCH/FVG rule on EURUSD 1h: p = 0.0192, +19.3% on 60 holdout trades, profit factor 1.50. It **fails** a Deflated Sharpe Ratio check — [ThorTradeCopier summary](https://thortradecopier.com/blog/does-ict-smart-money-concepts-work). This is a vendor blog (it sells a trade copier) and has not been checked against the PDF.
- [PREPRINT, via secondary summary] Bindra (2026), SSRN: a 78.0% win rate and +265.0R on 473 fair-value-gap trades in gold and three FX pairs, 2025 only. The abstract mentions no out-of-sample test, no random baseline and no transaction costs — [ThorTradeCopier summary](https://thortradecopier.com/blog/does-ict-smart-money-concepts-work).
- [PREPRINT, protocol only] Rehan, "Liquidity Sweeps and Post-Sweep Acceptance in BTC", SSRN 7557779. The paper is a pre-registered protocol and reports **no empirical results**. Its hypothesis is that the sweep alone carries little directional information and that post-sweep "acceptance" adds information — [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7557779) (search snippet).
- [Secondary] A Crossref search on 27 Sep 2026 found no journal article that tests ICT/SMC, only the SSRN preprints — [ThorTradeCopier](https://thortradecopier.com/blog/does-ict-smart-money-concepts-work).
- [Secondary, own simulation] On a 1,000,000-bar random walk, 83.4% of bullish FVGs were revisited within 20 bars, against 83.5% for random levels. FVG win rate was 50.2% against 50.1% for random entries. The "gaps get filled" claim is therefore what a random walk produces anyway — [ThorTradeCopier](https://thortradecopier.com/blog/does-ict-smart-money-concepts-work).
- [Journal, conceptual] IESRJ, "How Smart Money Sweeps Liquidity from Retail Investors". A behavioural/microstructure essay with no quantitative test found — [IESRJ](https://iesrj.com/archive-sub?detail=HOW_SMART_MONEY_SWEEPS_LIQUIDITY_FROM_RETAIL_INVESTORS_A_MICROSTRUCTURE_AND_BEHAVIORAL_FINANCE_PERSPECTIVE).
- [MARKETING/FORUM] Self-reported Pine Script OB+FVG strategy: profit factors of 1.09–1.61 on BTC, EURUSD, XAUUSD and S&P 500 1h. The author says forward tests trail backtests by 15–25%. Anonymous, with no data verification — [dev.to](https://dev.to/isabelle_dubuis_d858453d7/ict-order-block-fvg-strategy-in-pine-script-v5-backtest-results-full-code-l5c).
- [PRACTITIONER] ICT/SMC is "a vocabulary", not a strategy, until its rules are made mechanical — [ForexTester](https://forextester.com/blog/ict-smc-backtesting-one-repeatable-setup/).

### Inferences
- The only multi-test, out-of-sample evaluation says that, if a sweep predicts anything, it predicts the **opposite** of the SMC claim. That fits Osler's mechanism: stops clustered beyond a level, once triggered, extend the move (see the next section).
- The one surviving SMC-flavoured signal is a *faded* CHoCH/FVG on one pair and one timeframe with 60 trades, and it fails a deflated-Sharpe check. That is a multiple-testing artefact until replicated.

### Gaps
- Could not read the Mahadzva or Rehan PDFs (SSRN returned 403). Cost assumptions, timeframes, sweep definitions and the per-pair numbers are therefore unverified beyond the secondary summary.
- Found no test of SMC on gold, indices or crypto beyond the unrefereed Bindra preprint (gold, no costs).

## Academic tests of support/resistance, breakout failure and reversal (Osler, Brock-Lakonishok-LeBaron, Chang & Osler, previous-day high/low)

### Takeaway
The strongest evidence is Osler's FX work [CENTRAL BANK WP and PEER-REVIEWED]. Published intraday S/R levels make the price **stop** (bounce) more often than random levels: 60.8% against 56.2% at 15 minutes. Once a level is **penetrated**, stop-loss orders clustered just beyond it predict **momentum (continuation)**, not reversal. None of this work tests a tradable rule net of costs. Earlier breakout studies (Brock et al. 1992 on S&P daily; Curcio et al. 1997 on intraday FX) found breakouts not reliably profitable after costs.

### Cited Findings
- [CENTRAL BANK WP] Osler (2000), "Support for Resistance: Technical Analysis and Intraday Exchange Rates", FRBNY *Economic Policy Review* 6(2). Data: S/R levels published by 6 firms, 1996–98, for DEM, JPY and GBP, with 1-minute quotes from 9am to 4pm NY. A "hit" is a quote within 0.01% of the level. A "bounce" is the price still on the near side 15 minutes later. Rates bounced off published levels **60.8%** of the time against **56.2%** for 10,000 sets of arbitrary levels. Published levels beat arbitrary ones in all 16 firm-currency pairs, significant at 5% in 13 of 16. The edge was +4.2pp (mark), +5.6pp (yen) and +4.0pp (pound). Firms' own "strength" ratings had no predictive value. The paper explicitly **does not test profitability**: "an appropriate subject for future research" — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)
- Same paper: even arbitrary levels bounce more than 50% of the time. Osler attributes this to quote noise (negative first-order autocorrelation) and to the definition itself. The *absolute* bounce rate is a measurement artefact, and only the ~4–5pp excess is informative — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)
- Same paper: some of the predictive power comes from round numbers and local highs/lows (Osler 2000 companion work). Over 70% of published levels end in 0 and 96% end in 0 or 5 — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)
- [Cited inside Osler 2000] Curcio et al. (1997) found that "prices move rapidly once S/R is breached" is **not true on average** for intraday currencies, though it may hold in strong trends. Brock et al. (1992) found trading-range breaks work on daily S&P 500, but profits may not cover transaction costs — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)
- [PEER-REVIEWED] Osler (2003), "Currency Orders and Exchange Rate Dynamics: An Explanation for the Predictive Success of Technical Analysis", *Journal of Finance* 58(5):1791–1819, using ~9,700 stop-loss and take-profit orders at a large dealing bank (Sep 1999 to Apr 2000). **Take-profit orders cluster at round numbers**, which explains reversals *at* levels. **Stop-loss orders cluster just beyond round numbers**, which explains momentum *after* levels are crossed — [RePEc](https://ideas.repec.org/a/bla/jfinan/v58y2003i5p1791-1819.html); [FRBNY SR125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- [Secondary figure] In Osler's order data, executed stop-loss buys were 14.4% just above round numbers against 7.4% just below — [ThorTradeCopier summary](https://thortradecopier.com/blog/does-ict-smart-money-concepts-work)
- [PEER-REVIEWED, JIMF 2005 / FRBNY SR150] Osler, "Stop-loss orders and price cascades in currency markets". Stop-loss-triggered moves are larger and last longer than take-profit moves; results are significant for hours, not days. Stop-loss orders are not necessarily the main cause of large moves — [FRBNY SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf); [conference draft](https://icmaif.soc.uoc.gr/Year/8conf/docs/Osler-Price%20Cascades-03-03.doc)
- [PEER-REVIEWED] Chang & Osler (1999, *Economic Journal*; cited in Osler 2000 as 1998): a head-and-shoulders rule was profitable for USD/DEM and USD/JPY but **not** for four other USD pairs — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)
- [PEER-REVIEWED, via secondary] Kudryavtsev (2013), *Economics Letters*, DJIA stocks 2002–2011: next-day returns revert after end-of-day moves (high-to-close vs low-to-close). This is related to, but is **not**, a previous-day high/low test — [TradingView write-up](https://www.tradingview.com/ideas/endoftheday)
- [PREPRINT] Mesfin (2026), arXiv 2605.04004, 5-min MNQ futures 2021–2025, 14 OHLCV signal families with walk-forward OOS: a **null result**. An opening-range pullback entry was stopped out 80.7% of the time, which the paper reads as mostly catching breakout *failures* — [arXiv](https://arxiv.org/abs/2605.04004)
- [PRACTITIONER] A pre-registered opening-range breakout on NQ futures, replicated with real orders, failed out of sample (Sharpe −0.31 in one variant) — [QuantConnect forum](https://www.quantconnect.com/forum/discussion/21814/opening-range-breakout-on-nasdaq-100-futures-pre-registered-replicated-with-real-orders-failed-out-of-sample/)
- [PREPRINT] Zarattini & Barbon: opening-range breakout on 7,000+ US stocks. It cites a Taiwan index futures study (2007–2018) where adding a stop loss improved profitability. This concerns ORB *continuation*, not a false-breakout fade — [Univ. St. Gallen PDF](https://www.alexandria.unisg.ch/server/api/core/bitstreams/3c2989c4-688d-4d78-8a71-f02690990d51/content)

### Inferences
- Osler's two findings pull in opposite directions for a "sweep". *Approaching* a level, take-profits favour a stall. *Through* the level, the clustered stops favour acceleration. An SMC sweep (a wick through, then a close back inside) is the case where the stops were filled and the price came back anyway. No paper isolates that conditional case. Mahadzva's continuation result suggests the stop-cascade side dominates.
- Osler's bounce edge is measured on a 15-minute direction call with no costs, using 1996–98 indicative quotes. A 4–5pp hit-rate excess over a ~56% base is small next to retail CFD spreads. Profitability is not established.
- No academic paper was found on previous-day high/low *breakout failure* specifically.

### Gaps
- No peer-reviewed opening-range *false-breakout fade* test on index futures was found.
- No academic test of session high/low (Asia range, London open) sweeps was found.
- Did not obtain Curcio et al. (1997) or Brock et al. (1992) numbers directly; both are cited via Osler (2000).

## Rigorous practitioner backtests (Quantpedia, Robot Wealth, Turtle Soup) with costs and out-of-sample tests

### Takeaway
The only systematic Turtle Soup test found (Oxford Capital Strategies: 42 futures, 1980–2011, swept parameters, with and without $100 round-turn costs) rated it **D**, the lowest grade on its A–D scale. No Quantpedia or Robot Wealth page testing a false-breakout fade was found. Other practitioner fade tests are gross-positive at best and "not ready for live trading" after costs.

### Cited Findings
- [PRACTITIONER] Turtle Soup rules (Connors & Raschke, *Street Smarts*, 1995). Longs need a new 20-bar low, with the prior 20-bar low at least 3 bars (some versions 4) earlier and the close at or below the prior low. Entry is a buy stop at the prior 20-bar low on the next bar. The Plus-One variant lets the reclaim happen one session later — [LuxAlgo concept page](https://www.luxalgo.com/library/concept/turtle-soup.md); [TradingView script](https://www.tradingview.com/script/28gN99Tw-Turtle-Soup-Indicator)
- [PRACTITIONER] Oxfordstrat test: 42 futures markets (commodities, currencies, rates, equity indices), 1980–2011. Channel length 10–100 and time exit 1–40 days were swept, with an ATR(20)×6 stop and a quick exit one tick beyond the prior bar. Two runs: $0 costs and $100 round turn. Overall grade **D** on their A–D scale. Exact PF, Sharpe and win-rate figures are only in chart images. No out-of-sample split is described — [Oxfordstrat](https://oxfordstrat.com/?p=5614)
- [PRACTITIONER] Crude-oil false-breakout fade 2010–2024 with a volume filter: "interesting but still not ready for live trading or capable of handling the associated costs" — [Benzinga](https://www.benzinga.com/trading-ideas/technicals/25/05/45202553/is-the-false-breakout-strategy-worth-using-on-crude-oil-futures)
- [PRACTITIONER] 13 popular rules graded on 6 years of data: all 13 failed. One mean-reversion rule was gross-positive and net-negative over thousands of OOS trades — [dev.to](https://dev.to/tessen/we-graded-13-famous-trading-strategies-on-6-years-of-data-all-13-failed-26o4)
- [PRACTITIONER] Crypto breakout study on 546 perpetuals with 22 bps round-trip costs and walk-forward testing: the volume-spike edge fell from 63.2% (23 symbols) to 49.5% (546 symbols) — [search summary, breakoutos](https://breakoutos-com.pages.dev/blog/research-false-breakout-filters) (secondary, unverified)
- [MARKETING/FORUM] TradingView "Turtle Soup + RSI/ADX/FVG" scripts claim better results. These are author modifications with in-sample-only claims — [TradingView](https://www.tradingview.com/script/32Y7ZsaN-Grok-Claude-Turtle-Soup-Strategy)
- [Secondary] Quantpedia notes that published anomalies return ~26% less out of sample. No Quantpedia sweep or false-breakout strategy was found — [Quantpedia](https://quantpedia.com/?p=46275)

### Inferences
- Turtle Soup is the closest published, mechanical "sweep of a prior low then reclaim" rule. Its only broad multi-market test found nothing worth trading.

### Gaps
- Could not read the Oxfordstrat figure values (images only).
- Connors & Raschke's original book statistics were not found online. The book shows examples rather than a systematic test, but this is unverified.
- No Robot Wealth article on this topic was found.

## Stop-hunting by dealers or market makers, and crypto liquidation cascades: does it happen, and can public bars predict it?

### Takeaway
Stop *clustering* and stop-triggered *cascades* are well documented in FX (Osler). Deliberate client-stop triggering by bank traders was documented by the UK FCA in the 2014 FX enforcement cases (seen here only via a secondary source). Crypto liquidation cascades are real, but no study shows a predictable post-cascade **reversal** from public bars. One preprint finds the warning signature changes from event to event, and a brokerage study finds weak 30-day returns after big liquidation days.

### Cited Findings
- [PEER-REVIEWED/CB WP] Stop-loss orders contribute to rapid, self-reinforcing currency moves. Responses are significant for hours, not days — [FRBNY SR150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- [Secondary] The UK FCA found traders at some banks "tried to trigger their own clients' stop loss orders" for the bank's benefit. Not verified against the FCA final notices — [BabyPips](https://www.babypips.com/learn/forex/is-forex-rigged)
- [Regulatory, via secondary] The CFTC case against retail broker FXDD concerned asymmetric slippage (fills kept when favourable to the broker, requoted otherwise), not stop hunting as such — [BabyPips](https://www.babypips.com/learn/forex/is-forex-rigged)
- [PREPRINT] arXiv (Jul 2026), seven Bitcoin crashes: no single price, leverage or order-flow metric warned before every cascade. The price signature was present in 5 of 7, absent in the Feb and Oct 2025 tariff-news events, and inverted in Aug 2024 — [CryptoSlate summary](https://cryptoslate.com/new-bitcoin-study-shows-the-strongest-recurring-liquidation-warning-signs-cannot-warn-of-an-individual-crash/)
- [PRACTITIONER/broker research] K33: after the top 5% of liquidation events, BTC returned 0.78% over 30 days on average, against a typical 5.9%. This shows **weak follow-through, not a reliable bounce** — [The Block](https://www.theblock.co/post/372115/whats-next-after-cryptos-fourth-largest-long-liquidation-event-of-2025)
- [PRACTITIONER] Oct 2025 crash: high leverage plus exchange auto-deleveraging produced a margin-driven liquidation spiral. The analysis is structural, with no post-event return test — [FTI Consulting](https://www.fticonsulting.com/insights/articles/crypto-crash-october-2025-leverage-met-liquidity)

### Inferences
- A retail CFD trader at XM trades against the broker's own book. Interbank stop-hunting evidence (Osler, FCA) concerns bank-held client orders, so it does not map directly to retail CFD price feeds.
- "Stops are clustered beyond round numbers and swing points" is the one well-supported premise. The evidence says triggering those stops tends to *extend* the move for hours.

### Gaps
- Not found: any study showing that dealer stop hunts can be identified from public OHLC bars after the fact.
- Not found: a peer-reviewed post-liquidation-cascade reversal study for crypto. The arXiv preprint was seen only through a news summary.

## The single most testable sweep-reversal rule with any published positive evidence

### Takeaway
No sweep-reversal rule has positive evidence net of costs out of sample. The rule with the most published support is **Turtle Soup** (book claim only; the systematic test graded it D). The *academic* positive evidence (Osler 2000) supports a bounce **at** a level, not a fade **after** a wick through it. Osler 2003 and the Mahadzva preprint both point to continuation after penetration. If one rule is pre-registered, the cleanest is daily Turtle Soup, as below, with the continuation direction as the stated alternative hypothesis.

### Cited Findings
- Exact Turtle Soup (long side; mirror for shorts), from Connors & Raschke as summarised — [LuxAlgo](https://www.luxalgo.com/library/concept/turtle-soup.md); [Oxfordstrat](https://oxfordstrat.com/?p=5614):
  1. Today's low is a new 20-bar low.
  2. The previous 20-bar low was set at least 3 bars before today (some versions say 4).
  3. Place an entry buy stop at the previous 20-bar low, valid for today/next bar. The trade is entered only if price trades back up through the old low. For the Plus-One variant, the close must be at or below the old low and the buy stop is placed the next day.
  4. Initial stop one tick below today's low. Exit after a 2–3 bar trailing period, or by time exit (Oxfordstrat swept 1–40 days).
- Osler-style "bounce at level" alternative (an academic positive, but gross and 15-min only): a hit is defined as price within 0.01% of the level, and a win as price still on the near side 15 min later. The edge was +4–5pp over random levels in 1996–98 FX — [FRBNY PDF](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.html)

### Inferences
- With the cost history in the existing memory notes (XM spreads ate every edge found, and ORB needed ~25% of XM cost), the realistic prior for an intraday sweep-reversal on XM is negative. A daily Turtle Soup has fewer trades and larger targets, so costs bite less. That is the only version worth a pre-registered test.
- Test both directions (fade and continuation) against a random-level baseline, as Osler and Mahadzva did. Otherwise a "sweep" edge cannot be told apart from bar-noise mean reversion.

### Gaps
- No exact published net-of-cost OOS statistics exist for any sweep-reversal rule in FX, gold, indices or crypto. This is the central gap.
