# Stop-loss and take-profit clustering at FX round numbers (Osler and follow-ups)

Units: Osler reports moves in "hundredths of a percent", i.e. basis points (bp). 1 bp of EURUSD at 1.10 is about 1.1 pip; of USDJPY at 150 it is about 1.5 pip (0.015 yen). Primary texts were read in full (NY Fed PDFs converted with pdftotext); the table columns in the PDF extraction were partly scrambled, so values marked (layout-ambiguous) should be checked against the published PDF before use.

## Q1. Osler (2000, FRBNY Economic Policy Review) "Support for Resistance": level definition, reversal test, measurement

### Takeaway
The levels were not round numbers chosen by Osler but support/resistance levels published daily by six FX firms (Jan 1996 to Mar 1998, DEM, JPY, GBP vs USD). Rates "bounced" off them 60.8% of the time against 56.2% for random levels, a gain of about 4 to 6 percentage points in hit-rate at a 15-minute horizon. No profit or pip test was done.

### Cited Findings
- Data: support/resistance levels published daily by six firms, January 1996 to March 1998. Tested against indicative Reuters quotes sampled every minute, 9 a.m. to 4 p.m. New York time. Pairs: USD/DEM, USD/JPY and GBP/USD. — [Osler 2000, FRBNY EPR 6(2)](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- The published levels are mostly round: more than 70% end in 0, and 96% end in 0 or 5. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Definitions:
  - **Hit:** the bid (ask) comes within 0.01% of a support (resistance) level. 0.00% and 0.02% were also tried as robustness checks.
  - **Bounce:** the rate is still on the near side of the level 15 minutes later. 30 minutes was also tried.
  - **Bounce frequency:** bounces divided by hits.
  - **Null benchmark:** 10,000 sets of artificial levels drawn uniformly within each month's range, scored month by month, with a binomial count of the months in which the published levels beat the artificial ones.
  — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Result: the bounce frequency was 60.8% at published levels and 56.2% at artificial levels. The published levels beat the artificial ones in all 16 firm-currency pairs, and the result was significant at 5% for all but three pairs. Average excess: 4.2 percentage points (pp) for DEM, 5.6 pp for JPY and 4.0 pp for GBP. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- The baseline bounce rate is above 50% for two reasons. One is the negative first-order autocorrelation of quotes. The other is the hit/bounce definition itself: the rate can keep trending slightly past the level and still count as a bounce. — [Osler 2000, endnote 5](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Profitability was explicitly not tested. Osler leaves it, and the claim that trends continue after a "decisive" break, to future research. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Round numbers on their own (and local highs and lows) also predict bounces, but carry less information than some firms' published levels. — [Osler 2000, endnote 8](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)

### Inferences
- The measured effect is a change in hit-rate (about +4 pp) over a 15-minute window. It is not a pip return. A bounce counted this way can still lose money, because the rate may overshoot the level by up to 0.01% before "bouncing".

### Gaps
- The pip size of the typical move after a bounce is not in the EPR article. It is referenced to a separate Osler (2000) working paper, which I did not retrieve.

## Q2. Osler (2003, Journal of Finance 58(5):1791-1819) "Currency orders and exchange rate dynamics": where take-profit and stop-loss orders cluster

### Takeaway
On about 9,700 real customer orders at one bank (Sep 1999 to Apr 2000), take-profit orders cluster exactly on 00. Stop-loss buys cluster 1 to 10 points above 00 and 50, and stop-loss sells 1 to 10 points below them. The ranking of "roundness" is 00 > 50 > other xx0 > xx5. Levels ending 25 or 75 have no special pull.

### Cited Findings
- Publication: Journal of Finance 58(5), 2003, pp. 1791-1819. — [RePEc](https://ideas.repec.org/a/bla/jfinan/v58y2003i5p1791-1819.html)
- Data: 9,667 stop-loss and take-profit orders at a large dealing bank (named in the 2005 paper as the Royal Bank of Scotland), 1 Sep 1999 to 11 Apr 2000. Mix: 43% USD/JPY, 33% EUR/USD and 24% GBP/USD. Over 70% of orders were deleted or closed within one day. — [Osler, FRBNY Staff Report 125 (WP version of JF paper)](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf); bank name: [Osler, FRBNY SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Clustering by last two digits (null = about 1% per digit pair; uniformity rejected far beyond the 0.01% level by an Anderson-Darling test):
  - Levels ending in 00 hold about 8.7% of orders, the largest cluster.
  - Smaller clusters follow at 50, then at other levels ending in 0, then at levels ending in 5.
  - Levels ending in 25 or 75 show no special clustering.
  — [SR 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- Take-profit vs stop-loss at 00: 9.3% of take-profit orders sit exactly at 00, against 4.4% of stop-loss orders. A bootstrap gives marginal significance of 1.1%. When rates rise to an 00 level, about 10.5% of take-profit sell orders are triggered there, against 2.8% of stop-loss buy orders. Hence the reversal ("reflecting barrier") prediction. — [SR 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- Stop-loss asymmetry: 14.4% of stop-loss buy orders sit at levels ending 01 to 10, against 7.4% at 90 to 99, about twice as many. The same asymmetry holds around 50. Stop-loss sells mirror this and cluster just below 00 and 50. Example from the paper: a stop-loss buy at 1.6605 rather than 1.6600. Bootstrap marginal significance is below 5% for 3 of the 4 stop-loss asymmetries (6.4% for the fourth). All take-profit asymmetries have p > 10%. — [SR 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- The 2005 version gives slightly different figures: 14.3% of executed stop-loss buys at [01,10] against 6.9% at [90,99]. About 9.9% of executed take-profit orders sit at 00, against 3.8% of stop-loss orders. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Osler states that the evidence is correlational and cannot prove causation. — [Osler 2003 abstract via search summary of SR 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.html)

### Inferences
- The "just beyond" band is 1 to 10 points (pips on EURUSD, GBPUSD and the like; 0.01 to 0.10 yen on USDJPY), concentrated in the first few points. Osler's own net-flow table uses "within 10 points" as the band.
- The data are 1999-2000 customer orders at one bank, and the pairs are only EURUSD, USDJPY and GBPUSD. AUDUSD, NZDUSD, USDCAD and USDCHF are not covered.

### Gaps
- The exact frequency at each digit (01, 02 ... 10) was not extracted from Table I / Figures 2A-D.

## Q3. Osler (2005, Journal of International Money and Finance) "Stop-loss orders and price cascades": definition, trigger, horizon, effect size

### Takeaway
After a round number (00 or 50) is crossed, the rate moves only about 0.3 to 0.9 bp more over the next 15 minutes than after an arbitrary level is crossed. The effect is statistically strong but tiny in pips. It stays significant for about 1 to 2 hours and is gone at 1 to 2 days. The reversal effect at round numbers fades within 30 minutes.

### Cited Findings
- Published in JIMF in 2005 ([ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0261560604001147)). The working paper is FRBNY SR 150 (July 2002). — [EconPapers](https://econpapers.repec.org/RePEc:fip:fednsr:150); [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Price data: Reuters indicative quotes, one per minute (the last quote at or before each minute), 9 a.m. to 4 p.m. New York time, 2 Jan 1996 to 30 Apr 1998. Pairs: USD/DEM, USD/JPY and GBP/USD. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Definitions:
  - **Round numbers:** rates ending in 00 or 50, e.g. 1.6500 or 123.00/123.50. A separate test uses 00 only.
  - **Reach:** the rate comes within 0.01% of the level.
  - **Cross:** the rate is beyond the level 15 minutes after reaching it. This is defined ex post.
  - **Reversal:** the rate is not beyond the level 15 minutes later.
  - **Move:** the signed log change over the 15 minutes after reaching, positive if the prior trend continues.
  - **Horizon choice:** 15 minutes, based on Yao (1997), in which prices reach their sustained response to a trade after about 16 minutes.
  - **Inference:** 58 non-overlapping 10-trading-day intervals; the round-number statistic is compared with 10,000 sets of 30 arbitrary levels per interval, with a binomial count of the intervals won.
  — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Continuation result (Table V.A), average move over 15 minutes after crossing, round vs arbitrary:

| Pair | Round (bp) | Arbitrary (bp) | Excess (bp) | Intervals won | p |
|---|---|---|---|---|---|
| DEM | 6.08 | 5.37 | +0.71 | 51 of 58 | <0.001% |
| JPY | 6.89 | 5.98 | +0.91 | 33 of 57 | reported 0.000 |
| GBP | 4.92 | 4.59 | +0.33 | 36 of 58 | 0.024 |

  Osler's own example: USD/DEM moves 0.061% in the 15 minutes after crossing a round number and 0.054% after crossing an arbitrary number. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Reversal result (Table V.B): reversal frequency at round numbers was 59.3% against 54.8% for arbitrary levels for DEM (46 of 58 intervals, p < 0.001%). For JPY it was 60.1% against 57.3% (40 of 57, p = 0.002). GBP was not significant (33 of 58, p = 0.179; extracted values 58.1 and 56.6 are layout-ambiguous). — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Crossing vs reversing (Table VI.A), measured as excess over arbitrary levels:
  - At 15 minutes, crossings beat reversals by about 0.8 to 1.3 bp. Example: USD/JPY moves 0.0130% (1.3 bp) more after crossing than after reversing. The excess is positive in 46 of 58 intervals, and p < 0.001% for all three pairs.
  - The excess stays positive at 30 minutes, 1 hour and 2 hours, and for JPY at 1 day.
  - Significance: at 1 hour, DEM 0.024, JPY 0.017, GBP 0.179. At 2 hours, DEM 0.119, JPY 0.017, GBP 0.347. At 1 to 2 days it is not significant.
  - Values for USD/DEM: 1.12 bp (15 minutes), 0.89 bp (30 minutes), 0.57 bp (1 hour), 0.85 bp (2 hours), and -5.23 bp (1 day), -2.53 bp (2 days). JPY and GBP columns are layout-ambiguous.
  — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- 00-only subsample (Table VI.B): qualitatively the same, with lower significance. Reversal results are stronger at 00; continuation results are stronger once 50s are included, matching the order-book pattern. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Duration (Table VIII): the reversal tendency is significant for less than 30 minutes. Continuation after a crossing is significant for at least 2 hours. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Time of day: the effects are stronger in the New York afternoon, the lower-liquidity part of the session. GBP reversal is significant only in the afternoon. No consistent difference between buy and sell sides. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Very large stop-loss orders (at least $50 million): over 62% of their face value is near round numbers. Their average distance from market is 4.25%, against 2.25% for very large take-profit orders (Z = 3.73). — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- Osler says the "average move after crossing" is probably driven mostly by episodes without real cascades. She also says stop-loss orders are not claimed to be the main cause of large moves. — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)

### Inferences
- **Look-ahead in the definition.** "Cross" is defined by where the rate is 15 minutes after reaching the level, so it conditions on the future. The 6 bp "move after crossing" is therefore mostly mechanical. Only the difference from arbitrary levels, about 0.3 to 0.9 bp, is evidence of an effect, and even that difference does not carry over to a rule that enters at the first touch.
- **Size against cost.** An excess of about 0.7 bp is roughly 0.8 pip on EURUSD. That is below a typical retail round-trip spread on majors. This is consistent with the repo's earlier finding that XM costs exceed every edge tested (see memory note broker-costs-kill-holding).

### Gaps
- No pip-denominated profit test, or test net of spread, appears in either Osler paper.
- The per-cell JPY and GBP values in Tables VI and VIII need checking against the clean PDF, because the extraction scrambled the columns.

## Q4. Follow-ups and replications after 2005 (post-2010 data, decay, cost-aware tests)

### Takeaway
I found no peer-reviewed out-of-sample replication of Osler's crossing or reversal tests on post-2010 ECN data, and no test of a round-number rule net of costs. Later work confirms that *price and order clustering* at round digits persists, including on EBS after decimalisation. Whether a *tradable* barrier or cascade effect persists is unestablished.

### Cited Findings
- **Mitchell & Izan (2006)**, JIFMIM 16(4):318-344, on AUD exchange rates: clustering is present, but there is little evidence of psychological barriers (the barrier finding as summarised by later papers). — [UWA repository](https://research-repository.uwa.edu.au/en/publications/clustering-and-psychological-barriers-in-exchange-rates/); [Semantic Scholar](https://www.semanticscholar.org/paper/Clustering-and-psychological-barriers-in-exchange-Mitchell-Izan/04028be029d8e67ef4819c6ac2ade670830a34cf)
- **Sopranzetti & Datar (2002)**, J. Financial Markets 5(4):411-417: FX spot quotes cluster, and the clustering rises with volatility and volume. Indicative quotes end mostly in 0 or 5. This predates Osler 2003/2005 and is about clustering, not barrier behaviour. — [search summary; ResearchGate list](https://www.researchgate.net/publication/4959657_Clustering_and_psychological_barriers_in_exchange_rates)
- **Lallouache & Abergel (2014)**, Physica A 416:488-498, EBS order book for EUR/USD and USD/JPY around a ten-fold tick-size reduction:
  - A large share of limit orders still sit at, or halfway between, the old coarser prices. This creates price barriers where the best quotes linger.
  - Automated traders front-run these clusters by one tick, which shows up as buy orders ending in 1 and sell orders ending in 9.
  - This is post-2010 ECN evidence of clustering. It says nothing about stop-loss orders or returns.
  — [arXiv 1307.5440](https://arxiv.org/abs/1307.5440)
- **Neely & Weller (2003)**, JIMF: rules generated by intraday genetic programs and linear forecasts earn no positive excess return after realistic costs. The authors note that round-number support/resistance rules are hard for their method to generate, so these were not tested directly. — [ScienceDirect](https://www.sciencedirect.com/science/article/abs/pii/S0261560602001018) (via search summary)
- Osler's companion paper "Predictable order flow and exchange rate dynamics" exists on a Georgetown course page and is part of the same 1996-98 / 1999-2000 data programme. — [Georgetown copy](https://faculty.georgetown.edu/evansm1/New%20Micro/olser2.pdf) (not read)
- Practitioner content (not peer-reviewed): TradingView and Tradeciety posts repeat the Osler mechanism as "stop hunts". They add no new data. — [Tradeciety](https://tradeciety.com/the-order-clustering-effect-around-round-numbers) (blog)

### Inferences
- The only post-2010 evidence (EBS) shows clustering persisting alongside algorithms that front-run it by one tick. This suggests any 00/50 effect is now arbitraged at the tick level. That is a hypothesis to test, not a finding.

### Gaps
- **Savin, Weller & Zvingelis (2007):** I could not verify the details in this session. My recollection is that it covers head-and-shoulders patterns in *US stocks* (J. Financial Econometrics), not FX round numbers. Treat it as off-topic until checked.
- No source found for a modern (2010+) replication of the Osler crossing test on minute FX data, nor for any test net of spread. The search was limited (about 15 queries), so this is "not found", not "does not exist".
- The full texts of Mitchell & Izan and of Sopranzetti & Datar were not read; their effect sizes are unknown.

## Q5. The exact mechanical rule a researcher would use

### Takeaway
A faithful but *tradable* version of Osler: define round levels as xx00 and xx50; enter in the breakout direction when price first trades a few points *beyond* the level, where the stop orders sit; exit on time at 15, 30, 60 or 120 minutes; benchmark against random levels from the same day's range. The edge to beat is under 1 bp gross.

### Cited Findings
- The parameters Osler used:
  - Levels: 00 and 50 (00 only as a robustness check).
  - Reach band: 0.01% of price.
  - Horizons: 15, 30, 60 and 120 minutes, 1 day and 2 days.
  - Session: 9:00 to 16:00 New York time.
  - Null: 30 random levels in the day's range, 10,000 draws, 10-day blocks.
  — [SR 150](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr150.pdf)
- The stop-loss band is 1 to 10 points beyond the level, with stop-loss buys above and stop-loss sells below. — [SR 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)

### Inferences (proposed rule, not from the literature verbatim)
- **Continuation (cascade) rule, the one fixed rule to test:**
  - **Levels:** x.xx00 and x.xx50 (USDJPY: xxx.00 and xxx.50).
  - **Entry:** on an M1 bar whose high (low) first trades at least k = 3 pips above (below) a level that the previous bar closed below (above). Enter long (short) at level ± k pips. Model the fill at that price plus slippage, not at the bar close.
  - **Exit:** time stop at 30 minutes (the best-supported horizon, significant for all three pairs). Run 15, 60 and 120 minutes as pre-registered sensitivities only.
  - **Protective stop:** back on the near side of the level, i.e. the level ∓ 3 pips. The cascade thesis is void if price falls back through the level.
  - **Filters:** one trade per level per day; skip the first 15 minutes after scheduled macro releases (Osler's data excluded the pre-9 a.m. New York announcement window).
  - **Benchmark:** the same rule at random levels from the same day's range.
- **Reversal (take-profit) rule:** fade the first touch within 0.01% of an 00 level, with a 15-minute exit and a stop 5 to 10 pips beyond. The literature's support is weaker: the effect lasts under 30 minutes and is not significant for GBP.
- **Cost bar:** the gross excess Osler found is about 0.3 to 0.9 bp over 15 minutes. A rule should be considered dead unless its mean net of the broker's actual spread and commission is positive. Spread alone on retail majors (about 1 to 2 pips) is larger than the documented effect, so a fail is the prior.
- **Pair coverage:** AUDUSD, NZDUSD, USDCAD and USDCHF have no Osler evidence. Treat them as out-of-sample pairs, which helps the test.
