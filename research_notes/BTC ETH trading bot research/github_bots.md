# Open-source BTC/ETH trading bots on GitHub and what their strategies deliver

Compiled 2026-12-10. Repo statistics were pulled live from the GitHub API (`gh api repos/<owner>/<repo>`) on 2026-12-10. "Not re-verified" marks a point taken from prior knowledge of the docs that was not checked again in this session. Treat those points as lower confidence.

## Repository inventory (live GitHub data, 2026-12-10)

| Repo | Stars | Last push | Language | Status | Venues / MT5 |
|---|---|---|---|---|---|
| [freqtrade/freqtrade](https://github.com/freqtrade/freqtrade) | 57,805 | 2026-12-10 | Python | active | Crypto exchanges via CCXT only (not re-verified); no MT5 connector found |
| [freqtrade/freqtrade-strategies](https://github.com/freqtrade/freqtrade-strategies) | 5,714 | 2026-12-05 | Python | active | Freqtrade strategies |
| [iterativv/NostalgiaForInfinity](https://github.com/iterativv/NostalgiaForInfinity) | 3,566 | 2026-12-10 | Python | active (X8 line) | Freqtrade strategy, spot + futures |
| [hummingbot/hummingbot](https://github.com/hummingbot/hummingbot) | 21,677 | 2026-12-09 | Python | active | CEX + DEX connectors (not re-verified); no MT5 connector found |
| [jesse-ai/jesse](https://github.com/jesse-ai/jesse) | 8,895 | 2026-12-03 | Python | active | Crypto spot/futures + DEX per README; no MT5 |
| [Drakkar-Software/OctoBot](https://github.com/Drakkar-Software/OctoBot) | 7,044 | 2026-12-10 | Python | active | "15+ exchange integrations including Binance, Coinbase, MEXC and Hyperliquid"; crypto only |
| [nautechsystems/nautilus_trader](https://github.com/nautechsystems/nautilus_trader) | 32,196 | 2026-12-10 | Rust (+Python) | active | Crypto CEX/DEX (Binance, Bybit, Coinbase, Deribit, dYdX, Hyperliquid...), plus "traditional markets (FX, equities, futures, options)" and Betfair. MT5 only via unofficial community adapters |
| [AI4Finance-Foundation/FinRL](https://github.com/AI4Finance-Foundation/FinRL) | 17,288 | 2026-12-08 | Jupyter | active | Research DRL library |
| [AI4Finance-Foundation/FinRL-Meta](https://github.com/AI4Finance-Foundation/FinRL-Meta) | 1,972 | 2026-12-08 | Python | active | Market environments/data for FinRL |
| [tensortrade-org/tensortrade](https://github.com/tensortrade-org/tensortrade) | 7,369 | 2026-02-19 | Python | ~10 months quiet | RL framework |
| [Superalgos/Superalgos](https://github.com/Superalgos/Superalgos) | 5,848 | 2026-12-06 | JavaScript | active | Crypto exchanges via CCXT (not re-verified) |
| [askmike/gekko](https://github.com/askmike/gekko) | 10,181 | 2020-02-16 | JavaScript | **archived** | dead |
| [DeviaVir/zenbot](https://github.com/DeviaVir/zenbot) | 8,243 | 2022-02-14 | JS/HTML | **archived** | dead |
| [enarjord/passivbot](https://github.com/enarjord/passivbot) | 2,206 | 2026-12-10 | Python + Rust | active | Bybit, OKX, Bitget, Bitunix, GateIO, Binance, Kucoin, Hyperliquid, WEEX, Lighter (perps); no MT5 |
| [asavinov/intelligent-trading-bot](https://github.com/asavinov/intelligent-trading-bot) | 1,910 | 2026-12-06 | Python | active | Binance BTCUSDT signals |
| [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) | 126,017 | 2026-12-08 | TypeScript (primary language per API) | active | LLM research framework; stocks-oriented |
| [virattt/ai-hedge-fund](https://github.com/virattt/ai-hedge-fund) | 65,074 | 2026-12-08 | Python | active | Paper trading and backtests only |
| [HKUDS/AI-Trader](https://github.com/HKUDS/AI-Trader) | 23,554 | 2026-06-11 | Python | ~6 months quiet | "$100K Paper Trading", claims Binance/Coinbase/IBKR compatibility |
| [Open-Finance-Lab/AgenticTrading](https://github.com/Open-Finance-Lab/AgenticTrading) | 930 | 2026-11-24 | Python | active | Research |

(Star counts measure popularity, not profitability. TradingAgents at 126k stars has no published live P&L; see Q4.)

## Q1. Which bots or strategies have verifiable live or forward-test results net of fees, and what do they show?

### Takeaway
Almost none of these projects publish audited live P&L. The one public real-money crypto test I found is Nof1's Alpha Arena Season 1 (Oct-Nov 2025): six LLMs, $10k each, Hyperliquid perps, 17 days. Most models lost money, the spread between them was huge, and the sample is too short to show skill. Framework maintainers (Freqtrade, Hummingbot, Jesse, OctoBot, Passivbot) publish tools, not track records. The NFI and Passivbot evidence is backtests, dry-runs and anecdotes.

### Cited Findings
- **Alpha Arena S1 (real money, live):** six models (Qwen 3 Max, DeepSeek v3.1, GPT-5, Gemini 2.5 Pro, Claude Sonnet 4.5, Grok 4) each got $10,000 to trade crypto perpetuals on Hyperliquid with no human intervention. Qwen 3 Max won with about +22% over 17 days. — [GNcrypto](https://www.gncrypto.news/news/qwen-wins-alpha-arena-season-1-with-22-percent-returns/); [SCMP](https://www.scmp.com/tech/tech-trends/article/3329784/deepseek-outperforms-ai-rivals-real-money-real-market-crypto-showdown)
- GPT-5 reportedly finished last with about $3,733 of $10,000 (-63%). Sources say four of six models lost money ("more than half ended up in the red"). — [iWeaver](https://iweaver.ai/blog/alpha-arena-ai-trading-season-1-results); [Forklog](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/amp). Sources disagree on the end date (Nov 3 vs Nov 4, 2025) — [KuCoin news](https://www.kucoin.com/news/flash/ai-trading-competition-alpha-arena-to-conclude-on-november-4)
- Limitations reported for Alpha Arena: short context windows, no memory of past actions, inability to scale positions. Nof1 said later seasons would test multiple prompts in parallel. — [Datawallet explainer](https://www.datawallet.com/crypto/alpha-arena-nof1-ai-explained)
- **NostalgiaForInfinity:** no official live-results record found. A third-party repo's write-up found that Freqtrade's drawdown metric counts only closed trades, so NFI showed 0.0% drawdown while it held losers. Marking open trades hourly gave worst drawdowns of 35.4% and 26.4%, with losing trades held up to about 70 days. This is a personal project, not an official source. — [Daniel766hi/kaggle-compe PR #23](https://github.com/Daniel766hi/kaggle-compe/pull/23)
- NFI issue #1626 (about late Nov 2026): in live/dry-run, the strategy's `confirm_trade_exit` vetoes Freqtrade's normal stop_loss exit. One futures position stayed open far below both its average entry and its stored stop, so the configured stoploss "cannot be relied on as a fixed loss cap". This is a single observed example. — [NFI issue #1626](https://github.com/iterativv/NostalgiaForInfinity/issues/1626)
- NFI pull requests report per-window drawdown from backtests with a 100,000 USDT dry-run wallet. Reviewers dispute whether the figures are peak-relative or relative to the starting wallet. These are backtests, not live results. — [NFI PR #1491](https://github.com/iterativv/NostalgiaForInfinity/pull/1491); [NFI PR #1516](https://github.com/iterativv/NostalgiaForInfinity/pull/1516)
- A third-party 2026 NFI X8 setup guide quotes figures such as 18.7% max drawdown with no source. Do not rely on them. — [alexbobes.com](https://alexbobes.com/crypto/automated-crypto-trading-with-freqtrade-and-nostalgiaforinfinity/)
- **intelligent-trading-bot (asavinov):** its README says the signal service runs in the cloud and posts to a public Telegram channel so readers can see what it generates. The README states no returns, and I found no third-party verification. — [GitHub README](https://github.com/asavinov/intelligent-trading-bot)
- **Hummingbot:** I found no independent or audited retail profitability data. Its own docs say market-making profits occur "primarily" when prices fluctuate within a range. — [Hummingbot docs: My take on market making](https://docs.hummingbot.org/academy-content/my-take-on-market-making-understanding-profits-and-risks/)
- **FinRL crypto:** the main DRL crypto out-of-sample test (Gort, Liu et al., arXiv 2209.05559) covers 10 coins from 2022-05-01 to 2022-06-27, an 8-week crash window. It claims overfitting-aware agents beat traditional strategies during the crash. This is a backtest on a very short out-of-sample window, not live trading. — [arXiv 2209.05559](https://arxiv.org/abs/2209.05559v1)
- FinRL Contests ran 2023-2025 with 46, 21 and 85 teams and included crypto tasks. I did not find their crypto out-of-sample numbers. — [arXiv 2504.02281](https://arxiv.org/html/2504.02281v3)

### Inferences
- No widely used open-source BTC/ETH bot has a public, audited, multi-year live record net of fees. Popularity measured in stars is no evidence of profitability.
- Alpha Arena is the best live evidence available, and it mostly shows variance: 17 days, one regime, 6 entrants, 4 of them losers. That is consistent with no edge.
- Freqtrade's closed-trade-only drawdown can make DCA/averaging strategies like NFI look far safer than they are. This is the same open-position valuation problem we already found in our own tooling.

### Gaps
- No public Freqtrade dry-run leaderboard was found in this session (FreqAI or NFI community dry-run Discord channels may exist, but I did not reach them).
- Claude Sonnet 4.5, Gemini and Grok final Alpha Arena S1 figures were not confirmed. Later seasons (S1.5 / S2) were not checked.
- No verified Passivbot live P&L or liquidation statistics were found (see Q2).

## Q2. Which strategy families dominate, and what do maintainers and communities say about real profitability and failure modes?

### Takeaway
The dominant families are DCA/averaging-down (NFI, OctoBot DCA), grid (OctoBot, exchange bots), market making (Hummingbot, Passivbot's grid-like perps), indicator trend/mean reversion (Freqtrade/Jesse strategy repos), and ML/RL (FreqAI, FinRL, TensorTrade, intelligent-trading-bot). Each has a well-documented failure mode. Grids and DCA bleed in trends and carry hidden open losses. Market making suffers inventory and adverse-selection risk in fast moves. Perp grids such as Passivbot face liquidation. Optimized or ML strategies overfit the backtest.

### Cited Findings
- **Grid:** practitioner sources agree that grids profit in choppy ranges and underperform holding in strong trends either way. A neutral grid "gets run over" in a directional trend, because it keeps buying a dip that never ends. Evidence is anecdotal; I found no rigorous independent study. — [DEV: why every grid bot eventually fails](https://dev.to/cryptoburrito/the-technical-reason-every-grid-bot-eventually-fails-l1p); [Gainium community](https://community.gainium.io/t/straightforward-grid-vs-algorithmic-bots-btc-usdt/2321)
- A grid can report "grid profit" from matched order pairs while its held inventory is under water. Altrady's backtester reports these separately, and its net P&L includes unrealised inventory. — [Altrady docs](https://support.altrady.com/en/article/grid-bot-backtesting-in-altrady-1cchzey/); [Cryptohopper blog](https://www.cryptohopper.com/blog/grid-bot-p-l-why-red-doesn-t-mean-losing-13430)
- **Market making (Hummingbot):** Hummingbot calls inventory risk the main risk of market making. Its community material notes that sudden 5-10% moves within seconds can wipe out market makers, and that no single configuration works in all markets. — [Hummingbot: what is inventory risk](https://hummingbot.org/blog/what-is-inventory-risk/); [Hummingbot: beginner misconceptions](https://docs.hummingbot.org/academy-content/top-beginner-misconceptions-about-market-making/)
- Adverse selection, meaning trading against better-informed or faster counterparties, is the structural cost for retail market makers. — [arXiv 2306.17179](https://arxiv.org/pdf/2306.17179); [arXiv 2411.13993](https://arxiv.org/pdf/2411.13993)
- **Passivbot (perp grid/DCA on futures):** liquidation hits high-leverage, high-position-cost-to-balance-ratio configurations during crashes. — [futuresboard passivbot page](https://ecoppen.github.io/futuresboard/passivbot/)
- Passivbot's `live.max_realized_loss_pct` setting blocks closes that would realise losses beyond a peak-relative threshold. Its default changed from 0.05 to 1.0 in later releases, so by default the bot will not cap realised losses. — [Passivbot releases](https://github.com/enarjord/passivbot/releases)
- Passivbot's v2 docs describe `stop_loss_liq_diff`, a stop-loss placed relative to the liquidation price. — [Passivbot wiki v2](https://github.com/enarjord/passivbot/wiki/v2)
- Passivbot tunes configs with an evolutionary optimizer that iterates thousands of backtests, which is a large multiple-testing surface. — [Passivbot README](https://github.com/enarjord/passivbot)
- **DCA/averaging (NFI):** losing trades are held for up to about 70 days, and drawdown measured on open positions reached 26-35% (third-party measurement). The stoploss can be vetoed by the strategy callback. — [kaggle-compe PR #23](https://github.com/Daniel766hi/kaggle-compe/pull/23); [NFI issue #1626](https://github.com/iterativv/NostalgiaForInfinity/issues/1626)
- **Freqtrade backtest/live gaps:**
  - Intra-candle ordering is unknown, so a 1h strategy should be backtested on 5m or 1m detail. — [Backtesting traps (brookmiles)](https://brookmiles.github.io/freqtrade-stuff/2021/04/12/backtesting-traps)
  - Backtest, hyperopt and dry-run use the exchange's lowest-tier fee, while live uses the fees actually charged. — [Freqtrade docs mirror](https://www.scribd.com/document/868525487/DOC-FREQTRADE)
  - Slippage is not modelled natively. — [DEV/trendrider](https://dev.to/trendrider/how-to-avoid-overfitting-in-crypto-trading-bots-lessons-from-10000-backtested-trades-2oci)
  - Hyperopt is "especially prone" to fitting noise. — [Freqtrade hyperopt docs mirror](https://codeclimate.com/github/freqtrade/freqtrade/docs/hyperopt.md/source)
- **ML/RL:**
  - FinRL's own crypto paper is built around backtest overfitting. It frames detection as a hypothesis test using combinatorial purged cross-validation, which concedes that naive DRL backtests overfit. — [arXiv 2209.05559](https://arxiv.org/pdf/2209.05559)
  - Jesse now ships a scikit-learn ML pipeline plus "significance tests, Monte Carlo analysis" in its research API. — [Jesse README](https://github.com/jesse-ai/jesse)
- **OctoBot:** it ships grid, DCA, crypto-basket and TradingView-signal automations. Its README offers backtesting and paper trading but no performance claims. — [OctoBot README](https://github.com/Drakkar-Software/OctoBot)

### Inferences
- The most popular open-source crypto strategies (NFI-style DCA, grids, perp grids) are short-volatility or averaging-down designs. They show high win rates with rare large losses, which is the same shape as our measured "small wins, large losses" profile. They look best on metrics that ignore open losses.
- Market-making edges depend on fee tier and latency. A retail bot on a taker or retail fee tier, or on a CFD spread such as XM, structurally cannot capture the spread. This matches our earlier finding that XM costs exceed every edge found.
- Archived Gekko and Zenbot (archived 2020 and 2022) are mainly relevant as cautionary history. Their maintainers stopped; neither left evidence of profitability.

### Gaps
- No academic paper was found that audits NFI, Passivbot or FreqAI live performance.
- FreqAI (Freqtrade's ML module) live evidence was not found in this session. FreqAI docs warn about overfitting and offer an outlier-detection/DI threshold (not re-verified).
- TensorTrade and Superalgos have no performance evidence of any kind in the sources found.

## Q3. Which can connect to MetaTrader 5 or CFD brokers, and which only to crypto exchanges?

### Takeaway
Only NautilusTrader is architected for traditional markets: it lists integrations for crypto CEX/DEX plus FX, equities, futures and options. It reaches MT5 only through unofficial community adapters (mt5connect, nautilus_mt5). Freqtrade, Hummingbot, Jesse, OctoBot, Passivbot and Superalgos are crypto-exchange-only, and no MT5 connector for Freqtrade or Hummingbot was found. MT5 crypto CFDs (like XM BTCUSD) would need a custom bridge, which our engine already is.

### Cited Findings
- NautilusTrader: "Current integrations span crypto exchanges (CEX and DEX), traditional markets (FX, equities, futures, options), and betting exchanges". The same strategy code runs in backtest and live, with documented backtest/live differences. — [NautilusTrader README](https://github.com/nautechsystems/nautilus_trader)
- mt5connect is an unofficial community MT5 adapter for NautilusTrader. It needs Windows 10/11, Python 3.10-3.12, and a logged-in MT5 terminal. — [PyPI mt5connect](https://pypi.org/project/mt5connect/). Another MT5 adapter exists on Codeberg. — [nautilus_mt5](https://codeberg.org/hitagi/nautilus_mt5). A Nautilus GitHub issue requested native MT5 support (issue #1764). — [mirror of issue #1764](https://github.qingwei-s.workers.dev/nautechsystems/nautilus_trader/issues/1764)
- NexusTrader (a different framework) documents a "Bybit TradFi (MT5)" integration. — [NexusTrader docs](https://nexustrader.readthedocs.io/en/latest/exchange/bybit_tradfi.html)
- Passivbot supports only crypto perp venues: Bybit, OKX, Bitget, Bitunix, GateIO, Binance, Kucoin, Hyperliquid, WEEX and Lighter. — [Passivbot README](https://github.com/enarjord/passivbot)
- OctoBot is crypto-only, with "15+ exchange integrations". — [OctoBot README](https://github.com/Drakkar-Software/OctoBot)
- Jesse supports crypto spot, futures and DEX. — [Jesse README](https://github.com/jesse-ai/jesse)
- HKUDS AI-Trader claims "Stocks, Crypto, Forex, Options, Futures" and compatibility with Binance, Coinbase and Interactive Brokers, but its default is $100K paper trading. — [AI-Trader README](https://github.com/HKUDS/AI-Trader)
- My search found no Freqtrade or Hummingbot MT5 connector. — [search result summary; no source located]

### Inferences
- Adopting any of these frameworks would not by itself give us a crypto edge on XM. Their strategies assume exchange fee schedules (about 0.02-0.1%) and, for perps, funding, not CFD spreads and swaps. Every cost comparison has to be redone at XM BTCUSD/ETHUSD cost.
- NautilusTrader is the only candidate if a framework swap were ever wanted, and its MT5 path is unofficial and Windows-only.

### Gaps
- The Freqtrade and Hummingbot exchange lists were not re-fetched this session.
- The maturity of the mt5connect adapter (version, users, open issues) was not checked.

## Q4. Are LLM-agent trading repos (TradingAgents etc.) evaluated out-of-sample with costs?

### Takeaway
Mostly not. A May 2026 position paper reproduced TradingAgents on five tickers over one year. Its Sharpe fell from 0.43 gross to 0.22 net, its net return ($102.3K from $100K) trailed buy-and-hold ($104.8K), and 35 of 40 cost components were unmodelled across five frameworks. Returns also collapse when the test window crosses the model's knowledge cutoff, which points to memorization. ai-hedge-fund states it is "for educational purposes only and is not intended for real trading". The only live real-money LLM crypto test (Alpha Arena S1) was 17 days long, and most models lost.

### Cited Findings
- "The Alpha Illusion" (Ye et al., Fudan et al., arXiv 2605.16895, 16 May 2026) reproduced one year on five tickers from $100K:
  - Buy-and-hold: $104.8K.
  - TradingAgents: $106.4K gross, $102.3K net. Sharpe 0.43 → 0.22.
  - QuantAgent: $81.4K gross, $77.9K net. Sharpe -0.96 → -1.15.
  - Net buy-and-hold beats both agents on most tickers.
  - 35 of 40 system × cost-component cells are unmodelled, so gross Sharpe is an upper bound on deployable net Sharpe.
  — [arXiv 2605.16895](https://arxiv.org/html/2605.16895v1)
- The same paper cites Li et al. (2025): when the test window crosses the LLM's knowledge cutoff, FinMem total return drops about 71.85% and QuantAgent Sharpe about 51.48%. It also notes that short-window Sharpe has wide error bars (e.g. FinBen GPT-4 Sharpe 1.51 ± 1.08). — [arXiv 2605.16895](https://arxiv.org/html/2605.16895v1)
- A critical review of 18 LLM trading studies (arXiv 2611.24133) found that none fully addressed information timing, model-memory exposure, universe selection, trading costs or configuration-selection bias. It cites the same TradingAgents 0.43 → 0.22 cost result. Note: the search snippet gave this ID, but the HTML page returned 404 when fetched, so verify before citing. — [arXiv 2611.24133 (pdf)](https://arxiv.org/pdf/2611.24133)
- Agentic-AI nowcasting work notes that the TradingAgents line typically uses fewer than 50 stocks and short windows, without standard out-of-sample inference. — [arXiv 2601.11958](https://arxiv.org/pdf/2601.11958)
- The CLQT benchmark (arXiv 2606.29771) finds that, net of realistic costs, LLM portfolio agents clear defensive baselines but do not cleanly beat the index. OpenPM (arXiv 2608.09988) argues for point-in-time, auditable evaluation. — [CLQT](https://arxiv.org/pdf/2606.29771); [OpenPM](https://arxiv.org/pdf/2608.09988)
- The original TradingAgents paper claims it outperforms rule-based baselines on returns. It was evaluated on a short, stock-only window. — [arXiv 2412.20138](https://arxiv.org/pdf/2412.20138)
- ai-hedge-fund's README says it is "for **educational** purposes only and is not intended for real trading or investment". It now has a paper-trading ledger (hash-chained NAV) and backtests. — [ai-hedge-fund README](https://github.com/virattt/ai-hedge-fund)
- Alpha Arena S1 is the only live real-money LLM crypto test found: 17 days, most of six models lost, best +22%, worst about -63% (see Q1). — [GNcrypto](https://www.gncrypto.news/news/qwen-wins-alpha-arena-season-1-with-22-percent-returns/); [Forklog](https://forklog.com/en/four-out-of-six-ai-models-suffer-losses-in-trading-tournament/amp)

### Inferences
- LLM-agent repos are the most-starred category (TradingAgents 126k, ai-hedge-fund 65k) and the least validated. No crypto-specific, cost-inclusive, multi-year out-of-sample evaluation of TradingAgents was found.
- Contamination is a specific risk for any LLM-driven BTC/ETH backtest: price paths from before the model's cutoff are memorized. Only forward paper trading after the cutoff counts as evidence. This fits the project's existing paper-lab approach.

### Gaps
- No evaluation of TradingAgents on BTC/ETH specifically was found.
- "CryptoAgents" as a named repo was not located. The search went to time before it could be pinned down.
- The arXiv 2611.24133 HTML could not be fetched (404), so its details rest on the search summary.
