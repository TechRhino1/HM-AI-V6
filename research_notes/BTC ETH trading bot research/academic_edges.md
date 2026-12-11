# Academic evidence on BTC/ETH trading edges that survive costs out of sample

Scope note: 21 tool calls (searches plus fetches). Several primary PDFs could not be fetched: the NBER PDF of Liu & Tsyvinski was down, the Reading eprint of Shen/Urquhart/Wang was unreachable, and the arXiv 2510.14435 PDF was compressed. Where only an abstract or search snippet was available, it is marked "(snippet)". Numbers not verified in a source are listed under Gaps, not stated as fact.

## Q1. Which edges survived out of sample, after publication, and with ~5-30 bps round-trip costs?

### Takeaway
None of the edge families has clean, peer-reviewed evidence of surviving out of sample, after publication and after ~5-30 bps costs for BTC/ETH alone in 2024-2026. The strongest documented edges are BTC time-series momentum at daily to weekly horizons (it survives costs but is concentrated in bull markets) and perpetual-futures carry (very high historical Sharpe, but documented to decay in 2024 and turn negative in 2025). Simple technical rules had no out-of-sample predictability for Bitcoin in the main reality-check-style study. Microstructure, ML and sentiment results are mostly gross-of-cost or in-sample.

### Cited Findings
**Time-series momentum / trend**
- Liu & Tsyvinski, "Risks and Returns of Cryptocurrency", Review of Financial Studies 34(6), 2689-2727 (2021): significant time-series momentum at daily and weekly horizons. The effect is weaker for Ethereum than for Bitcoin and Ripple (snippet; magnitudes not retrieved) — [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3226806); [NBER w24877](https://www.nber.org/system/files/working_papers/w24877/w24877.pdf?msclkid=8088a54cae9f11ec9eea1d9e9097e0a0)
- Han, Kang & Ryu (AUT working paper) test time-series and cross-sectional momentum under transaction costs and daily price fluctuations. Many momentum portfolios that pass simple t-tests fail after costs, but time-series momentum evidence stays strong. Buying the market when it rises and shorting it when it falls gives negative profits in most cases, so time-series momentum is concentrated in bull markets; the short side does not pay (snippet) — [Han, Kang & Ryu PDF](https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf)
- Borri, Liu, Tsyvinski & Wu, "Cryptocurrency as an Investable Asset Class: Coming of Age" (arXiv 2510.14435, data Dec 2013 to Sep 2025). These results are cross-sectional, not BTC time-series. Weekly long-short 2-week momentum (CMOM) earns 0.026 (t=3.89) on the full sample and 0.021 (t=3.70) after 2020, a mild decline. 12-week and 24-week momentum are insignificant in both samples. Size and value premia weakened after 2020 (CSIZE -0.023 to -0.009; CVALUE -0.035 to -0.023). The paper cites Fieberg et al. (2024): across 20,736 research designs and 43 sorting variables, only size and momentum are robust — [arXiv HTML](https://arxiv.org/html/2510.14435v4)
- AdaptiveTrend (arXiv 2602.11708, non-peer-reviewed): reports Sharpe 2.41 on 150+ crypto perpetual pairs after a 4 bps taker fee, slippage and funding. It says a 6-hour horizon gives the best balance of signal and cost. Treat with caution (small firm, many pairs, not BTC-only) — [arXiv 2602.11708](https://arxiv.org/html/2602.11708v1)
- A 2020 arXiv Bitcoin trend-following paper reports strong walk-forward returns but assumes negligible fees, spread, slippage and impact, so it overstates net results (snippet) — [arXiv 2009.12155](https://arxiv.org/pdf/2009.12155v1.pdf)
- CTREND, a cross-sectional crypto trend factor in JFQA, is reported to survive transaction costs. It is not a BTC time-series rule (snippet) — [Cambridge/JFQA](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/S0022109024000747)

**Technical rules and data snooping**
- Hudson & Urquhart, "Technical trading and cryptocurrencies", Annals of Operations Research (2021), test about 15,000 rules with stationary-bootstrap p-values (Sullivan, Timmermann & White lineage). Rules show significant in-sample predictability in every cryptocurrency, but **there is no predictability for Bitcoin in the out-of-sample period**; some remains in other coins (snippet) — [Springer](https://link.springer.com/article/10.1007/s10479-019-03357-1); [Reading repository](https://centaur.reading.ac.uk/85715)
- A Glasgow PhD thesis finds moving-average rules beat buy-and-hold but warns the profitability may come from data-snooping bias (snippet) — [Glasgow thesis](https://theses.gla.ac.uk/82986/1/2021WeiMingzhePhD.pdf)
- Another study is titled "Are simple technical trading rules profitable in bitcoin markets?" (International Review of Economics & Finance vol. 93, 2024); its verdict was not retrieved — [RePEc](https://ideas.repec.org/a/eee/reveco/v93y2024ipbp858-874.html)

**Perpetual-futures carry / funding**
- Schmeling, Schrimpf & Todorov, "Crypto Carry", BIS WP 1087 (Apr 2023; a Management Science version is listed but unconfirmed). Carry can reach about 60% p.a. and varies strongly over time. It is driven by leveraged retail demand and scarce arbitrage capital. Carry partly predicts crash risk and futures liquidations — [BIS WP 1087](https://www.bis.org/publications/working-paper-1087-crypto-carry.pdf); [SSRN](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4268371)
- Decay: Borri et al. replicate the strategy (short perp, long spot) over Aug 2020 to May 2025. Annualised Sharpe is 6.45 on the full sample; **from 2024 it falls to 4.06 and it turns negative in 2025**. Mean funding return is about 8% with 0.8% volatility, and profit is mostly funding-driven — [arXiv 2510.14435](https://arxiv.org/html/2510.14435v4)
- Christin, Routledge & Soska, "The Crypto Carry Trade" (CMU): in-sample annual Sharpe 7-10 (snippet) — [CMU PDF](https://www.andrew.cmu.edu/user/azj/files/CarryTrade.v1.0.pdf)
- He, Manela, Ross & von Wachter, "Fundamentals of Perpetual Futures": deviations from no-arbitrage prices are larger than in FX, comove across coins, and **shrink over time** as markets mature (snippet) — [arXiv 2212.06888](https://arxiv.org/html/2212.06888v5)
- Conflict: a third-party Substack replication says its funding-carry rule earned only about 30% of its return from funding and the rest from price. This contradicts the "mostly funding" finding above, and it is not peer-reviewed — [Delphic Alpha](https://delphicalpha.substack.com/p/strategy-crypto-funding-carry-makes)

**Intraday momentum**
- Shen, Urquhart & Wang, "Bitcoin intraday time-series momentum", Financial Review (2022): the first half-hour return predicts the last half-hour return, in sample and out of sample, across 5 exchanges, with volume used to define the "trading day". Predictability is strongest in high-volume or high-volatility sessions, and is attributed to liquidity provision (snippet; magnitudes and costs not retrieved) — [Birmingham record](https://research.birmingham.ac.uk/en/publications/bitcoin-intraday-time-series-momentum/); [Reading record](https://centaur.reading.ac.uk/100181)

**Seasonality**
- "Quiet weekends in a market that never closes" (Zenodo preprint, not peer-reviewed): the weekend-weekday gap did not change after the US spot ETF launches (BTC +0.09 pp, 95% CI -0.18 to 0.35). Most of the shift to quieter weekends happened in 2022-2023, before the ETFs (snippet) — [Zenodo](https://zenodo.org/records/24443865)
- A 2014-2024 study finds no detectable weekend-weekday gap in mean BTC returns, but lower weekend volatility and volume (snippet) — [ResearchGate](https://www.researchgate.net/publication/396418897_Bitcoin's_Weekend_Effect_Returns_Volatility_and_Volume_2014-2024)
- Earlier day-of-week work (2019) found higher Friday returns and higher Thursday volatility. Later samples do not support this (snippet) — [ResearchGate](https://www.researchgate.net/publication/329516639_Bitcoin_and_the_Day-of-the-Week_Effect)
- arXiv 2612.02319 (Dec 2026): options flow in spot crypto ETFs does not predict the weekend, per the title's "pre-specified null" — [arXiv 2612.02319](https://arxiv.org/html/2612.02319)
- ETF era: BTC and ETH variance and volume are more concentrated in US hours since the ETF launch. This was seen in Kraken data and in 6 of 7 other assets, per secondary press coverage. Kaiko found a record share of US-hours volume in 2024. This is about volume and volatility, not return predictability — [CryptoSlate](https://cryptoslate.com/crypto-never-closes-but-bitcoin-ethereum-xrp-and-solana-now-move-on-wall-street-time/); [Bloomberg](https://www.bloomberg.com/news/articles/2024-05-21/share-of-bitcoin-volume-during-us-market-hours-surges-to-record)
- Espel, "Impact of US Bitcoin ETF Introduction on BTC and ETH Intraday Regime Seasonality" (SSRN 4779488): studies intraday liquidity regimes before and after the ETFs; findings not retrieved — [SSRN](https://papers.ssrn.com/abstract=4779488)
- Quantpedia/NYDIG blog analyses describe overnight and US-hours return patterns (not peer-reviewed; numbers not retrieved) — [Quantpedia](https://quantpedia.com/how-to-profitably-trade-bitcoins-overnight-sessions/); [NYDIG](https://nydig.com/research/the-temporalities-of-bitcoin-returns)

**On-chain**
- Liu, Tsyvinski & Wu (2021), cited in Borri et al.: new-address growth explains about 8% of crypto return variation (over 10% for the largest coins). Prices react sharply to weekly adoption data with **no post-announcement drift**, so there is nothing left to trade after the release — [arXiv 2510.14435](https://arxiv.org/html/2510.14435v4)
- arXiv 2411.06327: USDT net inflow to exchanges positively forecasts BTC and ETH returns, but **BTC net exchange inflow does not significantly forecast BTC returns** (snippet) — [arXiv 2411.06327](https://arxiv.org/abs/2411.06327)
- Grobys, Näsman & Sandretto (Vaasa): MVRV Z-score is the best of 3 on-chain rules across BTC cycles. The evidence is mainly cycle-level with few independent observations, so this is a holding-period timing signal, not a trading edge (snippet) — [Vaasa repository](https://osuva.uwasa.fi/bitstreams/6575b90c-6140-44e7-a798-011a1793d134/download)
- Glassnode feature discovery: selects features on 2017-2023 and holds out 2024-2025. Industry research, not peer-reviewed — [Glassnode](https://research.glassnode.com/systematic-feature-discovery-for-digital-assets/)

**Order flow / microstructure**
- arXiv 2602.00776 ("Explainable Patterns in Cryptocurrency Microstructure"; Binance Futures, Jan 2022 to Oct 2025, 1-second data, **3-second** mid-price return target; CatBoost on order-flow imbalance, spread and VWAP-to-mid). Gross results for **BTC**: taker annualised return 0.13 (IR 0.25) versus maker 2.93 (IR 5.47). The taker edge appears only in small coins (ETC, ENJ, ROSE). Fee-adjusted numbers are not reported, and latency is excluded, so the authors call the results an upper bound — [arXiv 2602.00776](https://arxiv.org/html/2602.00776v1)
- Scaillet, Treccani & Trevisan (Mt. Gox data): order-flow imbalance, aggressive traders and spread widening predict jumps (snippet) — [arXiv 1704.08175](https://arxiv.org/pdf/1704.08175)

**ML / RL**
- Gort et al. (arXiv 2209.05559): deep-RL crypto papers often report inflated backtests from overfitting. They propose a probability-of-overfitting test (López de Prado lineage); in their 10-coin test, less overfit agents earned higher returns (snippet) — [arXiv 2209.05559](https://arxiv.org/pdf/2209.05559)
- Fang et al., "Cryptocurrency Trading: A Comprehensive Survey", Financial Innovation (2021): 146 papers (2013 to Jun 2021); no focus on costs found in excerpts — [Springer](https://link.springer.com/article/10.1186/s40854-021-00321-6)
- A 2025 systematic review in Discover Artificial Intelligence says earlier reviews focused on architectures rather than performance and risk — [Debrecen repository](https://dea.lib.unideb.hu/bitstreams/bb730ee3-25c5-4cd5-bfbf-c460c2933df6/download)
- A 2026 AI-in-markets survey (arXiv 2609.04917) cites equity evidence that costs disproportionately erode high-turnover strategies (Novy-Marx & Velikov 2016) — [arXiv 2609.04917](https://arxiv.org/pdf/2609.04917)

**Volatility management**
- Man Group (non-academic; Harvey et al. 2018 method): volatility-scaling BTC adds about 0.40 Sharpe regardless of the estimator's speed, and improves expected shortfall — [Man Group](https://www.man.com/insights/crypto-too-hot-to-handle)

**Sentiment / LLM**
- ChatGPT-4o daily X/Twitter sentiment has strong explanatory power for BTC returns in time-series regressions (China Finance Review International); no cost-aware out-of-sample backtest is shown (snippet) — [Emerald CFRI](https://www.emerald.com/cfri/article/doi/10.1108/CFRI-05-2024-0278/1301717/Decoding-market-sentiment-the-power-of-ChatGPT-in)
- SentiStack (MDPI BDCC) reports Sharpe 3.91 with DeepSeek sentiment plus LSTM. Costs and out-of-sample design are unclear, so treat it as a likely overfit headline (snippet) — [MDPI](https://www.mdpi.com/2504-2289/9/6/161)
- An earlier review found no evidence that sentiment-based predictions earn significant returns (2015-era) — [arXiv 1506.01513](https://arxiv.org/pdf/1506.01513)

### Inferences
- BTC time-series momentum is the only family with peer-reviewed support and a cost-aware test. Even there the profit comes from being long in uptrends; long-short or short-side trend on BTC is not supported.
- Carry is the best-documented large edge, but it is a funding-capture trade (perp short plus spot long). It is not available as a directional CFD position, and its 2024-2025 decay is documented.
- At the 3-second horizon, the BTC order-flow edge exists only for makers. A taker paying ~5-30 bps round trip cannot capture it, since gross taker results for BTC are near zero.
- Reality-check-style evidence (Hudson & Urquhart) and the overfitting critique (Gort et al.) suggest that most published technical, ML and sentiment Sharpe ratios on BTC will not survive true out-of-sample testing.

### Gaps
- Exact Liu & Tsyvinski momentum magnitudes (bps/week) were not retrieved; the NBER PDF was unavailable.
- Detzel, Liu, Strauss, Zhou & Zhu (moving-average rules on Bitcoin, reportedly Financial Management 2021) were not found in searches, so their numbers are unverified.
- Grobys's momentum and technical-rule papers were not retrieved.
- Shen/Urquhart/Wang effect size, out-of-sample R², and net-of-cost results were not retrieved. No post-2022 or post-ETF replication of crypto intraday momentum was found.
- No peer-reviewed study was found showing hour-of-day *return* predictability for BTC/ETH that survives costs after Jan 2024.
- No peer-reviewed HMM-regime study for BTC with net-of-cost results was found.
- No study was found that tests funding rates as a *directional* predictor of spot returns. SST show carry predicts crash and liquidation risk, not returns.

## Q2. Which edges require overnight or multi-day holding (CFD swap matters) vs intraday only?

### Takeaway
Most of the edges with real evidence are multi-day: time-series momentum (daily-weekly, long bias), carry (continuous holding), on-chain/MVRV (weeks to months) and volatility scaling (continuous). Intraday-only candidates are intraday half-hour momentum (no cost evidence), hour-of-day seasonality (volume/volatility documented, returns not) and microstructure (seconds, maker-only).

### Cited Findings
- TSMOM is documented at daily and weekly horizons — [SSRN Liu & Tsyvinski](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3226806)
- The cross-sectional signal with the most robust momentum uses a 2-week lookback, rebalanced weekly — [arXiv 2510.14435](https://arxiv.org/html/2510.14435v4)
- AdaptiveTrend's best horizon is about 6 hours (bars), with funding costs modelled — [arXiv 2602.11708](https://arxiv.org/html/2602.11708v1)
- Carry requires holding perp and spot positions; funding is paid every 8 hours — [arXiv 2212.06888](https://arxiv.org/html/2212.06888v5)
- Intraday momentum is a same-day trade (first to last half-hour) — [Birmingham record](https://research.birmingham.ac.uk/en/publications/bitcoin-intraday-time-series-momentum/)
- The microstructure horizon is 3 seconds — [arXiv 2602.00776](https://arxiv.org/html/2602.00776v1)

### Inferences
- On a CFD with daily swap, the momentum and volatility-scaling edges pay swap every night. The swap cost must be subtracted from the weekly gross edge, which was not quantified here.
- Carry effectively reverses for a CFD holder: CFD swap usually *charges* the long side, so a long CFD pays rather than earns the funding-like premium.

### Gaps
- No source here quantifies CFD swap versus perp funding for BTC/ETH.

## Q3. At what horizons do edges operate and how many bps per trade gross?

### Takeaway
Per-trade gross bps were rarely reported in the sources retrieved. The available magnitudes are mostly annualised or per-week portfolio figures.

### Cited Findings
- Cross-sectional 2-week momentum: about 2.1-2.6% per week long-short, i.e. roughly 210-260 bps per weekly rebalance across the portfolio. This is not a BTC-only figure — [arXiv 2510.14435](https://arxiv.org/html/2510.14435v4)
- Carry: about 8% per year mean funding return (about 2.2 bps/day), up to 60% p.a. at peaks; Sharpe 6.45 to 4.06 (2024), negative in 2025 — [arXiv 2510.14435](https://arxiv.org/html/2510.14435v4); [BIS WP 1087](https://www.bis.org/publications/working-paper-1087-crypto-carry.pdf)
- 3-second microstructure: BTC taker annualised return 0.13 gross with no per-trade bps reported. With thousands of trades a day, any taker fee of several bps would dominate — [arXiv 2602.00776](https://arxiv.org/html/2602.00776v1)
- AdaptiveTrend: survives a 4 bps taker fee at about 6-hour horizons (Sharpe 2.41, non-peer-reviewed) — [arXiv 2602.11708](https://arxiv.org/html/2602.11708v1)

### Inferences
- Edges that plausibly clear a 5-30 bps round trip need gross moves of tens to hundreds of bps per trade. Among those reviewed, only multi-day trend and momentum plausibly deliver that, with the long-only/bull-market caveat.
- Converting the weekly 210-260 bps above: a 2.6% weekly gross edge is about 5.3 bps per hour, so intraday slices of a weekly edge cannot pay 5-30 bps per trade.

### Gaps
- No per-trade gross bps found for BTC-only TSMOM, intraday momentum, hour-of-day effects, MVRV or sentiment strategies.
