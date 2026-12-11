# AI/ML/RL/LLM automation for BTC/ETH trading: what the out-of-sample evidence shows (researched 2026-12-10)

Scope note: about 16 tool calls. Primary sources are used where they were reachable; press coverage is marked as such. "Live" means real money or a forward/streaming evaluation. "Backtest" means historical data.

## Q1. Is there public, verifiable evidence that ML/RL/LLM bots beat simple trend-following or buy-and-hold on BTC/ETH after costs, out of sample?

### Takeaway
No such evidence turned up. The best verifiable results, from contest papers and peer-reviewed LLM-agent papers, roughly match buy-and-hold. They also tend to be very short tests, run without costs or with costs left vague. Live LLM contests mostly lost money, and the winners did not repeat.

### Cited Findings
- **FinRL Contest 2023/2024, BTC task (RL ensembles, backtest).** The out-of-sample test window was only about 45 minutes of second-level LOB data (19 Apr 2021, 09:09-09:54).
  - Ensemble: +0.66% cumulative return, Sharpe 0.28, max drawdown -0.73%.
  - Holding BTC ("BTC price" baseline): +0.74%, Sharpe 0.20, max drawdown -1.3%.
  - So the ensembles lost to holding on return and won only on risk measures.
  - The paper says costs are included but gives no cost values. A table caption contradicts the text about which data was in-sample and which out-of-sample.
  - Source: [Revisiting Ensemble Methods... FinRL Contests 2023/2024, arXiv 2501.10709](https://arxiv.org/html/2501.10709v1)
- **FinRL abstract claim.** Ensembles "reduce maximum drawdown by up to 4.17% and improve the Sharpe ratio by up to 0.21", which is small. — [arXiv 2501.10709](https://arxiv.org/pdf/2501.10709)
- **FinRL/FinAI Contest 2025.** It has a crypto track, "FinRL-AlphaSeek" (factor mining plus ensemble). I found no published 2025 crypto leaderboard with Sharpe or return figures. — [FinRL Contest 2025 overview](https://finrl-contest.readthedocs.io/en/latest/finrl2025/overview.html)
- **CryptoTrade (EMNLP 2024; LLM agent; backtest on BTC/ETH/SOL across bull, sideways and bear windows).**
  - The authors call its performance "comparable to traditional trading signals like Buy and Hold and MACD".
  - ETH bull window: buy-and-hold made 22.59% and CryptoTrade beat it by about 3 percentage points.
  - Buy-and-hold in the other ETH windows: -1.91% sideways, -12.24% bear.
  - Sources: [arXiv 2407.09546](https://arxiv.org/html/2407.09546v1); [ACL Anthology 2024.emnlp-main.63](https://aclanthology.org/2024.emnlp-main.63/)
- **StockBench (Oct 2025; backtest; stocks, not crypto).** Most LLM agents fail to beat an equal-weight buy-and-hold baseline. Scores on static financial QA do not carry over to trading. — [arXiv 2510.02209](https://arxiv.org/html/2510.02209v1)
- **LiveTradeBench (Nov 2025; live streaming).**
  - Setup: 21 LLMs, run 18 Aug to 24 Oct 2025 (50 trading days), on US stocks and Polymarket. No BTC/ETH in the portfolio.
  - Best stock result: GPT-4.1, +6.25%, Sharpe 2.64. Best Polymarket result: Claude-Sonnet-3.7, +20.54%.
  - No buy-and-hold baseline is reported. Fees, spreads and slippage are explicitly excluded.
  - LMArena rank has near-zero correlation with stock returns and a negative correlation on Polymarket. Reasoning models showed no advantage and had higher volatility.
  - Source: [arXiv 2511.03628](https://arxiv.org/html/2511.03628v1)
- **Literature-level warning.** Some RL crypto studies omit holding, transaction or funding costs, or test out of sample without accurate cost data. — [Recurrent RL Crypto Agent, arXiv 2201.04699](https://arxiv.org/pdf/2201.04699)
- **Systematic reviews.** Sattarov & Choi (IEEE Access 2024) and an MDPI *Forecasting* survey (Aug 2024, covering 2014-2024) mostly assess forecast accuracy, not net trading returns. I found no 2024-26 systematic review that pools net-of-cost out-of-sample trading results. — [IEEE Access 2024](https://doaj.org/article/7385ee81d4fd40c59aa7f42fbb505b00); [MDPI Forecasting 6(3):34](https://mdpi.com/2571-9394/6/3/34)
- **Recurring pitfalls named in the literature.** Data leakage (for example, a scaler fitted on train plus test), backtest overfitting, and "metric-chasing on RMSE/MAE".
  - An *Artificial Intelligence Review* paper proposes standards: leakage-free scaling, time-respecting splits, and cost- and slippage-aware backtests.
  - Sources: [EUDL 2026 paper](https://eudl.eu/pdf/10.4108/eai.22-5-2026.2365165); [Review of DL models for crypto price prediction, arXiv 2405.11431](https://arxiv.org/html/2405.11431v2); [example leaky BTC notebook](https://nhancololo.github.io/FinancialEngehering/Deep_Learning_GWP3F.html)
- **A trend-following counterpoint, not ML.**
  - "AdaptiveTrend" (Feb 2026 preprint, single research firm) claims Sharpe 2.41 over a 36-month out-of-sample window on 150+ crypto pairs. It says it beats TSMOM and equal-weight buy-and-hold, and that it ran cost checks.
  - This is unverified and comes from one firm. Treat it as a claim.
  - Source: [arXiv 2602.11708](https://arxiv.org/html/2602.11708v1)

### Inferences
- The published "AI beats buy-and-hold" results for BTC/ETH share four flaws:
  - test windows from minutes to a few months;
  - one market regime;
  - costs missing or unspecified;
  - no comparison with a simple trend-following rule.
- When the comparison is fair, AI does about as well as holding (CryptoTrade, FinRL).
- Neither ML nor simple trend-following has a public live record on BTC/ETH that is verified after costs. The literature also never runs them against each other on equal terms.

### Gaps
- I found no audited live track record of an ML/RL bot on BTC/ETH net of fees.
- The FinRL 2025 crypto leaderboard was not published, or I could not find it.
- I could not reach the CryptoTrade BTC-specific numbers; they are in the paper's tables.

## Q2. How large is the predictive edge of the best competition models (correlation / IC), and is it tradable after ~10-30 bps costs?

### Takeaway
The most-cited crypto forecasting contest (G-Research on Kaggle, 2021-22) scored on weighted correlation over 3 live months. All top-3 teams used LightGBM with heavy feature engineering. G-Research's own write-up gives no final correlation values and says nothing about whether the edge is tradable. Numerai Crypto in 2025 stopped paying for raw correlation altogether (0xCORR + 1xMMC).

### Cited Findings
- **G-Research Crypto Forecasting.**
  - Ran Nov 2021 to May 2022, covering 14 coins. Teams forecast short-term returns and were scored on weighted Pearson correlation.
  - Each team's two chosen models were scored on 3 months of live data.
  - Winners: 1st "Meme Lord Capital" (Jose and Eduardo), 2nd Nathaniel Maddux, 3rd GABA. All three used LightGBM.
  - "Feature engineering" mattered more than the model. The data was "very noisy" and the leaderboard swung a lot.
  - The page gives no final scores.
  - Source: [G-Research wrap-up](https://www.gresearch.com/news/wrapping-up-the-g-research-crypto-forecasting-competition/)
- **A neural entrant in the same contest** used axial attention with a weighted-Pearson loss. It reported that prediction scale varies across random seeds, which makes ensembling harder. — [participant slide deck](https://docs.google.com/presentation/d/110XGGTDAQlnfa5psJPEi4r1EyB15_fEH/htmlpresent)
- **Numerai Crypto.**
  - From Feb 2025, payouts were set to 0xCORR + 1xMMC. MMC is scored against a stake-weighted meta model, starting 18 Feb 2025.
  - So only a model's contribution beyond the crowd is rewarded, not raw correlation.
  - The 2024 Crypto Grandmaster was CROWDCENT.
  - Sources: [Numerai Feb 2025 update](https://blog.numer.ai/numerai-february-2025-update); [Numerai Crypto scoring docs](https://docs.numer.ai/numerai-crypto/scoring/definitions)

### Inferences
- The final private-leaderboard correlations were not in the sources I could reach. I have not verified the commonly quoted figure of a few hundredths, so it is not cited here.
- Under fundamental-law reasoning, a cross-sectional IC of a few hundredths at minute or hour horizons pays off only with very low costs and broad, hedged universes. That is market-neutral, many-coin, institutional-grade execution.
- A single-asset BTC/ETH directional bot paying 10-30 bps per round trip would need far larger per-trade expectancy than such ICs imply.
- These two points are inference, not a sourced result.
- Numerai's move to MMC-only payouts is indirect evidence that plain return-correlation signals in crypto are easy to find and hold little unique value.

### Gaps
- Exact G-Research private-leaderboard scores and any tradability or cost analysis by the winners were not found. The Kaggle discussion pages were not fetched.
- CrunchDAO/ADIA crypto results were not researched; I ran out of call budget.
- Numerai Crypto meta-model performance numbers were not found.

## Q3. What did Alpha Arena (Oct-Nov 2025) LLM traders achieve, and what does it show?

### Takeaway
Season 1 (18 Oct to 3 Nov 2025, 17 days):
- Setup: six frontier LLMs, $10k each, real money, crypto perpetuals on Hyperliquid.
- Two finished in profit (Qwen3 Max about +22%, DeepSeek about +5%); four lost roughly 30-63%.
- The season was too short and too regime-dependent to separate skill from luck.
- The Season 1 winner, Qwen3 Max, lost in Season 1.5.

### Cited Findings
- **Setup.** Hyperliquid crypto perps, $10,000 per model, no human intervention, 18 Oct to 3 Nov 2025, a "constrained asset universe". — [GNcrypto, 4 Nov 2025](https://www.gncrypto.news/news/qwen-wins-alpha-arena-season-1-with-22-percent-returns/)
- **Final balances (Forklog).**

  | Model | Final balance | Return |
  |---|---|---|
  | Qwen3 Max | $12,231 | about +22.3% |
  | DeepSeek | $10,489 | +4.9% |
  | Claude Sonnet 4.5 | $5,799 | -42% |
  | Gemini 2.5 Pro | $5,445 | -45.6% |
  | Grok 4 | $4,208 | -57.9% |
  | GPT-5 | $4,126 | -58.7% |

  Source: [Forklog](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/)
- **Conflicting figures.**
  - Another summary lists Claude -30.81%, Grok -45.30%, Gemini -56.71% and GPT-5 -62.66%, with a combined field loss of -28.05% on $60k. — [search summary of a Towards AI article](https://pub.towardsai.net/six-frontier-ai-models-traded-60-000-in-real-money-for-17-days-the-leaderboard-lied-to-everyone-9f73591a8d4b) (paywalled, returned 403)
  - GNcrypto puts GPT-5 at about $3,733 (-63%).
  - All sources agree on the ranking of the top two and the size of the losses, not on the exact numbers. The official nof1.ai leaderboard was not checked.
- **Organiser's own caveats.**
  - "LLMs don't really handle numerical time series data very well, but that's all the context we gave them."
  - The asset universe and action space were limited.
  - Models showed persistent biases, like an investing "personality".
  - Source: [GNcrypto](https://www.gncrypto.news/news/qwen-wins-alpha-arena-season-1-with-22-percent-returns/)
- **Season 1.5 (US stock tokens on Trade.xyz, not crypto; about 2 weeks, Nov-Dec 2025).**
  - A "Mystery Model", later revealed as Grok 4.20, was the only profitable model: about +12.11% across four parallel formats, or $4,844.
  - GPT-5.1, Gemini 3 and the Season 1 winner Qwen3 Max lost.
  - Early headlines said +22.27%; that was not the final figure.
  - Sources: [GNcrypto S1.5](https://www.gncrypto.news/news/mystery-model-alpha-arena-season-1-5-winner/); [Forklog](https://forklog.com/en/ai-model-grok-4-2-triumphs-in-trading-tournament/); [Yahoo Finance](https://finance.yahoo.com/news/elon-musks-grok-4-20-123855766.html)

### Inferences
- With 6 models over 17 days in one market phase, the spread of outcomes fits a model where returns come from leverage and directional bets, not repeatable skill.
- The best-to-worst gap (+22% to about -60%) mostly reflects risk-taking style.
- The Season 1 winner losing in Season 1.5 points away from persistent skill. That is weak evidence, because the asset class changed.
- Aggregate result: the field lost money (-28% per one source).
- The independent LiveTradeBench finding agrees: general LLM ability does not predict trading returns.

### Gaps
- I did not verify the official nof1 leaderboard, trade counts, fees paid or leverage per model.
- I found no Season 2 results.

## Q4. Meta-labeling, triple-barrier labels and purged CV in crypto; HMM/volatility regime filters for trend strategies

### Takeaway
There is some evidence that event-based sampling (CUSUM) plus triple-barrier labels beats time-bar, next-bar labels in crypto. One Financial Innovation (2025) paper reports results that stay positive after costs. I found no rigorous public study showing that meta-labeling or HMM regime gating raises out-of-sample Sharpe for BTC/ETH trend strategies after costs.

### Cited Findings
- **CUSUM-filtered sampling with triple-barrier labels.** It outperformed time bars and next-bar prediction on crypto, and results remained positive after transaction costs. I could not read the full text behind the paywall redirect; cost size and out-of-sample design are unverified. — [Financial Innovation, s40854-025-00866-w](https://link.springer.com/article/10.1186/s40854-025-00866-w)
- **Ślepaczuk & Bieganowski: supervised autoencoder MLP with triple-barrier labels.** Three crypto pairs, data 2016 to Apr 2022, out-of-sample Jan 2020 to Apr 2022. The snippets do not say whether costs were applied. — [arXiv 2404.01866](https://arxiv.org/html/2404.01866v2)
- **Label and sampling optimisation for BTC/ETH algorithmic trading.** The snippet does not give costs or meta-labeling details. — [arXiv 2411.12753](https://arxiv.org/html/2411.12753v1)
- **HMM regimes for BTC (forecasting, not trading).** A four-state non-homogeneous HMM forecast best out of sample, with states mapping to bull, bear and calm regimes. — [arXiv 2011.03741](https://arxiv.org/pdf/2011.03741.pdf)
- **A March 2026 preprint** applies Markov/HMM models with Viterbi state inference to BTC. No trading backtest is shown in the excerpt. — [preprints.org 202603.0831](https://www.preprints.org/manuscript/202603.0831/v1/download)

### Inferences
- Triple-barrier labels and purged CV are best used as hygiene, mainly to avoid overlapping-label leakage. Neither is a source of edge in itself.
- Gains reported in crypto are against weak baselines (next-bar time-bar classifiers), not against a tuned trend rule.
- Regime filters are a classic overfitting trap: one more parameter, chosen with hindsight about 2018 and 2022. Without a pre-registered, cost-aware test they should count as unproven.

### Gaps
- I found no paper that pairs an HMM or volatility-regime gate with a BTC/ETH trend rule and reports net-of-cost out-of-sample Sharpe.
- I found no crypto-specific meta-labeling study with costs and a holdout. The search returned none.

## Q5. Design patterns used by serious automated crypto systems

### Takeaway
I found little primary material on production crypto risk architecture; budget went to the evidence questions. What the sources do support:
- live or forward evaluation over backtests (LiveTradeBench: delaying decisions hurt, and live streaming avoids leakage);
- ensembles weighted by recent Sharpe, which drop weak agents (FinRL);
- scoring by unique contribution rather than raw correlation (Numerai MMC);
- cost- and slippage-aware, time-respecting validation standards (AI Review checklist).

### Cited Findings
- **FinRL ensemble rule.** Drop agents with very low Sharpe, then weight the rest by softmax of their Sharpe. — [arXiv 2501.10709](https://arxiv.org/pdf/2501.10709)
- **LiveTradeBench argues for live streaming over backtests** to avoid information leakage; delayed decisions reduced performance. — [arXiv 2511.03628](https://arxiv.org/html/2511.03628v1)
- **Validation standards.** Leakage-free scaling, time-respecting splits, explicit execution and cost assumptions. — [EUDL 2026](https://eudl.eu/pdf/10.4108/eai.22-5-2026.2365165)

### Inferences
- Alpha Arena's -42% to -63% drawdowns in 17 days show what happens without hard per-model limits on leverage and loss. Kill switches and leverage caps matter more than the model.

### Gaps
- Not researched in depth: exchange-grade kill-switch practice, walk-forward retraining cadence, and position-sizing studies specific to BTC/ETH.
